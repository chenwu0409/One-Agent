"""Pure semantic-review contracts: valid citations establish provenance, not truth."""
import hashlib
import json
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from ..criteria import SemanticReview
from ..records import Record
from ..tasks.models import Assumption, SourceRef
from .artifacts import ArtifactSnapshot


class ReviewInput(Record):
    task_id: str = Field(min_length=1)
    revision_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    request_text: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    constraints: tuple[str, ...]
    non_goals: tuple[str, ...]
    assumptions: tuple[Assumption, ...]
    requirement_text: str = Field(min_length=1)
    method: SemanticReview
    artifact: ArtifactSnapshot
    artifact_text: str
    sources: tuple[SourceRef, ...]

    @model_validator(mode="after")
    def complete_input(self):
        raw = self.artifact_text.encode("utf-8")
        if len(raw) > 65536 or len(raw) != self.artifact.size_bytes:
            raise ValueError("semantic review requires the complete bounded artifact")
        if hashlib.sha256(raw).hexdigest() != self.artifact.digest:
            raise ValueError("semantic review text differs from the artifact version")
        ids = [source.source_id for source in self.sources]
        if len(ids) != len(set(ids)) or set(ids) != set(self.method.source_ids):
            raise ValueError("semantic review requires exactly the declared source excerpts")
        if len(self.canonical_bytes()) > 262144:
            raise ValueError("semantic review input exceeds its complete-input limit")
        return self

    def canonical_bytes(self) -> bytes:
        return json.dumps(self.model_dump(mode="json"), ensure_ascii=False, sort_keys=True).encode("utf-8")

    def manifest_digest(self) -> str:
        return self._digest(include_run=True)

    def material_digest(self) -> str:
        return self._digest(include_run=False)

    def _digest(self, *, include_run: bool) -> str:
        data = self.model_dump(mode="json")
        # Capture IDs change on every read; only material evidence defines the
        # input version, or a new capture could bypass same-input admission.
        data["artifact"].pop("artifact_id")
        data["sources"] = sorted(data["sources"], key=lambda source: source["source_id"])
        if not include_run:
            data.pop("run_id")
        raw = json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


class ReviewCitation(Record):
    document_id: str = Field(min_length=1)
    quote: str = Field(min_length=1, max_length=1000, pattern=r".*\S.*")


class ReviewItem(Record):
    rubric_id: str = Field(min_length=1)
    verdict: Literal["passed", "failed", "unknown"]
    reason: str = Field(min_length=1, max_length=4000, pattern=r".*\S.*")
    citations: tuple[ReviewCitation, ...] = Field(default=(), max_length=20)
    uncertainties: tuple[str, ...] = Field(default=(), max_length=20, description=(
        "在既定provided_materials范围内，本判据仍未解决的事实缺口、矛盾或判断疑问；passed时必须为空数组。"
        "未联网核实来源、尚未实施建议等既定范围以外事项不要求重复列入；范围边界由服务器scope保存。"))

    @field_validator("uncertainties")
    @classmethod
    def explicit_uncertainty(cls, values):
        if any(not value.strip() or len(value) > 2000 for value in values):
            raise ValueError("uncertainties must be explicit and bounded")
        return values


class ReviewProposal(Record):
    items: tuple[ReviewItem, ...] = Field(min_length=1, max_length=20)


def validate_review(proposal: ReviewProposal, inputs: ReviewInput) -> Literal["passed", "failed", "unknown"]:
    """Validate full rubric coverage and exact provenance, then aggregate judgments.

    This deliberately cannot establish that a valid model judgment is correct.
    """
    expected = {f"rubric-{n}" for n in range(1, len(inputs.method.rubric) + 1)}
    ids = [item.rubric_id for item in proposal.items]
    if len(ids) != len(set(ids)) or set(ids) != expected:
        raise ValueError("review must cover every rubric exactly once")
    documents = {"artifact": inputs.artifact_text} | {
        "source:" + source.source_id: source.excerpt for source in inputs.sources}
    cited_sources = set()
    for item in proposal.items:
        artifact_cited = False
        for citation in item.citations:
            if citation.document_id not in documents or citation.quote not in documents[citation.document_id]:
                raise ValueError("review cites evidence absent from its exact input")
            artifact_cited |= citation.document_id == "artifact"
            cited_sources.add(citation.document_id)
        if item.verdict != "unknown" and not artifact_cited:
            raise ValueError("a definite review judgment requires actual artifact evidence")
        if item.verdict == "passed" and item.uncertainties:
            raise ValueError("an uncertain review cannot declare the rubric passed")
    verdicts = {item.verdict for item in proposal.items}
    verdict = next(value for value in ("failed", "unknown", "passed") if value in verdicts)
    if verdict == "passed" and any("source:" + key not in cited_sources for key in inputs.method.source_ids):
        raise ValueError("a passed review cannot ignore its declared source material")
    return verdict


class ReviewPolicy(Record):
    max_attempts: int = Field(default=2, ge=1, le=5, strict=True)


class ReviewTicket(Record):
    job_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    revision_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    criterion_id: str = Field(min_length=1)


