"""改文件前给 diff 预览（契约 v41 第四十一节）。

为什么要有它：写文件本来就要人点头（契约 v21「改文件前停一次」），
但卡片上只有一句「写入文件：报告.md」——**主人点头时看不见到底要改什么**。
于是只剩两条路：要么闭眼批，要么自己去翻文件对一遍。

口径（都是查得出来的事实，不猜）：

1. **只给参数里明确带 `path` 与 `content` 的写文件动作**（`write_file`）——
   跑命令动了哪些文件**不猜**（那条路给不出可信的差异）。
2. **"旧"是盘上现有的内容，"新"是模型给的内容**；文件还不存在就是「新建」。
3. **只给项目内的文件**：项目外的路径不给 diff（不露别的目录里的内容）。
4. **给的是差异不是全文**：只给改动的那几行，加行数统计；文件太大或是二进制，
   就说清为什么没有逐行差异，不硬凑。
5. **算的是主人看到的那一刻**：待批清单每次读都重算一遍——
   盘上的文件若已经变了，diff 跟着变（不拿过期快照糊弄人）。
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: 只认参数里明确带 ``path`` 与 ``content`` 的写文件动作。
#: 跑命令改了哪些文件**不猜**。
WRITE_TOOLS = frozenset({"write_file"})

#: 一次最多给多少行差异——卡片是给人做决定的，不是给人读全文的。
MAX_DIFF_LINES = 200
#: 超过这个大小就不逐行比（读不动，也不值当）。
MAX_FILE_BYTES = 512 * 1024
#: diff 正文最多给多少字符。
MAX_DIFF_CHARS = 8000

#: 差异类型（给界面照着摆的中文词）。
KIND_NEW = "新建"
KIND_MODIFIED = "修改"
KIND_SAME = "无变化"


def _normalize(text: str) -> str:
    """统一换行：**换行差异不算内容差异**。

    为什么：Windows 上盘里的文件是 `\\r\\n`，模型给的内容是 `\\n`——
    不统一的话，每一行都会被算成"改过"，差异一屏全是噪音，
    主人反而看不出真正改了哪几行。
    """
    return text.replace("\r\n", "\n").replace("\r", "\n")


@dataclass
class FileChange:
    """一次写文件会改什么。"""

    #: 项目内相对路径（界面上据此显示"改哪个文件"）。
    path: str
    #: 新建／修改／无变化。
    kind: str = KIND_MODIFIED
    #: 逐行差异正文（统一 diff 格式）。
    diff: str = ""
    #: 新增行数、删除行数。
    added: int = 0
    removed: int = 0
    #: 差异太长被截断了吗。
    truncated: bool = False
    #: 给主人看的一句话（例如"二进制文件，不展示逐行差异"）。
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "kind": self.kind,
            "diff": self.diff,
            "added": self.added,
            "removed": self.removed,
            "truncated": self.truncated,
            "note": self.note,
        }


def resolve_root(thread_id: str, identity: Any) -> Path | None:
    """这条会话的工作根目录（项目目录）——取不到就不给 diff。

    两条来源：①运行登记的工作根（这一轮跑起来时登记的）；
    ②会话绑定的项目目录（台账里查）。都没有就不给 diff——
    **宁可没有，也不要拿别的目录来凑**。
    """
    if not thread_id:
        return None
    try:
        from ..runtime_ctx import get_workspace

        workspace = get_workspace(thread_id)
        if workspace:
            return Path(workspace)
    except Exception:  # noqa: BLE001 取不到就往下走另一条来源
        pass
    try:
        from .. import projects

        conversation = projects.get_conversation(str(thread_id), tenant_id=identity.tenant_id)
        if not conversation:
            return None
        project = projects.get_project(
            str(conversation.get("project_id") or ""), tenant_id=identity.tenant_id
        )
        if project is None or not project.root:
            return None
        return Path(project.root)
    except Exception:  # noqa: BLE001 台账读不到就不给 diff
        return None


def preview(tool: str, args: dict[str, Any] | None, root: Path | str | None) -> FileChange | None:
    """这一次调用会改哪个文件、改成什么样。

    返回 `None` 表示**给不出差异**（不是这个动作、参数不全、项目外的路径、
    或者写不进去的受保护路径）——那种情况界面照旧只显示原来那句说明。
    """
    if str(tool or "") not in WRITE_TOOLS:
        return None
    if not root:
        return None
    payload = args or {}
    raw_path = str(payload.get("path") or "").strip()
    content = payload.get("content")
    if not raw_path or not isinstance(content, str):
        return None

    base = Path(root).resolve()
    target = Path(raw_path)
    if not target.is_absolute():
        target = base / target
    try:
        target = target.resolve()
    except OSError:
        return None
    # 项目外的一律不露（跟写文件那条路同一条边界）。
    if target != base and base not in target.parents:
        return None
    try:
        from ..execution.file_access import check_project_path

        target = check_project_path(target, write=True)
    except Exception:  # noqa: BLE001 写不进去的路径就不给差异
        return None
    try:
        relative = target.relative_to(base).as_posix()
    except ValueError:
        return None
    if not relative:
        return None

    old_text = ""
    exists = target.is_file()
    if exists:
        try:
            if target.stat().st_size > MAX_FILE_BYTES:
                return FileChange(
                    path=relative, kind=KIND_MODIFIED, note="文件较大，不逐行展示差异"
                )
            data = target.read_bytes()
        except OSError:
            return FileChange(
                path=relative, kind=KIND_MODIFIED, note="读不到现有内容，不展示差异"
            )
        try:
            old_text = _normalize(data.decode("utf-8"))
        except UnicodeDecodeError:
            return FileChange(
                path=relative, kind=KIND_MODIFIED, note="二进制文件，不展示逐行差异"
            )

    lines = list(
        difflib.unified_diff(
            old_text.splitlines(keepends=True),
            _normalize(content).splitlines(keepends=True),
            fromfile=f"a/{relative}",
            tofile=f"b/{relative}",
            n=3,
        )
    )
    added = sum(1 for line in lines if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in lines if line.startswith("-") and not line.startswith("---"))
    if exists and not added and not removed:
        kind = KIND_SAME
    elif exists:
        kind = KIND_MODIFIED
    else:
        kind = KIND_NEW

    body = "".join(lines)
    truncated = False
    if len(lines) > MAX_DIFF_LINES:
        truncated = True
        body = "".join(lines[:MAX_DIFF_LINES]) + "\n…（差异太长，后面省略）\n"
    if len(body) > MAX_DIFF_CHARS:
        truncated = True
        body = body[:MAX_DIFF_CHARS] + "\n…（差异太长，后面省略）\n"
    return FileChange(
        path=relative,
        kind=kind,
        diff=body,
        added=added,
        removed=removed,
        truncated=truncated,
    )


def preview_for_thread(
    tool: str, args: dict[str, Any] | None, thread_id: str, identity: Any
) -> FileChange | None:
    """按会话找根目录再给差异（待批清单用）。"""
    root = resolve_root(thread_id, identity)
    if root is None:
        return None
    return preview(tool, args, root)


__all__ = [
    "KIND_MODIFIED",
    "KIND_NEW",
    "KIND_SAME",
    "MAX_DIFF_CHARS",
    "MAX_DIFF_LINES",
    "MAX_FILE_BYTES",
    "WRITE_TOOLS",
    "FileChange",
    "preview",
    "preview_for_thread",
    "resolve_root",
]
