from concurrent.futures import ThreadPoolExecutor
import threading
import pytest
from apcore import preauth
from apcore.fake import ScriptedChatModel
from apcore.tasks.models import RunStatus
from apcore.tasks.store import Conflict
from apcore.verification.automation import (create_automation,advance_automation,get_automation,
    stop_automation,resume_automation)
from apcore.verification.automation_models import CreateReviewAutomationRequest,ResumeReviewAutomationRequest
from apcore.verification.review_jobs import get_review_job,run_review_job,resume_review_job
from apcore.verification.semantic_models import ResumeReviewRequest
from apcore.verification.automatic import get_automatic_verification
from apcore.verification.delivery import get_delivery
from test_semantic_review_input import material
from test_semantic_review_jobs import grant,response,configured


def setup(material, *, cap=3,dry=False):
    store,task,_,_,_,_=material
    request=CreateReviewAutomationRequest(client_request_id="config",expected_revision_id=task.current_revision_id,
        criterion_ids=("criterion-1",),model_key="m27",preauth_id=grant().id,dry=dry,max_model_calls=cap)
    config=create_automation(store,task.task_id,request,actor="owner")
    return store,config,request


def test_configuration_replay_no_dispatch_and_fixed_revision_identity(material):
    store,config,request=setup(material)
    assert preauth.get(request.preauth_id).calls_used==0 and config.owned_job_ids==()
    assert create_automation(store,config.task_id,request,actor="owner")==config
    assert create_automation(store,config.task_id,request.model_copy(update={"client_request_id":"another"}),actor="owner")==config
    with pytest.raises(Conflict):
        create_automation(store,config.task_id,request.model_copy(update={"client_request_id":"increase","max_model_calls":4}),actor="owner")
    with pytest.raises(ValueError):
        CreateReviewAutomationRequest.model_validate({**request.model_dump(),"max_model_calls":"3"})


def test_actual_failure_then_new_material_shares_cap_and_preserves_deliveries(material):
    store,config,_=setup(material,cap=2)
    model=ScriptedChatModel(script=[response(verdict="failed"),response(),response()])
    factory=lambda _:model
    first=advance_automation(store,config.automation_id,model_factory=factory)
    old=get_automatic_verification(store,material[2].run_id)
    assert old.verdict=="failed" and model.cursor==1
    assert advance_automation(store,config.automation_id,model_factory=factory)==first
    material[3].joinpath("report.txt").write_text("Updated total is 30.50.",encoding="utf-8")
    second=advance_automation(store,config.automation_id,model_factory=factory)
    actual=get_automatic_verification(store,material[2].run_id)
    assert actual.verdict=="passed" and model.cursor==2 and len(second.owned_job_ids)==2
    assert get_delivery(store,old.delivery_id).checks[0].verdict=="failed"
    with store._connection() as conn:
        assert conn.execute("SELECT count(*) FROM delivery_acceptances").fetchone()[0]==0
    another=store.create_run(config.task_id,config.revision_id,"test")
    store.finish_run(store.claim_run(another.run_id,"test",60),RunStatus.ENDED)
    assert advance_automation(store,config.automation_id,model_factory=factory).status=="active"
    assert model.cursor==2  # Same bytes on a new Run reuse existing judgment.
    material[3].joinpath("report.txt").write_text("Again total is 30.50.",encoding="utf-8")
    blocked=advance_automation(store,config.automation_id,model_factory=factory)
    assert blocked.status=="needs_decision" and model.cursor==2
    with pytest.raises(Conflict):
        resume_automation(store,config.automation_id,ResumeReviewAutomationRequest(client_request_id="reset",
            expected_version=blocked.version,preauth_id=grant().id))


def test_invalid_quote_retry_is_bounded_but_semantic_unknown_is_not_resampled(material):
    store,config,_=setup(material)
    model=ScriptedChatModel(script=[response("fabricated"),response()])
    first=advance_automation(store,config.automation_id,model_factory=lambda _:model)
    assert first.status=="active" and model.cursor==1
    second=advance_automation(store,config.automation_id,model_factory=lambda _:model)
    assert second.reason_code=="verification_passed" and model.cursor==2
    job=get_review_job(store,second.owned_job_ids[0])
    assert len(job.attempts)==2 and job.verdict=="passed"


def test_dry_never_declares_verified_and_stop_does_not_cancel_manual_job(material):
    store,_,ticket,_=configured(material,dry=True)
    _,config,_=setup(material,dry=True)
    blocked=advance_automation(store,config.automation_id)
    assert blocked.status=="needs_decision" and not blocked.owned_job_ids
    assert stop_automation(store,config.automation_id).status=="stopped"
    assert get_review_job(store,ticket.job_id).status=="queued"
    assert run_review_job(store,ticket.job_id).verdict=="unknown"


