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
| 项目没登记目录 | 产物落在默认产物目录，**照常干活**，并告知用户「工作目录在这儿，随时可换位置」 |
| 登记的目录已经不在盘上 | **在同一个路径重新建起来**（不换地方），照常干活，并告知用户「目录不在了，已按原位置建好」 |

不再因为"没绑目录"或"目录不在了"就把任务挡在门外——那属于**卡住**。
真正要卡的是**原则性问题**（例如产物绝不能落进产品仓库根），那一条仍然守着：
默认目录永远在用户目录下，不在产品仓库里。

**一个项目只有一个工作目录（所有者 2026-12-17 晚间裁决，把两套合成一套）**：

早先的做法是"绑定的目录"与"默认目录"两套并存，换位置时**复制**一份过去、源目录还留着
——于是同一份产物在两个地方各有一份，以后再合并成本越来越高。现在合成一条：

1. **每个项目只有一个工作目录**：登记了就是它，没登记就用用户目录下的默认位置
   （`文档/One Agent/<项目名>`）——这个位置**就是**这个项目的工作目录，不是"另一套"。
2. **换位置是搬家，不是复制**：把现有内容**移动**过去（目标已有的同名文件不覆盖），
   源目录空了就把源目录删掉——**磁盘上永远只有一份产物**。
3. **目录不见了就在原位重建**，不另开一处。
"""
from __future__ import annotations

import re
import shutil
import time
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
    """这个项目**唯一**的工作目录 + 要不要告知用户。

    | 字段 | 意思 |
    | --- | --- |
    | `path` | 这个项目的工作目录（产物落这儿，任务在这儿干活） |
    | `source` | `"bound"`＝主人登记过的目录；`"default"`＝One Agent 按项目名安排的位置 |
    | `degraded` | 目录刚才不在盘上、这会儿被重新建起来了（要告知用户） |
    | `note` | 要给用户看的一句话（没有问题就是空串） |
    """

    path: Path
    source: str
    degraded: bool = False
    note: str = ""


#: 本进程里**按原位置重建过**的工作目录（路径 → 重建时间）。
#:
#: 为什么要有这个账：目录刚被重建好时，事后再去看就是"一切正常"，
#: 主人就不知道刚才那个目录被删过又被建回来了。记一笔，
#: 后面每一次看这个项目都仍然如实说"刚才不在了，已按原位置建好"。
_REBUILT: dict[str, float] = {}

#: 重建记录保留多久之内还算数（秒）。一小时：足够覆盖"这一次任务"，
#: 又不会让一句旧话一直挂在每天的运行结果上。
_REBUILT_TTL = 3600.0


def workspace_state(project, *, create: bool = False) -> WorkspaceState | None:
    """这个项目的工作目录落点 + 告知文案（**一个项目只有一个目录**）。

    所有者 2026-12-17 晚间裁决：早先"绑定的目录"与"默认目录"两套并存，
    换位置时复制一份、源目录还留着——同一份产物在两处各有一份，
    以后合并成本越来越高。现合成一条：

    - **登记了目录** → 那个目录就是它的工作目录；目录不在盘上 → **在同一个路径重建**
      （不另开一处），并告知用户；
    - **没登记目录** → 用用户目录下的默认位置 `文档/One Agent/<项目名>`，建好并告知
      「工作目录在这儿，想换位置随时说」。

    绝不退到程序当前所在目录（开发期那就是产品仓库根）——这条原则不变。
    """
    if project is None:
        return None
    root = str(getattr(project, "root", "") or "").strip()
    name = getattr(project, "name", "") or getattr(project, "project_id", "") or "未命名项目"

    if root:
        resolved = Path(root).resolve()
        if resolved.is_dir():
            # 这个目录刚才**是我们按原位置重建的**（被删过/改过名）——
            # 仍然如实告诉用户，不让它事后看起来像"一切正常"。
            rebuilt = _REBUILT.get(str(resolved))
            if rebuilt and (time.time() - rebuilt) <= _REBUILT_TTL:
                return WorkspaceState(
                    resolved,
                    "bound",
                    True,
                    f"这个项目的目录刚才不在本机上了（{resolved}，被删掉或改名了），"
                    "已经按原位置重新建好：产物仍然落在这个目录里，没有换地方。",
                )
            return WorkspaceState(resolved, "bound", False, "")
        # 目录不在盘上了：在**同一个路径**重新建起来（保持"只有一个目录"）。
        if create:
            try:
                resolved.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
            if resolved.is_dir():
                _REBUILT[str(resolved)] = time.time()
                return WorkspaceState(
                    resolved,
                    "bound",
                    True,
                    f"这个项目的目录刚才不在本机上了（{resolved}，被删掉或改名了），"
                    "已经按原位置重新建好：产物仍然落在这个目录里，没有换地方。",
                )
            # 连重建都做不到（权限之类）：退到默认位置，并说清楚。
            fallback = default_root() / safe_folder(name)
            try:
                fallback.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
            return WorkspaceState(
                fallback,
                "default",
                True,
                f"这个项目的目录现在用不了（{resolved}）：这一轮的产物先落在 "
                f"{fallback}，目录恢复后请把它搬回去。",
            )
        # 还没建（这一轮只问路径，不动盘）：工作目录**仍然是它**，不另开一处。
        return WorkspaceState(
            resolved,
            "bound",
            True,
            f"这个项目的目录现在不在本机上了（{resolved}，被删掉或改名了）："
            "产物仍然落在这个位置，目录恢复后即可用，没有换到别处。",
        )

    fallback = default_root() / safe_folder(name)
    if create:
        try:
            fallback.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    return WorkspaceState(
        fallback,
        "default",
        False,
        f"这个项目的工作目录在这儿：{fallback}"
        "（One Agent 按项目名给你安排的位置，就这一个目录）。"
        "想放到别处随时可以换——换的时候是**搬家**，不会留下两份。",
    )


def workspace_root(project, *, create: bool = False) -> Path | None:
    """这个项目的工作目录（产物落点，也是任务干活的地方）。

    **一个项目只有一个目录**：登记了就用登记的，没登记就用默认位置
    （`文档/One Agent/<项目名>`）。登记的目录已经不在盘上时，
    **在同一个路径重新建起来**（所有者 2026-12-17 晚间裁决），
    要告知用户用 `workspace_state()` 取告知文案。

    绝不退到程序当前所在目录（那在开发期就是产品仓库根）。
    """
    state = workspace_state(project, create=create)
    return state.path if state is not None else None


def bound_root(project) -> Path | None:
    """项目**登记过**的真实目录（没登记就是没有）。

    这是"客户自己的文件在哪、能不能读它们"的判据，
    和 `workspace_root()`（产物落点）不是一回事：

    | 要什么 | 用哪个 | 没登记目录时 |
    | --- | --- | --- |
    | 产物落在哪／任务的工作目录 | `workspace_root()` | 默认位置 `文档/One Agent/<项目名>` |
    | 客户自己的文件在哪 | `bound_root()` | **没有**（那是 One Agent 自己安排的位置） |

    为什么要分开：客户自己的资料在**主人指定的那个目录**里；
    One Agent 安排的位置里只有它自己产出的东西，不假装那里有客户资料。

    目录登记了但已经不在盘上（被删掉、被改名）同样返回 `None`——
    "没有"和"没了"对调用方是一件事：那里读不到东西。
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
    """这个项目的工作目录（字符串版）：**一个项目只有一个目录**。

    登记了就用登记的，没登记就用默认位置 `文档/One Agent/<项目名>`；
    登记的目录不在盘上时，在同一个路径重建（不再另开一处），
    并由 `workspace_state()` 给出告知文案。

    只有"根本没有这个项目"才会返回空串。
    """
    path = workspace_root(project, create=True)
    return str(path) if path is not None else ""


