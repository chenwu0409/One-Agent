"""Known-invalid proposals can be corrected; unknown effects cannot be retried."""
import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage
from starlette.testclient import TestClient

from apcore import preauth
from apcore.api import app
from apcore.fake import ScriptedChatModel
from apcore.sdk.client import ApcoreClient
from apcore.tasks.api_models import CreatePlanningJobRequest, CreateRunRequest, ExecuteRunRequest
from apcore.tasks.planning_jobs import get_job
from apcore.tasks.proposal_attempts import _owner
from apcore.tasks.store import TaskStore
from apcore.verification.automatic import verify_predefined_delivery
from apcore.verification.delivery import get_delivery, get_acceptance
from test_repair_planning import factory, failed_case, repaired_plan


def message(text):
    return AIMessage(content=text,usage_metadata={"input_tokens":5,"output_tokens":5,"total_tokens":10})


def recovery_case(factory,monkeypatch,responses):
    from apcore.tasks import planning_jobs
    store,client,task,run,root,tools,models,failed,request=failed_case(factory)
    model=ScriptedChatModel(script=[message(text) for text in responses(failed)])
    monkeypatch.setattr(planning_jobs,"_offline_model",lambda *args:model)
    payload={**request.model_dump(mode="json"),"proposal_recovery":"one_correction"}
    return store,client,task,run,root,tools,models,failed,payload,model


def test_public_job_corrects_once_then_executes_and_verifies_original_requirements(factory,monkeypatch):
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,
        lambda failed:["not JSON",repaired_plan(failed).model_dump_json()])
    with TestClient(app) as http:
        response=http.post(f"/v3/tasks/{task.task_id}/planning-jobs",json=payload)
        assert response.status_code==202,response.text
        remote=ApcoreClient(base_url="http://testserver",client=http)
        ticket=response.json()
        job=remote.get_planning_job(ticket["job_id"])
        assert job.status=="proposed" and job.proposal_recovery=="one_correction"
        assert model.cursor==2 and preauth.get(models.id).calls_used==2
        assert http.post(f"/v3/tasks/{task.task_id}/planning-jobs",json=payload).json()==ticket
        assert model.cursor==2
        planned=remote.queue_task_run(task.task_id,CreateRunRequest(client_request_id="corrected-plan-run",
            revision_id=task.current_revision_id,plan_id=job.plan_id))
        result=remote.execute_task_run(planned.run_id,ExecuteRunRequest(preauth_id=tools.id))
        assert result.status.value=="ended"
    assert (root/"sales.csv").read_bytes()==b"amount\n10.00\n20.50\n"
    verification=verify_predefined_delivery(store,planned.run_id)
    assert verification.verdict=="passed"
    assert all(check.verdict=="passed" for check in get_delivery(store,verification.delivery_id).checks)
    assert get_acceptance(store,verification.delivery_id) is None
    assert get_delivery(store,failed.delivery_id).checks[0].verdict=="failed"
    assert preauth.get(models.id).calls_used==2 and preauth.get(tools.id).calls_used==2


@pytest.mark.parametrize("texts", (("not JSON","still not JSON"),("same invalid text","same invalid text")))
def test_two_invalid_responses_stop_and_preserve_both_failures(factory,monkeypatch,texts):
    from apcore.tasks.proposal_attempts import _attempts
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,lambda _:texts)
    request=CreatePlanningJobRequest.model_validate(payload)
    ticket=client.create_planning_job(task.task_id,request)
    job=client.get_planning_job(ticket.job_id)
    assert job.status=="unknown" and job.detail=="proposal_correction_limit"
    assert client.advance_planning_job(job.job_id)==job
    assert client.create_planning_job(task.task_id,request)==ticket
    with store._connection() as conn:
        attempts=_attempts(conn,job)
    assert [a.status for a in attempts]==["invalid","invalid"]
    assert [a.response_text for a in attempts]==list(texts)
    assert model.cursor==2 and preauth.get(models.id).calls_used==2
    assert (root/"sales.csv").read_bytes().endswith(b"22.50\n")


