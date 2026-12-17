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

**两件事要分清（2026-12-16 补）**：

| 要什么 | 用哪个函数 | 没绑目录时 |
| --- | --- | --- |
| **产物落在哪**／**任务的工作目录** | `workspace_root()`、`workspace_for()` | 默认产物目录 `文档/One Agent/<项目名>` |
| **客户自己的文件在哪**（材料调取要读的那批文件） | `bound_root()` | **没有**——项目根本没登记目录 |

早先有几处判"项目目录可用"写成 `Path(project.root).is_dir()`。项目没登记目录时
这个值是**空串**，而 `Path("")` 解析成**程序当前所在目录**——于是工作目录会算成
产品仓库根（开发期）或安装目录（发行版）。现任务侧一律走 `workspace_root()`，
不许再直接读 `project.root`；客户自己的文件那一侧走 `bound_root()`。

**没绑目录不卡住（所有者 2026-12-17 裁决二）**：

| 情况 | 现在的做法 |
| --- | --- |
| 项目没登记目录 | 产物落在默认产物目录，**照常干活**，并告知用户「先落在默认目录，随时可迁」 |
| 登记的目录已经不在盘上 | 同样落默认产物目录，**照常干活**，并告知用户「目录不在了，重新选一个就能迁过去」 |

不再因为"没绑目录"或"目录不在了"就把任务挡在门外——那属于**卡住**。
真正要卡的是**原则性问题**（例如产物绝不能落进产品仓库根），那一条仍然守着：
默认目录永远在用户目录下，不在产品仓库里。
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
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


@dataclass(frozen=True)
class WorkspaceState:
    """这一轮的工作目录落点 + 要不要告知用户。

    | 字段 | 意思 |
    | --- | --- |
    | `path` | 真正用的目录（产物落这儿，任务在这儿干活） |
    | `source` | `"bound"`＝项目自己的目录；`"default"`＝默认产物目录 |
    | `degraded` | 项目登记过目录、但那个目录已经不在盘上（这时要告知用户） |
    | `note` | 要给用户看的一句话（没有问题就是空串） |
    """

    path: Path
    source: str
    degraded: bool = False
    note: str = ""


def workspace_state(project, *, create: bool = False) -> WorkspaceState | None:
    """工作目录落点 + 告知文案（**不卡住**的那一版口径）。

    所有者 2026-12-17 裁决二：没绑目录、或者登记的目录已经不在盘上，
    都**不挡路**——一律落默认产物目录，照常干活，同时给用户一句告知：

    - 没绑目录：「产物先落在默认目录 …，想放到自己的目录里随时可以迁」；
    - 目录没了：「登记的目录已经不在本机上了，先落在默认目录 …，
      重新选一个目录就能迁过去」。

    绝不退到程序当前所在目录（开发期那就是产品仓库根）——这条原则不变。
    """
    if project is None:
        return None
    root = str(getattr(project, "root", "") or "").strip()
    name = getattr(project, "name", "") or getattr(project, "project_id", "") or "未命名项目"

    def _fallback() -> Path:
        path = default_root() / safe_folder(name)
        if create:
            path.mkdir(parents=True, exist_ok=True)
            return path.resolve()
        return path

    if root:
        resolved = Path(root).resolve()
        if resolved.is_dir():
            return WorkspaceState(resolved, "bound", False, "")
        fallback = _fallback()
        return WorkspaceState(
            fallback,
            "default",
            True,
            f"这个项目登记的目录已经不在本机上了（{resolved}，被删掉或改名了）："
            f"这一轮的产物先落在默认目录 {fallback}，任务照常往下做；"
            "想放回自己的目录，重新选一个目录就能迁过去。",
        )
    fallback = _fallback()
    return WorkspaceState(
        fallback,
        "default",
        False,
        f"这个项目还没绑定本机目录：产物先落在默认目录 {fallback}，任务照常往下做；"
        "想放到自己的目录里，随时可以选一个目录迁过去。",
    )


