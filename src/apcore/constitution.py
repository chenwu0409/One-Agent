"""宪法的人工提升通道：把一条约束升级成宪法条款。

为什么要有这一层：
系统的自动提升只到 L1 约束台账为止，**永远不碰 L0 宪法**——
宪法文件上写着"只有人可以修改"，系统自动加条款等于自己给自己发授权。
但反过来说，人想把一条已经反复生效的约束固化成宪法条款时，
今天只能手工编辑文件：没有提议、没有确认、没有快照、没有留痕。

这一层补上的是**人**的那一段流程：

    ① 提议（写下候选条款 + 来源）      → 记进提议台账
    ② 确认（人明确点头）               → 写入宪法 + 快照改动前的旧版
    ③ 留痕（谁、何时、哪一条、旧版在哪）→ 提议台账里可查

硬约定：
1. **自动流程永远不碰宪法**：这一层的写入函数只接受"有确认人"的调用，
   自动提升链路（`memory/promote.py`）根本不引用本模块。
2. **写之前先留旧版快照**：宪法是最高层资产，改错了要能还原。
3. **只追加，不改历史**：宪法里已有条款一个字都不动，新条款追加在硬约束段末尾。
4. **写失败不静默**：写不进去就抛错，不留"看起来成功了"的假象。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .settings import ensure_home

# 提议台账（跟其它 L1 文件一样，只追加）
PROPOSALS_FILE = "constitution_proposals.md"

# 宪法里的硬约束段标题
CONSTRAINTS_HEADING = "## 硬约束（违反即失败，逐字保留）"

PROPOSALS_HEADER = """# L1 宪法条款提议台账

> 这里装的是**人**提出来的宪法条款候选：先提议、再确认，才会写进 L0 宪法。
> 系统自动流程不会往这里写，也不会自己改宪法。
> 只追加，不修改历史。确认一条 = 把状态改成"已生效"，并记下写入的条款号与旧版快照位置。

