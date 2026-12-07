"""Task continuation configuration; never a second Run or verification state."""
from datetime import datetime
from pathlib import PurePosixPath

from pydantic import Field, field_validator, model_validator
from typing import Literal

from ..records import Record
from .context_reuse import ContextReuseSelection
from ..verification.check_dispatch import CheckDispatchBinding


def relative_path(value: str) -> str:
    value = value.replace("\\", "/")
    path = PurePosixPath(value)
    if not value or value != value.strip() or path.is_absolute() or any(
            p in {"", ".", ".."} or ":" in p or "\x00" in p for p in value.split("/")):
        raise ValueError("requires an explicit normalized relative file path")
    return path.as_posix()


class ReviewBinding(Record):
    model_key: str = Field(min_length=1,pattern=r".*\S.*")
    preauth_id: str = Field(min_length=1,pattern=r".*\S.*")
    max_model_calls: int = Field(ge=1,le=20,strict=True)


class ContinuationPolicy(Record):
    reuse_sources: tuple[ContextReuseSelection,...] = Field(default=(),max_length=2,exclude_if=lambda value:not value)
    editable_context_paths: tuple[str,...] = Field(default=(),max_length=2,exclude_if=lambda value:not value)
    context_strategy: Literal["fixed","on_demand"] = Field(default="fixed",exclude_if=lambda value:value=="fixed")
    csv_context_criterion_ids: tuple[str,...] = Field(default=(),max_length=2,exclude_if=lambda value:not value)
    code_checks: tuple[CheckDispatchBinding,...] = Field(default=(),max_length=20,exclude_if=lambda value:not value)
    review: ReviewBinding | None = Field(default=None,exclude_if=lambda value:value is None)
    planning_model_key: str = Field(min_length=1, pattern=r".*\S.*")
    planning_grant_ref: str = Field(min_length=1)
    execution_grant_ref: str = Field(min_length=1)
    allowed_capabilities: tuple[str, ...] = Field(min_length=1, max_length=4)
    source_ids: tuple[str, ...]
    read_paths: tuple[str, ...]
    write_paths: tuple[str, ...]
    context_paths: tuple[str, ...] = Field(default=(),max_length=2,exclude_if=lambda value:not value)
    dry: bool = Field(strict=True)
    max_context_rounds: int = Field(default=2, ge=1, le=2, strict=True)
    max_plan_generations: int = Field(default=3, ge=1, le=3, strict=True)
    max_check_dispatches: int = Field(default=6, ge=1, le=20, strict=True)
    max_repair_rounds: int = Field(default=2, ge=0, le=2, strict=True)

    @field_validator("read_paths", "write_paths", "context_paths", "editable_context_paths")
    @classmethod
    def paths(cls, values):
        return tuple(relative_path(v) for v in values)

    @field_validator("allowed_capabilities", "source_ids", "read_paths", "write_paths", "context_paths", "csv_context_criterion_ids", "editable_context_paths")
    @classmethod
    def distinct(cls, values):
        if len(set(values)) != len(values) or any(not v.strip() or "*" in v for v in values):
            raise ValueError("requires distinct explicit identities or paths")
        return values


    @model_validator(mode="after")
    def context_disclosure(self):
        if self.reuse_sources and (self.context_strategy!="fixed" or self.csv_context_criterion_ids or self.editable_context_paths or
                len({s.path for s in self.reuse_sources})!=len(self.reuse_sources) or
                not {s.path for s in self.reuse_sources}<=set(self.context_paths)):
            raise ValueError("context reuse requires distinct explicitly disclosed fixed readonly text paths")
        if (not set(self.editable_context_paths)<=set(self.read_paths)&set(self.write_paths) or
                set(self.editable_context_paths)&set(self.context_paths) or
                (self.editable_context_paths and "read_file_chunk@v1" not in self.allowed_capabilities) or
                any(PurePosixPath(p).suffix.casefold()==".csv" for p in self.editable_context_paths)):
            raise ValueError("editable preimages require explicit read/write text disclosure and capability")
        if len(self.context_paths)+len(self.csv_context_criterion_ids)+len(self.editable_context_paths)>2:
            raise ValueError("context disclosure is bounded to two sources")
        if self.csv_context_criterion_ids and "summarize_sales_csv@v1" not in self.allowed_capabilities:
            raise ValueError("CSV context requires explicit program capability")
        if (len({binding.scope.criterion_id for binding in self.code_checks})!=len(self.code_checks) or
                any(binding.max_dispatches>self.max_check_dispatches for binding in self.code_checks)):
            raise ValueError("code check bindings require distinct criteria within parent check capacity")
        if self.review is not None and self.review.max_model_calls>self.max_check_dispatches:
            raise ValueError("review calls exceed continuation check limit")
        if self.context_paths:
            if (not set(self.context_paths)<=set(self.read_paths) or set(self.context_paths)&set(self.write_paths)
                    or "read_file_chunk@v1" not in self.allowed_capabilities
                    or any(PurePosixPath(p).suffix.casefold()==".csv" for p in self.context_paths)):
                raise ValueError("context requires explicit disjoint readonly text disclosure and capability")
        return self


class CreateContinuationRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    expected_revision_id: str = Field(min_length=1)
    policy: ContinuationPolicy


