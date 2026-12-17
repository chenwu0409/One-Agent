"""项目台账：把"一段本地目录"登记成一个项目，对话与 Coding 都在项目里进行。

为什么需要这一层：之前系统只有一个固定的工作根（仓库本身），
所有工具读写都被钉死在那儿——想换个目录干活做不到。
现在项目是台账里的一条记录：**一段本地目录 + 一个名字**。
对话绑定项目（thread → project），工具的读写根就跟着项目走。

三条口径：

1. **目录必须真实存在**。登记时解析成绝对路径并确认是目录，
   不替主人猜路径、也不自动创建目录——建错了目录是主人自己的事。
2. **一个对话只属于一个项目**。第一次进对话时绑定，之后沿用；
   换项目要另起一条对话，不许把一条对话的项目偷偷改掉。
3. **项目目录就是工具能碰到的边界**。项目内的读写、命令都落在它里面，
   越界的路径照样拒（见 `tools.py` 的路径护栏）。

台账落在租户自己的目录里（`<租户目录>/state/projects.json`），
跟预授权台账一样跨进程加锁：两个人同时登记，不能把彼此的记录冲掉。
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

STATE_FILE = "projects.json"
LOCK_SUFFIX = ".lock"

_LOCK = threading.RLock()


class ProjectError(ValueError):
    """项目登记不合规（目录不存在、不是目录、名字缺失等）。"""


@dataclass
class Project:
    """一个项目：一段本地目录。"""

    id: str
    name: str
    root: str
    owner: str = ""
    created_at: str = ""
    note: str = ""
    # 有多少条对话绑在这个项目上（统计用，不参与判定）
    threads: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "root": self.root,
            "owner": self.owner,
            "created_at": self.created_at,
            "note": self.note,
            "threads": self.threads,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Project":
        data = raw if isinstance(raw, dict) else {}
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            root=str(data.get("root", "")),
            owner=str(data.get("owner", "")),
            created_at=str(data.get("created_at", "")),
            note=str(data.get("note", "")),
            threads=int(data.get("threads", 0) or 0),
        )


# --------------------------------------------------------------------------
# 台账落盘（跨进程）
# --------------------------------------------------------------------------


def ledger_path(tenant_id: str | None = None) -> Path:
    """台账位置（租户自己的目录里）。"""
    from .tenancy import tenant_home

    path = tenant_home(tenant_id) / "state" / STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


class _FileLock:
    """跨进程的文件锁（Windows 用 msvcrt，POSIX 用 fcntl）。

    进程死了锁自动释放，不会像"建一个 .lock 文件"那样留下死锁。
    """

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._fd: int | None = None

    def __enter__(self) -> "_FileLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fd = os.open(str(self.path), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if os.fstat(self._fd).st_size == 0:
                os.write(self._fd, b"\0")
            os.lseek(self._fd, 0, os.SEEK_SET)
            deadline = time.monotonic() + 30.0
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt

                        msvcrt.locking(self._fd, msvcrt.LK_NBLCK, 1)
                    else:  # pragma: no cover - 本机是 Windows
                        import fcntl

                        fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(0.02)
        except BaseException:
            self._close()
            raise
        return self

    def __exit__(self, *exc: Any) -> None:
        self._close()

    def _close(self) -> None:
        if self._fd is None:
            return
        try:
            os.lseek(self._fd, 0, os.SEEK_SET)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
            else:  # pragma: no cover - 本机是 Windows
                import fcntl

                fcntl.flock(self._fd, fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None


def _lock_path(path: Path) -> Path:
    return path.with_name(path.name + LOCK_SUFFIX)


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"version": 1, "projects": [], "threads": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "projects": [], "threads": {}}
    if not isinstance(raw, dict):
        return {"version": 1, "projects": [], "threads": {}}
    raw.setdefault("version", 1)
    raw.setdefault("projects", [])
    raw.setdefault("threads", {})
    if not isinstance(raw["threads"], dict):
        raw["threads"] = {}
    return raw


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _stamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


# --------------------------------------------------------------------------
# 登记 / 查询 / 绑定
# --------------------------------------------------------------------------


def _normalize_root(raw: str) -> str:
    """把目录解析成绝对路径，并确认它真实存在、确实是目录。

    不自动创建目录：主人写错路径时，创建一个空目录只会把错误藏起来。
    """
    text = str(raw or "").strip()
    if not text:
        raise ProjectError("缺目录：这个项目要在哪一段目录里干活，得写清楚")
    path = Path(text).expanduser()
    try:
        resolved = path.resolve()
    except OSError as exc:  # pragma: no cover - 极少见的路径错误
        raise ProjectError(f"目录读不出来：{text}（{exc}）") from exc
    if not resolved.exists():
        raise ProjectError(f"目录不存在：{resolved}")
    if not resolved.is_dir():
        raise ProjectError(f"这不是目录：{resolved}")
    return str(resolved)


def create_project(
    *,
    name: str,
    root: str,
    note: str = "",
    project_id: str = "",
    tenant_id: str | None = None,
    path: Path | None = None,
    owner: str = "",
    allow_unbound: bool = False,
    client_request_id: str = "",
) -> Project:
    """登记一个项目（名字 + 一段本地目录）。"""
    label = str(name or "").strip()
    if not label:
        raise ProjectError("缺名字：这个项目叫什么，得写清楚")
    resolved = _normalize_root(root) if str(root or "").strip() else ""
    if not resolved and not allow_unbound:
        raise ProjectError("缺目录：这个项目要在哪一段目录里干活，得写清楚")

    target = path or ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(target)):
        data = _read(target)
        items = [Project.from_dict(p) for p in data.get("projects", [])]
        request_key = f"{owner}:{client_request_id}" if client_request_id else ""
        requests = data.get("project_requests", {}) or {}
        if request_key and request_key in requests:
            previous = requests[request_key]
            if previous.get("name") != label or previous.get("root") != resolved or previous.get("note") != str(note or ""):
                raise ProjectError("同一请求编号的项目参数已变化")
            replay = next((p for p in items if p.id == previous.get("project_id")), None)
            if replay is None:
                raise ProjectError("原请求所建项目已不存在")
            return replay
        for item in items:
            if resolved and item.root == resolved:
                raise ProjectError(f"这段目录已经登记过了：{resolved}（项目「{item.name}」）")
        pid = str(project_id or "").strip() or f"P-{len(items) + 1:03d}"
        if any(item.id == pid for item in items):
            pid = f"{pid}-{len(items) + 1:03d}"
        project = Project(
            id=pid,
            name=label,
            root=resolved,
            owner=owner,
            created_at=_stamp(),
            note=str(note or ""),
        )
        items.append(project)
        data["projects"] = [p.as_dict() for p in items]
        if request_key:
            requests[request_key] = {"project_id": project.id, "name": label, "root": resolved, "note": str(note or "")}
            data["project_requests"] = requests
        _write(target, data)
    return project


def bind_project_folder(
    project_id: str,
    root: str,
    *,
    tenant_id: str | None = None,
    path: Path | None = None,
    migrate: bool = True,
) -> tuple[Project, list[str], list[str]]:
    """给项目**换/绑一个本机目录**（用户想换位置时用）。

    口径（所有者 2026-12-17 晚间裁决：**一个项目只有一个工作目录**）：

    1. 目录必须真实存在且是目录——不存在就明确说清，不替他创建空目录
       （创建空目录会把路径写错这件事藏起来）；
    2. `migrate=True`（默认）时，把这个项目工作目录里的东西**搬**进新目录：
       **搬，不是复制**——源目录搬空后删掉，磁盘上永远只有一份产物
       （目标已有的同名文件不覆盖，跳过并如实报给用户）；
    3. 换目录**不许**把别个项目已登记的目录抢过来。

    返回 `(新项目, 搬过去的清单, 跳过的同名清单)`。
    """
    resolved = _normalize_root(root)
    target = path or ledger_path(tenant_id)
    moved: list[str] = []
    skipped: list[str] = []
    with _LOCK, _FileLock(_lock_path(target)):
        data = _read(target)
        items = [Project.from_dict(p) for p in data.get("projects", [])]
        found = next((item for item in items if item.id == str(project_id)), None)
        if found is None:
            raise ProjectError("这个项目不存在")
        for item in items:
            if item.id != found.id and item.root == resolved:
                raise ProjectError(f"这段目录已经登记过了：{resolved}（项目「{item.name}」）")
        if migrate:
            from .workbench.artifacts import move_workspace

            moved, skipped = move_workspace(found, resolved)
        found.root = resolved
        data["projects"] = [p.as_dict() for p in items]
        _write(target, data)
    return found, moved, skipped


def list_projects(tenant_id: str | None = None, path: Path | None = None) -> list[Project]:
    """列出本租户的项目。"""
    target = path or ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(target)):
        data = _read(target)
    threads = data.get("threads", {}) or {}
    counts: dict[str, int] = {}
    for pid in threads.values():
        counts[str(pid)] = counts.get(str(pid), 0) + 1
    out: list[Project] = []
    for raw in data.get("projects", []):
        item = Project.from_dict(raw)
        item.threads = counts.get(item.id, 0)
        out.append(item)
    return out


def get_project(
    project_id: str, tenant_id: str | None = None, path: Path | None = None
) -> Project | None:
    """按编号取一个项目（取不到就是没有）。"""
    for item in list_projects(tenant_id, path=path):
        if item.id == str(project_id):
            return item
    return None


def delete_project(
    project_id: str, tenant_id: str | None = None, path: Path | None = None
) -> bool:
    """注销一个项目。

    只删台账里的记录，**不动磁盘上的目录**——项目目录里的东西是主人的。
    绑在这个项目上的对话记录也一并清掉（它们指向一个已不存在的项目）。
    """
    target = path or ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(target)):
        data = _read(target)
        items = [Project.from_dict(p) for p in data.get("projects", [])]
        remaining = [p for p in items if p.id != str(project_id)]
        if len(remaining) == len(items):
            return False
        data["projects"] = [p.as_dict() for p in remaining]
        threads = data.get("threads", {}) or {}
        data["threads"] = {
            tid: pid for tid, pid in threads.items() if str(pid) != str(project_id)
        }
        _write(target, data)
    return True


def bind_thread(
    thread_id: str,
    project_id: str,
    tenant_id: str | None = None,
    path: Path | None = None,
) -> None:
    """把一条对话绑到项目上。

    已经绑过别的项目就**不改**：一条对话的项目不许偷偷换，
    要换请另起一条对话（否则同一段历史会一半在 A 目录、一半在 B 目录）。
    """
    tid = str(thread_id or "").strip()
    pid = str(project_id or "").strip()
    if not tid or not pid:
        return
    target = path or ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(target)):
        data = _read(target)
        threads = data.get("threads", {}) or {}
        current = str(threads.get(tid, ""))
        if current and current != pid:
            raise ProjectError(
                f"这条对话已经属于项目「{current}」，不能改到「{pid}」："
                "同一段对话的项目不换，要换请另起一条对话。"
            )
        threads[tid] = pid
        data["threads"] = threads
        _write(target, data)


def project_of_thread(
    thread_id: str, tenant_id: str | None = None, path: Path | None = None
) -> str:
    """这条对话属于哪个项目（没有就返回空串）。"""
    tid = str(thread_id or "").strip()
    if not tid:
        return ""
    target = path or ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(target)):
        data = _read(target)
    return str((data.get("threads", {}) or {}).get(tid, "") or "")


def workspace_for_thread(
    thread_id: str, tenant_id: str | None = None, path: Path | None = None
) -> Path | None:
    """这条对话的工作根目录（没有项目就返回 None = 用默认根）。"""
    pid = project_of_thread(thread_id, tenant_id=tenant_id, path=path)
    if not pid:
        return None
    project = get_project(pid, tenant_id=tenant_id, path=path)
    if project is None or not project.root:
        return None
    return Path(project.root)


def create_conversation(
    *, project_id: str, owner: str, title: str, client_request_id: str,
    tenant_id: str | None = None, path: Path | None = None,
) -> dict[str, str]:
    """在同一项目台账事务内建立独立会话及不可改绑的线程映射。"""
    target = path or ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(target)):
        data = _read(target)
        project = next((Project.from_dict(p) for p in data["projects"] if str(p.get("id")) == project_id), None)
        if project is None:
            raise ProjectError("项目不存在")
        requests = data.setdefault("conversation_requests", {})
        key = f"{owner}:{client_request_id}"
        previous = requests.get(key)
        if previous:
            if previous.get("project_id") != project_id or previous.get("title") != title:
                raise ProjectError("同一请求编号的会话参数已变化")
            conversation = data.get("conversations", {}).get(previous.get("conversation_id"))
            if conversation is None:
                raise ProjectError("原请求所建会话已不存在")
            return conversation
        conversation_id = f"conv-{uuid.uuid4().hex}"
        conversation = {
            "conversation_id": conversation_id,
            "project_id": project_id,
            "owner": owner,
            "title": title,
            "created_at": _stamp(),
        }
        data.setdefault("conversations", {})[conversation_id] = conversation
        data["threads"][conversation_id] = project_id
        requests[key] = {"conversation_id": conversation_id, "project_id": project_id, "title": title}
        _write(target, data)
        return conversation


def list_conversations(project_id: str, tenant_id: str | None = None, path: Path | None = None) -> list[dict[str, str]]:
    target = path or ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(target)):
        data = _read(target)
    return [dict(c) for c in data.get("conversations", {}).values() if c.get("project_id") == project_id]


def rename_conversation(
    conversation_id: str, *, title: str, tenant_id: str | None = None, path: Path | None = None,
) -> dict[str, str]:
    """只改会话名：消息、归属、可见性一律不动。

    名字是给主人看的标签，不是事实：改它不该动任何别的东西。
    """
    text = str(title or "").strip()
    if not text:
        raise ProjectError("会话名不能为空")
    target = path or ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(target)):
        data = _read(target)
        conversation = data.get("conversations", {}).get(conversation_id)
        if conversation is None:
            raise ProjectError("会话不存在")
        conversation["title"] = text
        _write(target, data)
        return dict(conversation)


def get_conversation(conversation_id: str, tenant_id: str | None = None, path: Path | None = None) -> dict[str, str] | None:
    target = path or ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(target)):
        data = _read(target)
    item = data.get("conversations", {}).get(conversation_id)
    return dict(item) if item else None


def reserve_conversation_message(
    conversation_id: str, owner: str, client_request_id: str, content: str,
    tenant_id: str | None = None, path: Path | None = None,
) -> tuple[dict[str, str], bool]:
    """同一请求只派发一次；未知提交窗口保留 unknown，不盲目重发。"""
    target = path or ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(target)):
        data = _read(target)
        key = f"{owner}:{client_request_id}"
        requests = data.setdefault("message_requests", {})
        previous = requests.get(key)
        if previous:
            if previous.get("conversation_id") != conversation_id or previous.get("content") != content:
                raise ProjectError("同一请求编号的消息参数已变化")
            return dict(previous), True
        record = {
            "conversation_id": conversation_id,
            "content": content,
            "status": "unknown",
            "created_at": _stamp(),
        }
        requests[key] = record
        _write(target, data)
        return dict(record), False


def finish_conversation_message(
    owner: str, client_request_id: str, status: str,
    tenant_id: str | None = None, path: Path | None = None,
) -> None:
    target = path or ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(target)):
        data = _read(target)
        record = data.get("message_requests", {}).get(f"{owner}:{client_request_id}")
        if record is not None:
            record["status"] = status
            _write(target, data)


def list_dir(path: str) -> list[dict[str, Any]]:
    """列一个目录下的子目录（给"选本地目录"用）。

    只列**目录**：选项目目录不需要看文件内容，少露一点。
    路径不存在或不是目录就报错，不静默返回空列表——
    空列表和"路径错了"在界面上长得一样，主人分不清就白找。
    """
    text = str(path or "").strip()
    if not text:
        raise ProjectError("缺路径：要看哪个目录，得写清楚")
    target = Path(text).expanduser()
    try:
        resolved = target.resolve()
    except OSError as exc:  # pragma: no cover
        raise ProjectError(f"路径读不出来：{text}（{exc}）") from exc
    if not resolved.exists():
        raise ProjectError(f"路径不存在：{resolved}")
    if not resolved.is_dir():
        raise ProjectError(f"这不是目录：{resolved}")
    out: list[dict[str, Any]] = []
    try:
        children = sorted(
            (c for c in resolved.iterdir() if c.is_dir()),
            key=lambda c: c.name.lower(),
        )
    except OSError as exc:
        raise ProjectError(f"目录读不出来：{resolved}（{exc}）") from exc
    for child in children:
        if child.name.startswith("."):
            continue
        out.append({"name": child.name, "path": str(child), "is_dir": True})
    return out


def describe(project: Project | None) -> str:
    """一句人话，说明项目是什么。"""
    if project is None:
        return "（没有项目）"
    return f"{project.name}（{project.root}）"
