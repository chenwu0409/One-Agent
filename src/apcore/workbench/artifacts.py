"""产物放在哪：项目目录，或者项目自己的默认目录。

**为什么要有这一层**：所有者 2026-12-13 定的口径——
没绑目录的会话落成的文档，**放在 Agent 的默认目录里，按项目区分**
（参考别的 Agent 的做法：放在用户目录下，而不是随便找个地方）。

所以一条任务要能跑起来，得先有地方放东西：

| 项目 | 工作区（产物落哪） |
| --- | --- |
| 绑了目录的项目 | 项目目录本身 |
| 没绑目录的项目 | 用户目录下的默认产物目录，按项目名分开 |

**纪律**：

1. **默认目录在用户目录下**（`文档/One Agent/<项目名>`），不落在系统目录、不落在临时目录。
2. **按项目分开**：不同项目的产物不混在一个文件夹里。
3. **目录名要清洗**：项目名里的非法字符（`\\ / : * ? " < > |`）换成横线，不越出用户目录。
4. **只创建目录，不写文件**：这里的动作只是"把工作区准备好"。
"""
from __future__ import annotations

import re
from pathlib import Path

#: 用户目录下的默认产物根目录名。
ROOT_FOLDER = "One Agent"

#: 项目名里不能出现在目录名里的字符（Windows 文件系统）。
_ILLEGAL = re.compile(r'[\\/:*?"<>|]+')


def default_root() -> Path:
    """默认产物根目录：`用户目录/文档/One Agent`。

    没有"文档"目录（有的机器把它挪到了 OneDrive 或改名了）就落在 `用户目录/One Agent`。
    """
    home = Path.home()
    for name in ("Documents", "文档"):
        candidate = home / name
        if candidate.is_dir():
            return candidate / ROOT_FOLDER
    return home / ROOT_FOLDER


def safe_folder(name: str) -> str:
    """把项目名变成一个规矩的目录名。"""
    cleaned = _ILLEGAL.sub("-", str(name or "").strip()).strip(". ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned or "未命名项目"


def workspace_root(project, *, create: bool = False) -> Path | None:
    """项目的工作区目录（不建目录时不创建任何东西）。

    绑了目录就用目录本身；没绑目录就用这个项目自己的默认产物目录。
    项目根本身不存在时返回 `None`——调用方据此说"项目不可用"。
    """
    if project is None:
        return None
    root = str(getattr(project, "root", "") or "").strip()
    if root:
        resolved = Path(root).resolve()
        if resolved.is_dir():
            return resolved
        return None
    name = getattr(project, "name", "") or getattr(project, "project_id", "") or "未命名项目"
    path = default_root() / safe_folder(name)
    if create:
        path.mkdir(parents=True, exist_ok=True)
        return path.resolve()
    return path


def default_workspace(project) -> Path:
    """没绑目录的项目的默认工作区（按项目区分）。

    目录会被创建——主人点了"建立任务"就等于同意有这个地方放东西。
    """
    path = workspace_root(project, create=True)
    return path if path is not None else default_root()


def workspace_for(project) -> str:
    """项目的工作区：绑了目录就用目录本身，没绑就用默认产物目录。"""
    path = workspace_root(project, create=True)
    return str(path) if path is not None else ""


def default_artifact_name(title: str) -> str:
    """默认产物文件名：`交付-<标题>.md`（标题里的非法字符换掉）。"""
    cleaned = _ILLEGAL.sub("-", str(title or "").strip()).strip(". ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        cleaned = "交付物"
    return f"交付-{cleaned[:60]}.md"


__all__ = [
    "ROOT_FOLDER", "default_artifact_name", "default_root", "default_workspace",
    "safe_folder", "workspace_for", "workspace_root",
]
