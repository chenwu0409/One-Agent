"""Task-scoped, explicit and bounded authority for independent material review."""
from datetime import datetime
from typing import Literal
from pydantic import Field, field_validator, model_validator
from ..records import Record


class ReviewAutomationPolicy(Record):
    max_model_calls: int = Field(default=20, ge=1, le=20, strict=True)
    dispatch_wait_seconds: int = Field(default=300, ge=30, le=86400, strict=True)


class CreateReviewAutomationRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    expected_revision_id: str = Field(min_length=1)
    criterion_ids: tuple[str, ...] = Field(min_length=1, max_length=20)
    model_key: str = Field(min_length=1, pattern=r".*\S.*")
    preauth_id: str = Field(min_length=1, pattern=r".*\S.*")
    dry: bool = Field(default=False, strict=True)
    max_model_calls: int = Field(ge=1, le=20, strict=True)

    @field_validator("criterion_ids")
    @classmethod
    def unique_methods(cls, values):
        if len(set(values)) != len(values) or any(not value.strip() for value in values):
            raise ValueError("review methods must be explicit and unique")
        return tuple(sorted(values))


class ResumeReviewAutomationRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    expected_version: int = Field(gt=0, strict=True)
    preauth_id: str = Field(min_length=1, pattern=r".*\S.*")


class ReviewAutomationActionRequest(Record):
    pass


class AutomationResumeTicket(Record):
    parent_decision_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    decision_id: str = Field(min_length=1)
    preauth_id: str = Field(min_length=1)
    created_at: datetime


class ReviewAutomation(Record):
    continuation_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    automation_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    revision_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    workspace: str = Field(min_length=1)
    criterion_ids: tuple[str, ...] = Field(min_length=1, max_length=20)
    model_key: str = Field(min_length=1)
    preauth_id: str = Field(min_length=1)
    dry: bool = Field(strict=True)
    max_model_calls: int = Field(ge=1, le=20, strict=True)
    dispatch_wait_seconds: int = Field(default=300, ge=30, le=86400, strict=True)
    actor: str = Field(min_length=1)
    version: int = Field(gt=0, strict=True)
    status: Literal["active", "needs_decision", "stopped"]
    reason_code: str = Field(min_length=1)
    owned_job_ids: tuple[str, ...] = ()
    resume_tickets: tuple[AutomationResumeTicket, ...] = ()
    observed_run_id: str | None = None
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def unique_references(self):
        for values in (self.criterion_ids, self.owned_job_ids):
            if len(values) != len(set(values)):
                raise ValueError("automation references must be unique")
        return self

    def effective_grant(self) -> str:
        return self.resume_tickets[-1].preauth_id if self.resume_tickets else self.preauth_id
