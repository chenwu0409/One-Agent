"""Durable planning jobs; only explicitly selected bounded correction can add a call."""
from datetime import datetime
import json
from typing import Any, Callable, Literal
from uuid import uuid4

from pydantic import Field, model_validator

from .api_models import CreatePlanningJobRequest
from .models import Record, Task
from .planner import PlanningResult
from .store import Conflict, NotFound, TaskStore


class PlanningTicket(Record):
    job_id: str
    task_id: str
    revision_id: str


class PlanningJob(PlanningTicket):
    context_snapshot_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    context_request_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    model_key: str
    preauth_id: str
    dry: bool
    repair_delivery_id: str | None = None
    proposal_recovery: Literal["none", "one_correction"] = Field(default="none", exclude_if=lambda value: value == "none")
    status: Literal["running", "proposed", "needs_context", "unknown", "canceled"]
    dispatch_claimed: bool = Field(default=False,strict=True)
    authorization_decision_ids: tuple[str,...] = Field(default=(),exclude_if=lambda value:not value)
    plan_id: str | None = None
    detail: str
    created_at: datetime
    finished_at: datetime | None = None

    @model_validator(mode="after")
    def consistent_result(self):
        if (self.status=="needs_context")!=(self.context_request_id is not None):
            raise ValueError("only needs_context jobs own a context request")
        if self.status=="needs_context" and not self.dispatch_claimed:
            raise ValueError("context request requires an actual proposal dispatch")
        if len(set(self.authorization_decision_ids))!=len(self.authorization_decision_ids):
            raise ValueError("planning authorization decisions must be unique")
        if (self.status == "proposed") != (self.plan_id is not None):
            raise ValueError("proposed planning job requires a plan; other states cannot claim one")
        if (self.status == "running") != (self.finished_at is None):
            raise ValueError("planning completion time must match terminal status")
        if self.status == "proposed" and not self.dispatch_claimed:
            raise ValueError("proposed planning job requires an actual dispatch claim")
        return self


def _get(conn, job_id):
    row = conn.execute("SELECT data FROM planning_jobs WHERE job_id=?", (job_id,)).fetchone()
    if row is None:
        raise NotFound(job_id)
    return PlanningJob.model_validate_json(row[0])


def get_job(store: TaskStore, job_id: str) -> PlanningJob:
    with store._connection() as conn:
        return _get(conn, job_id)


def list_jobs(store: TaskStore, task_id: str) -> tuple[PlanningJob, ...]:
    with store._connection() as conn:
        store._get(conn, task_id, Task)
        rows = conn.execute("SELECT data FROM planning_jobs WHERE task_id=? ORDER BY rowid DESC LIMIT 50", (task_id,)).fetchall()
        return tuple(PlanningJob.model_validate_json(row[0]) for row in rows)


def _event(store, conn, job, kind):
    conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                 (job.task_id, job.job_id, kind, store._now().isoformat()))


def _request_payload(request):
    excluded = {"client_request_id"}
    if request.proposal_recovery == "none":
        excluded.add("proposal_recovery")
    if request.repair_delivery_id is None:
        excluded.add("repair_delivery_id")
    return json.dumps(request.model_dump(mode="json", exclude=excluded), sort_keys=True)


def _plan_request_proposal(proposal):
    """Rebuild the canonical proposal fingerprint stored when a plan was committed."""
    data = proposal.model_dump(mode="json")
    if proposal.repair is None:
        data.pop("repair", None)
    if not proposal.options:
        data.pop("options", None)
    if proposal.selected_option_id is None:
        data.pop("selected_option_id", None)
    # The selection records are the product's own; they never belong to the
    # caller's intent and never take part in the idempotency fingerprint.
    data.pop("capability_selection", None)
    for step in data.get("steps", []):
        if not step.get("inputs"):
            step.pop("inputs", None)
        if not step.get("selection"):
            step.pop("selection", None)
    return data


def _plan_proposal_fields(plan):
    data = plan.model_dump(mode="json")
    for name in ("plan_id", "revision_id", "task_id"):
        data.pop(name, None)
    # The selection records are filled by the product at admission time, so the
    # caller's fingerprint does not carry them; they are compared on the plan.
    data.pop("capability_selection", None)
    return data


def _json_identity(value):
    # Python equality merges True and 1; persisted JSON evidence must keep their types.
    return json.dumps(value, sort_keys=True, allow_nan=False)


