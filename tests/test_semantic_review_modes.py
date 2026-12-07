import pytest

from apcore.fake import ScriptedChatModel
from apcore.verification.automatic import verify_predefined_delivery
from apcore.verification.delivery import get_delivery
from apcore.verification.review_jobs import create_review_job,run_review_job,get_review_job
from apcore.verification.semantic_models import ReviewJob
from apcore.tasks.store import Conflict
from test_semantic_review_input import material
from test_semantic_review_jobs import configured,response,grant


def test_explicit_real_review_after_dry_has_independent_job_and_preserves_old_delivery(material):
    store,request,dry_ticket,_=configured(material,dry=True)
    dry=run_review_job(store,dry_ticket.job_id)
    assert dry.verdict=="unknown"
    original=verify_predefined_delivery(store,dry.run_id)
    real_request=request.model_copy(update={"client_request_id":"real-mode","dry":False})
    real_ticket=create_review_job(store,dry.run_id,real_request)
    assert real_ticket.job_id!=dry_ticket.job_id
    pending=verify_predefined_delivery(store,dry.run_id)
    assert pending.verdict=="unknown" and not pending.review_job_ids
    real=run_review_job(store,real_ticket.job_id,model_factory=lambda _:ScriptedChatModel(script=[response()]))
    actual=verify_predefined_delivery(store,real.run_id)
    assert actual.verdict=="passed" and actual.review_job_ids==(real.job_id,)
    assert get_review_job(store,dry.job_id)==dry
    assert get_delivery(store,original.delivery_id).checks[0].verdict=="unknown"
    assert create_review_job(store,real.run_id,real_request.model_copy(update={"client_request_id":"fresh-real-id"}))==real_ticket


def test_real_failure_cannot_be_replaced_by_later_rehearsal_or_new_real_id(material):
    store,request,ticket,_=configured(material)
    failed=run_review_job(store,ticket.job_id,model_factory=lambda _:ScriptedChatModel(script=[response(verdict="failed")]))
    first=verify_predefined_delivery(store,ticket.run_id)
    assert first.verdict=="failed"
    dry_ticket=create_review_job(store,ticket.run_id,request.model_copy(update={"client_request_id":"rehearsal","dry":True}))
    dry=run_review_job(store,dry_ticket.job_id)
    assert dry.verdict=="unknown"
    assert verify_predefined_delivery(store,ticket.run_id)==first
    assert create_review_job(store,ticket.run_id,request.model_copy(update={"client_request_id":"new-real"}))==ticket
    with pytest.raises(Conflict):
        create_review_job(store,ticket.run_id,request.model_copy(update={"client_request_id":"different-grant","preauth_id":grant().id}))
    assert get_review_job(store,ticket.job_id)==failed


def test_injected_dry_definite_response_remains_recorded_but_never_becomes_evidence(material):
    store,_,ticket,_=configured(material,dry=True)
    model=ScriptedChatModel(script=[response()])
    actual=run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    assert actual.status=="unknown" and actual.result is None and actual.verdict is None
    assert actual.attempts[-1].dispatch_state=="response_received" and actual.attempts[-1].response_text
    assert model.cursor==1 and verify_predefined_delivery(store,ticket.run_id).verdict=="unknown"


def test_dry_record_cannot_hold_an_otherwise_valid_definite_judgment(material):
    store,_,ticket,_=configured(material)
    valid=run_review_job(store,ticket.job_id,model_factory=lambda _:ScriptedChatModel(script=[response()]))
    assert valid.status=="reviewed" and valid.verdict=="passed"
    with pytest.raises(ValueError,match="offline rehearsal"):
        ReviewJob.model_validate({**valid.model_dump(),"dry":True})
