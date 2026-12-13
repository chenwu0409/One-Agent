"""记住主人在审批上的选择：只存在本机，用来把常用项排在最前（契约 v25）。

**记的是什么**：每一类动作（写文件／读文件／联网／外部工具／命令……），
主人上一次选了哪个选项。下一条同类待批出来时，把那一项排到第一位。

**不记的是什么**：不记授权本身。"记住"不等于"以后都别问"——
写文件每一次仍然要停一次（既有纪律，见契约 v21 第二十一节）。

**存在哪**：数据目录下的 `state/approval-habits.json`——本机本租户，
不进云、不同步；主人可以一键清掉（清掉后回到默认顺序）。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

STATE_FILE = "approval-habits.json"


def state_path() -> Path:
    from ..settings import ensure_home

    return ensure_home() / "state" / STATE_FILE


def _load() -> dict[str, Any]:
    path = state_path()
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return raw


def _save(data: dict[str, Any]) -> None:
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def record(category: str, option_key: str) -> None:
    """记一笔：这一类动作，主人选了哪个选项。"""
    if not category or not option_key:
        return
    data = _load()
    entry = data.get(category)
    if not isinstance(entry, dict):
        entry = {}
    counts = entry.get("counts")
    if not isinstance(counts, dict):
        counts = {}
    counts[option_key] = int(counts.get(option_key, 0) or 0) + 1
    entry["counts"] = counts
    entry["last"] = option_key
    data[category] = entry
    _save(data)


def preferred(category: str) -> str:
    """这一类动作，主人最常选哪个（没有历史就空串＝按默认顺序）。"""
    entry = _load().get(category)
    if not isinstance(entry, dict):
        return ""
    counts = entry.get("counts")
    if not isinstance(counts, dict) or not counts:
        return ""
    # 选得最多的那项；一样多就按最近一次选的那项。
    best_key = ""
    best_count = 0
    for key, value in counts.items():
        count = int(value or 0)
        if count > best_count:
            best_key, best_count = str(key), count
    if not best_key:
        return ""
    last = str(entry.get("last") or "")
    if last and int(counts.get(last, 0) or 0) == best_count:
        best_key = last
    return best_key


def summary() -> dict[str, str]:
    """各类动作记住的选择（界面设置页用来看一眼）。"""
    data = _load()
    out: dict[str, str] = {}
    for category, entry in data.items():
        if isinstance(entry, dict):
            out[str(category)] = str(entry.get("last") or "")
    return out


def clear() -> None:
    """清掉记住的习惯（回到默认顺序）。"""
    _save({})


__all__ = ["STATE_FILE", "clear", "preferred", "record", "state_path", "summary"]
