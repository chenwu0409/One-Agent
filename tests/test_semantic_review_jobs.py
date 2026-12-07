from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

import pytest
from langchain_core.messages import AIMessage

from apcore import preauth
from apcore.fake import ScriptedChatModel
from apcore.tasks.store import Conflict
from apcore.tasks.models import RunStatus
from apcore.verification.review_jobs import (create_review_job,get_review_job,list_review_jobs,
    run_review_job,resume_review_job,stop_review_job)
from apcore.verification.semantic_models import CreateReviewJobRequest,ResumeReviewRequest
from test_semantic_review_input import material


def grant():
    return preauth.register(scope=["model.m27"],max_calls=20,source="synthetic independent review",
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())


def response(quote="30.50",verdict="passed"):
    return AIMessage(content=json.dumps({"items":[{"rubric_id":"rubric-1","verdict":verdict,
        "reason":"Compare the actual artifact and provided source", "citations":[
            {"document_id":"artifact","quote":quote},{"document_id":"source:ledger","quote":"30.50"}]}]}))


def configured(material, *, dry=False):
    store,task,run,_,_,_ = material
    approval = grant()
    request = CreateReviewJobRequest(client_request_id="create",expected_revision_id=task.current_revision_id,
        criterion_id="criterion-1",model_key="m27",preauth_id=approval.id,dry=dry)
    ticket = create_review_job(store,run.run_id,request)
    return store,request,ticket,approval


def test_create_and_new_keys_do_not_dispatch_or_repeat_model_work(material):
    store,request,ticket,approval = configured(material)
    assert preauth.get(approval.id).calls_used == 0
    assert create_review_job(store,ticket.run_id,request) == ticket
    assert create_review_job(store,ticket.run_id,request.model_copy(update={"client_request_id":"another-key"})) == ticket
    assert len(list_review_jobs(store,ticket.run_id)) == 1
    model = ScriptedChatModel(script=[response()])
    job = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    assert job.status == "reviewed" and job.verdict == "passed" and model.cursor == 1
    assert job.inputs.artifact_text == "Total is 30.50."
    assert job.attempts[0].response_text and job.attempts[0].dispatch_state == "response_received"
    assert run_review_job(store,ticket.job_id,model_factory=lambda _:model) == job
    assert model.cursor == preauth.get(approval.id).calls_used == 1


def test_invalid_citation_needs_explicit_resume_same_job_with_new_authorization(material):
    store,_,ticket,approval = configured(material)
    model = ScriptedChatModel(script=[response("fabricated approval"),response()])
    first = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    assert first.status == "unknown" and first.result is None and model.cursor == 1
    assert first.attempts[0].dispatch_state == "response_received"
    new = grant()
    request = ResumeReviewRequest(client_request_id="resume",expected_version=first.version,preauth_id=new.id)
    resumed = resume_review_job(store,ticket.job_id,request)
    assert resumed.status == "queued" and resumed.preauth_id == approval.id
    second = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    assert second.status == "reviewed" and second.verdict == "passed" and model.cursor == 2
    assert [a.preauth_id for a in second.attempts] == [approval.id,new.id]
    assert preauth.get(approval.id).calls_used == preauth.get(new.id).calls_used == 1
    assert resume_review_job(store,ticket.job_id,request) == resumed
    assert get_review_job(store,ticket.job_id) == second


def test_same_input_failed_judgment_cannot_be_resampled_by_new_id(material):
    store,request,ticket,_ = configured(material)
    model = ScriptedChatModel(script=[response(verdict="failed"),response()])
    failed = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    assert failed.verdict == "failed"
    with pytest.raises(Conflict):
        resume_review_job(store,ticket.job_id,ResumeReviewRequest(client_request_id="try-again",
            expected_version=failed.version,preauth_id=grant().id))
    assert create_review_job(store,ticket.run_id,request.model_copy(update={"client_request_id":"new-id"})) == ticket
    with pytest.raises(Conflict):
        create_review_job(store,ticket.run_id,request.model_copy(update={"client_request_id":"new-model","preauth_id":grant().id}))
    assert model.cursor == 1


