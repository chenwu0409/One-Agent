"""图运行时：LangGraph 主图。

循环结构：
  compress → agent → (tools | END)
                ↑         ↓
                └── tools ┘

compress 在每次进模型前跑一次预算检查，这是"不撞窗口"的闸门。
状态用 TypedDict 定义，messages 带 add_messages 归约器，保证历史是追加而不是覆盖。
"""
from __future__ import annotations

from typing import Annotated, Any, Sequence, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from .checkpoint.audit import snapshot_checkpoint, snapshot_state
from .checkpoint.store import get_store
from .memory import compress as comp
from .memory import calibration
from .memory import layers
from .memory.assemble import (
    build_payload,
    estimate_messages,
    raw_estimate_messages,
)
from .models import METER, build_chat_model, guard_price_tier, route
from .runtime_ctx import register_model_factory
from .settings import budget_for, checkpoint_keep, limits, snapshot_mode
from .tools import all_tools, token_cost
from .trace import TraceWriter


class AgentState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    task: str
    step: int
    digest: str
    mask_before: int
    tool_rounds: int
    payload_report: dict[str, Any]
    done: bool


def _last_ai(messages: Sequence[BaseMessage]) -> AIMessage | None:
    for m in reversed(messages):
        if isinstance(m, AIMessage):
            return m
    return None


def _record_usage(key: str, ai: AIMessage, trace: TraceWriter) -> None:
    usage = getattr(ai, "usage_metadata", None)
    if not usage:
        return
    METER.record(key, dict(usage))
    trace.write("usage", model=key, **dict(usage), total=METER.snapshot())


def _tools_cost(tools) -> tuple[int, int]:
    """工具签名的 token 成本：返回 (校准后估算, 未校准估算)。

    工具签名是跟着请求一起发出去、也要计费的一部分。
    实测 6 个工具约 900 token——不算进载荷估算，一次调用的真实成本会被低估一半。
    """
    return token_cost(tools)


def _calibrate_tokens(
    key: str,
    ai: AIMessage,
    sent: Sequence[BaseMessage],
    trace: TraceWriter,
    extra_raw: int = 0,
) -> None:
    """用模型报回来的真实 input_tokens 校准我们的 token 估算。

    只改"我们认为这段话值多少 token"，不改内容。
    extra_raw：随请求一起发出去、但不在消息里的其它部分（工具签名）的未校准估算。
    系数落在 .agent/state/token_calibration.json（运行产物，不入库）。
    """
    usage = getattr(ai, "usage_metadata", None) or {}
    actual = int(usage.get("input_tokens") or 0)
    if actual <= 0:
        return
    estimated = raw_estimate_messages(sent) + extra_raw
    if calibration.observe(actual, estimated, model=key):
        trace.write(
            "token_calibration",
            model=key,
            actual=actual,
            estimated=estimated,
            slope=round(calibration.slope(key), 4),
            offset=round(calibration.offset(key), 1),
        )


