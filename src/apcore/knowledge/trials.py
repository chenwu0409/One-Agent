"""经验候选的试用：登记试用与"这次真的用上了"（只追加）。

阶段二（I10）。一条候选要变成"以后可用的东西"，中间必须有一次**真的拿它去试**：
提出 → 试用 → 验证 → 发布 → 撤回，缺一段就闭环不起来。四条纪律：

1. **试用必须发生在新任务上。** 试用任务不得等于候选的归属任务——
   拿提出它的那批材料自己复问，验证读数没有意义。
2. **试用有明确范围。** 目标任务的项目必须在候选的适用范围内——范围外不试。
3. **建议原文随记录留快照。** 登记试用与采用事实各存一份原文与摘要：
   候选之后被改写，当时的读数仍按当时的原文算。
4. **只追加。** 登记试用与采用事实各自占一行，既有行一个字节都不改。

这两个记录**不携带任何权限字段**：试用只是"把建议交给某个任务试试"，
能不能动手仍走既有授权网关。
"""
from __future__ import annotations

import hashlib
from datetime import datetime

from pydantic import Field

from ..records import Record


#: 试用登记在运行记录里的种类（任务库 records 表，不改既有表结构）。
TRIAL_KIND = "KnowledgeTrial"

#: 采用事实（未发布候选被真的用上）在运行记录里的种类。
USE_KIND = "KnowledgeUse"


def statement_digest(statement: str) -> str:
    """建议原文的摘要：快照与原文对得上，事后可核。"""
    return hashlib.sha256(statement.encode("utf-8")).hexdigest()


class KnowledgeTrial(Record):
    """一次"把这条候选交给某个任务试试"的登记。

    登记时把建议原文**快照**下来：交给模型的是这一刻的原文，
    候选之后被改写也不影响这次试用的读数。
    """

    trial_id: str = Field(min_length=1)
    candidate_id: str = Field(min_length=1)
    #: 被指派去试这个任务（不得等于候选的归属任务）。
    task_id: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    version: int = Field(ge=1, strict=True)
    #: 登记时的建议原文快照。
    statement: str = Field(min_length=1)
    statement_digest: str = Field(min_length=1)
    at: datetime
    actor: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class KnowledgeUse(Record):
    """"这次任务真的用上了这条候选的建议"的事实。

    这是产品自己写下的事实（不是模型的自述）：只有这一步真的动手成功，
    才写一条。撤回之后的新任务不再产生这条记录——历史一概保留。
    """

    use_id: str = Field(min_length=1)
    candidate_id: str = Field(min_length=1)
    #: 对应的试用登记（这次用上的是哪一次登记交给任务的那份建议）。
    trial_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    version: int = Field(ge=1, strict=True)
    #: 用上时的建议原文快照（与试用登记时一致）。
    statement: str = Field(min_length=1)
    statement_digest: str = Field(min_length=1)
    at: datetime
    actor: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class TrialRefused(ValueError):
    """试用登记被拒：候选已撤回、不是未发布状态、任务不对或范围不适用。"""


class UseRefused(ValueError):
    """采用事实被拒：这次任务没有登记试用，或候选已被撤回。"""


__all__ = [
    "TRIAL_KIND", "USE_KIND", "KnowledgeTrial", "KnowledgeUse", "TrialRefused",
    "UseRefused", "statement_digest",
]
