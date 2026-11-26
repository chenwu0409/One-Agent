"""限流：按花费上限，防止单个调用方把模型预算打爆。

为什么按"花费"而不是按"次数"：
一次调用可能花 0.001 元，也可能花 5 元（长上下文 × 大输出）。
按次数限流挡不住真正花钱的那次调用；而花费是唯一跟"钱"同口径的东西，
与现有的预算闸门是同一套尺子（都是按真实成本判断）。

口径（与 D-13 一致）：
- **窗口**内累计花费超过上限 → 拒绝新的调用。闸门设三道，缺一道就能被绕开：
  1. 提交任务时（`service.submit_run`）：超了就直接拒，调用方立刻拿到 429；
  2. 调模型前（主图 agent/finalize、子 Agent agent/finalize）：再拦一次——
     一轮任务可能跑很久，提交时还没超，跑着跑着就超了；
  3. 每次真实模型调用后记账（`record_model_call`）：账是跨进程、跨重启的，
     所以这道闸门不是"进程内计数"，重启服务绕不过去。
- 上限写在 `config/budgets.yaml` 的 `limits.rate_limit` 里，
  **0 表示不限**（默认不限，配了才生效）；
- 账落在**租户自己的** `state/spend_ledger.json`——跨租户不串。

**离线假模型不计入、也不被拦**：
自检与 CI 的假模型报回来的用量是写死的假数字，按真价格折算出来的"花费"也是假的，
拿它去限流会误伤真实使用。口径与 D-12（离线用量不参与校准）保持一致。
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

STATE_FILE = "spend_ledger.json"

_LOCK = threading.RLock()


# --------------------------------------------------------------------------
# 配置
# --------------------------------------------------------------------------


def rate_limit_config() -> dict[str, Any]:
    """限流配置（来自 config/budgets.yaml 的 limits.rate_limit）。"""
    from .settings import limits

    raw = limits().get("rate_limit", {}) or {}
    if not isinstance(raw, dict):
        raw = {}
    try:
        window_hours = float(raw.get("window_hours", 24) or 0)
    except (TypeError, ValueError):
        window_hours = 24.0
    try:
        max_cost = float(raw.get("max_cost_cny", 0) or 0)
    except (TypeError, ValueError):
        max_cost = 0.0
    return {
        "window_hours": window_hours if window_hours > 0 else 24.0,
        "max_cost_cny": max_cost if max_cost > 0 else 0.0,
    }


# --------------------------------------------------------------------------
# 账本
# --------------------------------------------------------------------------


def ledger_path(tenant_id: str | None = None) -> Path:
    """账本位置（租户自己的目录里）。

    给了租户号就用它；不给就用当前作用域里的租户。
    """
    from .tenancy import tenant_home

    path = tenant_home(tenant_id) / "state" / STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _empty() -> dict[str, Any]:
    return {
        "window_started_at": datetime.now().isoformat(timespec="seconds"),
        "cost_cny": 0.0,
        "calls": 0,
    }


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return _empty()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty()
    if not isinstance(raw, dict):
        return _empty()
    data = _empty()
    data["window_started_at"] = str(raw.get("window_started_at") or data["window_started_at"])
    try:
        data["cost_cny"] = float(raw.get("cost_cny", 0) or 0)
    except (TypeError, ValueError):
        data["cost_cny"] = 0.0
    try:
        data["calls"] = int(raw.get("calls", 0) or 0)
    except (TypeError, ValueError):
        data["calls"] = 0
    return data


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _window_expired(data: dict[str, Any], window_hours: float) -> bool:
    try:
        started = datetime.fromisoformat(str(data.get("window_started_at") or ""))
    except ValueError:
        return True
    return datetime.now() - started >= timedelta(hours=window_hours)


def record_spend(cost_cny: float, calls: int = 1, tenant_id: str | None = None) -> None:
    """记一笔花费（窗口滚动：过期的窗口自动重开）。"""
    if cost_cny <= 0 and calls <= 0:
        return
    cfg = rate_limit_config()
    path = ledger_path(tenant_id)
    with _LOCK:
        data = _read(path)
        if _window_expired(data, cfg["window_hours"]):
            data = _empty()
        data["cost_cny"] = round(float(data["cost_cny"]) + float(cost_cny), 6)
        data["calls"] = int(data["calls"]) + int(calls)
        try:
            _write(path, data)
        except OSError:
            pass  # 写账失败不阻断业务（限流是保护，不是主流程）


def record_model_call(key: str, message: Any, tenant_id: str | None = None) -> float:
    """记一次模型调用的花费，返回这次花了多少钱。

    离线假模型的用量不计（口径同 D-12）——那不是真钱。
    """
    from .memory.calibration import is_offline_sample

    if is_offline_sample(message):
        return 0.0
    usage = getattr(message, "usage_metadata", None)
    if not usage:
        return 0.0
    from .observability import cost_of

    detail = cost_of(key, dict(usage))
    cost = float(detail.get("cost_cny", 0.0) or 0.0)
    record_spend(cost, calls=1, tenant_id=tenant_id)
    return cost


def snapshot(tenant_id: str | None = None) -> dict[str, Any]:
    """当前窗口的花费与上限（给接口与自检看）。"""
    cfg = rate_limit_config()
    path = ledger_path(tenant_id)
    with _LOCK:
        data = _read(path)
    expired = _window_expired(data, cfg["window_hours"])
    cost = 0.0 if expired else float(data["cost_cny"])
    calls = 0 if expired else int(data["calls"])
    cap = float(cfg["max_cost_cny"])
    remaining = None if cap <= 0 else round(max(cap - cost, 0.0), 6)
    return {
        "enabled": cap > 0,
        "window_hours": float(cfg["window_hours"]),
        "max_cost_cny": cap,
        "cost_cny": round(cost, 6),
        "calls": calls,
        "remaining_cny": remaining,
        "exceeded": bool(cap > 0 and cost >= cap),
        "reason": "",
    }


def check(tenant_id: str | None = None) -> dict[str, Any]:
    """能不能继续调用。超了就填上原因。"""
    snap = snapshot(tenant_id)
    if not snap["enabled"]:
        return snap
    if snap["exceeded"]:
        snap["reason"] = (
            f"本租户在最近 {snap['window_hours']:.0f} 小时的花费已达上限 "
            f"{snap['max_cost_cny']} 元（已用 {snap['cost_cny']} 元），本轮不再调用模型。"
        )
    return snap


# --------------------------------------------------------------------------
# 闸门
# --------------------------------------------------------------------------


def is_offline_model(model: Any) -> bool:
    """这个模型是不是离线假模型（不花钱，也就不受限流约束）。"""
    return bool(getattr(model, "apcore_offline", False))


def gate(model: Any = None, tenant_id: str | None = None) -> dict[str, Any]:
    """限流闸门：能不能调模型。

    返回 `allowed=True` 表示放行；`allowed=False` 时 `reason` 说明为什么被拦。
    离线假模型直接放行——它不花钱。
    """
    if model is not None and is_offline_model(model):
        snap = snapshot(tenant_id)
        snap["allowed"] = True
        snap["offline"] = True
        return snap
    snap = check(tenant_id)
    snap["allowed"] = not bool(snap.get("exceeded"))
    return snap


def reset(tenant_id: str | None = None) -> None:
    """清掉账本（窗口重开）。"""
    path = ledger_path(tenant_id)
    with _LOCK:
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass
