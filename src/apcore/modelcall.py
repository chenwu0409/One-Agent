"""任务模型调用的统一入口（连通性诊断与显式评测探测另有入口）。

为什么收口到一处：模型调用是这套系统里最贵、最容易出事的一步。
以前主图里有三处 `model.invoke`（干活、自检、收尾），每一处的闸门都不一样——
一处查了上下文窗口，另一处没查；一处查了预算，另一处查了限流。
结果就是「有的调用能绕过去」，而绕过去的那次要么白花钱，要么撞窗口。

收口之后，每一次调用都过同一串闸门，顺序固定：

    ① 停止信号    —— 主人叫停了就不再发请求
    ② 上下文窗口  —— 装不下就**一个请求都不发**（发出次数为零）
    ③ 租户限流    —— 这段时间还能不能花
    ④ 任务预算    —— 这一轮自己还能不能花
    ⑤ 真的调用    —— 带超时
    ⑥ 记账        —— 用量与费用落账

出错时按**类别**返回（超时 / 限流 / 鉴权 / 上游故障 / 被叫停 / 超窗 / 超预算），
调用方拿类别决定怎么报状态，不用去猜异常文本。

预算耗尽之后，**自检与收尾不再调用**——它们也走这个入口，
闸门在入口这一层，不依赖调用方自觉。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence, Callable, Literal

from langchain_core.messages import AIMessage, BaseMessage

from . import cancel
from . import ratelimit as rl
from .memory import calibration
from .memory.assemble import raw_estimate_messages
from . import models as model_registry
from .models import METER
from .observability import node_patch
from .settings import budget_for


def get_spec(key: str):
    """Resolve the model spec when it is needed, not when this module loads.

    This module is imported lazily. Binding the lookup at import time would
    freeze the registry state that existed at that moment, so a later change
    (a model removed, a stub installed) would be ignored.
    """
    return model_registry.get_spec(key)

# --------------------------------------------------------------------------
# 错误类别
# --------------------------------------------------------------------------

KIND_CANCELED = "canceled"  # 主人叫停
KIND_CONTEXT = "context_exceeded"  # 上下文装不下（请求没发出去）
KIND_BUDGET = "budget_exhausted"  # 这一轮任务预算用尽
KIND_RATE_LIMIT = "rate_limited"  # 租户花费到上限
KIND_TIMEOUT = "timeout"  # 接口超时
KIND_AUTH = "auth"  # 接入信息不对
KIND_UPSTREAM = "upstream"  # 上游其它故障
KIND_RESPONSE_TRUNCATED = "response_truncated"  # 已收到且计费，但供应商明确未完整生成
KIND_CONTROL = "control_unavailable"  # 控制或结算不可核实，不采用正常结果


@dataclass
class CallOutcome:
    """一次模型调用的结果。

    成功：`ok=True`，`message` 是模型的回复。
    失败：`ok=False`，`kind` 说明问题，`detail` 供展示；可保留 message 作为失败证据，调用方不得执行或采纳它。
    """

    ok: bool
    message: AIMessage | None = None
    kind: str = ""
    error: str = ""
    detail: str = ""
    model: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    dispatch_state: Literal["not_dispatched", "response_received", "unknown"] | None = None

    @property
    def stopped(self) -> bool:
        """这一类失败是不是「别再调了」。"""
        return self.kind in (
            KIND_CANCELED,
            KIND_CONTEXT,
            KIND_BUDGET,
            KIND_RATE_LIMIT,
            KIND_CONTROL,
            KIND_RESPONSE_TRUNCATED,
        )


# --------------------------------------------------------------------------
# 记账
# --------------------------------------------------------------------------


def record_usage(
    key: str,
    ai: AIMessage,
    trace: Any = None,
    task_id: str = "",
) -> dict[str, Any]:
    """记一次调用的用量与费用。

    口径全部来自模型返回的真实用量（usage_metadata），不是猜的。
    离线假模型的用量是脚本里写死的假数字，不参与任务预算记账。
    """
    usage = getattr(ai, "usage_metadata", None)
    if not usage:
        return {}
    METER.record(key, dict(usage))
    cost = rl.record_model_call(key, ai)
    if task_id and not calibration.is_offline_sample(ai):
        from . import budget as budget_mod

        try:
            cost_amount = budget_mod.actual_amount(key, dict(usage)).cost_cny
        except KeyError:
            cost_amount = None  # An unregistered price is not a free model call.

        budget_mod.record(
            task_id,
            cost_cny=cost_amount,
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
        )
    if trace is not None:
        try:
            trace.write("usage", model=key, **dict(usage), total=METER.snapshot(), cost_cny=cost)
        except Exception:  # noqa: BLE001  写不进去也不能让任务停摆
            pass
    return dict(usage)


def calibrate_tokens(
    key: str,
    ai: AIMessage,
    sent: Sequence[BaseMessage],
    trace: Any = None,
    extra_raw: int = 0,
) -> None:
    """用模型报回来的真实 input_tokens 校准我们的 token 估算。

    只改「我们认为这段话值多少 token」，不改内容。
    """
    usage = getattr(ai, "usage_metadata", None) or {}
    actual = int(usage.get("input_tokens") or 0)
    if actual <= 0:
        return
    if calibration.is_offline_sample(ai):
        if trace is not None:
            try:
                trace.write("token_calibration_skipped", model=key, reason="offline_fake")
            except Exception:  # noqa: BLE001
                pass
        return
    estimated = raw_estimate_messages(sent) + extra_raw
    if calibration.observe(actual, estimated, model=key):
        if trace is not None:
            try:
                trace.write(
                    "token_calibration",
                    model=key,
                    actual=actual,
                    estimated=estimated,
                    slope=round(calibration.slope(key), 4),
                    offset=round(calibration.offset(key), 4),
                )
            except Exception:  # noqa: BLE001
                pass


def record_node_usage(
    model_key: str, node: str, usage: dict[str, Any] | None, estimated: int
) -> dict[str, Any]:
    """按节点记账（钱花在哪一段）。"""
    patch = node_patch(model_key, usage, estimated=estimated)
    METER.record_node(node, patch)
    return patch


# --------------------------------------------------------------------------
# 闸门
# --------------------------------------------------------------------------


def _context_blocked(
    key: str,
    estimated_tokens: int,
    output_reserve: int,
    profile: str | None,
) -> str:
    """装不下就返回一句说明；装得下返回空串。

    这里的判定**必须发生在请求发出之前**：超窗的请求一旦发出去，
    钱已经花了，而且必然被上游拒——两头亏。
    """
    try:
        spec = get_spec(key)
    except Exception:  # noqa: BLE001  取不到规格就不拦（拦了会误杀）
        return ""
    window = int(getattr(spec, "context_window", 0) or 0)
    if window <= 0:
        return ""
    reserve = output_reserve
    if reserve <= 0:
        try:
            reserve = int(budget_for(profile).get("output_reserve", 0) or 0)
        except Exception:  # noqa: BLE001
            reserve = 0
    if estimated_tokens + reserve <= window:
        return ""
    return (
        f"这次请求装不下：预计 {estimated_tokens} token + 预留 {reserve} token "
        f"超过 {key} 的上下文窗口 {window}。已压缩仍超上限，本轮不再发请求。"
    )


def _classify_error(exc: Exception) -> str:
    """把异常归到一类（决定对外怎么报）。"""
    name = type(exc).__name__
    text = str(exc).lower()
    if "ratelimit" in name.lower() or "429" in text or "too many requests" in text:
        return KIND_RATE_LIMIT
    if "timeout" in name.lower() or "timed out" in text or "timeout" in text:
        return KIND_TIMEOUT
    if "auth" in name.lower() or "401" in text or "403" in text or "unauthorized" in text:
        return KIND_AUTH
    return KIND_UPSTREAM


_KIND_DETAIL = {
    KIND_RESPONSE_TRUNCATED: "模型响应触及输出上限，结果不完整；本次用量已记录，未采用为正常结果。",
    KIND_CONTROL: "调用控制或记录未确认，不能继续采用正常模型结果。",
    KIND_CANCELED: "已按你的要求停止，本次调用没有发出。",
    KIND_CONTEXT: "上下文装不下这次请求，本次调用没有发出。",
    KIND_BUDGET: "这一轮任务自己的预算已用尽，本次调用没有发出。",
    KIND_RATE_LIMIT: "本租户的调用额度已到上限，本次调用没有发出。",
    KIND_TIMEOUT: "模型接口超时，本次调用失败。",
    KIND_AUTH: "模型接入信息不对（鉴权没通过），本次调用失败。",
    KIND_UPSTREAM: "模型接口报错，本次调用失败。",
}


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------


def call_model(
    *,
    key: str,
    model: Any,
    payload: Sequence[BaseMessage],
    thread_id: str = "",
    trace: Any = None,
    node: str = "",
    estimated_tokens: int = 0,
    output_reserve: int = 0,
    over_hard: bool = False,
    profile: str | None = None,
    report: dict[str, Any] | None = None,
    calibrate_extra: int = 0,
    timeout: float | None = None,
    budget_task_id: str = "",
    preflight: Callable[[], None] | None = None,
) -> CallOutcome:
    """调一次模型。所有委托任务的模型调用都必须走这里。

    返回 `CallOutcome`：成功带 `message`，失败带 `kind` 与 `detail`。
    """
    def undispatched(**fields):
        return CallOutcome(dispatch_state="not_dispatched", **fields)

    # ① 停止信号：主人叫停了就不再发请求。
    if ((thread_id and cancel.stop_requested(thread_id))
            or (budget_task_id and cancel.stop_requested(budget_task_id))):
        return undispatched(
            ok=False,
            kind=KIND_CANCELED,
            error="stopped by user",
            detail=_KIND_DETAIL[KIND_CANCELED],
            model=key,
        )

    # ② 上下文窗口：装不下就一个请求都不发。
    blocked = _context_blocked(key, estimated_tokens, output_reserve, profile)
    if blocked or over_hard:
        detail = blocked or "载荷已越过本轮预算的硬上限，本轮不再发请求。"
        if trace is not None:
            try:
                trace.write("context_blocked", model=key, detail=detail, tokens=estimated_tokens)
            except Exception:  # noqa: BLE001
                pass
        return undispatched(
            ok=False,
            kind=KIND_CONTEXT,
            error=detail,
            detail=detail,
            model=key,
        )

    # ③ 租户限流。
    try:
        verdict = rl.gate(model)
    except Exception:  # noqa: BLE001  控制不可用时不能派发付费调用
        return undispatched(ok=False, kind=KIND_CONTROL, model=key,
                           detail="限流检查暂不可用，未发出模型请求。")
    if not verdict.get("allowed"):
        reason = str(verdict.get("reason") or "本租户花费已达上限，本轮不再调用模型。")
        if trace is not None:
            try:
                trace.write("rate_limited", reason=reason)
            except Exception:  # noqa: BLE001
                pass
        return undispatched(
            ok=False,
            kind=KIND_RATE_LIMIT,
            error=reason,
            detail=_KIND_DETAIL[KIND_RATE_LIMIT],
            model=key,
        )

    # ④ 任务预算：这一轮自己还能不能花。
    accounting_id = budget_task_id or thread_id
    reservation = None
    if accounting_id:
        from . import budget as budget_mod

        try:
            budget_verdict = budget_mod.check(accounting_id)
        except Exception:  # noqa: BLE001
            return undispatched(ok=False, kind=KIND_CONTROL, model=key,
                               detail="任务预算检查暂不可用，未发出模型请求。")
        if not budget_verdict.get("allowed"):
            reason = str(
                budget_verdict.get("reason") or "本轮任务的预算已用尽，本轮不再调用模型。"
            )
            if trace is not None:
                try:
                    trace.write(
                        "task_budget_blocked",
                        reason=reason,
                        spent=budget_verdict.get("spent"),
                    )
                except Exception:  # noqa: BLE001
                    pass
            return undispatched(
                ok=False,
                kind=KIND_BUDGET,
                error=reason,
                detail=_KIND_DETAIL[KIND_BUDGET],
                model=key,
            )

        try:
            reservation = budget_mod.reserve_call(accounting_id, key, offline=rl.is_offline_model(model))
        except budget_mod.BudgetExceeded as exc:
            return undispatched(ok=False, kind=KIND_BUDGET, model=key, detail=str(exc))
        except Exception:
            return undispatched(ok=False, kind=KIND_CONTROL, model=key,
                               detail="任务预算无法安全预留，未发出模型请求。")
    else:
        from . import budget as budget_mod
        try:
            if budget_mod.enabled():
                return undispatched(ok=False, kind=KIND_CONTROL, model=key,
                                   detail="模型调用缺少任务预算身份，未发出请求。")
        except Exception:
            return undispatched(ok=False, kind=KIND_CONTROL, model=key,
                               detail="任务预算检查暂不可用，未发出请求。")

    try:
        if ((thread_id and cancel.stop_requested(thread_id))
                or (budget_task_id and cancel.stop_requested(budget_task_id))):
            if reservation is not None:
                budget_mod.release_call(reservation.id)
            return undispatched(ok=False, kind=KIND_CANCELED, model=key,
                               detail=_KIND_DETAIL[KIND_CANCELED])
        if preflight is not None:
            preflight()
    except Exception:
        if reservation is not None:
            try:
                budget_mod.release_call(reservation.id)
            except Exception:
                pass  # Held evidence survives a failed release; never silently erase it.
        return undispatched(ok=False, kind=KIND_CONTROL, model=key,
                           detail="执行上下文校验未通过，未发出模型请求。")
    # ⑤ 真的调用。
    try:
        ai = model.invoke(list(payload))
    except Exception as exc:  # noqa: BLE001  接口报错要能停下来，而不是整轮崩掉
        from .execution.models import ModelNotDispatched
        not_dispatched = isinstance(exc, ModelNotDispatched)
        if reservation is not None:
            try:
                if not_dispatched:
                    budget_mod.release_call(reservation.id)
                else:
                    budget_mod.settle_call(reservation.id, None)
            except Exception:
                pass  # Durable held reservation still consumes the original bounds.
        kind = KIND_CONTROL if not_dispatched else _classify_error(exc)
        error = f"{type(exc).__name__}: {exc}"
        if trace is not None:
            try:
                trace.write("model_error", model=key, kind=kind, error=error)
            except Exception:  # noqa: BLE001
                pass
        return CallOutcome(
            ok=False,
            kind=kind,
            error=error,
            detail=_KIND_DETAIL.get(kind, _KIND_DETAIL[KIND_UPSTREAM]),
            model=key,
            dispatch_state="not_dispatched" if not_dispatched else "unknown",
        )

    # ⑥ 记账：用量与费用。
    try:
        if reservation is not None:
            metadata = getattr(ai, "usage_metadata", None)
            actual = budget_mod.actual_amount(key, dict(metadata)) if metadata else None
            settled = budget_mod.settle_call(reservation.id, actual)
            if settled.status != "settled":
                return CallOutcome(ok=False, kind=KIND_CONTROL, model=key,
                                   dispatch_state="response_received",
                                   detail="模型调用用量尚不能核实，预算占用保留，未采用正常结果。")
        usage = record_usage(key, ai, trace, task_id="" if reservation is not None else accounting_id)
    except Exception:
        return CallOutcome(ok=False, kind=KIND_CONTROL, model=key,
                           dispatch_state="response_received",
                           detail="模型调用记账未确认，未采用正常结果。")
    calibrate_tokens(key, ai, payload, trace, extra_raw=calibrate_extra)
    if trace is not None:
        try:
            trace.write(
                "model_call",
                model=key,
                tokens=estimated_tokens,
                report=report or {},
                tool_calls=[tc.get("name") for tc in (getattr(ai, "tool_calls", None) or [])],
            )
        except Exception:  # noqa: BLE001
            pass
    # Completion syntax cannot override the provider's explicit incomplete result.
    # Settle the actual call above; truncation is not an unknown/undispatched bill.
    if (getattr(ai, "response_metadata", None) or {}).get("finish_reason") == "length":
        return CallOutcome(ok=False, message=ai, kind=KIND_RESPONSE_TRUNCATED,
                           detail=_KIND_DETAIL[KIND_RESPONSE_TRUNCATED], model=key,
                           usage=usage, dispatch_state="response_received")
    return CallOutcome(ok=True, message=ai, model=key, usage=usage, dispatch_state="response_received")
