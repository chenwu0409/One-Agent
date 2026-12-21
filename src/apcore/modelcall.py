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

出错时按**类别**返回（超时 / 限流 / 鉴权 / 上游过载 / 上游其它故障 / 被叫停 / 超窗 / 超预算），
调用方拿类别决定怎么报状态，不用去猜异常文本。

**上游繁忙会自动重试**（契约 v27 第 27.5 节）：服务商明确回了"我很忙／在排队"
（过载 529、服务商限流 429、服务端错误 5xx）时短退避后重发，最多几次；
**超时与断线不重试**——那种情况结果未知，重发可能重复扣费、重复干活。

预算耗尽之后，**自检与收尾不再调用**——它们也走这个入口，
闸门在入口这一层，不依赖调用方自觉。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence, Callable, Literal

import re

from langchain_core.messages import AIMessage, BaseMessage

from . import cancel
from . import ratelimit as rl
from .memory import calibration
from .memory.assemble import raw_estimate_messages
from . import models as model_registry
from .models import METER
from .observability import node_patch
from .settings import budget_for, limits


def get_spec(key: str):
    """Resolve the model spec when it is needed, not when this module loads.

    This module is imported lazily. Binding the lookup at import time would
    freeze the registry state that existed at that moment, so a later change
    (a model removed, a stub installed) would be ignored.
    """
    return model_registry.get_spec(key)