def test_new_run_does_not_reset_failed_judgment_for_unchanged_material(material):
    store,request,ticket,_ = configured(material)
    model = ScriptedChatModel(script=[response(verdict="failed"),response()])
    failed = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    another = store.create_run(ticket.task_id,ticket.revision_id,"test")
    store.finish_run(store.claim_run(another.run_id,"test",60),RunStatus.ENDED)
    reused = create_review_job(store,another.run_id,request.model_copy(update={"client_request_id":"new-run"}))
    assert reused == ticket and reused.run_id != another.run_id
    assert list_review_jobs(store,another.run_id) == (failed,)
    assert run_review_job(store,reused.job_id,model_factory=lambda _:model) == failed and model.cursor == 1


def test_two_known_invalid_responses_exhaust_original_policy(material):
    store,request,ticket,approval = configured(material)
    model = ScriptedChatModel(script=[response("bad quote")])
    first = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    resume_review_job(store,ticket.job_id,ResumeReviewRequest(client_request_id="one-resume",
        expected_version=first.version,preauth_id=approval.id))
    second = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    assert second.status == "unknown" and len(second.attempts) == 2
    with pytest.raises(Conflict):
        resume_review_job(store,ticket.job_id,ResumeReviewRequest(client_request_id="third",
            expected_version=second.version,preauth_id=approval.id))
    assert create_review_job(store,ticket.run_id,request.model_copy(update={"client_request_id":"reset"})) == ticket
    assert model.cursor == 2


def test_revoked_before_dispatch_can_be_explicitly_reauthorized_without_charging_an_attempt(material):
    store,_,ticket,approval = configured(material)
    preauth.revoke(approval.id)
    model = ScriptedChatModel(script=[response()])
    first = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    assert first.status == "unknown" and first.attempts[0].dispatch_state == "not_dispatched"
    assert model.cursor == 0
    new = grant()
    resume_review_job(store,ticket.job_id,ResumeReviewRequest(client_request_id="re-authorize",
        expected_version=first.version,preauth_id=new.id))
    second = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    assert second.verdict == "passed" and len(second.attempts) == 2 and model.cursor == 1
    assert second.policy.max_attempts == 2


def test_concurrent_resume_replay_never_revives_stopped_job(material):
    store,_,ticket,approval = configured(material)
    first = run_review_job(store,ticket.job_id,model_factory=lambda _:ScriptedChatModel(script=[response("not in artifact")]))
    request = ResumeReviewRequest(client_request_id="same-key",expected_version=first.version,preauth_id=approval.id)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _:resume_review_job(store,ticket.job_id,request),range(2)))
    assert results[0] == results[1] and results[0].version == first.version+1
    assert len(results[0].attempts) == 1
    stopped = stop_review_job(store,ticket.job_id)
    assert stopped.status == "canceled"
    assert resume_review_job(store,ticket.job_id,request) == results[0]
    assert get_review_job(store,ticket.job_id) == stopped
    with pytest.raises(Conflict):
        resume_review_job(store,ticket.job_id,request.model_copy(update={"preauth_id":grant().id}))


def test_two_creation_connection_views_share_one_material_binding(material):
    store,request,ticket,_ = configured(material)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda key:create_review_job(store,ticket.run_id,
            request.model_copy(update={"client_request_id":key})),["concurrent-one","concurrent-two"]))
    assert results == [ticket,ticket]
    assert len(list_review_jobs(store,ticket.run_id)) == 1


def test_unknown_provider_result_never_reinvokes_even_with_new_grant(material):
    store,_,ticket,_ = configured(material)
    calls = []
    class Unknown:
        apcore_offline = True
        def invoke(self,payload):
            calls.append(1)
            raise TimeoutError("synthetic result loss")
    job = run_review_job(store,ticket.job_id,model_factory=lambda _:Unknown())
    assert job.status == "unknown" and job.attempts[0].dispatch_state == "unknown"
    with pytest.raises(Conflict):
        resume_review_job(store,ticket.job_id,ResumeReviewRequest(client_request_id="retry",
            expected_version=job.version,preauth_id=grant().id))
    assert run_review_job(store,ticket.job_id,model_factory=lambda _:Unknown()) == job
    assert len(calls) == 1


def test_stop_during_actual_inference_preserves_response_without_publishing_judgment(material):
    store,_,ticket,_ = configured(material)
    entered,release = threading.Event(),threading.Event()
    class Slow:
        apcore_offline = True
        def invoke(self,payload):
            entered.set()
            assert release.wait(10)
            return response()
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(run_review_job,store,ticket.job_id,model_factory=lambda _:Slow())
        assert entered.wait(10)
        try:
            same = run_review_job(store,ticket.job_id,model_factory=lambda _:pytest.fail("duplicate invoke"))
            assert same.status == "running"
            stopped = stop_review_job(store,ticket.job_id)
            assert stopped.status == "canceled"
        finally:
            release.set()
        actual = future.result(timeout=10)
    assert actual.status == "canceled" and actual.result is None and actual.verdict is None
    assert actual.attempts[-1].dispatch_state == "response_received" and actual.attempts[-1].response_text


