"""Saved response admission is factual only, never permission for another model call."""
from m2_test_support import deny_real_network
import json,os,subprocess,sys
import pytest
from langchain_core.messages import AIMessage
from apcore import preauth
from apcore.fake import ScriptedChatModel
from apcore.tasks import proposal_attempts
from apcore.tasks.continuation import get_continuation,stop_continuation
from apcore.tasks.planning_jobs import get_job,run_job,reconcile_job
from apcore.tasks.proposal_attempts import _attempts
from apcore.tasks.store import Conflict
from test_task_continuation import setup,begin,advance,command
from test_continuation_resume import request,finish,new_grant
from test_planning_context_requests import dynamic_setup,PlanningContextRequest


def paused_response(setup,monkeypatch,*,model=None):
    store,local,task,body,grant,root,default,_=setup
    model=model or default
    item=advance(store,begin(setup),model,"job")
    original=proposal_attempts._admit_planning_response
    def crash(*args,**kwargs):raise OSError("Synthetic exit after original response saved")
    monkeypatch.setattr(proposal_attempts,"_admit_planning_response",crash)
    item=advance(store,item,model,"response")
    monkeypatch.setattr(proposal_attempts,"_admit_planning_response",original)
    assert item.reason_code=="planning_result_pending" and item.disposition=="needs_decision"
    job=get_job(store,item.planning_job_id)
    with store._connection() as conn:assert _attempts(conn,job)[-1].status=="received"
    return item


def test_paused_saved_plan_admission_does_not_dispatch_or_resume_and_then_same_job_finishes(setup,monkeypatch):
    store,local,task,_,grant,root,model,_=setup
    item=paused_response(setup,monkeypatch)
    preauth.revoke(grant.id)
    job=run_job(store,item.planning_job_id,model_factory=lambda _:pytest.fail("No new model"))
    assert job.status=="proposed" and model.cursor==1
    assert get_continuation(store,item.continuation_id)==item
    assert not root.joinpath("report.txt").exists() and not item.run_id
    with store._connection() as conn:assert _attempts(conn,job)[-1].status=="admitted"
    assert reconcile_job(store,job.job_id)==job
    fresh=new_grant()
    resumed=local.resume_task_continuation(item.continuation_id,request(item,grants={"planning_grant_ref":fresh.id,"execution_grant_ref":fresh.id}))
    final=finish(store,resumed)
    assert final.disposition=="closed" and final.planning_job_id==job.job_id
    assert model.cursor==1 and preauth.get(grant.id).calls_used==1 and preauth.get(fresh.id).calls_used==1
    assert local.get_delivery_acceptance(final.delivery_id) is None


def test_new_process_admits_original_response_without_network_or_new_work(setup,monkeypatch):
    store,local,task,_,grant,root,model,_=setup
    item=paused_response(setup,monkeypatch)
    preauth.revoke(grant.id)
    code="""
import sys,socket
from apcore.tasks.store import TaskStore
from apcore.tasks.planning_jobs import reconcile_job
def denied(*args,**kwargs):raise AssertionError('No new model/network')
socket.socket=denied
job=reconcile_job(TaskStore(),sys.argv[1]);assert job.status=='proposed',job
print(job.plan_id)
"""
    result=subprocess.run([sys.executable,"-c",code,item.planning_job_id],capture_output=True,text=True,timeout=90,env=dict(os.environ))
    assert result.returncode==0,result.stderr
    assert result.stdout.strip() and model.cursor==1 and preauth.get(grant.id).calls_used==1
    assert get_continuation(store,item.continuation_id)==item and not root.joinpath("report.txt").exists()


@pytest.mark.parametrize("change",["stop","model"])
def test_saved_plan_refuses_changed_authority_or_model_without_destroying_received_fact(setup,monkeypatch,change):
    store,local,task,_,grant,root,model,_=setup
    item=paused_response(setup,monkeypatch)
    if change=="stop":stop_continuation(store,item.continuation_id,command(item,"stop"))
    else:
        original=proposal_attempts.runtime.make_context
        def different(*args,**kwargs):
            value=original(*args,**kwargs)
            return proposal_attempts.runtime.ProposalContext(value.messages,value.protocol_version,"different-model-context")
        monkeypatch.setattr(proposal_attempts.runtime,"make_context",different)
    try:run_job(store,item.planning_job_id,model_factory=lambda _:pytest.fail("No new model"))
    except Conflict:pass
    assert not local.list_task_plans(task.task_id) and model.cursor==1
    with store._connection() as conn:assert _attempts(conn,get_job(store,item.planning_job_id))[-1].status=="received"
    assert not root.joinpath("report.txt").exists()


def test_invalid_saved_response_is_not_corrected_or_finished_as_retryable_unknown(setup,monkeypatch):
    store,local,task,_,grant,root,_,_=setup
    model=ScriptedChatModel(script=[AIMessage(content="invalid saved response",response_metadata={"apcore_offline":True})])
    item=paused_response(setup,monkeypatch,model=model)
    for _ in range(2):
        assert run_job(store,item.planning_job_id,model_factory=lambda _:pytest.fail("No correction" )).status=="running"
    with store._connection() as conn:
        history=_attempts(conn,get_job(store,item.planning_job_id))
        assert len(history)==1 and history[0].status=="received"
    assert model.cursor==1 and not local.list_task_plans(task.task_id)
    assert get_continuation(store,item.continuation_id)==item


def test_stop_between_validation_and_atomic_plan_publication_prevents_admission(setup,monkeypatch):
    store,local,task,_,grant,root,model,_=setup
    item=paused_response(setup,monkeypatch)
    original=store.create_plan
    def stop_before_commit(*args,**kwargs):
        stop_continuation(store,item.continuation_id,command(item,"stop-in-publication"))
        return original(*args,**kwargs)
    monkeypatch.setattr(store,"create_plan",stop_before_commit)
    observed=run_job(store,item.planning_job_id)
    assert observed.status=="canceled" and not local.list_task_plans(task.task_id)
    with store._connection() as conn:assert _attempts(conn,observed)[-1].status=="received"
    assert model.cursor==1 and preauth.get(grant.id).calls_used==1


def test_dynamic_request_can_be_recorded_while_paused_but_reads_wait_for_explicit_resume(setup,monkeypatch):
    from apcore.tasks import planning_context_requests as requests
    store,local,task,item,grant,root,model=dynamic_setup(setup,monkeypatch)
    item=advance(store,item,model,"job")
    original=requests.publish_request
    def crash(*args,**kwargs):raise OSError("Synthetic exit before request publication")
    monkeypatch.setattr(requests,"publish_request",crash)
    item=advance(store,item,model,"request-response")
    monkeypatch.setattr(requests,"publish_request",original)
    assert item.reason_code=="planning_result_pending" and len(model.seen)==1
    job=reconcile_job(store,item.planning_job_id)
    assert job.status=="needs_context"
    paused=get_continuation(store,item.continuation_id)
    assert paused.disposition=="needs_decision" and paused.reason_code==item.reason_code
    assert paused.context_request_ids==(job.context_request_id,) and not paused.context_run_ids
    with store._connection() as conn:
        assert not store._get(conn,job.context_request_id,PlanningContextRequest).read_run_ids
    assert preauth.get(grant.id).calls_used==1
    resumed=local.resume_task_continuation(paused.continuation_id,request(paused))
    final=finish(store,resumed)
    assert final.disposition=="closed" and len(model.seen)==2
    assert final.planning_job_ids[0]==job.job_id and len(final.context_run_ids)==1
