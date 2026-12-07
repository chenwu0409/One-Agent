"""Only never-prepared Intake calls can receive a new explicit model grant."""
from m2_test_support import deny_real_network
import pytest
from apcore import preauth
from apcore.service import ServiceError
from starlette.testclient import TestClient
from apcore.api import app
from apcore.sdk.client import ApcoreClient
from apcore.tasks.intake_lookup import get_lookup,ResumeIntakeLookupRequest,_all_reads
from apcore.tasks.intake_sessions import get_attempt,get_session
from apcore.tasks.worker import run_supervision_cycle
from test_intake_lookup import setup,lookup_setup,start,drive
from test_continuation_resume import new_grant


@pytest.mark.parametrize('after_lookup',[False,True])
def test_expired_model_grant_keeps_original_pending_attempt_until_explicit_rebind(setup,monkeypatch,after_lookup):
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    if after_lookup:
        start(state)
        active=drive(state,until=lambda s:s.current_attempt_id!=ticket.attempt_id)
        target=get_attempt(store,active.current_attempt_id)
        assert target.status=='pending' and len(model.seen)==1
    else:target=get_attempt(store,ticket.attempt_id)
    owner=get_session(store,session.session_id)
    preauth.revoke(models.id)
    local.execute_intake_attempt(target.attempt_id)
    preserved=get_attempt(store,target.attempt_id)
    assert preserved.status=='pending' and not preserved.dispatch_claimed
    waiting=get_lookup(store,session.session_id)
    assert waiting.status=='needs_decision' and waiting.reason_code=='intake_lookup_model_authorization_unavailable'
    assert get_session(store,session.session_id)==owner
    fresh=new_grant(['model.m27'])
    request=ResumeIntakeLookupRequest(client_request_id='renew-model',expected_version=waiting.version,
        decision_ref='Explicit renewal before original model dispatch',model_grant_ref=fresh.id)
    with TestClient(app) as http:
        remote=ApcoreClient(base_url='http://testserver',client=http)
        resumed=remote.resume_intake_lookup(session.session_id,request)
        assert http.get('/openapi.json').json()['paths']['/v3/intake-sessions/{session_id}/lookup/resume']['post']['operationId']=='resumeIntakeLookup'
    rebound=get_attempt(store,target.attempt_id)
    assert rebound.preauth_id==fresh.id and rebound.attempt_id==target.attempt_id
    assert rebound.sources==target.sources and rebound.source_session_version==target.source_session_version
    assert rebound.authorization_decision_ids==(resumed.resume_decisions[-1].decision_id,)
    assert local.resume_intake_lookup(session.session_id,request)==resumed
    final=drive(state)
    assert final.status=='closed' and len(model.seen)==2
    assert preauth.get(models.id).calls_used==(1 if after_lookup else 0)
    assert preauth.get(fresh.id).calls_used==(1 if after_lookup else 2) and preauth.get(reads.id).calls_used==1


def test_wrong_model_scope_and_missing_explicit_model_grant_do_not_change_pending_attempt(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    preauth.revoke(models.id);start(state)
    waiting=get_lookup(store,session.session_id);before=get_attempt(store,ticket.attempt_id)
    for key,grant in [('missing',None),('wrong',reads.id)]:
        with pytest.raises(ServiceError):local.resume_intake_lookup(session.session_id,ResumeIntakeLookupRequest(client_request_id=key,
            expected_version=waiting.version,decision_ref='Must not replace model authority with file authority',model_grant_ref=grant))
        assert get_attempt(store,ticket.attempt_id)==before and get_lookup(store,session.session_id)==waiting
    assert not model.seen


def test_parent_and_pending_attempt_model_rebind_roll_back_together(setup,monkeypatch):
    from apcore.tasks import intake_lookup
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    preauth.revoke(models.id);start(state)
    waiting=get_lookup(store,session.session_id);before=get_attempt(store,ticket.attempt_id)
    fresh=new_grant(['model.m27'])
    request=ResumeIntakeLookupRequest(client_request_id='atomic-renewal',expected_version=waiting.version,decision_ref='Explicit model renewal',model_grant_ref=fresh.id)
    original=intake_lookup._update
    def crash(*args,**kwargs):raise OSError('Synthetic failure after child rebind before parent publication')
    monkeypatch.setattr(intake_lookup,'_update',crash)
    with pytest.raises(ServiceError):local.resume_intake_lookup(session.session_id,request)
    assert get_attempt(store,ticket.attempt_id)==before and get_lookup(store,session.session_id)==waiting
    assert not model.seen and preauth.get(fresh.id).calls_used==0
    monkeypatch.setattr(intake_lookup,'_update',original)
    local.resume_intake_lookup(session.session_id,request)
    final=drive(state)
    assert final.status=='closed' and len(model.seen)==2 and preauth.get(fresh.id).calls_used==2


def test_claimed_unknown_interpretation_cannot_rebind_to_a_fresh_model_grant(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    calls=[]
    def unknown(messages,**kwargs):calls.append(messages);raise RuntimeError('Synthetic unknown model outcome')
    monkeypatch.setattr(model,'invoke',unknown)
    start(state);waiting=drive(state)
    original=get_attempt(store,ticket.attempt_id)
    assert original.dispatch_claimed and original.status=='unknown' and len(calls)==1
    fresh=new_grant(['model.m27'])
    with pytest.raises(ServiceError):local.resume_intake_lookup(session.session_id,ResumeIntakeLookupRequest(client_request_id='cannot-retry-unknown',
        expected_version=waiting.version,decision_ref='A new grant is not a known provider outcome',model_grant_ref=fresh.id))
    assert get_attempt(store,ticket.attempt_id)==original and len(calls)==1 and preauth.get(fresh.id).calls_used==0
