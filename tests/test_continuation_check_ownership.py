"""Managed revision boundaries at the original independent-check entry points."""
from m2_test_support import deny_real_network
from datetime import datetime,timedelta,timezone
import pytest

from apcore import preauth
from apcore.tasks.continuation import create_continuation,enable_continuation,stop_continuation
from apcore.tasks.continuation_models import CreateContinuationRequest,ContinuationCommand
from apcore.tasks.store import Conflict
from apcore.verification import review_jobs,code_jobs
from apcore.verification.semantic_models import CreateReviewJobRequest
from test_semantic_review_input import material
from test_semantic_review_jobs import response
from test_code_check_jobs import code_case,fake_capture
from apcore.fake import ScriptedChatModel


def command(item,key):
    return ContinuationCommand(client_request_id=key,expected_version=item.version)


def parent(store,task):
    grant=preauth.register(scope=["model.m27","tool.write_file.*"],max_calls=20,
        source="Synthetic managed-check ownership",expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat())
    rev=store.get_revision(task.current_revision_id)
    item=create_continuation(store,task.task_id,CreateContinuationRequest(client_request_id="parent",
        expected_revision_id=task.current_revision_id,policy={"planning_model_key":"m27",
            "planning_grant_ref":grant.id,"execution_grant_ref":grant.id,"allowed_capabilities":["write_file@v1"],
            "source_ids":[source.source_id for source in rev.source_refs],"write_paths":[req.path for req in rev.required_checks],
            "read_paths":[],"dry":False}),actor="local")
    return item,grant


def review_request(task,grant,key="review"):
    return CreateReviewJobRequest(client_request_id=key,expected_revision_id=task.current_revision_id,
        criterion_id="criterion-1",model_key="m27",preauth_id=grant.id,dry=False)


@pytest.mark.parametrize("stopped",[False,True])
def test_raw_review_creation_cannot_escape_managed_revision(material,stopped):
    store,task,run,root,_,_=material
    item,grant=parent(store,task)
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    assert item.enabled
    if stopped:item=stop_continuation(store,item.continuation_id,command(item,"stop"))
    with pytest.raises(Conflict,match="revision_is_managed_by_continuation"):
        review_jobs.create_review_job(store,run.run_id,review_request(task,grant))
    assert not review_jobs.list_review_jobs(store,run.run_id)
    assert preauth.get(grant.id).calls_used==0 and root.joinpath("report.txt").read_text()=="Total is 30.50."


@pytest.mark.parametrize("stopped",[False,True])
def test_raw_code_check_creation_cannot_escape_managed_revision(code_case,stopped):
    store,client,task,run,root,check_grant,request=code_case
    item,grant=parent(store,task)
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    assert item.enabled
    if stopped:item=stop_continuation(store,item.continuation_id,command(item,"stop"))
    with pytest.raises(Conflict,match="revision_is_managed_by_continuation"):
        code_jobs.create_code_job(store,run.run_id,request)
    assert not code_jobs.list_code_jobs(store,run.run_id) and preauth.get(check_grant.id).calls_used==0


def test_unowned_queued_review_blocks_enable_without_canceling_manual_work(material):
    store,task,run,root,_,_=material
    item,grant=parent(store,task)
    ticket=review_jobs.create_review_job(store,run.run_id,review_request(task,grant))
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    assert item.disposition=="needs_decision" and item.reason_code=="task_has_unowned_work"
    assert item.enabled_at is None and review_jobs.get_review_job(store,ticket.job_id).status=="queued"
    stop_continuation(store,item.continuation_id,command(item,"stop-disabled-parent"))
    model=ScriptedChatModel(script=[response()])
    assert review_jobs.run_review_job(store,ticket.job_id,model_factory=lambda _:model).verdict=="passed"
    assert model.cursor==1 and preauth.get(grant.id).calls_used==1


def test_unowned_queued_code_check_blocks_enable_without_takeover(code_case):
    store,client,task,run,root,check_grant,request=code_case
    item,grant=parent(store,task)
    ticket=code_jobs.create_code_job(store,run.run_id,request)
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    assert item.disposition=="needs_decision" and item.reason_code=="task_has_unowned_work"
    assert item.enabled_at is None and code_jobs.get_code_job(store,ticket.job_id).status=="queued"
    assert preauth.get(check_grant.id).calls_used==0


def test_known_review_and_original_request_remain_readonly_after_enable(material):
    store,task,run,root,_,_=material
    item,grant=parent(store,task);request=review_request(task,grant)
    ticket=review_jobs.create_review_job(store,run.run_id,request)
    model=ScriptedChatModel(script=[response()])
    done=review_jobs.run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    assert done.verdict=="passed"
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    assert item.enabled and review_jobs.create_review_job(store,run.run_id,request)==ticket
    assert review_jobs.run_review_job(store,ticket.job_id,model_factory=lambda _:model)==done
    assert model.cursor==1 and preauth.get(grant.id).calls_used==1


def test_legacy_unowned_review_claim_is_blocked_even_if_old_parent_was_enabled(material,monkeypatch):
    store,task,run,root,_,_=material
    item,grant=parent(store,task)
    ticket=review_jobs.create_review_job(store,run.run_id,review_request(task,grant))
    # Reproduce an enabled record created before the unowned-check enable guard.
    with monkeypatch.context() as old:
        old.setattr("apcore.tasks.continuation._guard",lambda *args:None)
        item=enable_continuation(store,item.continuation_id,command(item,"legacy-enable"))
    model=ScriptedChatModel(script=[response()])
    with pytest.raises(Conflict,match="revision_is_managed_by_continuation"):
        review_jobs.run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    assert model.cursor==0 and preauth.get(grant.id).calls_used==0


def test_legacy_unowned_code_claim_is_blocked_before_runner(code_case,monkeypatch):
    store,client,task,run,root,check_grant,request=code_case
    item,grant=parent(store,task);ticket=code_jobs.create_code_job(store,run.run_id,request)
    with monkeypatch.context() as old:
        old.setattr("apcore.tasks.continuation._guard",lambda *args:None)
        item=enable_continuation(store,item.continuation_id,command(item,"legacy-enable"))
    calls=[]
    monkeypatch.setattr("apcore.execution.isolated_checks.execute",lambda *args,**kwargs:calls.append(args))
    with pytest.raises(Conflict,match="revision_is_managed_by_continuation"):
        code_jobs.run_code_job(store,ticket.job_id)
    assert not calls and preauth.get(check_grant.id).calls_used==0
