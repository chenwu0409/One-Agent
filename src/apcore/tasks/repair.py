"""Explicitly configured, persistent repair rounds over the existing controlled runtime."""
from datetime import datetime
import json
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import Field, model_validator

from .. import cancel, preauth, projects
from ..settings import get_settings, limits
from ..verification.automatic import get_automatic_verification, verify_predefined_delivery, _action_reason
from .api_models import CreatePlanningJobRequest, CreateRepairCycleRequest, ResumeRepairCycleRequest
from .models import ExecutionConfig, Record, Run, RunStatus, Task
from .planning_jobs import PlanningJob, _create_job, _get as _get_job, _event as _job_event, get_job, run_job, reconcile_job
from .repair_evidence import load_repair_evidence
from .store import Conflict, TaskStore


class RepairPolicy(Record):
    max_rounds: int = Field(default=2, ge=1, le=5, strict=True)


class RepairTicket(Record):
    cycle_id: str
    root_run_id: str
    task_id: str
    revision_id: str


class RepairAttempt(Record):
    attempt_id: str
    sequence: int = Field(gt=0)
    source_run_id: str
    source_delivery_id: str
    source_manifest_digest: str
    planning_job_id: str
    plan_id: str | None = None
    run_id: str | None = None
    result_delivery_id: str | None = None
    status: Literal["planning", "executing", "passed", "failed", "unknown"]
    created_at: datetime
    finished_at: datetime | None = None


CycleReason = Literal["configured", "repair_planning", "planning_result_pending", "planning_unavailable",
    "repair_execution", "predefined_checks_recorded", "verification_failed", "verification_unavailable",
    "repair_attempt_limit", "stop_requested", "requirements_changed", "project_unavailable",
    "project_workspace_changed", "capability_scope_changed", "execution_requires_decision",
    "action_reconciliation_required", "repair_evidence_unavailable", "task_has_unfinished_work", "resumed_after_decision", "continuation_requires_decision"]


class RepairBlocker(Record):
    kind: Literal["run", "planning_job"]
    object_id: str
    status: Literal["queued", "running", "waiting_decision", "recovering"]
    version: int | None = Field(default=None, gt=0)


class RepairCycle(RepairTicket):
    continuation_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    schema_version: Literal[1] = 1
    version: int = Field(gt=0)
    current_run_id: str
    model_key: str
    planning_preauth_id: str
    dry: bool
    execution_config: ExecutionConfig
    policy: RepairPolicy
    status: Literal["active", "planning", "executing", "verified", "needs_decision", "canceled"]
    reason_code: CycleReason
    attempts: tuple[RepairAttempt, ...] = ()
    blocked_phase: Literal["active", "planning", "executing"] | None = None
    blocked_run_version: int | None = Field(default=None, gt=0)
    blockers: tuple[RepairBlocker, ...] = ()
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def bounded_history(self):
        if len(self.attempts) > self.policy.max_rounds or [a.sequence for a in self.attempts] != list(range(1, len(self.attempts)+1)):
            raise ValueError("repair attempts must preserve bounded sequence")
        if self.status in {"planning", "executing", "verified"} and not self.attempts:
            raise ValueError("repair phase requires an actual attempt")
        if self.status == "verified" and (self.attempts[-1].status != "passed" or not self.attempts[-1].result_delivery_id):
            raise ValueError("verified repair requires actual passed delivery")
        return self


def _context(store):
    if store.path != get_settings().task_db_path.resolve():
        raise ValueError("repair store is outside current tenant context")


def get_cycle(store: TaskStore, cycle_id: str) -> RepairCycle:
    _context(store)
    with store._connection() as conn:
        return store._get(conn, cycle_id, RepairCycle)


def list_cycles(store: TaskStore, task_id: str) -> tuple[RepairCycle, ...]:
    _context(store)
    with store._connection() as conn:
        store._get(conn, task_id, Task)
        rows = conn.execute("SELECT data FROM records WHERE kind='RepairCycle' AND task_id=? ORDER BY rowid DESC LIMIT 50", (task_id,)).fetchall()
        return tuple(RepairCycle.model_validate_json(row[0]) for row in rows)


