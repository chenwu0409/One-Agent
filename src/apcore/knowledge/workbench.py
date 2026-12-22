"""经验知识层的对外接口（M4 段 5／M4-T10）：读取视图、可见性判定与两个批准入口。

这是"将来有客户视图"的那一面：工作台（Electron）开工时只写界面，不改这里的契约。
本模块**只增不改**：不改既有知识层形状、不改既有 `/v3` 路径语义、不改判定读数。

六条纪律：

1. **归属从创建起就在。** 每条对外产出都带归属标识（租户 + 归属主体），
   归属进入读取路径的返回与过滤语义——不是界面层临时判定的东西。
2. **可见性在服务端判，判据只有一处**（`visible_to`）。客户端传入的身份标识
   不能作为授权依据；越权按既有错误码返回（403），**不返回空数据冒充"没有权限"**。
3. **默认最紧**：同一租户内默认"仅创建者可见"；带人批准权限的主体可见全部——
   人得能看见候选与已发布经验，才可能批准发布与撤回。
4. **两种视图、同一批接口**：`client`（默认，裁剪后）与 `internal`（完整）。
   裁剪规则集中定义（`INTERNAL_ONLY_FIELDS`），不散落在各接口的字段拼装里。
   内部旋钮（归属任务与运行的内部 ID、能力内部 ID、来源内部指针）不出现在对外视图。
5. **对外只表达业务口径**：状态是档位，范围是业务范围，批准留档是业务事实；
   不暴露模型名与参数、场景标识、预算档与单价、工具名与能力内部 ID。
6. **发布与撤回都落在人批准的位置上**：两个操作入口都要 `approve` 权限范围，
   请求体必须带批准留档（批准人／批准时间／依据），缺一直接拒；
   **撤回经批准后即时生效**（与 `KnowledgeRegistry.revoke` 同一口径）。

本模块**不产生界面证据**：M4 的验收不含界面，Electron 客户端属 M4 之后的包。
"""
from __future__ import annotations

from datetime import datetime

from .. import contract
from ..capabilities import experience_capability_id, task_scope
from ..records import Record
from ..service import ServiceError
from ..tasks.store import TaskStore
from ..tenancy import Identity, tenant_scope
from .candidates import CANDIDATE_KIND, CandidateApproval, CandidateRecord, CandidateSource, CandidateState
from .registry import (
    KnowledgeRegistry,
    PublicationRefused,
    RevocationRefused,
    TrialRefused,
    UseRefused,
)
from .sources import UnresolvableSource, latest_ended_run
from .store import KnowledgeLedger
from .trials import KnowledgeTrial, KnowledgeUse

#: 两种视图。`client` 是对外默认视图（裁剪后），`internal` 是完整视图。
VIEW_CLIENT = "client"
VIEW_INTERNAL = "internal"
VIEWS = (VIEW_CLIENT, VIEW_INTERNAL)

#: **对外视图里不出现的内部旋钮**（集中定义，裁剪规则不散落在各接口）。
#: 内部标识：归属任务与运行的内部 ID、能力内部 ID、来源内部指针。
#: 对外只表达业务口径：档位、范围、状态、条数、批准留档。
INTERNAL_ONLY_FIELDS = (
    "task_id",
    "source_kind",
    "source_ref",
    "capability_id",
    "validation_refs",
    "validation_task_ids",
    "validation_run_ids",
    "publication_ids",
    "revocation_ids",
    "adoption_ids",
)

#: 归属主体取"创建者"（候选的第一条记录的 actor）——它不随状态流转改变。
#: 第一版只有一个归属值：租户 + 归属主体。
OWNER_SOURCE = "creator"


class ApprovalView(Record):
    """人批准留档（批准人／批准时间／依据）——对外也是业务事实，不裁剪。"""

    approver: str
    approved_at: datetime
    basis: str


