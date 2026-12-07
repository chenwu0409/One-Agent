"""Policy, accounting and ownership negative cases found by source review."""
from m2_test_support import deny_real_network
import pytest
from apcore import preauth,sandbox
from apcore.service import ServiceError
from apcore.tasks.api_models import CreateIntakeAttemptRequest
from apcore.tasks.intake_lookup import _all_reads,get_lookup
from apcore.tasks.intake_sessions import get_session,get_attempt
from apcore.tasks.store import Conflict
from test_intake_lookup import setup,lookup_setup,start,drive


def test_global_tool_denial_prevents_lookup_dispatch(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    start(state);drive(state,until=lambda s:bool(s.round_ids))
    monkeypatch.setattr(sandbox,'classify',lambda *args,**kwargs:sandbox.Decision(action=sandbox.DENY,reason='Synthetic denial'))
    final=drive(state)
    assert final.status=='needs_decision' and final.reason_code=='intake_lookup_tool_denied',final
    assert len(model.seen)==1 and preauth.get(reads.id).calls_used==0
    assert _all_reads(store,final)[0].status=='pending'


def test_released_reservation_race_cannot_be_published_as_recorded_lookup(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    start(state);drive(state,until=lambda s:bool(s.round_ids))
    original=preauth.settle
    def released_before_settlement(identity,*,outcome,**kwargs):
        if outcome=='succeeded':original(identity,outcome=preauth.OUTCOME_REFUSED,note='Synthetic race before source publication')
        return original(identity,outcome=outcome,**kwargs)
    monkeypatch.setattr(preauth,'settle',released_before_settlement)
    final=drive(state)
    assert final.status=='needs_decision',final
    assert _all_reads(store,final)[0].status!='recorded'
    assert len(model.seen)==1


def test_missing_original_lookup_ledger_cannot_confirm_source_fact(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    start(state);final=drive(state)
    attempt=get_attempt(store,final.current_attempt_id)
    original=preauth.get
    monkeypatch.setattr(preauth,'get',lambda identity,*args,**kwargs:None if identity==reads.id else original(identity,*args,**kwargs))
    with pytest.raises(Conflict,match='reservation_unavailable'):
        store.confirm_draft(attempt.draft_id,'Report','missing-proof',project_id=session.project_id)
    assert len(model.seen)==2


def test_manual_attempt_cannot_take_over_active_lookup_before_its_atomic_return(setup,monkeypatch):
    state=lookup_setup(setup,monkeypatch)
    store,local,session,ticket,models,reads,root,model=state
    start(state);active=drive(state,until=lambda s:bool(s.round_ids))
    owner=get_session(store,session.session_id)
    with pytest.raises(ServiceError,match='lookup_owns_active_intake'):
        local.create_intake_attempt(session.session_id,CreateIntakeAttemptRequest(client_request_id='competing',expected_version=owner.version,
            preauth_id=models.id,model_key='m27',proposal_recovery='one_correction'))
    assert get_session(store,session.session_id)==owner and len(model.seen)==1
