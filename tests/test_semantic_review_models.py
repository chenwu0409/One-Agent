"""Provenance and coverage are necessary evidence, not proof of LLM judgment quality."""
import hashlib
from datetime import datetime, timezone

import pytest

from apcore.criteria import SemanticReview
from apcore.tasks.models import SourceRef
from apcore.verification.artifacts import ArtifactSnapshot
from apcore.verification.semantic_models import ReviewInput, ReviewItem, ReviewCitation, ReviewProposal, validate_review
from apcore.verification.semantic_models import ReviewJob, ReviewPolicy, ReviewAttempt


def inputs(text="Total is 30.50.", **changes):
    raw = text.encode("utf-8")
    return ReviewInput(**(dict(task_id="task", revision_id="revision", run_id="run", request_text="Summarize provided material",
        objective="Accurate summary", constraints=(), non_goals=(), assumptions=(), requirement_text="Match the source",
        method=SemanticReview(id="criterion-1",rubric=("Match the total",),source_ids=("ledger",)),
        artifact=ArtifactSnapshot(artifact_id="artifact-version",path="report.txt",digest=hashlib.sha256(raw).hexdigest(),size_bytes=len(raw)),
        artifact_text=text, sources=(SourceRef(source_id="ledger",location="given excerpt",excerpt="Approved total: 30.50"),)) | changes))


def proposal(verdict="passed", **changes):
    item = ReviewItem(**(dict(rubric_id="rubric-1",verdict=verdict,reason="Compare the actual stated totals",
        citations=(ReviewCitation(document_id="artifact",quote="30.50"),
                   ReviewCitation(document_id="source:ledger",quote="30.50"))) | changes))
    return ReviewProposal(items=(item,))


def test_review_requires_actual_bound_artifact_and_declared_sources():
    actual = inputs()
    assert validate_review(proposal(), actual) == "passed"
    assert actual.manifest_digest() == ReviewInput.model_validate_json(actual.model_dump_json()).manifest_digest()
    recaptured = actual.model_copy(update={"artifact":actual.artifact.model_copy(update={"artifact_id":"another-capture"})})
    assert recaptured.manifest_digest() == actual.manifest_digest()
    with pytest.raises(ValueError):
        ReviewInput.model_validate({**actual.model_dump(),"artifact_text":"The total is 3000"})
    with pytest.raises(ValueError):
        inputs(sources=())
    with pytest.raises(ValueError):
        inputs("x" * 65537)


@pytest.mark.parametrize("changes", [
    {"citations":(ReviewCitation(document_id="artifact",quote="Invented approval"),)},
    {"citations":(ReviewCitation(document_id="source:absent",quote="30.50"),)},
    {"citations":(ReviewCitation(document_id="source:ledger",quote="30.50"),)},
    {"citations":(ReviewCitation(document_id="artifact",quote="30.50"),)},
    {"uncertainties":("source authenticity is not established",)},
    {"rubric_id":"rubric-2"},
])
def test_plausible_json_never_bypasses_evidence_or_coverage(changes):
    with pytest.raises(ValueError):
        validate_review(proposal(**changes), inputs())


def test_missing_and_duplicate_rubric_are_rejected():
    actual = inputs(method=SemanticReview(id="criterion-1",rubric=("Match total", "Explain scope"),source_ids=("ledger",)))
    with pytest.raises(ValueError):
        validate_review(proposal(), actual)
    with pytest.raises(ValueError):
        validate_review(ReviewProposal(items=proposal().items * 2), actual)


def test_failure_and_unknown_are_preserved_even_with_valid_quotes():
    assert validate_review(proposal("failed"), inputs()) == "failed"
    assert validate_review(proposal("unknown",citations=(),uncertainties=("external fact not verified",)), inputs()) == "unknown"


def test_review_method_is_explicit_and_cannot_request_external_fact_verification():
    with pytest.raises(ValueError):
        SemanticReview(id="criterion-1",rubric=("x",),scope="verified_external_facts")
    with pytest.raises(ValueError):
        SemanticReview(id="criterion-1",rubric=(" ",))
    with pytest.raises(ValueError):
        SemanticReview(id="criterion-1",rubric=("x",),source_ids=("same","same"))


def job_data():
    actual = inputs()
    now = datetime.now(timezone.utc)
    return dict(job_id="job", task_id=actual.task_id,revision_id=actual.revision_id,run_id=actual.run_id,
        criterion_id=actual.method.id, version=1,inputs=actual,input_manifest_digest=actual.manifest_digest(),
        material_digest=actual.material_digest(),
        workspace="synthetic workspace",model_key="model",preauth_id="grant",dry=False,policy=ReviewPolicy(),
        status="queued",detail="configured",created_at=now,updated_at=now)


def test_reviewed_job_cannot_claim_judgment_without_recorded_response():
    data = job_data()
    queued = ReviewJob(**data)
    assert ReviewJob.model_validate_json(queued.model_dump_json()) == queued
    text = proposal().model_dump_json()
    now = data["created_at"]
    attempt = ReviewAttempt(attempt_id="attempt",sequence=1,preauth_id="grant",dispatch_state="response_received",
        detail="review_recorded",started_at=now,finished_at=now,response_text=text,
        response_digest=hashlib.sha256(text.encode()).hexdigest())
    reviewed = ReviewJob(**(data | dict(status="reviewed",dispatch_claimed=True,attempts=(attempt,),
        finished_at=now,result=proposal(),verdict="passed")))
    assert reviewed.verdict == "passed"
    with pytest.raises(ValueError):
        ReviewJob.model_validate({**reviewed.model_dump(),"result":proposal("failed").model_dump(),"verdict":"failed"})
    with pytest.raises(ValueError):
        ReviewJob.model_validate({**reviewed.model_dump(),"attempts":[]})
    with pytest.raises(ValueError):
        ReviewJob.model_validate({**reviewed.model_dump(),"input_manifest_digest":"0"*64})


def test_unresolved_claims_and_attempt_limits_cannot_be_reset_to_queued():
    data = job_data()
    now = data["created_at"]
    claim = ReviewAttempt(attempt_id="one",sequence=1,preauth_id="grant",dispatch_state="claimed",
        detail="invocation_pending",started_at=now)
    running = ReviewJob(**(data | dict(status="running",dispatch_claimed=True,attempts=(claim,))))
    with pytest.raises(ValueError):
        ReviewJob.model_validate({**running.model_dump(),"status":"queued","dispatch_claimed":False})
    second = claim.model_copy(update={"attempt_id":"two","sequence":2})
    with pytest.raises(ValueError):
        ReviewJob(**(data | dict(status="running",dispatch_claimed=True,attempts=(claim,second))))
    ended = claim.model_copy(update={"dispatch_state":"response_received","finished_at":now})
    with pytest.raises(ValueError):
        ReviewJob(**(data | dict(status="running",dispatch_claimed=True,
            policy=ReviewPolicy(max_attempts=1),attempts=(ended,second))))