def test_original_single_call_policy_and_request_fingerprint_stay_compatible(factory,monkeypatch):
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,
        lambda failed:["not JSON",repaired_plan(failed).model_dump_json()])
    payload.pop("proposal_recovery")
    request=CreatePlanningJobRequest.model_validate(payload)
    ticket=client.create_planning_job(task.task_id,request)
    assert client.get_planning_job(ticket.job_id).status=="unknown" and model.cursor==1
    assert client.create_planning_job(task.task_id,request)==ticket
    assert model.cursor==1
    with store._connection() as conn:
        raw=conn.execute("SELECT request_json FROM requests WHERE operation=?",("planning_job:"+task.task_id,)).fetchone()[0]
        assert "proposal_recovery" not in raw
        assert conn.execute("SELECT count(*) FROM records WHERE kind='ProposalAttempt'").fetchone()[0]==1  # Repair none now retains one response; still no correction.
    with TestClient(app) as http:
        assert http.post(f"/v3/planning-jobs/{ticket.job_id}/advance").status_code==409
        changed={**payload,"proposal_recovery":"one_correction"}
        assert http.post(f"/v3/tasks/{task.task_id}/planning-jobs",json=changed).status_code==409


@pytest.mark.parametrize("change", ("stop", "revision", "truncated", "no_usage", "grant_limit", "upstream"))
def test_controls_and_incomplete_results_cannot_trigger_correction(factory,monkeypatch,change):
    from datetime import datetime,timedelta,timezone
    from apcore.tasks.models import RevisionSpec
    from apcore.tasks import planning_jobs
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,
        lambda failed:["not JSON",repaired_plan(failed).model_dump_json()])
    if change=="grant_limit":
        grant=preauth.register(scope=["model.m27"],max_calls=1,
            expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),source="bounded correction control")
        payload["preauth_id"]=grant.id
    calls=[]
    class Model:
        def invoke(self,messages):
            calls.append(messages)
            if change=="stop":
                client.stop_planning_job(client.list_planning_jobs(task.task_id)[0].job_id)
            elif change=="revision":
                store.revise(task.task_id,task.current_revision_id,RevisionSpec(request_text="changed",objective="new",criteria=("new",)))
            if change=="upstream":raise ConnectionError("possibly dispatched")
            if change=="no_usage":return AIMessage(content="not JSON")
            if change=="truncated":return message("not JSON").model_copy(update={"response_metadata":{"finish_reason":"length"}})
            return message("not JSON")
    monkeypatch.setattr(planning_jobs,"_offline_model",lambda *args:Model())
    ticket=client.create_planning_job(task.task_id,CreatePlanningJobRequest.model_validate(payload))
    job=client.get_planning_job(ticket.job_id)
    assert job.status==("canceled" if change=="stop" else "unknown")
    assert len(calls)==1
    assert client.advance_planning_job(job.job_id)==job
    assert len(calls)==1
    assert (root/"sales.csv").read_bytes().endswith(b"22.50\n")


def test_concurrent_advance_does_not_dispatch_a_claimed_call_again(factory,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from apcore.tasks import planning_jobs
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,
        lambda failed:["not JSON",repaired_plan(failed).model_dump_json()])
    entered,release=Event(),Event()
    calls=[]
    class Model:
        def invoke(self,messages):
            calls.append(messages)
            if len(calls)==1:
                entered.set()
                assert release.wait(10)
                return message("not JSON")
            return message(repaired_plan(failed).model_dump_json())
    monkeypatch.setattr(planning_jobs,"_offline_model",lambda *args:Model())
    with ThreadPoolExecutor(max_workers=2) as pool:
        future=pool.submit(client.create_planning_job,task.task_id,CreatePlanningJobRequest.model_validate(payload))
        assert entered.wait(5)
        job=client.list_planning_jobs(task.task_id)[0]
        try:
            assert client.advance_planning_job(job.job_id).status=="running"
            assert len(calls)==1
        finally:
            release.set()
        ticket=future.result(timeout=15)
    assert client.get_planning_job(ticket.job_id).status=="proposed"
    assert len(calls)==2 and preauth.get(models.id).calls_used==2


