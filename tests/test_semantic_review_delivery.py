import hashlib
import json

import pytest

from apcore.criteria import ArtifactRequirement, CsvSum, TextContains
from apcore.fake import ScriptedChatModel
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import Conflict
from apcore.verification.automatic import verify_predefined_delivery,get_automatic_verification
from apcore.verification.delivery import get_delivery,list_deliveries,accept_delivery,create_delivery,DeliverySpec
from apcore.verification.review_jobs import run_review_job
from apcore.verification.review_jobs import resume_review_job,get_review_job
from apcore.verification.semantic_models import ResumeReviewRequest,ReviewProposal
from langchain_core.messages import AIMessage
from test_semantic_review_input import material
from test_semantic_review_jobs import configured,response


def test_new_review_publishes_new_delivery_without_rewriting_original_unknown(material):
    store,_,ticket,_ = configured(material)
    first = verify_predefined_delivery(store,ticket.run_id)
    old = get_delivery(store,first.delivery_id)
    assert first.verdict == old.checks[0].verdict == "unknown"
    assert not first.review_job_ids and first.evidence_basis.startswith("semantic-v1:")
    model = ScriptedChatModel(script=[response()])
    reviewed = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    second = verify_predefined_delivery(store,ticket.run_id)
    actual = get_delivery(store,second.delivery_id)
    assert second.verdict == "passed" and second.delivery_id != old.delivery_id
    assert second.evidence_basis != first.evidence_basis and second.review_job_ids == (ticket.job_id,)
    reference = actual.checks[0].semantic_evidence
    assert reference.job_id == reviewed.job_id and reference.attempt_id == reviewed.attempts[-1].attempt_id
    assert reference.scope == "provided_materials" and "rubric-1" in actual.checks[0].detail
    assert get_delivery(store,old.delivery_id) == old
    assert get_automatic_verification(store,ticket.run_id) == second
    assert verify_predefined_delivery(store,ticket.run_id) == second
    assert len(list_deliveries(store,ticket.run_id)) == 2 and model.cursor == 1
    with pytest.raises(Conflict):
        accept_delivery(store,old.delivery_id,old.manifest_digest,material[3],"owner")
    acceptance = accept_delivery(store,actual.delivery_id,actual.manifest_digest,material[3],"owner")
    assert acceptance.decision == "accepted"
    assert get_delivery(store,old.delivery_id).checks[0].verdict == "unknown"


def test_actual_file_change_invalidates_review_restoration_reuses_exact_evidence(material):
    store,_,ticket,_ = configured(material)
    unknown = verify_predefined_delivery(store,ticket.run_id)
    model = ScriptedChatModel(script=[response()])
    run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    passed = verify_predefined_delivery(store,ticket.run_id)
    delivery = get_delivery(store,passed.delivery_id)
    path = material[3] / "report.txt"
    path.write_text("Total is 9999.",encoding="utf-8")
    with pytest.raises(Conflict):
        accept_delivery(store,delivery.delivery_id,delivery.manifest_digest,material[3],"owner")
    changed = verify_predefined_delivery(store,ticket.run_id)
    assert changed.verdict == "unknown" and changed.evidence_basis not in {unknown.evidence_basis,passed.evidence_basis}
    assert get_automatic_verification(store,ticket.run_id) == changed
    path.write_text("Total is 30.50.",encoding="utf-8")
    restored = verify_predefined_delivery(store,ticket.run_id)
    assert restored == passed and get_automatic_verification(store,ticket.run_id) == passed
    assert len(list_deliveries(store,ticket.run_id)) == 3 and model.cursor == 1


def test_failed_review_uses_actual_wrong_artifact_and_preserves_findings(material):
    root = material[3]
    (root / "report.txt").write_text("Total is 3000.",encoding="utf-8")
    store,_,ticket,_ = configured(material)
    model = ScriptedChatModel(script=[response(quote="3000",verdict="failed")])
    run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    verification = verify_predefined_delivery(store,ticket.run_id)
    actual = get_delivery(store,verification.delivery_id)
    assert verification.verdict == actual.checks[0].verdict == "failed"
    assert "Compare the actual artifact" in actual.checks[0].detail
    with pytest.raises(Conflict):
        accept_delivery(store,actual.delivery_id,actual.manifest_digest,root,"owner")