class KnowledgeCandidateView(Record):
    """一条经验候选的对外视图（`client`）。"""

    candidate_id: str
    title: str
    statement: str
    scope: str
    version: int
    state: CandidateState
    #: 归属标识：租户 + 归属主体（创建者）。
    owner: str
    tenant_id: str
    created_at: datetime
    updated_at: datetime
    published: bool
    revoked: bool
    revoked_at: datetime | None = None
    revoked_by: str | None = None
    validation_count: int = 0
    rejected_attempts: int = 0
    adoption_count: int = 0
    approval: ApprovalView | None = None


class KnowledgeCandidateInternalView(KnowledgeCandidateView):
    """完整视图（`internal`）：在对外视图之上补回内部标识。"""

    task_id: str
    source_kind: str
    source_ref: str
    capability_id: str
    validation_refs: tuple[str, ...] = ()
    validation_task_ids: tuple[str, ...] = ()
    validation_run_ids: tuple[str, ...] = ()
    publication_ids: tuple[str, ...] = ()
    revocation_ids: tuple[str, ...] = ()
    adoption_ids: tuple[str, ...] = ()


class KnowledgeExperienceView(Record):
    """一条已发布经验的对外视图（`client`）。"""

    candidate_id: str
    title: str
    statement: str
    scope: str
    version: int
    owner: str
    tenant_id: str
    published_at: datetime
    #: 现在是否可用（撤回之后不再可用；误撤回被撤销后重新可用）。
    available: bool
    revoked: bool
    revoked_at: datetime | None = None
    revoked_by: str | None = None
    validation_count: int = 0
    rejected_attempts: int = 0
    adoption_count: int = 0
    approval: ApprovalView | None = None


class KnowledgeExperienceInternalView(KnowledgeExperienceView):
    """完整视图（`internal`）：在对外视图之上补回内部标识。"""

    task_id: str
    source_kind: str
    source_ref: str
    capability_id: str
    publication_ids: tuple[str, ...] = ()
    validation_refs: tuple[str, ...] = ()
    validation_run_ids: tuple[str, ...] = ()
    revocation_ids: tuple[str, ...] = ()
    adoption_ids: tuple[str, ...] = ()


class KnowledgeRevocationView(Record):
    """一条撤回事件的对外视图。"""

    revocation_id: str
    candidate_id: str
    scope: str
    version: int
    #: 本次撤回取代了哪一次撤回（误撤回的撤销记录才填）。
    replaces: str = ""
    at: datetime
    actor: str
    reason: str
    approval: ApprovalView
    owner: str
    tenant_id: str


class KnowledgeAdoptionView(Record):
    """一条引用历史（"这次任务采用了它"）的对外视图。"""

    adoption_id: str
    candidate_id: str
    scope: str
    version: int
    at: datetime
    actor: str
    reason: str
    owner: str
    tenant_id: str


class KnowledgePublicationView(Record):
    """一条发布事件的对外视图（发布批准入口的返回）。"""

    publication_id: str
    candidate_id: str
    scope: str
    version: int
    at: datetime
    actor: str
    reason: str
    rejected_attempts: int
    approval: ApprovalView
    owner: str
    tenant_id: str


class KnowledgeTrialView(Record):
    """一次试用登记的对外视图（"把这条候选交给某个任务试试"）。"""

    trial_id: str
    candidate_id: str
    scope: str
    version: int
    #: 建议原文快照（交出去的就是这一份）。
    statement: str
    at: datetime
    actor: str
    reason: str


class KnowledgeUseView(Record):
    """一条试用采用事实的对外视图（"这次任务真的用上了它"）。"""

    use_id: str
    candidate_id: str
    scope: str
    version: int
    at: datetime
    actor: str
    reason: str


class KnowledgeCandidatePage(Record):
    items: tuple[KnowledgeCandidateView | KnowledgeCandidateInternalView, ...]
    next_cursor: str | None = None


