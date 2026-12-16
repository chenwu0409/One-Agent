"""Durable task review configuration; reuse the existing single-dispatch Job runner."""
import json
from uuid import uuid4

from .. import budget, cancel, projects
from ..criteria import SemanticReview
from ..models import get_spec
from ..settings import limits
from ..tasks.models import Task, Run, RunStatus
from ..tasks.store import Conflict, TaskStore
from .automation_models import (ReviewAutomation, ReviewAutomationPolicy, CreateReviewAutomationRequest,
    ResumeReviewAutomationRequest, AutomationResumeTicket)
from .semantic_models import ReviewJob, CreateReviewJobRequest, ResumeReviewRequest
from .review_jobs import _context, _grant


def get_automation(store: TaskStore, automation_id: str) -> ReviewAutomation:
    _context(store)
    with store._connection() as conn:
        return store._get(conn, automation_id, ReviewAutomation)


def list_automations(store: TaskStore, task_id: str) -> tuple[ReviewAutomation, ...]:
    _context(store)
    with store._connection() as conn:
        store._get(conn, task_id, Task)
        rows = conn.execute("SELECT data FROM records WHERE kind='ReviewAutomation' AND task_id=? ORDER BY rowid DESC LIMIT 50", (task_id,)).fetchall()
        return tuple(ReviewAutomation.model_validate_json(row[0]) for row in rows)


def _put(conn, value):
    conn.execute("INSERT INTO records VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
        (value.automation_id, "ReviewAutomation", value.task_id, value.model_dump_json()))
    conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
        (value.task_id, value.automation_id, "review_automation."+value.reason_code, value.updated_at.isoformat()))


def _update(store, conn, value, **changes):
    if all(getattr(value, key) == data for key, data in changes.items()):
        return value
    result = ReviewAutomation.model_validate({**value.model_dump(), **changes,
        "version": value.version+1, "updated_at": store._now()})
    _put(conn, result)
    return result


def _scope(store, conn, config, *, allow_unattached=False, parent_candidate=None):
    if config.continuation_id is not None:
        from ..tasks.continuation_models import TaskContinuation
        from ..tasks.continuation import _guard
        parent=parent_candidate or store._get(conn,config.continuation_id,TaskContinuation)
        if parent.continuation_id!=config.continuation_id:raise Conflict("review_parent_decision_scope_changed")
        binding=parent.effective_policy().review
        if (not parent.enabled or parent.disposition!="active" or binding is None or
                parent.review_automation_id not in ({None,config.automation_id} if allow_unattached else {config.automation_id}) or
                (parent.task_id,parent.revision_id,parent.project_id,parent.workspace,parent.policy.dry)!=
                (config.task_id,config.revision_id,config.project_id,config.workspace,config.dry) or
                (binding.model_key,binding.preauth_id,binding.max_model_calls)!=
                (config.model_key,config.effective_grant(),config.max_model_calls)):
            raise Conflict("review_continuation_scope_changed")
        decisions={entry.decision_id:entry for entry in parent.resume_decisions}
        for ticket in config.resume_tickets:
            if ticket.parent_decision_id is None:continue
            entry=decisions.get(ticket.parent_decision_id)
            if (entry is None or entry.resumed_review_automation_id!=config.automation_id or
                    entry.grants.review_grant_ref not in {None,ticket.preauth_id}):
                raise Conflict("review_parent_decision_history_unavailable")
        reason=_guard(store,parent)
        if reason:raise Conflict(reason)
    task = store._get(conn, config.task_id, Task)
    if task.current_revision_id != config.revision_id:
        raise Conflict("requirements_changed")
    if cancel.stop_requested(task.task_id):
        raise Conflict("stop_requested")
    project = projects.get_project(task.project_id) if task.project_id else None
    if project is None or task.project_id != config.project_id:
        raise Conflict("project_workspace_changed")
    from ..workbench.artifacts import workspace_root

    root = workspace_root(project)
    if root is None or not root.is_dir() or str(root.resolve()) != config.workspace:
        raise Conflict("project_workspace_changed")


