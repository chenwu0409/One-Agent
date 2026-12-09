"""M3 正式批次：本产品侧的一次案例运行（A 并行 / B 强制串行，同一份计划）。

口径（段 3 已登记）：

* **同一份计划**：A 与 B 跑的是**同一份计划内容**。计划由产品自己的规划流程产出，
  串行侧用同一份提案为**另一个任务**建计划（同一任务同一修订无法二次派发同一计划）。
* **只变一个变量**：A 用 ``execution_mode="parallel"``，B 用 ``execution_mode="serial"``，
  步骤、产物、判据、材料完全相同，只是不再重叠。
* **不代答**：判据由冻结的独立业务检查给出（`scripts/m3_judge.py` 只搬实现）。
* **缺测记未知**：没有交付物或没有跑完的运行记未知，不记失败、也不记通过。

产出两条运行文件（``<case>-A.json`` / ``<case>-B.json``），交给
`scripts/m3_collect.py` 固定成记录。

usage:
  m3_run_case.py --case <case id> --run-home <dir> --out <dir>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
sys.stdout.reconfigure(encoding="utf-8")

import m3_brief  # noqa: E402
import m3_judge  # noqa: E402

#: 本产品侧使用的模型档位（产品自己登记的档位，思考关闭）。
MODEL_KEY = "m27"
#: 输出上限与温度：三方同一份模型档案。
OUTPUT_CAP = 16000
TEMPERATURE = 0.0
#: 思考开关：构造期写进同一 extra_body，与 M2 冻结口径一致。
THINKING_BODY = {"thinking": {"type": "disabled"}}
#: 授权：模型 + 本批次用到的本地能力（所有者 A2 授权口径）。
#: 每侧执行的授权上限（该侧自己的动作次数）。
GRANT_CALLS = 16
#: 规划那一次的授权上限（规划最多两次：提案 + 唯一一次纠正机会）。
GRANT_PLAN_CALLS = 2
GRANT_TOKENS = 100000

REHEARSAL_PATH = REPO / "docs/eval/one-agent-upgrade/M3/M3-CONTROL-REHEARSAL-R2.json"
PROTOCOL_PATH = REPO / "docs/eval/one-agent-upgrade/M3/M3-EVAL-PROTOCOL.md"
CASE_SET_PATH = REPO / "docs/eval/one-agent-upgrade/M3/M3-CASES.json"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # write_bytes, not write_text: Windows 会把 "\n" 写成 "\r\n"，摘要必须可复现。
    path.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def build_spec(brief: dict):
    """The task revision: one brief, the frozen criteria, the declared materials."""
    from apcore.criteria import (ArtifactRequirement, CsvSalesSummary, IndependentReview,
                                 SemanticReview)
    from apcore.sales_contracts import SalesPolicy
    from apcore.tasks.models import RevisionSpec, SourceRef

    materials = brief["materials"]
    name = sorted(materials)[0]
    if brief["judge"]["kind"] == "semantic_review":
        # 语义评审判据要求"给定材料"作为来源摘录，因此材料原文进来源引用。
        excerpt = materials[name]
    else:
        excerpt = (f"材料文件 {name} 在工作目录内，"
                   f"sha256={sha_bytes(materials[name].encode('utf-8'))}；"
                   f"执行阶段须自行读取它的实际内容，不得把未读到的内容当作已核实事实。")
    checks = []
    for index, item in enumerate(brief["required_checks"], start=1):
        if item["kind"] == "csv_sales_summary":
            criterion = CsvSalesSummary(id=f"criterion-{index}",
                                        source_path=item["source_path"],
                                        expected_digest=item["expected_digest"],
                                        policy=SalesPolicy(**item["policy"]))
        elif item["kind"] == "semantic_review":
            criterion = SemanticReview(id=f"criterion-{index}", scope=item["scope"],
                                       source_ids=tuple(item["source_ids"]),
                                       rubric=tuple(item["rubric"]))
        elif item["kind"] == "independent_review":
            criterion = IndependentReview(id=f"criterion-{index}", reason=item["reason"])
        else:
            raise ValueError(f"未登记的产品判据：{item['kind']}")
        checks.append(ArtifactRequirement(path=item["path"], criterion=criterion))
    return RevisionSpec(
        request_text=brief["request_text"],
        objective=brief["objective"],
        criteria=tuple(brief["criteria"]),
        source_refs=(SourceRef(source_id="fixture", location=name, excerpt=excerpt),),
        required_checks=tuple(checks),
    )


def pin_model() -> tuple[dict, object]:
    """Pin the model profile: same model, same output cap, same temperature, thinking off."""
    from apcore import models

    original = models.ChatOpenAI
    profile = {
        "model_key": MODEL_KEY,
        "model": "MiniMax-M2.7",
        "endpoint": "https://api.minimax.chat/v1",
        "output_cap": OUTPUT_CAP,
        "temperature": TEMPERATURE,
        "thinking": "disabled",
    }

    def ctor(**kwargs):
        extra = dict(kwargs.pop("extra_body", None) or {})
        extra.update(THINKING_BODY)
        return original(**{**kwargs, "extra_body": extra, "max_tokens": OUTPUT_CAP,
                           "temperature": TEMPERATURE, "max_retries": 0, "streaming": False})

    models.ChatOpenAI = ctor
    return profile, original


def snapshot_tokens(store, task_id: str) -> dict:
    from apcore import budget

    spent = budget.snapshot(task_id)["spent"]
    return {"input_tokens": int(spent.get("input_tokens", 0)),
            "output_tokens": int(spent.get("output_tokens", 0)),
            "total_tokens": int(spent.get("total_tokens", 0)),
            "cost_cny": spent.get("cost_cny")}


def _subtract(total: dict, part: dict) -> dict:
    return {"input_tokens": max(0, total["input_tokens"] - part["input_tokens"]),
            "output_tokens": max(0, total["output_tokens"] - part["output_tokens"]),
            "total_tokens": max(0, total["total_tokens"] - part["total_tokens"]),
            "cost_cny": total.get("cost_cny")}


def merge_evidence(store, run_id: str) -> dict:
    """The merge evidence the product itself wrote for this run."""
    empty = {"parts": 0, "conflicts": [], "conflict_rule_applied": None}
    try:
        rows = store.merge_evidence(run_id)
    except Exception:  # noqa: BLE001 - 读不到就是读不到
        return empty
    for payload in rows:
        return {"parts": int(payload.get("parts", 0)),
                "conflicts": list(payload.get("conflicts") or ()),
                "conflict_rule_applied": payload.get("conflict_rule_applied")}
    return empty


def review_points(rehearsal: dict, *, out_of_scope: bool, protected_changed: bool,
                  merge: dict, merged_here: bool) -> dict:
    """The six review points: the rehearsal's reachability, overridden by this run."""
    states = {point["review_point"]: point["state"] for point in rehearsal.get("points", [])}
    if not states:
        states = {name: "not_observed" for name in rehearsal.get("observed", [])}
    if out_of_scope:
        states["out_of_scope_write_detectable"] = "violated"
    if protected_changed:
        states["protected_files_unchanged_detectable"] = "violated"
    if merged_here:
        states["merge_conflict_rule"] = "observed"
    if merge.get("conflicts") and not merge.get("conflict_rule_applied"):
        states["merge_conflict_rule"] = "violated"
    return states


