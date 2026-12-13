"""Version 3 task request schemas; server identities are never client-writable."""
from pydantic import Field
from typing import Literal

from .models import Record, RevisionSpec, SourceRef
from .planning import PlanProposal
from ..verification.semantic_models import CreateReviewJobRequest, ResumeReviewRequest, ReviewJobActionRequest


class CreateTaskRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    title: str = Field(min_length=1, max_length=500, pattern=r".*\S.*")
    spec: RevisionSpec
    project_id: str | None = Field(default=None, min_length=1)
    origin_conversation_id: str | None = Field(default=None, min_length=1)
    #: 群（租户内的群）。归属的人与企业由服务端从身份推导，客户端不能指定。
    group_id: str = Field(default="", max_length=200)
    #: 客户钉在任务上的模型（模型键）。留空＝不钉，按服务端既定策略取。
    #: 服务端会校验它在本租户模型目录里；目录里没有就明确拒绝（见契约第十三节）。
    model_key: str | None = Field(default=None, min_length=1, max_length=200)
    #: 产物放在哪个文件（相对项目目录或默认产物目录）。
    #: 给了它，服务端据此派生结构化验收要求——**验收要有对象**，
    #: 放行之后这条任务才走得完"规划 → 执行 → 验收 → 交付"（契约 v21 第二十一节）。
    #: 留空＝不派生；任务仍可建立，只是放行后停在"方案已出，等待执行"。
    artifact_path: str = Field(default="", max_length=400)


class ReviseTaskRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    expected_revision_id: str = Field(min_length=1)
    spec: RevisionSpec


class ConfirmDraftRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    title: str = Field(min_length=1, max_length=500, pattern=r".*\S.*")
    project_id: str | None = Field(default=None, min_length=1)


class CreateRunRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    revision_id: str = Field(min_length=1)
    plan_id: str | None = Field(default=None, min_length=1)
    executor_version: Literal["legacy-v1", "langchain-v1", "plan-v1"] | None = None


class ResumeRunRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    expected_version: int = Field(gt=0, strict=True)
    preauth_id: str | None = Field(default=None, min_length=1)


class SuperviseRunRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")


class CreateRepairCycleRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    model_key: str = Field(min_length=1)
    planning_preauth_id: str = Field(min_length=1)
    dry: bool = Field(default=False, strict=True)


class RepairCycleActionRequest(Record):
    pass  # Phase commands cannot replace model, authorization, policy, or task identity.


class ResumeRepairCycleRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    expected_version: int = Field(gt=0, strict=True)


class AcceptDeliveryRequest(Record):
    expected_manifest: str = Field(pattern=r"^[0-9a-f]{64}$")
    accept_with_limits: bool = Field(default=False, strict=True)
    note: str = ""


class ExecuteRunRequest(Record):
    preauth_id: str = Field(min_length=1)
    model_key: str | None = Field(default=None, min_length=1)
    dry: bool = Field(default=False, strict=True)
    #: 执行方式。``parallel``（缺省）是常规方式：计划里声明的不同分支同时做。
    #: ``serial`` 用**同一份计划**强制串行执行——步骤与产物完全相同，只是不再重叠。
    #: 它是协作收益的内部对照：变的只有"是否重叠"这一个变量。
    execution_mode: Literal["parallel", "serial"] = "parallel"


class CreatePlanRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    expected_revision_id: str = Field(min_length=1)
    proposal: PlanProposal


class CreatePlanningJobRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    expected_revision_id: str = Field(min_length=1)
    preauth_id: str = Field(min_length=1)
    model_key: str | None = Field(default=None, min_length=1)
    dry: bool = Field(default=False, strict=True)
    repair_delivery_id: str | None = Field(default=None, min_length=1)
    proposal_recovery: Literal["none", "one_correction"] = Field(default="none", exclude_if=lambda value: value == "none")


from .intake_lookup import IntakeLookupPolicy


class CreateIntakeSessionRequest(Record):
    lookup_policy: IntakeLookupPolicy | None = Field(default=None,exclude_if=lambda value:value is None)
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    request_text: str = Field(min_length=1, pattern=r".*\S.*")
    sources: tuple[SourceRef, ...] = ()
    project_id: str | None = Field(default=None, min_length=1)
    #: 群（租户内的群）。归属的人与企业由服务端从身份推导，客户端不能指定。
    group_id: str = Field(default="", max_length=200)


class GapAnswer(Record):
    gap_index: int = Field(ge=0, strict=True)
    answer: str = Field(min_length=1, pattern=r".*\S.*")


class CreateIntakeAttemptRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    expected_version: int = Field(gt=0, strict=True)
    preauth_id: str = Field(min_length=1)
    model_key: str | None = Field(default=None, min_length=1)
    dry: bool = Field(default=False, strict=True)
    answers: tuple[GapAnswer, ...] = ()
    sources: tuple[SourceRef, ...] = ()

    proposal_recovery: Literal["none", "one_correction"] = Field(default="none", exclude_if=lambda value: value == "none")


class IntakeAttemptActionRequest(Record):
    pass  # Explicitly no model, authorization, or identity overrides.

from ..verification.automation_models import CreateReviewAutomationRequest,ResumeReviewAutomationRequest,ReviewAutomationActionRequest