def _busy(conn, task_id):
    rows = conn.execute("SELECT data FROM records WHERE kind='Run' AND task_id=?", (task_id,)).fetchall()
    if any(Run.model_validate_json(row[0]).status not in {RunStatus.ENDED, RunStatus.STOPPED, RunStatus.FAILED} for row in rows):
        return True
    rows = conn.execute("SELECT data FROM planning_jobs WHERE task_id=?", (task_id,)).fetchall()
    return any(json.loads(row[0])["status"] in {"queued", "running"} for row in rows)


def _jobs(store, conn, config):
    jobs = tuple(store._get(conn, identity, ReviewJob) for identity in config.owned_job_ids)
    if any(job.automation_id != config.automation_id or job.task_id != config.task_id for job in jobs):
        raise Conflict("automation_job_ownership_changed")
    return jobs


def _inflight_state(store, conn, config):
    running = [job for job in _jobs(store,conn,config) if job.status == "running"]
    if not running:
        return None
    if any((store._now()-job.attempts[-1].started_at).total_seconds() >= config.dispatch_wait_seconds for job in running):
        return "review_outcome_requires_reconciliation"
    return "review_inflight_or_unresolved"


def _calls(jobs):
    return sum(attempt.dispatch_state != "not_dispatched" for job in jobs for attempt in job.attempts)


def _parent_check_capacity(store,conn,config,*,claimed=False):
    if config.continuation_id is None:return
    from ..tasks.check_capacity import assert_check_capacity
    assert_check_capacity(store,conn,config.task_id,claimed=claimed)


def admit_job(store, conn, job):
    """Called in the same write transaction as every owned Job claim/resumption."""
    config = store._get(conn, job.automation_id, ReviewAutomation)
    _scope(store, conn, config)
    _parent_check_capacity(store,conn,config)
    if config.status != "active" or _busy(conn, config.task_id):
        raise Conflict("review automation is stopped, blocked or execution is unfinished")
    if (job.task_id, job.revision_id, job.workspace, job.model_key, job.dry) != (
            config.task_id, config.revision_id, config.workspace, config.model_key, config.dry):
        raise Conflict("review automation scope differs from the job")
    if job.job_id not in config.owned_job_ids or job.criterion_id not in config.criterion_ids:
        raise Conflict("review automation does not own this job")
    if _calls(_jobs(store, conn, config)) >= config.max_model_calls:
        raise Conflict("review automation call limit reached")
    return config


def attach_job(store, conn, job):
    config = store._get(conn, job.automation_id, ReviewAutomation)
    _scope(store, conn, config)
    if (config.status != "active" or _busy(conn, config.task_id) or
            _calls(_jobs(store, conn, config)) >= config.max_model_calls):
        raise Conflict("review automation cannot create another job")
    if (job.task_id, job.revision_id, job.workspace, job.model_key, job.dry, job.preauth_id) != (
            config.task_id, config.revision_id, config.workspace, config.model_key, config.dry, config.effective_grant()
            ) or job.criterion_id not in config.criterion_ids:
        raise Conflict("review automation configuration changed")
    _update(store, conn, config, owned_job_ids=config.owned_job_ids+(job.job_id,))


def check_active(store, job):
    with store._connection() as conn:
        config = store._get(conn, job.automation_id, ReviewAutomation)
        _scope(store, conn, config)
        _parent_check_capacity(store,conn,config,claimed=True)
        if config.status != "active" or job.job_id not in config.owned_job_ids or _busy(conn, config.task_id):
            raise Conflict("review automation is no longer active")


def _prepare_automation(store,task_id,request,*,actor,continuation_id=None):
    _context(store)
    task = store.get_task(task_id)
    from ..tasks.ownership import assert_revision_owner
    with store._connection() as conn:
        assert_revision_owner(conn,task_id,request.expected_revision_id,continuation_id)
    if task.current_revision_id != request.expected_revision_id:
        raise Conflict("review requirements changed")
    methods = {item.criterion.id for item in store.get_revision(task.current_revision_id).required_checks if isinstance(item.criterion, SemanticReview)}
    if not set(request.criterion_ids).issubset(methods):
        raise ValueError("automation requires declared semantic review methods")
    project = projects.get_project(task.project_id) if task.project_id else None
    from ..workbench.artifacts import workspace_root
    root = workspace_root(project, create=True)
    if root is None:
        raise Conflict("review automation requires a current project directory")
    try:
        get_spec(request.model_key)
    except KeyError as exc:
        raise ValueError("review model is not registered") from exc
    _grant(request.preauth_id, request.model_key)
    policy = ReviewAutomationPolicy.model_validate(limits().get("task_review_automation", {}))
    if request.max_model_calls > policy.max_model_calls:
        raise ValueError("requested review calls exceed the server limit")
    config = ReviewAutomation(continuation_id=continuation_id,automation_id=uuid4().hex, task_id=task_id, revision_id=task.current_revision_id,
        project_id=task.project_id, workspace=str(root), criterion_ids=request.criterion_ids,
        model_key=request.model_key, preauth_id=request.preauth_id, dry=request.dry, max_model_calls=request.max_model_calls,
        actor=actor, dispatch_wait_seconds=policy.dispatch_wait_seconds, version=1, status="active", reason_code="configured", created_at=store._now(), updated_at=store._now())
    return config


