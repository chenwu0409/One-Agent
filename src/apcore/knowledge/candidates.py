"""经验候选：形状、四要素与只追加状态流转的唯一来源。

M4 段 1（M4-T04）。四条纪律，与四层记忆里"L1 只追加"的规矩同源：

1. **候选是记录，不是规则。** 四要素缺一不可——来源（它从哪次已记录的事实来）、
   范围（它在什么范围内适用）、版本（它是第几版）、验证状态（它现在处在哪个状态）。
   缺任何一项的记录进不来。
2. **状态变化只追加。** 候选本体不可改写，状态历史逐条可查；
   撤回不是删除，是追加一条"已撤回"。已撤回是终点，不能改回。
3. **候选不携带任何权限。** 它能被用到的权限仍走既有授权网关；
   候选里出现授权字段一律拒收（实体不允许额外字段）。
4. **读取范围受租户与作用域隔离。** 候选落在当前租户自己的任务库里，
   跨租户天然不可见；同租户内按适用范围过滤。

本模块只提供"形状 + 状态变化的合法性检查 + 只追加落库"。
**发布／撤回的产品入口不在这里**：发布要在新任务上被验证过（段 2 的 M4-T06），
撤回经人批准后即时生效（段 3 的 M4-T07）；这里只把这两道门写成不可绕过的校验，
以后任何入口都必须经过它。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import Field

from ..records import Record


#: 候选在运行记录里的种类（任务库 records 表，不改既有表结构）。
CANDIDATE_KIND = "KnowledgeCandidate"

#: 候选的验证状态。取值是结构化字段，不接受"看起来没问题"这类自然语言描述。
CandidateState = Literal["proposed", "evaluated", "published", "withdrawn"]

#: 允许的状态流转。已撤回是终点，只能追加、不能改回。
ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "proposed": frozenset({"evaluated", "withdrawn"}),
    "evaluated": frozenset({"published", "withdrawn"}),
    "published": frozenset({"withdrawn"}),
    "withdrawn": frozenset(),
}


class CandidateSource(Record):
    """候选的来源指针：指向产品**已经记录的事实**。

    只接受四类已落库的条目——运行记录、交付记录、决策日志条目、已证伪清单条目。
    指针解析不到的候选不予入库（见 ``sources.py``）。
    """

    kind: Literal["run", "delivery", "decision", "refuted"]
    ref: str = Field(min_length=1)
    excerpt: str = ""


class CandidateApproval(Record):
    """人批准留档：谁批的、什么时候、凭什么。

    所有者 2026-12-09 裁决：**发布与撤回都要人批准**，批准留档随事件落库。
    """

    approver: str = Field(min_length=1)
    approved_at: datetime
    basis: str = Field(min_length=1)


class CandidateRecord(Record):
    """一条经验候选在某一时刻的落库形态。

    四要素全在这一条记录里：**来源**（``source``）、**范围**（``scope``）、
    **版本**（``version``）、**验证状态**（``state``）。

    只追加的写法：状态每变一次就**追加一条新记录**，序号 ``sequence`` 递增；
    既有记录一个字节都不改。当前状态＝序号最大的那一条的状态。
    """

    candidate_id: str = Field(min_length=1)
    sequence: int = Field(ge=1, strict=True)
    task_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    source: CandidateSource
    scope: str = Field(min_length=1)
    version: int = Field(ge=1, strict=True)
    state: CandidateState
    at: datetime
    actor: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    approval: CandidateApproval | None = None
    verification_ref: str | None = None
    validation_task_id: str | None = None


#: 进入这些状态必须有人批准（所有者 2026-12-09 裁决：发布与撤回都要人批准）。
STATES_REQUIRING_APPROVAL = frozenset({"published", "withdrawn"})


def check_transition(current_state: str, to_state: str, *, approval: CandidateApproval | None = None,
                     verification_ref: str | None = None) -> None:
    """状态流转的三道不可绕过的门。

    1. 流转必须在允许的流转表里（已撤回是终点）。
    2. 进入"已发布""已撤回"必须带人批准留档（所有者 2026-12-09 裁决：两者都要人批准）。
    3. 进入"已评估""已发布"必须带验证指针（验证在哪一次任务上做的）。

    不满足就抛 ``ValueError``——任何入口都必须经过这一处。
    """
    if to_state not in ALLOWED_TRANSITIONS.get(current_state, frozenset()):
        raise ValueError(f"illegal candidate transition: {current_state} -> {to_state}")
    if to_state in STATES_REQUIRING_APPROVAL and approval is None:
        raise ValueError(f"{to_state} requires a human approval record")
    if to_state in {"evaluated", "published"} and not verification_ref:
        raise ValueError(f"{to_state} requires a verification pointer")


class KnowledgeConflict(ValueError):
    """同一标识上出现了不同内容：只追加的账本不允许覆盖。"""


class UnresolvableSource(LookupError):
    """来源指针解析不到已记录的事实。"""


def scope_matches(candidate_scope: str, requested_scope: str) -> bool:
    """候选的适用范围是否覆盖请求的范围。

    范围是点分路径（``project.alpha.report``）：请求更窄时，范围更宽的候选仍然适用；
    范围互不为前缀时不适用——范围外不得采用。

    一条经验可以适用于**多个**范围，用 ``+`` 分隔（``project-a+project-c`` 表示
    项目 A 与项目 C 的对账复核任务都适用）。任一分段覆盖请求范围即适用；
    逐段判断，规则与单范围一致。
    """
    if not candidate_scope or not requested_scope:
        return False
    for part in candidate_scope.split("+"):
        part = part.strip()
        if not part:
            continue
        if part == requested_scope:
            return True
        if requested_scope.startswith(part + "."):
            return True
    return False
