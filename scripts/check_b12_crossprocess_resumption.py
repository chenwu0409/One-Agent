"""Cross-process resumption of a real admitted draft, plus zero-network planning measurement.

The frozen BATCH12 runtime stays read-only. A workspace copy is opened by a fresh
interpreter, so the durable state alone has to carry the attempt, the draft and the
budget identity. No provider request is ever sent: the model factory fails loudly
if the recovery path tries to dispatch, and the planning payload is measured
through a MockTransport.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

REPORT_NAME = "B05-CROSSPROCESS-RESUMPTION.json"
CEILING = 500000
CARRIED = 75975
INPUT_BOUND = 20000
PLANNING_OUTPUT_CAP = 5000
MEASURE_MODEL = "MiniMax-M2.7-highspeed"
MEASURE_KEY = "minimax:MiniMax-M2.7-highspeed"
BATCH12_LEDGER_CAP = 27346
BATCH12_SPENT_TOTAL = 3321


def canonical(value):
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def file_digest(path):
    target = Path(path)
    if not target.exists():
        return None
    return hashlib.sha256(target.read_bytes()).hexdigest()


def state_digests(state_dir):
    directory = Path(state_dir)
    return {item.name: file_digest(item) for item in sorted(directory.iterdir()) if item.is_file()}


def measure_wire(messages):
    """Serialize exactly like the product path, but never leave the process."""
    import httpx
    from langchain_openai import ChatOpenAI
    from apcore import models

    captured = {}

    def capture(request):
        captured["wire_bytes"] = len(request.content)
        captured["request_digest"] = hashlib.sha256(request.content).hexdigest()
        return httpx.Response(200, json={"id": "zero-network", "object": "chat.completion",
            "model": MEASURE_MODEL,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}})

    spec = models.register_runtime_model(model=MEASURE_MODEL, provider_key="minimax",
        base_url="https://offline.invalid/v1", api_key="synthetic-measurement",
        context_window=INPUT_BOUND, max_output=PLANNING_OUTPUT_CAP)
    with httpx.Client(transport=httpx.MockTransport(capture)) as client:
        model = ChatOpenAI(model=MEASURE_MODEL, api_key="synthetic-measurement",
            base_url="https://offline.invalid/v1", temperature=0, max_tokens=PLANNING_OUTPUT_CAP,
            max_retries=0, streaming=False, http_client=client)
        models.structured_model(spec.key, model).invoke(messages)
    return captured


def fingerprint(store):
    with store._connection() as conn:
        records = conn.execute("SELECT id,kind,task_id FROM records ORDER BY id").fetchall()
        events = conn.execute("SELECT task_id,object_id,kind,created_at FROM events ORDER BY created_at").fetchall()
        sessions = conn.execute("SELECT session_id,data FROM intake_sessions ORDER BY session_id").fetchall()
        attempts = conn.execute("SELECT attempt_id,data FROM intake_attempts ORDER BY attempt_id").fetchall()
        drafts = conn.execute("SELECT draft_id,data FROM intake_drafts ORDER BY draft_id").fetchall()
    return {"records": len(records), "events": len(events), "sessions": len(sessions),
            "attempts": len(attempts), "drafts": len(drafts),
            "records_digest": canonical([list(row) for row in records]),
            "events_digest": canonical([list(row) for row in events]),
            "sessions_digest": canonical([list(row) for row in sessions]),
            "attempts_digest": canonical([list(row) for row in attempts]),
            "drafts_digest": canonical([list(row) for row in drafts])}


def run_child(home, expect):
    """跑一次跨进程续跑的「子进程」阶段。

    这一步要改三个环境变量（数据目录、关掉观测层、离线演练）。
    **改完必须还原**：回归里这一步是在**同一个进程**里被直接调用的，
    不还原就会把这个进程后面的行为一起改掉——
    曾经把 `AP_TRACE` 留在 `0` 上，导致后面依赖观测层的用例莫名其妙地失败
    （写不出 trace 文件）。还原后本进程的行为与进来时完全一致。
    """
    names = ("AP_HOME", "AP_TRACE", "AP_MAEF_OFFLINE")
    prior = {name: os.environ.get(name) for name in names}
    try:
        return _run_child(home, expect)
    finally:
        for name, value in prior.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        from apcore.settings import get_settings
        get_settings.cache_clear()


def _run_child(home, expect):
    os.environ["AP_HOME"] = str(home)
    os.environ["AP_TRACE"] = "0"
    os.environ["AP_MAEF_OFFLINE"] = "1"
    from apcore import modelcall
    from apcore.budget import snapshot as budget_snapshot
    from apcore.capabilities import default_registry
    from apcore.settings import get_settings
    from apcore.tasks.intake_sessions import get_attempt, get_session, run_attempt
    from apcore.tasks.planner import _planning_payload
    from apcore.tasks.store import TaskStore

    get_settings.cache_clear()
    store = TaskStore()
    checks = {}

    def check(name, ok, detail=None):
        checks[name] = bool(ok)
        if not ok:
            raise AssertionError(name + (" failed" if detail is None else " failed: " + str(detail)))

    calls = []

    def factory(key):
        calls.append(key)
        raise AssertionError("resumption must not dispatch a model")

    result = {"status": "completed", "checks": checks, "provider_requests": 0,
              "actual_new_tokens": 0, "model_dispatch_attempts": calls}

    session = get_session(store, expect["session_id"])
    check("session_exposes_confirmed_task_id", hasattr(session, "confirmed_task_id"))
    check("session_has_no_status_field", not hasattr(session, "status"))
    result["session"] = {"session_id": session.session_id, "version": session.version,
                         "reserved_task_id": session.reserved_task_id,
                         "confirmed_task_id_before": session.confirmed_task_id,
                         "current_attempt_id": session.current_attempt_id}

    attempt = get_attempt(store, expect["attempt_id"])
    check("attempt_recorded_with_draft", attempt.status == "recorded" and attempt.draft_id == expect["draft_id"])
    result["attempt"] = {"attempt_id": attempt.attempt_id, "status": attempt.status,
                         "draft_id": attempt.draft_id, "finished_at": attempt.finished_at.isoformat(),
                         "proposal_recovery": attempt.proposal_recovery}

    draft = store.get_draft(expect["draft_id"])
    check("draft_matches_frozen_report", canonical(draft.model_dump(mode="json")) == expect["draft_digest"])
    result["draft_digest"] = canonical(draft.model_dump(mode="json"))

    before = fingerprint(store)
    ledger_path = Path(home) / "state" / "task_budget.json"
    ledger_before = file_digest(ledger_path)
    budget_before = budget_snapshot(session.reserved_task_id)

    resumed = run_attempt(store, expect["attempt_id"], model_factory=factory)

    after = fingerprint(store)
    ledger_after = file_digest(ledger_path)
    budget_after = budget_snapshot(session.reserved_task_id)

    check("no_model_dispatch", not calls, calls)
    check("attempt_unchanged_after_resume", resumed.attempt_id == attempt.attempt_id
          and resumed.status == attempt.status and resumed.draft_id == attempt.draft_id
          and resumed.finished_at == attempt.finished_at)
    check("durable_state_unchanged", before == after)
    check("budget_ledger_unchanged", ledger_before == ledger_after)
    check("budget_snapshot_unchanged", budget_before == budget_after)
    result["state_fingerprint"] = {"before": before, "after": after}
    result["budget_before"] = budget_before
    result["budget_after"] = budget_after

    task = store.confirm_draft(expect["draft_id"], title="BATCH12 real draft cross-process confirmation",
        client_request_id="crossprocess-check-1", project_id=session.project_id)
    check("task_keeps_reserved_identity", task.task_id == session.reserved_task_id)
    again = store.confirm_draft(expect["draft_id"], title="BATCH12 real draft cross-process confirmation",
        client_request_id="crossprocess-check-1", project_id=session.project_id)
    check("confirmation_is_idempotent", again.task_id == task.task_id)
    task_rows = [record for record in store.list_tasks().items]
    check("confirmation_created_one_task", len(task_rows) == 1 and task_rows[0].task_id == task.task_id)
    confirmed = get_session(store, expect["session_id"])
    check("session_records_confirmed_task", confirmed.confirmed_task_id == task.task_id
          and confirmed.version == session.version + 1)
    result["confirmation"] = {"task_id": task.task_id, "revision_id": task.current_revision_id,
                              "session_version_after": confirmed.version,
                              "confirmed_task_id_after": confirmed.confirmed_task_id}

    original_call = modelcall.call_model

    def forbidden(**kwargs):
        raise AssertionError("measurement must not dispatch a provider request")

    modelcall.call_model = forbidden
    try:
        revision = store.get_revision(task.current_revision_id)
        payload = _planning_payload(revision, default_registry())
        measured = measure_wire(payload)
    finally:
        modelcall.call_model = original_call
    reservation = measured["wire_bytes"] + 512 + PLANNING_OUTPUT_CAP
    remaining_current = CEILING - CARRIED
    remaining_batch12 = BATCH12_LEDGER_CAP - BATCH12_SPENT_TOTAL
    check("planning_reservation_fits_current_ceiling", reservation <= remaining_current)
    result["planning_measurement"] = {"wire_bytes": measured["wire_bytes"],
        "request_digest": measured["request_digest"], "input_upper_bound": measured["wire_bytes"] + 512,
        "output_cap": PLANNING_OUTPUT_CAP, "reservation_total": reservation,
        "remaining_current_ceiling": remaining_current, "remaining_batch12_ledger": remaining_batch12,
        "fits_current_ceiling": reservation <= remaining_current,
        "fits_batch12_ledger": reservation <= remaining_batch12}
    result["provider_requests"] = 0
    result["actual_new_tokens"] = 0
    return result


def run_parent(root, base):
    report_path = base / REPORT_NAME
    if report_path.exists():
        raise SystemExit("existing report must be reconciled; never overwrite or rerun")
    prior_path = base / "B05-LIVE-BATCH12.json"
    prior = json.loads(prior_path.read_text(encoding="utf-8"))
    if not prior.get("admitted") or not prior.get("usage_known"):
        raise SystemExit("frozen report does not carry a known admitted result")
    if prior.get("actual_new_tokens") != BATCH12_SPENT_TOTAL or prior.get("new_total_tokens") != CARRIED:
        raise SystemExit("frozen actual usage does not match the reconciled total")
    newer = sorted(p.name for p in base.glob("B05-LIVE-BATCH*.json")
                    if int(p.stem.removeprefix("B05-LIVE-BATCH")) > 12)
    if newer:
        raise SystemExit("newer live evidence exists: " + ", ".join(newer))
    frozen_root = Path(prior["runtime_root"])
    frozen_state = frozen_root / "runtime" / "state"
    if not frozen_state.is_dir():
        raise SystemExit("frozen runtime state is missing")
    before = state_digests(frozen_state)
    work = Path(tempfile.mkdtemp(prefix="b12-crossprocess-", dir=str(root / "work")))
    copy_root = work / "runtime"
    shutil.copytree(frozen_root / "runtime", copy_root)
    if before != state_digests(frozen_state):
        raise SystemExit("frozen source changed while copying")
    expect = {"session_id": prior["ticket"]["session_id"], "attempt_id": prior["ticket"]["attempt_id"],
        "draft_id": prior["draft"]["draft_id"], "draft_digest": canonical(prior["draft"])}
    expect_path = work / "expectations.json"
    expect_path.write_text(json.dumps(expect, ensure_ascii=False), encoding="utf-8")
    environment = dict(os.environ)
    environment["AP_HOME"] = str(copy_root)
    environment["AP_TRACE"] = "0"
    environment["AP_MAEF_OFFLINE"] = "1"
    environment["PYTHONPATH"] = str(root / "src") + os.pathsep + environment.get("PYTHONPATH", "")
    completed = subprocess.run([sys.executable, str(root / "scripts" / "check_b12_crossprocess_resumption.py"),
        "--stage", "child", "--home", str(copy_root), "--expect", str(expect_path)],
        capture_output=True, text=True, env=environment, cwd=str(root))
    child = None
    if completed.stdout.strip():
        try:
            child = json.loads(completed.stdout.strip().splitlines()[-1])
        except json.JSONDecodeError:
            child = None
    after = state_digests(frozen_state)
    frozen_unchanged = before == after
    record = {"status": "completed" if completed.returncode == 0 and child else "failed",
        "mode": "offline_crossprocess_resumption_and_planning_measurement",
        "frozen_report": prior_path.name, "frozen_runtime_root": str(frozen_root),
        "frozen_source_digests_before": before, "frozen_source_digests_after": after,
        "frozen_source_unchanged": frozen_unchanged, "copy_root": str(copy_root),
        "child_returncode": completed.returncode, "child": child,
        "child_stderr": completed.stderr[-2000:] if completed.stderr else "",
        "carried_current_tokens": CARRIED, "authorized_ceiling": CEILING,
        "remaining_tokens": CEILING - CARRIED, "historical_base_tokens": prior["overall_total_tokens"] - CARRIED,
        "provider_requests": 0, "actual_new_tokens": 0,
        "quality_score": None, "cost_cny": None, "supervision_seconds": None,
        "independent_review": "not_performed", "human_acceptance": None, "m1_status": "not_accepted",
        "limits": ["Only the durable state of an already admitted real draft is replayed; no new interpretation quality is measured.",
            "The draft was never confirmed in the frozen runtime; confirmation happened in the workspace copy only.",
            "The planning measurement is a serialization projection, not a dispatched request and not a plan quality result.",
            "M1 acceptance, human acceptance and independent review remain outstanding."]}
    pending = report_path.with_suffix(".pending.json")
    pending.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(pending, report_path)
    print(json.dumps({"status": record["status"], "provider_requests": 0, "actual_new_tokens": 0,
        "frozen_source_unchanged": frozen_unchanged,
        "checks": (child or {}).get("checks", {}),
        "planning": (child or {}).get("planning_measurement", {})}, ensure_ascii=False))
    return 0 if record["status"] == "completed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("parent", "child"), default="parent")
    parser.add_argument("--home", default="")
    parser.add_argument("--expect", default="")
    args = parser.parse_args()
    if args.stage == "child":
        expect = json.loads(Path(args.expect).read_text(encoding="utf-8"))
        result = run_child(args.home, expect)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    root = Path(__file__).resolve().parents[1]
    return run_parent(root, root / "docs/eval/one-agent-upgrade/M1")


if __name__ == "__main__":
    raise SystemExit(main())
