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


__all__ = ["HumanApprovalRequest", "PublishApprovalRequest", "RevokeApprovalRequest",
           "ProposeCandidateRequest", "RegisterTrialRequest"]
