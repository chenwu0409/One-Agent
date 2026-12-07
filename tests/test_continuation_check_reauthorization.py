"""Explicit synthetic providers and isolated receipts; no real processes or models."""
from m2_test_support import deny_real_network
import pytest
from apcore import preauth
from apcore.execution import isolated_checks
from apcore.service import ServiceError
from apcore.tasks.continuation import get_continuation,stop_continuation
from apcore.tasks.store import Conflict
from apcore.verification import automation,code_jobs,review_jobs
from apcore.verification.automatic import get_automatic_verification
from test_task_continuation import setup,advance,command
from test_continuation_review import semantic_setup,stages
from test_continuation_code_checks import code_state,drive
from test_continuation_resume import request,new_grant,finish
from test_code_check_jobs import fake_capture


def test_established_review_configuration_reauthorizes_through_original_ticket(setup,monkeypatch):
    state=semantic_setup(setup,monkeypatch)
    store,local,task,_,pg,old,root,model=state
    item=stages(state,5);before=automation.get_automation(store,item.review_automation_id)
    assert before.status=="active" and not before.owned_job_ids and model.cursor==1
    preauth.revoke(old.id);item=advance(store,item,model,"revoke-review")
    fresh=new_grant(["model.m27"])
    item=local.resume_task_continuation(item.continuation_id,request(item,grants={"review_grant_ref":fresh.id}))
    config=automation.get_automation(store,before.automation_id)
    assert config.preauth_id==old.id and config.effective_grant()==fresh.id
    assert config.resume_tickets[-1].parent_decision_id==item.resume_decisions[-1].decision_id
    assert item.resume_decisions[-1].resumed_review_automation_id==config.automation_id
    assert config.max_model_calls==before.max_model_calls and model.cursor==1
    final=finish(store,item)
    assert final.disposition=="closed",final
    assert final.review_automation_id==before.automation_id and model.cursor==2
    assert preauth.get(old.id).calls_used==0 and preauth.get(fresh.id).calls_used==1


def test_existing_queued_review_keeps_job_and_frozen_original_authorization(setup,monkeypatch):
    state=semantic_setup(setup,monkeypatch)
    store,local,task,_,pg,old,root,model=state
    item=stages(state,5)
    original=review_jobs.run_review_job
    def unavailable(*args,**kwargs):raise Conflict("review requires effective explicit model authorization")
    monkeypatch.setattr(review_jobs,"run_review_job",unavailable)
    item=advance(store,item,model,"pause-before-review-dispatch")
    config=automation.get_automation(store,item.review_automation_id)
    job=review_jobs.get_review_job(store,config.owned_job_ids[0])
    assert job.status=="queued" and not job.attempts and config.status=="needs_decision"
    preauth.revoke(old.id);fresh=new_grant(["model.m27"])
    item=local.resume_task_continuation(item.continuation_id,request(item,grants={"review_grant_ref":fresh.id}))
    monkeypatch.setattr(review_jobs,"run_review_job",original)
    final=finish(store,item);assert final.disposition=="closed",final
    config=automation.get_automation(store,config.automation_id)
    result=review_jobs.get_review_job(store,job.job_id)
    assert config.owned_job_ids==(job.job_id,) and result.preauth_id==old.id
    assert len(result.attempts)==1 and result.attempts[0].preauth_id==fresh.id
    assert preauth.get(old.id).calls_used==0 and preauth.get(fresh.id).calls_used==1 and model.cursor==2


def test_existing_queued_code_check_rebinds_once_without_resetting_input_or_count(setup,monkeypatch):
    state=code_state(setup,monkeypatch)
    store,local,task,_,pg,old,root,model,calls=state
    item=drive(state,stop_when=lambda value:bool(value.code_check_job_ids))
    original=code_jobs._stored(store,item.code_check_job_ids[0]);preauth.revoke(old.id)
    item=local.advance_task_continuation(item.continuation_id,command(item,"revoked-code"))
    fresh=new_grant([local.get_check_dispatch_scope(task.task_id,"criterion-1").authorization_scope])
    req=request(item,grants={"code_grants":[{"criterion_id":"criterion-1","preauth_id":fresh.id}]})
    resumed=local.resume_task_continuation(item.continuation_id,req)
    rebound=code_jobs._stored(store,original.job_id)
    assert rebound.status=="queued" and not rebound.dispatch_claimed and not calls
    assert rebound.inputs==original.inputs and rebound.authorization==original.authorization and rebound.runner_digest==original.runner_digest
    assert rebound.preauth_id==fresh.id and rebound.authorization_decision_ids==(resumed.resume_decisions[-1].decision_id,)
    assert resumed.resume_decisions[-1].rebound_code_job_ids==(original.job_id,)
    assert local.resume_task_continuation(item.continuation_id,req)==resumed
    final=finish(store,resumed);assert final.disposition=="closed",final
    assert final.code_check_job_ids[0]==original.job_id and len(calls)==2 and len(model.plans)==2
    assert preauth.get(old.id).calls_used==0 and preauth.get(fresh.id).calls_used==2


