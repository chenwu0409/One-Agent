"""Immutable structural change evidence and live prior-revision action fencing."""
from datetime import datetime
from uuid import uuid4
from typing import Literal
from pydantic import Field
from ..records import Record
from .models import Action,Revision,RevisionSpec,Run
from .planning import ValidatedPlan
from .store import Conflict,NotFound


class AffectedPlan(Record):
    plan_id: str
    step_ids: tuple[str,...]


class RevisionImpact(Record):
    schema_version: int = Field(default=1,ge=1,le=1,strict=True)
    version: int = Field(default=1,ge=1,le=1,strict=True)
    impact_id: str
    task_id: str
    from_revision_id: str
    to_revision_id: str
    created_at: datetime
    changed_fields: tuple[str,...]
    changed_criterion_ids: tuple[str,...]
    affected_plans: tuple[AffectedPlan,...]
    checks_to_reassess: tuple[str,...]
    grant_refs_to_reassess: tuple[str,...]
    inflight_action_refs: tuple[str,...]


class RevisionImpactView(Record):
    impact: RevisionImpact
    unresolved_action_refs: tuple[str,...]
    status: Literal["reconciliation_required","ready_for_replanning"]


def unresolved_actions(conn,task_id,revision_id):
    revision=_revision(conn,revision_id)
    if revision.task_id!=task_id:raise Conflict("revision impact task mismatch")
    pending=[]
    for row in conn.execute("SELECT data FROM actions WHERE task_id=? ORDER BY rowid",(task_id,)):
        action=Action.model_validate_json(row[0])
        source=_revision(conn,action.revision_id)
        if source.task_id!=task_id:raise Conflict("action revision task mismatch")
        if source.sequence<revision.sequence and action.state in {"dispatched","unknown"}:pending.append(action.action_id)
    return tuple(pending)


def _revision(conn,identity):
    row=conn.execute("SELECT data FROM records WHERE id=? AND kind='Revision'",(identity,)).fetchone()
    if row is None:raise NotFound(identity)
    return Revision.model_validate_json(row[0])


def assert_prior_effects(conn,task_id,revision_id):
    if unresolved_actions(conn,task_id,revision_id):raise Conflict("prior_revision_actions_unresolved")


def record_impact(store,conn,old,new):
    old_data={k:getattr(old,k) for k in RevisionSpec.model_fields}
    changed=tuple(k for k in RevisionSpec.model_fields if old_data[k]!=getattr(new,k))
    old_checks={r.criterion.id:r for r in old.required_checks}
    new_checks={r.criterion.id:r for r in new.required_checks}
    ids=tuple("criterion-"+str(n+1) for n in range(max(len(old.criteria),len(new.criteria))))
    changed_ids=tuple(i for n,i in enumerate(ids) if n>=len(old.criteria) or n>=len(new.criteria) or
        old.criteria[n]!=new.criteria[n] or old_checks.get(i)!=new_checks.get(i))
    broad=bool(set(changed)-{"criteria","required_checks"})
    affected=[]
    for row in conn.execute("SELECT data FROM plans WHERE revision_id=? ORDER BY rowid",(old.revision_id,)):
        plan=ValidatedPlan.model_validate_json(row[0])
        steps={s.id for s in plan.steps if broad or set(s.acceptance_ids)&set(changed_ids)}
        while True:
            next_steps=steps|{s.id for s in plan.steps if set(s.depends_on)&steps}
            if steps==next_steps:break
            steps=next_steps
        affected.append(AffectedPlan(plan_id=plan.plan_id,step_ids=tuple(s.id for s in plan.steps if s.id in steps)))
    grants=set()
    for row in conn.execute("SELECT data FROM records WHERE kind='Run' AND task_id=?",(new.task_id,)):
        run=Run.model_validate_json(row[0])
        if run.revision_id==old.revision_id and run.execution_config:grants.add(run.execution_config.preauth_id)
    from .continuation_models import TaskContinuation
    for row in conn.execute("SELECT data FROM records WHERE kind='TaskContinuation' AND task_id=?",(new.task_id,)):
        parent=TaskContinuation.model_validate_json(row[0])
        if parent.revision_id!=old.revision_id:continue
        policy=parent.effective_policy();grants.update((policy.planning_grant_ref,policy.execution_grant_ref))
        if policy.review:grants.add(policy.review.preauth_id)
        grants.update(binding.preauth_id for binding in policy.code_checks)
    item=RevisionImpact(impact_id=uuid4().hex,task_id=new.task_id,from_revision_id=old.revision_id,
        to_revision_id=new.revision_id,created_at=store._now(),changed_fields=changed,changed_criterion_ids=changed_ids,
        affected_plans=tuple(affected),checks_to_reassess=ids if broad else changed_ids,
        grant_refs_to_reassess=tuple(sorted(grants)),inflight_action_refs=unresolved_actions(conn,new.task_id,new.revision_id))
    conn.execute("INSERT INTO records VALUES (?,?,?,?)",(item.impact_id,"RevisionImpact",item.task_id,item.model_dump_json()))
    conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",(item.task_id,item.impact_id,"revision.impact_recorded",item.created_at.isoformat()))
    return item


def _view(conn,item):
    unresolved=unresolved_actions(conn,item.task_id,item.to_revision_id)
    return RevisionImpactView(impact=item,unresolved_action_refs=unresolved,
        status="reconciliation_required" if unresolved else "ready_for_replanning")


def get_impact(store,task_id,impact_id):
    with store._connection() as conn:
        item=store._get(conn,impact_id,RevisionImpact)
        if item.task_id!=task_id:raise NotFound(impact_id)
        return _view(conn,item)


def list_impacts(store,task_id):
    from .models import Task
    with store._connection() as conn:
        store._get(conn,task_id,Task)
        return tuple(_view(conn,RevisionImpact.model_validate_json(row[0])) for row in conn.execute(
            "SELECT data FROM records WHERE kind='RevisionImpact' AND task_id=? ORDER BY rowid DESC LIMIT 50",(task_id,)))