def _committed_plan_evidence(store, conn, job):
    """Prove that a plan for this job was committed before the job state was published.

    Returns the committed plan, None when there is no evidence at all, and raises Conflict
    when the stored evidence contradicts the job or is unreadable.
    """
    from .planning import PlanProposal, ValidatedPlan
    row = conn.execute("SELECT request_json,response_json FROM requests WHERE operation=? AND request_key=?",
                       ("create_plan:" + job.task_id, "planning:" + job.job_id)).fetchone()
    if row is None:
        return None
    request_json, response_json = row
    try:
        fingerprint = json.loads(request_json)
        plan = ValidatedPlan.model_validate_json(response_json)
    except (TypeError, ValueError) as exc:
        raise Conflict("committed planning evidence is unreadable") from exc
    if (not isinstance(fingerprint, list) or len(fingerprint) != 2
            or not isinstance(fingerprint[0], str) or not isinstance(fingerprint[1], dict)):
        raise Conflict("committed planning evidence is unreadable")
    revision_id, request_proposal = fingerprint
    if revision_id != job.revision_id:
        raise Conflict("committed planning evidence belongs to another revision")
    try:
        proposal = PlanProposal.model_validate(request_proposal)
    except ValueError as exc:
        raise Conflict("committed planning evidence is unreadable") from exc
    if _json_identity(_plan_request_proposal(proposal)) != _json_identity(request_proposal):
        raise Conflict("committed planning evidence is not a canonical planning proposal")
    if plan.task_id != job.task_id or plan.revision_id != revision_id:
        raise Conflict("committed planning evidence does not belong to the job")
    if _json_identity(_plan_proposal_fields(plan)) != _json_identity(
            proposal.model_dump(mode="json", exclude={"capability_selection"})):
        raise Conflict("committed planning evidence does not match the committed plan")
    stored = conn.execute("SELECT task_id,revision_id,data FROM plans WHERE plan_id=?", (plan.plan_id,)).fetchone()
    if stored is None:
        raise Conflict("committed planning evidence has no committed plan")
    try:
        recorded = ValidatedPlan.model_validate_json(stored[2])
    except ValueError as exc:
        raise Conflict("committed planning evidence is unreadable") from exc
    if (stored[0] != job.task_id or stored[1] != job.revision_id
            or _json_identity(recorded.model_dump(mode="json")) != _json_identity(plan.model_dump(mode="json"))):
        raise Conflict("committed planning evidence does not match the committed plan")
    return plan


def _reconcile_job(store, conn, job):
    """Complete a job whose plan was committed before its terminal state was published.

    Only a dispatched, still running job is reconciled. Canceled or otherwise finished jobs
    are never overwritten, and the model, tools, budget and authorization are untouched.
    """
    from ..settings import get_settings
    if store.path != get_settings().task_db_path.resolve():
        raise ValueError("planning store is outside current tenant context")
    if job.status != "running" or not job.dispatch_claimed:
        return job
    plan = _committed_plan_evidence(store, conn, job)
    if plan is None:
        return job
    updated = PlanningJob.model_validate({**job.model_dump(), "status": "proposed", "plan_id": plan.plan_id,
        "detail": "reconciled from committed plan", "finished_at": store._now()})
    conn.execute("UPDATE planning_jobs SET data=? WHERE job_id=?", (updated.model_dump_json(), job.job_id))
    _event(store, conn, updated, "planning.proposed")
    return updated


def reconcile_job(store: TaskStore, job_id: str) -> PlanningJob:
    """Reconcile proven local publication without redispatching the original model call."""
    job = get_job(store, job_id)
    from .proposal_attempts import paused_received_job,observe_received_job
    if paused_received_job(store,job):return observe_received_job(store,job_id)
    if job.proposal_recovery == "none":
        from .proposal_attempts import _attempts, run_single_job
        with store._connection() as conn:
            history = _attempts(conn, job)
            journaled = bool(history)
            received = journaled and history[-1].status == "received"
        if journaled:
            with store._connection(write=True) as conn:
                reconciled = _reconcile_job(store, conn, _get(conn, job_id))
            if reconciled.status != "running":
                return reconciled
            return run_single_job(store, job_id) if received else reconciled
    with store._connection(write=True) as conn:
        return _reconcile_job(store, conn, _get(conn, job_id))


def create_job(store: TaskStore, task_id: str, request: CreatePlanningJobRequest) -> tuple[PlanningTicket, PlanningJob | None]:
    operation = "planning_job:" + task_id
    payload = _request_payload(request)
    # Check real evidence before any model dispatch; artifact reads stay outside the write transaction.
    with store._connection() as conn:
        replay = store._replay(conn, operation, request.client_request_id, payload, PlanningTicket)
    if replay is not None:
        # The original request already produced a job. Recover a plan that was committed before
        # that job was published instead of dispatching the model a second time.
        reconcile_job(store, replay.job_id)
        return replay, None
    if request.repair_delivery_id is not None:
        from .repair_evidence import load_repair_evidence
        load_repair_evidence(store, task_id, request.expected_revision_id, request.repair_delivery_id)
    with store._connection(write=True) as conn:
        return _create_job(store, conn, task_id, request)


