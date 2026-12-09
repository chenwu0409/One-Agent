"""Planning domain adapter for the shared durable proposal recovery protocol."""
import json
from typing import Any,Callable,TYPE_CHECKING

from ..capabilities import default_registry
from .planner import PlanningResult,_planning_payload,_admit_planning_response
from .store import Conflict,TaskStore
from . import proposal_runtime as runtime
from .proposal_runtime import ProposalAttempt,ProposalDiagnostic

if TYPE_CHECKING:
    from .planning_jobs import PlanningJob

PROTOCOL="planning-v9/admission-v1"


def _owner(job):
    return runtime.ProposalOwner(kind="planning",owner_id=job.job_id,task_id=job.task_id,
        revision_id=job.revision_id,input_version=job.revision_id,model_key=job.model_key,preauth_id=job.preauth_id,
        dry=job.dry,proposal_recovery=job.proposal_recovery,dispatch_claimed=job.dispatch_claimed,
        status="admitted" if job.status in {"proposed","needs_context"} else job.status)


class PlanningAdapter:
    def __init__(self,*,observation_only=False):
        self.observation_only=observation_only

    def read(self,store,owner_id,conn=None):
        from .planning_jobs import _get,get_job
        return _owner(_get(conn,owner_id) if conn is not None else get_job(store,owner_id))

    def _input(self,store,owner):
        from .planning_jobs import get_job
        job=get_job(store,owner.owner_id)
        from .continuation import assert_owned_dispatch
        assert_owned_dispatch(store,"planning",job.job_id,observation=self.observation_only)
        if job.status!="running" or store.get_task(owner.task_id).current_revision_id!=owner.revision_id:
            raise Conflict("planning requirements or job changed")
        if not self.observation_only:
            from .change_impact import assert_prior_effects
            with store._connection() as conn:assert_prior_effects(conn,job.task_id,job.revision_id)
        evidence=None
        if job.repair_delivery_id is not None:
            from .repair_evidence import load_repair_evidence
            evidence=load_repair_evidence(store,owner.task_id,owner.revision_id,job.repair_delivery_id)
        # The catalog is scoped to this task: experience capabilities are only
        # offered when the task's own project scope covers them.
        from ..capabilities import task_scope
        registry=default_registry(scope=task_scope(store,owner.task_id))
        from .planning_context import context_for_job
        context=context_for_job(store,job.job_id)
        from .planning_context_requests import dynamic_parent,decision_schema,disclosure
        parent=dynamic_parent(store,job)
        extra={"decision_schema":decision_schema(registry,store.get_revision(owner.revision_id),evidence),
               "context_disclosure":disclosure(parent,job)} if parent is not None else {}
        return registry,evidence,_planning_payload(store.get_revision(owner.revision_id),registry,evidence,context,**extra)

    def context(self,store,owner):
        payload=self._input(store,owner)[2]
        context=json.loads(payload[-1].content).get("planning_context")
        suffix=("/context-v3" if context.get("editable_preimage_paths") else "/context-v2" if context.get("sales_summaries") else "/context-v1") if context else ""
        if "context_disclosure" in json.loads(payload[-1].content):suffix="/context-decision-v1"
        return runtime.make_context(payload,PROTOCOL+suffix,owner.model_key)

    def claim(self,store,conn,owner):
        from .planning_jobs import _get,_event
        job=_get(conn,owner.owner_id)
        from .continuation import assert_owned_dispatch
        assert_owned_dispatch(store,"planning",job.job_id,conn=conn)
        if job.status!="running" or job.dispatch_claimed:
            raise Conflict("planning dispatch claim changed")
        job=job.model_copy(update={"dispatch_claimed":True,"detail":"dispatch_claimed"})
        conn.execute("UPDATE planning_jobs SET data=? WHERE job_id=?",(job.model_dump_json(),job.job_id))
        _event(store,conn,job,"planning.dispatch_claimed")
        return _owner(job)

    def finish(self,store,owner,detail):
        from .planning_jobs import _finish
        _finish(store,owner.owner_id,PlanningResult(status="unknown",plan=None,detail=detail))

    def admit(self,store,owner,raw,active):
        registry,evidence,_=self._input(store,owner)
        from .planning_jobs import get_job
        from .planning_context_requests import dynamic_parent,parse_decision,NeedsContextProposal,publish_request,ContextRequestRejected
        job=get_job(store,owner.owner_id)
        if dynamic_parent(store,job) is not None:
            try:
                decision=parse_decision(raw)
                if isinstance(decision,NeedsContextProposal):
                    publish_request(store,job,decision,active,observation=self.observation_only);return None
                raw=decision.plan.model_dump_json()
            except ContextRequestRejected as exc:return str(exc)
            except ValueError:return "invalid_planning_schema"
        try:
            result=_admit_planning_response(store,owner.task_id,owner.revision_id,raw,
                registry=registry,evidence=evidence,current_revision=active,
                client_request_id="planning:"+owner.owner_id,planning_job_id=owner.owner_id,planning_observation=self.observation_only)
        except Conflict as exc:
            if str(exc).startswith("editable_"):return str(exc)
            raise
        if result.status=="proposed":return None
        if result.detail in runtime.INVALID:
            from .proposal_diagnostics import planning_diagnostic
            return planning_diagnostic(raw,result.detail,registry)
        return result.detail

    def model(self,store,owner):
        from .planning_jobs import get_job,_offline_model
        from ..models import build_chat_model
        return _offline_model(store,get_job(store,owner.owner_id)) if owner.dry else build_chat_model(owner.model_key)

    def legacy(self,store,conn,owner):
        from .planning_jobs import _get,_reconcile_job
        _reconcile_job(store,conn,_get(conn,owner.owner_id))


