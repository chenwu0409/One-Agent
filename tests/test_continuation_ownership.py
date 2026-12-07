from m2_test_support import deny_real_network
import pytest
from starlette.testclient import TestClient

from apcore.api import app
from apcore.service import ServiceError
from apcore.tasks.continuation import create_continuation,enable_continuation,stop_continuation
from apcore.tasks.api_models import CreatePlanningJobRequest,CreateRepairCycleRequest
from apcore.tasks.store import Conflict
from apcore import preauth
from apcore.verification.automation import create_automation,get_automation
from apcore.verification.automation_models import CreateReviewAutomationRequest
from test_task_continuation import setup,begin,command
from test_continuation_review import semantic_setup,stages


def test_new_public_jobs_and_runs_cannot_escape_an_enabled_revision(setup):
    store,local,task,request,grant,root,model,_=setup
    item=begin(setup)
    with pytest.raises(Conflict,match="revision_is_managed_by_continuation"):
        store.create_run(task.task_id,task.current_revision_id,"legacy-v1",client_request_id="escape-run")
    planning=CreatePlanningJobRequest(client_request_id="escape-job",expected_revision_id=task.current_revision_id,model_key="m27",preauth_id=grant.id)
    with TestClient(app) as http:
        assert http.post(f"/v3/tasks/{task.task_id}/planning-jobs",json=planning.model_dump(mode="json")).status_code==409
        body=planning.model_dump(mode="json");body["continuation_id"]=item.continuation_id
        assert http.post(f"/v3/tasks/{task.task_id}/planning-jobs",json=body).status_code==422
    assert model.cursor==0 and preauth.get(grant.id).calls_used==0
    assert not root.joinpath("report.txt").exists()


def test_stopped_revision_cannot_restart_through_a_new_run(setup):
    store,local,task,request,grant,root,model,_=setup
    item=begin(setup);assert item.enabled_at is not None
    item=stop_continuation(store,item.continuation_id,command(item,"stop"))
    with pytest.raises(Conflict,match="revision_is_managed_by_continuation"):
        store.create_run(task.task_id,task.current_revision_id,"legacy-v1",client_request_id="new-key")
    assert not item.enabled and item.enabled_at is not None
    assert model.cursor==0 and preauth.get(grant.id).calls_used==0


def test_disabled_or_unsuccessfully_enabled_configuration_does_not_take_over_manual_work(setup):
    store,local,task,request,grant,root,model,_=setup
    item=create_continuation(store,task.task_id,request,actor="local")
    old=store.create_run(task.task_id,task.current_revision_id,"legacy-v1",client_request_id="manual")
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    assert item.disposition=="needs_decision" and item.enabled_at is None
    store.stop_run(old.run_id)
    another=store.create_run(task.task_id,task.current_revision_id,"legacy-v1",client_request_id="manual-continues")
    assert another.run_id!=old.run_id and model.cursor==0


def test_historical_manual_request_replay_remains_readonly_after_enable(setup):
    store,local,task,request,grant,root,model,_=setup
    old=store.create_run(task.task_id,task.current_revision_id,"legacy-v1",client_request_id="original")
    store.stop_run(old.run_id)
    item=begin(setup)
    replay=store.create_run(task.task_id,task.current_revision_id,"legacy-v1",client_request_id="original")
    assert replay==old and store.get_run(old.run_id).status.value=="stopped"
    assert model.cursor==0 and preauth.get(grant.id).calls_used==0


def test_existing_manual_review_prevents_enable_without_takeover(setup,monkeypatch):
    state=semantic_setup(setup,monkeypatch,enable=False)
    store,local,task,item,pg,rg,root,model=state
    manual=create_automation(store,task.task_id,CreateReviewAutomationRequest(client_request_id="manual",expected_revision_id=task.current_revision_id,
        criterion_ids=("criterion-1",),model_key="m27",preauth_id=rg.id,dry=False,max_model_calls=2),actor="manual")
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    assert item.disposition=="needs_decision" and item.reason_code=="task_has_unowned_work"
    assert item.enabled_at is None and item.review_automation_id is None
    assert get_automation(store,manual.automation_id).continuation_id is None
    assert model.cursor==0 and preauth.get(rg.id).calls_used==0


def test_failed_owned_task_cannot_spawn_unowned_manual_repair(setup,monkeypatch):
    from apcore.tasks.repair import create_cycle
    state=semantic_setup(setup,monkeypatch,verdict="failed",repair_rounds=0)
    store,local,task,item,pg,rg,root,model=state
    item=stages(state,8)
    assert item.delivery_id
    with pytest.raises(Conflict,match="revision_is_managed_by_continuation"):
        create_cycle(store,item.run_id,CreateRepairCycleRequest(client_request_id="escape-cycle",model_key="m27",planning_preauth_id=pg.id))
    assert model.cursor==2 and preauth.get(pg.id).calls_used==2
