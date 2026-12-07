"""Both proposal domains share the same durable recovery and human-decision boundaries."""
import json
import os
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from langchain_core.messages import AIMessage
from starlette.testclient import TestClient

from apcore import preauth,modelcall
from apcore.api import app
from apcore.fake import ScriptedChatModel
from apcore.sdk.client import ApcoreClient,LocalClient
from apcore.tasks.api_models import CreateIntakeAttemptRequest,ConfirmDraftRequest
from apcore.tasks.intake import IntakeProposal,Gap
from apcore.tasks.intake_sessions import create_attempt,run_attempt,get_attempt,stop_attempt
from apcore.tasks.intake_proposals import IntakeAdapter
from apcore.tasks.proposal_runtime import _attempts
from apcore.tasks.store import TaskStore,Conflict,NotFound
from test_intake_sessions import setup


def valid(gap=None):
    return IntakeProposal(objective="整理报告",constraints=("只用提供材料",),criteria=("核对报告",),
        gaps=(gap,) if gap else ()).model_dump_json()


def queued(setup,monkeypatch,responses):
    from apcore.tasks import intake_sessions
    store,session,grant,_=setup
    body=CreateIntakeAttemptRequest(client_request_id="bounded",expected_version=session.version,
        preauth_id=grant.id,model_key="m27",dry=True,proposal_recovery="one_correction")
    ticket=create_attempt(store,session.session_id,body,actor="owner")
    model=ScriptedChatModel(script=[AIMessage(content=s) for s in responses])
    monkeypatch.setattr(intake_sessions,"_offline_model",lambda *args:model)
    return store,session,grant,ticket,model


@pytest.mark.parametrize("strategy",("ask","lookup"))
def test_valid_human_question_or_lookup_is_not_retried_away(setup,monkeypatch,strategy):
    gap=Gap(question="需要明确的决定或资料",strategy=strategy,impact="high" if strategy=="ask" else "low",reversible=False)
    store,session,grant,ticket,model=queued(setup,monkeypatch,[valid(gap),"must not be used"])
    completed=LocalClient().execute_intake_attempt(ticket.attempt_id)
    draft=store.get_draft(completed.draft_id)
    assert completed.status=="recorded" and draft.result.status==("needs_decision" if strategy=="ask" else "needs_lookup")
    assert model.cursor==1 and preauth.get(grant.id).calls_used==1
    with pytest.raises(Conflict):store.confirm_draft(draft.draft_id,"premature","confirm")
    with pytest.raises(NotFound):store.get_task(session.reserved_task_id)


def test_two_invalid_responses_stop_without_fabricating_a_draft(setup,monkeypatch):
    store,session,grant,ticket,model=queued(setup,monkeypatch,["PRIVATE invalid JSON","PRIVATE invalid JSON"])
    client=LocalClient()
    result=client.execute_intake_attempt(ticket.attempt_id)
    assert result.status=="unknown" and result.detail=="proposal_correction_limit" and result.draft_id is None
    assert client.execute_intake_attempt(ticket.attempt_id)==result
    assert model.cursor==2 and preauth.get(grant.id).calls_used==2
    with TestClient(app) as http:
        response=http.get(f"/v3/intake-attempts/{ticket.attempt_id}")
        assert "PRIVATE" not in response.text and "input_messages" not in response.text
        assert 'id="intake-proposal-recovery"' in http.get("/").text
        script=http.get("/static/intake-workbench.js")
        assert script.status_code==200 and "intake-proposal-recovery" in script.text
    with store._connection() as conn:
        rows=_attempts(conn,IntakeAdapter().read(store,ticket.attempt_id,conn))
    assert [a.status for a in rows]==["invalid","invalid"]
    assert all(a.revision_id is None and a.task_id==session.reserved_task_id for a in rows)


def test_draft_attempt_and_response_publication_roll_back_and_recover_without_model(setup,monkeypatch):
    from apcore.tasks import proposal_runtime
    store,session,grant,ticket,model=queued(setup,monkeypatch,[valid()])
    original=proposal_runtime._put
    class Crash(BaseException):pass
    def fault(store,conn,attempt):
        original(store,conn,attempt)
        if attempt.status=="admitted":raise Crash()
    with monkeypatch.context() as patch:
        patch.setattr(proposal_runtime,"_put",fault)
        with pytest.raises(Crash):run_attempt(store,ticket.attempt_id)
    assert get_attempt(store,ticket.attempt_id).status=="running"
    with store._connection() as conn:
        assert conn.execute("SELECT count(*) FROM intake_drafts").fetchone()[0]==0
    complete=run_attempt(TaskStore(),ticket.attempt_id,model_factory=lambda _:pytest.fail("reuse stored response"))
    assert complete.status=="recorded" and complete.draft_id
    assert preauth.get(grant.id).calls_used==1