class ReviewAttempt(Record):
    attempt_id: str = Field(min_length=1)
    sequence: int = Field(gt=0, strict=True)
    preauth_id: str = Field(min_length=1)
    dispatch_state: Literal["claimed", "not_dispatched", "response_received", "unknown"]
    detail: str = Field(min_length=1)
    started_at: datetime
    finished_at: datetime | None = None
    response_text: str | None = Field(default=None, max_length=65536)
    response_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def actual_phase(self):
        if (self.dispatch_state == "claimed") != (self.finished_at is None):
            raise ValueError("attempt completion time must reflect its recorded dispatch phase")
        if self.dispatch_state != "response_received" and self.response_digest is not None:
            raise ValueError("only an actual response may have a response digest")
        if self.response_text is not None:
            raw = self.response_text.encode("utf-8")
            if (self.dispatch_state != "response_received" or len(raw) > 65536 or
                    hashlib.sha256(raw).hexdigest() != self.response_digest):
                raise ValueError("response text requires its actual bounded bytes and digest")
        return self


class ReviewResumeTicket(Record):
    decision_id: str = Field(min_length=1)
    job_id: str = Field(min_length=1)
    version: int = Field(gt=0, strict=True)
    preauth_id: str = Field(min_length=1)
    created_at: datetime


class ReviewJob(ReviewTicket):
    automation_id: str | None = Field(default=None, min_length=1)
    version: int = Field(gt=0, strict=True)
    inputs: ReviewInput
    input_manifest_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    material_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    workspace: str = Field(min_length=1)
    model_key: str = Field(min_length=1)
    preauth_id: str = Field(min_length=1)
    dry: bool = Field(strict=True)
    policy: ReviewPolicy
    status: Literal["queued", "running", "reviewed", "unknown", "canceled"]
    dispatch_claimed: bool = Field(default=False, strict=True)
    attempts: tuple[ReviewAttempt, ...] = ()
    last_resume_ticket: ReviewResumeTicket | None = None
    result: ReviewProposal | None = None
    verdict: Literal["passed", "failed", "unknown"] | None = None
    detail: str = Field(min_length=1)
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None = None

    @model_validator(mode="after")
    def coherent_job(self):
        if (self.inputs.task_id, self.inputs.revision_id, self.inputs.run_id, self.inputs.method.id) != (
                self.task_id, self.revision_id, self.run_id, self.criterion_id):
            raise ValueError("review job input belongs to different task requirements")
        if self.input_manifest_digest != self.inputs.manifest_digest():
            raise ValueError("review job input manifest differs from saved material")
        if self.material_digest != self.inputs.material_digest():
            raise ValueError("review material digest differs from saved material")
        if [a.sequence for a in self.attempts] != list(range(1,len(self.attempts)+1)):
            raise ValueError("review attempt sequence must be continuous")
        if sum(a.dispatch_state != "not_dispatched" for a in self.attempts) > self.policy.max_attempts:
            raise ValueError("review attempts exceed the original policy")
        if any(a.dispatch_state == "claimed" for a in self.attempts[:-1]):
            raise ValueError("an earlier unresolved claim cannot be retried")
        if self.last_resume_ticket is not None and (self.last_resume_ticket.job_id != self.job_id or
                self.last_resume_ticket.version > self.version):
            raise ValueError("review resume decision belongs to another job version")
        if (self.status in {"queued", "running"}) != (self.finished_at is None):
            raise ValueError("review completion time must reflect job state")
        if self.status == "running" and (not self.dispatch_claimed or not self.attempts or
                self.attempts[-1].dispatch_state != "claimed"):
            raise ValueError("running review requires its durable dispatch claim")
        if self.status == "queued" and (self.dispatch_claimed or
                any(a.dispatch_state in {"claimed", "unknown"} for a in self.attempts)):
            raise ValueError("queued review cannot forget unresolved prior dispatches")
        if self.status == "reviewed":
            if self.dry and self.verdict != "unknown":
                raise ValueError("offline rehearsal cannot claim a definite semantic judgment")
            if (self.result is None or self.verdict is None or not self.dispatch_claimed or not self.attempts or
                    self.attempts[-1].dispatch_state != "response_received" or
                    validate_review(self.result,self.inputs) != self.verdict):
                raise ValueError("reviewed job requires actual complete and version-bound evidence")
            text = self.attempts[-1].response_text
            if text is None or ReviewProposal.model_validate_json(text) != self.result:
                raise ValueError("review result differs from its recorded model response")
        elif self.result is not None or self.verdict is not None:
            raise ValueError("unreviewed job cannot claim a review judgment")
        return self


class CreateReviewJobRequest(Record):
    client_request_id: str = Field(min_length=1,max_length=200,pattern=r".*\S.*")
    expected_revision_id: str = Field(min_length=1)
    criterion_id: str = Field(min_length=1)
    model_key: str = Field(min_length=1,pattern=r".*\S.*")
    preauth_id: str = Field(min_length=1,pattern=r".*\S.*")
    dry: bool = Field(default=False,strict=True)


class ResumeReviewRequest(Record):
    client_request_id: str = Field(min_length=1,max_length=200,pattern=r".*\S.*")
    expected_version: int = Field(gt=0,strict=True)
    preauth_id: str = Field(min_length=1,pattern=r".*\S.*")


class ReviewJobActionRequest(Record):
    """Empty body; running/stopping cannot replace frozen model configuration."""
