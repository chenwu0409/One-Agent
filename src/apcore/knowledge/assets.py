"""经验资产目录与移交导出（E1 阶段一）。

这一层把「已发布经验」变成**企业可查、可引用、可移交的资产目录**：

- **按项目归集**（所有者 2026-12-22 裁决①）：项目是既有事实源（`projects.json` 台账），
  经验条目的归属位置取它**适用范围的根段**——范围本来就是点分路径，生产上以项目编号起头；
  一条经验适用多个范围（``+`` 分隔）时，它在每个相关项目下都出现一次，
  但**总量按条目去重**计数，不重复计数。
- **业务线先留位**（裁决①）：本版**不新建业务线实体**，也**不在接口里预留恒空字段**
  （不出现永远为空的值＝不制造假事实）。等队列第 1 项的企业上下文底座立起来再在这里加一层。
- **内外两种视图**：裁剪规则沿用 `workbench.INTERNAL_ONLY_FIELDS`——对外视图不带
  归属任务、来源指针、能力内部 ID、发布/验证事件号这些内部旋钮。
- **可见性只有一处判据**：`workbench.ownership.visible_to`（默认最紧：同租户仅创建者可见，
  带人批准权限者可见全部）。目录与导出都在服务端过滤，**不返回空数据冒充「没有权限」**。
- **移交导出只出对外口径**：逐条带内容摘要（`content_digest`），整体再带一份目录摘要
  （`catalog_digest`），对方拿到就能核对内容没被改过。导出不放宽可见性。

三条纪律：

1. **目录只收录已发布经验**（含已撤回者——历史要看得见，但标着「现在不可用」）；
   候选不进目录。
2. **目录与导出都是只读**：不改任何既有知识记录，不改既有 `/v3` 路径语义，
   不反查也不改写判定读数（读数仍是产品侧唯一事实源）。
3. **可用性由产品判**：撤回过的条目在目录里仍然在，但 ``available`` 为假——
   「在目录里」不等于「现在可用」。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from .. import contract
from ..projects import list_projects
from ..records import Record
from ..service import ServiceError
from ..tenancy import Identity, tenant_scope
from ..tasks.store import TaskStore
from .candidates import CandidateRecord
from .registry import KnowledgeRegistry
from .store import KnowledgeLedger

#: 导出件的版本号（格式变了就升）。
EXPORT_VERSION = 1


def _digest(payload: object) -> str:
    """一份内容的摘要：键排序、无多余空白、UTF-8 编码后取 sha256。

    摘要算的是**规范化后的内容**——对方拿同一份内容重算，能对上就说明没被改过。
    """
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class KnowledgeAssetView(Record):
    """一条已发布经验在目录里的对外形态（`client`）。"""

    candidate_id: str
    title: str
    statement: str
    #: 适用范围（点分路径；多范围用 ``+`` 分隔）——原样透出，不裁剪。
    scope: str
    version: int
    owner: str
    tenant_id: str
    published_at: datetime
    #: 现在是否可用（撤回之后为假；误撤回被撤销后重新可用）。
    available: bool
    revoked: bool
    revoked_at: datetime | None = None
    revoked_by: str | None = None
    validation_count: int = 0
    rejected_attempts: int = 0
    adoption_count: int = 0
    approval: dict | None = None
    #: 归集位置：它涉及的每一个项目编号（适用范围每一段的根段）。
    project_ids: tuple[str, ...] = ()
    #: 首个项目编号（多范围时的主位置）与它的项目名（台账里查不到就留空，不猜）。
    project_id: str = ""
    project_name: str = ""


class KnowledgeAssetInternalView(KnowledgeAssetView):
    """完整形态（`internal`）：在对外形态之上补回内部标识。"""

    task_id: str
    source_kind: str
    source_ref: str
    capability_id: str
    publication_ids: tuple[str, ...] = ()
    validation_refs: tuple[str, ...] = ()
    validation_run_ids: tuple[str, ...] = ()
    revocation_ids: tuple[str, ...] = ()
    adoption_ids: tuple[str, ...] = ()


class KnowledgeAssetGroup(Record):
    """一个项目下的资产条目。"""

    project_id: str
    project_name: str
    count: int
    items: tuple[KnowledgeAssetView | KnowledgeAssetInternalView, ...] = ()


class KnowledgeAssetCatalog(Record):
    """经验资产目录（按项目归集）。"""

    tenant_id: str
    #: 去重后的条目总数（同一经验出现在多个项目下也只算一条）。
    total: int
    projects: tuple[KnowledgeAssetGroup, ...] = ()


class KnowledgeAssetExportEntry(Record):
    """移交导出件里的一条经验（只出对外口径）。"""

    candidate_id: str
    title: str
    statement: str
    scope: str
    version: int
    published_at: datetime
    available: bool
    revoked: bool
    validation_count: int
    rejected_attempts: int
    adoption_count: int
    approval: dict | None = None
    project_ids: tuple[str, ...] = ()
    project_id: str = ""
    project_name: str = ""
    #: 本条内容的摘要（对方重算能对上＝内容没被改过）。
    content_digest: str


class KnowledgeAssetExport(Record):
    """移交导出件：条目 + 逐条摘要 + 一份整体摘要。"""

    schema_version: int
    generated_at: datetime
    tenant_id: str
    entries: tuple[KnowledgeAssetExportEntry, ...] = ()
    #: 整体摘要（由逐条摘要按顺序串起来再算）。
    catalog_digest: str = ""


def scope_roots(scope: str) -> tuple[str, ...]:
    """适用范围涉及的归集根段（点分路径的根段；多范围逐段各取一个）。

    ``project.alpha.report`` → ``("project",)``；``a.b+c.d`` → ``("a", "c")``。
    """
    roots: list[str] = []
    for part in str(scope or "").split("+"):
        root = part.strip().split(".")[0].strip()
        if root and root not in roots:
            roots.append(root)
    return tuple(roots)


def _project_names(tenant_id: str) -> dict[str, str]:
    """项目编号 → 项目名（台账里查不到就查不到，名字留空，不猜）。"""
    try:
        items = list_projects(tenant_id=tenant_id)
    except Exception:  # noqa: BLE001 台账坏了不该让目录整个读不出来
        return {}
    return {item.id: item.name for item in items}


def _approval_payload(registry: KnowledgeRegistry, candidate_id: str) -> dict | None:
    """人批准留档（批准人／批准时间／依据）——对外也是业务事实，不裁剪。"""
    from .workbench import approval_view

    revocations = registry.effective_revocations(candidate_id)
    publications = registry.publications_for(candidate_id)
    approval = None
    if revocations:
        approval = revocations[-1].approval
    elif publications:
        approval = publications[-1].approval
    view = approval_view(approval)
    if view is None:
        return None
    return view.model_dump(mode="json")


def _asset_entry(registry: KnowledgeRegistry, record: CandidateRecord, owner: str,
                 tenant_id: str, names: dict[str, str], *,
                 internal: bool) -> KnowledgeAssetView | KnowledgeAssetInternalView:
    """一条已发布经验的目录条目。

    字段口径与既有的「已发布经验」视图一致（同一套可用性判定、同一套批准留档），
    这里只多带归集位置（涉及的项目编号与项目名）。
    """
    publications = registry.publications_for(record.candidate_id)
    validations = registry.validations(record.candidate_id)
    revocations = registry.revocations(record.candidate_id)
    effective = registry.effective_revocations(record.candidate_id)
    adoptions = registry.adoptions(record.candidate_id)
    latest_publication = publications[-1] if publications else None
    latest_revocation = effective[-1] if effective else None
    roots = scope_roots(record.scope)
    primary = roots[0] if roots else ""
    base = KnowledgeAssetView(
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
        approval=_approval_payload(registry, record.candidate_id),
        project_ids=roots,
        project_id=primary,
        project_name=names.get(primary, ""),
    )
    if not internal:
        return base
    return KnowledgeAssetInternalView(
        **base.model_dump(),
        task_id=record.task_id,
        source_kind=record.source.kind,
        source_ref=record.source.ref,
        capability_id=f"experience_{record.candidate_id}",
        publication_ids=tuple(item.publication_id for item in publications),
        validation_refs=tuple(item.validation_id for item in validations),
        validation_run_ids=tuple(item.run_id for item in validations),
        revocation_ids=tuple(item.revocation_id for item in revocations),
        adoption_ids=tuple(item.adoption_id for item in adoptions),
    )


def _visible_assets(identity: Identity, *, internal: bool,
                    limit: int) -> tuple[list[KnowledgeAssetView | KnowledgeAssetInternalView],
                                        dict[str, str]]:
    """目录里的条目：只收已发布经验，且只含调用方**看得见**的（服务端过滤）。

    「看得见」的判据只有一处（`ownership.visible_to`）：默认最紧——同租户内仅创建者可见，
    带人批准权限的主体可见全部。

    返回值第二项是**项目号 → 项目名**的台账快照（查不到的名字不猜，留空）。
    """
    from .workbench import owners_of, visible_to

    with tenant_scope(identity.tenant_id):
        store = TaskStore()
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        owners = owners_of(store)
        names = _project_names(identity.tenant_id)
        items: list[KnowledgeAssetView | KnowledgeAssetInternalView] = []
        for record in ledger.list_all():
            if not registry.publications_for(record.candidate_id):
                continue
            owner = owners.get(record.candidate_id, "")
            if not visible_to(owner, identity):
                continue
            items.append(_asset_entry(registry, record, owner, identity.tenant_id,
                                      names, internal=internal))
            if len(items) >= limit:
                break
    return items, names


def list_assets(identity: Identity, *, view: str = "client",
                limit: int = 200) -> KnowledgeAssetCatalog:
    """经验资产目录：按项目归集的已发布经验。

    四条口径：

    1. **只收已发布经验**：候选不进目录；
    2. **按项目归集**：归集位置取适用范围的根段；台账里查不到项目名就留空，不猜；
    3. **已撤回的仍在目录里**，但标着「现在不可用」——历史要看得见，
       「在目录里」不等于「现在可用」；
    4. **可见性在服务端判**：只返回调用方有权看的条目，不返回空数据冒充「没有权限」。
    """
    from .workbench import is_internal_view, require_view

    view = require_view(view)
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")
    items, names = _visible_assets(identity, internal=is_internal_view(view), limit=limit)
    groups: dict[str, list[KnowledgeAssetView | KnowledgeAssetInternalView]] = {}
    for item in items:
        for project_id in (item.project_ids or (item.project_id,)):
            groups.setdefault(project_id, []).append(item)
    ordered = tuple(
        KnowledgeAssetGroup(project_id=key,
                            project_name=names.get(key, ""),
                            count=len(groups[key]),
                            items=tuple(groups[key]))
        for key in sorted(groups))
    return KnowledgeAssetCatalog(tenant_id=identity.tenant_id, total=len(items),
                                 projects=ordered)


def entry_payload(entry: KnowledgeAssetExportEntry) -> dict:
    """导出件里一条经验的**规范化内容**（摘要算的就是它，不含摘要字段本身）。

    口径：键排序、无多余空白、UTF-8 编码后取 sha256。
    对方拿**收到的 JSON**去掉 ``content_digest`` 字段，按同一口径重算，能对上就说明没被改过。
    """
    payload = entry.model_dump(mode="json")
    payload.pop("content_digest", None)
    return payload


def content_digest(payload: dict) -> str:
    """一份内容的摘要（公开口径：对方按同一算法重算）。"""
    return _digest(payload)


def catalog_digest(digests: list[str] | tuple[str, ...]) -> str:
    """整份目录的摘要（由逐条摘要按顺序串起来再算）。"""
    return _digest({"entries": list(digests)})


def export_assets(identity: Identity) -> KnowledgeAssetExport:
    """移交导出件：对方拿到就能核对内容没被改过。

    口径：

    1. **只出对外口径**：不带归属任务、来源指针、能力内部 ID 这些内部旋钮；
    2. **逐条摘要 ＋ 一份整体摘要**：整体摘要由逐条摘要按顺序串起来再算；
    3. **只含调用方看得见的条目**：导出不放宽可见性；
    4. **只读**：不改任何既有知识记录。
    """
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")
    items, _names = _visible_assets(identity, internal=False, limit=100000)
    entries: list[KnowledgeAssetExportEntry] = []
    for item in items:
        entry = KnowledgeAssetExportEntry(
            candidate_id=item.candidate_id,
            title=item.title,
            statement=item.statement,
            scope=item.scope,
            version=item.version,
            published_at=item.published_at,
            available=item.available,
            revoked=item.revoked,
            validation_count=item.validation_count,
            rejected_attempts=item.rejected_attempts,
            adoption_count=item.adoption_count,
            approval=item.approval,
            project_ids=item.project_ids,
            project_id=item.project_id,
            project_name=item.project_name,
            content_digest="",
        )
        entries.append(entry.model_copy(
            update={"content_digest": content_digest(entry_payload(entry))}))
    return KnowledgeAssetExport(
        schema_version=EXPORT_VERSION,
        generated_at=datetime.now(timezone.utc),
        tenant_id=identity.tenant_id,
        entries=tuple(entries),
        catalog_digest=catalog_digest([item.content_digest for item in entries]),
    )


__all__ = [
    "EXPORT_VERSION", "KnowledgeAssetCatalog", "KnowledgeAssetExport",
    "KnowledgeAssetExportEntry", "KnowledgeAssetGroup",
    "KnowledgeAssetInternalView", "KnowledgeAssetView", "catalog_digest",
    "content_digest", "entry_payload", "export_assets", "list_assets", "scope_roots",
]
