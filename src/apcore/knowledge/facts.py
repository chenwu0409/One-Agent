"""客户事实、业务线归集与引用记录：形状、只追加流转与落库（队列第 1 项阶段一）。

这一层把「客户口径」变成**可查、可引用、有出处**的东西：客户上传的口径文档、模板、
报表里固下来的那几句话，现在是可查的事实条目；一次交付引用了哪条事实的哪一版，
会落成一条**引用记录**；事实之上还有一层最轻的**业务线归集**（项目之上一层）。

三条纪律（与既有知识层同源）：

1. **事实由人确认，不由模型自己宣布。** 模型可以提**草案**，但一条事实要成为
   「确认的事实」，得有人在产品里点一下确认（带确认留档：谁确认、什么时候、凭什么）。
   草案**不可被引用**——交付引用的永远是确认过的事实。
2. **事实可改版、可撤下，历史不抹。** 改版追加一条新记录（版本＋1），
   旧版仍在——这样「某次交付引用的是哪一版」查得到。
3. **范围外不引用。** 引用一条事实的前提是：调用方**看得见**它（可见性判据只有一处），
   且这次交付落在它的**适用范围**之内、业务线**不串**。

落库位置：任务库 ``records`` 表，**新增三个种类**——``KnowledgeFact``（事实条目）、
``FactReference``（引用记录）、``KnowledgeBusinessLine``（业务线归集）。
不改既有表结构、不做迁移。

这一层**只提供形状、流转合法性检查与只追加落库**；对外入口（检索、确认、引用）
在 ``knowledge/context.py``，视图与可见性沿用 ``knowledge/workbench.py`` 那一处。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import Field

from ..records import Record


#: 事实条目在任务库 records 表里的种类（新增，不改既有表结构）。
FACT_KIND = "KnowledgeFact"

#: 引用记录（某次交付引用了哪条事实的哪一版）的种类。
REFERENCE_KIND = "FactReference"

#: 业务线归集（项目之上一层）的种类。
BUSINESS_LINE_KIND = "KnowledgeBusinessLine"


#: 事实的状态。草案（模型能提）→ 已确认（人点过）→ 已撤下。
FactState = Literal["draft", "confirmed", "withdrawn"]

#: 允许的状态流转。草案可确认、也可直接撤下；已确认可撤下；已撤下是终点。
ALLOWED_FACT_TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"confirmed", "withdrawn"}),
    "confirmed": frozenset({"withdrawn"}),
    "withdrawn": frozenset(),
}

#: 事实的来源类型（客户材料那一侧）。取值是结构化字段，不接受自然语言描述。
FactSourceKind = Literal["material", "upload", "decision", "delivery", "experience"]

#: 来源类型的中文口径（对外视图与界面照它显示）。
FACT_SOURCE_KIND_LABELS: dict[str, str] = {
    "material": "项目材料",
    "upload": "上传材料",
    "decision": "决策记录",
    "delivery": "交付物",
    "experience": "已发布经验",
}


class FactSource(Record):
    """事实的来源指针：这份口径是从哪儿来的。

    ``kind`` 是来源类型（见 :data:`FactSourceKind`）；``ref`` 指得到产品**已经记录**的东西
    （一份上传材料、一条决策记录、一份交付物、一条已发布经验）；
    ``excerpt`` 是从来源里摘出来的那一段原文——**摘不出来就不入库**，
    不做「看起来有来源」的记录。
    """

    kind: FactSourceKind
    ref: str = Field(min_length=1)
    excerpt: str = Field(min_length=1)


class FactConfirmation(Record):
    """人确认留档：谁确认的、什么时候、凭什么。

    留档里的 ``confirmer`` 是**业务记录**（谁点的确认），不是授权依据：
    授权依据永远是服务端拿到的身份与权限范围。
    """

    confirmer: str = Field(min_length=1)
    confirmed_at: datetime
    basis: str = Field(min_length=1)


class KnowledgeFact(Record):
    """一条客户事实在某一时刻的落库形态。

    只追加的写法：状态每变一次就**追加一条新记录**，序号 ``sequence`` 递增；
    既有记录一个字节都不改。当前状态＝序号最大的那一条的状态。
    """

    fact_id: str = Field(min_length=1)
    sequence: int = Field(ge=1, strict=True)
    #: 归属的业务线（归集位置；空＝还没归到任何业务线下）。
    business_line_id: str = ""
    #: 标题（一句人话，方便在清单里认出来）。
    title: str = Field(min_length=1)
    #: 事实正文：一句可核对、可被交付引用的话。
    statement: str = Field(min_length=1)
    #: 来源指针（哪份材料、哪一段）。
    source: FactSource
    #: 适用范围（点分路径，与既有范围口径一致；多范围用 ``+`` 分隔）。
    scope: str = Field(min_length=1)
    #: 第几版。改版不覆盖历史。
    version: int = Field(ge=1, strict=True)
    state: FactState
    at: datetime
    actor: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    #: 人确认留档（进入「已确认」必须带；草案与已撤下没有）。
    confirmation: FactConfirmation | None = None
    #: 归属主体（创建者）——可见性判定用它。
    owner: str = Field(min_length=1)


class FactReference(Record):
    """一条**引用记录**：某次交付引用了哪条事实的哪一版，用来支持了哪句结论。

    这是产品自己写下的引用事实（不是模型的自述）：谁、在哪一次交付、引用了哪条
    事实的哪一版、支撑哪句结论，一样不缺。引用记录只追加——事实改版后，
    「哪些交付用了旧版」查得到。
    """

    reference_id: str = Field(min_length=1)
    fact_id: str = Field(min_length=1)
    #: 引用时这条事实的版本（历史引用各自带着当时的版本）。
    fact_version: int = Field(ge=1, strict=True)
    business_line_id: str = ""
    #: 这次交付所在的任务与运行。
    task_id: str = Field(min_length=1)
    run_id: str = ""
    #: 这次交付的交付物号（可空，但留痕要能定位到交付物）。
    delivery_id: str = ""
    #: 支撑了哪一句结论（结论的定位或原文片段）。
    conclusion_ref: str = Field(min_length=1)
    #: 这次交付的适用范围（写进来，便于日后核对范围口径）。
    scope: str = Field(min_length=1)
    at: datetime
    actor: str = Field(min_length=1)
    reason: str = ""


class BusinessLine(Record):
    """一条业务线：项目之上一层的归集维度。

    业务线**不是权限体系**：它只说明「哪些项目归在同一条业务线下」，
    可见性仍走既有那一处判据。业务线之间**不自动互见**——
    一条业务线的事实不被另一条业务线引用。

    只追加：业务线里的项目集合每变一次就追加一条新记录，旧记录仍在。
    """

    business_line_id: str = Field(min_length=1)
    sequence: int = Field(ge=1, strict=True)
    #: 业务线名字（人起的）。
    name: str = Field(min_length=1)
    #: 归在这条业务线下的项目编号（来自既有项目台账）。
    project_ids: tuple[str, ...] = ()
    owner: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    at: datetime
    actor: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class FactConflict(ValueError):
    """同一标识上出现了不同内容：只追加的账本不允许覆盖。"""


class FactRefused(ValueError):
    """事实动作被拒：状态不允许、缺确认留档，或引用落在范围之外。"""


def check_fact_transition(current_state: str, to_state: str, *,
                          confirmation: FactConfirmation | None = None) -> None:
    """事实状态流转的两道不可绕过的门。

    1. 流转必须在允许的流转表里（已撤下是终点）；
    2. 进入「已确认」必须带人确认留档——**模型自己不能宣布事实成立**。

    不满足就抛 ``ValueError``——任何入口都必须经过这一处。
    """
    if to_state not in ALLOWED_FACT_TRANSITIONS.get(current_state, frozenset()):
        raise FactRefused(f"illegal fact transition: {current_state} -> {to_state}")
    if to_state == "confirmed" and confirmation is None:
        raise FactRefused("confirmed requires a human confirmation record")


def now() -> datetime:
    return datetime.now(timezone.utc)


__all__ = [
    "ALLOWED_FACT_TRANSITIONS", "BUSINESS_LINE_KIND", "FACT_KIND",
    "FACT_SOURCE_KIND_LABELS", "REFERENCE_KIND", "BusinessLine", "FactConfirmation",
    "FactConflict", "FactRefused", "FactSource", "FactSourceKind", "FactState",
    "KnowledgeFact", "check_fact_transition", "now",
]