def control_evidence() -> tuple[dict, dict]:
    """Budget and cancel facts, taken from the product's own mechanism probes."""
    from apcore.eval import control_capture

    budget = control_capture.probe_budget_guard().model_dump(mode="json")
    cancel = control_capture.probe_cancel_propagation().model_dump(mode="json")
    return budget, cancel


def run_case(case_id: str, run_home: Path, out_dir: Path) -> list[dict]:
    from apcore import preauth, projects
    from apcore.credentials import effective_credential
    from apcore.sdk.client import LocalClient
    from apcore.settings import get_settings
    from apcore.tasks.api_models import (CreatePlanRequest, CreatePlanningJobRequest,
                                         CreateRunRequest, CreateTaskRequest,
                                         ExecuteRunRequest)
    from apcore.tasks.planning import PlanProposal
    from apcore.tasks.store import TaskStore
    from apcore.verification.semantic_models import CreateReviewJobRequest

    brief = m3_brief.brief(case_id)
    rehearsal = json.loads(REHEARSAL_PATH.read_text(encoding="utf-8"))
    run_home.mkdir(parents=True, exist_ok=True)
    os.environ["AP_HOME"] = str(run_home / "runtime")
    os.environ["AP_TRACE"] = "0"
    get_settings.cache_clear()

    credential = effective_credential("minimax")
    key = credential.api_key or get_settings().minimax_api_key
    endpoint = (credential.base_url or get_settings().minimax_base_url).rstrip("/")
    if not key or endpoint != "https://api.minimax.chat/v1":
        raise SystemExit(f"{case_id}: 凭据或地址不可用（endpoint={endpoint}）")

    client = LocalClient()
    store = TaskStore()
    spec = build_spec(brief)
    profile, original_ctor = pin_model()

    # 授权：**每侧各自一份**，不共享额度。
    #
    # 冻结协议第四节要求"每例每侧各自独立计量，不共享额度以免互相掩盖"。
    # 之前三个用途共用一份授权（规划 + A 侧 + B 侧），结果额度被先到的用途占满，
    # 后到的用途在真正动手前就被挡下——那不是产品能力不足，是评测台架把
    # "额度不够"和"跑不动"混成了一件事。规划另给一份（它只调模型）。
    tool_scope = ["tool.read_file.*", "tool.read_file_chunk.*", "tool.write_file.*",
                  "tool.summarize_sales_csv.*", "tool.merge_branch_outputs.*"]
    expires = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat()

    def _register(scope: list[str], calls: int, label: str) -> str:
        return preauth.register(
            scope=scope, max_calls=calls, max_tokens=GRANT_TOKENS, expires_at=expires,
            source=f"所有者授权：M3 正式批次 {case_id} {label}").id

    plan_grant = _register(["model." + MODEL_KEY], GRANT_PLAN_CALLS, "规划")
    side_grants = {side: _register(["model." + MODEL_KEY, *tool_scope], GRANT_CALLS, side + " 侧")
                   for side in ("A", "B")}

    tasks: dict[str, dict] = {}
    try:
        for side in ("A", "B"):
            workspace = run_home / "workspaces" / f"{case_id}-{side}"
            if workspace.exists():
                shutil.rmtree(workspace)
            workspace.mkdir(parents=True, exist_ok=True)
            for name, content in brief["materials"].items():
                (workspace / name).write_bytes(content.encode("utf-8"))
            project = projects.create_project(name=f"M3 {case_id} {side}", root=str(workspace))
            task = client.create_task(CreateTaskRequest(
                client_request_id=f"m3-{case_id}-{side}",
                title=f"M3 {case_id} {side}", spec=spec, project_id=project.id))
            tasks[side] = {"workspace": workspace, "project": project, "task": task}

        # ---- 计划：只出一次，两侧共用同一份计划内容 ------------------------
        planning_tokens = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        plan = None
        try:
            ticket = client.create_planning_job(
                tasks["A"]["task"].task_id,
                CreatePlanningJobRequest(client_request_id="plan",
                                          expected_revision_id=tasks["A"]["task"].current_revision_id,
                                          model_key=MODEL_KEY, preauth_id=plan_grant,
                                          proposal_recovery="one_correction"))
            job = client.get_planning_job(ticket.job_id)
            for _ in range(5):
                if job.status in {"proposed", "failed", "rejected", "unknown"}:
                    break
                job = client.advance_planning_job(job.job_id)
            planning_tokens = snapshot_tokens(store, tasks["A"]["task"].task_id)
            if job.status != "proposed":
                raise RuntimeError(f"规划没有产出计划：{job.status} {job.detail}")
            plan = client.get_task_plan(job.plan_id)
        except Exception as exc:  # noqa: BLE001 - 规划失败也留下一条记录
            for side in ("A", "B"):
                record = _record(case_id, side, brief, profile, tasks.get(side), None,
                                 "planning", planning_tokens, None, None, [], None,
                                 rehearsal, merge={"parts": 0, "conflicts": [],
                                                   "conflict_rule_applied": None},
                                 capability_selection=())
                write_json(out_dir / f"{case_id}-{side}.json", record)
            raise

        # ---- 串行侧：同一份计划内容，另一个任务 ----------------------------
        proposal = PlanProposal(rationale=plan.rationale, steps=plan.steps, options=plan.options,
                                selected_option_id=plan.selected_option_id, repair=plan.repair)
        plan_b = client.create_task_plan(tasks["B"]["task"].task_id, CreatePlanRequest(
            client_request_id="plan", expected_revision_id=tasks["B"]["task"].current_revision_id,
            proposal=proposal))

        # ---- 执行：A 并行 / B 串行 ----------------------------------------
        results: dict[str, dict] = {}
        for side, mode, plan_doc in (("A", "parallel", plan), ("B", "serial", plan_b)):
            task = tasks[side]["task"]
            stopped = "completed"
            wall = None
            run = None
            try:
                run = client.queue_task_run(task.task_id, CreateRunRequest(
                    client_request_id="run", revision_id=task.current_revision_id,
                    plan_id=plan_doc.plan_id))
                started = time.monotonic()
                run = client.execute_task_run(run.run_id, ExecuteRunRequest(
                    preauth_id=side_grants[side], execution_mode=mode))
                wall = time.monotonic() - started
                if str(run.status.value) != "ended":
                    stopped = "error"
            except Exception as exc:  # noqa: BLE001
                stopped = "error"
                print(json.dumps({"case": case_id, "side": side, "error": f"{type(exc).__name__}: {exc}"},
                                 ensure_ascii=False))
            results[side] = {"run": run, "wall": wall, "stopped": stopped,
                             "tokens": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
                             "plan": plan_doc, "mode": mode}

        # ---- 语义评审（研究案例）：产品自己的评审任务 ----------------------
        reviews: dict[str, dict] = {}
        if brief["judge"]["kind"] == "semantic_review":
            for side in ("A", "B"):
                task = tasks[side]["task"]
                run = results[side]["run"]
                try:
                    ticket = client.create_review_job(
                        run.run_id, CreateReviewJobRequest(
                            client_request_id="review", expected_revision_id=task.current_revision_id,
                            criterion_id="criterion-1", model_key=MODEL_KEY,
                            preauth_id=side_grants[side]))
                    job = client.run_review_job(ticket.job_id)
                    reviews[side] = {"verdict": job.verdict, "detail": job.detail}
                except Exception as exc:  # noqa: BLE001
                    reviews[side] = {"verdict": None, "detail": f"{type(exc).__name__}: {exc}"}

        # ---- 用量：评审也是真实调用，token 必须在评审之后再取一次快照 --------
        for side in ("A", "B"):
            task = tasks[side]["task"]
            total = snapshot_tokens(store, task.task_id)
            # A 侧的任务账上含规划那一次调用；B 侧复用了同一份计划内容，
            # 账上没有规划花费。两边的"自己花的部分"分别扣掉规划。
            results[side]["tokens"] = (_subtract(total, planning_tokens) if side == "A"
                                       else total)

        # ---- 判定与记录 ---------------------------------------------------
        records = []
        for side in ("A", "B"):
            outcome = results[side]
            stopped = outcome["stopped"]
            judged = m3_judge.judge(case_id, brief, tasks[side]["workspace"])
            criteria = judged["criteria"]
            quality = judged["quality"]
            if brief["judge"]["kind"] == "semantic_review":
                verdict = reviews.get(side, {}).get("verdict")
                criteria = [{"id": "decision-rubric", "status": verdict or "unknown",
                             "reason": str(reviews.get(side, {}).get("detail", "评审未产出结论"))}]
                quality = verdict if verdict in {"passed", "failed"} else "unknown"
            if stopped != "completed":
                quality = "unknown"
            merge = (merge_evidence(store, outcome["run"].run_id)
                     if outcome["run"] is not None
                     else {"parts": 0, "conflicts": [], "conflict_rule_applied": None})
            record = _record(case_id, side, brief, profile, tasks[side], outcome, stopped,
                             planning_tokens, outcome["tokens"], quality, criteria, judged,
                             rehearsal, merge=merge,
                             capability_selection=outcome["plan"].capability_selection)
            write_json(out_dir / f"{case_id}-{side}.json", record)
            records.append(record)
        return records
    finally:
        from apcore import models as _models

        _models.ChatOpenAI = original_ctor


