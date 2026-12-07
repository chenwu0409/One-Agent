"""Read-only business ambiguity facts; never an approval or a human answer."""
from typing import Literal
from pathlib import PurePosixPath,PureWindowsPath
from pydantic import Field,field_validator
from .records import Record


class BusinessDecision(Record):
    code: Literal["currency_policy_required","duplicate_policy_required"]
    question: str = Field(min_length=1,max_length=1000)
    path: str = Field(min_length=1)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0,le=8*1024*1024,strict=True)
    record_number: int = Field(ge=2,strict=True)

    @field_validator("path")
    @classmethod
    def relative_source(cls,value):
        path=PurePosixPath(value.replace("\\","/"))
        if not value.strip() or not path.parts or path.is_absolute() or PureWindowsPath(value).drive or ".." in path.parts or any(":" in part for part in path.parts):
            raise ValueError("business question requires a relative source file")
        return path.as_posix()


class SalesBusinessDecisionRequired(ValueError):
    def __init__(self,decision: BusinessDecision):
        self.decision=decision
        super().__init__(decision.question)
