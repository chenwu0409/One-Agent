"""Record an explicit resolved decision; never redispatch an unknown outcome."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4
from .. import budget,cancel,preauth
from ..models import get_spec
from ..execution.tools import ExecutionBlocked,authorization_scope
from .models import Action,Run,RunStatus
from .store import Conflict
from .planning_jobs import PlanningJob
from .continuation_models import ContinuationResumeDecision,ResumeContinuationRequest,TaskContinuation
from .ownership import owned_work


RESOLVABLE={"prior_revision_actions_unresolved","task_has_unowned_work","project_unavailable","project_workspace_changed","authorization_unavailable",
    "authorization_required","execution_requires_decision","planning_authorization_mismatch","review_authorization_unavailable",
    "task_budget_exhausted","planning_model_unavailable","planning_context_stale","owned_work_unavailable",
    "continuation_control_unavailable","code_check_binding_unavailable","planning_not_dispatched",
    "review requires effective explicit model authorization","budget_reconciliation_or_capacity","review_outcome_requires_decision",
    "code_check_reconciliation_required","planning_result_pending","plan_file_scope_changed"}


@dataclass(frozen=True)
class ResumeWork:
    jobs: tuple[PlanningJob,...]
    runs: tuple[Run,...]
    actions: tuple[Action,...]
    blocked_cycle_id: str | None


def _known_work(store,conn,item):
    from .planning_jobs import _get as get_job
    from .proposal_attempts import _attempts
    from .repair import RepairCycle
    from ..verification.automation_models import ReviewAutomation
    from ..verification.code_jobs import _get as get_code_job
    from .orchestrator import _verify_reusable
    run_ids,job_ids=owned_work(conn,item)
    jobs=tuple(get_job(conn,identity) for identity in sorted(job_ids))
    for job in jobs:
        if (job.status not in {"running","proposed","needs_context"} or (job.status=="running" and
                (job.dispatch_claimed or _attempts(conn,job)))):
            raise Conflict("resume_requires_known_planning_outcome")
    runs=tuple(store._get(conn,identity,Run) for identity in sorted(run_ids))
    for run in runs:
        if cancel.stop_requested(run.run_id):raise Conflict("resume_requires_known_execution_outcome")
        if run.run_id in item.context_run_ids:
            if run.status not in {RunStatus.QUEUED,RunStatus.ENDED}:
                raise Conflict("resume_requires_known_execution_outcome")
            continue
        if run.status!=RunStatus.ENDED:
            if (run.problem is not None and (run.problem.business_decision is not None or
                    run.problem.code not in {"authorization_required","step_execution_error","supervision_execution_error"})):
                raise Conflict("resume_requires_original_execution_decision")
            if run.status==RunStatus.WAITING_DECISION and (run.problem is None or run.problem.code!="authorization_required"):
                raise Conflict("resume_requires_original_execution_decision")
            store._recovery_run(conn,run.run_id,run.version)
    actions=tuple(action for row in conn.execute("SELECT data FROM actions WHERE task_id=? AND revision_id=? ORDER BY rowid",(item.task_id,item.revision_id))
                  if (action:=Action.model_validate_json(row[0])).run_id in run_ids)
    try:_verify_reusable(store,actions,Path(item.workspace))
    except (ExecutionBlocked,OSError,ValueError) as exc:
        raise Conflict("resume_requires_known_execution_outcome") from exc
    for identity in item.code_check_job_ids:
        from ..verification.code_jobs import can_resume_not_dispatched
        code_job=get_code_job(conn,identity)
        if code_job.status not in {"queued","checked"} and not can_resume_not_dispatched(code_job):
            raise Conflict("resume_requires_known_check_outcome")
    blocked_cycle=None
    if item.repair_cycle_id:
        cycle=store._get(conn,item.repair_cycle_id,RepairCycle)
        if cycle.status=="needs_decision":
            if cycle.reason_code=="execution_requires_decision":blocked_cycle=cycle.cycle_id
            elif cycle.reason_code!="verification_unavailable":raise Conflict("resume_requires_original_child_decision")
        elif cycle.status not in {"active","planning","executing","verified"}:
            raise Conflict("resume_requires_original_child_decision")
    if item.review_automation_id:
        config=store._get(conn,item.review_automation_id,ReviewAutomation)
        from ..verification.automation import _jobs
        if config.status=="stopped" or any(job.status in {"running","canceled"} or (job.status=="reviewed" and job.verdict=="unknown") or
                any(a.dispatch_state in {"claimed","unknown"} for a in job.attempts) for job in _jobs(store,conn,config)):
            raise Conflict("resume_requires_original_child_decision")
    return ResumeWork(jobs,runs,actions,blocked_cycle)


def _authorization_targets(store,conn,item,candidate,work):
    old,new=item.effective_policy(),candidate.effective_policy()
    planning_ids=tuple(job.job_id for job in work.jobs if job.status=="running" and job.preauth_id!=new.planning_grant_ref)
    review_id=None
    if item.review_automation_id:
        from ..verification.automation_models import ReviewAutomation
        config=store._get(conn,item.review_automation_id,ReviewAutomation)
        if old.review!=new.review or config.status=="needs_decision":review_id=config.automation_id
    changed_codes={change.criterion_id for change in candidate.resume_decisions[-1].grants.code_grants}
    code_ids=()
    if changed_codes:
        from ..verification.code_jobs import _get
        code_ids=tuple(identity for identity in item.code_check_job_ids if (job:=_get(conn,identity)).criterion_id in changed_codes and job.status!="checked")
    from ..verification.code_jobs import _get as get_code_job
    if any(get_code_job(conn,identity).status=="unknown" and identity not in code_ids for identity in item.code_check_job_ids):
        raise Conflict("resume_requires_explicit_code_decision")
    execution_changed=old.execution_grant_ref!=new.execution_grant_ref
    run_ids=tuple(run.run_id for run in work.runs if run.run_id not in item.context_run_ids and run.status!=RunStatus.ENDED
                  and (execution_changed or run.status!=RunStatus.QUEUED))
    if execution_changed or run_ids:
        for action in work.actions:
            if action.state=="intent" and action.reservation_ref is None:
                decision=preauth.check(authorization_scope(action),preauth_id=new.execution_grant_ref,calls=1)
                if not decision.allowed:raise Conflict("resume_execution_authorization_unavailable")
    return planning_ids,run_ids,code_ids,review_id


def resume_continuation(store,identity,request: ResumeContinuationRequest,*,actor):
    from .continuation import _command,_guard,_update
    if not actor.strip():raise ValueError("authenticated resume actor required")
    def update(conn,item):
        if item.disposition!="needs_decision" or item.reason_code not in RESOLVABLE:
            raise Conflict("continuation_decision_requires_underlying_resolution")
        if item.lease_expires_at is not None and item.lease_expires_at>store._now():
            raise Conflict("continuation_still_has_active_worker")
        decision=ContinuationResumeDecision(decision_id=uuid4().hex,continuation_id=item.continuation_id,
            task_id=item.task_id,revision_id=item.revision_id,from_version=item.version,decision_ref=request.decision_ref,
            actor=actor,created_at=store._now(),grants=request.grants)
        candidate=TaskContinuation.model_validate({**item.model_dump(),"resume_decisions":(*item.resume_decisions,decision),
            "enabled":True,"enabled_at":item.enabled_at or store._now(),"disposition":"active"})
        work=_known_work(store,conn,item)
        planning_ids,run_ids,code_ids,review_id=_authorization_targets(store,conn,item,candidate,work)
        decision=decision.model_copy(update={"rebound_planning_job_ids":planning_ids,"authorized_run_ids":run_ids,
            "resumed_repair_cycle_id":work.blocked_cycle_id,"rebound_code_job_ids":code_ids,"resumed_review_automation_id":review_id})
        candidate=TaskContinuation.model_validate({**candidate.model_dump(),"resume_decisions":(*item.resume_decisions,decision)})
        try:get_spec(candidate.policy.planning_model_key)
        except KeyError as exc:raise Conflict("planning_model_unavailable") from exc
        reason=_guard(store,candidate)
        if reason:raise Conflict("continuation_resume_blocker_unresolved:"+reason)
        if budget.check(item.task_id).get("pending_calls")!=0:
            raise Conflict("continuation_resume_requires_budget_reconciliation")
        from .planning_jobs import _rebind_unclaimed_job
        for job_id in planning_ids:_rebind_unclaimed_job(store,conn,job_id,decision)
        for run in work.runs:
            if run.run_id in run_ids:store._approve_recovery(conn,run.run_id,run.version,item.continuation_id)
        if review_id:
            from ..verification.automation import _authorize_automation
            from ..verification.automation_models import ReviewAutomation
            _authorize_automation(store,conn,store._get(conn,review_id,ReviewAutomation),candidate.effective_policy().review.preauth_id,
                parent_candidate=candidate,parent_decision_id=decision.decision_id)
        from ..verification.code_jobs import _rebind_unclaimed_job as rebind_code
        for identity in code_ids:rebind_code(store,conn,identity,decision)
        return _update(store,conn,item,resume_decisions=(*item.resume_decisions,decision),enabled=True,enabled_at=candidate.enabled_at,
            disposition="active",reason_code="resumed_after_decision",lease_owner=None,lease_expires_at=None)
    return _command(store,identity,request,"continuation.resume:",update)