class KnowledgeExperiencePage(Record):
    items: tuple[KnowledgeExperienceView | KnowledgeExperienceInternalView, ...]
    next_cursor: str | None = None


# --------------------------------------------------------------------- 可见性


def visible_to(owner: str, identity: Identity) -> bool:
    """**可见性判定的唯一入口**（转调 `workbench.ownership.visible_to`）。

    判据只有两条：

    1. 带人批准权限（`approve`）的主体可见全部——人得能看见候选与已发布经验，
       才可能批准发布与撤回；
    2. 否则**仅创建者可见**（默认最紧口径）。

    租户隔离不靠这里：租户作用域在存储层就是物理隔离的（每个租户一份任务库），
    跨租户根本读不到别人的记录。

    客户端传入的身份标识不能作为授权依据：入参里没有"我要看谁的"这种字段。

    工作台与多身份包·第一包起，**可见性的实现只有一处**
    （`src/apcore/workbench/ownership.py`）；这里的语义一字未改。
    """
    from ..workbench.ownership import visible_to as _visible_to

    return _visible_to(owner, identity)


def _require_view(view: str) -> str:
    if view not in VIEWS:
        raise ServiceError(contract.ERROR_INVALID,
                           f"view must be one of {VIEWS}: {view!r}")
    return view


def _internal(view: str) -> bool:
    return view == VIEW_INTERNAL


# --------------------------------------------------------------------- 内部工具


def _store(identity: Identity):
    """按租户作用域打开任务库（与既有门面同一套口径）。"""
    return tenant_scope(identity.tenant_id)


def _owners(store: TaskStore) -> dict[str, str]:
    """每条候选的归属主体（创建者＝第一条候选记录的 actor）。"""
    with store._connection() as conn:
        rows = conn.execute(
            "SELECT data FROM records WHERE kind=? ORDER BY id", (CANDIDATE_KIND,)
        ).fetchall()
    owners: dict[str, str] = {}
    for row in rows:
        record = CandidateRecord.model_validate_json(row[0])
        owners.setdefault(record.candidate_id, record.actor)
    return owners


def owners_of(store: TaskStore) -> dict[str, str]:
    """每条候选的归属主体（创建者＝第一条候选记录的 actor）。

    公开出来的理由：**资产目录（`knowledge/assets.py`）要用同一份归属口径**，
    不能另写一份「谁创建的」的判定。
    """
    return _owners(store)


def approval_view(approval: CandidateApproval | None) -> ApprovalView | None:
    """人批准留档的对外形态（批准人／批准时间／依据）。

    公开出来的理由同上：资产目录的移交导出件要带同一份批准留档。
    """
    return _approval_view(approval)


def require_view(view: str) -> str:
    """校验视图取值（非法值报既有错误码，不静默当成默认视图）。"""
    return _require_view(view)


def is_internal_view(view: str) -> bool:
    """这个视图是不是完整视图（内部旋钮不裁剪的那一种）。"""
    return _internal(view)


def _approval_view(approval: CandidateApproval | None) -> ApprovalView | None:
    if approval is None:
        return None
    return ApprovalView(approver=approval.approver, approved_at=approval.approved_at,
                        basis=approval.basis)


