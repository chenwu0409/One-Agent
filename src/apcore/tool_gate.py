"""工具闸门：决定哪些调用能直接做、哪些要等���批、哪些直接拒。

主图与子 Agent 图都要过这一层，逻辑放在一处，避免两边口径不一致。

三种结果：
- allow：直接执行。
- approve：主图挂起等人批；子 Agent 不做审批（它拿不到人），
  改成"退回给主任务"，让主 Agent 去问人。
- deny：直接拒绝，并把理由给模型看（模型才知道该换什么做法）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from langchain_core.messages import ToolMessage

from . import sandbox


@dataclass
class PlannedCall:
    """一个已判定的工具调用。"""

    call: dict[str, Any]
    decision: sandbox.Decision

    @property
    def name(self) -> str:
        return str(self.call.get("name", ""))

    @property
    def args(self) -> dict[str, Any]:
        args = self.call.get("args")
        return dict(args) if isinstance(args, dict) else {}

    @property
    def call_id(self) -> str:
        return str(self.call.get("id", ""))


@dataclass
class Plan:
    """一轮工具调用的判定结果。"""

    allowed: list[PlannedCall] = field(default_factory=list)
    needs_approval: list[PlannedCall] = field(default_factory=list)
    denied: list[PlannedCall] = field(default_factory=list)

    @property
    def has_approval(self) -> bool:
        return bool(self.needs_approval)


def plan(
    calls: Sequence[dict[str, Any]],
    grants: dict[str, Any] | None = None,
    *,
    scope: str | None = None,
) -> Plan:
    """判定一轮工具调用。

    scope：作用域（场景）名。这一层的口径会盖住租户与全局口径，
    但"禁止"是粘的——上层写了禁止的，作用域放行不生效。
    """
    result = Plan()
    for raw in calls:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name", ""))
        args = raw.get("args")
        decision = sandbox.classify(
            name,
            args if isinstance(args, dict) else {},
            grants=grants,
            scope=scope,
        )
        item = PlannedCall(call=dict(raw), decision=decision)
        if decision.action == sandbox.ALLOW:
            result.allowed.append(item)
        elif decision.action == sandbox.DENY:
            result.denied.append(item)
        else:
            result.needs_approval.append(item)
    return result


def tool_map(tools: Sequence[Any]) -> dict[str, Any]:
    """工具名 → 工具对象。"""
    out: dict[str, Any] = {}
    for t in tools:
        name = getattr(t, "name", None)
        if name:
            out[str(name)] = t
    return out


def tool_error_text(exc: Exception, *, error_type: str = "") -> str:
    """工具失败时给模型看的那句话（**一个字都不许改**）。

    主人在界面上、在归档里看到的失败提示、以及熔断认的那份口径，
    全都认这一句的开头（见 `graph.py::_tool_failed`）。

    ``error_type`` 是**已经知道**的失败种类时用的（例如回执里记着
    ``ValueError``）：这时句子里点的名字就是它，不再用异常自己的类名。
    """
    return f"工具执行失败：{error_type or type(exc).__name__}: {exc}"


def execute_one(tool: Any, item: PlannedCall) -> ToolMessage:
    """执行一个已放行的调用，返回给模型的工具结果。

    出错不抛：模型需要看到失败原因才能改做法，异常会直接打断整轮。

    **接异常这件事交给 LangChain 的 `ToolErrorMiddleware`**（库件），
    但**措辞仍然是我们自己的**（`tool_error_text`）——
    主人和模型看到的失败提示一个字都没变。
    """
    from . import native_parts

    request = native_parts.tool_call_request(
        name=item.name,
        args=item.args,
        call_id=item.call_id,
        tool=tool,
    )

    def _handler(_request: Any) -> ToolMessage:
        out = tool.invoke(item.args)
        content = out if isinstance(out, str) else str(out)
        return native_parts.tool_message(content, call_id=item.call_id, name=item.name)

    middleware = native_parts.tool_error_middleware(
        lambda exc, _request: tool_error_text(exc)
    )
    return middleware.wrap_tool_call(request, _handler)


def execute(
    items: Sequence[PlannedCall],
    tools: dict[str, Any],
    *,
    on_result: Callable[[ToolMessage], None] | None = None,
) -> list[ToolMessage]:
    """执行一批已放行的调用。"""
    out: list[ToolMessage] = []
    for item in items:
        tool = tools.get(item.name)
        if tool is None:
            msg = ToolMessage(
                content=f"工具不存在：{item.name}",
                tool_call_id=item.call_id,
                name=item.name,
            )
        else:
            msg = execute_one(tool, item)
        if on_result is not None:
            on_result(msg)
        out.append(msg)
    return out


def rejection_message(item: PlannedCall, *, note: str = "") -> ToolMessage:
    """给被拒的调用造一条结果，让模型知道这件事没做成、为什么。"""
    reason = item.decision.reason or "被策略拒绝"
    text = f"[未执行] {item.name}：{reason}"
    if note:
        text += f"（{note}）"
    return ToolMessage(content=text, tool_call_id=item.call_id, name=item.name)
