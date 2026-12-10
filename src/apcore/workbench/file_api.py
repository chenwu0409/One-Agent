"""Bounded project file preview and explicit one-file write proposals."""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import uuid
from pathlib import Path, PurePosixPath

from pydantic import Field

from .. import contract, projects, service
from ..execution.file_access import FileAccessDenied, check_project_path
from ..records import Record
from ..tenancy import Identity, require_scope, tenant_home
from .project_api import _visible_project

MAX_TEXT_BYTES = 256 * 1024


class FileItem(Record):
    name: str
    relative_path: str
    kind: str
    size_bytes: int | None = None


class FileList(Record):
    project_id: str
    relative_path: str
    items: tuple[FileItem, ...]


class FilePreview(Record):
    project_id: str
    relative_path: str
    content: str
    digest: str


class ProposeFileWrite(Record):
    client_request_id: str = Field(min_length=1, max_length=200)
    relative_path: str = Field(min_length=1, max_length=500)
    content: str = Field(max_length=MAX_TEXT_BYTES)
    expected_digest: str = Field(pattern=r"^(?:[0-9a-f]{64})?$")


class FileWriteProposal(Record):
    proposal_id: str
    project_id: str
    relative_path: str
    expected_digest: str
    new_digest: str
    diff: str
    status: str


class FileWriteReceipt(Record):
    proposal_id: str
    project_id: str
    relative_path: str
    digest: str
    status: str


def _root(project_id: str, identity: Identity) -> Path:
    require_scope(identity, contract.SCOPE_READ)
    project = _visible_project(project_id, identity)
    if not project.root:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "项目未绑定本地目录")
    if not identity.local:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "本地目录只能经同机服务访问")
    root = Path(project.root).resolve()
    if not root.is_dir():
        raise service.ServiceError(contract.ERROR_CONFLICT, "项目目录不可用")
    return root


def _target(root: Path, raw: str, *, write: bool = False) -> tuple[Path, str]:
    name = str(raw or "").replace("\\", "/")
    relative = PurePosixPath(name)
    if relative.is_absolute() or ":" in name or any(part in ("..", "") for part in relative.parts):
        raise service.ServiceError(contract.ERROR_INVALID, "路径必须是项目内相对路径")
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise service.ServiceError(contract.ERROR_FORBIDDEN, "符号链接不可用于项目文件操作")
    target = cursor.resolve()
    if not target.is_relative_to(root):
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "路径超出项目目录")
    try:
        check_project_path(target, write=write)
    except FileAccessDenied as exc:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, exc.reason_code) from exc
    return target, str(relative) if name else ""


def list_files(project_id: str, identity: Identity, relative_path: str = "") -> FileList:
    root = _root(project_id, identity)
    folder, rel = _target(root, relative_path)
    if not folder.is_dir():
        raise service.ServiceError(contract.ERROR_NOT_FOUND, "目录不存在")
    items: list[FileItem] = []
    for entry in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
        if entry.is_symlink():
            continue
        try:
            check_project_path(entry)
        except FileAccessDenied:
            continue
        if not entry.is_dir() and not entry.is_file():
            continue
        item_path = f"{rel}/{entry.name}" if rel else entry.name
        items.append(FileItem(
            name=entry.name, relative_path=item_path,
            kind="directory" if entry.is_dir() else "file",
            size_bytes=None if entry.is_dir() else entry.stat().st_size,
        ))
    return FileList(project_id=project_id, relative_path=rel, items=tuple(items))


def _read_text(path: Path) -> tuple[str, str]:
    if not path.exists():
        return "", ""
    if not path.is_file() or path.stat().st_size > MAX_TEXT_BYTES:
        raise service.ServiceError(contract.ERROR_INVALID, "仅支持不超过 256 KB 的文本文件")
    content = path.read_bytes()
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise service.ServiceError(contract.ERROR_INVALID, "仅支持 UTF-8 文本文件") from exc
    return text, hashlib.sha256(content).hexdigest()


def preview_file(project_id: str, relative_path: str, identity: Identity) -> FilePreview:
    root = _root(project_id, identity)
    target, rel = _target(root, relative_path)
    if not rel or not target.is_file():
        raise service.ServiceError(contract.ERROR_NOT_FOUND, "文件不存在")
    content, digest = _read_text(target)
    return FilePreview(project_id=project_id, relative_path=rel, content=content, digest=digest)


