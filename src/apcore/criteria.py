"""Pure verification contracts shared by requirements and artifact checking."""
from decimal import Decimal
from pathlib import PurePosixPath, PureWindowsPath
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from .records import Record
from .sales_contracts import SalesPolicy
from .code_check_contracts import IsolatedProjectCheck


class TextContains(Record):
    """Deterministic substring check only; presence does not establish factual correctness."""
    id: str = Field(min_length=1)
    kind: Literal["text_contains"] = "text_contains"
    text: str = Field(min_length=1)


class CsvRows(Record):
    """Deterministic CSV row count check; does not verify business totals or semantic correctness."""
    id: str = Field(min_length=1)
    kind: Literal["csv_rows"] = "csv_rows"
    expected: int = Field(ge=0, strict=True)


class CsvSum(Record):
    """Deterministic finite decimal column total check against an explicit expected value; no inferred currency policy."""
    id: str = Field(min_length=1)
    kind: Literal["csv_sum"] = "csv_sum"
    column: str = Field(min_length=1)
    expected: Decimal

    @field_validator("expected")
    @classmethod
    def finite(cls, value):
        if not value.is_finite():
            raise ValueError("finite amount required")
        return value


class IndependentReview(Record):
    """Placeholder for required independent review with no available review evidence. Produces unknown; not the built-in model review job."""
    id: str = Field(min_length=1)
    kind: Literal["independent_review"] = "independent_review"
    reason: str = Field(min_length=1, pattern=r".*\S.*")


class SemanticReview(Record):
    """Built-in independent-role model ReviewJob for artifact claims against provided sources.

    Select this method when supplied-material semantic checks can be expressed as rubric items:
    state consistency, source citation, and fact versus recommendation separation. Source IDs must
    be actual task SourceRefs. The job reads the saved artifact and sources, returns per-item
    evidence, and still requires separate model authorization and budget before execution.
    Defining this method grants no execution permission or verification success. It never proves
    external source authenticity or whether recommendations were implemented. If the task needs
    capabilities beyond this scope, preserve the gap instead of inventing a method.
    """
    id: str = Field(min_length=1)
    kind: Literal["semantic_review"] = "semantic_review"
    rubric: tuple[str, ...] = Field(min_length=1, max_length=20)
    source_ids: tuple[str, ...] = Field(default=(), max_length=20)
    scope: Literal["provided_materials"] = "provided_materials"

    @field_validator("rubric", "source_ids")
    @classmethod
    def valid_items(cls, values, info):
        maximum = 2000 if info.field_name == "rubric" else 200
        if len(values) != len(set(values)) or any(not item.strip() or len(item) > maximum for item in values):
            raise ValueError("review items must be unique, nonblank and bounded")
        return values


class CsvSalesSummary(Record):
    """Built-in independent sales summary recomputation against a fixed source digest and explicit business policy; cannot infer missing currency or deduplication decisions."""
    id: str = Field(min_length=1)
    kind: Literal["csv_sales_summary"] = "csv_sales_summary"
    source_path: str = Field(min_length=1)
    expected_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    policy: SalesPolicy

    @field_validator("source_path")
    @classmethod
    def relative_source(cls,value):
        path=PurePosixPath(value.replace("\\","/"))
        if not value.strip() or not path.parts or path.is_absolute() or PureWindowsPath(value).drive or ".." in path.parts or any(":" in p for p in path.parts):
            raise ValueError("sales source must be a relative project file")
        return path.as_posix()


def criterion_inputs(criterion):
    """Explicit revision-bound read dependencies, not arbitrary model references."""
    if isinstance(criterion, IsolatedProjectCheck):
        return tuple((item.path, item.expected_digest) for item in (*criterion.support_files,*criterion.preserved_files)) + (((criterion.regression_test_path, None),) if criterion.regression_test_path else ())
    return ((criterion.source_path,criterion.expected_digest),) if isinstance(criterion,CsvSalesSummary) else ()


Criterion = Annotated[TextContains | CsvRows | CsvSum | CsvSalesSummary | IndependentReview | SemanticReview | IsolatedProjectCheck, Field(discriminator="kind")]


class ArtifactRequirement(Record):
    path: str = Field(min_length=1)
    criterion: Criterion

    @model_validator(mode="after")
    def code_scope(self):
        if isinstance(self.criterion,IsolatedProjectCheck):
            if self.path in {item.path for item in self.criterion.preserved_files}:
                raise ValueError("modifiable target cannot also be preserved")
            if self.criterion.allowed_write_paths and self.path not in self.criterion.allowed_write_paths:
                raise ValueError("code target is outside its declared write scope")
        return self

    @field_validator("path")
    @classmethod
    def relative_artifact(cls, value):
        path = PurePosixPath(value.replace("\\", "/"))
        if (not value.strip() or not path.parts or path.is_absolute() or PureWindowsPath(value).drive
                or ".." in path.parts or any(":" in part for part in path.parts)):
            raise ValueError("verification target must be a relative project file path")
        return path.as_posix()