def _candidate_view(registry: KnowledgeRegistry, ledger: KnowledgeLedger,
                    record: CandidateRecord, owner: str, tenant_id: str,
                    *, internal: bool) -> KnowledgeCandidateView | KnowledgeCandidateInternalView:
    validations = registry.validations(record.candidate_id)
    publications = registry.publications_for(record.candidate_id)
    revocations = registry.revocations(record.candidate_id)
    effective = registry.effective_revocations(record.candidate_id)
    adoptions = registry.adoptions(record.candidate_id)
    history = ledger.history(record.candidate_id)
    latest_publication = publications[-1] if publications else None
    latest_revocation = effective[-1] if effective else None
    approval = None
    if latest_revocation is not None:
        approval = _approval_view(latest_revocation.approval)
    elif latest_publication is not None:
        approval = _approval_view(latest_publication.approval)
    base = KnowledgeCandidateView(
        candidate_id=record.candidate_id,
        title=record.title,
        statement=record.statement,
        scope=record.scope,
        version=record.version,
        state=record.state,
        owner=owner,
        tenant_id=tenant_id,
        created_at=history[0].at if history else record.at,
        updated_at=record.at,
        published=bool(publications),
        revoked=bool(effective),
        revoked_at=latest_revocation.at if latest_revocation else None,
        revoked_by=latest_revocation.approval.approver if latest_revocation else None,
        validation_count=len(validations),
        rejected_attempts=sum(1 for item in validations if item.verdict == "failed"),
        adoption_count=len(adoptions),
        approval=approval,
    )
    if not internal:
        return base
    return KnowledgeCandidateInternalView(
        **base.model_dump(),
        task_id=record.task_id,
        source_kind=record.source.kind,
        source_ref=record.source.ref,
        capability_id=experience_capability_id(record.candidate_id),
        validation_refs=tuple(item.validation_id for item in validations),
        validation_task_ids=tuple(item.task_id for item in validations),
        validation_run_ids=tuple(item.run_id for item in validations),
        publication_ids=tuple(item.publication_id for item in publications),
        revocation_ids=tuple(item.revocation_id for item in revocations),
        adoption_ids=tuple(item.adoption_id for item in adoptions),
    )


def _experience_view(registry: KnowledgeRegistry, ledger: KnowledgeLedger,
                     record: CandidateRecord, owner: str, tenant_id: str,
                     *, internal: bool) -> KnowledgeExperienceView | KnowledgeExperienceInternalView:
    publications = registry.publications_for(record.candidate_id)
    validations = registry.validations(record.candidate_id)
    revocations = registry.revocations(record.candidate_id)
    effective = registry.effective_revocations(record.candidate_id)
    adoptions = registry.adoptions(record.candidate_id)
    history = ledger.history(record.candidate_id)
    latest_publication = publications[-1] if publications else None
    latest_revocation = effective[-1] if effective else None
    base = KnowledgeExperienceView(
        candidate_id=record.candidate_id,
        title=record.title,
        statement=record.statement,
        scope=record.scope,
        version=record.version,
        owner=owner,
        tenant_id=tenant_id,
        published_at=latest_publication.at if latest_publication else record.at,
        available=not registry.is_revoked(record.candidate_id),
        revoked=bool(effective),
        revoked_at=latest_revocation.at if latest_revocation else None,
        revoked_by=latest_revocation.approval.approver if latest_revocation else None,
        validation_count=len(validations),
        rejected_attempts=sum(1 for item in validations if item.verdict == "failed"),
        adoption_count=len(adoptions),
        approval=_approval_view(latest_revocation.approval if latest_revocation
                                 else (latest_publication.approval if latest_publication else None)),
    )
    if not internal:
        return base
    return KnowledgeExperienceInternalView(
        **base.model_dump(),
        task_id=record.task_id,
        source_kind=record.source.kind,
        source_ref=record.source.ref,
        capability_id=experience_capability_id(record.candidate_id),
        publication_ids=tuple(item.publication_id for item in publications),
        validation_refs=tuple(item.validation_id for item in validations),
        validation_run_ids=tuple(item.run_id for item in validations),
        revocation_ids=tuple(item.revocation_id for item in revocations),
        adoption_ids=tuple(item.adoption_id for item in adoptions),
    )


def _page_cursor(items: list[str], limit: int) -> str | None:
    return items[-1] if len(items) >= limit else None


# --------------------------------------------------------------------- 读取入口