@pytest.mark.parametrize("window", ("claimed", "received", "second_ready", "admitted"))
def test_actual_process_exit_recovers_without_redispatch(factory,monkeypatch,window):
    import os,subprocess,sys
    from apcore.tasks import planning_jobs
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,
        lambda failed:["not JSON",repaired_plan(failed).model_dump_json()])
    ticket,_=planning_jobs.create_job(store,task.task_id,CreatePlanningJobRequest.model_validate(payload))
    code="""import os,sys,json
from contextlib import contextmanager
from langchain_core.messages import AIMessage
from apcore.fake import ScriptedChatModel
from apcore.tasks import planning_jobs
from apcore.tasks.store import TaskStore
store=TaskStore();original=store._connection
model=ScriptedChatModel(script=[AIMessage(content='not JSON',usage_metadata={'input_tokens':5,'output_tokens':5,'total_tokens':10}),AIMessage(content=sys.argv[3],usage_metadata={'input_tokens':5,'output_tokens':5,'total_tokens':10})])
@contextmanager
def checkpoint(*,write=False):
    with original(write=write) as conn:yield conn
    if write:
        with original() as conn:
            rows=conn.execute("SELECT data FROM records WHERE kind='ProposalAttempt' ORDER BY json_extract(data,'$.sequence')").fetchall()
        attempts=[json.loads(r[0]) for r in rows]
        if attempts:
            a=attempts[-1];target=sys.argv[2]
            if a['status']==target or (target=='second_ready' and a['sequence']==2 and a['status']=='ready'):os._exit(17)
store._connection=checkpoint
planning_jobs.run_job(store,sys.argv[1],model_factory=lambda _:model)
raise SystemExit('expected process exit was not reached')
"""
    env={**os.environ,"PYTHONUTF8":"1","PYTHONPATH":str(Path.cwd()/"src")}
    child=subprocess.run([sys.executable,"-c",code,ticket.job_id,window,repaired_plan(failed).model_dump_json()],
        capture_output=True,env=env,timeout=30)
    assert child.returncode==17,child.stderr.decode("utf-8",errors="replace")
    original=client.get_planning_job(ticket.job_id)
    assert original.status==("proposed" if window=="admitted" else "running")
    monkeypatch.setattr(planning_jobs,"_offline_model",lambda *args:ScriptedChatModel(script=[message(repaired_plan(failed).model_dump_json())]))
    with TestClient(app) as http:
        remote=ApcoreClient(base_url="http://testserver",client=http)
        job=remote.advance_planning_job(ticket.job_id)
    if window=="claimed":
        assert job.status=="running" and preauth.get(models.id).calls_used==0
    else:
        assert job.status=="proposed" and preauth.get(models.id).calls_used==2
        assert client.advance_planning_job(job.job_id)==job
    assert (root/"sales.csv").read_bytes().endswith(b"22.50\n")


def test_public_surface_exposes_choice_but_not_raw_proposal_evidence(factory,monkeypatch):
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,lambda _:["PRIVATE invalid response"]*2)
    with TestClient(app) as http:
        remote=ApcoreClient(base_url="http://testserver",client=http)
        ticket=remote.create_planning_job(task.task_id,CreatePlanningJobRequest.model_validate(payload))
        text=http.get(f"/v3/planning-jobs/{ticket.job_id}").text
        assert "PRIVATE" not in text and "input_messages" not in text
        page=http.get("/").text
        assert 'id="task-proposal-recovery"' in page
        assert "advancePlanningJob" in http.get("/static/ap-client.js").text
        assert "task-proposal-recovery" in http.get("/static/task-workbench.js").text


def test_attempt_evidence_and_both_calls_keep_original_task_budget_identity(factory,monkeypatch):
    import hashlib
    from apcore import modelcall
    from apcore.tasks.proposal_attempts import _attempts
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,
        lambda failed:["not JSON",repaired_plan(failed).model_dump_json()])
    budget_ids=[]
    original=modelcall.call_model
    def track(**kwargs):
        budget_ids.append(kwargs["budget_task_id"])
        return original(**kwargs)
    monkeypatch.setattr(modelcall,"call_model",track)
    ticket=client.create_planning_job(task.task_id,CreatePlanningJobRequest.model_validate(payload))
    job=client.get_planning_job(ticket.job_id)
    with store._connection() as conn:
        attempts=_attempts(conn,job)
    assert budget_ids==[task.task_id,task.task_id]
    assert [a.status for a in attempts]==["invalid","admitted"]
    assert attempts[0].response_text=="not JSON"
    assert attempts[0].response_digest==hashlib.sha256(b"not JSON").hexdigest()
    assert attempts[1].plan_id==job.plan_id
    assert all(a.metering_state=="offline" and a.input_tokens==5 and a.output_tokens==5 for a in attempts)