def test_stop_during_model_retains_actual_attempt_and_blocks_late_publication(material):
    store,config,_=setup(material)
    entered,release=threading.Event(),threading.Event()
    class Waiting(ScriptedChatModel):
        def invoke(self,*args,**kwargs):
            entered.set()
            assert release.wait(10)
            return super().invoke(*args,**kwargs)
    model=Waiting(script=[response()])
    with ThreadPoolExecutor(2) as pool:
        future=pool.submit(advance_automation,store,config.automation_id,model_factory=lambda _:model)
        assert entered.wait(10)
        stopped=stop_automation(store,config.automation_id)
        release.set()
        assert future.result().status=="stopped"
    job=get_review_job(store,stopped.owned_job_ids[0])
    assert job.status=="canceled" and job.result is None and model.cursor==1
    assert job.attempts[-1].dispatch_state=="response_received"
    assert advance_automation(store,config.automation_id)==get_automation(store,config.automation_id)
    assert get_automatic_verification(store,material[2].run_id) is None


def test_concurrent_advance_only_one_model_claim_and_no_competing_stop(material):
    store,config,_=setup(material,cap=1)
    entered,release=threading.Event(),threading.Event()
    class Waiting(ScriptedChatModel):
        def invoke(self,*args,**kwargs):
            entered.set()
            assert release.wait(10)
            return super().invoke(*args,**kwargs)
    model=Waiting(script=[response()])
    with ThreadPoolExecutor(2) as pool:
        first=pool.submit(advance_automation,store,config.automation_id,model_factory=lambda _:model)
        assert entered.wait(10)
        other=advance_automation(store,config.automation_id,model_factory=lambda _:model)
        assert other.status=="active"
        release.set()
        assert first.result().reason_code=="verification_passed"
    assert model.cursor==1 and len(get_automation(store,config.automation_id).owned_job_ids)==1


def test_unfinished_run_revision_change_and_revocation_do_not_dispatch(material):
    store,config,request=setup(material)
    queued=store.create_run(config.task_id,config.revision_id,"test")
    model=ScriptedChatModel(script=[response()])
    assert advance_automation(store,config.automation_id,model_factory=lambda _:model).reason_code=="execution_unfinished"
    assert model.cursor==0
    store.stop_run(queued.run_id)
    store.revise(config.task_id,config.revision_id,material[5])
    assert advance_automation(store,config.automation_id,model_factory=lambda _:model).status=="needs_decision"
    assert model.cursor==0


def test_revoked_grant_requires_explicit_resume_and_does_not_reset_history(material):
    store,config,request=setup(material)
    preauth.revoke(request.preauth_id)
    model=ScriptedChatModel(script=[response()])
    blocked=advance_automation(store,config.automation_id,model_factory=lambda _:model)
    assert blocked.status=="needs_decision" and model.cursor==0 and not blocked.owned_job_ids
    new=grant()
    body=ResumeReviewAutomationRequest(client_request_id="new-grant",expected_version=blocked.version,preauth_id=new.id)
    resumed=resume_automation(store,config.automation_id,body)
    assert resumed.preauth_id==request.preauth_id and resumed.effective_grant()==new.id and resumed.max_model_calls==3
    actual=advance_automation(store,config.automation_id,model_factory=lambda _:model)
    assert actual.reason_code=="verification_passed" and model.cursor==1
    preauth.revoke(new.id)
    assert resume_automation(store,config.automation_id,body)==resumed  # Replay is not a fresh authorization.
    assert get_automation(store,config.automation_id)==actual


def test_unknown_provider_result_never_resumes_or_reissues(material):
    store,config,_=setup(material)
    calls=[]
    class Lost:
        def invoke(self,payload):
            calls.append(payload)
            raise TimeoutError("synthetic response lost after possible dispatch")
    blocked=advance_automation(store,config.automation_id,model_factory=lambda _:Lost())
    assert blocked.status=="needs_decision" and len(calls)==1
    job=get_review_job(store,blocked.owned_job_ids[0])
    assert job.status=="unknown" and job.attempts[-1].dispatch_state=="unknown"
    assert advance_automation(store,config.automation_id,model_factory=lambda _:Lost())==blocked
    with pytest.raises(Conflict):
        resume_automation(store,config.automation_id,ResumeReviewAutomationRequest(client_request_id="blind-retry",
            expected_version=blocked.version,preauth_id=grant().id))
    assert len(calls)==1


def test_public_job_resume_cannot_replace_automation_grant(material):
    store,config,_=setup(material)
    model=ScriptedChatModel(script=[response("invented")])
    actual=advance_automation(store,config.automation_id,model_factory=lambda _:model)
    job=get_review_job(store,actual.owned_job_ids[0])
    assert job.status=="unknown"
    with pytest.raises(Conflict):
        resume_review_job(store,job.job_id,ResumeReviewRequest(client_request_id="bypass",
            expected_version=job.version,preauth_id=grant().id))
    assert model.cursor==1 and get_review_job(store,job.job_id)==job