def test_canceled_inflight_interpretation_does_not_publish_or_correct(setup,monkeypatch):
    from apcore.tasks import intake_sessions
    store,session,grant,ticket,model=queued(setup,monkeypatch,[valid()])
    calls=[]
    class Model:
        def invoke(self,payload):
            calls.append(payload)
            stop_attempt(store,ticket.attempt_id)
            return AIMessage(content=valid(),usage_metadata={"input_tokens":5,"output_tokens":5,"total_tokens":10})
    monkeypatch.setattr(intake_sessions,"_offline_model",lambda *args:Model())
    assert run_attempt(store,ticket.attempt_id).status=="canceled"
    assert run_attempt(TaskStore(),ticket.attempt_id).status=="canceled" and len(calls)==1
    with store._connection() as conn:assert conn.execute("SELECT count(*) FROM intake_drafts").fetchone()[0]==0


def test_concurrent_interpretation_continuation_keeps_one_dispatch_owner(setup,monkeypatch):
    from apcore.tasks import intake_sessions
    store,session,grant,ticket,model=queued(setup,monkeypatch,["not JSON",valid()])
    entered,release=Event(),Event();calls=[]
    class Model:
        def invoke(self,payload):
            calls.append(payload)
            if len(calls)==1:
                entered.set();assert release.wait(10)
                return AIMessage(content="not JSON",usage_metadata={"input_tokens":5,"output_tokens":5,"total_tokens":10})
            return AIMessage(content=valid(),usage_metadata={"input_tokens":5,"output_tokens":5,"total_tokens":10})
    monkeypatch.setattr(intake_sessions,"_offline_model",lambda *args:Model())
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending=pool.submit(LocalClient().execute_intake_attempt,ticket.attempt_id)
        assert entered.wait(5)
        try:assert LocalClient().execute_intake_attempt(ticket.attempt_id).status=="running" and len(calls)==1
        finally:release.set()
        complete=pending.result(timeout=15)
    assert complete.status=="recorded" and len(calls)==2
    assert preauth.get(grant.id).calls_used==2


@pytest.mark.parametrize("window",("claimed","received","second_ready","admitted"))
def test_actual_interpretation_process_exit_never_repeats_a_claimed_call(setup,monkeypatch,window):
    from apcore.tasks import intake_sessions
    store,session,grant,ticket,model=queued(setup,monkeypatch,["not JSON",valid()])
    code="""import os,sys,json
from contextlib import contextmanager
from langchain_core.messages import AIMessage
from apcore.fake import ScriptedChatModel
from apcore.tasks.intake_sessions import run_attempt
from apcore.tasks.store import TaskStore
store=TaskStore();original=store._connection
model=ScriptedChatModel(script=[AIMessage(content='not JSON'),AIMessage(content=sys.argv[3])])
@contextmanager
def checkpoint(*,write=False):
    with original(write=write) as conn:yield conn
    if write:
        with original() as conn:rows=conn.execute("SELECT data FROM records WHERE kind='ProposalAttempt' ORDER BY json_extract(data,'$.sequence')").fetchall()
        attempts=[json.loads(r[0]) for r in rows]
        if attempts:
            a=attempts[-1];target=sys.argv[2]
            if a['status']==target or (target=='second_ready' and a['sequence']==2 and a['status']=='ready'):os._exit(17)
store._connection=checkpoint
run_attempt(store,sys.argv[1],model_factory=lambda _:model)
raise SystemExit('expected exit not reached')
"""
    child=subprocess.run([sys.executable,"-c",code,ticket.attempt_id,window,valid()],capture_output=True,
        env={**os.environ,"PYTHONUTF8":"1","PYTHONPATH":str(Path.cwd()/"src")},timeout=30)
    assert child.returncode==17,child.stderr.decode("utf-8",errors="replace")
    assert get_attempt(store,ticket.attempt_id).status==("recorded" if window=="admitted" else "running")
    monkeypatch.setattr(intake_sessions,"_offline_model",lambda *args:ScriptedChatModel(script=[AIMessage(content=valid())]))
    with TestClient(app) as http:
        client=ApcoreClient(base_url="http://testserver",client=http)
        complete=client.execute_intake_attempt(ticket.attempt_id)
        assert client.execute_intake_attempt(ticket.attempt_id)==complete
    if window=="claimed":
        assert complete.status=="running" and preauth.get(grant.id).calls_used==0
    else:
        assert complete.status=="recorded" and complete.draft_id
        assert preauth.get(grant.id).calls_used==2


def test_all_interpretation_calls_keep_reserved_task_budget_identity_after_confirmation(setup,monkeypatch):
    store,session,grant,ticket,model=queued(setup,monkeypatch,["not JSON",valid()])
    ids=[];original=modelcall.call_model
    def track(**kwargs):ids.append(kwargs["budget_task_id"]);return original(**kwargs)
    monkeypatch.setattr(modelcall,"call_model",track)
    complete=run_attempt(store,ticket.attempt_id)
    task=LocalClient().confirm_intake_draft(complete.draft_id,ConfirmDraftRequest(client_request_id="confirm",title="report"))
    assert ids==[session.reserved_task_id]*2 and task.task_id==session.reserved_task_id
    with store._connection() as conn:
        history=_attempts(conn,IntakeAdapter().read(store,ticket.attempt_id,conn))
    assert history[-1].draft_id==complete.draft_id and history[-1].revision_id is None
    assert history[-1].input_version==session.session_id+":2"
