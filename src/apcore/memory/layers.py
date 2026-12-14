"""四层记忆：L0 宪法 / L1 账本 / L2 工作区 / L3 冷档案。

硬规则：只有 L2 允许压缩；L0、L1、L3 一律不经过摘要器。
这条规则是"压缩不丢约束"的结构性保证，不依赖提示词写得好不好。
"""
from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from ..settings import ensure_home


CONSTITUTION = """# L0 宪法层

> 本文件每轮由运行时无条件注入，不进入任何摘要流程。只有人可以修改。

## 总目标

<!-- 一句话目标 + 可验证的完成判据 -->

- 目标：待填写
- 完成判据：待填写

## 硬约束（违反即失败，逐字保留）

- C1：待填写
- C2：待填写

## 禁止动作

- 未经确认不得删除非本任务产生的文件
- 未经确认不得执行对外发布、推送、付费类操作

## 输出规约

- 结论先行；给出证据指针（文件路径:行号 / commit / 命令输出）
- 不确定时明确标注"待确认"，不得用推测填充事实
"""

GOAL = """# L1 目标账本

## 子任务

| 编号 | 子任务 | 完成判据 | 状态 |
|---|---|---|---|
| T1 | 待填写 | 待填写 | pending |

## 当前子任务

- 编号：T1
- 验收方式：待填写
"""

DECISIONS = """# L1 决策日志

> 只追加，不修改历史条目。改主意时新增一条，并注明推翻了哪一条。

<!-- 格式：## D-01 · 日期 · 标题 / 结论 / 理由 / 被否决的备选 -->
"""

REFUTED = """# L1 已证伪清单

> 只追加。这些是已验证不通的路径，避免重复劳动。

<!-- 格式：## R-01 · 日期 · 尝试 / 失败原因 / 证据指针 -->
"""

CONSTRAINTS = """# L1 约束台账

> 用户在对话里当面说过的硬约束，由运行时自动提升到这里。
> 每轮无条件注入模型视野——说过一次就长期生效。
> 只追加，不修改历史。撤销一条 = 新增一条并注明取代了哪一条。

<!-- 格式：## K-01 · 日期 · 标题 / 约束 / 来源 / 指纹 / 状态 -->
"""

PROGRESS = """# L1 进度与断点

## 当前状态

- 阶段：初始化
- 正在做：待填写
- 下一步：待填写

## 环境状态

- 分支：待填写
- 未提交改动：无
- 运行中的进程：无

## 已完成

<!-- 只记端到端验证通过的事项，代码写完不算 -->
"""

_FILES = {
    "constitution.md": CONSTITUTION,
    "goal.md": GOAL,
    "decisions.md": DECISIONS,
    "refuted.md": REFUTED,
    "progress.md": PROGRESS,
    "constraints.md": CONSTRAINTS,
}


def bootstrap(force: bool = False) -> Path:
    return bootstrap_in(ensure_home(), force=force)


def bootstrap_in(home: Path, force: bool = False) -> Path:
    """在指定目录里备好记忆四层的文件。

    多租户隔离要求每个租户的数据目录各自完整——L0 宪法、L1 账本各一份，
    一个租户改了账本不会影响另一个。默认租户的目录就是原来的 .agent/，
    文件原地不动（不迁移、不丢）。
    """
    home.mkdir(parents=True, exist_ok=True)
    for name, content in _FILES.items():
        path = home / name
        if force or not path.exists():
            path.write_text(content, encoding="utf-8")
    artifacts = home / "artifacts.json"
    if force or not artifacts.exists():
        artifacts.write_text("[]\n", encoding="utf-8")
    return home


def read_layer(name: str, limit_chars: int = 20000) -> str:
    path = ensure_home() / name
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8")
    return text[:limit_chars]


def constitution() -> str:
    return read_layer("constitution.md", 12000)


def task_card() -> str:
    return read_layer("goal.md", 6000) + "\n" + read_layer("progress.md", 6000)