def make_nodes(
    trace: TraceWriter,
    profile: str | None = None,
    model_factory=None,
    force_model: str | None = None,
    tools_enabled: bool = True,
) -> dict[str, Any]:
    tools = all_tools() if tools_enabled else []
    model_cache: dict[str, Any] = {}
    # 工具签名的成本：每次带工具的调用都要发出去、都要计费。
    tools_tokens, raw_tools_tokens = _tools_cost(tools)

    def model_for(key: str, *, with_tools: bool):
        ck = f"{key}:{with_tools}"
        if ck not in model_cache:
            if model_factory is not None:
                model_cache[ck] = model_factory(key, with_tools)
            else:
                base = build_chat_model(key)
                model_cache[ck] = base.bind_tools(tools) if with_tools else base
        return model_cache[ck]

    def compress_node(state: AgentState) -> dict[str, Any]:
        messages = state.get("messages", [])
        tokens = estimate_messages(messages)
        result = comp.compress(messages, profile=profile, stage=state.get("task", "")[:40])

        budget = budget_for(profile)
        min_gain = int(budget.get("prune_min_gain", 20000))
        meaningful = result.gain >= min_gain or result.level == "L4"

        if result.level == "none" or not meaningful:
            trace.write("compress_skip", tokens=tokens, level=result.level, gain=result.gain)
            return {}

        # 验收时带上原文与宪法：证据指针必须逐字一致、宪法条款不许被改写。
        # 这两条是"压缩不改写证据"的最后一道闸——摘要卡自己宣称"禁止改写"，
        # 那就得真的验一遍，不能只靠声明。
        original_text = "\n".join(
            m.content if isinstance(m.content, str) else str(m.content)
            for m in messages
        )
        ok, problems = comp.verify_digest(
            result.digest,
            original_text=original_text,
            constitution_text=layers.constitution(),
        )
        trace.write(
            "compress",
            level=result.level,
            before=result.before_tokens,
            after=result.after_tokens,
            gain=result.gain,
            archive=result.archive_path,
            verified=ok,
            problems=problems,
        )
        # 摘要卡累积，最多保留最近两张，避免卡片本身膨胀
        prev = state.get("digest", "")
        merged = (prev + "\n\n" + result.digest).strip() if prev else result.digest
        if merged.count("## 阶段摘要卡") > 2:
            merged = merged.split("## 阶段摘要卡", 2)[1]
            merged = "## 阶段摘要卡" + merged

        return {"digest": merged, "mask_before": result.mask_before}

    def agent_node(state: AgentState) -> dict[str, Any]:
        messages = state.get("messages", [])
        payload, report = build_payload(
            messages,
            digest=state.get("digest", ""),
            profile=profile,
            mask_before=state.get("mask_before"),
            tools_tokens=tools_tokens,
        )
        key = force_model or route(report.total_tokens, history_depth=len(messages))
        try:
            guard_price_tier(key, report.total_tokens)
        except ValueError as exc:
            trace.write("route_blocked", model=key, error=str(exc))
            return {
                "messages": [
                    AIMessage(content=f"[系统] {exc}。已停止本次调用，请先压缩或拆分任务。")
                ],
                "done": True,
                "payload_report": report.as_dict(),
            }

        ai = model_for(key, with_tools=tools_enabled).invoke(payload)
        _record_usage(key, ai, trace)
        _calibrate_tokens(key, ai, payload, trace, extra_raw=raw_tools_tokens)
        trace.write(
            "model_call",
            model=key,
            tokens=report.total_tokens,
            report=report.as_dict(),
            tool_calls=[tc.get("name") for tc in (ai.tool_calls or [])],
        )
        return {
            "messages": [ai],
            "step": int(state.get("step", 0)) + 1,
            "payload_report": report.as_dict(),
            # 没有工具调用 = 本轮给出最终答复，任务结束（控制台据此显示"已完成"）
            "done": not getattr(ai, "tool_calls", None),
        }

    def after_agent(state: AgentState) -> str:
        if not tools_enabled:
            # 纯聊天模式：不挂工具，模型这一轮给什么就是什么
            return END
        ai = _last_ai(state.get("messages", []))
        if ai is not None and getattr(ai, "tool_calls", None):
            return "tools"
        return END

    def tools_node(state: AgentState) -> dict[str, Any]:
        out = ToolNode(tools).invoke(dict(state))
        return {
            "messages": out.get("messages", []),
            "tool_rounds": int(state.get("tool_rounds", 0)) + 1,
        }

    def after_tools(state: AgentState) -> str:
        rounds = int(state.get("tool_rounds", 0)) + 1
        cap = int(limits().get("max_tool_iterations", 5))
        if rounds > cap:
            trace.write("tool_cap", rounds=rounds, cap=cap)
            return "finalize"
        return "compress"

    def finalize_node(state: AgentState) -> dict[str, Any]:
        payload, report = build_payload(
            state.get("messages", []),
            digest=state.get("digest", ""),
            profile=profile,
            mask_before=state.get("mask_before"),
            tools_tokens=0,  # 收尾这一轮不绑工具，没有签名成本
        )
        key = force_model or route(
            report.total_tokens, history_depth=len(state.get("messages", []))
        )
        final_payload = list(payload) + [
            HumanMessage(
                content=(
                    "已达到单轮工具调用上限。请基于现有信息给出阶段性结论："
                    "已完成什么、证据指针在哪、未完成什么、下一步做什么。不要再调用工具。"
                )
            )
        ]
        ai = model_for(key, with_tools=False).invoke(final_payload)
        _record_usage(key, ai, trace)
        _calibrate_tokens(key, ai, final_payload, trace)
        trace.write("finalize", model=key, tokens=report.total_tokens)
        return {"messages": [ai], "done": True}

    return {
        "compress": compress_node,
        "agent": agent_node,
        "tools": tools_node,
        "finalize": finalize_node,
        "after_agent": after_agent,
        "after_tools": after_tools,
    }


