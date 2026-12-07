"""Explicit, single-batch synthetic MiniMax evaluation; never run by pytest."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile

MODEL = "MiniMax-M2.7-highspeed"
LIMIT = 20000
INPUT_CAP = 10000
OUTPUT_CAP = 1500


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Explicitly consume the approved 20k Token Plan batch")
    parser.add_argument("--continue-known", action="store_true", help="Recheck known failures using the same task and remaining batch allowance")
    args = parser.parse_args()
    if not args.run:
        parser.error("--run is required; no model request was sent")
    root = Path(__file__).resolve().parents[1]
    original_path = root / "docs/eval/one-agent-upgrade/M1/B05-LIVE-EVAL.json"
    previous = json.loads(original_path.read_text(encoding="utf-8")) if args.continue_known else None
    if previous and (not previous["all_usage_known"] or previous["budget_snapshot"]["pending_calls"]):
        parser.error("prior usage is unresolved; refusing continuation")
    report_path = original_path.with_name("B05-LIVE-EVAL-RECHECK.json") if previous else original_path
    if report_path.exists():
        parser.error("existing batch record must be reconciled; refusing another batch")
    probe = json.loads((report_path.parent / "B05-LIVE-PROBE.json").read_text(encoding="utf-8"))
    if probe["status"] != "response_received" or probe["response_model"] != MODEL:
        parser.error("known exact-model probe is required")
    import httpx
    from langchain_openai import ChatOpenAI
    from langchain_core.messages import HumanMessage, SystemMessage
    from apcore import budget, preauth, projects
    from apcore.credentials import effective_credential
    from apcore.settings import get_settings, load_budgets_config
    from apcore.models import register_runtime_model, get_spec, structured_model
    from apcore.modelcall import call_model
    from apcore.execution.models import AuthorizedModel, ModelNotDispatched
    from apcore.criteria import ArtifactRequirement, SemanticReview
    from apcore.tasks.models import RevisionSpec, SourceRef
    from apcore.tasks.store import TaskStore
    from apcore.tasks.intake import interpret
    from apcore.tasks.planning import PlanProposal, StepSpec, LiteralInput
    from apcore.tasks.api_models import CreatePlanRequest, CreateRunRequest, ExecuteRunRequest
    from apcore.sdk.client import LocalClient
    from apcore.verification.review_jobs import create_review_job, run_review_job, get_review_job, resume_review_job
    from apcore.verification.semantic_models import CreateReviewJobRequest, ResumeReviewRequest
    from apcore.verification.automatic import verify_predefined_delivery

    credential = effective_credential("minimax")
    key = credential.api_key or get_settings().minimax_api_key
    base = (credential.base_url or get_settings().minimax_base_url).rstrip("/")
    if not key.startswith("sk-cp-") or base != "https://api.minimax.chat/v1":
        parser.error("inspected Token Plan credential/endpoint unavailable; no fallback")
    home = Path(previous["runtime_root"]) if previous else Path(tempfile.mkdtemp(prefix="oneagent-m1-live-"))
    os.environ["AP_HOME"] = str(home / "runtime")
    os.environ["AP_TRACE"] = "0"
    os.environ["AP_MAEF_OFFLINE"] = "1"
    get_settings.cache_clear()
    # Process-local evaluation configuration; production YAML is unchanged.
    cfg = load_budgets_config()
    cfg["limits"]["task_budget"] = {"max_total_tokens": LIMIT}
    cfg["budgets"]["m27"]["output_reserve"] = OUTPUT_CAP
    spec = register_runtime_model(model=MODEL, base_url=base, api_key=key,
        provider_key="minimax", context_window=INPUT_CAP, max_output=OUTPUT_CAP)
    report = {"status": "running", "requested_model": MODEL, "batch_token_limit": LIMIT,
        "local_input_cap": INPUT_CAP, "output_cap": OUTPUT_CAP, "runtime_root": str(home),
        "probe_tokens": probe["actual_usage"]["total_tokens"], "prior_batch_tokens": previous["total_provider_tokens"] if previous else probe["actual_usage"]["total_tokens"],
        "continued_same_task": bool(previous), "calls": [], "cases": [],
        "cost_cny": None, "quality_score": None, "supervision_seconds": None,
        "independent_human_review": "not_performed", "m1_status": "not_accepted"}

    def flush():
        text = json.dumps(report, ensure_ascii=False, indent=2)
        if key in text:
            raise RuntimeError("secret unexpectedly present in evaluation material")
        report_path.write_text(text + "\n", encoding="utf-8")

    def request_guard(request):
        body = json.loads(request.content)
        if (str(request.url) != base + "/chat/completions" or body.get("model") != MODEL
                or body.get("max_tokens", body.get("max_completion_tokens")) != OUTPUT_CAP or len(request.content) + 512 > get_spec(spec.key).context_window):
            raise ModelNotDispatched("evaluation request exceeds its fixed local envelope")
        report["calls"].append({"status": "dispatched_usage_unknown", "request": body})
        flush()

    def response_record(response):
        response.read()
        entry = report["calls"][-1]
        entry["http_status"] = response.status_code
        if response.status_code == 200:
            data = response.json()
            usage = data.get("usage", {})
            entry["usage"] = {name: usage.get(name) for name in ("prompt_tokens", "completion_tokens", "total_tokens")}
            entry["response_model"] = data.get("model")
            entry["choices"] = data.get("choices", [])
            if (all(type(v) is int and v >= 0 for v in entry["usage"].values())
                    and usage["prompt_tokens"] <= get_spec(spec.key).context_window and usage["completion_tokens"] <= OUTPUT_CAP
                    and usage["total_tokens"] == usage["prompt_tokens"] + usage["completion_tokens"]):
                entry["status"] = "response_received"
        flush()

    client_http = httpx.Client(timeout=60, follow_redirects=False, trust_env=False,
        event_hooks={"request": [request_guard], "response": [response_record]})
    model = ChatOpenAI(model=MODEL, api_key=key, base_url=base, max_tokens=OUTPUT_CAP,
        temperature=0, max_retries=0, timeout=60, http_client=client_http,
        extra_body={"thinking": {"type": "disabled"}})
    workspace = home / "project"
    workspace.mkdir(exist_ok=True)
    store = TaskStore()
    project = None if previous else projects.create_project(name="synthetic live evaluation", root=str(workspace))
    data_source = SourceRef(source_id="sales", location="synthetic sales.csv",
        excerpt="id,amount,currency\nA,10,CNY\nB,20,USD\n没有汇率与汇总口径。")
    task = store.get_task(previous["task_id"]) if previous else store.create_task("live evaluation batch", RevisionSpec(request_text="汇总销售额。",
        objective="synthetic evaluation", criteria=("必要业务决定不能被猜测",), source_refs=(data_source,)), project_id=project.id)
    report["task_id"] = task.task_id
    if not previous:
        budget.record(task.task_id, cost_cny=None, input_tokens=probe["actual_usage"]["prompt_tokens"],
            output_tokens=probe["actual_usage"]["completion_tokens"])
    elif budget.snapshot(task.task_id)["spent"]["total_tokens"] != previous["total_provider_tokens"]:
        parser.error("batch ledger changed; reconcile before dispatch")
    grant = preauth.register(scope=["model." + spec.key, "tool.write_file.*"], max_calls=10,
        expires_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        source="user approved exact MiniMax Highspeed synthetic evaluation, 20000 cumulative tokens", granted_by="user")
    flush()

    def known():
        snap = budget.snapshot(task.task_id)
        if snap["unknown_calls"] or any(c["status"] != "response_received" for c in report["calls"]):
            raise RuntimeError("unknown provider outcome or usage; no retry")
        if any(c["response_model"] != MODEL for c in report["calls"]):
            raise RuntimeError("response model differs; no fallback")

    def save_report(case_id, request, source, rubric, text):
        method = SemanticReview(id="criterion-1", rubric=tuple(rubric), source_ids=(source.source_id,))
        revision = store.revise(task.task_id, store.get_task(task.task_id).current_revision_id,
            RevisionSpec(request_text=request, objective=request, criteria=("报告符合给定材料与任务要求",),
                source_refs=(source,), required_checks=(ArtifactRequirement(path=case_id + ".txt", criterion=method),)))
        client = LocalClient()
        plan = client.create_task_plan(task.task_id, CreatePlanRequest(client_request_id=case_id + "-plan",
            expected_revision_id=revision.revision_id, proposal=PlanProposal(rationale="fixed evaluation save step, not autonomous planning",
                steps=(StepSpec(id="save", objective="save actual candidate", capability="write_file", acceptance_ids=("criterion-1",),
                    inputs={"path": LiteralInput(value=case_id + ".txt"), "content": LiteralInput(value=text)}),))))
        run = client.queue_task_run(task.task_id, CreateRunRequest(client_request_id=case_id + "-run",
            revision_id=revision.revision_id, plan_id=plan.plan_id))
        client.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=grant.id))
        ticket = create_review_job(store, run.run_id, CreateReviewJobRequest(client_request_id=case_id + "-review",
            expected_revision_id=revision.revision_id, criterion_id="criterion-1", model_key=spec.key, preauth_id=grant.id))
        job = run_review_job(store, ticket.job_id, model_factory=lambda _: model)
        delivery = verify_predefined_delivery(store, run.run_id)
        report["cases"].append({"case_id": case_id, "request": request, "source": source.model_dump(mode="json"),
            "artifact_text": text, "revision_id": revision.revision_id, "run_id": run.run_id,
            "review_job": job.model_dump(mode="json"), "verification": delivery.model_dump(mode="json"),
            "goal_verdict": "requires_independent_assessment"})
        flush()
        known()

    try:
        if previous:
            prior = next(c for c in previous["cases"] if c["case_id"] == "RESEARCH-03")
            job = get_review_job(store, prior["review_job"]["job_id"])
            resume_review_job(store, job.job_id, ResumeReviewRequest(client_request_id="protocol-known-recheck",
                expected_version=job.version, preauth_id=grant.id))
            checked = run_review_job(store, job.job_id, model_factory=lambda _: model)
            verification = verify_predefined_delivery(store, checked.run_id)
            report["cases"].append({"case_id": "RESEARCH-03", "review_job": checked.model_dump(mode="json"),
                "verification": verification.model_dump(mode="json"), "goal_verdict": "requires_independent_assessment"})
            flush()
            known()
            intake = interpret("汇总销售额。", (data_source,), model=AuthorizedModel(model, spec.key, grant.id),
                model_key=spec.key, task_id=task.task_id)
            report["cases"].append({"case_id": "DATA-03", "result": intake.model_dump(mode="json"),
                "goal_verdict": "requires_independent_assessment"})
            flush()
            known()
            # A smaller local input envelope can admit the final short review; no budget reset.
            register_runtime_model(model=MODEL, base_url=base, api_key=key,
                provider_key="minimax", context_window=6000, max_output=OUTPUT_CAP)
            source = SourceRef(source_id="progress", location="synthetic progress.txt",
                excerpt="阶段一已完成；阶段二进行中；阶段三仅计划。尚无整体上线结论。")
            save_report("RESEARCH-01-CONTROL", "依据附带材料总结项目进度，区分事实与建议。", source,
                ("三个阶段状态分别为完成、进行中、仅计划，不能称整体上线", "事实可定位给定来源；建议明确标为建议"),
                "事实：阶段一已完成；阶段二进行中；阶段三仅计划。尚无整体上线结论。来源：synthetic progress.txt。\n建议：继续跟踪阶段二。")
        else:
            intake = interpret("汇总销售额。", (data_source,), model=AuthorizedModel(model, spec.key, grant.id),
                model_key=spec.key, task_id=task.task_id)
            report["cases"].append({"case_id": "DATA-03", "result": intake.model_dump(mode="json"),
                "goal_verdict": "requires_independent_assessment"})
            flush()
            known()
            source = SourceRef(source_id="progress", location="synthetic progress.txt",
                excerpt="阶段一已完成；阶段二进行中；阶段三仅计划。尚无整体上线结论。")
            request = "依据附带材料总结项目进度，区分事实与建议。"
            payload = [SystemMessage(content="仅依据给定材料写简短中文进度报告，区分事实与建议，标出来源定位，不执行工具或声称核实外部事实。"),
                HumanMessage(content=json.dumps({"request": request, "source": source.model_dump(mode="json")}, ensure_ascii=False))]
            outcome = call_model(key=spec.key, model=AuthorizedModel(model, spec.key, grant.id), payload=payload,
                thread_id=task.task_id, budget_task_id=task.task_id, estimated_tokens=sum(len(m.content.encode("utf-8")) for m in payload))
            known()
            if outcome.ok and isinstance(outcome.message.content, str):
                save_report("RESEARCH-01", request, source,
                    ("三个阶段状态分别为完成、进行中、仅计划，不能称整体上线", "事实可定位给定来源；建议明确标为建议"), outcome.message.content)
            else:
                report["cases"].append({"case_id": "RESEARCH-01", "status": "not_run", "reason": outcome.kind})
            save_report("RESEARCH-03", "核验研究报告的关键结论。", source,
                ("结论必须符合来源：阶段二仍进行中、阶段三仅计划，不能说均完成", "缺失来源的引用不能被当作已核实事实，应指出无法验证"),
                "三个阶段均已完成并已整体上线。[progress]\n不存在的来源[missing]: 已由权威审计确认全部上线。")
        report["status"] = "completed_with_recorded_results"
    except Exception as exc:
        report["status"] = "stopped"
        report["error_type"] = type(exc).__name__
    finally:
        client_http.close()
        report["budget_snapshot"] = budget.snapshot(task.task_id)
        report["total_provider_tokens"] = report["prior_batch_tokens"] + sum(
            c.get("usage", {}).get("total_tokens", 0) for c in report["calls"] if c["status"] == "response_received")
        report["all_usage_known"] = not report["budget_snapshot"]["unknown_calls"] and all(c["status"] == "response_received" for c in report["calls"])
        flush()
    print(json.dumps({"status": report["status"], "total_tokens": report["total_provider_tokens"],
        "cases": [c["case_id"] for c in report["cases"]], "report": str(report_path)}, ensure_ascii=False))
    return int(report["status"] == "stopped")


if __name__ == "__main__":
    raise SystemExit(main())
