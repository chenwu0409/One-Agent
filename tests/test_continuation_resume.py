from m2_test_support import deny_real_network
from datetime import datetime,timedelta,timezone
import pytest
from starlette.testclient import TestClient
from apcore import preauth,contract
from apcore.service import ServiceError
from apcore.api import app
from apcore.sdk.client import ApcoreClient
from apcore.tasks.continuation import create_continuation,enable_continuation,stop_continuation,get_continuation
from apcore.tasks.continuation_models import ResumeContinuationRequest
from apcore.tasks.models import RevisionSpec
from apcore.tasks.store import TaskStore
from apcore.tasks.worker import run_supervision_cycle
from test_task_continuation import setup,begin,advance,command
from test_continuation_review import semantic_setup
from test_continuation_code_checks import code_state
from test_planning_context import context_setup


def request(item,key="resume",grants=None):
    return ResumeContinuationRequest(client_request_id=key,expected_version=item.version,decision_ref="operator-resolved-001",grants=grants or {})


def new_grant(scope=None):
    return preauth.register(scope=scope or ["model.m27","tool.write_file.*","tool.read_file_chunk.*"],max_calls=20,
        source="Explicit synthetic replacement approval",expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())


def finish(store,item):
    for _ in range(32):
        result=run_supervision_cycle(TaskStore(),owner="resumed-worker",limit=1)
        assert not result.errors,result
        item=get_continuation(store,item.continuation_id)
        if item.disposition!="active":break
    return item


def blocked_by_manual(setup):
    store,local,task,body,grant,root,model,proposal=setup
    old=store.create_run(task.task_id,task.current_revision_id,"legacy-v1",client_request_id="manual")
    item=create_continuation(store,task.task_id,body,actor="local")
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    assert item.disposition=="needs_decision" and item.reason_code=="task_has_unowned_work"
    return item,old


def test_resolved_manual_conflict_resumes_same_controller_through_http_and_sdk(setup):
    store,local,task,body,grant,root,model,proposal=setup
    item,old=blocked_by_manual(setup)
    with pytest.raises(ServiceError,match="blocker_unresolved") as denied:
        local.resume_task_continuation(item.continuation_id,request(item))
    assert denied.value.code==contract.ERROR_CONFLICT
    assert not get_continuation(store,item.continuation_id).resume_decisions
    store.stop_run(old.run_id)
    req=request(item)
    with TestClient(app) as http:
        remote=ApcoreClient(base_url="http://testserver",client=http)
        resumed=remote.resume_task_continuation(item.continuation_id,req)
        assert resumed.enabled and resumed.enabled_at is not None and model.cursor==0
        assert resumed.policy==item.policy and len(resumed.resume_decisions)==1
        assert resumed.resume_decisions[0].actor and resumed.resume_decisions[0].decision_ref==req.decision_ref
        assert remote.resume_task_continuation(item.continuation_id,req)==resumed
        assert local.get_task_continuation(item.continuation_id)==resumed
        assert http.post(f"/v3/continuations/{item.continuation_id}/resume",json={**req.model_dump(mode="json"),"actor":"forged"}).status_code==422
        assert http.get("/openapi.json").json()["paths"]["/v3/continuations/{continuation_id}/resume"]["post"]["operationId"]=="resumeTaskContinuation"
        final=finish(store,resumed)
        assert final.disposition=="closed" and root.joinpath("report.txt").read_text()=="verified-content"
        assert remote.resume_task_continuation(item.continuation_id,req)==resumed
    assert model.cursor==1 and preauth.get(grant.id).calls_used==2
    assert local.get_delivery_acceptance(final.delivery_id) is None


def test_new_grants_before_work_preserve_frozen_policy_and_actual_task_budget(setup):
    store,local,task,body,grant,root,model,proposal=setup
    item=create_continuation(store,task.task_id,body,actor="local");preauth.revoke(grant.id)
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    assert item.reason_code=="authorization_unavailable" and item.planning_job_id is None
    fresh=new_grant()
    item=local.resume_task_continuation(item.continuation_id,request(item,grants={"planning_grant_ref":fresh.id,"execution_grant_ref":fresh.id}))
    assert item.policy==body.policy and item.effective_policy().planning_grant_ref==fresh.id
    assert item.task_id==task.task_id and model.cursor==0
    final=finish(store,item)
    assert final.disposition=="closed" and final.policy==body.policy and len(final.resume_decisions)==1
    assert preauth.get(grant.id).calls_used==0 and preauth.get(fresh.id).calls_used==2


def test_stopped_and_active_continuations_cannot_use_resume_as_enable(setup):
    store,local,task,body,grant,root,model,proposal=setup
    item=begin(setup)
    with pytest.raises(ServiceError):local.resume_task_continuation(item.continuation_id,request(item))
    item=stop_continuation(store,item.continuation_id,command(item,"stop"))
    with pytest.raises(ServiceError):local.resume_task_continuation(item.continuation_id,request(item))
    assert not get_continuation(store,item.continuation_id).resume_decisions and model.cursor==0