def test_process_death_after_real_claim_is_not_replayed_on_new_worker(material,tmp_path):
    import os,subprocess,sys
    store,config,_=setup(material)
    marker=tmp_path/"inference-count"
    code='''import os,sys
from pathlib import Path
from apcore.tasks.store import TaskStore
from apcore.verification.automation import advance_automation
class Crash:
    apcore_offline=True
    def invoke(self,payload):
        Path(sys.argv[2]).write_text("1",encoding="utf-8")
        os._exit(71)
advance_automation(TaskStore(),sys.argv[1],model_factory=lambda _:Crash())
'''
    child=subprocess.run([sys.executable,"-c",code,config.automation_id,str(marker)],capture_output=True,
        text=True,timeout=25,env=os.environ.copy())
    assert child.returncode==71,child.stderr
    assert marker.read_text(encoding="utf-8")=="1"
    current=get_automation(store,config.automation_id)
    job=get_review_job(store,current.owned_job_ids[0])
    assert job.status=="running" and job.attempts[-1].dispatch_state=="claimed"
    later=advance_automation(store,config.automation_id,model_factory=lambda _:pytest.fail("cannot reissue unknown invocation"))
    assert later.reason_code in {"review_inflight_or_unresolved","budget_reconciliation_or_capacity"}
    assert get_review_job(store,job.job_id)==job and marker.read_text(encoding="utf-8")=="1"
    from datetime import timedelta
    store._clock=lambda:job.attempts[-1].started_at+timedelta(seconds=current.dispatch_wait_seconds+1)
    timed_out=advance_automation(store,config.automation_id,model_factory=lambda _:pytest.fail("timeout cannot imply not dispatched"))
    assert timed_out.status=="needs_decision" and timed_out.reason_code=="review_outcome_requires_reconciliation"
    with pytest.raises(Conflict):
        resume_automation(store,config.automation_id,ResumeReviewAutomationRequest(client_request_id="after-crash",
            expected_version=timed_out.version,preauth_id=grant().id))
    assert get_review_job(store,job.job_id)==job and marker.read_text(encoding="utf-8")=="1"



def test_task_cap_also_applies_to_public_job_dispatch_entry(material):
    from apcore.verification.review_jobs import create_review_job
    from apcore.verification.semantic_models import CreateReviewJobRequest
    from apcore.criteria import ArtifactRequirement,SemanticReview
    store,task,run,root,_,spec=material
    spec=spec.model_copy(update={"criteria":spec.criteria+("Second review",),"required_checks":spec.required_checks+(
        ArtifactRequirement(path="report.txt",criterion=SemanticReview(id="criterion-2",rubric=("Review text",))),)})
    revision=store.revise(task.task_id,task.current_revision_id,spec)
    run=store.create_run(task.task_id,revision.revision_id,"test")
    store.finish_run(store.claim_run(run.run_id,"test",60),RunStatus.ENDED)
    approval=grant()
    config=create_automation(store,task.task_id,CreateReviewAutomationRequest(client_request_id="two-methods",
        expected_revision_id=revision.revision_id,criterion_ids=("criterion-1","criterion-2"),model_key="m27",
        preauth_id=approval.id,max_model_calls=1),actor="owner")
    tickets=[create_review_job(store,run.run_id,CreateReviewJobRequest(client_request_id=criterion,
        expected_revision_id=revision.revision_id,criterion_id=criterion,model_key="m27",preauth_id=approval.id),
        automation_id=config.automation_id) for criterion in config.criterion_ids]
    model=ScriptedChatModel(script=[response()])
    assert run_review_job(store,tickets[0].job_id,model_factory=lambda _:model).verdict=="passed"
    with pytest.raises(Conflict):
        run_review_job(store,tickets[1].job_id,model_factory=lambda _:pytest.fail("cap bypass"))
    assert model.cursor==1 and get_review_job(store,tickets[1].job_id).attempts==()


def test_newer_failed_run_does_not_review_material_under_older_ended_identity(material):
    store,config,_=setup(material)
    newer=store.create_run(config.task_id,config.revision_id,"test")
    store.finish_run(store.claim_run(newer.run_id,"test",60),RunStatus.FAILED)
    observed=advance_automation(store,config.automation_id,model_factory=lambda _:pytest.fail("failed execution is not reviewable"))
    assert observed.reason_code=="execution_unavailable" and not observed.owned_job_ids


def test_known_not_dispatched_refusal_can_resume_only_after_explicit_new_decision(material):
    store,config,request=setup(material,cap=1)
    model=ScriptedChatModel(script=[response()])
    def withdrawn(_):
        preauth.revoke(request.preauth_id)
        return model
    blocked=advance_automation(store,config.automation_id,model_factory=withdrawn)
    assert blocked.status=="needs_decision" and model.cursor==0
    job=get_review_job(store,blocked.owned_job_ids[0])
    assert job.attempts[-1].dispatch_state=="not_dispatched"
    approval=grant()
    resumed=resume_automation(store,config.automation_id,ResumeReviewAutomationRequest(client_request_id="explicit",
        expected_version=blocked.version,preauth_id=approval.id))
    actual=advance_automation(store,config.automation_id,model_factory=lambda _:model)
    job=get_review_job(store,actual.owned_job_ids[0])
    assert actual.reason_code=="verification_passed" and model.cursor==1
    assert job.preauth_id==request.preauth_id and [a.preauth_id for a in job.attempts]==[request.preauth_id,approval.id]
    assert len(actual.owned_job_ids)==1 and actual.max_model_calls==resumed.max_model_calls==1
