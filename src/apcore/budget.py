"""任务级预算硬闸门：这一轮任务自己最多花多少，超了就停。

为什么要有这道闸：租户限流（`ratelimit`）管的是"一段时间内一共花多少"，
它挡不住**一个任务自己烧掉几百元**。长任务（驱动 MAEF 跑 Coding 这种）
必须自己有一把闸——而且是硬闸：到线就停，不是提醒。

与限流的分工：
- 限流：租户级、滚动窗口、跨任务共享，回答"这个租户这段时间还能不能花"；
- 本模块：任务级、跟着这一轮任务走，回答"**这一轮**还能不能花"。

口径：
- 阈值写在 `config/budgets.yaml` 的 `limits.task_budget`，**不写死在代码里**；
  每一项 0 = 不限（默认关掉这道闸，配了上限才生效）。
- 双口径：钱（cost_cny）与 token（输入 / 输出 / 合计）。任一口径到线即停。
- 账按**任务**记，落租户自己的 `state/task_budget.json`：跨进程、跨重启都在。
- 子 Agent 的花费记到**父任务**头上——否则从子 Agent 绕过去就绕过了闸门。
- 离线假模型的用量不计入（口径同 D-12）：那不是真钱，也不是真的消耗。
- 到线即停时**如实说明原因**，不自动重试、不换模型接着跑。
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

STATE_FILE = "task_budget.json"

_LOCK = threading.RLock()

# 阈值项：名字 → 单位说明（写在这里是为了报错时能说人话）
_DIMENSIONS = (
    ("max_cost_cny", "元"),
    ("max_input_tokens", "输入 token"),
    ("max_output_tokens", "输出 token"),
    ("max_total_tokens", "合计 token"),
)


# --------------------------------------------------------------------------
# 配置
# --------------------------------------------------------------------------


def task_budget_config() -> dict[str, float]:
    """任务级预算阈值（来自 config/budgets.yaml 的 limits.task_budget）。"""
    from .settings import limits

    raw = limits().get("task_budget", {}) or {}
    if not isinstance(raw, dict):
        raw = {}
    out: dict[str, float] = {}
    for name, _ in _DIMENSIONS:
        try:
            value = float(raw.get(name, 0) or 0)
        except (TypeError, ValueError):
            value = 0.0
        out[name] = value if value > 0 else 0.0
    return out


def enabled(config: dict[str, float] | None = None) -> bool:
    """这道闸门开没开。"""
    cfg = config if config is not None else task_budget_config()
    return any(float(cfg.get(name, 0) or 0) > 0 for name, _ in _DIMENSIONS)


# --------------------------------------------------------------------------
# 账本
# --------------------------------------------------------------------------


def ledger_path(tenant_id: str | None = None) -> Path:
    """账本位置（租户自己的目录里）。"""
    from .tenancy import tenant_home

    path = tenant_home(tenant_id) / "state" / STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _empty() -> dict[str, Any]:
    return {"tasks": {}}


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return _empty()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty()
    if not isinstance(raw, dict):
        return _empty()
    tasks = raw.get("tasks")
    return {"tasks": tasks if isinstance(tasks, dict) else {}}


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _entry(data: dict[str, Any], task_id: str) -> dict[str, Any]:
    tasks = data.get("tasks") or {}
    item = tasks.get(task_id)
    if not isinstance(item, dict):
        return {"cost_cny": 0.0, "input_tokens": 0, "output_tokens": 0, "calls": 0}
    return {
        "cost_cny": float(item.get("cost_cny", 0.0) or 0.0),
        "input_tokens": int(item.get("input_tokens", 0) or 0),
        "output_tokens": int(item.get("output_tokens", 0) or 0),
        "calls": int(item.get("calls", 0) or 0),
    }


def record(
    task_id: str,
    *,
    cost_cny: float = 0.0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    calls: int = 1,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """记一笔这个任务的花费，返回记完之后的累计。

    写账失败不阻断业务：这道闸门是保护，不是主流程（与限流同一口径）。
    """
    key = str(task_id or "default")
    if cost_cny <= 0 and input_tokens <= 0 and output_tokens <= 0:
        return snapshot(key, tenant_id=tenant_id)
    path = ledger_path(tenant_id)
    with _LOCK:
        data = _read(path)
        item = _entry(data, key)
        item["cost_cny"] = round(item["cost_cny"] + float(cost_cny or 0.0), 6)
        item["input_tokens"] += int(input_tokens or 0)
        item["output_tokens"] += int(output_tokens or 0)
        item["calls"] += int(calls or 0)
        tasks = dict(data.get("tasks") or {})
        tasks[key] = item
        data["tasks"] = tasks
        try:
            _write(path, data)
        except OSError:
            pass
    return snapshot(key, tenant_id=tenant_id)


def reset(task_id: str | None = None, tenant_id: str | None = None) -> None:
    """清掉账（清一个任务，或清这个租户的全部任务）。"""
    path = ledger_path(tenant_id)
    with _LOCK:
        try:
            if task_id is None:
                if path.exists():
                    path.unlink()
                return
            data = _read(path)
            tasks = dict(data.get("tasks") or {})
            tasks.pop(str(task_id), None)
            data["tasks"] = tasks
            _write(path, data)
        except OSError:
            pass


# --------------------------------------------------------------------------
# 闸门
# --------------------------------------------------------------------------


def snapshot(
    task_id: str,
    tenant_id: str | None = None,
    config: dict[str, float] | None = None,
) -> dict[str, Any]:
    """这个任务现在花了多少、离闸门还有多远。"""
    key = str(task_id or "default")
    cfg = config if config is not None else task_budget_config()
    with _LOCK:
        spent = _entry(_read(ledger_path(tenant_id)), key)
    total_tokens = spent["input_tokens"] + spent["output_tokens"]
    budget = dict(cfg)
    over: list[str] = []
    if budget["max_cost_cny"] > 0 and spent["cost_cny"] >= budget["max_cost_cny"]:
        over.append(
            f"已花 {spent['cost_cny']:.4f} 元（上限 {budget['max_cost_cny']:.4f} 元）"
        )
    if budget["max_input_tokens"] > 0 and spent["input_tokens"] >= budget["max_input_tokens"]:
        over.append(
            f"已用输入 {spent['input_tokens']} token"
            f"（上限 {int(budget['max_input_tokens'])}）"
        )
    if budget["max_output_tokens"] > 0 and spent["output_tokens"] >= budget["max_output_tokens"]:
        over.append(
            f"已用输出 {spent['output_tokens']} token"
            f"（上限 {int(budget['max_output_tokens'])}）"
        )
    if budget["max_total_tokens"] > 0 and total_tokens >= budget["max_total_tokens"]:
        over.append(
            f"已用合计 {total_tokens} token（上限 {int(budget['max_total_tokens'])}）"
        )
    is_open = enabled(cfg)
    remaining = None
    if budget["max_cost_cny"] > 0:
        remaining = round(max(budget["max_cost_cny"] - spent["cost_cny"], 0.0), 6)
    return {
        "task_id": key,
        "enabled": is_open,
        "spent": {
            "cost_cny": round(spent["cost_cny"], 6),
            "input_tokens": spent["input_tokens"],
            "output_tokens": spent["output_tokens"],
            "total_tokens": total_tokens,
            "calls": spent["calls"],
        },
        "budget": budget,
        "remaining_cny": remaining,
        "exceeded": bool(is_open and over),
        "reason": ("；".join(over) if over else ""),
    }


def check(
    task_id: str,
    tenant_id: str | None = None,
    config: dict[str, float] | None = None,
) -> dict[str, Any]:
    """闸门判定：能不能继续调模型。

    返回 `allowed=True` 表示放行；`allowed=False` 时 `reason` 说明为什么被拦。
    闸门没开（阈值全是 0）时一律放行。
    """
    snap = snapshot(task_id, tenant_id=tenant_id, config=config)
    if not snap["enabled"]:
        snap["allowed"] = True
        return snap
    snap["allowed"] = not bool(snap["exceeded"])
    if not snap["allowed"]:
        snap["reason"] = (
            f"本轮任务的预算已用尽（{snap['reason']}），已停止本轮，不再调用模型。"
            "可以调高任务预算上限，或拆分成更小的任务。"
        )
    return snap


def gate(task_id: str, tenant_id: str | None = None) -> dict[str, Any]:
    """给图里用的闸门入口（与 ratelimit.gate 同形）。"""
    return check(task_id, tenant_id=tenant_id)


def tenant_summary(tenant_id: str | None = None) -> dict[str, Any]:
    """这个租户所有任务的花费合计与超线任务数（给用量面板看）。"""
    cfg = task_budget_config()
    with _LOCK:
        data = _read(ledger_path(tenant_id))
    tasks = data.get("tasks") or {}
    total_cost = 0.0
    over = 0
    for key in tasks:
        snap = snapshot(str(key), tenant_id=tenant_id)
        total_cost += float(snap["spent"]["cost_cny"] or 0.0)
        if snap["exceeded"]:
            over += 1
    return {
        "enabled": enabled(cfg),
        "budget": cfg,
        "tasks": len(tasks),
        "tasks_over_budget": over,
        "cost_cny": round(total_cost, 6),
    }