def build_graph(
    thread_id: str = "default",
    profile: str | None = None,
    model_factory=None,
    checkpointer=None,
    force_model: str | None = None,
    tools_enabled: bool = True,
):
    """编译主图。

    checkpointer 切换点只有这一处：默认走 SQLite 持久化后端，
    传入 checkpointer=None 且 settings.ap_state_backend=memory 时退回内存态。

    force_model：钉死一个模型键，跳过自动路由——网页上用户选了哪个模型就用哪个。
    tools_enabled=False：纯聊天模式，不挂工具。
    """
    nodes = make_nodes(
        TraceWriter(thread_id), profile, model_factory, force_model, tools_enabled
    )
    graph = StateGraph(AgentState)

    graph.add_node("compress", nodes["compress"])
    graph.add_node("agent", nodes["agent"])
    graph.add_node("tools", nodes["tools"])
    graph.add_node("finalize", nodes["finalize"])

    graph.add_edge(START, "compress")
    graph.add_edge("compress", "agent")
    graph.add_conditional_edges("agent", nodes["after_agent"], {"tools": "tools", END: END})
    graph.add_conditional_edges(
        "tools", nodes["after_tools"], {"compress": "compress", "finalize": "finalize"}
    )
    graph.add_edge("finalize", END)

    saver = checkpointer if checkpointer is not None else get_store().saver
    # 登记模型工厂：委派出去的子 Agent 要沿用同一套模型（离线假模型场景必需）
    register_model_factory(thread_id, model_factory)
    return graph.compile(checkpointer=saver)


def run_task(
    task: str,
    *,
    thread_id: str = "default",
    profile: str | None = None,
    model_factory=None,
    checkpointer=None,
    resume: bool = False,
    snapshot: bool = True,
    force_model: str | None = None,
    tools_enabled: bool = True,
):
    """跑一个任务。

    resume=True 表示从该 thread 的最后一个 checkpoint 接着跑（断点续跑），
    不再重复注入新的 HumanMessage。
    """
    app = build_graph(
        thread_id=thread_id,
        profile=profile,
        model_factory=model_factory,
        checkpointer=checkpointer,
        force_model=force_model,
        tools_enabled=tools_enabled,
    )
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}

    saver = checkpointer if checkpointer is not None else get_store().saver
    if resume and saver.get_tuple(config) is None:
        # 该 thread 没有可续的状态，退化成一次全新运行
        resume = False

    if resume:
        result = app.invoke(None, config=config)
    else:
        result = app.invoke({"messages": [HumanMessage(content=task)], "task": task}, config=config)

    if snapshot:
        _write_audit_snapshot(thread_id, result, saver)
    _prune_checkpoints(thread_id)
    return result


def _write_audit_snapshot(thread_id: str, state: dict[str, Any], saver) -> None:
    """任务结束后留痕。

    默认只写摘要（元数据级，追加进索引文件），完整快照按需用 `ap snapshot` 生成。
    把 config/budgets.yaml 的 snapshot_mode 改成 full 可恢复成"每次都留全文"。
    """
    try:
        full = snapshot_mode() == "full"
        tup = saver.get_tuple({"configurable": {"thread_id": thread_id}})
        if tup is not None:
            snapshot_checkpoint(
                thread_id,
                tup.checkpoint,
                checkpoint_id=str(tup.checkpoint.get("id", "")),
                metadata=tup.metadata,
                source="auto",
                full=full,
            )
            return
        snapshot_state(thread_id, dict(state), source="auto", full=full)
    except Exception:  # noqa: BLE001  快照失败不能影响主流程
        pass


def _prune_checkpoints(thread_id: str) -> None:
    """按配置保留最近 N 个 checkpoint（默认不清理）。"""
    keep = checkpoint_keep()
    if keep <= 0:
        return
    try:
        store = get_store()
        if store.backend == "sqlite":
            store.prune_thread(thread_id, keep)
    except Exception:  # noqa: BLE001  清理失败不能影响主流程
        pass
