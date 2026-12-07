"""Proven non-dispatch gets one explicit recovery; synthetic runner, no OS calls."""
from m2_test_support import deny_real_network
import pytest
from apcore import preauth
from apcore.execution import isolated_checks as transport
from apcore.service import ServiceError
from apcore.tasks.continuation import get_continuation,stop_continuation
from apcore.tasks.check_capacity import assert_check_capacity
from apcore.verification import code_jobs
from test_task_continuation import setup,command
from test_continuation_code_checks import code_state,drive
from test_continuation_resume import request,new_grant,finish


def not_dispatched(setup,monkeypatch,*,preflight=False):
    state=code_state(setup,monkeypatch)
    store,local,task,_,pg,grant,root,model,calls=state
    item=drive(state,stop_when=lambda v:bool(v.code_check_job_ids))
    original=transport.execute;verify=transport.verify_runner
    def unavailable(*args,**kwargs):raise transport.RunnerUnavailable("Synthetic proof: project process not started")
    monkeypatch.setattr(transport,"verify_runner" if preflight else "execute",unavailable)
    item=local.advance_task_continuation(item.continuation_id,command(item,"no-process"))
    job=code_jobs._stored(store,item.code_check_job_ids[0])
    assert item.disposition=="needs_decision" and job.status=="unknown" and not calls
    assert len(job.non_dispatch_events)==1 and code_jobs.can_resume_not_dispatched(job)
    assert preauth.get(grant.id).calls_used==0 and preauth.get(grant.id).calls_reserved==0
    return state,item,job,original,verify


@pytest.mark.parametrize("preflight",[False,True])
def test_explicit_resume_same_job_preserves_proof_and_original_reservation(setup,monkeypatch,preflight):
    state,item,job,execute,verify=not_dispatched(setup,monkeypatch,preflight=preflight)
    store,local,task,_,pg,old,root,model,calls=state
    assert job.dispatch_claimed is (not preflight)
    assert code_jobs.run_code_job(store,job.job_id)==job.public() and not calls
    fresh=new_grant([local.get_check_dispatch_scope(task.task_id,"criterion-1").authorization_scope])
    req=request(item,grants={"code_grants":[{"criterion_id":"criterion-1","preauth_id":fresh.id}]})
    resumed=local.resume_task_continuation(item.continuation_id,req)
    rebound=code_jobs._stored(store,job.job_id)
    assert rebound.status=="queued" and not rebound.dispatch_claimed and rebound.reservation_id is None
    assert rebound.inputs==job.inputs and rebound.input_manifest_digest==job.input_manifest_digest
    event=rebound.non_dispatch_events[0]
    assert event.model_dump(exclude={"resumed_decision_id"})==job.non_dispatch_events[0].model_dump(exclude={"resumed_decision_id"})
    assert event.resumed_decision_id==resumed.resume_decisions[-1].decision_id
    assert rebound.has_dispatch_qualification is (not preflight)
    assert local.resume_task_continuation(item.continuation_id,req)==resumed
    monkeypatch.setattr(transport,"execute",execute);monkeypatch.setattr(transport,"verify_runner",verify)
    final=finish(store,resumed)
    assert final.disposition=="closed",final
    assert final.code_check_job_ids[0]==job.job_id and len(calls)==2 and len(model.plans)==2
    assert preauth.get(old.id).calls_used==0 and preauth.get(fresh.id).calls_used==2
    if job.reservation_id:
        reservation=next(r for r in preauth.get(old.id).reservations if r['id']==job.reservation_id)
        assert reservation['state']==preauth.RELEASED


def test_capacity_counts_historical_claim_while_original_job_is_queued_again(setup,monkeypatch):
    state,item,job,_,_=not_dispatched(setup,monkeypatch)
    store,local,task,_,pg,grant,root,model,calls=state
    resumed=local.resume_task_continuation(item.continuation_id,request(item,grants={"code_grants":[{"criterion_id":"criterion-1","preauth_id":grant.id}]}))
    assert code_jobs._stored(store,job.job_id).has_dispatch_qualification
    from apcore.tasks.continuation import _put
    with store._connection(write=True) as conn:
        current=get_continuation(store,item.continuation_id)
        policy=current.policy.model_copy(update={"max_check_dispatches":1,
            "code_checks":tuple(b.model_copy(update={"max_dispatches":1}) for b in current.policy.code_checks)})
        _put(store,conn,current.model_copy(update={"policy":policy}))
    from apcore.tasks.store import Conflict
    with store._connection() as conn:
        with pytest.raises(Conflict,match="continuation_check_call_limit"):assert_check_capacity(store,conn,task.task_id,claimed=False)
        assert_check_capacity(store,conn,task.task_id,claimed=True)
    assert not calls and len(model.plans)==1


@pytest.mark.parametrize("change",["no_explicit_grant","material","stop","capture","missing_release"])
def test_explicit_resume_refuses_unproven_or_changed_conditions(setup,monkeypatch,change):
    state,item,job,_,_=not_dispatched(setup,monkeypatch)
    store,local,task,_,pg,grant,root,model,calls=state
    grants={"code_grants":[{"criterion_id":"criterion-1","preauth_id":grant.id}]}
    if change=="no_explicit_grant":grants={}
    elif change=="material":root.joinpath("discount.py").write_text("different current source",encoding="utf-8")
    elif change=="stop":item=stop_continuation(store,item.continuation_id,command(item,"stop"))
    elif change=="capture":
        path=transport.response_path(job.job_id);path.parent.mkdir(parents=True,exist_ok=True);path.write_text("Unreconciled response fact",encoding="utf-8")
    else:
        original=preauth.get
        def no_release(identity,*args,**kwargs):
            result=original(identity,*args,**kwargs)
            if identity==grant.id:result.reservations=[]
            return result
        monkeypatch.setattr(preauth,"get",no_release)
    with pytest.raises(ServiceError):local.resume_task_continuation(item.continuation_id,request(item,grants=grants))
    assert not get_continuation(store,item.continuation_id).resume_decisions and not calls and len(model.plans)==1
    assert code_jobs._stored(store,job.job_id).preauth_id==grant.id


def test_second_proven_non_dispatch_is_not_unbounded_retry_permission(setup,monkeypatch):
    state,item,job,_,_=not_dispatched(setup,monkeypatch)
    store,local,task,_,pg,grant,root,model,calls=state
    grants={"code_grants":[{"criterion_id":"criterion-1","preauth_id":grant.id}]}
    resumed=local.resume_task_continuation(item.continuation_id,request(item,grants=grants))
    again=local.advance_task_continuation(item.continuation_id,command(resumed,"again-no-process"))
    actual=code_jobs._stored(store,job.job_id)
    assert actual.status=="unknown" and len(actual.non_dispatch_events)==2
    assert not code_jobs.can_resume_not_dispatched(actual)
    with pytest.raises(ServiceError):local.resume_task_continuation(item.continuation_id,request(again,"second-decision",grants))
    assert len(get_continuation(store,item.continuation_id).resume_decisions)==1
    assert not calls and len(model.plans)==1 and preauth.get(grant.id).calls_used==0