def _commit_automation(store,conn,task_id,request,config):
    operation="create_review_automation:"+task_id
    payload=request.model_dump_json(exclude={"client_request_id"})
    replay = store._replay(conn, operation, request.client_request_id, payload, ReviewAutomation)
    if replay is not None:
        return replay
    from ..tasks.ownership import assert_revision_owner
    assert_revision_owner(conn,task_id,request.expected_revision_id,config.continuation_id)
    _scope(store, conn, config,allow_unattached=True)
    rows = conn.execute("SELECT data FROM records WHERE kind='ReviewAutomation' AND task_id=?", (task_id,)).fetchall()
    for row in rows:
        old = ReviewAutomation.model_validate_json(row[0])
        if (old.revision_id, old.dry) == (config.revision_id, config.dry):
            keys = ("continuation_id", "project_id", "workspace", "criterion_ids", "model_key", "preauth_id", "max_model_calls")
            if any(getattr(old, key) != getattr(config, key) for key in keys):
                raise Conflict("task revision already has fixed review automation")
            store._remember(conn, operation, request.client_request_id, payload, old)
            return old
    _put(conn, config)
    store._remember(conn, operation, request.client_request_id, payload, config)
    return config


def create_automation(store: TaskStore, task_id: str, request: CreateReviewAutomationRequest, *, actor: str) -> ReviewAutomation:
    _context(store)
    operation="create_review_automation:"+task_id
    payload=request.model_dump_json(exclude={"client_request_id"})
    with store._connection() as conn:
        replay=store._replay(conn,operation,request.client_request_id,payload,ReviewAutomation)
        if replay is not None:return replay
    config=_prepare_automation(store,task_id,request,actor=actor)
    with store._connection(write=True) as conn:
        return _commit_automation(store,conn,task_id,request,config)


def _stop_automation(store,conn,automation_id,*,reason_code="stop_requested"):
    from .review_jobs import _updated, _put as put_job
    config = store._get(conn, automation_id, ReviewAutomation)
    if config.status == "stopped":
        return config
    config = _update(store, conn, config, status="stopped", reason_code=reason_code)
    for job in _jobs(store, conn, config):
        if job.status in {"queued", "running", "unknown"} or (job.status == "reviewed" and job.verdict == "unknown"):
            put_job(store, conn, _updated(store, job, status="canceled", result=None, verdict=None,
                detail="automation_stopped", finished_at=store._now()))
    return config


def stop_automation(store: TaskStore, automation_id: str) -> ReviewAutomation:
    _context(store)
    with store._connection(write=True) as conn:
        return _stop_automation(store,conn,automation_id)


def resume_automation(store: TaskStore, automation_id: str, request: ResumeReviewAutomationRequest) -> ReviewAutomation:
    _context(store)
    operation = "resume_review_automation:"+automation_id
    payload = request.model_dump_json(exclude={"client_request_id"})
    with store._connection(write=True) as conn:
        replay = store._replay(conn, operation, request.client_request_id, payload, ReviewAutomation)
        if replay is not None:
            return replay
        config = store._get(conn, automation_id, ReviewAutomation)
        if config.status != "needs_decision" or config.version != request.expected_version:
            raise Conflict("review automation version or decision changed")
        updated = _authorize_automation(store,conn,config,request.preauth_id)
        store._remember(conn, operation, request.client_request_id, payload, updated)
        return updated