def _create_job(store: TaskStore, conn, task_id: str, request: CreatePlanningJobRequest, *, continuation_id: str | None = None) -> tuple[PlanningTicket, PlanningJob | None]:
    """After evidence preflight, create a job in its owning cycle's transaction."""
    from ..models import get_spec
    from ..settings import get_settings
    operation, payload = "planning_job:" + task_id, _request_payload(request)
    replay = store._replay(conn, operation, request.client_request_id, payload, PlanningTicket)
    if replay is not None:
        _reconcile_job(store, conn, _get(conn, replay.job_id))
        return replay, None
    from .ownership import assert_revision_owner
    assert_revision_owner(conn,task_id,request.expected_revision_id,continuation_id)
    task = store._get(conn, task_id, Task)
    if task.current_revision_id != request.expected_revision_id:
        raise Conflict("planning requirements changed")
    rows = conn.execute("SELECT data FROM planning_jobs WHERE task_id=?", (task_id,)).fetchall()
    if any(PlanningJob.model_validate_json(row[0]).status == "running" for row in rows):
        raise Conflict("task already has an unfinished planning job")
    key = request.model_key or get_settings().ap_default_model
    try:
        get_spec(key)
    except KeyError as exc:
        raise ValueError("planning model is not registered") from exc
    job = PlanningJob(job_id=uuid4().hex, task_id=task_id, revision_id=request.expected_revision_id,
        model_key=key, preauth_id=request.preauth_id, dry=request.dry, repair_delivery_id=request.repair_delivery_id, proposal_recovery=request.proposal_recovery, status="running",
        detail="not_dispatched", created_at=store._now())
    if continuation_id is not None:
        from .continuation_models import TaskContinuation
        parent=store._get(conn,continuation_id,TaskContinuation)
        if parent.policy.context_strategy=="on_demand":
            job=job.model_copy(update={"context_snapshot_id":parent.context_snapshot_id})
    conn.execute("INSERT INTO planning_jobs VALUES (?,?,?)", (job.job_id, task_id, job.model_dump_json()))
    ticket = PlanningTicket(job_id=job.job_id, task_id=task_id, revision_id=job.revision_id)
    _event(store, conn, job, "planning.started")
    store._remember(conn, operation, request.client_request_id, payload, ticket)
    return ticket, job


def stop_job(store: TaskStore, job_id: str) -> PlanningJob:
    with store._connection(write=True) as conn:
        job = _get(conn, job_id)
        if job.status != "running":
            return job
        updated = job.model_copy(update={"status":"canceled", "detail":"canceled", "finished_at":store._now()})
        conn.execute("UPDATE planning_jobs SET data=? WHERE job_id=?", (updated.model_dump_json(), job_id))
        _event(store, conn, updated, "planning.canceled")
        return updated


def _finish(store, job_id, result):
    with store._connection(write=True) as conn:
        return _finish_in_transaction(store, conn, job_id, result)


def _finish_in_transaction(store, conn, job_id, result):
    job = _get(conn, job_id)
    if job.status == "proposed":
        if (result.status == "unknown" and result.plan is None) or (
                result.status == "proposed" and result.plan is not None and job.plan_id == result.plan.plan_id):
            # Committed publication is authoritative even if its caller lost the return value.
            return job
    if job.status == "canceled":
        return job
    if job.status != "running":
        raise Conflict("planning result is already recorded")
    plan_id = result.plan.plan_id if result.plan else None
    if (result.status == "proposed") != (plan_id is not None):
        raise ValueError("planning result has inconsistent plan identity")
    if plan_id is not None:
        from .planning import ValidatedPlan
        row = conn.execute("SELECT data FROM plans WHERE plan_id=?", (plan_id,)).fetchone()
        if row is None:
            raise NotFound(plan_id)
        plan = ValidatedPlan.model_validate_json(row[0])
        if plan.task_id != job.task_id or plan.revision_id != job.revision_id:
            raise Conflict("planning result does not belong to the job requirements")
    if plan_id is not None:
        from .proposal_attempts import _mark_admitted
        _mark_admitted(store, conn, job, plan_id)
    updated = PlanningJob.model_validate({**job.model_dump(), "status":result.status, "plan_id":plan_id,
        "detail":result.detail, "finished_at":store._now()})
    conn.execute("UPDATE planning_jobs SET data=? WHERE job_id=?", (updated.model_dump_json(), job_id))
    _event(store, conn, updated, "planning." + updated.status)
    return updated


