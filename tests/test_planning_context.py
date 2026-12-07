from m2_test_support import deny_real_network
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from apcore import preauth
from apcore.tasks.continuation import create_continuation,enable_continuation,get_continuation
from apcore.tasks.continuation_models import ContinuationPolicy,CreateContinuationRequest
from apcore.tasks.planning_context import load_context
from apcore.tasks.store import TaskStore
from test_task_continuation import setup,begin,advance,command


class ObservingModel:
    def __init__(self,proposal):self.proposal=proposal;self.cursor=0;self.seen=[]
    def bind(self,**kwargs):return self
    def invoke(self,messages,**kwargs):
        payload=json.loads(messages[-1].content)
        self.seen.append(payload);self.cursor+=1
        text=payload["planning_context"]["materials"][0]["content"]
        proposal=json.loads(json.dumps(self.proposal))
        proposal["steps"][0]["inputs"]["content"]["value"]="verified-content:"+text
        return AIMessage(content=json.dumps(proposal),response_metadata={"apcore_offline":True})


def context_setup(setup,monkeypatch,text="Actual reference decision v2: local draft only."):
    store,local,task,request,grant,root,_,proposal=setup
    root.joinpath("notes.txt").write_text(text,encoding="utf-8")
    permission=preauth.register(scope=["model.m27","tool.read_file_chunk.*","tool.write_file.*"],max_calls=20,
        source="Explicit synthetic reference disclosure",expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
    values=request.model_dump();values["policy"].update(planning_grant_ref=permission.id,execution_grant_ref=permission.id,
        allowed_capabilities=["read_file_chunk@v1","write_file@v1"],read_paths=["notes.txt"],context_paths=["notes.txt"])
    item=create_continuation(store,task.task_id,CreateContinuationRequest.model_validate(values),actor="local")
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    model=ObservingModel(proposal);monkeypatch.setattr("apcore.models.build_chat_model",lambda _:model)
    return store,local,task,item,permission,root,model


def test_actual_reference_reaches_original_planner_and_output_without_user_pasting(setup,monkeypatch):
    from apcore.tasks.worker import run_supervision_cycle
    store,local,task,item,grant,root,model=context_setup(setup,monkeypatch)
    for n in range(12):
        cycle=run_supervision_cycle(TaskStore(),owner="context-worker",limit=1)
        assert not cycle.errors
        item=get_continuation(store,item.continuation_id)
        if item.disposition!="active":break
    assert item.disposition=="closed",item
    assert root.joinpath("notes.txt").read_text(encoding="utf-8") in root.joinpath("report.txt").read_text(encoding="utf-8")
    assert model.cursor==1 and preauth.get(grant.id).calls_used==3
    snapshot=load_context(store,item)
    assert len(snapshot.chunks)==1 and snapshot.chunks[0].eof
    assert len(store.run_actions(item.context_run_ids[0]))==1
    assert model.seen[0]["planning_context"]["manifest_digest"]==snapshot.manifest_digest
    assert model.seen[0]["revision"]["source_refs"]==[]
    assert "chunks" not in item.model_dump()  # No private body in public control DTO.


def test_reference_change_after_capture_prevents_model_dispatch(setup,monkeypatch):
    store,local,task,item,grant,root,model=context_setup(setup,monkeypatch)
    for n in range(3):item=advance(store,item,model,str(n))
    assert item.context_snapshot_id
    root.joinpath("notes.txt").write_text("Different material",encoding="utf-8")
    item=advance(store,item,model,"after-change")
    assert item.disposition=="needs_decision" and item.reason_code=="planning_context_stale"
    assert model.cursor==0 and preauth.get(grant.id).calls_used==1


def test_reference_receipt_tampering_never_becomes_planning_input(setup,monkeypatch):
    store,local,task,item,grant,root,model=context_setup(setup,monkeypatch)
    for n in range(2):item=advance(store,item,model,str(n))
    action=store.run_actions(item.context_run_ids[0])[0]
    Path(action.receipt_ref).write_text("{}",encoding="utf-8")
    item=advance(store,item,model,"seal")
    assert item.disposition=="needs_decision" and item.context_snapshot_id is None
    assert model.cursor==0 and preauth.get(grant.id).calls_used==1


def test_bounded_chunk_keeps_real_digest_and_explicit_truncation(setup,monkeypatch):
    store,local,task,item,grant,root,model=context_setup(setup,monkeypatch,text="x"*9000)
    for n in range(3):item=advance(store,item,model,str(n))
    value=load_context(store,item).chunks[0]
    assert len(value.content)==8000 and value.next_char==8000 and not value.eof
    assert value.total_chars==9000 and preauth.get(grant.id).calls_used==1


def test_stop_before_reference_read_is_effective_at_original_gateway(setup,monkeypatch):
    from apcore.tasks.continuation import stop_continuation,assert_owned_dispatch
    from apcore.tasks.store import Conflict
    store,local,task,item,grant,root,model=context_setup(setup,monkeypatch)
    item=advance(store,item,model,"queue-read")
    stopped=stop_continuation(store,item.continuation_id,command(item,"stop"))
    assert store.get_run(item.context_run_ids[0]).status.value=="stopped"
    with pytest.raises(Conflict):assert_owned_dispatch(store,"run",item.context_run_ids[0],tool="read_file_chunk",args={"path":"notes.txt"},preauth_id=grant.id)
    assert model.cursor==0 and preauth.get(grant.id).calls_used==0


def test_completed_reference_is_reused_by_a_fresh_process_without_network(setup,monkeypatch):
    import subprocess,sys,os
    store,local,task,item,grant,root,model=context_setup(setup,monkeypatch)
    for n in range(2):item=advance(store,item,model,str(n))
    run_id=item.context_run_ids[0]
    code="""
import socket,sys,json
from apcore.tasks.worker import run_supervision_cycle
from apcore.tasks.store import TaskStore
from apcore.sdk.client import LocalClient
def no_network(*args,**kwargs):raise AssertionError('No network')
socket.socket=no_network
result=run_supervision_cycle(TaskStore(),owner='new-reference-process',limit=1)
assert not result.errors,result
value=LocalClient().get_task_continuation(sys.argv[1])
print(json.dumps({'snapshot':value.context_snapshot_id,'reads':value.context_run_ids}))
"""
    result=subprocess.run([sys.executable,"-c",code,item.continuation_id],capture_output=True,text=True,timeout=60,env=dict(os.environ))
    assert result.returncode==0,result.stderr
    value=json.loads(result.stdout)
    assert value["snapshot"] and value["reads"]==[run_id]
    assert preauth.get(grant.id).calls_used==1 and model.cursor==0


@pytest.mark.parametrize("changes",[
    {"context_paths":["report.txt"],"read_paths":["report.txt"]},
    {"context_paths":["orders.csv"],"read_paths":["orders.csv"]},
    {"context_paths":["notes.txt"],"read_paths":["notes.txt"],"allowed_capabilities":["write_file@v1"]},
])
def test_disclosure_scope_is_explicit_and_readonly(setup,changes):
    values=setup[3].policy.model_dump();values.update(changes)
    with pytest.raises(ValidationError):ContinuationPolicy.model_validate(values)


def test_empty_context_is_omitted_for_old_request_identity(setup):
    request=setup[3]
    assert "context_paths" not in request.model_dump()["policy"]
    assert "context_paths" not in request.model_dump(mode="json")["policy"]
    assert "csv_context_criterion_ids" not in request.model_dump(mode="json")["policy"]


def test_internal_reference_cannot_deliver_a_preexisting_correct_report(setup,monkeypatch):
    from apcore.tasks.store import Conflict
    from apcore.verification.automatic import verify_predefined_delivery
    from apcore.verification.delivery import create_delivery,DeliverySpec
    from apcore.verification.semantic_input import load_review_input
    from apcore.verification.code_input import load_code_input
    from apcore.criteria import TextContains
    store,local,task,item,grant,root,model=context_setup(setup,monkeypatch)
    root.joinpath("report.txt").write_text("verified-content from an older task",encoding="utf-8")
    for n in range(2):item=advance(store,item,model,str(n))
    run_id=item.context_run_ids[0]
    result=verify_predefined_delivery(store,run_id)
    assert result.status=="blocked" and result.reason_code=="context_read_not_delivery"
    assert result.delivery_id is None
    with pytest.raises(Conflict,match="context_read_not_delivery"):
        create_delivery(store,run_id,root,(DeliverySpec(path="report.txt",criteria=(TextContains(id="criterion-1",text="verified-content"),)),))
    with pytest.raises(Conflict,match="context_read_not_delivery"):load_review_input(store,run_id,"criterion-1")
    with pytest.raises(Conflict,match="context_read_not_delivery"):load_code_input(store,run_id,"criterion-1")
    assert model.cursor==0 and preauth.get(grant.id).calls_used==1


def test_old_internal_single_action_is_classified_by_actual_ownership(setup,monkeypatch):
    from apcore.tasks.planning_context import is_context_run
    from apcore.verification.automatic import verify_predefined_delivery
    store,local,task,item,grant,root,model=context_setup(setup,monkeypatch)
    for n in range(2):item=advance(store,item,model,str(n))
    run=store.get_run(item.context_run_ids[0])
    with store._connection(write=True) as conn:
        conn.execute("UPDATE records SET data=? WHERE id=?",(run.model_copy(update={"executor_version":"single-action-v1"}).model_dump_json(),run.run_id))
    assert is_context_run(store,store.get_run(run.run_id))
    assert verify_predefined_delivery(store,run.run_id).reason_code=="context_read_not_delivery"
    item=advance(store,item,model,"seal-old")
    assert item.context_snapshot_id and model.cursor==0 and preauth.get(grant.id).calls_used==1


def test_review_automation_waits_for_work_not_internal_reference_runs(setup):
    from apcore.criteria import ArtifactRequirement,SemanticReview
    from apcore.tasks.api_models import CreateTaskRequest
    from apcore.tasks.models import RevisionSpec
    from apcore.verification.automation import create_automation,advance_automation
    from apcore.verification.automation_models import CreateReviewAutomationRequest
    store,local,original,request,_,root,model,_=setup
    root.joinpath("notes.txt").write_text("Reference only",encoding="utf-8")
    grant=preauth.register(scope=["model.m27","tool.read_file_chunk.*","tool.write_file.*"],max_calls=20,
        source="Synthetic automation context boundary",expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
    task=local.create_task(CreateTaskRequest(client_request_id="semantic-task",title="semantic",project_id=original.project_id,
        spec=RevisionSpec(request_text="Prepare report",objective="Report",criteria=("Evidence supported",),required_checks=(
            ArtifactRequirement(path="report.txt",criterion=SemanticReview(id="criterion-1",rubric=("Claims supported",))),))))
    values=request.model_dump();values.update(client_request_id="semantic-owner",expected_revision_id=task.current_revision_id)
    values["policy"].update(planning_grant_ref=grant.id,execution_grant_ref=grant.id,allowed_capabilities=["read_file_chunk@v1","write_file@v1"],read_paths=["notes.txt"],context_paths=["notes.txt"],
        review={"model_key":"m27","preauth_id":grant.id,"max_model_calls":2})
    item=create_continuation(store,task.task_id,CreateContinuationRequest.model_validate(values),actor="local")
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    for n in range(2):item=advance(store,item,model,str(n))
    # Configure a genuine owned child before main work to exercise the selection boundary.
    from apcore.verification.automation import _prepare_automation,_commit_automation
    from apcore.tasks.continuation import _update
    review_request=CreateReviewAutomationRequest(client_request_id="review",expected_revision_id=task.current_revision_id,
        criterion_ids=("criterion-1",),model_key="m27",preauth_id=grant.id,dry=False,max_model_calls=2)
    config=_prepare_automation(store,task.task_id,review_request,actor="local",continuation_id=item.continuation_id)
    with store._connection(write=True) as conn:
        config=_commit_automation(store,conn,task.task_id,review_request,config)
        item=_update(store,conn,item,review_automation_id=config.automation_id)
    def forbidden(key):raise AssertionError("No model before actual work")
    config=advance_automation(store,config.automation_id,model_factory=forbidden)
    assert config.status=="active" and config.reason_code=="execution_unavailable"
    assert not config.owned_job_ids and preauth.get(grant.id).calls_used==1