def _authorize_automation(store,conn,config,grant_id,*,parent_candidate=None,parent_decision_id=None):
    """Same resume facts and ticket for public decisions and transactional parent decisions."""
    if config.status=="stopped":raise Conflict("review automation is stopped")
    if parent_candidate is not None:
        from ..tasks.continuation_models import TaskContinuation
        original=store._get(conn,config.continuation_id,TaskContinuation)
        if (original.disposition!="needs_decision" or parent_candidate.continuation_id!=original.continuation_id or
                not parent_candidate.resume_decisions or parent_candidate.resume_decisions[-1].decision_id!=parent_decision_id or
                parent_candidate.resume_decisions[-1].resumed_review_automation_id!=config.automation_id):
            raise Conflict("review_resume_requires_original_parent_decision")
    _grant(grant_id,config.model_key)
    jobs=_jobs(store,conn,config)
    if (_calls(jobs)>=config.max_model_calls or any(a.dispatch_state in {"claimed","unknown"} for j in jobs for a in j.attempts) or
            any(j.status in {"running","canceled"} or (j.status=="reviewed" and j.verdict=="unknown") for j in jobs)):
        raise Conflict("review outcomes or call capacity require reconciliation")
    snap=budget.check(config.task_id)
    if not snap["allowed"] or snap["pending_calls"]:raise Conflict("review budget requires reconciliation or capacity")
    ticket=AutomationResumeTicket(decision_id=uuid4().hex,preauth_id=grant_id,created_at=store._now(),parent_decision_id=parent_decision_id)
    candidate=config.model_copy(update={"status":"active","resume_tickets":(*config.resume_tickets,ticket)})
    _scope(store,conn,candidate,parent_candidate=parent_candidate)
    return _update(store,conn,config,status="active",reason_code="resumed_after_decision",resume_tickets=candidate.resume_tickets)

def _observe(store, automation_id, status, reason, run_id=None):
    with store._connection(write=True) as conn:
        config = store._get(conn, automation_id, ReviewAutomation)
        if config.status != "active":
            return config
        return _update(store, conn, config, status=status, reason_code=reason, observed_run_id=run_id)


def _resume_verified_cycles(store, config, run_id, result):
    if result.status != "recorded" or result.verdict not in {"passed", "failed"} or config.dry:
        return
    from ..tasks.repair import list_cycles, resume_cycle
    from ..tasks.api_models import ResumeRepairCycleRequest
    methods = {item.criterion.id for item in store.get_revision(config.revision_id).required_checks if isinstance(item.criterion, SemanticReview)}
    if not methods.issubset(config.criterion_ids):
        return
    for cycle in list_cycles(store, config.task_id):
        if (cycle.revision_id == config.revision_id and cycle.current_run_id == run_id and
                cycle.status == "needs_decision" and cycle.reason_code == "verification_unavailable"):
            check_active_config = get_automation(store, config.automation_id)
            if check_active_config.status != "active":
                return
            resume_cycle(store, cycle.cycle_id, ResumeRepairCycleRequest(
                client_request_id="review-automation:"+config.automation_id+":"+result.verification_id,
                expected_version=cycle.version), automation_id=config.automation_id)