def _put(store, conn, cycle):
    conn.execute("INSERT INTO records VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
        (cycle.cycle_id, "RepairCycle", cycle.task_id, cycle.model_dump_json()))
    conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
        (cycle.task_id, cycle.cycle_id, "repair."+cycle.status, cycle.updated_at.isoformat()))


def _updated(store, cycle, **changes):
    return RepairCycle.model_validate({**cycle.model_dump(), **changes,
        "version":cycle.version+1, "updated_at":store._now()})


def _state_reason(store, cycle):
    task = store.get_task(cycle.task_id)
    if cancel.stop_requested(cycle.task_id) or cancel.stop_requested(cycle.root_run_id):
        return "stop_requested"
    if task.current_revision_id != cycle.revision_id:
        return "requirements_changed"
    from .ownership import assert_revision_owner
    try:
        with store._connection() as conn:
            assert_revision_owner(conn,cycle.task_id,cycle.revision_id,cycle.continuation_id)
            if cycle.continuation_id is not None:
                from .continuation_models import TaskContinuation
                from .continuation import _guard
                parent=store._get(conn,cycle.continuation_id,TaskContinuation)
                if parent.repair_cycle_id!=cycle.cycle_id or _guard(store,parent) is not None:
                    return "continuation_requires_decision"
    except Conflict:
        return "continuation_requires_decision"
    project = projects.get_project(task.project_id) if task.project_id else None
    if project is None:
        return "project_unavailable"
    from ..workbench.artifacts import workspace_state

    state = workspace_state(project, create=True)
    if state is None:
        return "project_unavailable"
    root = state.path
    if not root.is_dir():
        return "project_unavailable"
    if not state.degraded and root.resolve() != Path(cycle.execution_config.workspace).resolve():
        return "project_workspace_changed"
    return None


def _prepare_cycle(store,run_id,request,*,continuation_id=None):
    _context(store)
    run = store.get_run(run_id)
    from .ownership import assert_revision_owner
    with store._connection() as conn:
        assert_revision_owner(conn,run.task_id,run.revision_id,continuation_id)
    result = get_automatic_verification(store, run_id)
    if (run.executor_version != "plan-v1" or run.execution_config is None or result is None
            or result.status != "recorded" or result.verdict != "failed"):
        raise Conflict("repair cycle requires configured plan execution and actual failed verification")
    if not set(run.execution_config.tool_names) <= {"read_file", "write_file", "read_file_chunk", "summarize_sales_csv"}:
        raise Conflict("repair execution capability is unsupported")
    load_repair_evidence(store, run.task_id, run.revision_id, result.delivery_id)
    from ..models import get_spec
    try:
        get_spec(request.model_key)
    except KeyError as exc:
        raise ValueError("repair model is not registered") from exc
    grant = preauth.get(request.planning_preauth_id)
    if grant is None or not grant.active or not any(preauth.scope_matches(scope, "model."+request.model_key) for scope in grant.scope):
        raise Conflict("repair requires an effective explicit model authorization")
    policy = RepairPolicy.model_validate(limits().get("task_repair", {}))
    return run,policy