<!-- 格式：## P-01 · 日期 · 标题 / 条款 / 来源 / 提议人 / 状态 / 生效信息 -->
"""


@dataclass
class Proposal:
    """一条宪法条款提议。"""

    id: str
    title: str = ""
    text: str = ""
    source: str = ""
    by: str = ""
    status: str = "待确认"
    created: str = ""
    applied_clause: str = ""  # 写进宪法后的条款号（如 C3）
    snapshot: str = ""  # 改动前旧版快照路径
    applied_at: str = ""

    @property
    def pending(self) -> bool:
        return self.status == "待确认"

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "text": self.text,
            "source": self.source,
            "by": self.by,
            "status": self.status,
            "created": self.created,
            "applied_clause": self.applied_clause,
            "snapshot": self.snapshot,
            "applied_at": self.applied_at,
        }


# --------------------------------------------------------------------------
# 提议台账读写
# --------------------------------------------------------------------------


def _proposals_path(home: Path | None = None) -> Path:
    return (home or ensure_home()) / PROPOSALS_FILE


def _parse(text: str) -> list[Proposal]:
    """解析提议台账（按 `## P-xx` 分段）。"""
    out: list[Proposal] = []
    for block in re.split(r"^## ", text, flags=re.M)[1:]:
        if not block.strip().startswith("P-"):
            continue
        lines = block.strip().splitlines()
        parts = [p.strip() for p in lines[0].strip().split("·")]
        item = Proposal(
            id=parts[0] if parts else "",
            created=parts[1] if len(parts) > 1 else "",
            title=parts[2] if len(parts) > 2 else "",
        )
        for line in lines[1:]:
            key, _, value = line.strip().lstrip("- ").partition("：")
            value = value.strip()
            if key == "条款":
                item.text = value
            elif key == "来源":
                item.source = value
            elif key == "提议人":
                item.by = value
            elif key == "状态":
                item.status = value
            elif key == "生效条款":
                item.applied_clause = value
            elif key == "旧版快照":
                item.snapshot = value
            elif key == "生效时间":
                item.applied_at = value
        out.append(item)
    return out


def proposals(home: Path | None = None) -> list[Proposal]:
    """全部提议（含已生效的）。"""
    path = _proposals_path(home)
    if not path.exists():
        return []
    return _parse(path.read_text(encoding="utf-8"))


def pending_proposals(home: Path | None = None) -> list[Proposal]:
    """还等着人确认的提议。"""
    return [p for p in proposals(home) if p.pending]


def propose(
    text: str,
    *,
    source: str = "人工提议",
    by: str = "",
    title: str = "",
    home: Path | None = None,
) -> str:
    """记一条宪法条款提议（**不写宪法**），返回提议号。

    提议只是"我想让这条进宪法"，真正写进去要另走 `apply()`。
    """
    body_text = (text or "").strip()
    if not body_text:
        raise ValueError("提议内容不能为空")
    folder = home or ensure_home()
    folder.mkdir(parents=True, exist_ok=True)
    path = _proposals_path(folder)
    if not path.exists():
        path.write_text(PROPOSALS_HEADER, encoding="utf-8")
    seq = len(re.findall(r"^## P-", path.read_text(encoding="utf-8"), re.M)) + 1
    pid = f"P-{seq:02d}"
    head = f"{pid} · {datetime.now():%Y-%m-%d %H:%M} · {(title or body_text)[:60]}"
    body = (
        f"\n## {head}\n\n"
        f"- 条款：{body_text}\n"
        f"- 来源：{source or '人工提议'}\n"
        f"- 提议人：{by or '未署名'}\n"
        f"- 状态：待确认\n"
    )
    with path.open("a", encoding="utf-8") as f:
        f.write(body)
    return pid


# --------------------------------------------------------------------------
# 写入宪法
# --------------------------------------------------------------------------


def _snapshot(home: Path, stamp: str) -> Path:
    """把改动前的宪法整份留一份（宪法是最高层资产，要能还原）。"""
    src = home / "constitution.md"
    folder = home / "history" / "constitution"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"constitution-{stamp}.md"
    if src.exists():
        target.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    return target


def _next_clause_no(text: str) -> int:
    nums = [int(m) for m in re.findall(r"^- C(\d+)", text, re.M)]
    return (max(nums) + 1) if nums else 1


def _insert_clause(text: str, clause_line: str) -> str:
    """把新条款追加到硬约束段末尾（已有条款一个字不动）。"""
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip() == CONSTRAINTS_HEADING:
            start = i
            break
    if start is None:
        # 没有硬约束段：整段建出来，放在文件末尾
        if text and not text.endswith("\n"):
            text += "\n"
        return f"{text}\n{CONSTRAINTS_HEADING}\n\n{clause_line}\n"
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if lines[i].startswith("## "):
            end = i
            break
    # 找到该段最后一个以 "- C" 开头的行，插在它后面
    insert_at = end
    for i in range(end - 1, start, -1):
        if re.match(r"^- C\d+", lines[i].strip()):
            insert_at = i + 1
            break
    lines.insert(insert_at, clause_line)
    return "\n".join(lines) + "\n"


def apply(
    proposal_id: str,
    *,
    by: str = "",
    home: Path | None = None,
) -> dict[str, Any]:
    """确认一条提议，把它写进宪法（**这是人点的动作**）。

    `by` 必须有值——自动流程没有"确认人"，也就走不到这一步。
    返回写进去的条款号与旧版快照路径。
    """
    if not (by or "").strip():
        raise ValueError("写宪法必须有人确认（缺确认人）")

    folder = home or ensure_home()
    items = {p.id: p for p in proposals(folder)}
    target = items.get(proposal_id)
    if target is None:
        raise ValueError(f"提议不存在：{proposal_id}")
    if not target.pending:
        raise ValueError(f"这条提议已经处理过了（{target.status}）")

    constitution_path = folder / "constitution.md"
    if not constitution_path.exists():
        from .memory.layers import bootstrap_in

        bootstrap_in(folder)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    snapshot = _snapshot(folder, stamp)

    old_text = constitution_path.read_text(encoding="utf-8")
    clause_no = _next_clause_no(old_text)
    clause_line = (
        f"- C{clause_no}：{target.text.strip()} "
        f"（来源：{target.source or '人工提议'}；提出于 {target.created}；确认人 {by}）"
    )
    new_text = _insert_clause(old_text, clause_line)
    constitution_path.write_text(new_text, encoding="utf-8")

    _mark_applied(folder, proposal_id, f"C{clause_no}", snapshot, by)
    return {
        "proposal_id": proposal_id,
        "clause": f"C{clause_no}",
        "text": target.text,
        "snapshot": str(snapshot),
        "applied_at": datetime.now().isoformat(timespec="seconds"),
        "by": by,
    }


def _mark_applied(
    home: Path, proposal_id: str, clause: str, snapshot: Path, by: str
) -> None:
    """在提议台账里把状态改成"已生效"（只追加，不改历史段落）。"""
    path = _proposals_path(home)
    if not path.exists():
        return
    lines = path.read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    in_target = False
    for line in lines:
        if line.startswith("## "):
            in_target = line[3:].strip().startswith(proposal_id)
        if in_target and line.strip().startswith("- 状态："):
            out.append("- 状态：已生效")
            out.append(f"- 生效条款：{clause}")
            out.append(f"- 旧版快照：{snapshot}")
            out.append(f"- 生效时间：{datetime.now():%Y-%m-%d %H:%M}")
            out.append(f"- 确认人：{by}")
            continue
        out.append(line)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