def test_parent_and_check_authorization_roll_back_together(setup,monkeypatch):
    state=code_state(setup,monkeypatch)
    store,local,task,_,pg,old,root,model,calls=state
    item=drive(state,stop_when=lambda value:bool(value.code_check_job_ids))
    original=code_jobs._stored(store,item.code_check_job_ids[0]);preauth.revoke(old.id)
    item=local.advance_task_continuation(item.continuation_id,command(item,"revoke"))
    fresh=new_grant([local.get_check_dispatch_scope(task.task_id,"criterion-1").authorization_scope])
    def crash(*args,**kwargs):raise OSError("Synthetic failure after child rebind")
    monkeypatch.setattr("apcore.tasks.continuation_resume._update",crash,raising=False)
    # _update is imported inside the entry; patch its authoritative provider.
    monkeypatch.setattr("apcore.tasks.continuation._update",crash)
    with pytest.raises(ServiceError):
        local.resume_task_continuation(item.continuation_id,request(item,grants={"code_grants":[{"criterion_id":"criterion-1","preauth_id":fresh.id}]}))
    assert code_jobs._stored(store,original.job_id)==original
    assert get_continuation(store,item.continuation_id)==item and not calls
    assert preauth.get(fresh.id).calls_used==0


def saved_capture_before_parent_pause(state,monkeypatch):
    store,local,task,_,pg,grant,root,model,calls=state
    item=drive(state,stop_when=lambda value:bool(value.code_check_job_ids))
    class Crash(BaseException):pass
    def execute(job_id,inputs,digest,**kwargs):
        calls.append(job_id);fake_capture(job_id,inputs,digest,"failed")
        raise Crash("Synthetic exit after durable capture before admission")
    monkeypatch.setattr(isolated_checks,"execute",execute)
    with pytest.raises(Crash):code_jobs.run_code_job(store,item.code_check_job_ids[0])
    preauth.revoke(grant.id)
    item=local.advance_task_continuation(item.continuation_id,command(item,"observe-revoked-capture"))
    assert item.disposition=="needs_decision" and len(calls)==1
    return item


def test_saved_capture_is_admitted_while_parent_waits_without_dispatch_or_delivery(setup,monkeypatch):
    state=code_state(setup,monkeypatch)
    store,local,task,_,pg,old,root,model,calls=state
    item=saved_capture_before_parent_pause(state,monkeypatch)
    job_id=item.code_check_job_ids[0]
    observed=code_jobs.run_code_job(store,job_id)
    assert observed.status=="checked" and observed.result.verdict=="failed",observed
    assert code_jobs._reservation_proof(code_jobs._stored(store,job_id))
    assert len(calls)==1 and len(model.plans)==1 and preauth.get(old.id).calls_used==1
    assert get_continuation(store,item.continuation_id)==item
    assert get_automatic_verification(store,item.run_id) is None
    assert code_jobs.run_code_job(store,job_id)==observed and len(calls)==1


@pytest.mark.parametrize("change",["stop","material"])
def test_saved_capture_cannot_publish_definite_result_after_stop_or_material_change(setup,monkeypatch,change):
    state=code_state(setup,monkeypatch)
    store,local,task,_,pg,old,root,model,calls=state
    item=saved_capture_before_parent_pause(state,monkeypatch)
    if change=="stop":stop_continuation(store,item.continuation_id,command(item,"stop"))
    else:root.joinpath("discount.py").write_text("Different current source",encoding="utf-8")
    observed=code_jobs.run_code_job(store,item.code_check_job_ids[0])
    assert observed.status=="unknown" and len(calls)==1
    assert get_automatic_verification(store,item.run_id) is None
    with pytest.raises(ServiceError):local.resume_task_continuation(item.continuation_id,request(get_continuation(store,item.continuation_id)))
    assert len(calls)==1


def test_unknown_code_without_capture_cannot_use_new_grant_to_retry(setup,monkeypatch):
    state=code_state(setup,monkeypatch,unknown=True)
    store,local,task,_,pg,old,root,model,calls=state
    item=drive(state);job_id=item.code_check_job_ids[0]
    fresh=new_grant([local.get_check_dispatch_scope(task.task_id,"criterion-1").authorization_scope])
    with pytest.raises(ServiceError,match="resume_requires_known_check_outcome"):
        local.resume_task_continuation(item.continuation_id,request(item,grants={"code_grants":[{"criterion_id":"criterion-1","preauth_id":fresh.id}]}))
    assert len(calls)==1 and len(model.plans)==1 and code_jobs._stored(store,job_id).preauth_id==old.id
    assert not get_continuation(store,item.continuation_id).resume_decisions