def _commit_cycle(store,conn,run_id,request,run,policy,*,continuation_id=None):
    operation="repair_cycle:"+run_id
    payload=json.dumps(request.model_dump(mode="json",exclude={"client_request_id"}),sort_keys=True)
    old = store._replay(conn, operation, request.client_request_id, payload, RepairTicket)
    if old is not None:
        return old
    from .ownership import assert_revision_owner
    assert_revision_owner(conn,run.task_id,run.revision_id,continuation_id)
    task = store._get(conn, run.task_id, Task)
    if task.current_revision_id != run.revision_id:
        raise Conflict("repair requirements changed")
    rows = conn.execute("SELECT data FROM records WHERE kind='RepairCycle' AND task_id=?", (run.task_id,)).fetchall()
    if any(RepairCycle.model_validate_json(row[0]).revision_id == run.revision_id for row in rows):
        raise Conflict("task revision already has a repair cycle; attempts cannot be reset")
    from .supervision import _effective_grant
    execution_config = run.execution_config.model_copy(update={"preauth_id":_effective_grant(conn, run)})
    if continuation_id is not None:
        from .continuation_models import TaskContinuation
        parent=store._get(conn,continuation_id,TaskContinuation)
        if (parent.run_id!=run_id or parent.policy.max_repair_rounds<=0 or
                (parent.policy.planning_model_key,parent.effective_policy().planning_grant_ref,parent.policy.dry,parent.workspace)!=
                (request.model_key,request.planning_preauth_id,request.dry,execution_config.workspace)):
            raise Conflict("repair continuation scope differs from request")
        policy=RepairPolicy(max_rounds=min(policy.max_rounds,parent.policy.max_repair_rounds))
        execution_config=execution_config.model_copy(update={"tool_names":tuple(sorted(
            value.rsplit("@",1)[0] for value in parent.policy.allowed_capabilities))})
    now = store._now()
    cycle = RepairCycle(continuation_id=continuation_id,cycle_id=uuid4().hex, root_run_id=run_id, task_id=run.task_id, revision_id=run.revision_id,
        version=1, current_run_id=run_id, model_key=request.model_key, planning_preauth_id=request.planning_preauth_id,
        dry=request.dry, execution_config=execution_config, policy=policy, status="active", reason_code="configured",
        created_at=now, updated_at=now)
    _put(store, conn, cycle)
    ticket = RepairTicket.model_validate(cycle.model_dump(include=set(RepairTicket.model_fields)))
    store._remember(conn, operation, request.client_request_id, payload, ticket)
    return ticket


def create_cycle(store: TaskStore, run_id: str, request: CreateRepairCycleRequest) -> RepairTicket:
    _context(store)
    operation="repair_cycle:"+run_id
    payload=json.dumps(request.model_dump(mode="json",exclude={"client_request_id"}),sort_keys=True)
    with store._connection() as conn:
        replay=store._replay(conn,operation,request.client_request_id,payload,RepairTicket)
        if replay is not None:return replay
    run,policy=_prepare_cycle(store,run_id,request)
    with store._connection(write=True) as conn:
        return _commit_cycle(store,conn,run_id,request,run,policy)


def _stop_owned_work(store, conn, cycle):
    if not cycle.attempts:
        return
    attempt = cycle.attempts[-1]
    job = _get_job(conn, attempt.planning_job_id)
    if job.status == "running":
        stopped = job.model_copy(update={"status":"canceled", "detail":"repair_cycle_stopped", "finished_at":store._now()})
        conn.execute("UPDATE planning_jobs SET data=? WHERE job_id=?", (stopped.model_dump_json(), job.job_id))
        _job_event(store, conn, stopped, "planning.canceled")
    if attempt.run_id:
        run = store._get(conn, attempt.run_id, Run)
        if run.status not in {RunStatus.ENDED, RunStatus.FAILED, RunStatus.STOPPED}:
            store._put(conn, run.model_copy(update={"status":RunStatus.STOPPED,"version":run.version+1}), "run.stopped")


def _stop_cycle(store,conn,cycle_id):
    cycle = store._get(conn, cycle_id, RepairCycle)
    if cycle.status in {"canceled", "verified"}:
        return cycle
    _stop_owned_work(store, conn, cycle)
    updated = _updated(store, cycle, status="canceled", reason_code="stop_requested")
    _put(store, conn, updated)
    return updated


def stop_cycle(store: TaskStore, cycle_id: str) -> RepairCycle:
    _context(store)
    with store._connection(write=True) as conn:
        return _stop_cycle(store,conn,cycle_id)


def _block(store, cycle, reason):
    with store._connection(write=True) as conn:
        current = store._get(conn, cycle.cycle_id, RepairCycle)
        if current.version != cycle.version:
            return current
        return _block_locked(store, conn, current, reason)


