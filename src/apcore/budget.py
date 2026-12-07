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
import math
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from .filelock import FileLock
from .records import Record

STATE_FILE = "task_budget.json"

_LOCK = threading.RLock()


class BudgetUnavailable(ValueError):
    """Budget evidence cannot establish permission to dispatch."""


class BudgetExceeded(BudgetUnavailable):
    """The requested reservation cannot fit the task's remaining budget."""


class BudgetAmount(Record):
    cost_cny: float | None = Field(ge=0, allow_inf_nan=False)
    input_tokens: int = Field(ge=0, strict=True)
    output_tokens: int = Field(ge=0, strict=True)


class BudgetReservation(Record):
    id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    model_key: str = Field(min_length=1)
    bounds: BudgetAmount
    status: Literal["held", "settled", "released", "unknown"]
    actual: BudgetAmount | None = None
    created_at: datetime
    reason: str | None = None

    @model_validator(mode="after")
    def consistent_state(self):
        if self.created_at.tzinfo is None or self.created_at.utcoffset().total_seconds() != 0:
            raise ValueError("budget reservation timestamp must be UTC")
        if self.status in {"held", "released"} and self.actual is not None:
            raise ValueError("undispatched or unresolved reservation cannot have settled usage")
        if self.status == "settled" and self.actual is None:
            raise ValueError("settled reservation requires actual usage")
        if self.status == "unknown" and not self.reason:
            raise ValueError("unknown reservation requires a reason")
        return self


def _lock_path(path: Path) -> Path:
    return path.with_name(path.name + ".lock")


def _add_cost(previous: float, amount: float) -> float:
    return float(Decimal(str(previous)) + Decimal(str(amount)))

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

    raw = limits().get("task_budget", {})
    if not isinstance(raw, dict):
        raise BudgetUnavailable("invalid task budget configuration")
    out: dict[str, float] = {}
    for name, _ in _DIMENSIONS:
        try:
            value = float(raw.get(name, 0) or 0)
        except (TypeError, ValueError) as exc:
            raise BudgetUnavailable("invalid task budget configuration") from exc
        if not math.isfinite(value) or value < 0:
            raise BudgetUnavailable("invalid task budget configuration")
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
    return {"tasks": {}, "reservations": {}}


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return _empty()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("task budget ledger unavailable") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("tasks"), dict):
        raise ValueError("invalid task budget ledger")
    reservations = raw.get("reservations", {})
    if not isinstance(reservations, dict):
        raise BudgetUnavailable("invalid task budget reservations")
    for key, item in reservations.items():
        reservation = BudgetReservation.model_validate(item)
        if key != reservation.id:
            raise BudgetUnavailable("invalid task budget reservation identity")
    return {"tasks": raw["tasks"], "reservations": reservations}


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                prefix=path.name + ".", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _entry(data: dict[str, Any], task_id: str) -> dict[str, Any]:
    tasks = data.get("tasks") or {}
    item = tasks.get(task_id)
    if task_id not in tasks:
        return {"cost_cny": 0.0, "input_tokens": 0, "output_tokens": 0, "calls": 0,
                "cost_unknown_calls": 0}
    if not isinstance(item, dict):
        raise ValueError("invalid task budget entry")
    result = {"cost_cny": float(item.get("cost_cny", 0.0)),
              "input_tokens": int(item.get("input_tokens", 0)),
              "output_tokens": int(item.get("output_tokens", 0)),
              "calls": int(item.get("calls", 0)),
              "cost_unknown_calls": int(item.get("cost_unknown_calls", 0))}
    if any(not math.isfinite(value) or value < 0 for value in result.values()):
        raise ValueError("invalid task budget amount")
    return result


