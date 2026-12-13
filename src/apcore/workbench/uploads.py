"""上传：同意凭据、归属、留存、撤回即删、删除回执、调取留痕。

这一层是"客户数据合规底座"。工作台要能上传客户材料，所以**在开放上传之前**
必须先把下面几条落实（IM-BOT-PLAN 0.8 §14、§14.5、§14.6；所有者 2026-12-10 批准的
"客户数据合规底座先于开放"）：

1. **上传与任务同等对待**：必须带归属（租户 + 企业 + 群 + 人）。
2. **同意凭据缺一即拒**：谁同意、依据什么、范围多大，三样都必须有；
   缺了就直接拒收——**不落文件、不落记录**。
3. **附件纳入在线留存 3 年**：留存期写进记录，到期可删。
4. **撤回即删**：撤回同意时删除原始文件，并留**删除回执**；
   回执分别记正文与附件的删除数量（消息正文不在本包范围内，
   正文数量如实记 0，不拿"没删"当"删了"）。
5. **同意与撤回记录长期保留**：数据删了，同意与撤回的记录必须留下，
   否则无法证明"当时删干净了"。
6. **调取留痕**：读原始内容是一次显式动作（谁、何时、读了哪一份），记入审计。
   视图裁剪不得让审计缺失。
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from pydantic import Field

from .. import audit, contract
from ..records import Record
from ..service import ServiceError
from ..tasks.store import TaskStore
from ..tenancy import Identity, tenant_home, tenant_scope
from .ownership import company_of, visible_to

#: 记录种类（沿用 `records` 表新增 kind，不改表结构）。
UPLOAD_KIND = "UploadedFile"
DELETION_KIND = "UploadDeletion"

#: 在线留存期：3 年（IM-BOT-PLAN §14.1 第 2 条：在线留存 3 年，到期可删除）。
RETENTION_YEARS = 3


class UploadConsent(Record):
    """同意凭据：谁同意、依据什么、范围多大。**三要素缺一即拒。**"""

    consented_by: str = Field(min_length=1)
    basis: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    consented_at: datetime


class UploadedFile(Record):
    """一份上传材料的事实（归属 + 同意凭据 + 留存期）。"""

    upload_id: str
    filename: str
    content_type: str = "application/octet-stream"
    size_bytes: int = Field(ge=0)
    #: 内容哈希（附件的可检索元数据之一）。
    sha256: str = ""
    tenant_id: str
    owner: str
    company_id: str
    group_id: str = ""
    task_id: str | None = None
    #: 归属项目（契约 v24 第 24.3 节）：空＝个人草稿（没挂到任何项目）。
    #: **这不是公开开关**——可见性仍按身份判定（见 `ownership.visible_to`）。
    project_id: str = ""
    created_at: datetime
    #: 留存到期时间（在线 3 年）。
    retention_until: datetime
    consent: UploadConsent


class UploadDeletion(Record):
    """删除回执（撤回即删）：删了什么类别、多少条、何时、谁触发。"""

    upload_id: str
    at: datetime
    actor: str
    reason: str
    #: 消息正文的删除数量（本包不删正文，如实记 0）。
    text_bodies_deleted: int = 0
    #: 附件的删除数量。
    attachments_deleted: int = 0
    #: 同意凭据与撤回记录长期保留，即使内容删了。
    consent_retained: bool = True


class UploadPage(Record):
    items: tuple[UploadedFile, ...]
    next_cursor: str | None = None


# --------------------------------------------------------------------- 工具


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _retention_until(created_at: datetime) -> datetime:
    try:
        return created_at.replace(year=created_at.year + RETENTION_YEARS)
    except ValueError:  # 2 月 29 日
        return created_at.replace(year=created_at.year + RETENTION_YEARS, day=28)


def _safe_name(filename: str) -> str:
    """文件名只留最后一段（不接受路径，也不接受穿越）。"""
    name = str(filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name or name in {".", ".."}:
        raise ServiceError(contract.ERROR_INVALID, "文件名不能为空")
    return name


def _upload_dir(tenant_id: str) -> Path:
    path = Path(tenant_home(tenant_id)) / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _store() -> TaskStore:
    return TaskStore()


def _put(conn, record: Record, kind: str, identity: str) -> None:
    conn.execute("INSERT INTO records VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                 (identity, kind, identity, record.model_dump_json()))


def _load(conn, identity: str, kind: str, model):
    row = conn.execute("SELECT data FROM records WHERE id=? AND kind=?", (identity, kind)).fetchone()
    if row is None:
        return None
    return model.model_validate_json(row[0])


def _all_uploads(store: TaskStore) -> list[UploadedFile]:
    with store._connection() as conn:
        rows = conn.execute("SELECT id,data FROM records WHERE kind=? ORDER BY id", (UPLOAD_KIND,)).fetchall()
    return [UploadedFile.model_validate_json(row[1]) for row in rows]


# --------------------------------------------------------------------- 入口


def create_upload(identity: Identity, *, filename: str, content: bytes,
                  consent: UploadConsent, content_type: str = "application/octet-stream",
                  group_id: str = "", task_id: str | None = None,
                  project_id: str = "") -> UploadedFile:
    """上传一份材料。

    **缺同意凭据直接拒**：三要素（谁同意／依据什么／范围多大）缺一，
    文件不落盘、记录不落库。归属由服务端从身份推导，客户端不能指定归属主体。

    **项目归属**（契约 v24 第 24.3 节）：可以挂到某个项目（挂的项目必须对调用方可见），
    也可以不挂——不挂就是"个人草稿"。**挂项目不等于公开**：可见性仍按身份判定。
    """
    if not identity.can(contract.SCOPE_RUN):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：run")
    if consent is None:
        raise ServiceError(contract.ERROR_INVALID, "上传必须带同意凭据（谁同意／依据什么／范围多大）")
    if task_id:
        # 挂到任务上时，那条任务必须是调用方看得见的——不能把材料挂到别人的事上。
        from ..tasks import service as task_service

        task_service.require_task_visible(task_id, identity)
    project_id = str(project_id or "").strip()
    if project_id:
        from .project_api import _visible_project

        _visible_project(project_id, identity)
    missing = [name for name, value in (("consented_by", consent.consented_by),
                                         ("basis", consent.basis),
                                         ("scope", consent.scope)) if not str(value or "").strip()]
    if missing:
        raise ServiceError(contract.ERROR_INVALID,
                           "同意凭据缺以下要素：" + "、".join(missing))
    name = _safe_name(filename)
    payload = bytes(content or b"")
    digest = hashlib.sha256(payload).hexdigest()
    upload_id = uuid4().hex
    created_at = _now()
    record = UploadedFile(
        upload_id=upload_id,
        filename=name,
        content_type=content_type or "application/octet-stream",
        size_bytes=len(payload),
        sha256=digest,
        tenant_id=identity.tenant_id,
        owner=identity.principal,
        company_id=company_of(identity.tenant_id),
        group_id=group_id or "",
        task_id=task_id,
        project_id=project_id,
        created_at=created_at,
        retention_until=_retention_until(created_at),
        consent=consent,
    )
    target = _upload_dir(identity.tenant_id) / upload_id
    target.mkdir(parents=True, exist_ok=True)
    (target / name).write_bytes(payload)
    with tenant_scope(identity.tenant_id):
        store = _store()
        with store._connection(write=True) as conn:
            _put(conn, record, UPLOAD_KIND, upload_id)
    audit.record("upload.created", tenant_id=identity.tenant_id,
                 upload_id=upload_id, filename=name, size_bytes=len(payload),
                 owner=record.owner, group_id=record.group_id,
                 consented_by=consent.consented_by, scope=consent.scope,
                 sha256=digest)
    return record


def list_uploads(identity: Identity, *, limit: int = 50, after: str | None = None,
                 project_id: str | None = None) -> UploadPage:
    """上传清单（服务端过滤：只返回调用方看得见的）。

    **按项目筛**（契约 v24 第 24.3 节）：给了 `project_id` 就只回这个项目下的材料；
    个人草稿（没挂项目）在不给筛选条件时一并列出——它是"我上传的"，不是"谁的"。
    """
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")
    with tenant_scope(identity.tenant_id):
        store = _store()
        records = [item for item in _all_uploads(store)
                   if after is None or item.upload_id > after]
    if project_id:
        records = [item for item in records if item.project_id == project_id]
    visible = [item for item in records if visible_to(item.owner, identity)]
    items = visible[:limit]
    # 游标口径与既有分页一致：**还有下一页才给游标**（下一页从本页最后一条之后接着取，
    # 看不见的条目不占位、也不把游标带偏）。
    cursor = items[-1].upload_id if items and len(visible) > limit else None
    return UploadPage(items=tuple(items), next_cursor=cursor)


def get_upload(identity: Identity, upload_id: str) -> UploadedFile:
    """取一份上传的事实。存在但看不见 → 403（不冒充"没有"）。"""
    if not identity.can(contract.SCOPE_READ):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：read")
    with tenant_scope(identity.tenant_id):
        store = _store()
        with store._connection() as conn:
            record = _load(conn, upload_id, UPLOAD_KIND, UploadedFile)
    if record is None:
        raise ServiceError(contract.ERROR_NOT_FOUND, "上传不存在")
    if not visible_to(record.owner, identity):
        raise ServiceError(contract.ERROR_FORBIDDEN, "这份上传不属于你")
    return record


def read_upload(identity: Identity, upload_id: str) -> bytes:
    """调取原始内容——**显式动作，留痕**（谁、何时、读了哪一份）。"""
    record = get_upload(identity, upload_id)
    path = _upload_dir(record.tenant_id) / record.upload_id / record.filename
    if not path.exists():
        raise ServiceError(contract.ERROR_NOT_FOUND, "文件内容已删除")
    payload = path.read_bytes()
    audit.record("upload.read", tenant_id=record.tenant_id,
                 upload_id=record.upload_id, filename=record.filename,
                 owner=record.owner, actor=identity.principal,
                 size_bytes=len(payload))
    return payload


def delete_upload(identity: Identity, upload_id: str, *, reason: str = "") -> UploadDeletion:
    """撤回即删：删除原始文件并留删除回执。

    回执**分别记正文与附件的删除数量**：本包只删附件，正文数量如实记 0；
    同意凭据与撤回记录长期保留。
    """
    if not identity.can(contract.SCOPE_RUN):
        raise ServiceError(contract.ERROR_FORBIDDEN, "缺少权限：run")
    record = get_upload(identity, upload_id)
    path = _upload_dir(record.tenant_id) / record.upload_id / record.filename
    attachments = 0
    if path.exists():
        path.unlink()
        attachments = 1
    folder = path.parent
    try:
        if folder.exists() and not any(folder.iterdir()):
            folder.rmdir()
    except OSError:  # noqa: BLE001 目录没删掉不算失败，内容已经删了
        pass
    deletion = UploadDeletion(
        upload_id=record.upload_id,
        at=_now(),
        actor=identity.principal,
        reason=reason or "撤回同意",
        text_bodies_deleted=0,
        attachments_deleted=attachments,
        consent_retained=True,
    )
    store = _store()
    with tenant_scope(identity.tenant_id):
        with store._connection(write=True) as conn:
            # **每张回执一个唯一 id**：撤回可能发生多次，回执必须逐张留下，
            # 不能用同一个 id 覆盖前一张（否则"撤回记录长期保留"不成立）。
            _put(conn, deletion, DELETION_KIND, f"{record.upload_id}:del:{uuid4().hex}")
    audit.record("upload.deleted", tenant_id=record.tenant_id,
                 upload_id=record.upload_id, filename=record.filename,
                 owner=record.owner, actor=identity.principal,
                 text_bodies_deleted=0, attachments_deleted=attachments,
                 reason=deletion.reason)
    return deletion


def deletions_of(identity: Identity, upload_id: str) -> tuple[UploadDeletion, ...]:
    """一份上传的删除回执（撤回记录长期保留，不随内容删除）。"""
    record = get_upload(identity, upload_id)
    with tenant_scope(identity.tenant_id):
        store = _store()
        with store._connection() as conn:
            rows = conn.execute("SELECT id,data FROM records WHERE kind=? AND id LIKE ?",
                                (DELETION_KIND, f"{record.upload_id}:del:%")).fetchall()
    # 按发生时间排序（id 是随机唯一串，不能拿它当时间序）。
    receipts = [UploadDeletion.model_validate_json(row[1]) for row in rows]
    return tuple(sorted(receipts, key=lambda item: item.at))


def retention_due(now: datetime | None = None) -> tuple[UploadedFile, ...]:
    """到期可删的上传（在线留存 3 年）。到期动作由治理流程触发，本包只报事实。"""
    moment = now or _now()
    store = _store()
    return tuple(item for item in _all_uploads(store) if item.retention_until <= moment)


__all__ = [
    "DELETION_KIND", "RETENTION_YEARS", "UPLOAD_KIND", "UploadConsent", "UploadDeletion",
    "UploadPage", "UploadedFile", "create_upload", "delete_upload", "deletions_of",
    "get_upload", "list_uploads", "read_upload", "retention_due",
]
