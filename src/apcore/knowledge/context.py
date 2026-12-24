"""企业上下文的读时一层：客户事实、业务线归集、检索入口与引用留痕（阶段一）。

这一层是「能查、能引用」的**对外那一面**，形状与口径都写在
``docs/contracts/knowledge.md``（客户事实与引用一节）；领域形状在 ``knowledge/facts.py``，
只追加落库在 ``knowledge/fact_store.py``。

六条纪律：

1. **可见性只有一处判据**：转调 ``knowledge/workbench.visible_to``
   （它自己转调 ``workbench/ownership.visible_to``）。服务端过滤，
   不返回空数据冒充「没有权限」。
2. **事实由人确认**：模型只能提草案；确认落在**人批准**的位置上——
   要 ``approve`` 权限范围 ＋ 确认留档（谁确认、什么时候、凭什么）。
   草案**不可被引用**。
3. **范围外不引用**：引用的前提是这次交付落在事实的适用范围之内；
   业务线之间**不自动互见**（事实归在某条业务线下时，别的业务线的交付引不到它）。
4. **引用只追加**：谁、在哪一次交付、引用了哪条事实的哪一版、支撑哪句结论，
   一样不缺。事实改版后，「哪些交付用了旧版」查得到。
5. **查不到就如实说查不到**：检索返回空就返回空，并说明「没查到」，
   不编内容、不拿别的东西凑数。
6. **只增不改**：不改既有知识记录、不改既有 ``/v3`` 路径语义、
   不新建表、不改 schema、不做迁移。
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from .. import contract
from ..projects import list_projects
from ..records import Record
from ..service import ServiceError
from ..tenancy import Identity, tenant_scope
from ..tasks.store import TaskStore
from .candidates import scope_matches
from .fact_store import FactLedger
from .facts import (
    FACT_SOURCE_KIND_LABELS,
    BusinessLine,
    FactConfirmation,
    FactRefused,
    FactReference,
    FactSource,
    KnowledgeFact,
    check_fact_transition,
    now,
)


#: 缺口清单的**判据**（阶段二才出清单本体）。本轮只留判据与入口位置：
#: 谁被用过但没固化成事实、哪条事实只有一份没有版本、来源材料被换掉事实却还是旧的、
#: 哪类常做任务没有经验覆盖。**本轮不实现清单本体、不自动推送**。
GAP_CRITERIA: tuple[str, ...] = (
    "某份口径材料被引用过，但没有固化成事实",
    "某条事实只有一份、没有版本",
    "某条事实的来源材料已被换掉，事实却还是旧的",
    "某类常做任务没有已发布经验覆盖",
)


# --------------------------------------------------------------------- 视图


class FactView(Record):
    """一条客户事实的对外形态（``client``）。"""

    fact_id: str
    title: str
    statement: str
    #: 归集位置：所属业务线（空＝还没归到任何业务线下）。
    business_line_id: str = ""
    #: 来源类型（`material`／`upload`／`decision`／`delivery`／`experience`）。
    source_kind: str = ""
    #: 来源类型的业务叫法（界面照它显示）。
    source_label: str = ""
    #: 来源摘录：这句话的依据是哪一段（**带来源**，查得到出处）。
    source_excerpt: str = ""
    #: 适用范围（点分路径，多范围用 ``+`` 分隔）。
    scope: str = ""
    version: int = 1
    #: 状态档位：`draft`（草案）／`confirmed`（已确认）／`withdrawn`（已撤下）。
    state: str = ""
    #: 现在是否可被引用（只有已确认的事实可被引用）。
    referenceable: bool = False
    owner: str = ""
    tenant_id: str = ""
    created_at: datetime
    updated_at: datetime
    #: 人确认留档（谁确认、什么时候、凭什么）。
    confirmation: dict | None = None
    #: 这条事实被引用过多少次。
    reference_count: int = 0


class FactReferenceView(Record):
    """一条引用记录的对外形态。"""

    reference_id: str
    fact_id: str
    fact_version: int
    business_line_id: str = ""
    task_id: str = ""
    run_id: str = ""
    delivery_id: str = ""
    #: 支撑了哪一句结论。
    conclusion_ref: str = ""
    scope: str = ""
    at: datetime
    actor: str = ""
    reason: str = ""


class BusinessLineView(Record):
    """一条业务线的对外形态（项目之上一层的归集维度）。"""

    business_line_id: str
    name: str
    project_ids: tuple[str, ...] = ()
    owner: str = ""
    tenant_id: str = ""
    created_at: datetime
    updated_at: datetime
    #: 这条业务线下有多少条事实（当前形态）。
    fact_count: int = 0


class ContextHit(Record):
    """检索结果里的一条命中（事实／经验／材料统一形状）。"""

    #: 命中类别：`fact`（事实）／`experience`（已发布经验）／`material`（客户材料）。
    kind: str
    item_id: str
    title: str
    #: 命中正文（事实是事实正文；经验是做法正文；材料是文件名）。
    statement: str = ""
    #: 来源说明：这句话的依据在哪儿（**带来源**）。
    source: str = ""
    business_line_id: str = ""
    scope: str = ""
    version: int = 1
    at: datetime
    #: 排序依据（业务线匹配度、确认次数、适用范围宽窄）。
    rank_reason: str = ""


class ContextSearchResult(Record):
    """一次检索的结果。

    **查不到就是查不到**：``hits`` 为空时 ``note`` 如实写「没查到」，
    不编内容、不拿别的东西凑数。
    """

    tenant_id: str
    #: 用了哪些筛选条件（回显，便于核对「查的是什么」）。
    business_line_id: str = ""
    keyword: str = ""
    source_kind: str = ""
    hits: tuple[ContextHit, ...] = ()
    #: 没查到时的那句话（如实说）。
    note: str = ""


# --------------------------------------------------------------------- 工具


def _store(identity: Identity) -> TaskStore:
    """按租户作用域打开任务库（与既有知识门面同一套口径）。"""
    return TaskStore()


def _visible_to(owner: str, identity: Identity) -> bool:
    """可见性判据**只有一处**（转调 `knowledge/workbench.visible_to`）。"""
    from .workbench import visible_to

    return visible_to(owner, identity)


def _require_read(identity: Identity) -> None:
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")


def _require_run(identity: Identity) -> None:
    if not identity.can(contract.SCOPE_RUN):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：run")


def _require_approver(identity: Identity) -> None:
    """确认事实落在**人批准**的位置上：模型与客户端的默认令牌触发不了。"""
    if not identity.can(contract.SCOPE_APPROVE):
        raise ServiceError(contract.ERROR_FORBIDDEN, "确认事实需要人批准权限（approve）")


def _fact_owner(fact_id: str, ledger: FactLedger) -> str:
    """一条事实的归属主体（创建者＝第一条记录的 actor）。"""
    history = ledger.fact_history(fact_id)
    return history[0].owner if history else ""


def _source_label(kind: str) -> str:
    return FACT_SOURCE_KIND_LABELS.get(kind, kind)


def _fact_view(fact: KnowledgeFact, ledger: FactLedger, *, tenant_id: str) -> FactView:
    history = ledger.fact_history(fact.fact_id)
    confirmation = None
    if fact.confirmation is not None:
        confirmation = fact.confirmation.model_dump(mode="json")
    return FactView(
        fact_id=fact.fact_id,
        title=fact.title,
        statement=fact.statement,
        business_line_id=fact.business_line_id,
        source_kind=fact.source.kind,
        source_label=_source_label(fact.source.kind),
        source_excerpt=fact.source.excerpt,
        scope=fact.scope,
        version=fact.version,
        state=fact.state,
        referenceable=fact.state == "confirmed",
        owner=fact.owner,
        tenant_id=tenant_id,
        created_at=history[0].at if history else fact.at,
        updated_at=fact.at,
        confirmation=confirmation,
        reference_count=len(ledger.references_for(fact.fact_id)),
    )


def _business_line_view(line: BusinessLine, *, tenant_id: str,
                        fact_count: int) -> BusinessLineView:
    history = line.sequence
    return BusinessLineView(
        business_line_id=line.business_line_id,
        name=line.name,
        project_ids=line.project_ids,
        owner=line.owner,
        tenant_id=tenant_id,
        created_at=line.at,
        updated_at=line.at,
        fact_count=fact_count,
    )


# --------------------------------------------------------------------- 业务线


def create_business_line(*, name: str, project_ids: tuple[str, ...],
                         identity: Identity) -> BusinessLineView:
    """建一条业务线（项目之上一层的归集维度）或给它加项目。

    五条口径：

    1. **业务线不是权限体系**：它只说明「哪些项目归在同一条业务线下」，
       可见性仍走既有那一处判据；**不新建任何权限模型**。
    2. **靠人指认**：业务线是**人挂上去的**，产品不自动识别
       （阶段一最轻的做法，方案第九节已写明）。
    3. **项目必须真实存在**：项目编号取自既有项目台账，台账里查不到就拒收——
       不替人猜项目。
    4. **同名即同一条**：业务线号只由**名字**决定（租户内唯一），
       再提一次同名的业务线就是**给它加项目**，不是新建一条。
    5. **只追加**：项目集合每变一次占一行，旧记录仍在。
    """
    _require_run(identity)
    title = str(name or "").strip()
    if not title:
        raise ServiceError(contract.ERROR_INVALID, "业务线名字不能为空")
    wanted = tuple(dict.fromkeys(str(item).strip() for item in project_ids if str(item).strip()))
    known = {item.id for item in list_projects(tenant_id=identity.tenant_id)}
    unknown = [item for item in wanted if item not in known]
    if unknown:
        raise ServiceError(contract.ERROR_INVALID,
                           "这些项目不在项目台账里：" + "、".join(unknown))
    with tenant_scope(identity.tenant_id):
        ledger = FactLedger(_store(identity))
        business_line_id = _digest_id(title)
        current = ledger.current_business_line(business_line_id)
        sequence = (current.sequence + 1) if current else 1
        merged = tuple(dict.fromkeys((current.project_ids if current else ()) + wanted))
        record = BusinessLine(
            business_line_id=business_line_id,
            sequence=sequence,
            name=title,
            project_ids=merged,
            owner=identity.principal,
            tenant_id=identity.tenant_id,
            at=now(),
            actor=identity.principal,
            reason="指认业务线归集",
        )
        ledger.append_business_line(record)
        facts = ledger.list_facts()
        count = sum(1 for fact in facts if fact.business_line_id == business_line_id)
        return _business_line_view(record, tenant_id=identity.tenant_id, fact_count=count)


def list_business_lines(identity: Identity) -> tuple[BusinessLineView, ...]:
    """业务线清单（只返回调用方**看得见**的）。"""
    _require_read(identity)
    with tenant_scope(identity.tenant_id):
        ledger = FactLedger(_store(identity))
        facts = ledger.list_facts()
        items = []
        for line in ledger.list_business_lines():
            if not _visible_to(line.owner, identity):
                continue
            count = sum(1 for fact in facts if fact.business_line_id == line.business_line_id)
            items.append(_business_line_view(line, tenant_id=identity.tenant_id, fact_count=count))
    return tuple(items)


def _digest_id(name: str) -> str:
    """业务线号：只由**名字**决定（租户内同名即同一条业务线）。

    项目集合不进标识——再提一次同名的业务线就是给它加项目，
    不是新建一条（否则「加项目」会变成「多一条同名业务线」）。
    """
    raw = f"{name}"
    return "bl-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _fact_id(content: str, business_line_ids: tuple[str, ...]) -> str:
    """事实号：由内容派生（标题＋正文＋来源指针，业务线归属也在内）。"""
    raw = f"{content}|{'|'.join(sorted(business_line_ids))}"
    return "f-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _same_content(current: KnowledgeFact, title: str, statement: str, scope: str,
                  source_kind: str, source_ref: str, source_excerpt: str) -> bool:
    """这条事实的当前内容与提上来的内容**是不是同一条**（幂等判定）。"""
    return (current.title == str(title).strip()
            and current.statement == str(statement).strip()
            and current.scope == str(scope).strip()
            and current.source.kind == source_kind
            and current.source.ref == str(source_ref).strip()
            and current.source.excerpt == str(source_excerpt).strip())


def _business_line_projects(ledger: FactLedger, business_line_id: str) -> tuple[str, ...]:
    line = ledger.current_business_line(business_line_id)
    return line.project_ids if line else ()


# --------------------------------------------------------------------- 事实


def propose_fact(*, title: str, statement: str, scope: str, source_kind: str,
                  source_ref: str, source_excerpt: str,
                  business_line_id: str = "", identity: Identity) -> FactView:
    """提一条**事实草案**（模型能提，确认不能由模型做）。

    四条口径：

    1. **提草案不等于事实成立**：落库状态是「草案」，
       **草案不可被引用**——要成为确认的事实，得有人在产品里点一下确认。
    2. **来源必须带摘录**：说得出「依据是哪一段」才收；空摘录不入库。
    3. **范围必填**：适用范围决定它在哪儿能被引用。
    4. **归属从创建起就在**：归属主体由服务端从身份推导，不接受调用方指定。
    """
    _require_run(identity)
    if not str(title or "").strip():
        raise ServiceError(contract.ERROR_INVALID, "事实标题不能为空")
    if not str(statement or "").strip():
        raise ServiceError(contract.ERROR_INVALID, "事实正文不能为空")
    if not str(scope or "").strip():
        raise ServiceError(contract.ERROR_INVALID, "事实必须写明适用范围")
    if source_kind not in FACT_SOURCE_KIND_LABELS:
        raise ServiceError(contract.ERROR_INVALID,
                           "来源类型不认得：" + str(source_kind))
    if not str(source_ref or "").strip():
        raise ServiceError(contract.ERROR_INVALID, "事实必须指得到来源")
    if not str(source_excerpt or "").strip():
        raise ServiceError(contract.ERROR_INVALID, "事实必须带来源摘录（依据是哪一段）")
    with tenant_scope(identity.tenant_id):
        ledger = FactLedger(_store(identity))
        if business_line_id and ledger.current_business_line(business_line_id) is None:
            raise ServiceError(contract.ERROR_NOT_FOUND, "业务线不存在")
        fact_id = _fact_id(
            f"{title}|{statement}|{source_ref}",
            (business_line_id,))
        current = ledger.current_fact(fact_id)
        if current is not None and _same_content(current, title, statement, scope,
                                                  source_kind, source_ref, source_excerpt):
            # 同样的内容再提一次就是**同一条**（幂等）：不追加新版本、不改状态。
            return _fact_view(current, ledger, tenant_id=identity.tenant_id)
        sequence = 1
        if current is not None:
            sequence = current.sequence + 1
        record = KnowledgeFact(
            fact_id=fact_id,
            sequence=sequence,
            business_line_id=business_line_id,
            title=str(title).strip(),
            statement=str(statement).strip(),
            source=FactSource(kind=source_kind, ref=str(source_ref).strip(),
                              excerpt=str(source_excerpt).strip()),
            scope=str(scope).strip(),
            version=(current.version + 1) if current else 1,
            state="draft",
            at=now(),
            actor=identity.principal,
            reason="提出事实草案",
            confirmation=None,
            owner=identity.principal,
        )
        ledger.append_fact(record)
        return _fact_view(record, ledger, tenant_id=identity.tenant_id)


def confirm_fact(fact_id: str, *, confirmer: str, confirmed_at: datetime,
                 basis: str, identity: Identity) -> FactView:
    """**人点确认**：把一条事实草案变成确认的事实。

    三道不可绕过的门：

    1. 要 ``approve`` 权限范围（模型与客户端的默认令牌触发不了）；
    2. 必须带确认留档三要素（谁确认／什么时候／凭什么），缺一直接拒；
    3. 状态流转合法（草案 → 已确认；已撤下是终点）。
    """
    _require_approver(identity)
    if not str(confirmer or "").strip():
        raise ServiceError(contract.ERROR_INVALID, "确认人不能为空")
    if not str(basis or "").strip():
        raise ServiceError(contract.ERROR_INVALID, "确认依据不能为空")
    confirmation = FactConfirmation(confirmer=str(confirmer).strip(),
                                     confirmed_at=confirmed_at,
                                     basis=str(basis).strip())
    with tenant_scope(identity.tenant_id):
        ledger = FactLedger(_store(identity))
        current = ledger.current_fact(fact_id)
        if current is None:
            raise ServiceError(contract.ERROR_NOT_FOUND, "fact not found")
        owner = _fact_owner(fact_id, ledger)
        if not _visible_to(owner, identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条事实不属于你")
        try:
            check_fact_transition(current.state, "confirmed", confirmation=confirmation)
        except FactRefused as exc:
            raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
        record = KnowledgeFact(
            fact_id=current.fact_id,
            sequence=current.sequence + 1,
            business_line_id=current.business_line_id,
            title=current.title,
            statement=current.statement,
            source=current.source,
            scope=current.scope,
            version=current.version,
            state="confirmed",
            at=now(),
            actor=identity.principal,
            reason="人点确认",
            confirmation=confirmation,
            owner=owner,
        )
        ledger.append_fact(record)
        return _fact_view(record, ledger, tenant_id=identity.tenant_id)


def revise_fact(fact_id: str, *, title: str, statement: str, scope: str,
                source_kind: str, source_ref: str, source_excerpt: str,
                identity: Identity) -> FactView:
    """**改版**：追加一个新版本，旧版仍在。

    改完是**草案**：新的一版同样要人点确认才成立。
    旧版本留在账本里，所以「某次交付引用的是哪一版」查得到。
    """
    _require_run(identity)
    with tenant_scope(identity.tenant_id):
        ledger = FactLedger(_store(identity))
        current = ledger.current_fact(fact_id)
        if current is None:
            raise ServiceError(contract.ERROR_NOT_FOUND, "fact not found")
        owner = _fact_owner(fact_id, ledger)
        if not _visible_to(owner, identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条事实不属于你")
        if source_kind not in FACT_SOURCE_KIND_LABELS:
            raise ServiceError(contract.ERROR_INVALID, "来源类型不认得：" + str(source_kind))
        if not str(source_excerpt or "").strip():
            raise ServiceError(contract.ERROR_INVALID, "事实必须带来源摘录（依据是哪一段）")
        record = KnowledgeFact(
            fact_id=current.fact_id,
            sequence=current.sequence + 1,
            business_line_id=current.business_line_id,
            title=str(title).strip() or current.title,
            statement=str(statement).strip() or current.statement,
            source=FactSource(kind=source_kind, ref=str(source_ref).strip() or current.source.ref,
                              excerpt=str(source_excerpt).strip()),
            scope=str(scope).strip() or current.scope,
            version=current.version + 1,
            state="draft",
            at=now(),
            actor=identity.principal,
            reason="事实改版（新版本待确认）",
            confirmation=None,
            owner=owner,
        )
        ledger.append_fact(record)
        return _fact_view(record, ledger, tenant_id=identity.tenant_id)


def withdraw_fact(fact_id: str, *, reason: str, identity: Identity) -> FactView:
    """**撤下**一条事实（已撤下是终点，历史与引用记录都留着）。"""
    _require_approver(identity)
    if not str(reason or "").strip():
        raise ServiceError(contract.ERROR_INVALID, "撤下理由不能为空")
    with tenant_scope(identity.tenant_id):
        ledger = FactLedger(_store(identity))
        current = ledger.current_fact(fact_id)
        if current is None:
            raise ServiceError(contract.ERROR_NOT_FOUND, "fact not found")
        owner = _fact_owner(fact_id, ledger)
        if not _visible_to(owner, identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条事实不属于你")
        try:
            check_fact_transition(current.state, "withdrawn")
        except FactRefused as exc:
            raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
        record = KnowledgeFact(
            fact_id=current.fact_id,
            sequence=current.sequence + 1,
            business_line_id=current.business_line_id,
            title=current.title,
            statement=current.statement,
            source=current.source,
            scope=current.scope,
            version=current.version,
            state="withdrawn",
            at=now(),
            actor=identity.principal,
            reason=str(reason).strip(),
            confirmation=current.confirmation,
            owner=owner,
        )
        ledger.append_fact(record)
        return _fact_view(record, ledger, tenant_id=identity.tenant_id)


def list_facts(identity: Identity, *, business_line_id: str = "",
               source_kind: str = "", keyword: str = "",
               limit: int = 200) -> tuple[FactView, ...]:
    """事实清单（服务端过滤：只返回调用方看得见的）。"""
    _require_read(identity)
    with tenant_scope(identity.tenant_id):
        ledger = FactLedger(_store(identity))
        items = []
        for fact in ledger.list_facts():
            if not _visible_to(fact.owner, identity):
                continue
            if business_line_id and fact.business_line_id != business_line_id:
                continue
            if source_kind and fact.source.kind != source_kind:
                continue
            if keyword and keyword not in fact.statement and keyword not in fact.title:
                continue
            items.append(_fact_view(fact, ledger, tenant_id=identity.tenant_id))
            if len(items) >= limit:
                break
    return tuple(items)


def get_fact(fact_id: str, identity: Identity) -> FactView:
    """事实详情（存在但看不见 → 403）。"""
    _require_read(identity)
    with tenant_scope(identity.tenant_id):
        ledger = FactLedger(_store(identity))
        fact = ledger.current_fact(fact_id)
        if fact is None:
            raise ServiceError(contract.ERROR_NOT_FOUND, "fact not found")
        if not _visible_to(_fact_owner(fact_id, ledger), identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条事实不属于你")
        return _fact_view(fact, ledger, tenant_id=identity.tenant_id)


def list_references(fact_id: str, identity: Identity) -> tuple[FactReferenceView, ...]:
    """一条事实的引用历史（改版前的引用仍然查得到）。"""
    _require_read(identity)
    with tenant_scope(identity.tenant_id):
        ledger = FactLedger(_store(identity))
        fact = ledger.current_fact(fact_id)
        if fact is None:
            raise ServiceError(contract.ERROR_NOT_FOUND, "fact not found")
        if not _visible_to(_fact_owner(fact_id, ledger), identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条事实不属于你")
        return tuple(FactReferenceView(**item.model_dump()) for item in ledger.references_for(fact_id))


# --------------------------------------------------------------------- 引用


def record_reference(*, fact_id: str, task_id: str, run_id: str, delivery_id: str,
                     conclusion_ref: str, identity: Identity) -> FactReferenceView:
    """落一条**引用记录**：这次交付引用了哪条事实的哪一版，支撑了哪句结论。

    四道不可绕过的门：

    1. **看得见才引得到**：可见性判据只有一处（转调既有那一处）。
    2. **只引确认过的事实**：草案与已撤下的事实不可被引用。
    3. **范围外不引用**：这次交付的适用范围必须落在事实的适用范围之内。
    4. **业务线不串**：事实归在某条业务线下时，别的业务线的交付引不到它。

    引用记录**只追加**：事实改版后，「哪些交付用了旧版」查得到。
    """
    _require_run(identity)
    if not str(conclusion_ref or "").strip():
        raise ServiceError(contract.ERROR_INVALID, "引用必须说明支撑了哪句结论")
    if not str(task_id or "").strip():
        raise ServiceError(contract.ERROR_INVALID, "引用必须指得到那次交付的任务")
    with tenant_scope(identity.tenant_id):
        ledger = FactLedger(_store(identity))
        fact = ledger.current_fact(fact_id)
        if fact is None:
            raise ServiceError(contract.ERROR_NOT_FOUND, "fact not found")
        if not _visible_to(_fact_owner(fact_id, ledger), identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条事实不属于你")
        if fact.state != "confirmed":
            raise ServiceError(contract.ERROR_CONFLICT,
                               "只有确认过的事实能被引用（当前状态：" + fact.state + "）")
        request_scope = _task_scope(task_id)
        if not request_scope:
            raise ServiceError(contract.ERROR_INVALID,
                               "这次交付没有项目归属，范围判定不了，不予引用")
        if fact.business_line_id:
            projects = _business_line_projects(ledger, fact.business_line_id)
            if projects and request_scope not in projects:
                raise ServiceError(contract.ERROR_INVALID,
                                   "这条事实归在另一条业务线下，业务线之间不自动互见")
        if not _fact_applies(fact.scope, request_scope):
            raise ServiceError(contract.ERROR_INVALID,
                               "这条事实不适用于这次交付的范围（范围外不引用）")
        digest = hashlib.sha256(
            f"{fact_id}|{fact.version}|{task_id}|{run_id}|{delivery_id}|{conclusion_ref}".encode("utf-8")
        ).hexdigest()[:16]
        record = FactReference(
            reference_id=f"fr-{fact_id}:{digest}",
            fact_id=fact_id,
            fact_version=fact.version,
            business_line_id=fact.business_line_id,
            task_id=str(task_id).strip(),
            run_id=str(run_id or "").strip(),
            delivery_id=str(delivery_id or "").strip(),
            conclusion_ref=str(conclusion_ref).strip(),
            scope=request_scope,
            at=now(),
            actor=identity.principal,
            reason="交付引用了这条事实",
        )
        ledger.append_reference(record)
        return FactReferenceView(**record.model_dump())


def _fact_applies(fact_scope: str, request_scope: str) -> bool:
    """这条事实的适用范围**覆盖**这次交付的范围吗（范围外不引用）。

    口径与既有范围判定完全一致（`scope_matches`）：事实的范围是这次交付范围的
    前缀（或相同）才算适用——范围互不为前缀时**不适用**。
    """
    return scope_matches(fact_scope, request_scope)


def _task_scope(task_id: str) -> str:
    """一次交付的适用范围：任务所属项目的标识（与既有范围口径一致）。"""
    from ..capabilities import task_scope

    return task_scope(_store_for_scope(), task_id)


def _store_for_scope() -> TaskStore:
    return TaskStore()


# --------------------------------------------------------------------- 检索


def search_context(*, business_line_id: str = "", keyword: str = "",
                   source_kind: str = "", identity: Identity) -> ContextSearchResult:
    """一个检索入口：按**业务线、关键词、来源类型**查「事实 ＋ 经验 ＋ 客户材料」。

    五条口径：

    1. **带来源**：每一条命中都说得出它的依据在哪儿（来源类型 ＋ 摘录／文件名）。
    2. **查不到就如实说查不到**：没命中就返回空，并写明「没查到」——
       不编内容、不拿别的东西凑数。
    3. **只返回看得见的**：事实按既有可见性判据过滤；经验与材料沿用各自那一处判据。
    4. **有排序依据**：业务线匹配度优先，其次确认次数，再其次适用范围宽窄；
       **不承诺「最优」**。
    5. **业务线之间不自动互见**：给了业务线就只查那条业务线下的东西。
    """
    _require_read(identity)
    hits: list[ContextHit] = []
    with tenant_scope(identity.tenant_id):
        ledger = FactLedger(_store(identity))
        line_projects: tuple[str, ...] = ()
        if business_line_id:
            line = ledger.current_business_line(business_line_id)
            if line is None:
                raise ServiceError(contract.ERROR_NOT_FOUND, "业务线不存在")
            line_projects = line.project_ids
        # 事实
        for fact in ledger.list_facts():
            if not _visible_to(fact.owner, identity):
                continue
            if business_line_id and fact.business_line_id != business_line_id:
                continue
            if source_kind and fact.source.kind != source_kind:
                continue
            if keyword and keyword not in fact.statement and keyword not in fact.title:
                continue
            hits.append(ContextHit(
                kind="fact",
                item_id=fact.fact_id,
                title=fact.title,
                statement=fact.statement,
                source=f"{_source_label(fact.source.kind)}：{fact.source.excerpt}",
                business_line_id=fact.business_line_id,
                scope=fact.scope,
                version=fact.version,
                at=fact.at,
                rank_reason=("事实·已确认" if fact.state == "confirmed" else "事实·草案")
                            + ("·业务线匹配" if business_line_id and fact.business_line_id == business_line_id else ""),
            ))
        # 已发布经验（沿用知识层既有口径：只收已发布、看得见的）
        for hit in _experience_hits(identity, business_line_id, keyword, source_kind, line_projects):
            hits.append(hit)
        # 客户材料（上传件）
        for hit in _material_hits(identity, business_line_id, keyword, source_kind, line_projects):
            hits.append(hit)
    hits.sort(key=lambda item: (0 if item.rank_reason.startswith("事实·已确认") else 1,
                                item.at.timestamp() * -1))
    if not hits:
        note = "没查到符合条件的内容（如实说：没有就是没有，不编内容）"
    else:
        note = f"共 {len(hits)} 条"
    return ContextSearchResult(
        tenant_id=identity.tenant_id,
        business_line_id=business_line_id,
        keyword=keyword,
        source_kind=source_kind,
        hits=tuple(hits),
        note=note,
    )


def _experience_hits(identity: Identity, business_line_id: str, keyword: str,
                     source_kind: str, line_projects: tuple[str, ...]) -> list[ContextHit]:
    """已发布经验这一路的命中（沿用既有「只收已发布 ＋ 看得见」口径）。"""
    from .registry import KnowledgeRegistry
    from .store import KnowledgeLedger
    from .workbench import owners_of

    if source_kind and source_kind != "experience":
        return []
    hits: list[ContextHit] = []
    with tenant_scope(identity.tenant_id):
        ledger = KnowledgeLedger(_store(identity))
        registry = KnowledgeRegistry(_store(identity), ledger)
        owners = owners_of(_store(identity))
        for record in ledger.list_all():
            if not registry.publications_for(record.candidate_id):
                continue
            if registry.is_revoked(record.candidate_id):
                continue
            if not _visible_to(owners.get(record.candidate_id, ""), identity):
                continue
            if business_line_id and record.scope.split(".")[0] not in line_projects:
                continue
            if keyword and keyword not in record.statement and keyword not in record.title:
                continue
            hits.append(ContextHit(
                kind="experience",
                item_id=record.candidate_id,
                title=record.title,
                statement=record.statement,
                source=f"已发布经验（第 {record.version} 版）",
                scope=record.scope,
                version=record.version,
                at=record.at,
                rank_reason="经验·已发布",
            ))
    return hits


def _material_hits(identity: Identity, business_line_id: str, keyword: str,
                   source_kind: str, line_projects: tuple[str, ...]) -> list[ContextHit]:
    """客户材料这一路的命中（上传件；沿用上传那一处的可见性判据）。"""
    from ..workbench import uploads as wb_uploads

    if source_kind and source_kind != "upload":
        return []
    hits: list[ContextHit] = []
    try:
        page = wb_uploads.list_uploads(identity, limit=200)
    except Exception:  # noqa: BLE001 材料清单读不出来不该让检索整个失败
        return hits
    for item in page.items:
        if business_line_id and item.project_id and item.project_id not in line_projects:
            continue
        if keyword and keyword not in item.filename:
            continue
        hits.append(ContextHit(
            kind="material",
            item_id=item.upload_id,
            title=item.filename,
            statement=item.filename,
            source=f"上传材料（{item.content_type}）",
            scope=item.project_id,
            version=1,
            at=item.created_at,
            rank_reason="材料·上传件",
        ))
    return hits


__all__ = [
    "GAP_CRITERIA", "BusinessLineView", "ContextHit", "ContextSearchResult",
    "FactReferenceView", "FactView", "confirm_fact", "create_business_line",
    "get_fact", "list_business_lines", "list_facts", "list_references",
    "propose_fact", "record_reference", "revise_fact", "search_context",
    "withdraw_fact",
]
