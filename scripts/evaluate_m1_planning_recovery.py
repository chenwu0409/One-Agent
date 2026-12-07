"""Frozen planning-stage bounded recovery evaluation; --preflight is entirely offline.

The BATCH12 runtime stays read-only. A workspace copy is confirmed and planned in
isolation, so the real admitted draft is the only input and no request is sent
until the zero-network preflight has frozen the sources and the reservation.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
import uuid

CARRIED = 75975
HISTORICAL_BASE = 25607
CEILING = 500000
INPUT_BOUND = 53000
OUTPUT_CAP = 5000
FIXED_RESERVATION = INPUT_BOUND + OUTPUT_CAP
MAX_DISPATCHES = 2
MODEL_NAME = "MiniMax-M2.7-highspeed"
PROTOCOL = "docs/eval/one-agent-upgrade/M1/B05-PLANNING-RECOVERY-PROTOCOL.md"
FROZEN_REPORT = "docs/eval/one-agent-upgrade/M1/B05-LIVE-BATCH12.json"
PREFLIGHT_NAME = "B05-PLANNING-RECOVERY-PREFLIGHT.json"
LIVE_NAME = "B05-LIVE-PLANNING1.json"


def admission_kind(snapshot, wire_bytes):
    """Conservative gate before entering the product modelcall; no ledger mutation."""
    try:
        spent = snapshot["spent"]["total_tokens"]
        held = snapshot["reserved"]["total_tokens"]
        pending = snapshot["pending_calls"]
        unknown = snapshot["unknown_calls"]
        if any(type(v) is not int or v < 0 for v in (spent, held, pending, unknown)):
            return "control_unavailable"
    except (KeyError, TypeError):
        return "control_unavailable"
    if pending or unknown:
        return "control_unavailable"
    if type(wire_bytes) is not int or wire_bytes < 0:
        return "control_unavailable"
    if wire_bytes + 512 > INPUT_BOUND:
        return "context_exceeded"
    if spent + held + FIXED_RESERVATION > CEILING - CARRIED:
        return "budget_exhausted"
    return None


def reconcile_usage(snapshot, phases, baseline=None):
    """Compare independent HTTP receipts with the product ledger, never infer zero.

    The ledger of the reused task already carries the frozen intake call, so only
    the delta above the recorded baseline is compared with this run's receipts.
    """
    totals = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "calls": 0}
    for phase in phases:
        requests = phase.get("requests")
        if type(requests) is not int or requests not in (0, 1):
            return False
        if not requests:
            continue
        usage = phase.get("usage")
        if phase.get("http_status") != 200 or not isinstance(usage, dict):
            return False
        values = [usage.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens")]
        if any(type(v) is not int or v < 0 for v in values) or sum(values[:2]) != values[2]:
            return False
        for name, value in zip(("input_tokens", "output_tokens", "total_tokens"), values):
            totals[name] += value
        totals["calls"] += 1
    try:
        base = baseline or {}
        expected = {k: totals[k] + int(base.get(k, 0) or 0) for k in totals}
        return (type(snapshot["pending_calls"]) is int and snapshot["pending_calls"] == 0
                and type(snapshot["unknown_calls"]) is int and snapshot["unknown_calls"] == 0
                and all(type(snapshot["spent"][k]) is int and snapshot["spent"][k] == v
                        for k, v in expected.items()))
    except (KeyError, TypeError):
        return False


def measure(messages):
    """Serialize exactly like the product path, but never leave the process."""
    import httpx
    from langchain_openai import ChatOpenAI

    measured = {}

    def capture(request):
        measured.update(wire_bytes=len(request.content),
                        request_digest=hashlib.sha256(request.content).hexdigest())
        return httpx.Response(200, json={"id": "zero-network", "object": "chat.completion", "model": MODEL_NAME,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}})

    with httpx.Client(transport=httpx.MockTransport(capture)) as client:
        model = ChatOpenAI(model=MODEL_NAME, api_key="synthetic-measurement", base_url="https://offline.invalid/v1",
            temperature=0, max_tokens=OUTPUT_CAP, max_retries=0, streaming=False, http_client=client)
        model.bind(extra_body={"reasoning_split": True}).invoke(messages)
    return measured


def fingerprints(root, base):
    snapshot = json.loads((base / "B05-FILES.json").read_text(encoding="utf-8"))
    files = set(snapshot["files"]) | {"scripts/evaluate_m1_planning_recovery.py",
        "tests/test_evaluate_m1_planning_recovery.py", PROTOCOL, "requirements.lock.txt",
        "config/models.yaml", "config/budgets.yaml"}
    result = {}
    for name in sorted(files):
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise RuntimeError("source path escaped repository")
        result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def state_digests(state_dir):
    directory = Path(state_dir)
    return {item.name: hashlib.sha256(item.read_bytes()).hexdigest()
            for item in sorted(directory.iterdir()) if item.is_file()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--preflight", action="store_true")
    modes.add_argument("--run", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    base = root / "docs/eval/one-agent-upgrade/M1"
    output = base / (PREFLIGHT_NAME if args.preflight else LIVE_NAME)
    preflight_path = base / PREFLIGHT_NAME
    if output.exists():
        parser.error("existing result must be reconciled; never overwrite or rerun")
    frozen_path = root / FROZEN_REPORT
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    if (not frozen.get("admitted") or not frozen.get("usage_known")
            or frozen.get("new_total_tokens") != CARRIED
            or frozen.get("overall_total_tokens") != HISTORICAL_BASE + CARRIED):
        parser.error("frozen BATCH12 actual usage requires reconciliation")
    if any(int(p.stem.removeprefix("B05-LIVE-PLANNING")) > 1 for p in base.glob("B05-LIVE-PLANNING*.json")):
        parser.error("newer live evidence exists; inspect it first")
    identities = fingerprints(root, base)
    frozen_root = Path(frozen["runtime_root"])
    frozen_state = frozen_root / "runtime" / "state"
    if not frozen_state.is_dir():
        parser.error("frozen BATCH12 runtime state is missing")
    source_before = state_digests(frozen_state)

    key = "synthetic-measurement"
    endpoint = "https://offline.invalid/v1"
    if args.run:
        from apcore.credentials import effective_credential
        from apcore.settings import get_settings
        credential = effective_credential("minimax")
        key = credential.api_key or get_settings().minimax_api_key
        endpoint = (credential.base_url or get_settings().minimax_base_url).rstrip("/")
        if not key.startswith("sk-cp-") or endpoint != "https://api.minimax.chat/v1":
            parser.error("inspected Token Plan credential/endpoint unavailable")

    artifacts = Path(os.environ["USERPROFILE"]) / "Documents" / "Codex" / "oneagent-eval" / ("planning1-" + uuid.uuid4().hex)
    artifacts.mkdir(parents=True)
    shutil.copytree(frozen_root / "runtime", artifacts / "runtime")
    if source_before != state_digests(frozen_state):
        raise RuntimeError("frozen BATCH12 source changed while copying")
    os.environ["AP_HOME"] = str(artifacts / "runtime")
    os.environ["AP_TRACE"] = "0"
    os.environ["AP_MAEF_OFFLINE"] = "1"

    from apcore import budget, models, modelcall, preauth
    from apcore.capabilities import default_registry
    from apcore.sdk.client import LocalClient
    from apcore.settings import get_settings, load_budgets_config
    from apcore.tasks.api_models import ConfirmDraftRequest, CreatePlanningJobRequest
    from apcore.tasks.intake_sessions import get_session
    from apcore.tasks.planner import _planning_payload
    from apcore.tasks.proposal_attempts import PlanningAdapter, _attempts
    from apcore.tasks.store import TaskStore

    get_settings.cache_clear()
    cfg = load_budgets_config()
    cfg["limits"]["task_budget"] = {"max_total_tokens": CEILING - CARRIED}
    cfg["budgets"]["m27"]["output_reserve"] = OUTPUT_CAP
    spec = models.register_runtime_model(model=MODEL_NAME, base_url=endpoint, api_key=key,
        provider_key="minimax", context_window=INPUT_BOUND, max_output=OUTPUT_CAP)
    client = LocalClient()
    store = TaskStore()

    draft_id = frozen["draft"]["draft_id"]
    session = get_session(store, frozen["ticket"]["session_id"])
    session_project = session.project_id
    task = client.confirm_intake_draft(draft_id, ConfirmDraftRequest(
        client_request_id="planning1-confirm", title="BATCH12 real draft planning control",
        project_id=session_project))
    revision = store.get_revision(task.current_revision_id)
    payload = _planning_payload(revision, default_registry())
    measured = measure(payload)
    initial = budget.snapshot(task.task_id)
    admitted = admission_kind(initial, measured["wire_bytes"]) is None
    baseline_spent = dict(initial["spent"])

    record = {"status": "preflight_complete" if args.preflight else "prepared",
        "mode": "planning_only_one_correction", "model": MODEL_NAME, "temperature": 0,
        "input_bound": INPUT_BOUND, "output_cap": OUTPUT_CAP, "fixed_reservation": FIXED_RESERVATION,
        "max_dispatches": MAX_DISPATCHES, "carried_current_tokens": CARRIED,
        "historical_base": HISTORICAL_BASE, "authorized_ceiling": CEILING,
        "remaining_before": CEILING - CARRIED, "frozen_report": FROZEN_REPORT,
        "frozen_report_digest": hashlib.sha256(frozen_path.read_bytes()).hexdigest(),
        "draft_id": draft_id, "task_id": task.task_id, "revision_id": task.current_revision_id,
        "source_identities": identities, "first_measurement": measured, "admitted": admitted,
        "baseline_spent": baseline_spent,
        "runtime_root": str(artifacts), "phases": [], "new_total_tokens": CARRIED,
        "overall_total_tokens": HISTORICAL_BASE + CARRIED, "actual_new_tokens": 0, "usage_known": True,
        "quality_score": None, "cost_cny": None, "supervision_seconds": None,
        "independent_review": "not_performed", "m1_status": "not_accepted", "human_acceptance": None}

    def save():
        data = json.dumps(record, ensure_ascii=False, indent=2)
        if args.run and key in data:
            raise RuntimeError("secret in evidence")
        pending = output.with_suffix(".pending.json")
        pending.write_text(data + "\n", encoding="utf-8")
        os.replace(pending, output)

    with output.open("x", encoding="utf-8") as marker:
        marker.write("{}\n")
    save()
    if args.preflight:
        print(json.dumps({"mode": "preflight", "admitted": admitted, "provider_requests": 0,
            "wire_bytes": measured["wire_bytes"], "fixed_reservation": FIXED_RESERVATION,
            "remaining": CEILING - CARRIED, "task_id": task.task_id}, ensure_ascii=False))
        return int(not admitted)

    previous = json.loads(preflight_path.read_text(encoding="utf-8"))
    if previous["source_identities"] != identities:
        parser.error("preflight source identity differs")
    if previous["first_measurement"]["wire_bytes"] != measured["wire_bytes"]:
        parser.error("planning payload size differs from the frozen preflight")
    if not previous.get("admitted"):
        parser.error("preflight was not admitted")

    archive = artifacts / "sources"
    for name, digest in identities.items():
        data = (root / name).read_bytes()
        if key.encode() in data:
            raise RuntimeError("secret in source archive")
        target = (archive / name).resolve()
        if not target.is_relative_to(archive.resolve()):
            raise RuntimeError("archive path escaped root")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        if hashlib.sha256(data).hexdigest() != digest:
            raise RuntimeError("source changed before archive")

    import httpx
    from langchain_openai import ChatOpenAI
    original_ctor = ChatOpenAI
    original_call = modelcall.call_model
    current = None
    started = time.monotonic()

    def guard(request):
        if (current is None or current["requests"] or str(request.url) != endpoint + "/chat/completions"
                or hashlib.sha256(request.content).hexdigest() != current["request_digest"]):
            raise RuntimeError("request differs from its frozen measurement")
        snapshot = budget.snapshot(task.task_id)
        if snapshot["unknown_calls"] or snapshot["spent"]["total_tokens"] + snapshot["reserved"]["total_tokens"] > CEILING - CARRIED:
            raise RuntimeError("aggregate reservation exceeds authorized allowance")
        current["requests"] = 1
        current["status"] = "dispatched_usage_unknown"
        save()

    def received(response):
        response.read()
        current["http_status"] = response.status_code
        if response.status_code == 200:
            data = response.json()
            current["response_model"] = data.get("model")
            current["usage"] = data.get("usage")
            choices = data.get("choices", [])
            current["finish_reason"] = choices[0].get("finish_reason") if choices else None
        save()

    grant = preauth.register(scope=["model." + spec.key], max_calls=MAX_DISPATCHES,
        expires_at=(datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
        source="user-approved cumulative 500000 token ceiling; frozen planning-stage max two dispatches",
        granted_by="user")
    record["task"] = task.model_dump(mode="json")
    record["revision"] = revision.model_dump(mode="json")
    save()
    with httpx.Client(timeout=60, follow_redirects=False, trust_env=False,
            event_hooks={"request": [guard], "response": [received]}) as live:
        def factory(**kwargs):
            return original_ctor(**{**kwargs, "http_client": live, "temperature": 0, "timeout": 60, "max_retries": 0})

        def bounded_call(**kwargs):
            nonlocal current
            if len(record["phases"]) >= MAX_DISPATCHES:
                raise RuntimeError("third evaluation dispatch forbidden")
            if kwargs["budget_task_id"] != task.task_id or kwargs["key"] != spec.key:
                raise RuntimeError("model/task identity changed")
            if fingerprints(root, base) != identities:
                raise RuntimeError("source changed")
            wire = measure(kwargs["payload"])
            current = {"sequence": len(record["phases"]) + 1, **wire,
                "input_upper_bound": wire["wire_bytes"] + 512, "fixed_reservation": FIXED_RESERVATION,
                "requests": 0, "status": "measured"}
            record["phases"].append(current)
            save()
            snapshot = budget.snapshot(task.task_id)
            kind = admission_kind(snapshot, wire["wire_bytes"])
            if any(p.get("response_model") not in (None, MODEL_NAME) for p in record["phases"]):
                kind = "control_unavailable"
            if kind:
                current["status"] = "not_dispatched_control"
                current["kind"] = kind
                save()
                return modelcall.CallOutcome(ok=False, kind=kind, dispatch_state="not_dispatched")
            print(json.dumps({"phase": current["sequence"], "status": "admitted",
                "already_spent": snapshot["spent"]["total_tokens"]}), flush=True)
            outcome = original_call(**kwargs)
            current["kind"] = outcome.kind
            current["status"] = "known_result" if outcome.ok else "controlled_result"
            current["after_tokens"] = budget.snapshot(task.task_id)["spent"]["total_tokens"] - baseline_spent["total_tokens"]
            save()
            return outcome

        models.ChatOpenAI = factory
        modelcall.call_model = bounded_call
        try:
            record["status"] = "running"
            save()
            ticket = client.create_planning_job(task.task_id, CreatePlanningJobRequest(
                client_request_id="one-owner", expected_revision_id=task.current_revision_id,
                preauth_id=grant.id, model_key=spec.key, proposal_recovery="one_correction"))
            record["ticket"] = ticket.model_dump(mode="json")
            job = client.get_planning_job(ticket.job_id)
            record["planning_job"] = job.model_dump(mode="json")
            if job.plan_id:
                record["plan"] = client.get_task_plan(job.plan_id).model_dump(mode="json")
            with store._connection() as conn:
                attempts = _attempts(conn, PlanningAdapter().read(store, ticket.job_id, conn))
            record["proposal_attempts"] = [a.model_dump(mode="json", exclude={"input_messages", "response_text"})
                                            for a in attempts]
            record["correction_effect"] = (
                "not_needed" if len(attempts) == 1 and attempts[0].status == "admitted" else
                "invalid_then_admitted" if len(attempts) == 2 and attempts[0].status == "invalid" and attempts[1].status == "admitted" else
                "not_demonstrated")
            record["status"] = "completed_with_recorded_result"
        except Exception as exc:
            record["status"] = "stopped"
            record["error_type"] = type(exc).__name__
        finally:
            models.ChatOpenAI = original_ctor
            modelcall.call_model = original_call
            snapshot = budget.snapshot(task.task_id)
            record["budget_snapshot"] = snapshot
            record["actual_new_tokens"] = snapshot["spent"]["total_tokens"] - baseline_spent["total_tokens"]
            record["new_total_tokens"] = CARRIED + record["actual_new_tokens"]
            record["overall_total_tokens"] = HISTORICAL_BASE + record["new_total_tokens"]
            record["usage_known"] = reconcile_usage(snapshot, record["phases"], baseline_spent)
            record["known_minimum_tokens"] = record["actual_new_tokens"]
            record["reserved_unknown_tokens"] = snapshot["reserved"]["total_tokens"]
            record["reservation_bounds_observed"] = all(
                p.get("usage", {}).get("prompt_tokens", 0) <= INPUT_BOUND
                and p.get("usage", {}).get("completion_tokens", 0) <= OUTPUT_CAP
                for p in record["phases"] if isinstance(p.get("usage"), dict))
            record["elapsed_seconds"] = round(time.monotonic() - started, 3)
            record["source_identities_unchanged"] = fingerprints(root, base) == identities
            record["frozen_source_unchanged"] = source_before == state_digests(frozen_state)
            if not record["usage_known"]:
                record["status"] = "stopped_usage_unresolved"
            elif not record["reservation_bounds_observed"]:
                record["status"] = "stopped_provider_bounds_exceeded"
            if any(p.get("response_model") not in (None, MODEL_NAME) for p in record["phases"]):
                record["status"] = "stopped_model_identity_changed"
            save()
    print(json.dumps({"status": record["status"], "actual_new_tokens": record["actual_new_tokens"],
        "new_total_tokens": record["new_total_tokens"], "usage_known": record["usage_known"],
        "correction_effect": record.get("correction_effect"),
        "planning_status": (record.get("planning_job") or {}).get("status")}, ensure_ascii=False), flush=True)
    return int(record["status"].startswith("stopped"))


if __name__ == "__main__":
    raise SystemExit(main())
