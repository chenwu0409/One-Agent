import csv
from decimal import Decimal, DecimalException, Inexact, localcontext
import hashlib
import io
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import Field, model_validator

from ..records import Record
from ..criteria import TextContains, CsvRows, CsvSum, IndependentReview, SemanticReview, CsvSalesSummary, IsolatedProjectCheck, Criterion
from .evidence import SemanticEvidenceRef
from ..code_check_contracts import CodeEvidenceRef


class ArtifactSnapshot(Record):
    artifact_id: str
    path: str
    digest: str
    size_bytes: int = Field(ge=0)


class CheckResult(Record):
    criterion_id: str
    artifact_id: str
    artifact_digest: str
    checker_version: str = "artifact-check-v1"
    verdict: Literal["passed", "failed", "unknown", "stale"]
    detail: str
    input_artifacts: tuple[ArtifactSnapshot, ...] = ()
    semantic_evidence: SemanticEvidenceRef | None = None
    code_evidence: CodeEvidenceRef | None = Field(default=None,exclude_if=lambda value:value is None)

    @model_validator(mode="after")
    def evidence_method(self):
        if self.semantic_evidence is not None and self.checker_version != "semantic-provided-materials-v1":
            raise ValueError("semantic evidence requires its declared checker")
        if self.checker_version == "semantic-provided-materials-v1" and self.verdict in {"passed","failed"} and self.semantic_evidence is None:
            raise ValueError("definite semantic judgment requires bound evidence")
        if self.code_evidence is not None and self.checker_version!="isolated-project-v1":
            raise ValueError("isolated code evidence requires its actual checker")
        if self.checker_version=="isolated-project-v1" and self.verdict in {"passed","failed"} and self.code_evidence is None:
            raise ValueError("definite isolated judgment requires owned code-check evidence")
        return self


def _path(workspace: Path, path: str) -> Path:
    from ..execution.file_access import check_project_path
    root = workspace.resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root):
        raise ValueError("artifact outside workspace")
    return check_project_path(target)


def capture(workspace: Path, path: str) -> ArtifactSnapshot:
    target = _path(workspace, path)
    raw = target.read_bytes()
    return ArtifactSnapshot(artifact_id=uuid4().hex, path=target.relative_to(workspace.resolve()).as_posix(),
                            digest=hashlib.sha256(raw).hexdigest(), size_bytes=len(raw))


def check(workspace: Path, artifact: ArtifactSnapshot, criterion: Criterion) -> CheckResult:
    def result(verdict, detail):
        return CheckResult(criterion_id=criterion.id, artifact_id=artifact.artifact_id,
                           artifact_digest=artifact.digest, verdict=verdict, detail=detail,
                           checker_version="independent-review-unavailable-v1" if isinstance(criterion,IndependentReview) else
                               ("semantic-review-unavailable-v1" if isinstance(criterion,SemanticReview) else
                                ("isolated-check-unavailable-v1" if isinstance(criterion,IsolatedProjectCheck) else "artifact-check-v1")))

    try:
        raw = _path(workspace, artifact.path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != artifact.digest:
            return result("stale", "artifact bytes changed since registration")
        if isinstance(criterion, IndependentReview):
            return result("unknown", "independent review required: "+criterion.reason)
        if isinstance(criterion, SemanticReview):
            return result("unknown", "semantic review requires separate version-bound job evidence")
        if isinstance(criterion, IsolatedProjectCheck):
            return result("unknown", "isolated code check requires separately authorized version-bound job evidence")
        if isinstance(criterion,CsvSalesSummary):
            from .sales_summary import verify_sales_report
            verdict,detail,inputs=verify_sales_report(workspace,raw,criterion)
            return CheckResult(criterion_id=criterion.id,artifact_id=artifact.artifact_id,
                artifact_digest=artifact.digest,checker_version="sales-summary-cents-v1",
                verdict=verdict,detail=detail,input_artifacts=inputs)
        text = raw.decode("utf-8-sig")
        if isinstance(criterion, TextContains):
            return result("passed" if criterion.text in text else "failed", "literal text check")
        reader = csv.DictReader(io.StringIO(text), strict=True)
        fields = reader.fieldnames
        if not fields or len(set(fields)) != len(fields) or any(not field for field in fields):
            return result("unknown", "CSV requires unique nonempty column names")
        rows = list(reader)
        if any(None in row or any(value is None for value in row.values()) for row in rows):
            return result("unknown", "CSV row does not match header")
        if isinstance(criterion, CsvRows):
            return result("passed" if len(rows) == criterion.expected else "failed", f"rows={len(rows)}")
        if criterion.column not in fields:
            return result("unknown", "required amount column is missing")
        amounts = [Decimal(row[criterion.column]) for row in rows]
        if any(not amount.is_finite() for amount in amounts):
            return result("unknown", "amount must be finite")
        # Never declare an exact business total after silent Decimal rounding.
        with localcontext() as context:
            context.traps[Inexact] = True
            total = sum(amounts, Decimal(0))
        return result("passed" if total == criterion.expected else "failed", f"sum={total}")
    except (OSError, ValueError, UnicodeError, csv.Error, DecimalException):
        return result("unknown", "artifact could not be read or checked")
