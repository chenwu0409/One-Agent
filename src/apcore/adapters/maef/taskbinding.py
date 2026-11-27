"""任务卡绑定：这一轮做的是哪张卡、哪几条验收条目。

真实 MAEF 在**准备阶段**（冻结材料之前、任何进程之前）核对这件事：
`readTaskBinding(projectDir, installRoot, taskRef)`。

规则（源码核对，2026-11-27）：

- 账本是项目自己的 `.sop/tasks.json`（安装目录里的策略文件可以改这个约定）；
- 卡必须在账本里、**没关闭**、**带验收条目**；
- 卡上可以用 `round_acceptance_ac_ids` 收窄本轮交付的验收条目，
  收窄出来的条目必须是这张卡持有的；
- 任何一条不满足 → **准备阶段就拒**，不冻结材料、不起会话。

**为什么 One Agent 要自己核对一遍**：真实 MAEF 会核对，但离线替身也要按
同一口径核对——替身比真身宽松，验证就失去意义。而且这个核对是**提交前**
就能做的：卡片不在账本里，就不必先跑一遍 MAEF 再被拒。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# 关闭状态的卡不是新一轮的卡
CLOSED_STATUSES = ("done", "closed", "cancelled", "canceled", "abandoned")

# 账本的默认位置（相对项目目录）
DEFAULT_LEDGER_REFERENCE = ".sop/tasks.json"


@dataclass
class TaskBinding:
    """一张卡与本轮的绑定。"""

    id: str
    title: str = ""
    status: str = ""
    acceptance: list[str] = field(default_factory=list)
    card_acceptance: list[str] = field(default_factory=list)
    narrowed: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status,
            "acceptance": list(self.acceptance),
            "card_acceptance": list(self.card_acceptance),
            "narrowed": self.narrowed,
        }


def ledger_path(project_dir: Path | str, install_root: Path | str = "") -> Path:
    """账本位置（项目自己的 `.sop/tasks.json`）。"""
    roots = [Path(project_dir)]
    if install_root:
        roots.append(Path(install_root))
    for root in roots:
        asset = root / "policies" / "coding-team.json"
        if asset.exists():
            try:
                data = json.loads(asset.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            for rule in data.get("project_rules") or []:
                if not isinstance(rule, dict):
                    continue
                if rule.get("kind") != "task_ledger":
                    continue
                reference = str(rule.get("reference") or "").strip()
                if not reference:
                    continue
                if Path(reference).is_absolute():
                    return Path(reference)
                return root / Path(reference)
    return Path(project_dir) / Path(DEFAULT_LEDGER_REFERENCE)


def read_task_binding(
    project_dir: Path | str,
    task_ref: str,
    *,
    install_root: Path | str = "",
) -> tuple[TaskBinding | None, str, str]:
    """核对这一轮绑定的任务卡。

    返回 `(绑定, 问题码, 人话理由)`：绑定为 `None` 时后两个字段说明为什么。
    问题码与真实 MAEF 一致（`task_ref_missing` / `task_ledger_unreadable` /
    `task_card_missing` / `task_card_closed` / `task_card_without_acceptance` /
    `task_acceptance_subset_invalid`）。
    """
    reference = str(task_ref or "").strip()
    if not reference:
        return None, "task_ref_missing", "这一轮没有写任务卡"

    ledger = ledger_path(project_dir, install_root)
    if not ledger.exists():
        return (
            None,
            "task_ledger_unreadable",
            f"项目的账本不存在：{ledger}",
        )
    try:
        data = json.loads(ledger.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, "task_ledger_unreadable", f"项目的账本不是 JSON：{exc}"

    tasks = data.get("tasks") if isinstance(data, dict) else None
    for card in tasks or []:
        if not isinstance(card, dict):
            continue
        if str(card.get("id", "")) != reference:
            continue
        status = str(card.get("status", ""))
        acceptance = [
            str(x)
            for x in (card.get("ac_ids") or [])
            if isinstance(x, str) and x.strip()
        ]
        if status.strip().lower() in CLOSED_STATUSES:
            return (
                None,
                "task_card_closed",
                f"账本上的卡 {reference} 已经关闭（{status}）",
            )
        if not acceptance:
            return (
                None,
                "task_card_without_acceptance",
                f"账本上的卡 {reference} 没有验收条目",
            )
        subset = [
            str(x)
            for x in (card.get("round_acceptance_ac_ids") or [])
            if isinstance(x, str) and x.strip()
        ]
        unknown = [x for x in subset if x not in acceptance]
        if unknown:
            return (
                None,
                "task_acceptance_subset_invalid",
                f"卡 {reference} 指定本轮验收条目 {'、'.join(unknown)}，"
                f"但这张卡持有的是 {'、'.join(acceptance)}",
            )
        round_acceptance = list(dict.fromkeys(subset)) if subset else list(acceptance)
        return (
            TaskBinding(
                id=reference,
                title=str(card.get("title", "")),
                status=status,
                acceptance=round_acceptance,
                card_acceptance=list(acceptance),
                narrowed=bool(subset) and len(round_acceptance) < len(acceptance),
            ),
            "",
            "",
        )
    return (
        None,
        "task_card_missing",
        f"账本 {ledger} 里没有卡 {reference}",
    )


def binding_text(binding: TaskBinding) -> str:
    """绑定说明（写进受管任务正文的那一段）。"""
    acceptance = "、".join(f"`{x}`" for x in binding.acceptance)
    remaining = [x for x in binding.card_acceptance if x not in binding.acceptance]
    lines = [
        f"本轮任务卡：`{binding.id}`（{binding.title}；账本状态：{binding.status}）。",
        f"本轮验收条目：{acceptance}——取自该卡；宿主在准备阶段已核对该卡存在于本项目账本、"
        "处于未关闭状态并载有这些验收条目。",
    ]
    if remaining:
        lines.append(
            "本轮不处理该卡遗留项：该卡上除上述验收条目以外的内容——其余验收条目、"
            "该卡登记的实现／测试／证据清单、以及该卡的历史状态与遗留问题——一律不在本轮范围内。"
            "本轮不得顺手处理它们，也不得据此扩大写面或命令面；需要处理的，另开轮次并另绑任务卡。"
        )
    return "\n".join(lines)