def test_plan_job_attempt_publication_roll_back_together_and_reuse_saved_response(factory,monkeypatch):
    from apcore.tasks import planning_jobs,proposal_runtime as proposal_attempts
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,
        lambda failed:[repaired_plan(failed).model_dump_json()])
    ticket,_=planning_jobs.create_job(store,task.task_id,CreatePlanningJobRequest.model_validate(payload))
    original=proposal_attempts._put
    class Crash(BaseException):pass
    def fail_after_admission(store,conn,attempt):
        original(store,conn,attempt)
        if attempt.status=="admitted":raise Crash()
    with monkeypatch.context() as patch:
        patch.setattr(proposal_attempts,"_put",fail_after_admission)
        with pytest.raises(Crash):planning_jobs.run_job(store,ticket.job_id)
    job=client.get_planning_job(ticket.job_id)
    assert job.status=="running"
    assert len(store.list_plans(task.task_id))==1  # Only the pre-existing failed plan.
    with store._connection() as conn:
        assert proposal_attempts._attempts(conn,_owner(job))[0].status=="received"
    assert not any(e.kind=="planning.proposed" for e in store.events(task.task_id))
    job=planning_jobs.run_job(TaskStore(),ticket.job_id,model_factory=lambda _:pytest.fail("must reuse saved response"))
    assert job.status=="proposed" and preauth.get(models.id).calls_used==1
    assert len(store.list_plans(task.task_id))==2


def saved_invalid_response(factory,monkeypatch):
    from apcore.tasks import planning_jobs,proposal_runtime as proposal_attempts
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,
        lambda failed:["PRIVATE invalid response",repaired_plan(failed).model_dump_json()])
    ticket,_=planning_jobs.create_job(store,task.task_id,CreatePlanningJobRequest.model_validate(payload))
    original=proposal_attempts._record_response
    class Crash(BaseException):pass
    def committed(*args):
        original(*args)
        raise Crash()
    with monkeypatch.context() as patch:
        patch.setattr(proposal_attempts,"_record_response",committed)
        with pytest.raises(Crash):planning_jobs.run_job(store,ticket.job_id)
    return store,client,task,models,ticket,model


def test_changed_model_resources_cannot_silently_resume_an_existing_attempt(factory,monkeypatch):
    from dataclasses import replace
    from apcore import models as registry
    store,client,task,models,ticket,model=saved_invalid_response(factory,monkeypatch)
    original=registry.get_spec
    with monkeypatch.context() as patch:
        patch.setattr(registry,"get_spec",lambda key:replace(original(key),max_output=original(key).max_output+1))
        with TestClient(app) as http:
            response=http.post(f"/v3/planning-jobs/{ticket.job_id}/advance")
            assert response.status_code==409
            assert "PRIVATE" not in response.text
    assert preauth.get(models.id).calls_used==1
    assert client.advance_planning_job(ticket.job_id).status=="proposed"
    assert preauth.get(models.id).calls_used==2


@pytest.mark.parametrize("damage", ("digest", "malformed", "schema_bool"))
def test_corrupt_attempt_cannot_leak_raw_evidence_or_dispatch_again(factory,monkeypatch,damage):
    store,client,task,models,ticket,model=saved_invalid_response(factory,monkeypatch)
    with store._connection(write=True) as conn:
        row=conn.execute("SELECT id,data FROM records WHERE kind='ProposalAttempt'").fetchone()
        damaged=json.loads(row[1])
        if damage=="digest":damaged["input_digest"]="corrupt"
        if damage=="schema_bool":damaged["schema_version"]=True
        value="PRIVATE invalid JSON" if damage=="malformed" else json.dumps(damaged)
        conn.execute("UPDATE records SET data=? WHERE id=?",(value,row[0]))
    with TestClient(app) as http:
        response=http.post(f"/v3/planning-jobs/{ticket.job_id}/advance")
        assert response.status_code==409
        assert "PRIVATE" not in response.text and "input_messages" not in response.text
    assert client.get_planning_job(ticket.job_id).status=="running"
    assert preauth.get(models.id).calls_used==1


