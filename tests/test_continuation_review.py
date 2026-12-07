from m2_test_support import deny_real_network
from datetime import datetime,timedelta,timezone
import json

import pytest
from langchain_core.messages import AIMessage

from apcore import preauth
from apcore.criteria import ArtifactRequirement,SemanticReview
from apcore.fake import ScriptedChatModel
from apcore.tasks.api_models import CreateTaskRequest
from apcore.tasks.continuation import create_continuation,enable_continuation,get_continuation,stop_continuation
from apcore.tasks.continuation_models import CreateContinuationRequest
from apcore.tasks.models import RevisionSpec,SourceRef
from apcore.tasks.store import TaskStore,Conflict
from apcore.verification.automation import get_automation,advance_automation,create_automation
from apcore.verification.automation_models import CreateReviewAutomationRequest
from test_task_continuation import setup,advance,command
from test_semantic_review_jobs import response


def semantic_setup(setup,monkeypatch,*,verdict="passed",cap=2,enable=True,repair_rounds=2):
    store,local,_,request,planning_grant,root,_,proposal=setup
    project_id=setup[2].project_id
    task=local.create_task(CreateTaskRequest(client_request_id="semantic-task",title="provided ledger",project_id=project_id,
        spec=RevisionSpec(request_text="Summarize only given ledger",objective="Correct summary",criteria=("Matches ledger",),
            source_refs=(SourceRef(source_id="ledger",location="given excerpt",excerpt="Total: 30.50"),),required_checks=(
                ArtifactRequirement(path="report.txt",criterion=SemanticReview(id="criterion-1",rubric=("Match given total",),source_ids=("ledger",))),))))
    grant=preauth.register(scope=["model.m27"],max_calls=10,source="Explicit independent review",
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
    values=request.model_dump();values.update(expected_revision_id=task.current_revision_id,client_request_id="semantic-owner")
    values["policy"].update(source_ids=["ledger"],max_repair_rounds=repair_rounds,review={"model_key":"m27","preauth_id":grant.id,"max_model_calls":cap})
    item=create_continuation(store,task.task_id,CreateContinuationRequest.model_validate(values),actor="local")
    if enable:item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    proposal=json.loads(json.dumps(proposal));proposal["steps"][0]["inputs"]["content"]["value"]="Total is 30.50."
    model=ScriptedChatModel(script=[AIMessage(content=json.dumps(proposal),response_metadata={"apcore_offline":True}),
        response(verdict=verdict).model_copy(update={"response_metadata":{"apcore_offline":True}})])
    monkeypatch.setattr("apcore.models.build_chat_model",lambda _:model)
    monkeypatch.setattr("apcore.verification.review_jobs.build_chat_model",lambda _:model)
    return store,local,task,item,planning_grant,grant,root,model


def stages(state,count):
    store,local,task,item,pg,rg,root,model=state
    for n in range(count):
        item=advance(store,item,model,str(n))
        if item.disposition!="active":break
    return item


def test_worker_connects_original_independent_review_to_actual_delivery(setup,monkeypatch):
    from apcore.tasks.worker import run_supervision_cycle
    state=semantic_setup(setup,monkeypatch);store,local,task,item,pg,rg,root,model=state
    for _ in range(10):
        report=run_supervision_cycle(TaskStore(),owner="semantic-worker",limit=1)
        assert not report.errors
        item=get_continuation(store,item.continuation_id)
        if item.disposition!="active":break
    assert item.disposition=="closed",item
    config=get_automation(store,item.review_automation_id)
    assert config.continuation_id==item.continuation_id and config.status=="stopped"
    assert config.reason_code=="continuation_delivered" and len(config.owned_job_ids)==1
    delivery=local.get_task_delivery(item.delivery_id)
    assert delivery.checks[0].verdict=="passed" and delivery.checks[0].semantic_evidence
    assert local.get_delivery_acceptance(item.delivery_id) is None
    assert preauth.get(pg.id).calls_used==2 and preauth.get(rg.id).calls_used==1 and model.cursor==2
    assert root.joinpath("report.txt").read_text(encoding="utf-8")=="Total is 30.50."


def test_semantic_unknown_is_not_resampled(setup,monkeypatch):
    state=semantic_setup(setup,monkeypatch,verdict="unknown");store,local,task,item,pg,rg,root,model=state
    item=stages(state,8)
    assert item.disposition=="needs_decision" and model.cursor==2
    assert get_automation(store,item.review_automation_id).status=="needs_decision"
    for _ in range(3):advance_automation(store,item.review_automation_id,model_factory=lambda _:model)
    assert model.cursor==2 and preauth.get(rg.id).calls_used==1


def test_actual_semantic_failure_kept_without_repeated_judgment(setup,monkeypatch):
    state=semantic_setup(setup,monkeypatch,verdict="failed",repair_rounds=0);store,local,task,item,pg,rg,root,model=state
    item=stages(state,8)
    assert item.disposition=="needs_decision" and item.delivery_id
    assert local.get_task_delivery(item.delivery_id).checks[0].verdict=="failed"
    assert model.cursor==2 and preauth.get(rg.id).calls_used==1


def test_stop_parent_stops_owned_review_and_original_entry(setup,monkeypatch):
    state=semantic_setup(setup,monkeypatch);store,local,task,item,pg,rg,root,model=state
    item=stages(state,5)
    assert item.review_automation_id and model.cursor==1
    item=stop_continuation(store,item.continuation_id,command(item,"stop"))
    config=advance_automation(store,item.review_automation_id,model_factory=lambda _:model)
    assert config.status=="stopped" and not config.owned_job_ids
    assert preauth.get(rg.id).calls_used==0 and model.cursor==1


def test_manual_review_configuration_not_taken_over(setup,monkeypatch):
    state=semantic_setup(setup,monkeypatch);store,local,task,item,pg,rg,root,model=state
    with pytest.raises(Conflict,match="revision_is_managed_by_continuation"):
        create_automation(store,task.task_id,CreateReviewAutomationRequest(client_request_id="manual",expected_revision_id=task.current_revision_id,
            criterion_ids=("criterion-1",),model_key="m27",preauth_id=rg.id,dry=False,max_model_calls=2),actor="manual")
    assert get_continuation(store,item.continuation_id).review_automation_id is None
    assert preauth.get(rg.id).calls_used==0 and model.cursor==0


def test_child_creation_and_parent_reference_share_transaction(setup,monkeypatch):
    import apcore.tasks.continuation as parent
    state=semantic_setup(setup,monkeypatch);store,local,task,item,pg,rg,root,model=state
    item=stages(state,4);original=parent._update
    def fail(store,conn,item,**changes):
        if "review_automation_id" in changes:raise OSError("Synthetic crash before parent attachment")
        return original(store,conn,item,**changes)
    monkeypatch.setattr(parent,"_update",fail)
    item=advance(store,item,model,"attach")
    assert item.disposition=="needs_decision" and item.review_automation_id is None
    with store._connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM records WHERE kind='ReviewAutomation' AND task_id=?",(task.task_id,)).fetchone()[0]==0
    assert preauth.get(rg.id).calls_used==0


def test_offline_guard_blocks_real_transport_and_preserves_explicit_mock_transport():
    import httpx
    with httpx.Client() as client:
        with pytest.raises(AssertionError,match="M2 offline test"):
            client.get("https://example.invalid/not-sent")
    with httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,json={"controlled":True}))) as client:
        assert client.get("https://example.invalid/mock").json()=={"controlled":True}