def _block_locked(store, conn, cycle, reason, *, blockers=()):
    if reason in {"stop_requested", "requirements_changed", "project_unavailable", "project_workspace_changed"}:
        _stop_owned_work(store, conn, cycle)
    attempts = cycle.attempts
    if cycle.status == "planning" and attempts:
        job = _get_job(conn, attempts[-1].planning_job_id)
        if job.status in {"unknown", "canceled"}:
            attempts = (*attempts[:-1], attempts[-1].model_copy(update={"status":"unknown", "finished_at":store._now()}))
    run = store._get(conn, cycle.current_run_id, Run)
    updated = _updated(store, cycle, status="needs_decision", reason_code=reason, attempts=attempts,
        blocked_phase=cycle.status if cycle.status in {"active", "planning", "executing"} else cycle.blocked_phase,
        blocked_run_version=run.version, blockers=blockers)
    _put(store, conn, updated)
    return updated


def _unfinished_work(conn, task_id, *, own_run_id=None):
    blockers = []
    rows = conn.execute("SELECT data FROM records WHERE kind='Run' AND task_id=?", (task_id,)).fetchall()
    for row in rows:
        run = Run.model_validate_json(row[0])
        if run.run_id != own_run_id and run.status in {RunStatus.QUEUED,RunStatus.RUNNING,RunStatus.WAITING_DECISION,RunStatus.RECOVERING}:
            blockers.append(RepairBlocker(kind="run", object_id=run.run_id, status=run.status.value, version=run.version))
    rows = conn.execute("SELECT data FROM planning_jobs WHERE task_id=?", (task_id,)).fetchall()
    for row in rows:
        job = PlanningJob.model_validate_json(row[0])
        if job.status == "running":
            blockers.append(RepairBlocker(kind="planning_job", object_id=job.job_id, status="running"))
    return tuple(sorted(blockers,key=lambda item:(item.kind,item.object_id)))


def _known_verification_for_resume(store, cycle, run):
    from ..execution.file_access import FileAccessDenied
    from ..criteria import ArtifactRequirement
    from ..verification.artifacts import capture
    from ..verification.delivery import get_delivery

    result = get_automatic_verification(store,run.run_id)
    if (result is None or result.status != "recorded" or result.verdict not in {"passed","failed"}
            or result.task_id != cycle.task_id or result.revision_id != cycle.revision_id):
        raise Conflict("repair still requires known current verification evidence")
    delivery = get_delivery(store,result.delivery_id)
    if (delivery.run_id,delivery.task_id,delivery.revision_id,delivery.check_basis) != (
            run.run_id,cycle.task_id,cycle.revision_id,"revision_bound"):
        raise Conflict("repair verification belongs to different requirements")
    revision = store.get_revision(cycle.revision_id)
    supplied = [ArtifactRequirement(path=spec.path,criterion=criterion)
                for spec in delivery.specs for criterion in spec.criteria]
    if (not revision.required_checks or len(supplied) != len(revision.required_checks)
            or {item.criterion.id:item for item in supplied} != {item.criterion.id:item for item in revision.required_checks}
            or len(delivery.specs) != len(delivery.artifacts)):
        raise Conflict("repair verification methods differ from the original revision")
    checks = {check.criterion_id:check for check in delivery.checks}
    if len(checks) != len(delivery.checks) or set(checks) != {item.criterion.id for item in supplied}:
        raise Conflict("repair verification does not cover the original criteria")
    verdicts = {check.verdict for check in delivery.checks}
    aggregate = next(value for value in ("failed","stale","unknown","passed") if value in verdicts)
    if aggregate != result.verdict:
        raise Conflict("repair verification verdict differs from actual checks")
    root = Path(cycle.execution_config.workspace).resolve()
    for spec, artifact in zip(delivery.specs,delivery.artifacts):
        try:
            actual = capture(root,spec.path)
        except FileAccessDenied:
            raise
        except (OSError,ValueError) as exc:
            raise Conflict("repair verification artifact is unavailable") from exc
        if (actual.path,actual.digest,actual.size_bytes) != (artifact.path,artifact.digest,artifact.size_bytes):
            raise Conflict("repair verification artifact version changed")
        if any((checks[criterion.id].artifact_id,checks[criterion.id].artifact_digest) !=
                (artifact.artifact_id,artifact.digest) for criterion in spec.criteria):
            raise Conflict("repair check references another artifact version")
    return result