def recent_decisions(k: int = 8) -> str:
    text = read_layer("decisions.md", 20000)
    blocks = re.split(r"\n(?=## )", text)
    return "\n".join(blocks[-k:]) if blocks else text


def recent_refuted(k: int = 6) -> str:
    text = read_layer("refuted.md", 20000)
    blocks = re.split(r"\n(?=## )", text)
    return "\n".join(blocks[-k:]) if blocks else text


# --------------------------------------------------------------------------
# L1 约束台账
# --------------------------------------------------------------------------


@dataclass
class Constraint:
    """台账里的一条约束。"""

    id: str
    text: str
    source: str = ""
    fingerprint: str = ""
    status: str = "生效"
    created: str = ""
    replaces: str = ""  # 这条取代了哪一条（撤销记录用）

    @property
    def active(self) -> bool:
        return self.status == "生效"


def _parse_constraints(text: str) -> list[Constraint]:
    """解析约束台账。

    条目格式：
        ## K-01 · 2026-11-27 10:00 · 标题
        - 约束：正文
        - 来源：msg12
        - 指纹：a1b2c3
        - 状态：生效

    撤销一条 = 新增一条状态为"已撤销"并注明取代了哪条，
    历史条目一律不改（和 L1 其它文件一个规矩）。
    """
    out: list[Constraint] = []
    blocks = re.split(r"\n(?=## K-)", text or "")
    for block in blocks:
        block = block.strip()
        if not block.startswith("## K-"):
            continue
        head = block.splitlines()[0]
        m = re.match(r"## (K-\d+)\s*·\s*([^·]*)·\s*(.*)", head)
        if not m:
            continue
        item = Constraint(id=m.group(1), text="", created=m.group(2).strip())
        item.text = m.group(3).strip()
        for line in block.splitlines()[1:]:
            line = line.strip()
            if not line.startswith("-"):
                continue
            if line.startswith("- 约束："):
                item.text = line[len("- 约束：") :].strip()
            elif line.startswith("- 来源："):
                item.source = line[len("- 来源：") :].strip()
            elif line.startswith("- 指纹："):
                item.fingerprint = line[len("- 指纹：") :].strip()
            elif line.startswith("- 状态："):
                item.status = line[len("- 状态：") :].strip()
            elif line.startswith("- 取代："):
                item.replaces = line[len("- 取代：") :].strip()
        out.append(item)
    return out


def all_constraints() -> list[Constraint]:
    """台账里的全部条目（含已撤销的）。"""
    return _parse_constraints(read_layer("constraints.md", 40000))


def active_constraints() -> list[Constraint]:
    """当前生效的约束。

    被撤销的条目不算生效——撤销是新增一条"已撤销，取代 K-xx"，
    这里按"谁取代了谁"把被指掉的条目剔除。
    """
    items = all_constraints()
    revoked = {
        item.replaces
        for item in items
        if item.status.startswith("已撤销") and item.replaces
    }
    return [item for item in items if item.active and item.id not in revoked]


def constraints_card() -> str:
    """给模型看的那一段：当前生效的约束清单。"""
    items = active_constraints()
    if not items:
        return ""
    lines = ["## 当前生效的用户约束", ""]
    for item in items:
        lines.append(f"- {item.text}")
    return "\n".join(lines) + "\n"


def append_constraint(
    text: str,
    *,
    source: str = "",
    fp: str = "",
    status: str = "生效",
    replaces: str = "",
) -> str:
    """往约束台账追加一条，返回条目号。

    只追加，不改历史。撤销某条就追加一条 status="已撤销"、
    replaces 指向被撤销的条目号。
    """
    home = ensure_home()
    path = home / "constraints.md"
    if not path.exists():
        bootstrap_in(home)
    seq = len(re.findall(r"^## K-", path.read_text(encoding="utf-8"), re.M)) + 1
    entry_id = f"K-{seq:02d}"
    title = text.strip()[:60]
    body = (
        f"\n## {entry_id} · {datetime.now():%Y-%m-%d %H:%M} · {title}\n\n"
        f"- 约束：{text.strip()}\n"
        f"- 来源：{source or '对话'}\n"
        f"- 指纹：{fp}\n"
        f"- 状态：{status}\n"
    )
    if replaces:
        body += f"- 取代：{replaces}\n"
    with path.open("a", encoding="utf-8") as f:
        f.write(body)
    return entry_id


