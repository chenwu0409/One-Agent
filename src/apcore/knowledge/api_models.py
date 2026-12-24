"""经验知识层对外接口的请求形状（M4 段 5／M4-T10）。

两个操作入口（发布批准、撤回）都要求**人批准留档**：
批准人／批准时间／依据三要素缺一不可——接口不代替人做判断。

留档里的 ``approver`` 是**业务记录**（谁批的），不是授权依据：
授权依据永远是服务端拿到的身份与权限范围（`approve`）。
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HumanApprovalRequest(BaseModel):
    """人批准留档（两个操作入口共用）。"""

    approver: str = Field(min_length=1)
    approved_at: datetime
    basis: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class PublishApprovalRequest(HumanApprovalRequest):
    """发布批准的请求体。"""


class RevokeApprovalRequest(HumanApprovalRequest):
    """撤回的请求体。

    ``counterexample_ref`` 是反例的证据指针（可空，但留痕要能定位到反例）；
    ``replaces`` 是"撤销一次误撤回"时才填的旧撤回号。
    """

    counterexample_ref: str = ""
    replaces: str = ""


class ProposeCandidateRequest(BaseModel):
    """提报一条经验候选的请求体（阶段二）。

    ``source_kind`` 与 ``source_ref`` 是**来源指针**：必须指得到产品已经记录的
    事实（一次运行／一份交付／一条决策／一条已证伪条目），
    指不到就不入库。

    ``source_ref`` **可以留空**：留空时产品自己取该任务**最近一次已结束**的
    运行作为来源（界面上不必让人去翻运行号）。一个已结束的运行都找不到，
    就拒收。

    范围**不由调用方写**：产品按来源任务所属的项目算——范围写错会让这条
    经验在别的任务里被误用。
    """

    task_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    source_kind: Literal["run", "delivery", "decision", "refuted"] = "run"
    source_ref: str = ""


class RegisterTrialRequest(BaseModel):
    """把一条候选交给某个任务试用的请求体（阶段二）。

    ``task_id`` 是被指派去试的任务——**不得**等于候选的归属任务。
    """

    task_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


# -- 客户事实与业务线归集（队列第 1 项阶段一）---------------------------


class ProposeFactRequest(BaseModel):
    """提一条**事实草案**的请求体。

    提草案**不等于事实成立**：落库状态是「草案」，草案不可被引用；
    要成为确认的事实，得有人在产品里点一下确认。

    ``source_kind`` 是来源类型（项目材料／上传材料／决策记录／交付物／已发布经验），
    ``source_ref`` 指得到来源，``source_excerpt`` 是**从来源里摘出来的那一段**——
    空摘录不入库（说得出「依据是哪一段」才收）。
    """

    title: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    source_kind: Literal["material", "upload", "decision", "delivery", "experience"]
    source_ref: str = Field(min_length=1)
    source_excerpt: str = Field(min_length=1)
    business_line_id: str = ""


class ConfirmFactRequest(BaseModel):
    """人点确认的请求体：确认人／确认时间／确认依据三要素缺一不可。"""

    confirmer: str = Field(min_length=1)
    confirmed_at: datetime
    basis: str = Field(min_length=1)


class ReviseFactRequest(BaseModel):
    """事实改版的请求体（改完是新的一版草案，同样要人点确认）。"""

    title: str = ""
    statement: str = ""
    scope: str = ""
    source_kind: Literal["material", "upload", "decision", "delivery", "experience"] | None = None
    source_ref: str = ""
    source_excerpt: str = ""


class WithdrawFactRequest(BaseModel):
    """事实撤下的请求体（撤下理由必填）。"""

    reason: str = Field(min_length=1)


class CreateBusinessLineRequest(BaseModel):
    """建一条业务线（或给它加项目）的请求体。

    项目编号取自既有项目台账，台账里查不到就拒收——不替人猜项目。
    """

    name: str = Field(min_length=1)
    project_ids: list[str] = []


class RecordReferenceRequest(BaseModel):
    """落一条引用记录的请求体：这次交付引用了哪条事实，支撑了哪句结论。

    ``task_id`` 是那次交付所在的任务（范围判定按它所属的项目算）；
    ``delivery_id`` 是交付物号（可空，但留痕要能定位到交付物）。
    """

    task_id: str = Field(min_length=1)
    run_id: str = ""
    delivery_id: str = ""
    conclusion_ref: str = Field(min_length=1)


__all__ = ["HumanApprovalRequest", "PublishApprovalRequest", "RevokeApprovalRequest",
           "ProposeCandidateRequest", "RegisterTrialRequest",
           "ConfirmFactRequest", "CreateBusinessLineRequest", "ProposeFactRequest",
           "RecordReferenceRequest", "ReviseFactRequest", "WithdrawFactRequest"]