def resume_cycle(store: TaskStore, cycle_id: str, request: ResumeRepairCycleRequest, *, automation_id: str | None = None) -> RepairCycle:
    """Acknowledge a resolved decision, without dispatching or altering frozen authority."""
    _context(store)
    operation, payload = "resume_repair:"+cycle_id, json.dumps([request.expected_version])
    with store._connection() as conn:
        replay = store._replay(conn,operation,request.client_request_id,payload,RepairCycle)
        if replay is not None:
            return replay
    cycle = get_cycle(store,cycle_id)
    if cycle.status != "needs_decision" or cycle.version != request.expected_version:
        raise Conflict("repair cycle decision or version changed")
    if _state_reason(store,cycle) is not None:
        raise Conflict("repair cycle scope or stop decision is unresolved")
    verification_snapshot = None
    if cycle.reason_code == "task_has_unfinished_work":
        phase = cycle.blocked_phase or ("planning" if cycle.attempts and cycle.attempts[-1].run_id is None else "active")
        if phase not in {"active","planning"}:
            raise Conflict("repair conflict has no resumable phase")
        if phase == "planning":
            attempt = cycle.attempts[-1]
            if get_job(store,attempt.planning_job_id).status != "proposed":
                raise Conflict("repair planning result requires reconciliation")
            source = attempt.source_delivery_id
        else:
            result = get_automatic_verification(store,cycle.current_run_id)
            if result is None or result.status != "recorded" or result.verdict != "failed":
                raise Conflict("repair failure evidence is unavailable")
            source = result.delivery_id
        load_repair_evidence(store,cycle.task_id,cycle.revision_id,source)
    elif cycle.reason_code in {"execution_requires_decision", "action_reconciliation_required"}:
        phase = "executing"
        if not cycle.attempts or cycle.attempts[-1].run_id != cycle.current_run_id:
            raise Conflict("repair execution identity is unavailable")
        run = store.get_run(cycle.current_run_id)
        if run.status != RunStatus.ENDED or (cycle.blocked_run_version is not None and run.version <= cycle.blocked_run_version):
            raise Conflict("explicitly recover the original run to completion before resuming this cycle")
        if _action_reason(store,run.run_id) is not None:
            raise Conflict("repair execution actions still require reconciliation")
    elif cycle.reason_code == "verification_unavailable":
        phase = "executing"
        if (cycle.blocked_phase != "executing" or not cycle.attempts or
                cycle.attempts[-1].run_id != cycle.current_run_id):
            raise Conflict("repair has no completed derived execution to reverify")
        run = store.get_run(cycle.current_run_id)
        if run.status != RunStatus.ENDED or _action_reason(store,run.run_id) is not None:
            raise Conflict("repair execution still requires reconciliation")
        verification_snapshot = _known_verification_for_resume(store,cycle,run)
    else:
        raise Conflict("repair decision cannot be resumed without resolving its underlying evidence")
    with store._connection(write=True) as conn:
        replay = store._replay(conn,operation,request.client_request_id,payload,RepairCycle)
        if replay is not None:
            return replay
        current = store._get(conn,cycle_id,RepairCycle)
        if automation_id is not None:
            from ..verification.automation import validate_cycle_resume
            validate_cycle_resume(store,conn,automation_id,current)
        if current.version != cycle.version or current.status != "needs_decision":
            raise Conflict("repair cycle decision or version changed")
        if store._get(conn,cycle.task_id,Task).current_revision_id != cycle.revision_id:
            raise Conflict("repair requirements changed")
        if _state_reason(store,current) is not None:
            raise Conflict("repair cycle scope or stop decision changed")
        if verification_snapshot is not None:
            actual = get_automatic_verification(store,cycle.current_run_id)
            if actual is None or actual.verification_id != verification_snapshot.verification_id:
                raise Conflict("repair verification evidence changed during decision")
            if store._get(conn,cycle.current_run_id,Run).status != RunStatus.ENDED:
                raise Conflict("repair execution changed during verification decision")
        if _unfinished_work(conn,cycle.task_id,own_run_id=cycle.current_run_id if phase=="executing" else None):
            raise Conflict("task still has unfinished work")
        updated = _updated(store,current,status=phase,reason_code="resumed_after_decision",
            blocked_phase=None,blocked_run_version=None,blockers=())
        _put(store,conn,updated)
        store._remember(conn,operation,request.client_request_id,payload,updated)
        return updated


