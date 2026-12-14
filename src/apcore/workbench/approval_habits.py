"""记住主人在审批上的选择：排序偏好 ＋ **同类免审的常驻授权**（契约 v32 第 32.1 条）。

**记的是什么**：每一类动作（写文件／读文件／联网／外部工具／命令……），
主人上一次选了哪个选项；以及主人是否给这一类**点了「允许，并记住这个习惯」**。

**记住＝什么**（v32 第 32.1 条，取代 v25 第 25.1／25.2 条「只影响排序」的旧口径）：
主人给某一类点了「记住」之后，**同一类动作的后续待批直接放行，不再弹审批**。

**不记的是什么**：不记授权**范围**——记的是"这一类免审"，不是"这个文件免审"。
命中高危命令的动作**照样直接拒**（`sandbox.py` 的 deny 优先于这里的放行）。

**存在哪**：数据目录下的 `state/approval-habits.json`——本机本租户，
不进云、不同步；主人可以一键清掉（清掉后回到"每次都问"）。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

STATE_FILE = "approval-habits.json"

#: 「记住」这个选项的键（写在这里是为了不和 approval_options 循环引用）。
ALLOW_REMEMBER = "allow_remember"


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
    """记一笔：这一类动作，主人选了哪个选项。

    选的是**「允许，并记住这个习惯」**时，**这一类的常驻免审同时生效**
    （契约 v32 第 32.1 条）：之后同类动作直接放行，不再弹审批。
    """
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
    if option_key == ALLOW_REMEMBER:
        # 常驻免审：这一类以后不再逐条问。
        entry["auto"] = True
        entry["auto_since"] = datetime.now().isoformat(timespec="seconds")
    elif entry.get("auto") and option_key != ALLOW_REMEMBER:
        # 主人又改主意了（选了"只放行这一次"或"拒绝"）：这一类恢复成每次都问。
        entry["auto"] = False
        entry.pop("auto_since", None)
    data[category] = entry
    _save(data)


def standing(category: str) -> bool:
    """这一类动作是不是已经记住了「以后不问」。"""
    entry = _load().get(str(category))
    if not isinstance(entry, dict):
        return False
    return bool(entry.get("auto"))


def standing_categories() -> dict[str, str]:
    """已经记住免审的类别 → 记住的时间（界面用来显示"哪几类以后不问"）。"""
    out: dict[str, str] = {}
    for category, entry in _load().items():
        if isinstance(entry, dict) and entry.get("auto"):
            out[str(category)] = str(entry.get("auto_since") or "")
    return out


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
    """清掉记住的习惯（排序偏好与常驻免审一起清掉，回到每次都问）。"""
    _save({})


__all__ = [
    "ALLOW_REMEMBER", "STATE_FILE", "clear", "preferred", "record", "standing",
    "standing_categories", "state_path", "summary",
]
