"""会话的上下文占用：这一轮装了多少、离压缩线还有多远。

口径（契约 v39 第三十九节）：

- **用掉的**＝上一次真正送进模型的那份载荷的 token 估算
  （`payload_report.total_tokens`），**不是**整段对话的原始长度——
  模型看不见的东西（被遮蔽的旧工具结果、被摘要换掉的历史）不算占窗口。
- **窗口**＝预算档案里的 `effective`（真正用得上去的天花板）；
  `context_window` 是标称值，只作参考，不拿来当分母。
- **软线／硬线**＝压缩的两条触发线：过了软线开始做结构化摘要，
  过了硬线必须先压缩才让继续调用。
- **量不到就不显示**（`available=False`）：界面不拿别的数凑一条水位线。
"""
from __future__ import annotations

from typing import Any

from ..records import Record
from ..settings import budget_for


class ContextUsage(Record):
    #: 量不到就 False——界面不显示这一块。
    available: bool = False
    #: 这一轮装进上下文的 token（估算）。
    used_tokens: int = 0
    #: 标称窗口（模型标称上限）与真正用得上去的天花板。
    context_window: int = 0
    effective: int = 0
    #: 压缩的两条线。
    soft: int = 0
    hard: int = 0
    #: 占有效窗口的比例（0–1；超过 1 说明已经超了）。
    percent: float = 0.0
    #: 离软线／硬线还剩多少（负数＝已经过了那条线）。
    to_soft: int = 0
    to_hard: int = 0
    over_soft: bool = False
    over_hard: bool = False
    #: 这一轮用的预算档案（模型不同，窗口不同）。
    profile: str = ""


def context_usage(
    payload_report: dict[str, Any] | None,
    profile: str | None = None,
) -> ContextUsage:
    """算一条会话（或一轮）现在的上下文占用。

    `profile` 是这一轮实际用的预算档案——**不能拿默认档案顶替**：
    换了个窗口更大的模型，占比会算错。
    """
    report = dict(payload_report or {})
    budget = budget_for(profile)
    name = str(budget.get("profile", "") or "")
    used = int(report.get("total_tokens", 0) or 0)
    if used <= 0:
        # 还没跑过一轮：量不到就不显示（不拿别的数凑）。
        return ContextUsage(profile=name)
    effective = int(budget.get("effective", 0) or 0)
    soft = int(budget.get("soft", 0) or 0)
    hard = int(budget.get("hard", 0) or 0)
    percent = round(used / effective, 4) if effective > 0 else 0.0
    return ContextUsage(
        available=True,
        used_tokens=used,
        context_window=int(budget.get("context_window", 0) or 0),
        effective=effective,
        soft=soft,
        hard=hard,
        percent=percent,
        to_soft=soft - used,
        to_hard=hard - used,
        over_soft=bool(report.get("over_soft", False)),
        over_hard=bool(report.get("over_hard", False)),
        profile=name,
    )