def _dump_failed_payload(
    key: str,
    thread_id: str,
    payload: Sequence[BaseMessage],
    error: str,
) -> None:
    """把失败那次请求的**结构**留一份在数据目录里。

    为什么留：接口报"工具结果没跟在调用后面"这类错时，光看报错看不出
    是哪一条消息出的问题。没有这份留痕就只能靠重跑复现——而重跑要花钱、
    还未必复现得上。

    留的是**结构**（角色、工具调用 id 与名字、结果 id、内容开头），
    不是全文：够当场定位，又不会把整段对话抄一遍。
    写不进去就算了——诊断留痕不许把主流程带崩。
    """
    try:
        import json
        from datetime import datetime

        from .settings import ensure_home

        rows = []
        for message in list(payload):
            row: dict[str, Any] = {
                "role": type(message).__name__,
                "content": str(getattr(message, "content", "") or "")[:200],
            }
            tcid = str(getattr(message, "tool_call_id", "") or "")
            if tcid:
                row["tool_call_id"] = tcid
                row["name"] = str(getattr(message, "name", "") or "")
            calls = getattr(message, "tool_calls", None) or []
            if calls:
                row["tool_calls"] = [
                    {"id": str(c.get("id") or ""), "name": str(c.get("name") or "")}
                    for c in calls
                ]
            rows.append(row)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        name = f"failed-payload-{stamp}-{key}-{(thread_id or 'no-thread')[:40]}.json"
        folder = ensure_home() / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(
            json.dumps({"model": key, "thread_id": thread_id, "error": error,
                        "messages": rows}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
    except Exception:  # noqa: BLE001 留痕失败不许影响主流程
        pass

# --------------------------------------------------------------------------
# 错误类别
# --------------------------------------------------------------------------

KIND_CANCELED = "canceled"  # 主人叫停
KIND_CONTEXT = "context_exceeded"  # 上下文装不下（请求没发出去）
KIND_BUDGET = "budget_exhausted"  # 这一轮任务预算用尽
KIND_RATE_LIMIT = "rate_limited"  # 租户花费到上限（本租户的账，不重试）
KIND_PROVIDER_LIMIT = "provider_rate_limited"  # 服务商那边限流/排队（可以重试）
KIND_TIMEOUT = "timeout"  # 接口超时
KIND_AUTH = "auth"  # 接入信息不对
KIND_OVERLOAD = "upstream_overload"  # 上游过载/繁忙（可以重试）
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


def window_status(
    key: str,
    estimated_tokens: int,
    output_reserve: int = 0,
    profile: str | None = None,
) -> dict[str, Any]:
    """这次请求装不装得下（**唯一的判定处**）。

    返回 `{"window", "reserve", "estimated", "fits", "over"}`：

    - `window`：这个模型的上下文窗口（0 = 不知道）；
    - `reserve`：这次要预留的输出位置（`output_reserve` 没给就从预算档取）；
    - `fits`：装得下就是 True；
    - `over`：超了多少 token。

    **窗口取不到就说装得下**（`fits=True`）——拦了会误杀，
    这条闸门宁可放过，也不许把能做的活判成做不了。
    """
    estimated = int(estimated_tokens or 0)
    try:
        spec = get_spec(key)
    except Exception:  # noqa: BLE001  取不到规格就不拦（拦了会误杀）
        return {"window": 0, "reserve": 0, "estimated": estimated, "fits": True, "over": 0}
    window = int(getattr(spec, "context_window", 0) or 0)
    if window <= 0:
        return {"window": 0, "reserve": 0, "estimated": estimated, "fits": True, "over": 0}
    reserve = int(output_reserve or 0)
    if reserve <= 0:
        try:
            reserve = int(budget_for(profile).get("output_reserve", 0) or 0)
        except Exception:  # noqa: BLE001
            reserve = 0
    over = estimated + reserve - window
    return {
        "window": window,
        "reserve": reserve,
        "estimated": estimated,
        "fits": over <= 0,
        "over": max(0, over),
    }


def _context_blocked(
    key: str,
    estimated_tokens: int,
    output_reserve: int,
    profile: str | None,
) -> str:
    """装不下就返回一句说明；装得下返回空串。

    这里的判定**必须发生在请求发出之前**：超窗的请求一旦发出去，
    钱已经花了，而且必然被上游拒——两头亏。

    判定本身在 `window_status`（唯一出处）；这一层只负责把结果说成人话。
    """
    status = window_status(key, estimated_tokens, output_reserve, profile)
    if status["fits"]:
        return ""
    return (
        f"这次请求装不下：预计 {status['estimated']} token + 预留 {status['reserve']} token "
        f"超过 {key} 的上下文窗口 {status['window']}。已压缩仍超上限，本轮不再发请求。"
    )


def _status_code(exc: Exception) -> int:
    """从异常里取上游返回的状态码（取不到就是 0）。"""
    match = re.search(r"(?:error code|status code|http)\D{0,3}(\d{3})", str(exc), re.I)
    return int(match.group(1)) if match else 0


def _classify_error(exc: Exception) -> str:
    """把异常归到一类（决定对外怎么报）。"""
    name = type(exc).__name__
    text = str(exc).lower()
    code = _status_code(exc)
    if "ratelimit" in name.lower() or code == 429 or "too many requests" in text:
        # 注意：**服务商**的 429 跟**本租户**的花费上限是两回事——
        # 前者可以等一等再试，后者重试也没用（那是账的事，闸门里另有安排）。
        return KIND_PROVIDER_LIMIT
    if "timeout" in name.lower() or "timed out" in text or "timeout" in text:
        return KIND_TIMEOUT
    if "auth" in name.lower() or code in (401, 403) or "unauthorized" in text:
        return KIND_AUTH
    # 上游过载/繁忙：这是**服务商那边**忙，不是主人的错（契约 v27 第 27.5 节）。
    if (code == 529 or "overload" in text or "负载过载" in text or "服务繁忙" in text
            or "capacity" in text or "temporarily unavailable" in text):
        return KIND_OVERLOAD
    return KIND_UPSTREAM


#: 这些错**重试有意义**：服务商那边明确回了"我很忙/在排队"（有确定的答复，
#: 这次请求没被处理），等一等再发，往往就成了。
#:
#: **超时与断线一律不重试**——那种情况下结果**未知**：服务商可能已经收到、
#: 已经在跑、也已经计费了。再发一次就是重复扣费、重复干活，
#: 这条底线比"多试一次"值钱（口径见 `config/budgets.yaml` 的
#: "未知供应商结果不自动重试"）。
#: 鉴权不对、装不下、预算用尽、本租户到上限——这些重试只是白花钱。
_RETRYABLE_KINDS = (KIND_OVERLOAD, KIND_PROVIDER_LIMIT)


def _is_transient(exc: Exception, kind: str) -> bool:
    """这个错是不是"等一等就好"的临时故障。

    判据只有一条：**服务商明确回了话**（拿到了过载/限流/服务端错误的状态），
    说明这次请求没被处理，重发不会重复扣费。
    没有答复就断了（超时、断线）——结果未知，不重试。
    """
    if kind in _RETRYABLE_KINDS:
        return True
    if kind != KIND_UPSTREAM:
        return False
    # 上游其它故障里，只有**有确定状态码的服务端错误**才重试；
    # 请求本身有问题（4xx）重发多少次都一样。
    code = _status_code(exc)
    return bool(code) and 500 <= code < 600


_KIND_DETAIL = {
    KIND_RESPONSE_TRUNCATED: "模型响应触及输出上限，结果不完整；本次用量已记录，未采用为正常结果。",
    KIND_CONTROL: "调用控制或记录未确认，不能继续采用正常模型结果。",
    KIND_CANCELED: "已按你的要求停止，本次调用没有发出。",
    KIND_CONTEXT: "上下文装不下这次请求，本次调用没有发出。",
    KIND_BUDGET: "这一轮任务自己的预算已用尽，本次调用没有发出。",
    KIND_RATE_LIMIT: "本租户的调用额度已到上限，本次调用没有发出。",
    KIND_PROVIDER_LIMIT: "模型服务当前限流（服务商那边在排队），本次调用失败。",
    KIND_TIMEOUT: "模型接口超时（这次的结果未知，服务商那边可能已经在跑），本次调用失败。",
    KIND_AUTH: "模型接入信息不对（鉴权没通过），本次调用失败。",
    KIND_OVERLOAD: "模型服务当前繁忙（上游过载），本次调用失败。",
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
    #
    # **上游繁忙会自动重试**（契约 v27 第 27.5 节）：服务商那边过载（529）、
    # 限流、网络抖动——这些是"等一等就好"的临时故障，
    # 不该把主人的一轮直接判死。只有鉴权不对、装不下、预算用尽这些
    # 重试也没用的错，才一次就停。
    #
    # **重试这件事交给 LangChain 的 `ModelRetryMiddleware`**（库件，
    # 见 `docs/plans/2026-12-17-LangChain原生件采用对照表.md`）：
    # 但**判据、次数、退避基数仍然是我们自己的**——
    # 库默认会把**超时也重试**，而我们的口径是「结果未知的失败不重试」
    # （超时／断线重发可能重复扣费、重复干活）。
    try:
        attempts = max(1, int(limits().get("model_call_retry_attempts", 3) or 3))
    except (TypeError, ValueError):
        attempts = 3
    try:
        retry_delay = max(0.0, float(limits().get("model_call_retry_delay", 3.0) or 0.0))
    except (TypeError, ValueError):
        retry_delay = 3.0

    from langchain.agents.middleware import ModelRequest, ModelResponse

    from . import native_parts

    def _stopped_now() -> bool:
        return bool(
            (thread_id and cancel.stop_requested(thread_id))
            or (budget_task_id and cancel.stop_requested(budget_task_id))
        )

    def _retry_on(exc: Exception) -> bool:
        """这个错要不要重试（**我们的口径**，不是库的默认）。"""
        from .execution.models import ModelNotDispatched

        if isinstance(exc, ModelNotDispatched):
            # 这次请求根本没发出去——但它也不是"临时故障"，按原样报。
            return False
        if _stopped_now():
            # 主人叫停了：不再发请求。
            return False
        return _is_transient(exc, _classify_error(exc))

    attempts_made = {"count": 0}

    def _handler(request: Any):
        attempts_made["count"] += 1
        try:
            ai = request.model.invoke(list(request.messages))
        except Exception as exc:  # noqa: BLE001  接口报错要能停下来，而不是整轮崩掉
            if (
                attempts_made["count"] <= attempts - 1
                and _retry_on(exc)
                and trace is not None
            ):
                # 这次会重发：留痕（等多久、错在哪、重试第几次）。
                try:
                    trace.write(
                        "model_retry",
                        model=key,
                        kind=_classify_error(exc),
                        attempt=attempts_made["count"],
                        error=f"{type(exc).__name__}: {exc}",
                        wait_seconds=retry_delay * (2 ** (attempts_made["count"] - 1)),
                    )
                except Exception:  # noqa: BLE001
                    pass
            raise
        return ModelResponse(result=[ai])

    middleware = native_parts.retry_middleware(
        max_retries=attempts - 1,
        retry_on=_retry_on,
        delay=retry_delay,
    )
    request = ModelRequest(model=model, messages=list(payload))
    try:
        response = middleware.wrap_model_call(request, _handler)
        ai = response if isinstance(response, AIMessage) else response.result[0]
    except Exception as exc:  # noqa: BLE001  接口报错要能停下来，而不是整轮崩掉
        from .execution.models import ModelNotDispatched
        not_dispatched = isinstance(exc, ModelNotDispatched)
        kind = KIND_CONTROL if not_dispatched else _classify_error(exc)
        error = f"{type(exc).__name__}: {exc}"
        attempt = max(1, attempts_made["count"])
        if reservation is not None:
            try:
                if not_dispatched:
                    budget_mod.release_call(reservation.id)
                else:
                    budget_mod.settle_call(reservation.id, None)
            except Exception:
                pass  # Durable held reservation still consumes the original bounds.
        if trace is not None:
            try:
                trace.write("model_error", model=key, kind=kind, error=error,
                            attempts=attempt)
            except Exception:  # noqa: BLE001
                pass
        # 这次请求**长什么样**也要留下：接口说"工具结果没跟在调用后面"时，
        # 只看报错看不出是哪一条消息出的问题，留一份结构就能当场查。
        _dump_failed_payload(key, thread_id, payload, error)
        detail = _KIND_DETAIL.get(kind, _KIND_DETAIL[KIND_UPSTREAM])
        if attempt > 1 and kind in _RETRYABLE_KINDS:
            # 说清是**服务商那边**的事、已经自动重试过几次——
            # 不许把服务商的错说成主人的错（契约 v27 第 27.5 节）。
            detail = (
                f"{detail[:-1]}，已自动重试 {attempt - 1} 次仍未成功。"
            )
        # **服务商与模型的原始报错原样带出**（所有者 2026-12-17 裁决四）：
        # 分类只是附加说明，**不替换原文**——把报错转成一句人话，
        # 有用的细节（错误码、字段名、原文）就丢了。
        detail = f"服务商/模型原始报错：{error}（{detail}）"
        return CallOutcome(
            ok=False,
            kind=kind,
            error=error,
            detail=detail,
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