def test_changed_artifact_rejects_late_review_and_old_job_resume(material):
    store,_,ticket,approval = configured(material)
    root = material[3]
    class Changed:
        apcore_offline = True
        def invoke(self,payload):
            (root / "report.txt").write_text("Changed total: 99",encoding="utf-8")
            return response()
    job = run_review_job(store,ticket.job_id,model_factory=lambda _:Changed())
    assert job.status == "unknown" and job.result is None
    with pytest.raises(Conflict):
        resume_review_job(store,ticket.job_id,ResumeReviewRequest(client_request_id="resume-old-file",
            expected_version=job.version,preauth_id=approval.id))


def test_dry_review_retains_unknown_instead_of_simulating_quality(material):
    store,_,ticket,_ = configured(material,dry=True)
    job = run_review_job(store,ticket.job_id)
    assert job.status == "reviewed" and job.verdict == "unknown" and job.dry


def test_real_process_death_after_claim_does_not_repeat_inference(material,tmp_path):
    store,_,ticket,_ = configured(material)
    marker = tmp_path / "actual-inference"
    code = '''
import os,sys
from pathlib import Path
from apcore.tasks.store import TaskStore
from apcore.verification.review_jobs import run_review_job
class Crash:
    apcore_offline=True
    def invoke(self,payload):
        Path(sys.argv[2]).write_text("invoked once",encoding="utf-8")
        os._exit(71)
run_review_job(TaskStore(),sys.argv[1],model_factory=lambda key:Crash())
'''
    child = subprocess.run([sys.executable,"-c",code,ticket.job_id,str(marker)],
        capture_output=True,text=True,timeout=25,env=os.environ.copy())
    assert child.returncode == 71, child.stderr
    assert marker.read_text(encoding="utf-8") == "invoked once"
    actual = get_review_job(store,ticket.job_id)
    assert actual.status == "running" and actual.attempts[-1].dispatch_state == "claimed"
    assert run_review_job(store,ticket.job_id,model_factory=lambda _:pytest.fail("must not repeat")) == actual


def test_valid_review_json_with_length_finish_is_persisted_as_incomplete_after_restart(material):
    store,_,ticket,_=configured(material)
    message=response().model_copy(update={"response_metadata":{"finish_reason":"length"}})
    job=run_review_job(store,ticket.job_id,model_factory=lambda _:ScriptedChatModel(script=[message]))
    assert job.status=="unknown" and job.result is None and job.verdict is None
    assert job.detail=="response_truncated"
    attempt=job.attempts[0]
    assert attempt.dispatch_state=="response_received" and attempt.detail=="response_truncated"
    assert attempt.response_text==message.content and attempt.response_digest
    code="from apcore.sdk.client import LocalClient;import sys;print(LocalClient().get_review_job(sys.argv[1]).model_dump_json())"
    child=subprocess.run([sys.executable,"-c",code,job.job_id],capture_output=True,text=True,encoding="utf-8",timeout=30,
        env={**os.environ,"PYTHONUTF8":"1"})
    assert child.returncode==0,child.stderr
    assert json.loads(child.stdout.strip().splitlines()[-1])==job.model_dump(mode="json")


def test_invalid_proposal_keeps_known_response_and_distinguishes_unchanged_material(material):
    store,_,ticket,_=configured(material)
    actual=response()
    data=json.loads(actual.content)
    data["items"][0]["uncertainties"]=["The supplied evidence still leaves this criterion undecided"]
    message=AIMessage(content=json.dumps(data))
    job=run_review_job(store,ticket.job_id,model_factory=lambda _:ScriptedChatModel(script=[message]))
    assert job.status=="unknown" and job.verdict is None and job.result is None
    assert job.detail=="invalid_review_proposal"
    assert job.attempts[0].detail==job.detail and job.attempts[0].dispatch_state=="response_received"
    assert job.attempts[0].response_text==message.content
    assert job.inputs.manifest_digest()==job.input_manifest_digest
