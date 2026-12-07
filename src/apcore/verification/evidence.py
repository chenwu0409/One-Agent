"""Version references for semantic judgment; the reference is not a verdict."""
from typing import Literal
from pydantic import Field
from ..records import Record


class SemanticEvidenceRef(Record):
    job_id: str = Field(min_length=1)
    attempt_id: str = Field(min_length=1)
    input_manifest_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    material_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    scope: Literal["provided_materials"] = "provided_materials"