def test_advance_keeps_run_scope_and_tenant_boundaries(factory,monkeypatch):
    from apcore import contract
    from apcore.service import ServiceError
    from apcore.tasks import service
    from apcore.tenancy import Identity,TenantError
    store,client,task,models,ticket,model=saved_invalid_response(factory,monkeypatch)
    reader=Identity(tenant_id="default",principal="reader",scopes=frozenset({contract.SCOPE_READ}))
    with pytest.raises(TenantError):service.advance_planning_job(ticket.job_id,reader)
    other=Identity(tenant_id="other",principal="other",scopes=frozenset({contract.SCOPE_RUN}))
    with pytest.raises(ServiceError) as error:service.advance_planning_job(ticket.job_id,other)
    assert error.value.code==contract.ERROR_NOT_FOUND
    assert preauth.get(models.id).calls_used==1


def test_none_policy_is_not_added_to_legacy_request_or_response_json(factory,monkeypatch):
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,
        lambda failed:[repaired_plan(failed).model_dump_json()])
    payload.pop("proposal_recovery")
    request=CreatePlanningJobRequest.model_validate(payload)
    assert "proposal_recovery" not in request.model_dump(mode="json")
    with TestClient(app) as http:
        remote=ApcoreClient(base_url="http://testserver",client=http)
        ticket=remote.create_planning_job(task.task_id,request)
        body=http.get(f"/v3/planning-jobs/{ticket.job_id}").json()
        assert body["status"]=="proposed" and "proposal_recovery" not in body


def test_original_task_budget_can_block_the_second_call(factory,monkeypatch):
    from apcore import budget,models as registry
    from apcore.tasks import planning_jobs
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,
        lambda failed:["not JSON",repaired_plan(failed).model_dump_json()])
    spec=registry.get_spec("m27")
    # A controlled synthetic response without the offline bypass exercises real
    # admission/settlement against the isolated task ledger. No network is involved.
    cap=spec.context_window+spec.max_output
    monkeypatch.setattr(budget,"task_budget_config",lambda:dict(max_cost_cny=0,max_input_tokens=0,max_output_tokens=0,max_total_tokens=cap))
    calls=[]
    class Model:
        def invoke(self,messages):
            calls.append(messages)
            return message("not JSON")
    monkeypatch.setattr(planning_jobs,"_offline_model",lambda *args:Model())
    ticket=client.create_planning_job(task.task_id,CreatePlanningJobRequest.model_validate(payload))
    job=client.get_planning_job(ticket.job_id)
    assert job.status=="unknown" and job.detail=="budget_exhausted"
    assert len(calls)==1 and preauth.get(models.id).calls_used==1
    assert budget.snapshot(task.task_id)["spent"]["total_tokens"]==10
    assert budget.snapshot(task.task_id)["pending_calls"]==0
    assert client.advance_planning_job(job.job_id)==job


def test_internal_recovery_entry_also_requires_the_frozen_policy(factory,monkeypatch):
    from apcore.tasks import planning_jobs,proposal_attempts
    from apcore.tasks.store import Conflict
    store,client,task,run,root,tools,models,failed,payload,model=recovery_case(factory,monkeypatch,
        lambda failed:["not JSON",repaired_plan(failed).model_dump_json()])
    payload.pop("proposal_recovery")
    ticket,_=planning_jobs.create_job(store,task.task_id,CreatePlanningJobRequest.model_validate(payload))
    with pytest.raises(Conflict):
        proposal_attempts.run_recoverable_job(store,ticket.job_id)
    assert model.cursor==0 and preauth.get(models.id).calls_used==0
    assert client.get_planning_job(ticket.job_id).dispatch_claimed is False


def test_schema1_received_planning_record_resumes_through_shared_kernel(factory,monkeypatch):
    store,client,task,models,ticket,model=saved_invalid_response(factory,monkeypatch)
    with store._connection(write=True) as conn:
        row=conn.execute("SELECT id,data FROM records WHERE kind='ProposalAttempt'").fetchone()
        legacy=json.loads(row[1])
        legacy["schema_version"]=1
        legacy["job_id"]=legacy.pop("owner_id")
        legacy["planner_protocol_version"]=legacy.pop("protocol_version")
        for field in ("owner_kind","input_version","draft_id"):legacy.pop(field,None)
        conn.execute("UPDATE records SET data=? WHERE id=?",(json.dumps(legacy),row[0]))
    assert client.advance_planning_job(ticket.job_id).status=="proposed"
    assert preauth.get(models.id).calls_used==2
