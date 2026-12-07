"""Controlled single actions and an explicitly started supervision worker."""
from typing import Any
from pydantic import Field

from .. import preauth
from ..execution.tools import execute_action, ExecutionBlocked
from .models import Action, Record, Run, RunStatus
from .store import TaskStore, Conflict


def run_single_action(store: TaskStore, run_id: str, *, owner: str, lease_seconds: float,
                      operation_key: str, tool_name: str, args: dict[str, Any],
                      tools: dict[str, Any], preauth_id: str) -> Action:
    """Claim once, execute through the gateway, preserve unknown effects for recovery."""
    if store.get_run(run_id).executor_version != "single-action-v1":
        raise Conflict("run requires a different executor version")
    lease = store.claim_run(run_id, owner, lease_seconds)
    try:
        action = execute_action(store, lease, operation_key, tool_name, args,
                                tools=tools, preauth_id=preauth_id)
    except (ExecutionBlocked, preauth.PreAuthError):
        run = store.get_run(run_id)
        if run.status == RunStatus.RUNNING:
            store.transition(run_id, run.version, RunStatus.WAITING_DECISION)
        raise
    except Exception:
        # A dispatch/receipt/accounting write may have completed before failure.
        # Do not blindly requeue an operation with potentially external effects.
        run = store.get_run(run_id)
        if run.status == RunStatus.RUNNING:
            store.transition(run_id, run.version, RunStatus.RECOVERING)
        raise
    run = store.get_run(run_id)
    if run.status == RunStatus.RUNNING:
        if action.state == "succeeded":
            store.finish_run(lease, RunStatus.ENDED)
        else:
            store.transition(run_id, run.version, RunStatus.RECOVERING)
    return action


class WorkerCycle(Record):
    inspected: int
    automatic_attempts: int
    errors: tuple[str, ...]
    repair_cycles: int = 0
    review_automations: int = 0
    continuations: int = 0
    intake_lookups: int = Field(default=0,exclude_if=lambda value:value==0)


class WorkerReviewCursor(Record):
    cursor_id: str = "worker-review-scan-v1"
    after_automation_id: str


def _review_batch(store, count):
    from ..verification.automation_models import ReviewAutomation
    if count <= 0:
        return ()
    with store._connection(write=True) as conn:
        rows = conn.execute("SELECT data FROM records WHERE kind='ReviewAutomation' "
            "AND json_extract(data,'$.status')='active' AND json_extract(data,'$.continuation_id') IS NULL ORDER BY id").fetchall()
        configs = [ReviewAutomation.model_validate_json(row[0]) for row in rows]
        if not configs:
            return ()
        row = conn.execute("SELECT data FROM records WHERE id='worker-review-scan-v1' "
            "AND kind='WorkerReviewCursor'").fetchone()
        after = WorkerReviewCursor.model_validate_json(row[0]).after_automation_id if row else ""
        selected = ([item for item in configs if item.automation_id > after]+
                    [item for item in configs if item.automation_id <= after])[:count]
        cursor = WorkerReviewCursor(after_automation_id=selected[-1].automation_id)
        conn.execute("INSERT INTO records VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
            (cursor.cursor_id,"WorkerReviewCursor","",cursor.model_dump_json()))
        return tuple(selected)