def list_candidates(identity: Identity, *, view: str = VIEW_CLIENT, limit: int = 50,
                    after: str | None = None) -> KnowledgeCandidatePage:
    """候选列表。列表只返回**调用方看得见**的条目（服务端过滤）。"""
    view = _require_view(view)
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")
    with _store(identity):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        owners = _owners(store)
        records = [record for record in ledger.list_all()
                   if after is None or record.candidate_id > after]
        visible = [record for record in records
                   if visible_to(owners.get(record.candidate_id, ""), identity)]
        items = [_candidate_view(registry, ledger, record,
                                 owners.get(record.candidate_id, ""), identity.tenant_id,
                                 internal=_internal(view))
                 for record in visible[:limit]]
        cursor = _page_cursor([record.candidate_id for record in visible[:limit]], limit)
    return KnowledgeCandidatePage(items=tuple(items), next_cursor=cursor)


def get_candidate(candidate_id: str, identity: Identity, *,
                  view: str = VIEW_CLIENT) -> KnowledgeCandidateView | KnowledgeCandidateInternalView:
    """候选详情。存在但调用方看不见 → 403（不返回空数据冒充"没有权限"）。"""
    view = _require_view(view)
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")
    with _store(identity):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        record = ledger.current(candidate_id)
        if record is None:
            raise ServiceError(contract.ERROR_NOT_FOUND, "candidate not found")
        owners = _owners(store)
        owner = owners.get(candidate_id, "")
        if not visible_to(owner, identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条候选不属于你")
        return _candidate_view(registry, ledger, record, owner, identity.tenant_id,
                               internal=_internal(view))


def list_experiences(identity: Identity, *, view: str = VIEW_CLIENT, limit: int = 50,
                     after: str | None = None) -> KnowledgeExperiencePage:
    """已发布经验列表（含已被撤回的：撤回只追加，历史要看得见）。"""
    view = _require_view(view)
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")
    with _store(identity):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        owners = _owners(store)
        published = [record for record in ledger.list_all()
                     if registry.publications_for(record.candidate_id)]
        records = [record for record in published
                   if after is None or record.candidate_id > after]
        visible = [record for record in records
                   if visible_to(owners.get(record.candidate_id, ""), identity)]
        items = [_experience_view(registry, ledger, record,
                                  owners.get(record.candidate_id, ""), identity.tenant_id,
                                  internal=_internal(view))
                 for record in visible[:limit]]
        cursor = _page_cursor([record.candidate_id for record in visible[:limit]], limit)
    return KnowledgeExperiencePage(items=tuple(items), next_cursor=cursor)


def get_experience(candidate_id: str, identity: Identity, *,
                   view: str = VIEW_CLIENT) -> KnowledgeExperienceView | KnowledgeExperienceInternalView:
    """已发布经验详情。"""
    view = _require_view(view)
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")
    with _store(identity):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        record = ledger.current(candidate_id)
        if record is None or not registry.publications_for(candidate_id):
            raise ServiceError(contract.ERROR_NOT_FOUND, "experience not found")
        owners = _owners(store)
        owner = owners.get(candidate_id, "")
        if not visible_to(owner, identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条经验不属于你")
        return _experience_view(registry, ledger, record, owner, identity.tenant_id,
                                internal=_internal(view))


def list_revocations(candidate_id: str, identity: Identity) -> tuple[KnowledgeRevocationView, ...]:
    """一条候选的撤回记录（按发生顺序）。"""
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")
    with _store(identity):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        record = ledger.current(candidate_id)
        if record is None:
            raise ServiceError(contract.ERROR_NOT_FOUND, "candidate not found")
        owners = _owners(store)
        owner = owners.get(candidate_id, "")
        if not visible_to(owner, identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条候选不属于你")
        return tuple(
            KnowledgeRevocationView(
                revocation_id=item.revocation_id,
                candidate_id=item.candidate_id,
                scope=item.scope,
                version=item.version,
                replaces=item.replaces,
                at=item.at,
                actor=item.actor,
                reason=item.reason,
                approval=_approval_view(item.approval),
                owner=owner,
                tenant_id=identity.tenant_id,
            )
            for item in registry.revocations(candidate_id)
        )


def list_adoptions(candidate_id: str, identity: Identity) -> tuple[KnowledgeAdoptionView, ...]:
    """一条候选的引用历史（撤回前的引用仍然查得到）。"""
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")
    with _store(identity):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        record = ledger.current(candidate_id)
        if record is None:
            raise ServiceError(contract.ERROR_NOT_FOUND, "candidate not found")
        owners = _owners(store)
        owner = owners.get(candidate_id, "")
        if not visible_to(owner, identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条候选不属于你")
        return tuple(
            KnowledgeAdoptionView(
                adoption_id=item.adoption_id,
                candidate_id=item.candidate_id,
                scope=item.scope,
                version=item.version,
                at=item.at,
                actor=item.actor,
                reason=item.reason,
                owner=owner,
                tenant_id=identity.tenant_id,
            )
            for item in registry.adoptions(candidate_id)
        )


def list_trials(candidate_id: str, identity: Identity) -> tuple[KnowledgeTrialView, ...]:
    """一条候选的试用登记（谁把它交给哪个任务试了）。"""
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")
    with _store(identity):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        record = ledger.current(candidate_id)
        if record is None:
            raise ServiceError(contract.ERROR_NOT_FOUND, "candidate not found")
        owners = _owners(store)
        owner = owners.get(candidate_id, "")
        if not visible_to(owner, identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条候选不属于你")
        return tuple(
            KnowledgeTrialView(
                trial_id=item.trial_id,
                candidate_id=item.candidate_id,
                scope=item.scope,
                version=item.version,
                statement=item.statement,
                at=item.at,
                actor=item.actor,
                reason=item.reason,
            )
            for item in registry.trials_for(candidate_id)
        )


def list_uses(candidate_id: str, identity: Identity) -> tuple[KnowledgeUseView, ...]:
    """一条候选的试用采用事实（这次任务真的用上了它）。"""
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")
    with _store(identity):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        record = ledger.current(candidate_id)
        if record is None:
            raise ServiceError(contract.ERROR_NOT_FOUND, "candidate not found")
        owners = _owners(store)
        owner = owners.get(candidate_id, "")
        if not visible_to(owner, identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条候选不属于你")
        return tuple(
            KnowledgeUseView(
                use_id=item.use_id,
                candidate_id=item.candidate_id,
                scope=item.scope,
                version=item.version,
                at=item.at,
                actor=item.actor,
                reason=item.reason,
            )
            for item in registry.uses_for(candidate_id)
        )


# --------------------------------------------------------------------- 操作入口


def _require_approver(identity: Identity) -> None:
    """发布与撤回都落在**人批准**的位置上。

    两条硬约束：

    1. 调用方必须有 `approve` 权限范围——模型与客户端的默认令牌没有这个范围，
       它们**触发不了**这两个入口；
    2. 请求体必须带批准留档（批准人／批准时间／依据）——接口不代替人做判断，
       缺留档直接拒。
    """
    if not identity.can(contract.SCOPE_APPROVE):
        raise ServiceError(contract.ERROR_FORBIDDEN,
                           "发布与撤回需要人批准权限（approve）")


def propose_candidate(*, task_id: str, title: str, statement: str,
                      source_kind: str = "run", source_ref: str = "",
                      identity: Identity) -> KnowledgeCandidateView:
    """提报入口：把一条做法提报成经验候选（**人工提报**，阶段二）。

    六条口径：

    1. **人工提报**：调用方要有人批准范围内的身份——模型与客户端的默认令牌
       触发不了（契约里的"人工提报"就是这一条，不新增自动提炼的授权面）；
    2. **来源要能追到已记录的事实**：追不到就**不入库**，并把这次失败写进
       已证伪清单（只追加）；
    3. **来源留空时由产品兜底**：取该任务**最近一次已结束**的运行——
       界面上不必让人去翻运行号；一个已结束的运行都找不到就拒收；
    4. **范围由产品算**：范围＝来源任务所属的项目；调用方不能自己写范围，
       范围写错会让它在别的任务里被误用；
    5. **提报只是候选**：不发布、不进能力目录、不带任何权限字段；
    6. **归属从创建起就在**：创建者就是调用方主体，别人默认看不见（可见性走
       既有判定）。
    """
    _require_approver(identity)
    if not title.strip() or not statement.strip():
        raise ServiceError(contract.ERROR_INVALID, "标题与做法都要填")
    with _store(identity):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        try:
            store.get_task(task_id)
        except Exception as exc:  # noqa: BLE001 任务不存在就是提报不了
            raise ServiceError(contract.ERROR_NOT_FOUND, "提报的来源任务不存在") from exc
        scope = task_scope(store, task_id)
        if not scope:
            raise ServiceError(contract.ERROR_INVALID,
                               "来源任务没有项目归属，提报的经验没有适用范围")
        kind = (source_kind or "run").strip()
        if kind not in {"run", "delivery", "decision", "refuted"}:
            raise ServiceError(contract.ERROR_INVALID, f"不认识的来源类型：{kind}")
        ref = (source_ref or "").strip()
        if not ref:
            # 来源留空 → 产品自己挑"这个任务最近做完的那一次"。
            ref = latest_ended_run(store, task_id)
            kind = "run"
            if not ref:
                raise ServiceError(
                    contract.ERROR_INVALID,
                    "来源要指得到已记录的事实：这个任务还没有已结束的运行")
        try:
            record = registry.propose(
                task_id=task_id, title=title.strip(), statement=statement.strip(),
                scope=scope, version=1,
                source=CandidateSource(kind=kind, ref=ref),
                actor=identity.principal or "local")
        except UnresolvableSource as exc:
            raise ServiceError(contract.ERROR_INVALID,
                               f"来源指不到已记录的事实：{exc}") from exc
        except ValueError as exc:
            raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc
        owners = _owners(store)
        owner = owners.get(record.candidate_id, identity.principal)
        return _candidate_view(registry, ledger, record, owner, identity.tenant_id,
                               internal=False)


def register_trial(candidate_id: str, *, task_id: str, reason: str,
                   identity: Identity) -> KnowledgeTrialView:
    """试用入口：把一条**未发布**的候选交给某个新任务试用（阶段二）。

    四条口径：

    1. **要人点头**：调用方要有人批准范围内的身份（同一个人的决定）；
    2. **交给哪个任务由人指明**：试用是显式指派，不是产品自己挑一条塞进去；
    3. **候选没发布、没撤回、范围要覆盖目标任务**：产品侧拒收就是拒收；
    4. **试用项不带任何权限字段**：能不能动手仍走既有授权网关。
    """
    _require_approver(identity)
    if not reason.strip():
        raise ServiceError(contract.ERROR_INVALID, "试用要写明为什么试这条")
    with _store(identity):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        owners = _owners(store)
        owner = owners.get(candidate_id, "")
        if not visible_to(owner, identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条候选不属于你")
        try:
            trial = registry.register_trial(
                candidate_id, task_id=task_id, actor=identity.principal or "local",
                reason=reason.strip())
        except LookupError as exc:
            raise ServiceError(contract.ERROR_NOT_FOUND, "candidate not found") from exc
        except TrialRefused as exc:
            raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
        return KnowledgeTrialView(
            trial_id=trial.trial_id,
            candidate_id=trial.candidate_id,
            scope=trial.scope,
            version=trial.version,
            statement=trial.statement,
            at=trial.at,
            actor=trial.actor,
            reason=trial.reason,
        )


def publish_candidate(candidate_id: str, *, approver: str, approved_at: datetime,
                      basis: str, reason: str,
                      identity: Identity) -> KnowledgePublicationView:
    """发布批准入口：把一条已评估的候选发布出去。"""
    _require_approver(identity)
    if not approver.strip() or not basis.strip() or not reason.strip():
        raise ServiceError(contract.ERROR_INVALID,
                           "发布需要批准留档（批准人／批准时间／依据）与理由")
    with _store(identity):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        try:
            publication = registry.publish(
                candidate_id,
                actor=approver,
                reason=reason,
                approval=CandidateApproval(approver=approver, approved_at=approved_at,
                                           basis=basis),
            )
        except LookupError as exc:
            raise ServiceError(contract.ERROR_NOT_FOUND, "candidate not found") from exc
        except PublicationRefused as exc:
            raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
        owners = _owners(store)
        owner = owners.get(candidate_id, "")
        if not visible_to(owner, identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条候选不属于你")
        return KnowledgePublicationView(
            publication_id=publication.publication_id,
            candidate_id=publication.candidate_id,
            scope=publication.scope,
            version=publication.version,
            at=publication.at,
            actor=publication.actor,
            reason=publication.reason,
            rejected_attempts=publication.rejected_attempts,
            approval=_approval_view(publication.approval),
            owner=owner,
            tenant_id=identity.tenant_id,
        )


def revoke_candidate(candidate_id: str, *, approver: str, approved_at: datetime,
                     basis: str, reason: str, counterexample_ref: str = "",
                     replaces: str = "", identity: Identity) -> KnowledgeRevocationView:
    """撤回入口：收回一条已发布的经验（**批准后即时生效**）。"""
    _require_approver(identity)
    if not approver.strip() or not basis.strip() or not reason.strip():
        raise ServiceError(contract.ERROR_INVALID,
                           "撤回需要批准留档（批准人／批准时间／依据）与理由")
    with _store(identity):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        try:
            revocation = registry.revoke(
                candidate_id,
                actor=approver,
                reason=reason,
                approval=CandidateApproval(approver=approver, approved_at=approved_at,
                                           basis=basis),
                counterexample_ref=counterexample_ref,
                replaces=replaces,
            )
        except LookupError as exc:
            raise ServiceError(contract.ERROR_NOT_FOUND, "candidate not found") from exc
        except RevocationRefused as exc:
            raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
        owners = _owners(store)
        owner = owners.get(candidate_id, "")
        if not visible_to(owner, identity):
            raise ServiceError(contract.ERROR_FORBIDDEN, "这条候选不属于你")
        return KnowledgeRevocationView(
            revocation_id=revocation.revocation_id,
            candidate_id=revocation.candidate_id,
            scope=revocation.scope,
            version=revocation.version,
            replaces=revocation.replaces,
            at=revocation.at,
            actor=revocation.actor,
            reason=revocation.reason,
            approval=_approval_view(revocation.approval),
            owner=owner,
            tenant_id=identity.tenant_id,
        )


__all__ = [
    "ApprovalView", "INTERNAL_ONLY_FIELDS", "KnowledgeAdoptionView",
    "KnowledgeCandidateInternalView", "KnowledgeCandidatePage", "KnowledgeCandidateView",
    "KnowledgeExperienceInternalView", "KnowledgeExperiencePage", "KnowledgeExperienceView",
    "KnowledgePublicationView", "KnowledgeRevocationView", "KnowledgeTrialView",
    "KnowledgeUseView", "OWNER_SOURCE", "VIEWS",
    "VIEW_CLIENT", "VIEW_INTERNAL", "approval_view", "get_candidate", "get_experience",
    "is_internal_view", "list_adoptions", "list_candidates", "list_experiences",
    "list_revocations", "list_trials", "list_uses", "owners_of", "propose_candidate",
    "publish_candidate", "register_trial", "require_view", "revoke_candidate",
    "visible_to",
]