def _attempts(conn,job):
    return runtime._attempts(conn,_owner(job))


def _mark_admitted(store,conn,job,plan_id):
    if job.proposal_recovery=="none" and not _attempts(conn,job):
        return  # Historical single-call committed windows have no proposal journal.
    runtime.mark_admitted(store,conn,_owner(job),plan_id)


def observe_received_job(store,job_id):
    """Admit saved facts under a paused owner, with no dispatch/correction path."""
    from .planning_jobs import get_job
    job=get_job(store,job_id)
    runtime.advance_proposal(store,job_id,PlanningAdapter(observation_only=True),
        single_attempt=job.proposal_recovery=="none",observation_only=True)
    return get_job(store,job_id)


def paused_received_job(store,job):
    from .ownership import find_owner
    parent=find_owner(store,"planning",job.job_id)
    if parent is None or parent.disposition!="needs_decision" or job.status!="running":return False
    with store._connection() as conn:
        history=_attempts(conn,job)
    return bool(history and history[-1].status=="received")


def run_recoverable_job(store: TaskStore,job_id: str,*,model_factory: Callable[[str],Any] | None=None) -> "PlanningJob":
    from .planning_jobs import get_job
    runtime.advance_proposal(store,job_id,PlanningAdapter(),model_factory=model_factory)
    return get_job(store,job_id)


def run_single_repair_job(store: TaskStore,job_id: str,*,model_factory: Callable[[str],Any] | None=None) -> "PlanningJob":
    from .planning_jobs import get_job
    job=get_job(store,job_id)
    if job.proposal_recovery!="none" or job.repair_delivery_id is None:
        raise Conflict("single proposal journal requires a single-call repair job")
    return run_single_job(store,job_id,model_factory=model_factory)


def run_single_job(store: TaskStore,job_id: str,*,model_factory: Callable[[str],Any] | None=None) -> "PlanningJob":
    from .planning_jobs import get_job
    if get_job(store,job_id).proposal_recovery!="none":
        raise Conflict("single proposal journal requires the single-call policy")
    runtime.advance_proposal(store,job_id,PlanningAdapter(),model_factory=model_factory,single_attempt=True)
    return get_job(store,job_id)