def move_workspace(project, target: str | Path) -> tuple[list[str], list[str]]:
    """把这个项目工作目录里的东西**搬到**新目录（用户换位置时用）。

    口径（所有者 2026-12-17 晚间裁决：**一个项目只有一个工作目录**）：

    1. **搬，不是复制**——内容从原目录**移走**，磁盘上永远只有一份产物，
       不留"两份以后再合并"的局面；
    2. **目标已有的同名文件不覆盖**（那是用户的东西），跳过并如实报给用户；
    3. 源目录搬空后**把源目录删掉**（默认目录那一支尤其重要——不然又多一个空壳目录）；
    4. 目标必须真实存在且是目录——不存在就明确说清，不替他建空目录。

    返回 `(搬过去的清单, 跳过的同名清单)`。
    """
    destination = Path(target).expanduser()
    if not destination.is_dir():
        raise ValueError(f"目标目录不存在：{destination}")
    source = workspace_root(project)
    if source is None:
        return [], []
    try:
        source = Path(source).resolve()
        destination = destination.resolve()
    except OSError:  # pragma: no cover - 极少见的路径错误
        pass
    if source == destination or not source.is_dir():
        return [], []

    moved: list[str] = []
    skipped: list[str] = []
    for child in sorted(source.iterdir(), key=lambda item: item.name.lower()):
        target_path = destination / child.name
        if target_path.exists():
            skipped.append(child.name)
            continue
        try:
            shutil.move(str(child), str(target_path))
        except (OSError, shutil.Error):
            skipped.append(child.name)
            continue
        moved.append(child.name)
    # 搬空了就把源目录收掉：不留空壳（这正是"不要两个目录"的关键一步）。
    try:
        if source.is_dir() and not any(source.iterdir()):
            source.rmdir()
    except OSError:
        pass
    return moved, skipped


def default_artifact_name(title: str) -> str:
    """默认产物文件名：`交付-<标题>.md`（标题里的非法字符换掉）。"""
    cleaned = _ILLEGAL.sub("-", str(title or "").strip()).strip(". ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        cleaned = "交付物"
    return f"交付-{cleaned[:60]}.md"


__all__ = [
    "ROOT_FOLDER", "WorkspaceState", "bound_root", "default_artifact_name",
    "default_root", "default_workspace", "move_workspace",
    "safe_folder", "workspace_for", "workspace_root", "workspace_state",
]
