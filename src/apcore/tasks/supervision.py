"""Persistent bounded supervision; only existing controlled runs may be continued."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import Field

from .. import budget, cancel, preauth, projects
from ..settings import get_settings
from .models import Record, RecoveryTicket, Run, RunProblem, RunStatus, StepAttempt, Task
from .store import Conflict, TaskStore


class SupervisionPolicy(Record):
    max_automatic_attempts: int = Field(default=3, ge=1, le=10, strict=True)
    max_same_signal_attempts: int = Field(default=2, ge=1, le=10, strict=True)


def runtime_policy() -> SupervisionPolicy:
    from ..settings import limits
    return SupervisionPolicy.model_validate(limits().get("task_supervision", {}))


class SupervisionObservation(Record):
    tick_id: str
    run_id: str
    run_version: int = Field(gt=0)
    observed_revision_id: str | None = None
    created_at: datetime
    signal_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: Literal["start", "resume", "wait", "reconcile", "replan", "verify", "needs_decision", "stopped", "unsupported"]
    reason_code: str
    automatic_attempts: int = Field(ge=0)
    same_signal_attempts: int = Field(ge=0)
    last_attempt_signal: str | None = None
    policy: SupervisionPolicy
    recovery_id: str | None = None


def _latest(conn, run_id):
    row = conn.execute("SELECT data FROM supervision_ticks WHERE run_id=? ORDER BY rowid DESC LIMIT 1", (run_id,)).fetchone()
    return SupervisionObservation.model_validate_json(row[0]) if row else None


def latest_observation(store: TaskStore, run_id: str) -> SupervisionObservation | None:
    with store._connection() as conn:
        store._get(conn, run_id, Run)
        return _latest(conn, run_id)


def _signal(conn, run, task, actions):
    rows = conn.execute("SELECT data FROM step_attempts WHERE run_id=? ORDER BY token", (run.run_id,)).fetchall()
    latest = {}
    for row in rows:
        attempt = StepAttempt.model_validate_json(row[0])
        latest[attempt.step_id] = attempt.status
    # Action receipts already represent success; rematerializing a StepAttempt is not new work.
    skipped = sorted(identity for identity, status in latest.items() if status == "skipped")
    values = [task.current_revision_id,
              [(a.action_id, a.state, a.args_digest, a.receipt_digest) for a in actions if a.state != "intent"], skipped]
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def _effective_grant(conn, run):
    from .ownership import effective_owned_grant
    grant=effective_owned_grant(conn,run)
    if grant is not None:return grant
    row = conn.execute("SELECT response_json FROM requests WHERE operation=? ORDER BY rowid DESC LIMIT 1",
                       ("recover_run:"+run.run_id,)).fetchone()
    return RecoveryTicket.model_validate_json(row[0]).preauth_id if row else run.execution_config.preauth_id


def _business_decision_state(store,run):
    """Recheck read evidence outside the supervisor write transaction."""
    if run.problem is None or run.problem.business_decision is None:
        return None
    try:
        from ..execution.tools import authorization_scope
        from ..verification.artifacts import capture
        decision=run.problem.business_decision
        action=store.get_action(run.problem.decision_action_id)
        expected=store.path.parent/"receipts"/(action.action_id+".json")
        if (action.run_id!=run.run_id or action.tool!="summarize_sales_csv" or action.state!="failed"
                or not action.receipt_ref or Path(action.receipt_ref).resolve()!=expected.resolve()):
            return "business_decision_evidence_unavailable"
        raw=expected.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=action.receipt_digest:
            return "business_decision_evidence_unavailable"
        receipt=json.loads(raw)
        if not isinstance(receipt,dict) or receipt.get("action_id")!=action.action_id or receipt.get("business_decision")!=decision.model_dump(mode="json"):
            return "business_decision_evidence_unavailable"
        reservations=[r for grant in preauth.list_preauths(include_revoked=True) for r in grant.reservations
            if r.get("id")==action.reservation_ref and r.get("preauth_id")==grant.id]
        if len(reservations)!=1 or reservations[0].get("state")!=preauth.SETTLED or reservations[0].get("outcome")!="failed" or reservations[0].get("action")!=authorization_scope(action):
            return "business_decision_evidence_unavailable"
        if run.execution_config is None:
            return "business_decision_evidence_unavailable"
        actual=capture(Path(run.execution_config.workspace),decision.path)
        if (actual.digest,actual.size_bytes)!=(decision.digest,decision.size_bytes):
            return "business_input_changed"
        return "known"
    except (OSError,ValueError,LookupError):
        return "business_decision_evidence_unavailable"


def _decision(store, conn, run, task, actions, grant_id, verification=None,business_state=None):
    if run.status == RunStatus.STOPPED or cancel.stop_requested(run.run_id) or cancel.stop_requested(run.task_id):
        return "stopped", "stop_requested"
    if task.current_revision_id != run.revision_id:
        return "replan", "requirements_changed"
    if run.status == RunStatus.ENDED:
        if verification is None:
            return "verify", "execution_ended_requires_verification"
        if verification.status == "recorded":
            if verification.verdict == "passed":
                return "verify", "predefined_checks_recorded"
            if verification.verdict == "failed":
                return "replan", "verification_failed"
            return "needs_decision", "independent_verification_required"
        if verification.status == "not_configured":
            return "verify", "verification_methods_missing"
        if verification.reason_code in {"action_reconciliation_required", "receipt_unavailable", "receipt_changed",
                "receipt_invalid", "reservation_reconciliation_required", "control_unavailable"}:
            return "reconcile", verification.reason_code
        return "replan", verification.reason_code
    if run.status == RunStatus.FAILED:
        return "replan", "execution_failed"
    if run.problem is not None and run.problem.business_decision is not None:
        if business_state=="known" and run.status==RunStatus.WAITING_DECISION:
            return "needs_decision",run.problem.code
        if business_state=="business_input_changed":
            return "replan",business_state
        return "reconcile","business_decision_evidence_unavailable"
    if run.executor_version != "plan-v1":
        return "unsupported", "executor_supervision_unavailable"
    if run.execution_config is None:
        return "wait", "explicit_execution_required"
    lease = conn.execute("SELECT expires_at FROM run_leases WHERE run_id=?", (run.run_id,)).fetchone()
    if run.status == RunStatus.RUNNING:
        if lease is None:
            return "reconcile", "execution_identity_missing"
        if datetime.fromisoformat(lease[0]) > store._now():
            return "wait", "execution_lease_active"
    if any(not ((a.state == "intent" and a.reservation_ref is None)
                or (a.state == "succeeded" and a.receipt_digest and a.reservation_ref)) for a in actions):
        return "reconcile", "action_reconciliation_required"
    code = run.problem.code if run.problem else ""
    if code in {"receipt_changed", "receipt_unavailable", "receipt_invalid", "artifact_changed", "artifact_unavailable",
                "step_inputs_changed", "step_inputs_invalid", "condition_or_dependency_unresolved", "requirements_uncovered",
                "recovery_configuration_unavailable", "file_path_denied"}:
        return "replan", code
    if code == "reservation_reconciliation_required":
        return "reconcile", code
    if run.status == RunStatus.WAITING_DECISION:
        return "needs_decision", code or "human_decision_required"
    project = projects.get_project(task.project_id) if task.project_id else None
    if project is None:
        return "replan", "project_unavailable"
    from ..workbench.artifacts import workspace_state

    state = workspace_state(project, create=True)
    if state is None or not state.path.is_dir():
        return "replan", "project_unavailable"
    root = state.path
    if not state.degraded and root.resolve() != Path(run.execution_config.workspace).resolve():
        return "replan", "project_workspace_changed"
    grant = preauth.get(grant_id)
    if grant is None or not grant.active:
        return "needs_decision", "authorization_unavailable"
    if not budget.check(run.task_id).get("allowed"):
        return "needs_decision", "task_budget_exhausted"
    return ("start", "configured_execution_pending") if run.status == RunStatus.QUEUED else ("resume", "safe_continuation_candidate")


def supervise_once(store: TaskStore, run_id: str, *, owner: str, lease_seconds: float = 300,
                    request_key: str | None = None, policy: SupervisionPolicy | None = None) -> SupervisionObservation:
    if store.path != get_settings().task_db_path.resolve():
        raise ValueError("supervision store is outside current tenant context")
    if not owner.strip() or (request_key is not None and not request_key.strip()):
        raise ValueError("supervisor owner and nonblank request identity are required")
    # Artifact IO must stay outside the write transaction. Replayed start/resume requests
    # return their original observation even when execution has ended since that request.
    with store._connection() as conn:
        replay = store._replay(conn, "supervise:"+run_id, request_key, "{}", SupervisionObservation)
        if replay is not None:
            return replay
        observed = store._get(conn, run_id, Run)
        from .ownership import effective_owned_grant
        if observed.status!=RunStatus.ENDED:effective_owned_grant(conn,observed)
    verification = None
    if observed.status == RunStatus.ENDED:
        from ..verification.automatic import verify_predefined_delivery
        verification = verify_predefined_delivery(store, run_id)
    business_state=_business_decision_state(store,observed)
    lease = None
    with store._connection(write=True) as conn:
        replay = store._replay(conn, "supervise:"+run_id, request_key, "{}", SupervisionObservation)
        if replay is not None:
            return replay
        run = store._get(conn, run_id, Run)
        task = store._get(conn, run.task_id, Task)
        previous = _latest(conn, run_id)
        locked_policy = previous.policy if previous else (policy or runtime_policy())
        actions = store._run_actions(conn, run)
        signal = _signal(conn, run, task, actions)
        grant_id = _effective_grant(conn, run) if run.execution_config and run.status!=RunStatus.ENDED else ""
        decision, reason = _decision(store, conn, run, task, actions, grant_id, verification,
            business_state if run.version==observed.version else None)
        attempts = previous.automatic_attempts if previous else 0
        same = previous.same_signal_attempts if previous else 0
        last_signal = previous.last_attempt_signal if previous else None
        tick_id, recovery_id = uuid4().hex, None
        if decision in ("start", "resume"):
            next_same = same + 1 if signal == last_signal else 1
            if attempts >= locked_policy.max_automatic_attempts:
                decision, reason = "needs_decision", "automatic_attempt_limit"
            elif next_same > locked_policy.max_same_signal_attempts:
                decision, reason = "needs_decision", "no_progress_limit"
            else:
                if decision == "start":
                    lease = store._claim_run(conn, run_id, owner, lease_seconds)
                else:
                    ticket, lease = store._claim_recovery(conn, run_id, run.version,
                        "supervision:"+tick_id, grant_id, owner, lease_seconds)
                    recovery_id = ticket.recovery_id
                attempts, same, last_signal = attempts + 1, next_same, signal
        if (lease is None and previous and previous.run_version == run.version and previous.observed_revision_id == task.current_revision_id and previous.signal_digest == signal
                and previous.decision == decision and previous.reason_code == reason):
            store._remember(conn, "supervise:"+run_id, request_key, "{}", previous)
            return previous
        observation = SupervisionObservation(tick_id=tick_id, run_id=run_id, run_version=run.version,
            observed_revision_id=task.current_revision_id,
            created_at=store._now(), signal_digest=signal, decision=decision, reason_code=reason,
            automatic_attempts=attempts, same_signal_attempts=same, last_attempt_signal=last_signal,
            policy=locked_policy, recovery_id=recovery_id)
        conn.execute("INSERT INTO supervision_ticks VALUES (?,?,?)", (tick_id, run_id, observation.model_dump_json()))
        conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                     (run.task_id, tick_id, "supervision."+decision, observation.created_at.isoformat()))
        store._remember(conn, "supervise:"+run_id, request_key, "{}", observation)
    if lease is not None:
        from .orchestrator import continue_plan
        try:
            continue_plan(store, lease, lease_seconds=lease_seconds, preauth_id=grant_id)
        except Exception:
            # Keep the observation as the actual decision; Run/Step contain execution results.
            current = store.get_run(run_id)
            if current.status == RunStatus.RUNNING:
                try:
                    store.block_run(lease, RunStatus.RECOVERING, RunProblem(code="supervision_execution_error"))
                except Conflict:
                    pass
    return observation