def test_old_version_and_changed_requirements_do_not_create_a_decision(setup):
    store,local,task,body,grant,root,model,proposal=setup
    item,old=blocked_by_manual(setup);store.stop_run(old.run_id)
    with pytest.raises(ServiceError):local.resume_task_continuation(item.continuation_id,request(item).model_copy(update={"expected_version":item.version-1}))
    store.revise(task.task_id,task.current_revision_id,RevisionSpec(request_text="Different",objective="Other",criteria=("Other",)),client_request_id="change")
    with pytest.raises(ServiceError,match="requirements_changed"):
        local.resume_task_continuation(item.continuation_id,request(item))
    assert not get_continuation(store,item.continuation_id).resume_decisions and model.cursor==0


def test_unknown_claimed_planning_outcome_cannot_be_unlocked_by_new_grant(setup):
    from apcore.tasks.proposal_attempts import PlanningAdapter
    from apcore.tasks import proposal_runtime as runtime
    store,local,task,body,grant,root,model,proposal=setup
    item=advance(store,begin(setup),model)
    adapter=PlanningAdapter();owner=adapter.read(store,item.planning_job_id);context=adapter.context(store,owner)
    with store._connection(write=True) as conn:
        owner=adapter.claim(store,conn,owner);attempt=runtime._ready(store,owner,1,context)
        runtime._put(store,conn,runtime._changed(attempt,status="claimed",claimed_at=store._now(),detail="dispatch_claimed"))
    item=advance(store,item,model,"observe-unknown")
    assert item.reason_code=="planning_result_pending"
    with pytest.raises(ServiceError):local.resume_task_continuation(item.continuation_id,request(item,grants={"planning_grant_ref":new_grant().id}))
    assert not get_continuation(store,item.continuation_id).resume_decisions and model.cursor==0


def test_unclaimed_existing_job_reauthorized_without_changing_identity(setup):
    from apcore.tasks.planning_jobs import get_job
    store,local,task,body,grant,root,model,proposal=setup
    item=advance(store,begin(setup),model);job_id=item.planning_job_id
    preauth.revoke(grant.id);item=advance(store,item,model,"observe-revocation")
    assert item.reason_code=="authorization_unavailable"
    fresh=new_grant()
    item=local.resume_task_continuation(item.continuation_id,request(item,grants={"planning_grant_ref":fresh.id,"execution_grant_ref":fresh.id}))
    rebound=get_job(store,job_id)
    assert item.planning_job_id==job_id and rebound.preauth_id==fresh.id
    assert rebound.authorization_decision_ids==(item.resume_decisions[-1].decision_id,)
    assert item.resume_decisions[-1].rebound_planning_job_ids==(job_id,) and not rebound.dispatch_claimed
    final=finish(store,item)
    assert final.disposition=="closed",final
    assert get_job(store,job_id).authorization_decision_ids==rebound.authorization_decision_ids
    assert model.cursor==1 and preauth.get(grant.id).calls_used==0 and preauth.get(fresh.id).calls_used==2


def test_initial_review_reauthorization_reaches_original_review_driver(setup,monkeypatch):
    state=semantic_setup(setup,monkeypatch,enable=False)
    store,local,task,item,planning,old,root,model=state
    preauth.revoke(old.id);item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    assert item.reason_code=="review_authorization_unavailable" and item.planning_job_id is None
    fresh=new_grant(["model.m27"])
    item=local.resume_task_continuation(item.continuation_id,request(item,grants={"review_grant_ref":fresh.id}))
    final=finish(store,item)
    assert final.disposition=="closed",final
    assert final.policy.review.preauth_id==old.id and final.effective_policy().review.preauth_id==fresh.id
    assert preauth.get(old.id).calls_used==0 and preauth.get(fresh.id).calls_used==1 and model.cursor==2


def test_initial_code_reauthorization_preserves_scope_and_shared_allowance(setup,monkeypatch):
    state=code_state(setup,monkeypatch);store,local,task,item,planning,old,root,model,calls=state
    preauth.revoke(old.id)
    item=local.advance_task_continuation(item.continuation_id,command(item,"observe-revocation"))
    assert item.reason_code=="code_check_binding_unavailable" and item.planning_job_id is None
    fresh=new_grant([local.get_check_dispatch_scope(task.task_id,"criterion-1").authorization_scope])
    item=local.resume_task_continuation(item.continuation_id,request(item,grants={"code_grants":[{"criterion_id":"criterion-1","preauth_id":fresh.id}]}))
    final=finish(store,item)
    assert final.disposition=="closed",final
    assert len(calls)==2 and len(model.plans)==2 and preauth.get(fresh.id).calls_used==2 and preauth.get(old.id).calls_used==0
    assert final.effective_policy().code_checks[0].scope==final.policy.code_checks[0].scope


def test_initial_context_reauthorization_uses_new_actual_read_and_write_grant(setup,monkeypatch):
    store,local,task,item,old,root,model=context_setup(setup,monkeypatch)
    preauth.revoke(old.id)
    item=local.advance_task_continuation(item.continuation_id,command(item,"observe-revocation"))
    fresh=new_grant()
    item=local.resume_task_continuation(item.continuation_id,request(item,grants={"planning_grant_ref":fresh.id,"execution_grant_ref":fresh.id}))
    final=finish(store,item)
    assert final.disposition=="closed",final
    assert "Actual reference decision" in root.joinpath("report.txt").read_text()
    assert preauth.get(fresh.id).calls_used==3 and preauth.get(old.id).calls_used==0 and model.cursor==1
