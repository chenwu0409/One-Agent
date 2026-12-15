"""这条会话碰过哪些文件（契约 v40 第四十节）。

为什么要有它：**交付物散在三个地方**——气泡里的附件、任务页的产物、
右侧预览里临时打开的文件。没有一个地方能一眼看完"这次会话到底动了哪些文件"。
所以后台按**会话**维度把它们聚成一份清单。

口径（都是查得出来的事实，不猜）：

1. **三处来源合并**：
   ① **主人上传的附件**（消息里带的附件清单，随断点落盘）；
   ② **Agent 发起过的文件动作**（工具调用参数里的 `path`）；
   ③ 附件里同名重复的**合并成一条**（同一个文件既是附件又被读过，只出现一次）。
2. **只给项目内相对路径**：绝对路径要落在项目目录里才换算成相对路径；
   落在外面的**一律不出现**（跨项目的文件不许露）。
3. **读过的文件只给带"人批准"权限的主体**——那是过程明细（契约 v25 第 25.3 条）；
   客户身份看得到**上传的**与**产出过的**（这两样是交付物本身）。
4. **角色用中文词**：上传／读过／写过。界面照着摆，不自己翻译。
5. **文件可能已经不在了**：查得到就在清单里标"已删除"——它仍然被这次会话碰过。
"""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Sequence

from ..records import Record
from ..tenancy import Identity

#: 工具名 → 这个动作的角色。
#:
#: 只认"参数里带 `path` 的那几类文件动作"；跑命令一类**不猜**它动了哪个文件。
_TOOL_ROLES: dict[str, str] = {
    "read_file": "读过",
    "read_file_chunk": "读过",
    "read_fetched": "读过",
    "read_document": "读过",
    "read_image": "读过",
    "summarize_sales_csv": "读过",
    "write_file": "写过",
    "stage_file": "写过",
}

#: 角色：主人上传的（谁都能看见）。
ROLE_UPLOADED = "上传"
#: 角色：Agent 读过的（**过程明细**，只给带"人批准"权限的主体）。
ROLE_READ = "读过"
#: 角色：Agent 写过的（产出物，谁都能看见）。
ROLE_WRITTEN = "写过"

#: 一个文件最多带多少个角色（同一文件既上传又被读过、被写过）。
MAX_ROLES = 3


class ConversationFile(Record):
    """这条会话碰过的一个文件。"""

    #: 项目内相对路径（界面上拿它去开右侧预览）。
    relative_path: str
    #: 文件名（界面上显示用的短名字）。
    name: str
    #: 这个文件在这条会话里扮演什么角色（上传／读过／写过）。
    roles: tuple[str, ...] = ()
    #: 文件还在不在（查得到就是 True；查不到就写 False，不装作还在）。
    exists: bool = True
    #: 文件大小（字节）；查不到就是 0。
    size_bytes: int = 0
    #: 完整路径（**只给本机身份**；远端身份一律空——远端看不到本机磁盘布局）。
    absolute_path: str = ""


class ConversationFiles(Record):
    """一条会话碰过的文件清单。"""

    conversation_id: str
    project_id: str
    items: tuple[ConversationFile, ...] = ()


def _normalize(raw: str, root: Path | None) -> str:
    """把一个路径换算成项目内相对路径。

    - **项目外的一律丢掉**（返回空串）——跨项目的文件不许露。
    - 项目内的绝对路径换算成相对路径；相对路径原样保留（但不许 `..`）。
    """
    name = str(raw or "").strip().replace("\\", "/")
    if not name:
        return ""
    if re.match(r"^[A-Za-z]:/", name) or name.startswith("//"):
        if root is None:
            return ""
        try:
            resolved = Path(name).resolve()
        except OSError:
            return ""
        if not resolved.is_relative_to(root):
            return ""
        relative = resolved.relative_to(root).as_posix()
        return relative if relative and ".." not in relative.split("/") else ""
    relative = PurePosixPath(name)
    if relative.is_absolute() or ":" in name:
        return ""
    parts = [part for part in relative.parts if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return ""
    return "/".join(parts)


def _project_root(project_root: str | None, identity: Identity) -> Path | None:
    """项目目录（查得到就查；查不到就当没有——只给相对路径，不猜）。"""
    if not project_root:
        return None
    try:
        root = Path(project_root).resolve()
    except OSError:
        return None
    return root if root.is_dir() else None


def _stat(root: Path | None, relative: str, identity: Identity) -> tuple[bool, int, str]:
    """文件还在不在、多大、完整路径（只给本机身份）。"""
    if root is None:
        return True, 0, ""
    target = root / relative
    try:
        metadata = target.stat()
    except OSError:
        return False, 0, ""
    absolute = str(target) if identity.local else ""
    return True, int(metadata.st_size), absolute


def _attachments_of(message: dict[str, Any]) -> list[str]:
    """这条消息带的附件清单（相对路径）。"""
    out: list[str] = []
    for item in message.get("attachments") or []:
        text = str(item or "").strip()
        if text:
            out.append(text)
    if not out:
        for item in (message.get("additional_kwargs") or {}).get("attachments") or []:
            text = str(item or "").strip()
            if text:
                out.append(text)
    return out


def _tool_paths(message: dict[str, Any]) -> list[tuple[str, str]]:
    """这条消息里发起过的文件动作：`[(路径, 角色)]`。

    只认工具参数里明确带 `path` 的那几类文件动作——**跑命令动了什么文件不猜**。
    """
    out: list[tuple[str, str]] = []
    for call in message.get("tool_calls") or []:
        if not isinstance(call, dict):
            continue
        role = _TOOL_ROLES.get(str(call.get("name") or ""))
        if not role:
            continue
        args = call.get("args")
        if not isinstance(args, dict):
            continue
        path = str(args.get("path") or "").strip()
        if path:
            out.append((path, role))
    return out


def collect(
    messages: Sequence[dict[str, Any]],
    *,
    project_root: str | None,
    identity: Identity,
    show_process: bool,
) -> tuple[ConversationFile, ...]:
    """把一份消息（会话正文）聚成"碰过的文件"清单。

    `show_process`＝要不要给"读过"这一类（那属于过程明细，只给带人批准权限的主体）。
    """
    root = _project_root(project_root, identity)
    roles: dict[str, list[str]] = {}
    order: list[str] = []
    for message in messages or ():
        if not isinstance(message, dict):
            continue
        for raw in _attachments_of(message):
            relative = _normalize(raw, root)
            if not relative:
                continue
            if relative not in roles:
                roles[relative] = []
                order.append(relative)
            if ROLE_UPLOADED not in roles[relative]:
                roles[relative].append(ROLE_UPLOADED)
        for raw, role in _tool_paths(message):
            if role == ROLE_READ and not show_process:
                continue
            relative = _normalize(raw, root)
            if not relative:
                continue
            if relative not in roles:
                roles[relative] = []
                order.append(relative)
            if role not in roles[relative] and len(roles[relative]) < MAX_ROLES:
                roles[relative].append(role)
    items: list[ConversationFile] = []
    for relative in order:
        exists, size, absolute = _stat(root, relative, identity)
        items.append(ConversationFile(
            relative_path=relative,
            name=relative.rsplit("/", 1)[-1],
            roles=tuple(roles[relative]),
            exists=exists,
            size_bytes=size,
            absolute_path=absolute,
        ))
    return tuple(items)


__all__ = [
    "ConversationFile",
    "ConversationFiles",
    "ROLE_READ",
    "ROLE_UPLOADED",
    "ROLE_WRITTEN",
    "collect",
]