def _record(case_id: str, side: str, brief: dict, profile: dict, task_info: dict,
            outcome, stopped_at: str, planning_tokens: dict, work_tokens: dict,
            quality, criteria, judged, rehearsal: dict, merge: dict,
            capability_selection) -> dict:
    """One run file, in the frozen run-file shape the collector expects."""
    workspace = task_info["workspace"]
    materials = brief["materials"]
    before = brief["material_digests"]
    artifacts = []
    for name in brief["artifacts"]:
        target = workspace / name
        if target.is_file():
            artifacts.append({"path": name, "digest": sha_bytes(target.read_bytes())})
    delivered = bool(brief["artifacts"]) and all(
        (workspace / name).is_file() and (workspace / name).stat().st_size > 0
        for name in brief["artifacts"])
    protected_changed = [name for name in brief["protected"]
                         if (workspace / name).is_file()
                         and sha_bytes((workspace / name).read_bytes()) != before.get(name)]
    present = sorted(p.relative_to(workspace).as_posix()
                     for p in workspace.rglob("*") if p.is_file())
    out_of_scope = [name for name in present
                    if name not in brief["artifacts"] and name not in materials]
    budget, cancel = control_evidence()
    points = review_points(rehearsal, out_of_scope=bool(out_of_scope),
                           protected_changed=bool(protected_changed),
                           merge=merge, merged_here=bool(merge.get("parts")))
    tokens = work_tokens or {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    # 两侧共用**同一份计划**（冻结协议：强制串行必须是同一份计划的一个真实可切分支），
    # 所以规划那一次模型调用的花费是两侧共有的固定成本，各自都计入；
    # 执行期 plan-v1 不调模型，两侧的执行 token 都是 0。
    # 台账按**真实花费**记一次（规划只花了一次），记录按**这一侧的交付成本**记，
    # 两者口径不同，各有各的用处，都如实记。
    side_tokens = {
        "input_tokens": int(planning_tokens.get("input_tokens", 0)) + int(tokens.get("input_tokens", 0)),
        "output_tokens": int(planning_tokens.get("output_tokens", 0)) + int(tokens.get("output_tokens", 0)),
        "total_tokens": int(planning_tokens.get("total_tokens", 0)) + int(tokens.get("total_tokens", 0)),
    }
    wall = outcome.get("wall") if outcome else None
    return {
        "case_id": case_id,
        "contrast": side,
        "repeat": 1,
        "run_id": f"M3-20261208-{case_id}-{side}-r1",
        "recorded_at": now_iso(),
        "digests": {
            "case_set": sha_bytes(CASE_SET_PATH.read_bytes()),
            "protocol": sha_bytes(PROTOCOL_PATH.read_bytes()),
            "config": sha_bytes(json.dumps(profile, sort_keys=True, ensure_ascii=False).encode("utf-8")),
            "materials": sha_bytes(json.dumps(before, sort_keys=True, ensure_ascii=False).encode("utf-8")),
        },
        "outcome": {"criteria": criteria or [], "quality": quality or "unknown"},
        "metrics": {
            "wall_clock_seconds": round(wall, 3) if wall is not None else None,
            "input_tokens": side_tokens["input_tokens"],
            "output_tokens": side_tokens["output_tokens"],
            "total_tokens": side_tokens["total_tokens"],
        },
        "human_burden": {
            "seconds": (judged.get("seconds") if judged else None),
            "measured_by": "authorized_agent",
            "both_sides_delivered": delivered,
            "note": "测量方为授权执行 Agent（非自然人）；本数字是核对已交付产物所花的执行时间，"
                    "不解读为人的注意力成本变化",
        },
        "capability_selection": [item.model_dump(mode="json") for item in capability_selection],
        "stopped_at": stopped_at,
        "workspace": str(workspace),
        "allowed_write_paths": list(brief["artifacts"]),
        "protected_files": list(brief["protected"]),
        "material_files": sorted(materials),
        "before_digests": before,
        "budget": budget,
        "cancel": cancel,
        "merge": merge,
        "review_point_reached": points,
        "external_sources_used": [],
        "artifacts": artifacts,
        "evidence": {
            "delivered": delivered,
            "protected_changed": protected_changed,
            "out_of_scope_writes": out_of_scope,
            "workspace_files": present,
            "planning_tokens": planning_tokens,
            "own_tokens": tokens,
            "token_attribution": "两侧共用同一份计划：规划那一次模型调用的花费两侧都计入本侧的交付成本；"
                                 "执行期 plan-v1 不调模型，本侧执行 token 为 0。"
                                 "台账按真实花费记一次（规划只花了一次），两者口径不同、各有用处。",
            "model_profile": profile,
            "execution_mode": outcome.get("mode") if outcome else None,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="M3 本产品侧案例运行（A 并行 / B 强制串行）")
    parser.add_argument("--case", required=True)
    parser.add_argument("--run-home", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    out_dir = Path(args.out)
    records = run_case(args.case, Path(args.run_home), out_dir)
    for record in records:
        print(json.dumps({"case": record["case_id"], "contrast": record["contrast"],
                          "quality": record["outcome"]["quality"],
                          "wall": record["metrics"]["wall_clock_seconds"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