def record(
    task_id: str,
    *,
    cost_cny: float | None = 0.0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    calls: int = 1,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """记一笔这个任务的花费，返回记完之后的累计。

    所有进程共用同一锁；写账失败向调用方报告，不伪造已记账。
    """
    key = str(task_id or "default")
    BudgetAmount(cost_cny=cost_cny, input_tokens=input_tokens, output_tokens=output_tokens)
    if isinstance(calls, bool) or not isinstance(calls, int) or calls < 0:
        raise BudgetUnavailable("invalid task budget call count")
    if cost_cny is not None and cost_cny <= 0 and input_tokens <= 0 and output_tokens <= 0:
        return snapshot(key, tenant_id=tenant_id)
    path = ledger_path(tenant_id)
    with _LOCK, FileLock(_lock_path(path)):
        data = _read(path)
        item = _entry(data, key)
        item["cost_cny"] = _add_cost(item["cost_cny"], cost_cny or 0)
        if cost_cny is None:
            item["cost_unknown_calls"] += calls
        item["input_tokens"] += int(input_tokens or 0)
        item["output_tokens"] += int(output_tokens or 0)
        item["calls"] += int(calls or 0)
        tasks = dict(data.get("tasks") or {})
        tasks[key] = item
        data["tasks"] = tasks
        _write(path, data)
    return snapshot(key, tenant_id=tenant_id)


def reset(task_id: str | None = None, tenant_id: str | None = None) -> None:
    """清掉账（清一个任务，或清这个租户的全部任务）。"""
    path = ledger_path(tenant_id)
    with _LOCK, FileLock(_lock_path(path)):
        data = _read(path)
        relevant = [r for r in data["reservations"].values()
                    if task_id is None or r["task_id"] == str(task_id)]
        if any(r["status"] in {"held", "unknown"} for r in relevant):
            raise BudgetUnavailable("cannot reset unresolved task budget reservations")
        data["tasks"] = ({k:v for k,v in data["tasks"].items() if k != str(task_id)}
                         if task_id is not None else {})
        data["reservations"] = {k:v for k,v in data["reservations"].items()
                                if task_id is not None and v["task_id"] != str(task_id)}
        _write(path, data)


def _call_bounds(model_key: str) -> BudgetAmount:
    from .models import get_spec

    spec = get_spec(model_key)
    if spec.context_window <= 0 or spec.max_output <= 0:
        raise BudgetUnavailable("model call has no registered token bounds")
    prices = (spec.price_in, spec.price_cache_in, spec.price_cache_write, spec.price_out)
    if any(not math.isfinite(price) or price < 0 for price in prices):
        raise BudgetUnavailable("invalid registered model pricing")
    known = spec.local or (spec.price_in > 0 and spec.price_out > 0)
    cost = ((spec.context_window * max(prices[:3]) + spec.max_output * spec.price_out) / 1_000_000
            if known else None)
    return BudgetAmount(cost_cny=math.ceil(cost * 1_000_000) / 1_000_000 if cost is not None else None,
                        input_tokens=spec.context_window, output_tokens=spec.max_output)


def actual_amount(model_key: str, usage: dict[str, Any]) -> BudgetAmount:
    """Require reported token counts; absence is not a zero-usage response."""
    from .observability import cost_of

    # Validate even dimensions whose cap is disabled, before accounting.
    amount = BudgetAmount(cost_cny=None, input_tokens=usage["input_tokens"],
                          output_tokens=usage["output_tokens"])
    known = _call_bounds(model_key).cost_cny is not None
    cost = cost_of(model_key, usage, round_cost=False)["cost_cny"] if known else None
    return amount.model_copy(update={"cost_cny": cost})


def reserve_call(task_id: str, model_key: str, *, offline: bool = False) -> BudgetReservation | None:
    """Atomically admit one call using registered conservative model bounds."""
    key = str(task_id or "default")
    cfg = task_budget_config()
    path = ledger_path()
    with _LOCK, FileLock(_lock_path(path)):
        data = _read(path)
        snap = _snapshot(data, key, cfg)
        if snap["unknown_calls"] or (cfg["max_cost_cny"] > 0 and snap["cost_unknown_calls"]):
            raise BudgetUnavailable("task model usage requires reconciliation")
        if snap["exceeded"]:
            raise BudgetExceeded(snap["reason"])
        if offline or not enabled(cfg):
            return None
        bounds = _call_bounds(model_key)
        for maximum, field in (("max_cost_cny", "cost_cny"), ("max_input_tokens", "input_tokens"),
                               ("max_output_tokens", "output_tokens"), ("max_total_tokens", "total_tokens")):
            if cfg[maximum] <= 0:
                continue
            value = (bounds.input_tokens + bounds.output_tokens if field == "total_tokens"
                     else getattr(bounds, field))
            reserved = snap["reserved"][field]
            if value is None or reserved is None:
                raise BudgetUnavailable("task budget cannot establish model price")
            if snap["spent"][field] + reserved + value > cfg[maximum]:
                raise BudgetExceeded("剩余任务预算不能容纳本次模型规格的保守预留")
        reservation = BudgetReservation(id=str(uuid.uuid4()), task_id=key, model_key=model_key,
            bounds=bounds, status="held", created_at=datetime.now(timezone.utc))
        data["reservations"][reservation.id] = reservation.model_dump(mode="json")
        _write(path, data)
        return reservation


def settle_call(reservation_id: str, actual: BudgetAmount | None) -> BudgetReservation:
    path = ledger_path()
    with _LOCK, FileLock(_lock_path(path)):
        data = _read(path)
        previous = BudgetReservation.model_validate(data["reservations"][reservation_id])
        if previous.status in {"settled", "unknown"}:
            if previous.actual != actual:
                raise BudgetUnavailable("model budget settlement conflicts with recorded usage")
            return previous
        if previous.status != "held":
            raise BudgetUnavailable("released model budget cannot be settled")
        reason = None
        if actual is None:
            reason = "model_usage_unavailable"
        elif (actual.input_tokens > previous.bounds.input_tokens or
              actual.output_tokens > previous.bounds.output_tokens or
              (previous.bounds.cost_cny is not None and
               (actual.cost_cny is None or actual.cost_cny > previous.bounds.cost_cny))):
            reason = "model_usage_exceeds_reserved_bounds"
        updated = previous.model_copy(update={"status": "unknown" if reason else "settled",
                                              "actual": actual, "reason": reason})
        if actual is not None:
            item = _entry(data, previous.task_id)
            item["cost_cny"] = _add_cost(item["cost_cny"], actual.cost_cny or 0)
            item["input_tokens"] += actual.input_tokens
            item["output_tokens"] += actual.output_tokens
            item["calls"] += 1
            data["tasks"][previous.task_id] = item
        data["reservations"][reservation_id] = updated.model_dump(mode="json")
        _write(path, data)
        return updated


def release_call(reservation_id: str) -> BudgetReservation:
    """Only for a call known not to have entered invoke; never expire unknown work."""
    path = ledger_path()
    with _LOCK, FileLock(_lock_path(path)):
        data = _read(path)
        previous = BudgetReservation.model_validate(data["reservations"][reservation_id])
        if previous.status == "released":
            return previous
        if previous.status != "held":
            raise BudgetUnavailable("only an undispatched held budget can be released")
        updated = previous.model_copy(update={"status": "released", "reason": "not_dispatched"})
        data["reservations"][reservation_id] = updated.model_dump(mode="json")
        _write(path, data)
        return updated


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
    path = ledger_path(tenant_id)
    with _LOCK, FileLock(_lock_path(path)):
        return _snapshot(_read(path), key, cfg)


def _snapshot(data, key, cfg):
    spent = _entry(data, key)
    reservations = [BudgetReservation.model_validate(r) for r in data["reservations"].values()
                    if r["task_id"] == key]
    pending = [r for r in reservations if r.status in {"held", "unknown"}]
    reserved = {
        "cost_cny": (None if any(r.bounds.cost_cny is None for r in pending)
                     else round(sum(r.bounds.cost_cny for r in pending), 6)),
        "input_tokens": sum(r.bounds.input_tokens for r in pending),
        "output_tokens": sum(r.bounds.output_tokens for r in pending),
    }
    reserved["total_tokens"] = reserved["input_tokens"] + reserved["output_tokens"]
    unknown_cost = spent["cost_unknown_calls"] + sum(
        1 for r in reservations if r.actual is not None and r.actual.cost_cny is None)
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
    if any(r.status == "unknown" for r in pending):
        over.append("存在模型调用结果或用量未核实的预算占用，需先对账")
    if budget["max_cost_cny"] > 0 and unknown_cost:
        over.append("存在定价未知的历史模型消费，不能据此放行金额预算")
    for maximum, field, label in (("max_cost_cny", "cost_cny", "金额"),
            ("max_input_tokens", "input_tokens", "输入token"),
            ("max_output_tokens", "output_tokens", "输出token"),
            ("max_total_tokens", "total_tokens", "合计token")):
        value = total_tokens if field == "total_tokens" else spent[field]
        if pending and budget[maximum] > 0 and (reserved[field] is None or
                value + reserved[field] >= budget[maximum]):
            over.append("在途预留已占用剩余" + label + "预算")
    is_open = enabled(cfg)
    remaining = None
    if budget["max_cost_cny"] > 0:
        remaining = (None if reserved["cost_cny"] is None or unknown_cost else
                     max(budget["max_cost_cny"] - spent["cost_cny"] - reserved["cost_cny"], 0.0))
    return {
        "task_id": key,
        "enabled": is_open,
        "spent": {
            "cost_cny": spent["cost_cny"],
            "input_tokens": spent["input_tokens"],
            "output_tokens": spent["output_tokens"],
            "total_tokens": total_tokens,
            "calls": spent["calls"],
        },
        "budget": budget,
        "reserved": reserved,
        "pending_calls": len(pending),
        "unknown_calls": sum(r.status == "unknown" for r in pending),
        "cost_unknown_calls": unknown_cost,
        "remaining_cny": remaining,
        "exceeded": bool(over),
        "reason": ("；".join(over) if over else ""),
    }


def check(
    task_id: str,
    tenant_id: str | None = None,
    config: dict[str, float] | None = None,
) -> dict[str, Any]:
    """闸门判定：能不能继续调模型。

    返回 `allowed=True` 表示放行；`allowed=False` 时 `reason` 说明为什么被拦。
    阈值全0且不存在未核实调用时放行；未知不能通过关闭上限清除。
    """
    snap = snapshot(task_id, tenant_id=tenant_id, config=config)
    snap["allowed"] = not bool(snap["exceeded"])
    if not snap["allowed"]:
        snap["reason"] = f"任务预算暂不允许继续（{snap['reason']}），不再调用模型。"
    return snap


def gate(task_id: str, tenant_id: str | None = None) -> dict[str, Any]:
    """给图里用的闸门入口（与 ratelimit.gate 同形）。"""
    return check(task_id, tenant_id=tenant_id)


def tenant_summary(tenant_id: str | None = None) -> dict[str, Any]:
    """这个租户所有任务的花费合计与超线任务数（给用量面板看）。"""
    cfg = task_budget_config()
    path = ledger_path(tenant_id)
    with _LOCK, FileLock(_lock_path(path)):
        data = _read(path)
    tasks = set(data["tasks"]) | {r["task_id"] for r in data["reservations"].values()}
    total_cost = 0.0
    over = 0
    pending = unknown = unknown_cost = 0
    reserved_cost = 0.0
    reserved_cost_known = True
    for key in tasks:
        snap = _snapshot(data, str(key), cfg)
        total_cost += float(snap["spent"]["cost_cny"] or 0.0)
        if snap["exceeded"]:
            over += 1
        pending += snap["pending_calls"]
        unknown += snap["unknown_calls"]
        unknown_cost += snap["cost_unknown_calls"]
        if snap["reserved"]["cost_cny"] is None:
            reserved_cost_known = False
        else:
            reserved_cost += snap["reserved"]["cost_cny"]
    return {
        "enabled": enabled(cfg),
        "budget": cfg,
        "tasks": len(tasks),
        "tasks_over_budget": over,
        "cost_cny": total_cost,
        "reserved_cost_cny": round(reserved_cost, 6) if reserved_cost_known else None,
        "pending_calls": pending,
        "unknown_calls": unknown,
        "cost_unknown_calls": unknown_cost,
    }