def advance_automation(store: TaskStore, automation_id: str, *, model_factory=None) -> ReviewAutomation:
    from . import review_jobs
    from .automatic import verify_predefined_delivery
    _context(store)
    config = get_automation(store, automation_id)
    if config.status != "active":
        return config
    try:
        with store._connection() as conn:
            _scope(store, conn, config)
            inflight = _inflight_state(store,conn,config)
            if inflight is not None:
                return _observe(store,automation_id,"needs_decision" if inflight == "review_outcome_requires_reconciliation" else "active",inflight,config.observed_run_id)
            if _busy(conn, config.task_id):
                return _observe(store, automation_id, "active", "execution_unfinished")
            rows = conn.execute("SELECT data FROM records WHERE kind='Run' AND task_id=? AND json_extract(data,'$.revision_id')=? ORDER BY rowid DESC", (config.task_id, config.revision_id)).fetchall()
        from ..tasks.planning_context import is_context_run
        work_runs=[Run.model_validate_json(row[0]) for row in rows]
        run=next((value for value in work_runs if not is_context_run(store,value)),None)
        if run is None or run.status != RunStatus.ENDED:
            return _observe(store, automation_id, "active", "execution_unavailable")
        _grant(config.effective_grant(), config.model_key)
        snap = budget.check(config.task_id)
        if not snap["allowed"] or snap["pending_calls"]:
            raise Conflict("budget_reconciliation_or_capacity")
        from .semantic_input import load_review_input
        dispatched = False
        for criterion in config.criterion_ids:
            _, inputs = load_review_input(store,run.run_id,criterion)
            ticket = review_jobs.create_review_job(store, run.run_id, CreateReviewJobRequest(
                client_request_id="auto:"+automation_id+":"+criterion+":"+inputs.material_digest()+":"+
                    (config.resume_tickets[-1].decision_id if config.resume_tickets else "initial"),
                expected_revision_id=config.revision_id, criterion_id=criterion, model_key=config.model_key,
                preauth_id=config.effective_grant(), dry=config.dry), automation_id=automation_id)
            job = review_jobs.get_review_job(store, ticket.job_id)
            if job.status == "reviewed" and job.verdict in {"passed", "failed"}:
                continue
            if job.automation_id != automation_id:
                raise Conflict("manual_review_requires_decision")
            if job.status == "running":
                return _observe(store, automation_id, "active", "review_inflight_or_unresolved",run.run_id)
            if any(a.dispatch_state in {"claimed", "unknown"} for a in job.attempts):
                raise Conflict("review_outcome_requires_reconciliation")
            if job.status == "reviewed" and job.verdict == "unknown":
                raise Conflict("semantic_judgment_unknown")
            if job.status == "canceled":
                raise Conflict("owned_review_stopped")
            if job.status == "unknown":
                explicitly_resumed = (job.attempts and config.resume_tickets and
                    job.attempts[-1].dispatch_state == "not_dispatched" and
                    config.resume_tickets[-1].created_at > job.attempts[-1].finished_at)
                if not job.attempts or (job.attempts[-1].dispatch_state != "response_received" and not explicitly_resumed):
                    raise Conflict("review_admission_requires_decision")
                job = review_jobs.resume_review_job(store, job.job_id, ResumeReviewRequest(
                    client_request_id="automation-retry:"+automation_id+":"+str(job.version),
                    expected_version=job.version, preauth_id=config.effective_grant()))
            if job.status == "queued":
                if dispatched:
                    break
                job = review_jobs.run_review_job(store, job.job_id, model_factory=model_factory)
                dispatched = True
                if job.status == "unknown":
                    if job.attempts[-1].dispatch_state != "response_received":
                        raise Conflict("review_outcome_requires_decision")
                    return _observe(store, automation_id, "active", "invalid_response_recorded", run.run_id)
                if job.status != "reviewed" or job.verdict == "unknown":
                    raise Conflict("semantic_judgment_unknown")
                break  # At most one model invocation per advance.
        result = verify_predefined_delivery(store, run.run_id)
        latest = get_automation(store, automation_id)
        if latest.status == "active":
            _resume_verified_cycles(store, latest, run.run_id, result)
        return _observe(store, automation_id, "active", "verification_"+(result.verdict or result.reason_code), run.run_id)
    except Conflict as exc:
        latest = get_automation(store,automation_id)
        with store._connection() as conn:
            if latest.status == "active" and _inflight_state(store,conn,latest) == "review_inflight_or_unresolved":
                return _observe(store,automation_id,"active","review_inflight_or_unresolved",latest.observed_run_id)
        return _observe(store, automation_id, "needs_decision", str(exc))


def validate_cycle_resume(store, conn, automation_id, cycle):
    """Stop/scope gate shares the original Cycle resume publishing transaction."""
    config = store._get(conn,automation_id,ReviewAutomation)
    _scope(store,conn,config)
    methods = {item.criterion.id for item in store.get_revision(config.revision_id).required_checks
        if isinstance(item.criterion,SemanticReview)}
    if (config.status != "active" or config.dry or cycle.task_id != config.task_id or
            cycle.revision_id != config.revision_id or cycle.reason_code != "verification_unavailable" or
            not methods.issubset(config.criterion_ids)):
        raise Conflict("automation cannot resolve this repair decision")