class ContinuationCommand(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    expected_version: int = Field(gt=0, strict=True)


class CodeGrantReplacement(Record):
    criterion_id: str = Field(min_length=1,pattern=r".*\S.*")
    preauth_id: str = Field(min_length=1,pattern=r".*\S.*")


class ContinuationGrantChanges(Record):
    planning_grant_ref: str | None = Field(default=None,min_length=1,pattern=r".*\S.*",exclude_if=lambda value:value is None)
    execution_grant_ref: str | None = Field(default=None,min_length=1,pattern=r".*\S.*",exclude_if=lambda value:value is None)
    review_grant_ref: str | None = Field(default=None,min_length=1,pattern=r".*\S.*",exclude_if=lambda value:value is None)
    code_grants: tuple[CodeGrantReplacement,...] = Field(default=(),max_length=20,exclude_if=lambda value:not value)

    @field_validator("code_grants")
    @classmethod
    def unique_criteria(cls,values):
        if len({value.criterion_id for value in values})!=len(values):
            raise ValueError("grant replacement criteria must be unique")
        return tuple(sorted(values,key=lambda value:value.criterion_id))


class ResumeContinuationRequest(ContinuationCommand):
    decision_ref: str = Field(min_length=1,max_length=200,pattern=r".*\S.*")
    grants: ContinuationGrantChanges = Field(default_factory=ContinuationGrantChanges,exclude_if=lambda value:not value.model_dump())


class ContinuationResumeDecision(Record):
    resumed_review_automation_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    rebound_code_job_ids: tuple[str,...] = Field(default=(),exclude_if=lambda value:not value)
    resumed_repair_cycle_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    rebound_planning_job_ids: tuple[str,...] = Field(default=(),exclude_if=lambda value:not value)
    authorized_run_ids: tuple[str,...] = Field(default=(),exclude_if=lambda value:not value)
    decision_id: str
    continuation_id: str
    task_id: str
    revision_id: str
    from_version: int = Field(gt=0,strict=True)
    decision_ref: str = Field(min_length=1,max_length=200,pattern=r".*\S.*")
    actor: str = Field(min_length=1,pattern=r".*\S.*")
    created_at: datetime
    grants: ContinuationGrantChanges = Field(default_factory=ContinuationGrantChanges,exclude_if=lambda value:not value.model_dump())


class TaskContinuation(Record):
    context_reuse_ids: tuple[str,...] = Field(default=(),max_length=2,exclude_if=lambda value:not value)
    planning_job_ids: tuple[str,...] = Field(default=(),max_length=3,exclude_if=lambda value:not value)
    context_request_ids: tuple[str,...] = Field(default=(),max_length=2,exclude_if=lambda value:not value)
    schema_version: Literal[1] = 1
    continuation_id: str
    task_id: str
    revision_id: str
    project_id: str
    workspace: str
    actor: str
    created_at: datetime
    updated_at: datetime
    version: int = Field(gt=0, strict=True)
    policy: ContinuationPolicy
    resume_decisions: tuple[ContinuationResumeDecision,...] = Field(default=(),exclude_if=lambda value:not value)
    enabled: bool = Field(strict=True)
    enabled_at: datetime | None = Field(default=None,exclude_if=lambda value:value is None)
    disposition: Literal["active", "needs_decision", "stopped", "closed"]
    reason_code: str
    context_snapshot_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    context_run_ids: tuple[str, ...] = Field(default=(),exclude_if=lambda value:not value)
    code_check_job_ids: tuple[str,...] = Field(default=(),max_length=20,exclude_if=lambda value:not value)
    review_automation_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    repair_cycle_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    planning_job_id: str | None = None
    run_id: str | None = None
    delivery_id: str | None = None
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None
    lease_token: int = Field(default=0, ge=0, strict=True)

    @model_validator(mode="after")
    def consistent(self):
        for values in (self.planning_job_ids,self.context_request_ids):
            if len(set(values))!=len(values):raise ValueError("continuation work history must be unique")
        if len({item.decision_id for item in self.resume_decisions})!=len(self.resume_decisions) or any(
                (item.continuation_id,item.task_id,item.revision_id)!=(self.continuation_id,self.task_id,self.revision_id) or
                item.from_version>self.version for item in self.resume_decisions):
            raise ValueError("resume decisions must belong to this continuation history")
        self.effective_policy()
        if (self.lease_owner is None) != (self.lease_expires_at is None):
            raise ValueError("lease owner and expiry must be paired")
        if self.disposition in {"stopped", "closed"} and self.enabled:
            raise ValueError("closed continuation cannot remain enabled")
        if self.reason_code == "delivery_recorded" and not self.delivery_id:
            raise ValueError("delivery projection requires an actual delivery reference")
        return self


    def effective_policy(self):
        policy=self.policy
        for decision in self.resume_decisions:
            changes=decision.grants;updates={}
            for field in ("planning_grant_ref","execution_grant_ref"):
                if getattr(changes,field) is not None:updates[field]=getattr(changes,field)
            if changes.review_grant_ref is not None:
                if policy.review is None:raise ValueError("cannot add an undeclared review binding by replacing a grant")
                updates["review"]=policy.review.model_copy(update={"preauth_id":changes.review_grant_ref})
            if changes.code_grants:
                replacements={item.criterion_id:item.preauth_id for item in changes.code_grants}
                if not set(replacements)<={item.scope.criterion_id for item in policy.code_checks}:
                    raise ValueError("cannot add an undeclared code binding by replacing a grant")
                updates["code_checks"]=tuple(binding.model_copy(update={"preauth_id":replacements[binding.scope.criterion_id]})
                    if binding.scope.criterion_id in replacements else binding for binding in policy.code_checks)
            if updates:policy=policy.model_copy(update=updates)
        return policy