def advance_cycle(store: TaskStore, cycle_id: str, *, owner: str, model_factory=None) -> RepairCycle:
    _context(store)
    if not owner.strip():
        raise ValueError("repair worker owner required")
    cycle = get_cycle(store, cycle_id)
    if cycle.status in {"verified", "needs_decision", "canceled"}:
        return cycle
    reason = _state_reason(store, cycle)
    if reason:
        return _block(store, cycle, reason)
    if cycle.status == "active":
        if len(cycle.attempts) >= cycle.policy.max_rounds:
            return _block(store, cycle, "repair_attempt_limit")
        result = get_automatic_verification(store, cycle.current_run_id)
        if result is None or result.status != "recorded" or result.verdict != "failed":
            return _block(store, cycle, "verification_unavailable")
        try:
            evidence = load_repair_evidence(store, cycle.task_id, cycle.revision_id, result.delivery_id)
        except (Conflict, OSError):
            return _block(store, cycle, "repair_evidence_unavailable")
        with store._connection(write=True) as conn:
            current = store._get(conn, cycle_id, RepairCycle)
            if current.version != cycle.version:
                return current
            if store._get(conn,cycle.task_id,Task).current_revision_id != cycle.revision_id:
                return _block_locked(store,conn,current,"requirements_changed")
            blockers = _unfinished_work(conn,cycle.task_id)
            if blockers:
                return _block_locked(store,conn,current,"task_has_unfinished_work",blockers=blockers)
            identity = uuid4().hex
            planning_grant=cycle.planning_preauth_id
            if cycle.continuation_id is not None:
                from .continuation_models import TaskContinuation
                planning_grant=store._get(conn,cycle.continuation_id,TaskContinuation).effective_policy().planning_grant_ref
            request = CreatePlanningJobRequest(client_request_id="repair:"+identity, expected_revision_id=cycle.revision_id,
                preauth_id=planning_grant, model_key=cycle.model_key, dry=cycle.dry, repair_delivery_id=evidence.source_delivery_id)
            ticket, _ = _create_job(store, conn, cycle.task_id, request,continuation_id=cycle.continuation_id)
            attempt = RepairAttempt(attempt_id=identity, sequence=len(cycle.attempts)+1, source_run_id=cycle.current_run_id,
                source_delivery_id=evidence.source_delivery_id, source_manifest_digest=evidence.manifest_digest,
                planning_job_id=ticket.job_id, status="planning", created_at=store._now())
            updated = _updated(store, cycle, attempts=(*cycle.attempts,attempt), status="planning", reason_code="repair_planning")
            _put(store, conn, updated)
            return updated
    if cycle.status == "planning":
        attempt = cycle.attempts[-1]
        job = get_job(store, attempt.planning_job_id)
        if job.status == "running":
            if job.dispatch_claimed:
                job = reconcile_job(store, job.job_id)
            else:
                job = run_job(store, job.job_id, model_factory=model_factory)
        if job.status == "running":
            # A claimed model result is pending; never issue another paid call.
            with store._connection(write=True) as conn:
                current = store._get(conn, cycle_id, RepairCycle)
                if current.version != cycle.version or current.reason_code == "planning_result_pending":
                    return current
                updated = _updated(store, current, reason_code="planning_result_pending")
                _put(store, conn, updated)
                return updated
        if job.status != "proposed":
            return _block(store, cycle, "planning_unavailable")
        plan = store.get_plan(job.plan_id)
        if cycle.continuation_id is not None:
            from .continuation import get_continuation,_validate_plan
            _validate_plan(get_continuation(store,cycle.continuation_id),plan)
        if not {step.capability for step in plan.steps} <= set(cycle.execution_config.tool_names):
            return _block(store, cycle, "capability_scope_changed")
        try:
            load_repair_evidence(store, cycle.task_id, cycle.revision_id, attempt.source_delivery_id)
        except (Conflict, OSError):
            return _block(store, cycle, "repair_evidence_unavailable")
        reason = _state_reason(store, cycle)
        if reason:
            return _block(store, cycle, reason)
        with store._connection(write=True) as conn:
            current = store._get(conn, cycle_id, RepairCycle)
            if current.version != cycle.version:
                return current
            if store._get(conn,cycle.task_id,Task).current_revision_id != cycle.revision_id:
                return _block_locked(store,conn,current,"requirements_changed")
            blockers = _unfinished_work(conn,cycle.task_id)
            if blockers:
                return _block_locked(store,conn,current,"task_has_unfinished_work",blockers=blockers)
            # Creation, configuration and cycle lineage commit together or all roll back.
            from .supervision import _effective_grant
            source_run = store._get(conn,cycle.current_run_id,Run)
            inherited = cycle.execution_config.model_copy(update={"preauth_id":_effective_grant(conn,source_run)})
            run = store._create_run(conn, cycle.task_id, cycle.revision_id, "plan-v1",
                client_request_id="repair:"+attempt.attempt_id, plan_id=plan.plan_id,continuation_id=cycle.continuation_id)
            run = store._configure_run(conn, run.run_id, inherited)
            updated_attempt = attempt.model_copy(update={"plan_id":plan.plan_id, "run_id":run.run_id, "status":"executing"})
            updated = _updated(store, cycle, attempts=(*cycle.attempts[:-1],updated_attempt), current_run_id=run.run_id,
                status="executing", reason_code="repair_execution")
            _put(store, conn, updated)
            return updated
    from .supervision import supervise_once
    observation = supervise_once(store, cycle.current_run_id, owner=owner)
    run = store.get_run(cycle.current_run_id)
    if run.status != RunStatus.ENDED:
        if observation.decision in {"needs_decision", "replan", "stopped", "reconcile", "unsupported"}:
            return _block(store, cycle, "action_reconciliation_required" if observation.decision == "reconcile" else "execution_requires_decision")
        return get_cycle(store, cycle_id)
    result = verify_predefined_delivery(store, run.run_id)
    if result.status != "recorded" or result.verdict not in {"passed", "failed"}:
        return _block(store, cycle, "verification_unavailable")
    reason = _state_reason(store, cycle)
    if reason:
        return _block(store, cycle, reason)
    with store._connection(write=True) as conn:
        current = store._get(conn, cycle_id, RepairCycle)
        if current.version != cycle.version:
            return current
        if store._get(conn, cycle.task_id, Task).current_revision_id != cycle.revision_id:
            updated = _updated(store, cycle, status="needs_decision", reason_code="requirements_changed")
            _put(store, conn, updated)
            return updated
        passed = result.verdict == "passed"
        attempt = cycle.attempts[-1].model_copy(update={"status":"passed" if passed else "failed",
            "result_delivery_id":result.delivery_id,"finished_at":store._now()})
        status = "verified" if passed else ("active" if len(cycle.attempts) < cycle.policy.max_rounds else "needs_decision")
        reason = "predefined_checks_recorded" if passed else ("verification_failed" if status == "active" else "repair_attempt_limit")
        updated = _updated(store, cycle, attempts=(*cycle.attempts[:-1],attempt), status=status, reason_code=reason)
        _put(store, conn, updated)
        return updated
