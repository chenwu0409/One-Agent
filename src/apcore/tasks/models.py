"""Internal task-store contracts; these are not HTTP request DTOs."""
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, field_validator, model_validator
from ..records import Record
from ..decision_contracts import BusinessDecision
from ..criteria import ArtifactRequirement, SemanticReview


class SourceRef(Record):
    source_id: str = Field(min_length=1)
    location: str = Field(min_length=1)
    excerpt: str = Field(min_length=1)


class Assumption(Record):
    assumption_id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    impact: Literal["low"]
    reversible: Literal[True]
    source_ids: tuple[str, ...] = ()

    @field_validator("reversible", mode="before")
    @classmethod
    def explicitly_reversible(cls, value):
        if value is not True:
            raise ValueError("reversibility must be explicitly true")
        return value

    @field_validator("assumption_id", "question", "statement")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class RevisionSpec(Record):
    request_text: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    constraints: tuple[str, ...] = ()
    criteria: tuple[str, ...] = Field(min_length=1)
    source_refs: tuple[SourceRef, ...] = ()
    assumptions: tuple[Assumption, ...] = ()
    non_goals: tuple[str, ...] = ()
    required_checks: tuple[ArtifactRequirement, ...] = ()
    #: 产物放在哪个文件（相对工作区）。契约 v24 第 24.4 节：没写时由服务端按标题派生，
    #: 派生出来的路径**独立记在这里**——它不改变"结构化验收检查由客户自己给"的既有语义。
    artifact_path: str = ""

    @field_validator("request_text", "objective")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value

    @field_validator("constraints", "criteria", "non_goals")
    @classmethod
    def nonblank_items(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not item.strip() for item in value):
            raise ValueError("items must not be blank")
        return value

    @model_validator(mode="after")
    def fact_references(self):
        source_ids = {source.source_id for source in self.source_refs}
        if len(source_ids) != len(self.source_refs):
            raise ValueError("duplicate source identity")
        if len({item.assumption_id for item in self.assumptions}) != len(self.assumptions):
            raise ValueError("duplicate assumption identity")
        if any(not set(item.source_ids).issubset(source_ids) for item in self.assumptions):
            raise ValueError("assumption references unavailable source")
        if self.required_checks:
            ids = [item.criterion.id for item in self.required_checks]
            if len(set(ids)) != len(ids) or set(ids) != {f"criterion-{n}" for n in range(1,len(self.criteria)+1)}:
                raise ValueError("predefined checks must cover every revision criterion exactly once")
            if any(isinstance(item.criterion, SemanticReview) and
                    not set(item.criterion.source_ids).issubset(source_ids) for item in self.required_checks):
                raise ValueError("semantic review references unavailable task source")
        return self


class Task(Record):
    task_id: str
    title: str
    project_id: str | None
    current_revision_id: str
    version: int
    created_at: datetime
    origin_conversation_id: str | None = None
    # 归属（工作台与多身份包·第一包）：**从创建起就在**，不是界面层临时判定的东西。
    # owner＝租户内的人（令牌主体）；group_id＝租户内的群；company_id＝所属企业。
    # 老记录没有这三个字段＝"归属未标注"（服务端不猜它属于谁）。
    owner: str = ""
    group_id: str = ""
    company_id: str = ""
    #: 客户钉在任务上的模型（模型键）。空＝没钉，按服务端既定策略取。
    #: 钉住以后，任务的规划与执行都用它（见契约第十三节）。
    model_key: str = ""
    #: 因改目标而停在半路的时间（契约 v46 第四十五节）。
    #:
    #: 事实，不是界面自己写的判断：**主人改了目标**（形成新版本），
    #: 而改的那一刻**还有一轮在跑**——那一轮停在半路，任务的状态是「已中断」。
    #: 空＝没有发生过这件事。
    interrupted_at: datetime | None = None
    #: 归档标记（契约 v46 第四十五节）：东西都还在，只是不摆在日常列表里。
    archived: bool = False
    #: 归档的时间。
    archived_at: datetime | None = None
    #: 软删标记（契约 v46 第四十五节）：**留痕的软删**——记录仍在库里，
    #: 可另找入口翻出来，不是物理抹掉。
    deleted: bool = False
    #: 软删的时间。
    deleted_at: datetime | None = None


class Revision(RevisionSpec):
    revision_id: str
    task_id: str
    sequence: int
    supersedes_revision_id: str | None
    created_at: datetime


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_DECISION = "waiting_decision"
    RECOVERING = "recovering"
    STOPPED = "stopped"
    FAILED = "failed"
    ENDED = "ended"


class ExecutionConfig(Record):
    model_key: str = Field(min_length=1)
    preauth_id: str = Field(min_length=1)
    workspace: str = Field(min_length=1)
    dry: bool
    tool_names: tuple[str, ...] = Field(min_length=1)


class RunProblem(Record):
    code: str = Field(min_length=1)
    step_id: str | None = None
    business_decision: BusinessDecision | None = None
    decision_action_id: str | None = None
    #: 一句人看得懂的话（这次运行为什么停）。**可选**：没有就一个字都不加。
    detail: str = ""

    @model_validator(mode="after")
    def linked_business_decision(self):
        if (self.business_decision is None)!=(self.decision_action_id is None):
            raise ValueError("business question and source action must be linked")
        if self.business_decision is not None and (not self.decision_action_id.strip() or self.code!=self.business_decision.code):
            raise ValueError("business question reason/action mismatch")
        return self



class Run(Record):
    run_id: str
    task_id: str
    revision_id: str
    executor_version: str
    checkpoint_key: str
    status: RunStatus
    version: int
    created_at: datetime
    execution_config: ExecutionConfig | None = None
    plan_id: str | None = None
    problem: RunProblem | None = None
    #: 这一轮是不是**因改目标停在半路**（契约 v46 第四十五节）。
    #:
    #: 与「主人手动叫停」分开：手动叫停的轮次这一项为假。
    #: 界面据此把两件事说成两句话，不共用一个说法。
    interrupted: bool = False


class RunLease(Record):
    run_id: str
    owner: str
    token: int = Field(gt=0)
    expires_at: datetime


class Action(Record):
    action_id: str
    task_id: str
    revision_id: str
    run_id: str
    owner: str
    token: int
    operation_key: str
    tool: str
    args_digest: str
    state: Literal["intent", "dispatched", "succeeded", "failed", "unknown"]
    receipt_ref: str | None = None
    reservation_ref: str | None = None
    receipt_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class StepAttempt(Record):
    attempt_id: str
    run_id: str
    plan_id: str
    step_id: str
    owner: str
    lease_token: int = Field(gt=0)
    created_at: datetime
    status: Literal["running", "succeeded", "skipped", "blocked"]
    action_id: str | None = None
    receipt_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    reason_code: str | None = None
    reused: bool = False


class RecoveryTicket(Record):
    recovery_id: str
    run_id: str
    lease_token: int = Field(gt=0)
    preauth_id: str


class TaskEvent(Record):
    sequence: int
    task_id: str
    object_id: str
    kind: str
    created_at: datetime


class TaskPage(Record):
    items: tuple[Task, ...]
    next_cursor: str | None


class RunPage(Record):
    items: tuple[Run, ...]
    next_cursor: str | None
