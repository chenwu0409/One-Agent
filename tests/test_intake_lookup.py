"""Actual text lookup/original Intake and HTTP contracts; synthetic model, no network."""
from m2_test_support import deny_real_network
import json,os,subprocess,sys
import pytest
from langchain_core.messages import AIMessage
from starlette.testclient import TestClient
from apcore import preauth,budget
from apcore.api import app
from apcore.sdk.client import ApcoreClient
from apcore.service import ServiceError
from apcore.tasks.api_models import CreateIntakeSessionRequest,CreateIntakeAttemptRequest,GapAnswer
from apcore.tasks.intake import IntakeProposal,Gap
from apcore.tasks.intake_lookup import (get_lookup,advance_lookup,IntakeLookupState,LookupRound,LookupRead,
    ResumeIntakeLookupRequest,_all_reads)
from apcore.tasks.intake_sessions import get_session,get_attempt,list_attempts
from apcore.tasks.worker import run_supervision_cycle
from apcore.tasks.store import TaskStore,Conflict,NotFound
from test_task_continuation import setup
from test_continuation_resume import new_grant


class LookupModel:
    apcore_offline=True
    def __init__(self,mode="normal"):self.mode=mode;self.seen=[]
    def bind(self,**kwargs):return self
    def invoke(self,messages,**kwargs):
        payload=json.loads(messages[-1].content);self.seen.append(payload)
        material=[json.loads(s['excerpt']) for s in payload['sources'] if s['source_id'].startswith('lookup:')]
        if self.mode=="ask" and not payload['clarifications']:
            gaps=(Gap(question="Which business promise is approved?",strategy="ask",impact="high",reversible=False),)
        elif not material or not material[-1]['eof'] or self.mode=="still_lookup":
            gaps=(Gap(question="Need the declared local source",strategy="lookup",impact="low",reversible=True),)
        else:gaps=()
        text="".join(part['content'] for part in material)
        proposal=IntakeProposal(objective="Summarize verified source: "+text,criteria=("Report follows given source",),
            constraints=("Only supplied materials",),gaps=gaps)
        return AIMessage(content=proposal.model_dump_json(),response_metadata={"apcore_offline":True})


def lookup_setup(setup,monkeypatch,*,text="Actual local rule: retention is 90 days",mode="normal",max_calls=6):
    store,local,task,_,_,root,_,_=setup
    root.joinpath('notes.txt').write_text(text,encoding='utf-8')
    root.joinpath('secret.txt').write_text('DO NOT DISCLOSE',encoding='utf-8')
    models=new_grant(['model.m27']);reads=new_grant(['tool.read_file_chunk.*'])
    request=CreateIntakeSessionRequest(client_request_id='lookup-session',request_text='Read the disclosed notes and define a report task',
        project_id=task.project_id,lookup_policy={'paths':['notes.txt'],'preauth_id':reads.id,'max_model_calls':max_calls})
    session=local.create_intake_session(request)
    ticket=local.create_intake_attempt(session.session_id,CreateIntakeAttemptRequest(client_request_id='initial',expected_version=session.version,
        preauth_id=models.id,model_key='m27',proposal_recovery='one_correction'))
    model=LookupModel(mode);monkeypatch.setattr('apcore.models.build_chat_model',lambda _:model)
    return store,local,session,ticket,models,reads,root,model


def drive(state,*,until=None):
    store,local,session,*_=state
    for _ in range(24):
        item=get_lookup(store,session.session_id)
        if item.status!='active' or (until and until(item)):return item
        result=run_supervision_cycle(store,owner='lookup-worker',limit=1)
        assert not result.errors,result
    pytest.fail('lookup did not reach a bounded terminal position')


def start(state):
    store,local,session,ticket,*_=state
    return local.execute_intake_attempt(ticket.attempt_id)