def _ledger(identity: Identity) -> Path:
    path = tenant_home(identity.tenant_id) / "state" / "workbench_file_proposals.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _load(path: Path) -> dict:
    if not path.exists():
        return {"proposals": {}, "requests": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def _save(path: Path, data: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def _view(record: dict) -> FileWriteProposal:
    return FileWriteProposal(**{key: record[key] for key in (
        "proposal_id", "project_id", "relative_path", "expected_digest",
        "new_digest", "diff", "status",
    )})


def propose_write(project_id: str, body: ProposeFileWrite, identity: Identity) -> FileWriteProposal:
    require_scope(identity, contract.SCOPE_RUN)
    root = _root(project_id, identity)
    target, rel = _target(root, body.relative_path, write=True)
    if not rel or target.is_dir() or not target.parent.is_dir():
        raise service.ServiceError(contract.ERROR_INVALID, "目标必须是现有目录下的文件")
    old_text, old_digest = _read_text(target)
    if old_digest != body.expected_digest:
        raise service.ServiceError(contract.ERROR_CONFLICT, "文件版本已改变，请重新预览")
    new_digest = hashlib.sha256(body.content.encode("utf-8")).hexdigest()
    diff = "".join(difflib.unified_diff(
        old_text.splitlines(keepends=True), body.content.splitlines(keepends=True),
        fromfile=f"a/{rel}", tofile=f"b/{rel}",
    ))
    path = _ledger(identity)
    with projects._LOCK, projects._FileLock(projects._lock_path(path)):
        data = _load(path)
        request_key = f"{identity.principal}:{body.client_request_id}"
        previous = data["requests"].get(request_key)
        if previous:
            record = data["proposals"].get(previous)
            if record is None or record["project_id"] != project_id or record["relative_path"] != rel or record["expected_digest"] != body.expected_digest or record["new_digest"] != new_digest:
                raise service.ServiceError(contract.ERROR_CONFLICT, "同一请求编号的写入内容已变化")
            return _view(record)
        proposal_id = f"file-{uuid.uuid4().hex}"
        record = {
            "proposal_id": proposal_id, "project_id": project_id,
            "relative_path": rel, "owner": identity.principal,
            "expected_digest": old_digest, "new_digest": new_digest,
            "content": body.content, "diff": diff, "status": "proposed",
        }
        data["proposals"][proposal_id] = record
        data["requests"][request_key] = proposal_id
        _save(path, data)
    return _view(record)


def get_proposal(proposal_id: str, identity: Identity) -> FileWriteProposal:
    require_scope(identity, contract.SCOPE_READ)
    path = _ledger(identity)
    with projects._LOCK, projects._FileLock(projects._lock_path(path)):
        record = _load(path)["proposals"].get(proposal_id)
    if record is None:
        raise service.ServiceError(contract.ERROR_NOT_FOUND, "写入提案不存在")
    _visible_project(record["project_id"], identity)
    from .ownership import require_visible
    require_visible(record["owner"], identity, "写入提案不属于你")
    return _view(record)


def apply_write(proposal_id: str, identity: Identity) -> FileWriteReceipt:
    require_scope(identity, contract.SCOPE_RUN)
    path = _ledger(identity)
    with projects._LOCK, projects._FileLock(projects._lock_path(path)):
        data = _load(path)
        record = data["proposals"].get(proposal_id)
        if record is None:
            raise service.ServiceError(contract.ERROR_NOT_FOUND, "写入提案不存在")
        from .ownership import require_visible
        require_visible(record["owner"], identity, "写入提案不属于你")
        root = _root(record["project_id"], identity)
        target, rel = _target(root, record["relative_path"], write=True)
        if record["status"] == "applied":
            return FileWriteReceipt(
                proposal_id=proposal_id, project_id=record["project_id"],
                relative_path=rel, digest=record["new_digest"], status="applied",
            )
        _, actual_digest = _read_text(target)
        if actual_digest == record["new_digest"]:
            # Crash after filesystem replace, before ledger update.
            record["status"] = "applied"
            _save(path, data)
        elif actual_digest != record["expected_digest"]:
            raise service.ServiceError(contract.ERROR_CONFLICT, "文件版本已改变，未写入")
        else:
            temporary = target.with_name(f".oneagent-{uuid.uuid4().hex}.tmp")
            try:
                with temporary.open("xb") as stream:
                    stream.write(record["content"].encode("utf-8"))
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
            record["status"] = "applied"
            _save(path, data)
    return FileWriteReceipt(
        proposal_id=proposal_id, project_id=record["project_id"],
        relative_path=rel, digest=record["new_digest"], status="applied",
    )