def workspace_root(project, *, create: bool = False) -> Path | None:
    """项目的工作目录（产物落点，也是任务干活的地方）。

    绑了目录就用目录本身；没绑目录就用这个项目自己的默认产物目录。
    登记了目录但那个目录已经不在盘上（被删掉、被改名）时，**落回默认产物目录**
    （所有者 2026-12-17 裁决二：没绑目录不卡住工作），要告知用户用
    `workspace_state()` 取告知文案。

    绝不退到程序当前所在目录（那在开发期就是产品仓库根）。
    """
    state = workspace_state(project, create=create)
    return state.path if state is not None else None


def bound_root(project) -> Path | None:
    """项目登记的真实目录（**没登记目录就是没有**）。

    这是"客户自己的文件在哪、能不能读它们"的唯一判据，
    和 `workspace_root()`（产物落点）不是一回事：

    | 要什么 | 用哪个 | 没绑目录时 |
    | --- | --- | --- |
    | 产物落在哪／任务的工作目录 | `workspace_root()` | 默认产物目录 |
    | 客户自己的文件在哪 | `bound_root()` | **没有** |

    为什么要分开：契约写明"root 空表示无目录，不能读写文件或开工具"。
    所以没绑目录的项目**读不到客户自己目录里的文件**（材料调取就是这一类），
    更不能退到**程序当前所在目录**（开发期那就是产品仓库根）。

    目录登记了但已经不在盘上（被删掉、被改名）同样返回 `None`——
    "没有"和"没了"对调用方是一件事：项目不可用。
    """
    if project is None:
        return None
    root = str(getattr(project, "root", "") or "").strip()
    if not root:
        return None
    resolved = Path(root).resolve()
    if not resolved.is_dir():
        return None
    return resolved


def default_workspace(project) -> Path:
    """没绑目录的项目的默认工作区（按项目区分）。

    目录会被创建——主人点了"建立任务"就等于同意有这个地方放东西。
    """
    path = workspace_root(project, create=True)
    return path if path is not None else default_root()


def workspace_for(project) -> str:
    """项目的工作目录（字符串版）：绑了目录用目录本身，没绑用默认产物目录。

    项目目录已经不在盘上时**落回默认产物目录**（所有者 2026-12-17 裁决二：
    没绑目录不卡住工作），并由 `workspace_state()` 给出告知文案。

    只有"根本没有这个项目"才会返回空串。
    """
    path = workspace_root(project, create=True)
    return str(path) if path is not None else ""


def migrate_default_workspace(project, target: str | Path) -> list[str]:
    """把默认产物目录里的东西搬到新目录（用户要求迁过去时用）。

    口径：

    1. **只搬文件**，目录结构原样保留；
    2. **目标已有同名文件不覆盖**（那是用户的东西，不许被默认目录里的旧件盖掉）；
    3. 搬完**源文件仍留在默认目录**（复制而不是剪切——删用户的东西风险太大，
       要不要清理由用户自己定）。

    返回搬过去的相对路径清单（搬了几个、搬了哪些）。
    """
    destination = Path(target).expanduser()
    destination.mkdir(parents=True, exist_ok=True)
    source = default_root() / safe_folder(
        getattr(project, "name", "") or getattr(project, "project_id", "") or "未命名项目"
    )
    if not source.is_dir() or source.resolve() == destination.resolve():
        return []
    moved: list[str] = []
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        target_path = destination / relative
        if target_path.exists():
            continue
        target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(path), str(target_path))
        moved.append(relative.as_posix())
    return moved


def default_artifact_name(title: str) -> str:
    """默认产物文件名：`交付-<标题>.md`（标题里的非法字符换掉）。"""
    cleaned = _ILLEGAL.sub("-", str(title or "").strip()).strip(". ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        cleaned = "交付物"
    return f"交付-{cleaned[:60]}.md"


__all__ = [
    "ROOT_FOLDER", "WorkspaceState", "bound_root", "default_artifact_name",
    "default_root", "default_workspace", "migrate_default_workspace",
    "safe_folder", "workspace_for", "workspace_root", "workspace_state",
]
