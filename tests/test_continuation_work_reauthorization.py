from m2_test_support import deny_real_network
from datetime import datetime,timedelta,timezone
import json
import pytest
from starlette.testclient import TestClient
from apcore import preauth,contract
from apcore.api import app
from apcore.service import ServiceError
from apcore.tasks.models import RunStatus
from apcore.tasks.continuation import create_continuation,enable_continuation,get_continuation
from apcore.tasks.continuation_models import CreateContinuationRequest
from apcore.tasks.repair import get_cycle
from apcore.tasks.supervision import latest_observation,supervise_once
from apcore.tasks.store import Conflict
from apcore.tasks.proposal_attempts import _attempts
from apcore.verification.automatic import get_automatic_verification
from apcore.verification.delivery import get_delivery
from test_task_continuation import setup,begin,advance,command
from test_continuation_resume import request,new_grant,finish
from test_continuation_repair import loop_setup


def execution_grant(calls):
    return preauth.register(scope=["tool.write_file.*"],max_calls=calls,source="Synthetic finite write-only approval",
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())


def test_queued_owned_run_uses_new_parent_authorization_without_fake_lease(setup):
    store,local,task,body,old,root,model,proposal=setup
    item=begin(setup)
    for n in range(3):item=advance(store,item,model,str(n))
    run=store.get_run(item.run_id);assert run.status==RunStatus.QUEUED
    preauth.revoke(old.id);item=advance(store,item,model,"revoked")
    fresh=new_grant()
    item=local.resume_task_continuation(item.continuation_id,request(item,grants={"planning_grant_ref":fresh.id,"execution_grant_ref":fresh.id}))
    current=store.get_run(run.run_id)
    assert current.status==RunStatus.QUEUED and current.execution_config==run.execution_config
    with store._connection() as conn:
        assert conn.execute("SELECT 1 FROM run_leases WHERE run_id=?",(run.run_id,)).fetchone() is None
    assert item.run_id==run.run_id and item.resume_decisions[-1].authorized_run_ids==(run.run_id,)
    final=finish(store,item)
    assert final.disposition=="closed" and model.cursor==1 and preauth.get(fresh.id).calls_used==1
    assert preauth.get(old.id).calls_used==1


def test_known_unreserved_action_resumes_same_run_and_action_without_resetting_attempts(setup):
    store,local,task,body,planning,root,model,proposal=setup
    empty=execution_grant(1)
    # Spend only the synthetic grant's capacity, without any external effect.
    held=preauth.reserve("tool.write_file.synthetic",preauth_id=empty.id,calls=1)
    preauth.settle(held.id,outcome="succeeded",actual_cost_cny=0,actual_tokens=0)
    values=body.model_dump();values["policy"]["execution_grant_ref"]=empty.id
    item=local.create_task_continuation(task.task_id,CreateContinuationRequest.model_validate(values))
    item=local.enable_task_continuation(item.continuation_id,command(item,"enable"))
    item=finish(store,item)
    assert item.reason_code=="authorization_required" and item.disposition=="needs_decision",item
    run=store.get_run(item.run_id);actions=store.run_actions(run.run_id)
    assert run.status==RunStatus.WAITING_DECISION and len(actions)==1
    assert actions[0].state=="intent" and actions[0].reservation_ref is None
    attempts=latest_observation(store,run.run_id).automatic_attempts
    fresh=execution_grant(1)
    item=local.resume_task_continuation(item.continuation_id,request(item,grants={"execution_grant_ref":fresh.id}))
    assert store.get_run(run.run_id).status==RunStatus.RECOVERING
    assert latest_observation(store,run.run_id).automatic_attempts==attempts
    final=finish(store,item)
    assert final.disposition=="closed",final
    assert final.run_id==run.run_id and store.run_actions(run.run_id)[0].action_id==actions[0].action_id
    assert len(store.run_actions(run.run_id))==1 and preauth.get(fresh.id).calls_used==1
    assert latest_observation(store,run.run_id).automatic_attempts==attempts+1 and model.cursor==1