def test_new_run_reuses_same_material_evidence_and_discloses_original_owner(material):
    store,_,ticket,_ = configured(material)
    model = ScriptedChatModel(script=[response()])
    job = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    another = store.create_run(ticket.task_id,ticket.revision_id,"test")
    store.finish_run(store.claim_run(another.run_id,"test",60),RunStatus.ENDED)
    result = verify_predefined_delivery(store,another.run_id)
    actual = get_delivery(store,result.delivery_id)
    assert result.run_id == another.run_id and result.verdict == "passed"
    assert actual.checks[0].semantic_evidence.job_id == job.job_id
    assert job.run_id != result.run_id and model.cursor == 1


def test_old_deterministic_manifest_omits_empty_semantic_reference(material):
    store,_,_,root,_,_ = material
    method = TextContains(id="criterion-1",text="30.50")
    spec = RevisionSpec(request_text="Read literal",objective="literal",criteria=("Contains amount",),
        required_checks=(ArtifactRequirement(path="report.txt",criterion=method),))
    task = store.create_task("legacy manifest",spec)
    run = store.create_run(task.task_id,task.current_revision_id,"test")
    store.finish_run(store.claim_run(run.run_id,"test",60),RunStatus.ENDED)
    actual = create_delivery(store,run.run_id,root,(DeliverySpec(path="report.txt",criteria=(method,)),))
    old_shape = dict(artifacts=[a.model_dump(mode="json") for a in actual.artifacts],
        specs=[s.model_dump(mode="json") for s in actual.specs],
        checks=[c.model_dump(mode="json",exclude={"semantic_evidence","input_artifacts"}) for c in actual.checks],
        requirements=actual.requirements,check_basis="revision_bound")
    assert hashlib.sha256(json.dumps(old_shape,sort_keys=True).encode()).hexdigest() == actual.manifest_digest


def test_model_approval_never_overrides_a_failed_program_rule(material):
    store,original,_,root,method,spec = material
    (root / "sales.csv").write_text("amount\n30.51\n",encoding="utf-8")
    two = RevisionSpec.model_validate({**spec.model_dump(),"criteria":("Summary agrees with ledger","Exact CSV total"),
        "required_checks":[spec.required_checks[0].model_dump(),ArtifactRequirement(path="sales.csv",
            criterion=CsvSum(id="criterion-2",column="amount",expected="30.50")).model_dump()]})
    task = store.create_task("mixed evidence",two,project_id=original.project_id)
    run = store.create_run(task.task_id,task.current_revision_id,"test")
    store.finish_run(store.claim_run(run.run_id,"test",60),RunStatus.ENDED)
    fixture = (store,task,run,root,method,two)
    _,_,ticket,_ = configured(fixture)
    run_review_job(store,ticket.job_id,model_factory=lambda _:ScriptedChatModel(script=[response()]))
    verification = verify_predefined_delivery(store,run.run_id)
    actual = get_delivery(store,verification.delivery_id)
    assert [check.verdict for check in actual.checks] == ["passed","failed"]
    assert verification.verdict == "failed"


def test_old_delivery_references_its_original_attempt_after_later_success(material):
    store,_,ticket,approval = configured(material)
    uncertain = AIMessage(content=json.dumps({"items":[{"rubric_id":"rubric-1","verdict":"unknown",
        "reason":"Original uncertainty must remain visible", "uncertainties":["needs further review"]}]}))
    model = ScriptedChatModel(script=[uncertain,response()])
    first = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    original = verify_predefined_delivery(store,ticket.run_id)
    old = get_delivery(store,original.delivery_id)
    resume_review_job(store,ticket.job_id,ResumeReviewRequest(client_request_id="clarified-review",
        expected_version=first.version,preauth_id=approval.id))
    run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    latest = verify_predefined_delivery(store,ticket.run_id)
    assert original.verdict == "unknown" and latest.verdict == "passed"
    original_ref = old.checks[0].semantic_evidence
    assert original_ref.attempt_id != get_delivery(store,latest.delivery_id).checks[0].semantic_evidence.attempt_id
    job = get_review_job(store,ticket.job_id)
    actual_attempt = next(item for item in job.attempts if item.attempt_id == original_ref.attempt_id)
    prior = ReviewProposal.model_validate_json(actual_attempt.response_text)
    assert prior.items[0].verdict == "unknown" and "Original uncertainty" in prior.items[0].reason
    assert get_delivery(store,original.delivery_id) == old
