"""上下文装配器。

核心思想：对话是视图，磁盘才是真相。
每次调用模型时，从「原始消息 + 宪法 + 账本 + 摘要卡」现拼一份 payload，
而不是让 LangGraph 的 append-only 历史直接进模型。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from ..settings import budget_for
from . import calibration
from . import layers
from . import pairing


def raw_estimate_tokens(text: str) -> int:
    """未校准的字符估算：中文约 1.2 字/token，其余约 3.5 字符/token。

    这是"猜"出来的数字，只用来做预算决策。校准后的版本见 estimate_tokens。
    """
    if not text:
        return 0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = len(text) - cjk
    return int(cjk * 1.2 + other / 3.5) + 1


def estimate_tokens(text: str) -> int:
    """字符估算 × 校准斜率。

    斜率来自模型接口报回来的真实 input_tokens（见 calibration 模块）。
    没有样本时斜率是 1.0，等于不校准。
    """
    base = raw_estimate_tokens(text)
    if base <= 0:
        return 0
    factor = calibration.slope()
    if factor == 1.0:
        return base
    return max(1, int(round(base * factor)))


def raw_estimate_messages(messages: Sequence[BaseMessage]) -> int:
    """未校准的消息序列估算（校准时用来跟真实用量比）。"""
    total = 0
    for m in messages:
        total += raw_estimate_tokens(_content_text(m)) + 6
    return total


def estimate_messages(messages: Sequence[BaseMessage]) -> int:
    """消息序列的校准后估算（不含每次请求的固定开销）。"""
    raw = raw_estimate_messages(messages)
    if raw <= 0:
        return 0
    factor = calibration.slope()
    if factor == 1.0:
        return raw
    return max(0, int(round(raw * factor)))


_WEEKDAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")


def _today_line(now: datetime | None = None) -> str:
    """今天的日期（系统层每轮都带）。

    模型不知道"今天是哪天"：不给它，它会拿训练数据里的旧年份去回答
    "今年什么时候比赛""最新版本是几"这类问题——答得像模像样，事实是错的。
    """
    moment = now or datetime.now()
    weekday = _WEEKDAYS[moment.weekday()] if 0 <= moment.weekday() < 7 else ""
    stamp = f"{moment:%Y-%m-%d}"
    head = f"今天是 {stamp}"
    if weekday:
        head += f"（{weekday}）"
    return (
        f"{head}。涉及日期、时效、\"最新\"\"当前\"这类问题，一律以这个日期为准；"
        "不确定具体日期时，说明你按哪一天算的。"
    )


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
    constraints_tokens: int = 0
    goal_tokens: int = 0
    budget_tokens: int = 0
    digest_tokens: int = 0
    history_tokens: int = 0
    masked_tool_results: int = 0
    dropped_messages: int = 0
    # 工具调用配对修复：补了几条占位结果、丢了几条孤立结果。
    filled_tool_calls: int = 0
    dropped_tool_results: int = 0
    over_soft: bool = False
    over_hard: bool = False
    notes: list[str] = field(default_factory=list)
    # 未校准的估算值：跟模型报回来的真实 input_tokens 对比时用这个当分母。
    raw_total_tokens: int = 0
    # 工具签名的成本（跟着请求一起发、一起计费）。
    tools_tokens: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "total_tokens": self.total_tokens,
            "constitution_tokens": self.constitution_tokens,
            "ledger_tokens": self.ledger_tokens,
            "constraints_tokens": self.constraints_tokens,
            "goal_tokens": self.goal_tokens,
            "budget_tokens": self.budget_tokens,
            "digest_tokens": self.digest_tokens,
            "history_tokens": self.history_tokens,
            "masked_tool_results": self.masked_tool_results,
            "dropped_messages": self.dropped_messages,
            "filled_tool_calls": self.filled_tool_calls,
            "dropped_tool_results": self.dropped_tool_results,
            "over_soft": self.over_soft,
            "over_hard": self.over_hard,
            "raw_total_tokens": self.raw_total_tokens,
            "tools_tokens": self.tools_tokens,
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
    tools_tokens: int = 0,
    goal: str = "",
    continuation: str = "",
    budget_note: str = "",
    include_task_ledger: bool = True,
    conversation: bool = False,
    plan_mode: bool = False,
    delegation_note: str | None = None,
) -> tuple[list[BaseMessage], PayloadReport]:
    """装配最终送进模型的消息序列。顺序固定，前缀稳定，便于命中缓存。

    tools_tokens：工具签名的 token 成本。工具签名是**跟着请求一起发出去、
    也要计费**的一部分，不算进来就会低估载荷（实测 6 个工具约 900 token，
    能把一次调用的真实成本低估一半）。由调用方（主图）算好传进来。

    goal：主人这一轮交代的目标。**带上它，模型才知道"做完"是什么意思**——
    不知道目标就容易用一句"阶段性结论"把没做完的事收尾掉。
    continuation：自动续跑时的交代（上一段用完了／你刚才说还没做完）。
    budget_note：这一条指令的工具额度实况。模型看不见计数器，
    不给它数字它就自己猜，猜错就提前收工。

    conversation：这一轮是**对话**（工作台/客户侧聊天），不是派下来的任务。
    口径不一样：不套用"目标达成才算做完"那套，不主动汇报任务账本，
    寒暄就简短回应。对话轮里最忌讳的是把一句"hello"答成一份项目状态汇报，
    还顺手在结尾写个【待批】——那是把聊天当成了任务。

    plan_mode：这一轮是**Plan 模式**（只出方案，不动手）。工具集已经收成只读，
    但仍要把口径说清楚：模型要给出可执行的方案，而不是"我这就去做"。

    delegation_note：**这一轮的委派口径**（所有者 2026-12-17 裁决一）。
    要不要派子 Agent **由 Agent 自己按触发条件判断**；用户明说不要派或要派（那是服从），
    就照用户说的办。这段话每轮都带着，模型压缩过几轮也不会忘了口径。

    `None`（缺省）＝用**默认口径**（主动派）；`""`＝这一轮**不谈委派**
    （例如这一轮根本没给委派工具，说了也是空话）。
    """
    budget = budget_for(profile)
    report = PayloadReport()

    head: list[BaseMessage] = []
    # 当天日期（每轮都带，系统层）。
    #
    # 为什么必须有：模型**不知道今天是哪天**。不给它，它就拿训练数据里的
    # 旧年份回答"今年什么时候比赛""现在什么行情""最新版本是几"这类问题——
    # 答得像模像样，事实却是错的。日期放进系统层，压缩过几轮也不丢。
    today = _today_line()
    head.append(SystemMessage(content=today))
    report.constitution_tokens += estimate_tokens(today)

    cons = layers.constitution()
    if cons:
        head.append(SystemMessage(content="以下是本任务的宪法层（不可违反）：\n" + cons))
        report.constitution_tokens = estimate_tokens(cons)

    ledger = layers.task_card() if include_task_ledger else ""
    if ledger:
        if conversation:
            # 对话轮里，账本是**背景**（判断当前处在什么阶段），不是要汇报的内容。
            # 不说清楚这一点，模型会拿着账本当开场白：用户随口问一句，
            # 它就答一整份项目状态。
            head.append(
                SystemMessage(
                    content="以下是任务账本（背景，你自己知道就行；"
                    "对方没问进度或状态时，不要复述它、不要罗列计划）：\n" + ledger
                )
            )
        else:
            head.append(SystemMessage(content="以下是任务账本：\n" + ledger))
        report.ledger_tokens = estimate_tokens(ledger)

    # 产品级硬约束：工具的活儿自己干，别回头找用户要接口。
    #
    # 为什么要放在系统层、每轮都带：这句约束必须在**每一次**模型调用里都在，
    # 不能靠"这次任务刚好提到"——否则模型在长对话里压缩过几轮之后，
    # 又会退回去问用户"请给我一个查询天气的接口或 MCP 服务"。
    # 用户只负责授权与拍板，不负责提供接口、方法名或 MCP。
    head.append(
        SystemMessage(
            content=(
                "以下是本产品的硬约束（每轮都带着，不得违反）：\n"
                "- 需要外部信息（天气、行情、资料、公开接口数据）时，"
                "先用本轮已绑定的工具自己去查"
                "（对话链路默认已绑只读联网工具：网页取数、公开检索、天气查询）；\n"
                "- 不要向用户索要网址、接口地址、方法名或 MCP 服务——"
                "用户只负责授权与拍板，不负责提供接口或工具；\n"
                "- 你能自己查到的就自己查；只有确实查不到、"
                "或必须由人来决定/授权时，才向用户提问或申请批准（写【待批】）；\n"
                "- 【待批】只在你确实需要人来拍板、授权或提供外部输入才能继续时才写；"
                "寒暄、闲聊、回答提问、汇报进展都不写。"
            )
        )
    )

    if not plan_mode:
        # 委派口径（所有者 2026-12-17 裁决一，当晚改写）：要不要派由 Agent 自己按触发条件判断。
        # 放在系统层、每轮都带——模型压缩过几轮之后也不会忘了该不该派。
        # Plan 模式不派（那一轮工具已经收成只读），所以不重复说。
        if delegation_note is None:
            # 没人显式给口径时，**默认口径自己顶上**（由 Agent 自己按触发条件判断）：
            # 这条不能因为某个调用方忘了传就消失。
            from ..delegation_policy import MODE_AUTO, note as delegation_note_of

            delegation_note = delegation_note_of(MODE_AUTO)
        if delegation_note:
            head.append(SystemMessage(content=delegation_note))

    if plan_mode:
        # Plan 模式：只出方案，不动手。
        # 工具集已经收成只读（写文件、跑命令、委派都调不着），
        # 但口径也要说清楚——否则模型会写一份"我这就去做"的计划，
        # 主人看了还以为已经做过了。
        head.append(
            SystemMessage(
                content=(
                    "以下是本轮的工作模式（Plan 模式）：\n"
                    "- 这一轮**只出方案，不动手**：不写文件、不跑命令、不改任何东西；\n"
                    "- 动手能力已经收起来了，调用了也不会执行；\n"
                    "- 要给的是**可执行的方案**：要做什么、按什么顺序做、每步要什么、"
                    "哪里需要人拍板；\n"
                    "- 需要看事实就只读地看（公开资料、项目文件），看不全就如实说；\n"
                    "- 不要在结尾写【待批】，除非确实需要人来拍板才能继续。"
                )
            )
        )

    if goal:
        if conversation:
            # 对话轮：对方说的是话，不是派下来的任务。
            # 套用"目标达成＋验证证据才算做完"那套，模型就会给一句寒暄
            # 交一份带验收数字的作业——那是把聊天当成了任务。
            head.append(
                SystemMessage(
                    content=(
                        "以下是对方这一轮说的话（对话，不是派下来的任务）：\n"
                        f"{goal}\n\n"
                        "口径：\n"
                        "- 直接回应对话本身：对方问什么答什么；\n"
                        "- 需要外部信息，先用本轮已绑定的工具自己去查；\n"
                        "- 查不到就如实说查不到，然后停下："
                        "不要换个网址、换个代理一遍遍重试"
                        "（取回的长页面用 read_fetched 按段读回正文，"
                        "别只看预览就重取）；\n"
                        "- 寒暄、闲聊、提问：正常回，别罗列计划、别汇报状态、别自证完成；\n"
                        "- 只有确实需要人来拍板、授权或提供外部输入才能继续时，"
                        "才在最后一行写【待批】；写了【待批】就不要再往下做，等人回话。"
                    )
                )
            )
        else:
            head.append(
                SystemMessage(
                    content=(
                        "以下是主人这一轮交代的目标（这就是本轮要做成的事）：\n"
                        f"{goal}\n\n"
                        "完成口径：\n"
                        "- 目标达成、并且有验证证据，才算做完；\n"
                        "- 没做完但自己能接着做的，不要用「阶段性结论」代替完成，"
                        "接着调工具往下做；\n"
                        "- 确实卡住了（缺信息、要授权、需要人来拍板），就停下来说清缺什么，"
                        "并在最后一行写【待批】——写了【待批】就不要再往下做，等人回话。\n"
                        "（注意：【待批】是「我要人拍板」；不要用它表达「我还没做完」，"
                        "后者应该直接接着调工具做下去。）"
                    )
                )
            )
        report.goal_tokens = estimate_tokens(goal)

    # L1 约束台账：用户当面说过的硬约束，每轮都带着。
    # 这是"说过一次就长期生效"的落点——不进这里，说过的话迟早被压缩掉。
    constraints = layers.constraints_card()
    if constraints:
        head.append(
            SystemMessage(content="以下是用户说过的约束（持续有效，不得违反）：\n" + constraints)
        )
        report.constraints_tokens = estimate_tokens(constraints)

    if budget_note:
        head.append(SystemMessage(content=budget_note))
        report.budget_tokens = estimate_tokens(budget_note)

    if digest:
        head.append(SystemMessage(content="以下是本阶段的压缩摘要卡（细节请按指针取回原文）：\n" + digest))
        report.digest_tokens = estimate_tokens(digest)

    # 只带 mask_before 之后的原始消息；更早的交给摘要卡和档案
    tail = list(messages) if mask_before is None else list(messages)[mask_before:]
    report.dropped_messages = len(messages) - len(tail)

    # 配对修复（载荷层最后一道护栏）：上一轮被中断会留下"有调用、缺结果"
    # 的 AI 消息，主人再来一条新问题时它会被原样带进载荷，接口直接 400
    # （tool call result does not follow tool call）。这里补占位结果、
    # 丢孤立结果；**对话历史不动**（历史是事实，载荷是视图）。
    repair = pairing.repair_tool_pairs(tail)
    tail = repair.messages
    report.filled_tool_calls = repair.filled_calls
    report.dropped_tool_results = repair.dropped_results
    if repair.filled_calls:
        report.notes.append(
            f"补齐 {repair.filled_calls} 条未完成的工具调用结果（上一轮被中断）"
        )
    if repair.dropped_results:
        report.notes.append(
            f"丢弃 {repair.dropped_results} 条没有对应调用的工具结果"
        )

    tail, masked = mask_tool_results(tail, int(budget.get("tool_mask_keep", 6)))
    report.masked_tool_results = masked

    if continuation:
        # 自动续跑的交代放在最后（模型最先看到"接着做"这件事）。
        # 它只在载荷里，不进对话历史：主人在页面上看到的还是 Agent 自己的话。
        tail = tail + [HumanMessage(content=continuation)]

    body = head + tail
    report.history_tokens = estimate_messages(tail)
    report.total_tokens = estimate_tokens_of(body) + tools_tokens
    report.tools_tokens = tools_tokens
    report.raw_total_tokens = raw_estimate_messages(body)

    if report.total_tokens > int(budget["hard"]):
        report.over_hard = True
        report.notes.append("超过硬水位，必须先压缩再调用")
    elif report.total_tokens > int(budget["soft"]):
        report.over_soft = True
        report.notes.append("超过软水位，应尽快在任务边界压缩")
    return body, report


def estimate_tokens_of(messages: Sequence[BaseMessage]) -> int:
    """整份载荷的估算：固定开销 + 斜率 × 未校准估算。

    固定开销是接口自己带的那部分（模型的内置提示词与消息框架），
    我们没发这些内容，但计费里算它——漏掉会让预算闸门偏松。
    """
    raw = raw_estimate_messages(messages)
    if raw <= 0:
        return 0
    total = calibration.offset() + calibration.slope() * raw
    return max(0, int(round(total)))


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