def run_supervision_cycle(store: TaskStore, *, owner: str, limit: int = 25,
                          lease_seconds: float = 300) -> WorkerCycle:
    from datetime import datetime
    from ..settings import get_settings
    from .supervision import latest_observation, supervise_once
    from ..verification.automatic import get_automatic_verification
    if store.path != get_settings().task_db_path.resolve():
        raise ValueError("worker store is outside current tenant context")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("worker limit must be between 1 and 100")
    candidates, errors = [], []
    from .continuation import advance_continuation
    from .continuation_models import TaskContinuation, ContinuationCommand
    with store._connection() as conn:
        configured = [TaskContinuation.model_validate_json(r[0]) for r in conn.execute(
            "SELECT data FROM records WHERE kind='TaskContinuation' AND json_extract(data,'$.enabled')=1 "
            "AND json_extract(data,'$.disposition')='active' ORDER BY rowid")]
    continuation_count = 0
    for item in configured:
        if continuation_count >= limit:
            break
        if item.lease_expires_at is not None and item.lease_expires_at > store._now():
            continue
        try:
            advance_continuation(store,item.continuation_id,ContinuationCommand(
                client_request_id="worker:"+str(item.version),expected_version=item.version),owner=owner)
            continuation_count += 1
        except Conflict:
            continue  # Another worker may have claimed this exact observation.
        except Exception as exc:
            errors.append(type(exc).__name__)
    from .intake_lookup import worker_batch,advance_lookup
    lookup_count=0
    for identity in worker_batch(store,limit-continuation_count):
        try:
            advance_lookup(store,identity)
            lookup_count+=1
        except Exception as exc:errors.append(type(exc).__name__)
    remaining = limit - continuation_count - lookup_count
    with store._connection() as conn:
        rows = conn.execute("SELECT data FROM records WHERE kind='Run'").fetchall()
    for row in rows:
        try:
            run = Run.model_validate_json(row[0])
            if run.executor_version != "plan-v1" or run.execution_config is None:
                continue
            from .ownership import find_owner
            if find_owner(store,"run",run.run_id) is not None:
                continue
            previous = latest_observation(store, run.run_id)
            verification_pending = run.status == RunStatus.ENDED and get_automatic_verification(store, run.run_id) is None
            same_revision = previous is not None and previous.observed_revision_id == store.get_task(run.task_id).current_revision_id
            if previous is not None and previous.run_version == run.version and same_revision:
                if previous.decision in {"needs_decision", "replan"} and not verification_pending:
                    continue  # New explicit task/run facts are needed before these can change.
                if run.status == RunStatus.RUNNING and previous.reason_code == "execution_lease_active":
                    with store._connection() as conn:
                        row = conn.execute("SELECT expires_at FROM run_leases WHERE run_id=?", (run.run_id,)).fetchone()
                    if row and datetime.fromisoformat(row[0]) > store._now():
                        continue
            if run.status in {RunStatus.ENDED, RunStatus.FAILED, RunStatus.STOPPED} and previous is not None and same_revision:
                if previous.run_version == run.version and not verification_pending:
                    continue
            priority = 1 if previous and previous.decision in {"wait", "reconcile"} else 0
            candidates.append((priority, run))
        except Exception as exc:
            errors.append(type(exc).__name__)
    candidates.sort(key=lambda item: (item[1].status in {RunStatus.ENDED, RunStatus.FAILED, RunStatus.STOPPED}, item[0], item[1].created_at, item[1].run_id))
    inspected, attempts = 0, 0
    for _, run in candidates[:remaining]:
        try:
            observation = supervise_once(store, run.run_id, owner=owner, lease_seconds=lease_seconds)
            inspected += 1
            attempts += int(observation.decision in {"start", "resume"})
        except Exception as exc:
            errors.append(type(exc).__name__)
    from .repair import RepairCycle, advance_cycle
    with store._connection() as conn:
        rows = conn.execute("SELECT data FROM records WHERE kind='RepairCycle' ORDER BY rowid").fetchall()
    repair_inspected = 0
    for row in rows:
        if inspected + repair_inspected >= remaining:
            break
        try:
            cycle = RepairCycle.model_validate_json(row[0])
            if cycle.continuation_id is not None:
                continue
            if cycle.status not in {"active", "planning", "executing"}:
                continue
            before = latest_observation(store, cycle.current_run_id)
            updated = advance_cycle(store, cycle.cycle_id, owner=owner)
            after = latest_observation(store, updated.current_run_id)
            attempts += max(0, (after.automatic_attempts if after else 0) - (before.automatic_attempts if before else 0))
            repair_inspected += 1
        except Exception as exc:
            errors.append(type(exc).__name__)
    from ..verification.automation import advance_automation
    review_inspected = 0
    for config in _review_batch(store,remaining-inspected-repair_inspected):
        try:
            advance_automation(store,config.automation_id)
            review_inspected += 1
        except Exception as exc:
            errors.append(type(exc).__name__)
    return WorkerCycle(inspected=inspected, automatic_attempts=attempts, errors=tuple(errors),
        repair_cycles=repair_inspected,review_automations=review_inspected,continuations=continuation_count,intake_lookups=lookup_count)


def main() -> int:
    import argparse
    import math
    from threading import Event
    from uuid import uuid4
    from ..tenancy import tenant_scope
    parser = argparse.ArgumentParser(description="Supervise already configured local task runs.")
    parser.add_argument("--once", action="store_true", help="Run one cycle and exit")
    parser.add_argument("--tenant", default="default")
    parser.add_argument("--poll-seconds", type=float, default=2)
    parser.add_argument("--limit", type=int, default=25)
    args = parser.parse_args()
    if not math.isfinite(args.poll_seconds) or args.poll_seconds < 0.1 or not 1 <= args.limit <= 100:
        parser.error("poll-seconds must be finite and >=0.1; limit must be 1..100")
    owner = "worker:" + uuid4().hex
    try:
        with tenant_scope(args.tenant):
            store = TaskStore()
            while True:
                result = run_supervision_cycle(store, owner=owner, limit=args.limit)
                print(result.model_dump_json(), flush=True)
                if args.once:
                    return 1 if result.errors else 0
                Event().wait(args.poll_seconds)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