def test_http_worker_actual_lookup_returns_to_original_intake_and_confirmation_keeps_budget(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    with TestClient(app) as http:
        remote=ApcoreClient(base_url='http://testserver',client=http)
        assert remote.get_intake_lookup(session.session_id).status=='configured'
        assert not model.seen and preauth.get(reads.id).calls_used==0
        remote.execute_intake_attempt(ticket.attempt_id)
        final=drive(state)
        assert final.status=='closed',final
        assert remote.get_intake_lookup(session.session_id)==final
        attempts=list_attempts(store,session.session_id)
        assert len(attempts)==2 and all(a.status=='recorded' for a in attempts)
        draft=store.get_draft(attempts[0].draft_id)
        assert '90 days' in draft.result.proposal.objective and 'DO NOT DISCLOSE' not in json.dumps(model.seen)
        assert len(model.seen)==2 and preauth.get(models.id).calls_used==2 and preauth.get(reads.id).calls_used==1
        assert not store.list_runs(setup[2].task_id).items
        with pytest.raises(NotFound):store.get_task(session.reserved_task_id)
        read,=_all_reads(store,final)
        assert read.status=='recorded' and read.chunk.eof and read.receipt_digest
        budget.record(session.reserved_task_id,cost_cny=0.4,input_tokens=10)
        task=store.confirm_draft(draft.draft_id,'Source report','confirm',project_id=session.project_id)
        assert task.task_id==session.reserved_task_id and budget.snapshot(task.task_id)['spent']['cost_cny']==0.4
        assert store.get_revision(task.current_revision_id).source_refs==draft.sources
        assert http.get('/openapi.json').json()['paths']['/v3/intake-sessions/{session_id}/lookup']['get']['operationId']=='getIntakeLookup'


def test_two_ranges_return_to_three_original_attempts_without_resetting_identity(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch,text='x'*8500+'Final bounded requirement')
    store,local,session,ticket,models,reads,root,model=state
    start(state);final=drive(state)
    assert final.status=='closed' and len(final.round_ids)==2 and len(model.seen)==3
    actual=_all_reads(store,final)
    assert [r.chunk.start_char for r in actual]==[0,8000]
    assert actual[0].chunk.digest==actual[1].chunk.digest
    assert preauth.get(models.id).calls_used==3 and preauth.get(reads.id).calls_used==2
    assert get_session(store,session.session_id).reserved_task_id==session.reserved_task_id


@pytest.mark.parametrize('mode,max_calls,reason,read_calls',[('still_lookup',6,'intake_lookup_no_progress',1),('normal',1,'intake_lookup_model_call_limit',0)])
def test_no_progress_and_model_limit_do_not_keep_reading_or_calling(setup,monkeypatch,mode,max_calls,reason,read_calls):
    state=lookup_setup(setup,monkeypatch,mode=mode,max_calls=max_calls)
    store,local,session,ticket,models,reads,root,model=state
    start(state);final=drive(state)
    assert final.status=='needs_decision' and final.reason_code==reason,final
    before=len(model.seen)
    for _ in range(2):run_supervision_cycle(store,owner='later',limit=1)
    assert len(model.seen)==before and preauth.get(reads.id).calls_used==read_calls
    with pytest.raises(ServiceError):local.resume_intake_lookup(session.session_id,ResumeIntakeLookupRequest(client_request_id='no-reset',expected_version=final.version,decision_ref='not a quota increase'))


def test_human_question_is_not_answered_by_lookup_and_explicit_answer_keeps_original_question(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch,mode='ask')
    store,local,session,ticket,models,reads,root,model=state
    start(state);waiting=drive(state)
    assert waiting.reason_code=='intake_lookup_human_input_required' and not waiting.round_ids and len(model.seen)==1
    with pytest.raises(ServiceError):local.resume_intake_lookup(session.session_id,ResumeIntakeLookupRequest(client_request_id='no-answer',expected_version=waiting.version,decision_ref='cannot replace answer'))
    owner=get_session(store,session.session_id)
    next_ticket=local.create_intake_attempt(session.session_id,CreateIntakeAttemptRequest(client_request_id='human-answer',expected_version=owner.version,
        model_key='m27',preauth_id=models.id,proposal_recovery='one_correction',answers=(GapAnswer(gap_index=0,answer='Only promise reporting supplied evidence'),)))
    resumed=local.resume_intake_lookup(session.session_id,ResumeIntakeLookupRequest(client_request_id='answered',expected_version=waiting.version,decision_ref='Original question answered'))
    final=drive(state)
    assert final.status=='closed' and final.current_attempt_id!=ticket.attempt_id
    attempt=get_attempt(store,next_ticket.attempt_id)
    assert attempt.clarifications[0].question=='Which business promise is approved?'
    assert attempt.clarifications[0].answer in json.dumps(model.seen)
    assert len(model.seen)==3 and preauth.get(reads.id).calls_used==1


def test_stop_recorded_attempt_stops_background_lookup_but_keeps_original_draft(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    original=start(state)
    assert original.status=='recorded'
    assert local.stop_intake_attempt(ticket.attempt_id)==original
    assert get_lookup(store,session.session_id).status=='stopped'
    for _ in range(2):run_supervision_cycle(store,owner='after-stop',limit=1)
    assert local.execute_intake_attempt(ticket.attempt_id)==original
    assert len(model.seen)==1 and preauth.get(reads.id).calls_used==0


def test_changed_lookup_source_cannot_be_confirmed_as_current_task_fact(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    start(state);final=drive(state)
    attempt=get_attempt(store,final.current_attempt_id)
    root.joinpath('notes.txt').write_text('Changed external business rule',encoding='utf-8')
    with pytest.raises(Conflict,match='source_changed'):
        store.confirm_draft(attempt.draft_id,'Report','confirm-stale',project_id=session.project_id)
    with pytest.raises(NotFound):store.get_task(session.reserved_task_id)
    assert get_attempt(store,attempt.attempt_id)==attempt and len(model.seen)==2


def test_expired_read_grant_can_be_replaced_explicitly_without_reinterpreting_or_new_read_identity(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    start(state);active=drive(state,until=lambda s:bool(s.round_ids))
    pending,=_all_reads(store,active);preauth.revoke(reads.id)
    waiting=drive(state)
    assert waiting.reason_code=='intake_lookup_authorization_unavailable' and len(model.seen)==1
    assert _all_reads(store,waiting)[0].status=='pending'
    fresh=new_grant(['tool.read_file_chunk.*'])
    request=ResumeIntakeLookupRequest(client_request_id='new-read-grant',expected_version=waiting.version,decision_ref='Read authority renewed',read_grant_ref=fresh.id)
    with TestClient(app) as http:
        remote=ApcoreClient(base_url='http://testserver',client=http)
        resumed=remote.resume_intake_lookup(session.session_id,request)
        assert remote.resume_intake_lookup(session.session_id,request)==resumed
        assert http.post(f'/v3/intake-sessions/{session.session_id}/lookup/resume',json={**request.model_dump(mode='json'),'actor':'forged'}).status_code==422
    final=drive(state)
    assert final.status=='closed' and _all_reads(store,final)[0].read_id==pending.read_id
    assert final.policy.preauth_id==reads.id and final.read_grant()==fresh.id
    assert preauth.get(reads.id).calls_used==0 and preauth.get(fresh.id).calls_used==1 and len(model.seen)==2


def test_unknown_native_read_is_not_retried_or_unlocked_by_new_grant(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    start(state);drive(state,until=lambda s:bool(s.round_ids))
    calls=[]
    class UnknownRead:
        def invoke(self,args):calls.append(args);raise RuntimeError('Synthetic lost read result')
    monkeypatch.setattr('apcore.tools.read_file_chunk',UnknownRead())
    waiting=drive(state)
    assert waiting.reason_code=='intake_lookup_read_unresolved'
    for _ in range(2):run_supervision_cycle(store,owner='unknown-repeat',limit=1)
    assert len(calls)==1 and len(model.seen)==1
    with pytest.raises(ServiceError):local.resume_intake_lookup(session.session_id,ResumeIntakeLookupRequest(client_request_id='no-retry',expected_version=waiting.version,decision_ref='New grant is not a result'))


def test_fresh_process_admits_saved_native_receipt_without_reread_or_model(setup,monkeypatch):
    from apcore.tasks import intake_lookup
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    start(state);active=drive(state,until=lambda s:bool(s.round_ids))
    class Crash(BaseException):pass
    original=intake_lookup._admit_read
    def crash(*args,**kwargs):raise Crash('Synthetic process exit after native receipt')
    monkeypatch.setattr(intake_lookup,'_admit_read',crash)
    with pytest.raises(Crash):advance_lookup(store,active.lookup_id)
    monkeypatch.setattr(intake_lookup,'_admit_read',original)
    assert _all_reads(store,active)[0].status=='claimed'
    code="""
import sys,socket
from apcore.tasks.store import TaskStore
from apcore.tasks.intake_lookup import advance_lookup,_all_reads
def denied(*args,**kwargs):raise AssertionError('No network/model in receipt admission')
socket.socket=denied
state=advance_lookup(TaskStore(),sys.argv[1]);assert _all_reads(TaskStore(),state)[0].status=='recorded'
"""
    completed=subprocess.run([sys.executable,'-c',code,active.lookup_id],capture_output=True,text=True,timeout=90,env=dict(os.environ))
    assert completed.returncode==0,completed.stderr
    assert len(model.seen)==1 and preauth.get(reads.id).calls_used==1
    final=drive(state)
    assert final.status=='closed' and len(model.seen)==2 and preauth.get(reads.id).calls_used==1


def test_next_attempt_and_round_reference_roll_back_atomically_after_crash(setup,monkeypatch):
    from apcore.tasks import intake_lookup
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    start(state);active=drive(state,until=lambda s:bool(s.round_ids))
    advance_lookup(store,active.lookup_id)
    active=get_lookup(store,session.session_id)
    before=get_session(store,session.session_id)
    class Crash(BaseException):pass
    original=intake_lookup._update
    def crash(store,conn,item,**changes):
        if changes.get('reason_code')=='interpretation_configured':raise Crash('Synthetic atomic publication crash')
        return original(store,conn,item,**changes)
    monkeypatch.setattr(intake_lookup,'_update',crash)
    with pytest.raises(Crash):advance_lookup(store,active.lookup_id)
    assert len(list_attempts(store,session.session_id))==1 and get_session(store,session.session_id)==before
    monkeypatch.setattr(intake_lookup,'_update',original)
    final=drive(state)
    assert final.status=='closed' and len(list_attempts(store,session.session_id))==2
    assert len(model.seen)==2 and preauth.get(reads.id).calls_used==1


def test_invalid_policy_and_server_fields_cannot_expand_disclosure(setup,monkeypatch):
    store,local,task,_,_,root,_,_=setup
    grant=new_grant()
    with TestClient(app) as http:
        for policy in [dict(paths=['../secret.txt'],preauth_id=grant.id),dict(paths=['sales.csv'],preauth_id=grant.id),
                       dict(paths=['notes.txt'],preauth_id=grant.id,max_rounds=True),dict(paths=['notes.txt'],preauth_id=grant.id,max_model_calls=7)]:
            response=http.post('/v3/intake-sessions',json=dict(client_request_id='bad',request_text='Read',project_id=task.project_id,lookup_policy=policy))
            assert response.status_code==422,response.text
        response=http.post('/v3/intake-sessions',json=dict(client_request_id='forged',request_text='Read',project_id=task.project_id,lookup_id='forged'))
        assert response.status_code==422
    assert preauth.get(grant.id).calls_used==0