def revoke_constraint(entry_id: str) -> str:
    """撤销一条约束（追加一条撤销记录，不删历史）。

    返回撤销记录的条目号；原条目不存在时抛 ValueError。
    """
    items = {item.id: item for item in all_constraints()}
    target = items.get(entry_id)
    if target is None:
        raise ValueError(f"约束条目不存在：{entry_id}")
    return append_constraint(
        f"撤销：{target.text}",
        source="人工撤销",
        status="已撤销",
        replaces=entry_id,
    )


#: 账本是追加写的文件，并行子任务同时记账时要串行化——
#: 否则两个子任务会算出同一个序号，账本编号就重了。
_LEDGER_LOCK = threading.Lock()


def append_decision(title: str, conclusion: str, reason: str, rejected: str = "无") -> str:
    home = ensure_home()
    path = home / "decisions.md"
    with _LEDGER_LOCK:
        seq = len(re.findall(r"^## D-", path.read_text(encoding="utf-8"), re.M)) + 1
        entry = (
            f"\n## D-{seq:02d} · {datetime.now():%Y-%m-%d %H:%M} · {title}\n\n"
            f"- 结论：{conclusion}\n"
            f"- 理由：{reason}\n"
            f"- 被否决的备选：{rejected}\n"
        )
        with path.open("a", encoding="utf-8") as f:
            f.write(entry)
    return f"D-{seq:02d}"


def append_refuted(attempt: str, cause: str, evidence: str = "无") -> str:
    home = ensure_home()
    path = home / "refuted.md"
    with _LEDGER_LOCK:
        seq = len(re.findall(r"^## R-", path.read_text(encoding="utf-8"), re.M)) + 1
        entry = (
            f"\n## R-{seq:02d} · {datetime.now():%Y-%m-%d %H:%M} · {attempt}\n\n"
            f"- 失败原因：{cause}\n"
            f"- 证据指针：{evidence}\n"
        )
        with path.open("a", encoding="utf-8") as f:
            f.write(entry)
    return f"R-{seq:02d}"


@dataclass
class Artifact:
    path: str
    purpose: str = ""
    sha: str = ""
    verified: bool = False


def register_artifact(path: str, purpose: str = "", sha: str = "") -> None:
    home = ensure_home()
    store = home / "artifacts.json"
    items: list[dict[str, Any]] = json.loads(store.read_text(encoding="utf-8") or "[]") if store.exists() else []
    items = [i for i in items if i.get("path") != path]
    items.append(
        {
            "path": path,
            "purpose": purpose,
            "sha": sha,
            "verified": False,
            "at": f"{datetime.now():%Y-%m-%d %H:%M:%S}",
        }
    )
    # 固定用 LF 换行：这个文件是纳管文件，Windows 上默认的 CRLF 会把整份文件刷成差异。
    store.write_text(
        json.dumps(items, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def artifacts() -> list[dict[str, Any]]:
    store = ensure_home() / "artifacts.json"
    return json.loads(store.read_text(encoding="utf-8") or "[]")


@dataclass
class ArchiveWriter:
    """L3 冷档案：只追加，永不修改，永不压缩。"""

    root: Path = field(default_factory=ensure_home)

    def write(self, shard: str, records: list[dict[str, Any]]) -> Path:
        folder = self.root / "archive"
        folder.mkdir(exist_ok=True)
        path = folder / f"{shard}.jsonl"
        with path.open("a", encoding="utf-8") as f:
            for rec in records:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return path