def test_repair_waiting_for_execution_authorization_keeps_original_cycle(setup,monkeypatch):
    state=loop_setup(setup,monkeypatch);store,local,task,item,planning,review,root,model=state
    # Replace before any work through the already explicit initial decision.
    limited=execution_grant(1);preauth.revoke(planning.id)
    item=local.advance_task_continuation(item.continuation_id,command(item,"observe-expired"))
    fresh_plan=new_grant(["model.m27"])
    item=local.resume_task_continuation(item.continuation_id,request(item,grants={"planning_grant_ref":fresh_plan.id,"execution_grant_ref":limited.id}))
    item=finish(store,item)
    assert item.disposition=="needs_decision" and item.reason_code=="execution_requires_decision",item
    cycle=get_cycle(store,item.repair_cycle_id);derived=cycle.current_run_id
    assert cycle.status=="needs_decision" and len(cycle.attempts)==1 and len(model.plans)==2
    action=store.run_actions(derived)[0];assert action.state=="intent" and action.reservation_ref is None
    new_execution=execution_grant(1)
    item=local.resume_task_continuation(item.continuation_id,request(item,"resume-repair",{"execution_grant_ref":new_execution.id}))
    assert item.resume_decisions[-1].resumed_repair_cycle_id==cycle.cycle_id
    final=finish(store,item)
    assert final.disposition=="closed",final
    resumed=get_cycle(store,cycle.cycle_id)
    assert resumed.status=="verified" and len(resumed.attempts)==1 and resumed.current_run_id==derived
    assert store.run_actions(derived)[0].action_id==action.action_id and len(model.plans)==2
    assert preauth.get(new_execution.id).calls_used==1
    assert get_delivery(store,resumed.attempts[0].source_delivery_id).checks[0].verdict=="failed"


def test_wrong_execution_scope_cannot_clear_original_authorization_problem(setup):
    store,local,task,body,old,root,model,proposal=setup
    item=begin(setup)
    for n in range(3):item=advance(store,item,model,str(n))
    lease=store.claim_run(item.run_id,"known-intent",300)
    action=store.prepare_action(lease,"plan:"+store.get_run(item.run_id).plan_id+":write","write_file",{"path":"report.txt","content":"verified-content"})
    from apcore.tasks.models import RunProblem
    store.block_run(lease,RunStatus.WAITING_DECISION,RunProblem(code="authorization_required"))
    item=advance(store,item,model,"observe-wait")
    wrong=new_grant(["model.m27"])
    with pytest.raises(ServiceError,match="resume_execution_authorization_unavailable"):
        local.resume_task_continuation(item.continuation_id,request(item,grants={"execution_grant_ref":wrong.id}))
    assert store.get_run(item.run_id).status==RunStatus.WAITING_DECISION
    assert not get_continuation(store,item.continuation_id).resume_decisions and not root.joinpath("report.txt").exists()


def test_old_public_claim_and_supervision_cannot_mutate_paused_owned_run(setup):
    store,local,task,body,old,root,model,proposal=setup
    item=begin(setup)
    for n in range(3):item=advance(store,item,model,str(n))
    run=store.get_run(item.run_id);preauth.revoke(old.id)
    item=advance(store,item,model,"wait")
    with pytest.raises(Conflict,match="owned_run_requires_active_continuation"):
        store.claim_run(run.run_id,"old-entry",300)
    with pytest.raises(Conflict,match="owned_run_requires_active_continuation"):
        supervise_once(store,run.run_id,owner="old-entry")
    assert store.get_run(run.run_id)==run and latest_observation(store,run.run_id) is None


def test_closed_parent_still_allows_explicit_factual_reverification(setup):
    store,local,task,body,grant,root,model,proposal=setup
    final=finish(store,begin(setup));assert final.disposition=="closed"
    original=final.delivery_id;root.joinpath("report.txt").write_text("wrong current report",encoding="utf-8")
    with TestClient(app) as http:
        response=http.post(f"/v3/runs/{final.run_id}/supervise",json={"client_request_id":"explicit-recheck"})
        assert response.status_code==200,response.text
    current=get_automatic_verification(store,final.run_id)
    assert current.verdict=="failed" and current.delivery_id!=original
    assert get_delivery(store,original).checks[0].verdict=="passed"
    assert get_continuation(store,final.continuation_id).delivery_id==original
    assert model.cursor==1 and preauth.get(grant.id).calls_used==2
