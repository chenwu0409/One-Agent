"""上下文装配器。

核心思想：对话是视图，磁盘才是真相。
每次调用模型时，从「原始消息 + 宪法 + 账本 + 摘要卡」现拼一份 payload，
而不是让 LangGraph 的 append-only 历史直接进模型。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from ..settings import budget_for
from . import layers


def estimate_tokens(text: str) -> int:
    """混合中英与代码的粗略估算。只用于预算决策，不用于计费。"""
    if not text:
        return 0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = len(text) - cjk
    return int(cjk * 1.2 + other / 3.5) + 1


def estimate_messages(messages: Sequence[BaseMessage]) -> int:
    total = 0
    for m in messages:
        total += estimate_tokens(_content_text(m)) + 6
    return total


def _content_text(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                parts.append(str(item.get("text", "")))
            else:
                parts.append(str(item))
        return "\n".join(parts)
    return str(content)


@dataclass
class PayloadReport:
    total_tokens: int = 0
    constitution_tokens: int = 0
    ledger_tokens: int = 0
    digest_tokens: int = 0
    history_tokens: int = 0
    masked_tool_results: int = 0
    dropped_messages: int = 0
    over_soft: bool = False
    over_hard: bool = False
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "total_tokens": self.total_tokens,
            "constitution_tokens": self.constitution_tokens,
            "ledger_tokens": self.ledger_tokens,
            "digest_tokens": self.digest_tokens,
            "history_tokens": self.history_tokens,
            "masked_tool_results": self.masked_tool_results,
            "dropped_messages": self.dropped_messages,
            "over_soft": self.over_soft,
            "over_hard": self.over_hard,
            "notes": list(self.notes),
        }


def mask_tool_results(
    messages: Sequence[BaseMessage], keep_recent: int
) -> tuple[list[BaseMessage], int]:
    """L1 级：旧工具结果替换为占位符，保留调用记录与参数。"""
    tool_indexes = [i for i, m in enumerate(messages) if isinstance(m, ToolMessage)]
    if len(tool_indexes) <= keep_recent:
        return list(messages), 0
    to_mask = set(tool_indexes[:-keep_recent])
    out: list[BaseMessage] = []
    masked = 0
    for i, m in enumerate(messages):
        if i in to_mask and isinstance(m, ToolMessage):
            stub = ToolMessage(
                content=f"[旧工具结果已遮蔽，原长度约 {estimate_tokens(_content_text(m))} token，"
                f"需要时按 archive 指针取回或重新执行]",
                tool_call_id=m.tool_call_id,
                name=m.name,
            )
            out.append(stub)
            masked += 1
        else:
            out.append(m)
    return out, masked


def build_payload(
    messages: Sequence[BaseMessage],
    *,
    digest: str = "",
    profile: str | None = None,
    mask_before: int | None = None,
) -> tuple[list[BaseMessage], PayloadReport]:
    """装配最终送进模型的消息序列。顺序固定，前缀稳定，便于命中缓存。"""
    budget = budget_for(profile)
    report = PayloadReport()

    head: list[BaseMessage] = []
    cons = layers.constitution()
    if cons:
        head.append(SystemMessage(content="以下是本任务的宪法层（不可违反）：\n" + cons))
        report.constitution_tokens = estimate_tokens(cons)

    ledger = layers.task_card()
    if ledger:
        head.append(SystemMessage(content="以下是任务账本：\n" + ledger))
        report.ledger_tokens = estimate_tokens(ledger)

    if digest:
        head.append(SystemMessage(content="以下是本阶段的压缩摘要卡（细节请按指针取回原文）：\n" + digest))
        report.digest_tokens = estimate_tokens(digest)

    # 只带 mask_before 之后的原始消息；更早的交给摘要卡和档案
    tail = list(messages) if mask_before is None else list(messages)[mask_before:]
    report.dropped_messages = len(messages) - len(tail)
    tail, masked = mask_tool_results(tail, int(budget.get("tool_mask_keep", 6)))
    report.masked_tool_results = masked

    body = head + tail
    report.history_tokens = estimate_messages(tail)
    report.total_tokens = estimate_tokens_of(body)

    if report.total_tokens > int(budget["hard"]):
        report.over_hard = True
        report.notes.append("超过硬水位，必须先压缩再调用")
    elif report.total_tokens > int(budget["soft"]):
        report.over_soft = True
        report.notes.append("超过软水位，应尽快在任务边界压缩")
    return body, report


def estimate_tokens_of(messages: Sequence[BaseMessage]) -> int:
    return estimate_messages(messages)


def render_transcript(messages: Sequence[BaseMessage], limit_chars: int = 6000) -> str:
    """把一段消息渲染成可归档、可摘要的文本。"""
    lines: list[str] = []
    for m in messages:
        role = m.type
        text = _content_text(m)
        if isinstance(m, AIMessage) and getattr(m, "tool_calls", None):
            names = ",".join(tc.get("name", "?") for tc in m.tool_calls)
            text = f"[tool_calls: {names}] " + text
        if isinstance(m, HumanMessage):
            role = "user"
        lines.append(f"<{role}> {text}")
        if sum(len(x) for x in lines) > limit_chars:
            lines.append("...[已截断，完整内容见 archive]")
            break
    return "\n".join(lines)