def _offline_model(store, job):
    from langchain_core.messages import AIMessage
    from ..fake import ScriptedChatModel
    from .planning import LiteralInput, PlanProposal, SolutionOption, StepSelection, StepSpec
    revision = store.get_revision(job.revision_id)
    # 演练写到**约定的产物路径**（客户说好的"做完放在哪个文件"）。
    # 这样演练也是从头到尾真跑一遍：文件落在该落的地方，验收找得到它，
    # 交付能记下来。没约定产物路径时才用演练自己的占位文件名。
    checks = tuple(getattr(revision, "required_checks", ()) or ())
    paths = sorted({str(item.path) for item in checks if str(item.path or "").strip()})
    target = paths[0] if len(paths) == 1 else "one-agent-dry-plan-" + job.job_id + ".txt"
    proposal = PlanProposal(rationale="离线演练：生成占位报告，测试规划与执行入口，不证明原任务达成。",
        options=(SolutionOption(id="offline", approach="演练用本地文件工具", risks=("占位内容不等于业务交付",),
            verification_method="读取实际文件并独立检查；业务语义仍未验证", fallback="停止演练并查看记录"),),
        selected_option_id="offline", steps=(StepSpec(id="demo-report", objective="写出演练占位报告",
            capability="write_file", acceptance_ids=tuple(f"criterion-{i}" for i in range(1, len(revision.criteria)+1)),
            inputs={"path":LiteralInput(value=target),
                    "content":LiteralInput(value="离线演练占位报告；不证明业务任务完成。\n原目标："+revision.objective)},
            selection=StepSelection(chosen_because="演练只需占位内容，写文件最直接")),))
    return ScriptedChatModel(script=[AIMessage(content=proposal.model_dump_json())])


def run_job(store: TaskStore, job_id: str, *, model_factory: Callable[[str], Any] | None = None) -> PlanningJob:
    from ..settings import get_settings
    if store.path != get_settings().task_db_path.resolve():
        raise ValueError("planning store is outside current tenant context")
    job = get_job(store, job_id)
    from .proposal_attempts import paused_received_job,observe_received_job
    if paused_received_job(store,job):return observe_received_job(store,job_id)
    if job.proposal_recovery == "one_correction":
        from .proposal_attempts import run_recoverable_job
        return run_recoverable_job(store, job_id, model_factory=model_factory)
    from .proposal_attempts import _attempts, run_single_job
    with store._connection() as conn:
        legacy = job.dispatch_claimed and not _attempts(conn, job)
    if legacy:
        # Restore a proven historical commit before consulting current inputs.
        # An old revision or absent response journal cannot justify another call.
        with store._connection(write=True) as conn:
            return _reconcile_job(store, conn, _get(conn, job_id))
    try:
        return run_single_job(store, job_id, model_factory=model_factory)
    except Exception:
        # A local publication error can happen after its transaction committed.
        # Recover that fact; otherwise preserve the journal for read-only recovery.
        with store._connection(write=True) as conn:
            return _reconcile_job(store, conn, _get(conn, job_id))


def _rebind_unclaimed_job(store,conn,job_id,decision):
    """Reauthorize the same never-prepared invocation under an explicit parent decision."""
    from .ownership import find_owner_in
    from .proposal_attempts import _attempts
    from .. import preauth
    job=_get(conn,job_id)
    parent=find_owner_in(conn,"planning",job_id)
    grant_id=decision.grants.planning_grant_ref
    if (parent is None or parent.disposition!="needs_decision" or
            (decision.continuation_id,decision.task_id,decision.revision_id)!=(parent.continuation_id,job.task_id,job.revision_id) or
            job_id not in decision.rebound_planning_job_ids or not grant_id):
        raise Conflict("planning_rebind_requires_original_parent_decision")
    if job.status!="running" or job.dispatch_claimed or _attempts(conn,job):
        raise Conflict("planning_rebind_requires_never_prepared_job")
    approval=preauth.get(grant_id)
    if approval is None or not approval.active or not any(preauth.scope_matches(scope,"model."+job.model_key) for scope in approval.scope):
        raise Conflict("planning_rebind_requires_effective_authorization")
    if job.preauth_id==grant_id:return job
    updated=PlanningJob.model_validate({**job.model_dump(),"preauth_id":grant_id,
        "authorization_decision_ids":(*job.authorization_decision_ids,decision.decision_id),"detail":"reauthorized_before_dispatch"})
    conn.execute("UPDATE planning_jobs SET data=? WHERE job_id=?",(updated.model_dump_json(),job_id))
    _event(store,conn,updated,"planning.authorization_rebound")
    return updated
