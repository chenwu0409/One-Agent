"""图运行时：LangGraph 主图。

循环结构：
  compress → agent → (tools | END)
                ↑         ↓
                └── tools ┘

compress 在每次进模型前跑一次预算检查，这是"不撞窗口"的闸门。
状态用 TypedDict 定义，messages 带 add_messages 归约器，保证历史是追加而不是覆盖。
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime
from typing import Annotated, Any, Literal, Sequence, TypedDict

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt

from . import approvals as approvals_mod
from . import cancel as cancel_mod
from . import codemode
from . import delegation_policy
from . import file_origin
from .subagents import registry as subagent_registry
from . import mcp
from . import modelcall
from . import runtime_ctx
from . import observability as obs
from . import sandbox
from .checkpoint.audit import snapshot_checkpoint, snapshot_state
from .checkpoint.store import get_store
from .memory import compress as comp
from .memory import layers
from .memory import promote as promote_mod
from .memory import prewarm as prewarm
from .memory import quality as quality_mod
from .memory.assemble import (
    build_payload,
    estimate_messages,
    estimate_tokens,
    render_transcript,
)
from .models import METER, build_chat_model, guard_price_tier, route
from . import runcfg
from . import scenario as scenario_mod
from .runtime_ctx import (
    get_grants,
    register_delegation_policy,
    register_human_paths,
    register_model_factory,
    register_scenario,
    register_workspace,
)
from .settings import (
    get_settings,
    auto_continue_cap,
    budget_for,
    checkpoint_keep,
    compact_keep_tokens,
    compact_prewarm_ratio,
    code_mode_enabled,
    conversation_turn_round_cap,
    limits,
    model_error_threshold,
    recursion_budget,
    repeat_result_threshold,
    snapshot_mode,
    tool_cap,
    tool_failure_threshold,
    turn_round_cap,
)
from .tool_gate import execute_one, plan as gate_plan, rejection_message, tool_map
from .tools import TOOL_SET_PLAN, TOOL_SET_PROJECT, all_tools, token_cost
from .trace import TraceWriter


class AgentState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    task: str
    step: int
    digest: str
    mask_before: int
    tool_rounds: int
    # 本轮（主人这一条指令）内已经用掉的工具轮次。
    # 每来一条新指令就清零——工具轮次上限按轮算，不按整段对话累计。
    turn_rounds: int
    # 本轮累计工具轮次（一条指令内跨段累计，硬的总量闸门看它）。
    turn_total_rounds: int
    # 本轮已经自动续跑过几次（模型说"还没做完"或额度用完开下一段都算）。
    auto_continues: int
    # 本轮开过几段（每段一段额度）。
    segments: int
    # 自动续跑时给模型的交代（只在载荷里，不进对话历史）。
    continuation: str
    # 上一次目标自检的结论（可观测，不进对话历史）。
    verify_note: str
    # 这一轮不要再调模型了（可观测）。
    # 接口报错、限流、预算到线、主人叫停——这些情况下再调一次只是白花钱、多等一轮，
    # 所以图一看这个标记就不再调（包括不再为了目标自检去调那一次）。
    model_stopped: bool
    # 为什么停（可观测）：服务层靠它判定这次运行的处境。
    # 取值见 `runstate._STOP_REASONS`（加新值要同时加那张表）。
    stop_reason: str
    # 停下来的补充说明（人话，进对外的 detail）。
    stop_note: str
    # 这一轮是不是在等主人拍板或给信息（模型写了【待批】）。
    awaiting_user: bool
    # 等什么（人话）。
    awaiting_note: str
    # 这一轮的结果有没有核实过（自检没能确认就不许当成完成）。
    unverified: bool
    # 这一轮是什么时候开始的（页面据此显示「已用时」，随 checkpoint 落盘）。
    started_at: str
    payload_report: dict[str, Any]
    done: bool
    # 可观测：按节点记账（随 checkpoint 落盘，换进程也还在）
    node_usage: dict[str, Any]
    # 运行凭据：这一轮是用什么条件跑的（续跑必须按同样的条件，见 runcfg）
    run_credentials: dict[str, Any]
    # 约束台账的扫描进度：已经扫到第几条消息（下一轮从这儿往后扫）
    promoted_upto: int
    # 本轮（主人这一条指令）是从什么时候开始的（秒级时间戳）。
    # 用来给每条 Agent 回复标"用了几秒"——主人想知道的正是"等这么久，值不值"。
    turn_started_at: float
    # 上一条消息是什么时候落下的（秒级时间戳）。
    # 每条 Agent 回复的"用时"＝从上一条消息到现在——这一段里模型想了多久、
    # 工具跑了多久，一并算进去（主人等的就是这一段）。
    last_message_at: float
    # 熔断计数：工具连续失败、模型连续报错、压缩连续没收益
    tool_failures: dict[str, int]
    # 「结果没变化」熔断的记账（契约 v53 第五十三节）：
    # 键 = 工具名 + 参数指纹，值 = {"hash": 上次返回内容的指纹, "count": 连续相同次数}。
    # 失败熔断只看"有没有报错"，真正烧额度的是"没报错、也没变化"——
    # 2026-12-17 那一轮有 51 次工具返回内容与之前逐字相同，一次都没"失败"。
    tool_signatures: dict[str, dict[str, Any]]
    model_errors: int
    compress_misses: int
    # 压缩连续压出红线级质量问题的次数（与"没收益"分开计数）
    compress_quality_misses: int
    # 压缩状态（**给人看的**，契约 v44 第四十四节）：
    # 主人手动压过一次之后，这里记下"压过没有、什么时候压的、省了多少"。
    # 只写状态，**不写"要不要手动压"这类指令**——指令留在会话外，
    # 免得留在检查点里被下一轮普通对话误读。
    compact_state: dict[str, Any]
    # 超窗重试：本地判定装不下时，**先压一次再发**（只压一次）。
    # 口径来源：所有者 2026-12-18「超窗→先压一次再发」。
    window_retry: int
    # 这一轮要先去做一次压缩（超窗重试时置位；压缩节点用完清掉）。
    route_compress: bool
    # 这次压缩是**被迫**的（超窗重试）：不按水位决定级别，直接压到最狠的一级。
    compress_forced: bool
    # 这一轮**撤掉了工具**（步数到线）：只准说话，不绑工具（对齐 OpenCode
    # 的"最后一步撤掉工具、让模型只能用文字收尾"）。
    tools_withdrawn: bool


def _last_ai(messages: Sequence[BaseMessage]) -> AIMessage | None:
    for m in reversed(messages):
        if isinstance(m, AIMessage):
            return m
    return None


def _ai_text(message: Any) -> str:
    """取一条模型消息的正文（认得出字符串就原样给，不是就转成字符串）。"""
    if message is None:
        return ""
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    return str(content)


def _model_display_name(model_key: str) -> str:
    """模型键（`m27`）换成人看得懂的名字（`MiniMax-M2.7`）。"""
    if not model_key:
        return ""
    try:
        from .models import get_spec

        spec = get_spec(model_key)
    except Exception:  # noqa: BLE001  取不到配置就退回键本身，不影响回复
        return model_key
    return getattr(spec, "display_name", "") or model_key


def _stamp_reply(
    message: Any,
    *,
    elapsed_seconds: float,
    model_key: str,
    think_seconds: float = 0.0,
) -> Any:
    """给一条 Agent 回复盖上"用时"与"用的哪个模型"。

    **为什么记在这条消息上**：主人问的是"这条回复等了多久、是谁写的"。
    这两个数只有产生这条回复的那一刻才知道——
    事后从别处推是推不准的（推出来的数就是假数，不该给主人看）。

    **思考用时**（`apcore_think_seconds`）：这一次模型调用本身花了多久。
    主人要的是"思考 1 秒"这种颗粒度（契约 v34 第 34.2 条第 4 款），
    所以单独记一个数——它跟"这一轮总共等了多久"不是一回事。

    记在 `response_metadata` 里：它随 checkpoint 落盘，重启后还在。
    """
    if message is None:
        return message
    meta = dict(getattr(message, "response_metadata", None) or {})
    meta["apcore_elapsed_seconds"] = round(max(0.0, float(elapsed_seconds or 0.0)), 3)
    meta["apcore_think_seconds"] = round(max(0.0, float(think_seconds or 0.0)), 3)
    meta["apcore_model"] = str(meta.get("model_name") or "") or _model_display_name(model_key)
    try:
        message.response_metadata = meta
    except Exception:  # noqa: BLE001  盖不上也不影响回复本身
        pass
    return message


def _stamp_tool_elapsed(message: Any, seconds: float) -> Any:
    """给一条工具结果盖上"这一下跑了多久"（契约 v34 第 34.2 条第 4 款）。

    **为什么记在这条消息上**：主人要看到"Shell 0.4 秒"这种颗粒度。
    这个数只有**跑完那一刻**才知道——事后从别处推是假数。
    它随 checkpoint 落盘，重启后还在。
    """
    if message is None:
        return message
    try:
        extra = dict(getattr(message, "additional_kwargs", None) or {})
        extra["apcore_elapsed_seconds"] = round(max(0.0, float(seconds or 0.0)), 3)
        message.additional_kwargs = extra
    except Exception:  # noqa: BLE001  盖不上也不影响这次执行
        pass
    return message


def _budget_note(turn_rounds: int, turn_total: int, total_cap: int | None = None) -> str:
    """这一条指令的工具额度实况，说给模型听。

    为什么要有它：模型看不见计数器，只会凭感觉猜"我是不是没额度了"。
    猜错了就提前收工——实测里出现过"额度还剩一大截，它却写「需要更多额度」就停下"。
    把真实数字给它，它自己就能判断还能不能接着做。

    **上限不设限的时候（默认口径）**：不说数字，改说"没有额度会用完这回事"——
    免得模型自己脑补一个额度出来，又提前收工。
    """
    if total_cap is None:
        total_cap = turn_round_cap()
    seg_cap = tool_cap()
    if total_cap is None and seg_cap is None:
        return (
            "【额度实况】这一条指令**不设工具调用次数上限**——"
            "没有「额度快用完」这回事，别因为担心额度而提前收工。"
            "但也别空转：每一步都要有依据，查不到就如实说查不到；"
            "事情做完就停，别为了凑数反复重试。"
        )
    if total_cap is None:
        total_text = "这一条指令不设工具调用次数上限"
    else:
        total_text = (
            f"这一条指令还可以再调 {max(0, total_cap - turn_total)} 次工具"
            f"（本条指令总共 {turn_total}/{total_cap} 次）"
        )
    if seg_cap is None:
        seg_text = "本段不设上限"
    else:
        seg_text = f"本段 {turn_rounds}/{seg_cap} 次"
    return (
        f"【额度实况】{total_text}，{seg_text}。"
        "只要还能调工具，就接着做下去，不要因为「怕没额度」提前收工；"
        "额度真的用完了（只有设了上限才会发生），系统会自己给你一句阶段性结论，那时再停也不迟。"
    )


def _cap_used_text(state: AgentState, cap: int | None) -> str:
    """收尾话术里的「已用/上限」。

    上限不设限时**不出现数字**——话术里写着「12/0」比不写更让人困惑。
    """
    used = int(state.get("turn_total_rounds", 0) or 0)
    return f"（{used}/{cap}）" if cap is not None else ""


def _cleared_stop(state: AgentState) -> dict[str, Any]:
    """新一轮里，上一轮的「为什么停了」不再代表本轮。

    为什么要有这一步：停止原因写在状态里，而状态是**跨轮保留**的。
    上一轮调模型报了错（`stop_reason="model_error"`），主人再问一句、
    这一轮真跑成了——如果不清，对外报的仍然是「没答完／执行失败」，
    主人看到的就是「我明明得到答复了，它还说失败」。
    状态判定那一层（`runstate.classify`）先看停止原因、后看其它信号，
    所以必须在这里把上一轮的旧账清掉。

    只在**模型调用成功**时清：这一轮真跑成了，就不该再挂着上一轮的错误。
    「主人叫停」不清——那是主人自己的动作，不能被后一轮悄悄抹掉。
    """
    reason = str(state.get("stop_reason") or "")
    if not reason or reason == "stopped_by_user":
        return {}
    return {"stop_reason": "", "stop_note": ""}


def _starts_new_turn(messages: Sequence[BaseMessage]) -> bool:
    """这一轮是不是主人刚下的一条新指令。

    判据：**最后一条消息是人说的话**。
    - 刚提交新指令 → 消息尾巴是人话 → 新的一轮，工具额度重新算；
    - 工具循环中（agent → tools → agent 来回）→ 尾巴是工具结果或模型消息 → 不是新一轮。
    """
    if not messages:
        return False
    return isinstance(messages[-1], HumanMessage)


# 模型说"还没做完、但我能接着做"时用的标记。
# 写上它，系统就自己接着跑，不用等人推一下。
CONTINUE_MARK = "【继续】"

# 模型说"我卡住了，要人来拍板"时用的标记。
# 它跟【继续】是两回事：卡住了就停下来问人，不能自己转个不停。
# 目标送进模型时就交代清楚了这两个标记的区别。
NEEDS_HUMAN_MARK = "【待批】"

# 目标自检说"目标已达成"时用的标记。
# 只有明确写了它才算达成——认不出来就保留「未确认」，不许默认当成做完。
DONE_MARK = "【达成】"

# 一段额度用完时的续跑交代。
# 关键：**要说清额度已经重置了**，否则模型会以为"没额度了"，
# 于是写一句"需要更多额度"就停下来——其实它还能继续做。
SEGMENT_NOTE = (
    "【自动续跑】上一段的工具额度用完了，**额度已经重置**，"
    "你现在可以继续调工具做下去（这一条指令的总额度还远没到线）。"
    "主人的目标还没达成，接着往下做：继续调工具推进目标，"
    "不要用「阶段性结论」代替完成，也不要因为「额度用完」停下来。"
    "确实卡住了（缺的是人的决定、要授权），就停下来说清缺什么。"
)

# 模型自己说还没做完时的续跑交代。
CONTINUE_NOTE = (
    "【自动续跑】你刚才说明还没做完。不用等人回复，接着调工具推进主人的目标；"
    "做完了再给最终答复。确实卡住了（缺的是人的决定、要授权），就停下来说清缺什么。"
)

# 目标自检的提问：让模型自己判断"到底做完没有"，不靠它自觉。
VERIFY_PROMPT = """判断主人的目标是否已经达成。只回答两行：
第一行：【达成】或【继续】或【待批】
第二行（一句话）：依据是什么（做完了什么／还差什么、下一步做什么）。

【主人这一轮的目标】
{goal}

【Agent 最后的输出】
{answer}

口径：
- 目标真的做成、并且有验证证据（文件写好了、命令跑通了、结果核实过）→【达成】；
- 还差什么自己能接着做（不缺信息、不需要人拍板）→【继续】，并写清下一步；
- 还差的是**人的决定**（要主人选方案、要授权、要提供信息）→【待批】，
  第二行写清要主人定什么。

注意：【继续】和【待批】的区别只在于"剩下的事是不是要人拍板"。
如果剩下的事是"再调几次工具就能做完"，那就是【继续】，不要写【待批】。"""


def _asks_continue(message: Any) -> bool:
    """模型自己说"还没做完、但我能接着做"吗（它写了【继续】标记）。

    注意：写了【待批】（要人拍板）就不算"能接着做"——那种情况要停下来问人，
    不能自己转个不停。
    """
    if message is None:
        return False
    content = getattr(message, "content", message)
    if not isinstance(content, str):
        content = str(content)
    if NEEDS_HUMAN_MARK in content:
        return False
    return CONTINUE_MARK in content


def _needs_human(text: str) -> bool:
    """这段话是不是在要求人来拍板（模型写了【待批】）。"""
    if not text:
        return False
    return NEEDS_HUMAN_MARK in text


def _verify_says_continue(text: str) -> bool:
    """目标自检的结论：只有明确写了【继续】才算"还没做完"。

    认不出来就当"做完了"——宁可停在这里让人看一眼，
    也不要因为判读不清而让机器自己转个不停。
    """
    if not text:
        return False
    if NEEDS_HUMAN_MARK in text:
        return False
    return CONTINUE_MARK in text


def _verify_says_done(text: str) -> bool:
    """目标自检的结论：明确写了【达成】才算达成。

    与 `_verify_says_continue` 是一对：**认不出来就是认不出来**，
    不能因为「没写继续」就当成「做完了」——自检失败或格式不明时，
    这一轮只能报「结果待核实」。
    """
    if not text:
        return False
    if NEEDS_HUMAN_MARK in text:
        return False
    return DONE_MARK in text


# 一次模型调用失败 → 状态里的停止原因。
# 取值与 `runstate._STOP_REASONS` 一一对应（对外报什么，全看这张表）。
_STOP_REASON_BY_KIND = {
    modelcall.KIND_RESPONSE_TRUNCATED: "response_truncated",
    modelcall.KIND_CONTROL: "control_unavailable",
    modelcall.KIND_CANCELED: "stopped_by_user",
    modelcall.KIND_CONTEXT: "context_exceeded",
    modelcall.KIND_BUDGET: "budget_exhausted",
    modelcall.KIND_RATE_LIMIT: "rate_limited",
}


def _tool_failed(message: ToolMessage) -> bool:
    """这条工具结果是不是一次失败。

    判定看结果文本本身：工具执行器把异常写成"工具执行失败：…"
    交给模型看，熔断也认同一份口径——不然模型看到的和熔断记的不是一回事。
    """
    content = message.content if isinstance(message.content, str) else str(message.content)
    return content.startswith("工具执行失败：") or content.startswith("工具不存在：")


# 可以**并行**跑的只读工具：读文件、读文档、读图、联网取数。
#
# 分界只有一条：**会不会改东西**。会改的（写文件、暂存文件、记台账、
# 报待办、跑命令、派子任务）一律串行——并行会打架。
# 名单只有一份（在 `codemode` 里，代码编排那边也用同一份）。
_PARALLEL_SAFE_TOOLS = codemode.PARALLEL_SAFE_TOOLS


def _is_readonly_tool(name: str) -> bool:
    """这个工具是不是只读的（可以并行跑）。"""
    return str(name or "") in _PARALLEL_SAFE_TOOLS


def _tool_signature(item: Any) -> str:
    """工具名 + 参数的指纹：用来认"这是同一组参数"。"""
    args = getattr(item, "args", None)
    if not isinstance(args, dict):
        args = {}
    try:
        blob = json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        blob = repr(args)
    digest = hashlib.sha1(blob.encode("utf-8", "replace")).hexdigest()[:16]
    return f"{getattr(item, 'name', '')}:{digest}"


def _content_digest(text: str) -> str:
    return hashlib.sha1(str(text or "").encode("utf-8", "replace")).hexdigest()[:16]


def _remember_signature(
    signatures: dict[str, Any], signature: str, content: str
) -> dict[str, Any]:
    """记下"这一组参数这次返回了什么"，并算连续相同次数。

    连续相同次数 ≥ 阈值时，下一次同样的调用会被拦下（见 tools_node）。
    记账只留最近的若干条，别让状态无限长。
    """
    digest = _content_digest(content)
    previous = signatures.get(signature) or {}
    if str(previous.get("hash", "")) == digest:
        count = int(previous.get("count", 0) or 0) + 1
    else:
        count = 1
    signatures[signature] = {"hash": digest, "count": count}
    if len(signatures) > 200:
        signatures = dict(list(signatures.items())[-100:])
    return signatures


def _tools_cost(tools) -> tuple[int, int]:
    """工具签名的 token 成本：返回 (校准后估算, 未校准估算)。

    工具签名是跟着请求一起发出去、也要计费的一部分。
    实测 6 个工具约 900 token——不算进载荷估算，一次调用的真实成本会被低估一半。
    """
    return token_cost(tools)


def _stop_patch(
    state: AgentState,
    outcome: Any,
    *,
    trace: TraceWriter | None = None,
    payload_report: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """一次模型调用没能完成时，图怎么收场。

    这里只做两件事：
    1. 把「为什么停」写进状态（`stop_reason`），服务层据此对外报状态
       （口径见 `runstate`）；
    2. 给主人一句人话（不是异常栈）。

    注意：**不写 `done`**——停下不等于做完。真正「做完」由目标自检说了算，
    自检没跑通就是「结果待核实」，不能报完成。
    """
    reason = _STOP_REASON_BY_KIND.get(str(getattr(outcome, "kind", "")), "model_error")
    kind = str(getattr(outcome, "kind", "") or "")
    raw_error = str(getattr(outcome, "error", "") or "")
    detail = str(getattr(outcome, "detail", "") or getattr(outcome, "error", "") or "本轮已停下。")
    patch: dict[str, Any] = {
        "messages": [AIMessage(content=f"[系统] {detail}")],
        "model_stopped": True,
        "stop_reason": reason,
        # 原始报错原样带出（所有者 2026-12-17 裁决四）：对外那句人话后面
        # 附上服务商/模型自己报的错，不做转义。
        "stop_note": raw_error or detail,
        "payload_report": payload_report or state.get("payload_report", {}),
    }
    if reason == "model_error":
        errors = int(state.get("model_errors", 0) or 0) + 1
        threshold = model_error_threshold()
        patch["model_errors"] = errors
        if kind in (modelcall.KIND_OVERLOAD, modelcall.KIND_PROVIDER_LIMIT):
            # **服务商那边繁忙**，不是主人的错——话要说清楚（契约 v27 第 27.5 节）。
            if threshold is not None and errors >= threshold:
                text = (
                    f"[系统] 模型服务连续 {errors} 次繁忙（服务商那边过载），"
                    f"已自动重试仍失败，本轮停止。最后一次错误：{detail}。"
                    "稍后可以从断点续跑。"
                )
            else:
                text = (
                    f"[系统] 模型服务当前繁忙（服务商那边过载）：{detail}。"
                    "本轮停在这里，稍后可以从断点续跑。"
                )
        elif threshold is not None and errors >= threshold:
            text = (
                f"[系统] 模型接口连续 {errors} 次调用失败，已熔断，本轮停止。"
                f"最后一次错误：{detail}。"
                "请检查模型接入信息或稍后从断点续跑。"
            )
        elif threshold is None:
            # 熔断不设限：只报这一次错，不因为连续报错而停。
            text = (
                f"[系统] 模型接口调用失败（第 {errors} 次）："
                f"{detail}。本轮停止，可从断点续跑。"
            )
        else:
            text = (
                f"[系统] 模型接口调用失败（{errors}/{threshold}）："
                f"{detail}。本轮停止，可从断点续跑。"
            )
        patch["messages"] = [AIMessage(content=text)]
    if trace is not None:
        try:
            trace.write("model_stopped", reason=reason, detail=detail)
        except Exception:  # noqa: BLE001  写不进去也不能让任务停摆
            pass
    if extra:
        patch.update(extra)
    return patch


def make_nodes(
    trace: TraceWriter,
    profile: str | None = None,
    model_factory=None,
    force_model: str | None = None,
    tools_enabled: bool = True,
    thread_id: str = "default",
    extra_tools: Sequence[Any] | None = None,
    scenario: str = "",
    *,
    tools_override: Sequence[Any] | None = None,
    tool_set: str = "",
    tool_runner=None,
    model_preflight=None,
    budget_task_id: str = "",
    constraint_scope: Literal["tenant", "task"] = "tenant",
    conversation: bool = False,
    plan_mode: bool = False,
) -> dict[str, Any]:
    if constraint_scope not in ("tenant", "task"):
        raise ValueError("constraint scope must be tenant or task")
    if tool_set == TOOL_SET_PLAN:
        # Plan 模式由工具集本身决定：只读工具集＝这一轮只出方案。
        plan_mode = True
    if tools_enabled and tools_override is None and tool_set:
        # 具名工具集：对话链路的默认能力（例如"只读联网"）。
        # **内置**工具按名字给：没进这一套的它就调不着，不靠提示词劝它别乱来。
        # 外部 MCP 工具不在这里裁（那是配置里登记的能力，另走同一道沙箱口）。
        from .tools import tool_set as resolve_tool_set

        tools = resolve_tool_set(tool_set)
        if not tools:
            # 不认识的工具集 = 不给工具（不悄悄退化成全套）。
            trace.write("tool_set_unknown", tool_set=tool_set)
    else:
        tools = (list(tools_override) if tools_override is not None else all_tools()) if tools_enabled else []
    if tools_enabled and tools_override is None and (not tool_set or tool_set == TOOL_SET_PROJECT):
        # 外部 MCP 工具从同一道沙箱口进：口径一样，审批一样。
        # 连不上就当没有这些工具，不让整个图挂掉。
        #
        # 只有**能力宽的那一套**才带上外部 MCP：
        # "只读联网"这一套既然承诺只读，就不把来历不明的外部工具塞进去。
        mcp_result = mcp.load_tools()
        for err in mcp_result.errors:
            trace.write("mcp_load_error", error=err)
        if mcp_result.tools:
            trace.write("mcp_tools_loaded", tools=[t.name for t in mcp_result.tools])
        tools = tools + list(mcp_result.tools)
    if extra_tools:
        # 额外注入的工具（自检与测试用：直接塞一个 MCP 工具进来，
        # 不用改配置就把它当外部工具走一遍闸门）。
        tools = tools + list(extra_tools)
    # 作用域（场景）收能力：被收掉的工具**根本不绑给模型**。
    # 光靠闸门拒绝不够——模型看不见它，才不会去试它。
    if scenario:
        before = [str(getattr(t, "name", "")) for t in tools]
        tools = scenario_mod.filter_tools(scenario, tools)
        removed = sorted(set(before) - {str(getattr(t, "name", "")) for t in tools})
        if removed:
            trace.write("scenario_tools_removed", scenario=scenario, tools=removed)
    # 代码编排（Code Mode 等价物）：模型自己写一小段 JS 去编排**这一轮已有的**工具。
    # 授权面不扩大——能编排的就是上面这些工具（目录里一个不多），
    # 脚本里的每一次调用还要再过一遍沙箱。
    if tools_enabled and tools and code_mode_enabled() and codemode.runtime_available():
        catalog_tools = [
            t
            for t in tools
            if str(getattr(t, "name", "")) not in codemode.BLOCKED_IN_CODEMODE
        ]
        if catalog_tools:
            from .tools import code_mode_tool

            tools = list(tools) + [code_mode_tool(catalog_tools)]
            trace.write("code_mode_bound", tools=[str(getattr(t, "name", "")) for t in catalog_tools])
    tools_by_name = tool_map(tools)
    model_cache: dict[str, Any] = {}
    # 工具签名的成本：每次带工具的调用都要发出去、都要计费。
    tools_tokens, raw_tools_tokens = _tools_cost(tools)

    def total_round_cap() -> int | None:
        """一条指令内工具调用的硬闸门。

        **默认不设限**（返回 `None`）：上限不设时，不因为次数到线而收尾，
        由模型自己判断做完了没有；钱与失败熔断这两道闸门照旧在。

        两边都设了数值时：对话轮用更窄的那个上限——聊天是"回一句话"，
        不是"做成一件事"；任务轮那个数是为了长活不半途而废。
        """
        return conversation_turn_round_cap() if conversation else turn_round_cap()

    def model_for(key: str, *, with_tools: bool):
        ck = f"{key}:{with_tools}"
        if ck not in model_cache:
            if model_factory is not None:
                model_cache[ck] = model_factory(key, with_tools)
            else:
                base = build_chat_model(key)
                model_cache[ck] = base.bind_tools(tools) if with_tools else base
        return model_cache[ck]

    def _model_summary(dropped: list[BaseMessage]) -> str:
        """让模型自己把被摘掉的那一段讲清楚（OpenCode 的做法）。

        为什么要有这一段：早先的摘要卡是**模板**——列了"原文分片""用户诉求"
        "证据指针"，但没有"这件事到底进展到哪一步、为什么这么判断"。
        模型下一轮看到的是一堆线索，不是结论。压缩的**当下**它刚读完这一段，
        让它自己总结一次最准。

        写不出、调用失败、或不值得写 → 照旧用模板卡片（不挡路）。
        这一段只进摘要卡，不进对话历史，主人看到的历史一个字没少。
        """
        if not dropped:
            return ""
        transcript = render_transcript(dropped, limit_chars=40000)
        if not transcript.strip():
            return ""
        prompt = (
            "你要把刚才这一段工作压缩成一段**能接着干**的摘要（最多 800 字）。\n"
            "写这几件事，用小标题分点，不要寒暄：\n"
            "1. 目标与用户诉求：这一段要达成什么、用户明确要求过什么；\n"
            "2. 已完成：做成了什么（按事实，别写没做过的）；\n"
            "3. 关键结论与理由：查到了什么、为什么这么判断；\n"
            "4. 已证伪的路径：试过但行不通的，别让人再试一遍；\n"
            "5. 未完成与下一步：还差什么、下一步做什么；\n"
            "6. 需要人拍板的事项：没有就写「无」。\n\n"
            "纪律：**不要编造文件路径或行号**（要指路就写原文里出现过的路径，"
            "拿不准就别写）；**不要改写任何编号条款**；"
            "用户说过的硬约束原样保留。"
        )
        payload = [SystemMessage(content=prompt), HumanMessage(content=transcript)]
        try:
            key = force_model or route(
                estimate_tokens(transcript), history_depth=len(dropped)
            )
            outcome = modelcall.call_model(
                key=key,
                budget_task_id=budget_task_id,
                preflight=model_preflight,
                model=model_for(key, with_tools=False),
                payload=payload,
                thread_id=thread_id,
                trace=trace,
                node=obs.NODE_COMPRESS,
                estimated_tokens=estimate_tokens(transcript),
                profile=profile,
                report={},
            )
        except Exception as exc:  # noqa: BLE001 写不出摘要不该挡住压缩
            trace.write("compress_summary_failed", error=f"{type(exc).__name__}: {exc}")
            return ""
        if not outcome.ok:
            trace.write("compress_summary_failed", kind=outcome.kind)
            return ""
        text = _ai_text(outcome.message).strip()
        trace.write("compress_summary", chars=len(text))
        return text

    def _compress_impl(state: AgentState) -> dict[str, Any]:
        messages = state.get("messages", [])
        tokens = estimate_messages(messages)

        # 熔断 1：连续压了多次都没有收益，就别再压了——问题不在历史长度上，
        # 再压下去只是白花 token。这时改成直接放行，把判断留给模型。
        misses = int(state.get("compress_misses", 0) or 0)
        quality_misses = int(state.get("compress_quality_misses", 0) or 0)
        breaker = int(limits().get("compress_circuit_breaker", 3) or 0)
        if breaker > 0 and misses >= breaker:
            trace.write("compress_breaker", misses=misses, tokens=tokens)
            return {"compress_misses": misses, "compress_quality_misses": quality_misses}

        # 熔断 2：连续压出红线级质量问题，也别再压了——压了反而有害。
        quality_breaker = int(limits().get("compress_quality_breaker", 3) or 0)
        if quality_breaker > 0 and quality_misses >= quality_breaker:
            trace.write("compress_quality_breaker", misses=quality_misses, tokens=tokens)
            return {"compress_misses": misses, "compress_quality_misses": quality_misses}

        # 压缩级别：两条水位线谁先到谁开压（预算档的软/硬线 ＋ 窗口留空线）。
        window_info = modelcall.window_status(
            force_model or route(tokens, history_depth=len(messages)), 0, 0, profile
        )
        if state.get("compress_forced"):
            # 超窗重试：这一次是**被迫**压的——不按水位，直接压到最狠的一级。
            # 压完还装不下就照旧不发请求（绝不把装不下的请求发出去被上游拒）。
            level = "L4"
        else:
            level = comp.decide_level(
                tokens,
                profile,
                window=int(window_info.get("window", 0) or 0),
                reserve=int(window_info.get("reserve", 0) or 0),
            )
        keep_tokens = compact_keep_tokens()
        previous_mask = int(state.get("mask_before", 0) or 0)
        start: int | None = None
        summary = ""
        if level != "none":
            # 先算切点，再让模型把**被摘掉的那一段**讲清楚——
            # 它刚读完这一段的时候总结最准（OpenCode 的做法）。
            # 切点优先用 LangChain 的 SummarizationMiddleware 算
            # （成对保护更严），算不出来回退我们自己的 plan_cut。
            start = comp.plan_cut_preferred(
                messages, level=level, profile=profile, keep_tokens=keep_tokens
            )
            # 只在"确实又摘掉了一段新内容"时才让模型再总结一次：
            # 上一轮已经总结过的那段，摘要卡里已经有了，不必再花一次模型调用。
            if start > previous_mask:
                # 提前量：先看有没有后台预写好的摘要——**对得上才用**，
                # 对不上（中间又来了新消息、切点挪了位）就照常写一次新的，
                # 不拿半对不对的摘要去冒充。
                fingerprint_value = prewarm.fingerprint(messages, previous_mask, start)
                summary = prewarm.take(
                    thread_id,
                    mask_before=previous_mask,
                    cut=start,
                    fingerprint_value=fingerprint_value,
                )
                if summary:
                    trace.write(
                        "prewarm_used",
                        cut=int(start),
                        mask_before=previous_mask,
                        chars=len(summary),
                    )
                else:
                    summary = _model_summary(list(messages[previous_mask:start]))
        result = comp.compress(
            messages,
            profile=profile,
            stage=state.get("task", "")[:40],
            force_level=level,
            keep_tokens=keep_tokens,
            summary_text=summary,
            start=start,
        )

        budget = budget_for(profile)
        min_gain = int(budget.get("prune_min_gain", 20000))

        # 没什么可压的（历史还短）：不算失败，也不计入熔断计数。
        if result.level == "none":
            trace.write("compress_skip", tokens=tokens, level=result.level, gain=result.gain)
            patch = obs.node_patch(
                "",
                None,
                estimated=tokens,
                extra={"skipped": 1, "gain": int(result.gain)},
            )
            METER.record_node(obs.NODE_COMPRESS, patch)
            return {
                "compress_misses": misses,
                "compress_quality_misses": quality_misses,
                "node_usage": obs.merge_nodes(state.get("node_usage"), obs.NODE_COMPRESS, patch),
            }

        # 质量判定：这次压缩"值不值"。量的收益要乘上质系数才是真收益。
        # 验收时带上原文与宪法：证据指针必须逐字一致、宪法条款不许被改写、
        # 用户明确约束必须还在摘要卡里——这三条是"压缩不改写证据"的最后一道闸，
        # 摘要卡自己宣称"禁止改写"，那就得真的验一遍，不能只靠声明。
        original_text = "\n".join(
            m.content if isinstance(m.content, str) else str(m.content)
            for m in messages
        )
        dropped = list(messages[: result.mask_before]) if result.mask_before else []
        constraints = comp.extract_constraints(dropped)
        assessment = quality_mod.assess(
            result.digest,
            original_text=original_text,
            constitution_text=layers.constitution(),
            constraints=constraints,
        )
        effective_gain = int(result.gain * assessment.factor)

        # 红线级：这次压缩有害——不采用（不挂摘要卡、不截断历史），
        # 原始内容仍在归档里可回溯，任务继续往下跑，并留痕告诉人为什么。
        if assessment.rejected:
            trace.write(
                "compress_rejected",
                level=result.level,
                gain=result.gain,
                factor=assessment.factor,
                red_lines=assessment.red_lines,
            )
            patch = obs.node_patch(
                "",
                None,
                estimated=tokens,
                extra={
                    "rejected": 1,
                    "gain": int(result.gain),
                    "quality": assessment.verdict,
                    "quality_factor": assessment.factor,
                },
            )
            METER.record_node(obs.NODE_COMPRESS, patch)
            return {
                "compress_misses": misses + 1,
                "compress_quality_misses": quality_misses + 1,
                "node_usage": obs.merge_nodes(state.get("node_usage"), obs.NODE_COMPRESS, patch),
            }

        meaningful = effective_gain >= min_gain or result.level == "L4"

        if not meaningful:
            trace.write(
                "compress_skip",
                tokens=tokens,
                level=result.level,
                gain=result.gain,
                effective_gain=effective_gain,
                quality=assessment.verdict,
            )
            patch = obs.node_patch(
                "",
                None,
                estimated=tokens,
                extra={
                    "skipped": 1,
                    "gain": int(result.gain),
                    "effective_gain": effective_gain,
                    "quality": assessment.verdict,
                    "quality_factor": assessment.factor,
                },
            )
            METER.record_node(obs.NODE_COMPRESS, patch)
            # 压了但没剩下什么（或者质量打折后不值）——记一次没收益。
            return {
                "compress_misses": misses + 1,
                "compress_quality_misses": quality_misses,
                "node_usage": obs.merge_nodes(state.get("node_usage"), obs.NODE_COMPRESS, patch),
            }

        # 压缩前兜底：这次真要摘掉这一段了，先把里面用户说过的硬约束接进台账。
        # 为什么要有这道兜底：压缩跑在调模型之前，历史里那些还没被扫过的约束
        # 可能在这一步就被摘掉了。摘掉之后它们只剩归档里的一份副本。
        # 指纹去重让重复扫一遍没有副作用。
        if constraint_scope == "task":
            backstop = promote_mod.PromoteResult()
        else:
            try:
                backstop = promote_mod.promote(
                    dropped,
                    since=0,
                    max_entries=int(limits().get("constraint_max_entries", 30) or 30),
                )
            except Exception as exc:  # noqa: BLE001  兜底写不进去也不能让压缩停摆
                backstop = promote_mod.PromoteResult(failed=True, error=str(exc))
        if backstop.promoted:
            trace.write("constraints_promoted", items=backstop.promoted, stage="compress")
        if backstop.failed:
            trace.write("promote_failed", error=backstop.error, stage="compress")

        trace.write(
            "compress",
            level=result.level,
            before=result.before_tokens,
            after=result.after_tokens,
            gain=result.gain,
            effective_gain=effective_gain,
            quality=assessment.verdict,
            quality_factor=assessment.factor,
            archive=result.archive_path,
            problems=assessment.problems,
        )
        # 摘要卡累积，最多保留最近两张，避免卡片本身膨胀
        prev = state.get("digest", "")
        merged = (prev + "\n\n" + result.digest).strip() if prev else result.digest
        if merged.count("## 阶段摘要卡") > 2:
            merged = merged.split("## 阶段摘要卡", 2)[1]
            merged = "## 阶段摘要卡" + merged

        # 记账：压缩这一段省下了多少 token（省下来的是真金白银）
        patch = obs.node_patch(
            "",
            None,
            estimated=int(result.before_tokens),
            extra={
                "after_tokens": int(result.after_tokens),
                "gain": int(result.gain),
                "effective_gain": effective_gain,
                "quality": assessment.verdict,
                "quality_factor": assessment.factor,
            },
        )
        METER.record_node(obs.NODE_COMPRESS, patch)
        return {
            "digest": merged,
            "mask_before": result.mask_before,
            "compress_misses": 0,
            # 质量这一关过了，计数清零
            "compress_quality_misses": 0,
            # 压缩状态（契约 v44 第四十四节）：**给人看的**——
            # 主人得知道这段被压过（自动压的也一样要看得见）。
            "compact_state": {
                "at": datetime.now().isoformat(timespec="seconds"),
                "level": result.level,
                "before_tokens": int(result.before_tokens),
                "after_tokens": int(result.after_tokens),
                "gain": int(result.gain),
                "manual": False,
                "message_count": len(messages),
                "note": "上下文满了，系统自动压了一次（原文仍然在，随时能翻回去看）。",
            },
            "node_usage": obs.merge_nodes(state.get("node_usage"), obs.NODE_COMPRESS, patch),
        }

    def compress_node(state: AgentState) -> dict[str, Any]:
        """压缩节点：压完这一次，把"要去压缩"的标记清掉。

        为什么必须清：超窗重试时置位的标记如果留着，
        压缩完回到模型节点还会再拐回来压一次——一直压到没得压为止。
        压不动、压出红线也一样：清掉，让模型照旧发请求（发不出去就照实说）。
        """
        patch = _compress_impl(state)
        patch["route_compress"] = False
        patch["compress_forced"] = False
        return patch

    def _promote_constraints(state: AgentState) -> dict[str, Any]:
        """把用户当面说过的硬约束接进 L1 约束台账。

        什么时候做：每次进模型之前扫一遍新增的人话。
        这样"说过一次"当场生效，不必等到下一次压缩才想起来。

        扫哪一段：只扫上次扫完之后新来的消息（用消息条数记进度），
        所以开销是常数级的，不随对话变长。
        压缩摘掉的旧消息仍然留在状态里（压缩只是不进载荷），
        因此这里看到的是全量历史，不会漏。

        失败不阻断：写台账是辅助动作，写不进去记一笔痕迹，任务照跑。
        """
        messages = state.get("messages", [])
        if constraint_scope == "task":
            return {"promoted_upto": len(messages)}
        cursor = int(state.get("promoted_upto", 0) or 0)
        patch: dict[str, Any] = {}
        if cursor >= len(messages):
            return {"promoted_upto": cursor}
        try:
            result = promote_mod.promote(
                messages,
                since=cursor,
                max_entries=int(limits().get("constraint_max_entries", 30) or 30),
            )
        except Exception as exc:  # noqa: BLE001  台账写不进去也不能让任务停摆
            trace.write("promote_failed", error=f"{type(exc).__name__}: {exc}")
            return {"promoted_upto": cursor}
        if result.promoted:
            trace.write("constraints_promoted", items=result.promoted)
        if result.preferences:
            trace.write("constraints_preference", items=result.preferences)
        if result.failed:
            trace.write("promote_failed", error=result.error)
        patch["promoted_upto"] = len(messages)
        return patch

    def _maybe_prewarm(
        state: AgentState,
        messages: list[BaseMessage],
        tokens: int,
        key: str,
    ) -> None:
        """离该压的线还差一截时，就在后台先把摘要写好（提前量）。

        对齐 OpenCode 的 background compaction：离阈值还有一段，
        就在后台写摘要；会话不中断，到点把写好的换上。

        三条纪律（写在这儿，免得以后改回去）：
        - **不挡会话**：后台线程写，主线程不等它；
        - **对得上才用**：指纹对不上就当没预写过，照常写一次新的；
        - **不重复花**：同一条会话同时只预写一次（预写模块自己管）。
        """
        ratio = compact_prewarm_ratio()
        if ratio <= 0:
            return
        window_info = modelcall.window_status(key, tokens, 0, profile)
        start_point = comp.compression_start_point(
            profile,
            window=int(window_info.get("window", 0) or 0),
            reserve=int(window_info.get("reserve", 0) or 0),
        )
        if start_point <= 0 or tokens < int(start_point * ratio):
            return
        previous_mask = int(state.get("mask_before", 0) or 0)
        try:
            cut = comp.plan_cut_preferred(
                messages,
                level="L3",
                profile=profile,
                keep_tokens=compact_keep_tokens(),
            )
        except Exception as exc:  # noqa: BLE001 算不出切点就不预写，不挡路
            trace.write("prewarm_skip", error=f"{type(exc).__name__}: {exc}")
            return
        if cut <= previous_mask:
            return
        segment = list(messages[previous_mask:cut])
        started = prewarm.maybe(
            thread_id,
            mask_before=previous_mask,
            cut=cut,
            fingerprint_value=prewarm.fingerprint(messages, previous_mask, cut),
            summary_fn=lambda: _model_summary(segment),
            trace=trace,
        )
        if started:
            trace.write("prewarm_started", cut=int(cut), mask_before=previous_mask)

    def agent_node(state: AgentState) -> dict[str, Any]:
        messages = state.get("messages", [])
        subtask_updates = subagent_registry.updates(thread_id, messages)
        promote_patch = _promote_constraints(state)
        # 工具轮次按轮算：主人刚下了一条新指令 → 本轮额度清零，
        # 这样一条指令就能自己连着做下去，不用每做一步等人推一下。
        # 老状态里没有这个字段时，按已经用掉的总数接着算（保守，不白送额度）。
        if _starts_new_turn(messages):
            turn_rounds = 0
            turn_total = 0
            auto_continues = 0
            segments = 0
            continuation = ""
            # 主人刚开口：这一轮从现在起算（契约 v30 第 30.6 节）。
            turn_started_at = time.time()
        else:
            turn_rounds = int(state.get("turn_rounds", 0) or 0)
            turn_total = int(state.get("turn_total_rounds", 0) or 0)
            auto_continues = int(state.get("auto_continues", 0) or 0)
            segments = int(state.get("segments", 0) or 0)
            continuation = str(state.get("continuation", "") or "")
            if "turn_rounds" not in state:
                turn_rounds = int(state.get("tool_rounds", 0) or 0)
            turn_started_at = float(state.get("turn_started_at", 0.0) or 0.0)
        turn_patch = {
            "turn_rounds": turn_rounds,
            "turn_total_rounds": turn_total,
            "auto_continues": auto_continues,
            "segments": segments,
            "continuation": continuation,
            "turn_started_at": turn_started_at,
        }
        # 委派口径（所有者 2026-12-17 裁决一，当晚改写）：**要不要派由 Agent 自己按触发条件判断**。
        # 用户明说"不要派／要派"就照用户说的办——这条优先于默认口径。
        # 口径记进状态：续跑、压缩之后都还按它来。
        goal_text = str(state.get("task", "") or "")
        mode = str(state.get("delegation_mode") or "") or delegation_policy.detect(goal_text)
        register_delegation_policy(thread_id, mode)
        # 同一份口径也放进**当前上下文**：工具层直接读，不必认 thread 作用域。
        runtime_ctx.set_current_delegation_policy(mode)
        # 口径只在**这一轮真能派**的时候才说：没给委派工具的场合（只读联网的对话轮、
        # Plan 模式、收尾那一轮）说"去派子 Agent"是空话。
        can_delegate = "delegate_task" in tools_by_name
        delegation_note = delegation_policy.note(mode) if can_delegate else ""
        turn_patch["delegation_mode"] = mode
        # 人点名指定过的路径（裁决三）：文件不存在时，是人点名的就交给人决定，
        # 是执行中自己挑的就产品自己修。
        human_paths = file_origin.extract_paths(goal_text)
        register_human_paths(thread_id, human_paths)
        runtime_ctx.set_current_human_paths(human_paths)
        payload, report = build_payload(
            add_messages(messages, subtask_updates) if subtask_updates else messages,
            digest=state.get("digest", ""),
            profile=profile,
            mask_before=state.get("mask_before"),
            tools_tokens=tools_tokens,
            # 目标带上：不知道目标，模型就容易用一句"阶段性结论"把事收尾。
            goal=str(state.get("task", "") or ""),
            continuation=continuation,
            # 额度实况带上：模型看不见计数器，只会凭感觉猜"我是不是没额度了"，
            # 猜错了就提前收工。把真实数字给它，它才知道还能不能接着做。
            budget_note=_budget_note(turn_rounds, turn_total, total_round_cap()),
            include_task_ledger=constraint_scope == "tenant",
            # 对话轮：口径不同（不套任务完成口径、不主动汇报账本）。
            conversation=conversation,
            # Plan 模式：只出方案，不动手。
            plan_mode=plan_mode,
            # 委派口径（所有者 2026-12-17 裁决一，当晚改写）：**要不要派由 Agent 自己按触发条件判断**；
            # 用户明说不要派／要派，就照用户说的办。
            delegation_note=delegation_note,
        )
        key = force_model or route(report.total_tokens, history_depth=len(messages))
        # 超窗先压一次再发（对齐 OpenCode）。
        # 早先的规矩是"装不下就一个请求都不发"——宁可不说，也不说一半。
        # 现在改成：先压一次（压到最狠的一级），压完重建载荷再发；
        # 压完还装不下，才照旧不发（绝不把装不下的请求发出去被上游拒）。
        window_info = modelcall.window_status(key, int(report.total_tokens), 0, profile)
        if (
            not window_info.get("fits", True)
            and int(state.get("window_retry", 0) or 0) == 0
        ):
            trace.write(
                "window_over",
                model=key,
                estimated=int(report.total_tokens),
                over=int(window_info.get("over", 0) or 0),
                window=int(window_info.get("window", 0) or 0),
            )
            return {
                "messages": list(subtask_updates),
                "route_compress": True,
                "compress_forced": True,
                "window_retry": 1,
                "payload_report": report.as_dict(),
                **turn_patch,
                **promote_patch,
            }
        # 提前量：离该压的线还差一截时，就在后台先把摘要写好（不等压的那一刻才写）。
        # 白花一次模型调用是所有者明确接受的代价——但不许报错、不许挡路。
        _maybe_prewarm(state, messages, int(report.total_tokens), key)
        try:
            guard_price_tier(key, report.total_tokens)
        except ValueError as exc:
            trace.write("route_blocked", model=key, error=str(exc))
            return {
                "messages": [
                    *subtask_updates,
                    AIMessage(content=f"[系统] {exc}。已停止本次调用，请先压缩或拆分任务。")
                ],
                "done": True,
                "model_stopped": True,
                "stop_reason": "route_blocked",
                "stop_note": str(exc),
                "payload_report": report.as_dict(),
                **turn_patch,
                **promote_patch,
            }

        model = model_for(key, with_tools=tools_enabled)
        # 所有模型调用都走这一个入口：停止信号 → 上下文窗口 → 限流 → 任务预算
        # → 真的调用 → 记账。闸门在入口这一层，图自己不再各查各的。
        model_started_at = time.time()
        outcome = modelcall.call_model(
            key=key,
            budget_task_id=budget_task_id,
            preflight=model_preflight,
            model=model,
            payload=payload,
            thread_id=thread_id,
            trace=trace,
            node=obs.NODE_AGENT,
            estimated_tokens=int(report.total_tokens),
            over_hard=bool(report.over_hard),
            profile=profile,
            report=report.as_dict(),
            calibrate_extra=raw_tools_tokens,
        )
        if not outcome.ok:
            stopped = _stop_patch(
                state,
                outcome,
                trace=trace,
                payload_report=report.as_dict(),
                extra={**turn_patch, **promote_patch},
            )
            stopped["messages"] = [*subtask_updates, *stopped.get("messages", [])]
            return stopped

        ai = outcome.message
        # 记账：这一次模型调用花了多少 token、多少钱
        patch = modelcall.record_node_usage(
            key, obs.NODE_AGENT, outcome.usage, int(report.total_tokens)
        )
        # 模型说「要人来拍板」（【待批】）：这一轮就在这儿等主人。
        # 记进状态，服务层据此报「等待你处理」，页面据此提示主人回话。
        waiting = _needs_human(_ai_text(ai))
        # 这条回复"等了很久"是真的吗：这一轮从主人开口到现在过了多久
        # （模型想了多久、工具跑了多久，都算在里面——主人等的就是这一段）。
        _stamp_reply(
            ai,
            elapsed_seconds=(time.time() - turn_started_at) if turn_started_at else 0.0,
            model_key=key,
            think_seconds=time.time() - model_started_at,
        )
        return {
            "messages": [*subtask_updates, ai],
            "step": int(state.get("step", 0)) + 1,
            "payload_report": report.as_dict(),
            # 调用成功一次，失败计数清零
            "model_errors": 0,
            # 接口恢复了这个事实要记下来：续跑时不该再当成"接口还挂着"
            "model_stopped": False,
            "awaiting_user": waiting,
            "awaiting_note": _ai_text(ai)[:300] if waiting else "",
            "node_usage": obs.merge_nodes(state.get("node_usage"), obs.NODE_AGENT, patch),
            # 仅表示执行器结束；不构成交付物验证通过的证据。
            "done": not getattr(ai, "tool_calls", None),
            # 这一轮真跑成了 → 上一轮留下的「为什么停了」不再算数（否则
            # 对外会报上一轮的错误，主人会以为这一轮又挂了）。
            **_cleared_stop(state),
            **turn_patch,
            **promote_patch,
        }

    def after_agent(state: AgentState) -> str:
        if state.get("route_compress"):
            # 超窗重试：先去压一次（压到最狠的一级），压完回模型节点重建载荷再发。
            trace.write("route_compress")
            return "compress"
        if not tools_enabled:
            # 纯聊天模式：不挂工具，模型这一轮给什么就是什么
            return END
        ai = _last_ai(state.get("messages", []))
        if ai is not None and getattr(ai, "tool_calls", None):
            return "tools"
        # 模型接口这一轮就报错了：不要再调模型（自检那一次也不能调）。
        # 主人回一句话就能从断点接着做。
        if state.get("model_stopped"):
            return END
        # 模型说"要人来拍板"（【待批】）→ 这一轮就此停下，把话交给人。
        # 不能自己接着转：转下去也是白转——缺的是人的决定。
        if _needs_human(_ai_text(ai)):
            trace.write("needs_human")
            return END
        # 模型给了一段话、没有工具调用 = 它以为自己做完了。
        # 目标明确时不能就这么收工：先自检一下"到底做完没有"，
        # 没做完就自己接着跑（不用人推）。
        if _asks_continue(ai):
            return "continue"
        if conversation:
            # 对话轮：交付物就是这段答复本身。
            # 任务那套"目标达成没有"的自检不套在对话上——对方问的是一句话，
            # 不是派下来的活，自检只会把一句寒暄逼成一份带验收数字的作业。
            return END
        if int(state.get("turn_total_rounds", 0) or 0) > 0 and _auto_continue_allowed(state):
            return "verify"
        return END

    def _auto_continue_allowed(state: AgentState) -> bool:
        """还允许自动续跑吗（续跑次数与工具总量都没到线）。

        上限不设限（`None`）时，这两道路闸门都不生效——由模型自己收尾。
        """
        cap = auto_continue_cap()
        if cap is not None and int(state.get("auto_continues", 0) or 0) >= cap:
            return False
        total_cap = total_round_cap()
        if total_cap is not None and int(state.get("turn_total_rounds", 0) or 0) >= total_cap:
            return False
        return True

    def _approval_items(items) -> list[approvals_mod.ApprovalItem]:
        """把"需要审批"的调用翻译成给人看的条目。"""
        out: list[approvals_mod.ApprovalItem] = []
        for item in items:
            out.append(
                approvals_mod.ApprovalItem(
                    call_id=item.call_id,
                    tool=item.name,
                    args=item.args,
                    summary=sandbox.describe(item.name, item.args),
                    reason=item.decision.reason,
                    grant=item.decision.grant,
                )
            )
        return out

    def _standing_categories() -> dict[str, str]:
        """主人已经记住「以后不问」的类别（契约 v32 第 32.1 条）。"""
        from .workbench import approval_habits

        return approval_habits.standing_categories()

    def _resolve_decisions(approval_id: str, answer: Any) -> dict[str, str]:
        """恢复后确定每个调用的结论。

        以待批清单里记录的人工结论为准（`ap approve` 写进去的），
        恢复时带回来的答复只作为补充，并同步落盘留痕。
        """
        record = approvals_mod.find(approval_id)
        decisions: dict[str, str] = {}
        if record:
            for item in record.items:
                if item.decision:
                    decisions[item.call_id] = item.decision
        if isinstance(answer, dict):
            extra = answer.get("decisions")
            if isinstance(extra, dict):
                for call_id, value in extra.items():
                    if value in (approvals_mod.APPROVE, approvals_mod.REJECT):
                        decisions[str(call_id)] = value
        return decisions

    def tools_node(state: AgentState) -> dict[str, Any]:
        """工具节点：先过沙箱，再动手。

        - 放行的：直接执行；
        - 要审批的：**先挂起等人答**，人没答之前工具一次都没跑过；
        - 拒绝的：照旧回一条结果，让模型知道这件事没做成、为什么。
        """
        ai = _last_ai(state.get("messages", []))
        calls = list(getattr(ai, "tool_calls", []) or [])
        if not calls:
            return {
                "tool_rounds": int(state.get("tool_rounds", 0) or 0) + 1,
                "turn_rounds": int(state.get("turn_rounds", 0) or 0) + 1,
                "turn_total_rounds": int(state.get("turn_total_rounds", 0) or 0) + 1,
            }

        plan = gate_plan(calls, grants=get_grants(thread_id), scope=scenario or None)
        decisions: dict[str, str] = {}
        # 主人给某一类点了「允许，并记住这个习惯」→ 这一类直接放行，不再弹审批
        # （契约 v32 第 32.1 条）。自动放行要看得见：结果里带一句说明。
        auto_approved: dict[str, str] = {}
        needs_human = list(plan.needs_approval)
        if needs_human and tool_runner is None:
            from .workbench import approval_options

            standing = _standing_categories()
            if standing:
                keep: list[Any] = []
                for item in needs_human:
                    category = approval_options.category_of(item.name)
                    if category in standing:
                        auto_approved[item.call_id] = category
                        decisions[item.call_id] = approvals_mod.APPROVE
                    else:
                        keep.append(item)
                needs_human = keep
                if auto_approved:
                    trace.write(
                        "tool_auto_approved",
                        categories=sorted(set(auto_approved.values())),
                        calls=sorted(auto_approved),
                    )
        if needs_human and tool_runner is None:
            items = _approval_items(needs_human)
            request = approvals_mod.create(thread_id, items)
            trace.write(
                "tool_approval_request",
                approval_id=request.id,
                items=[i.summary for i in items],
            )
            # 挂起：工具还没跑过。等人给答复，再从这一行继续。
            answer = interrupt(
                {
                    "type": "tool_approval",
                    "approval_id": request.id,
                    "thread_id": thread_id,
                    "requests": [
                        {
                            "call_id": i.call_id,
                            "tool": i.tool,
                            "summary": i.summary,
                            "reason": i.reason,
                        }
                        for i in items
                    ],
                }
            )
            decisions = {**auto_approved, **_resolve_decisions(request.id, answer)}
            trace.write(
                "tool_approval_decision",
                approval_id=request.id,
                decisions=decisions,
            )
            # 这次授权用完就作废：同一动作下次再提出来，要重新批。
            approvals_mod.mark_consumed(request.id)

        by_call = {item.call_id: item for item in plan.allowed}
        by_call.update({item.call_id: item for item in plan.needs_approval})
        by_call.update({item.call_id: item for item in plan.denied})

        # 熔断：同一个工具已经连续失败太多次，就不再重复调它了——
        # 反复调同一个坏工具只是在烧钱和时间。先把原因告诉模型，
        # 让它换条路。
        failures = dict(state.get("tool_failures", {}) or {})
        threshold = tool_failure_threshold()
        # 「结果没变化」熔断（契约 v53 第五十三节）：同一个工具、同一组参数，
        # 返回内容**完全一样**连续 N 次 → 下一次直接拦下。
        # 失败熔断管的是"报错了"，这道管的是"没报错、也没变化"——
        # 2026-12-17 那一轮 51 次工具返回逐字相同，一次都没"失败"，旧熔断一次没拦。
        signatures = dict(state.get("tool_signatures", {}) or {})
        repeat_cap = repeat_result_threshold()

        messages: list[ToolMessage] = []
        # 委派先攒着，最后一起并发跑（位置、要跑的工具、是不是主人点过头的）。
        pending: list[tuple[int, Any, bool]] = []
        # 其余已放行的调用也先攒着：**只读的并行跑，会改东西的照旧串行**。
        executable: list[tuple[int, Any, bool, str]] = []
        for call in calls:
            call_id = str(call.get("id", ""))
            item = by_call.get(call_id)
            if item is None:
                messages.append(
                    ToolMessage(
                        content="工具调用无法识别，已跳过。",
                        tool_call_id=call_id,
                        name=str(call.get("name", "")),
                    )
                )
                continue
            # 主人叫停了：不再派发后续动作。已经发出的动作不追回（另行对账）。
            if cancel_mod.stop_requested(thread_id):
                messages.append(
                    ToolMessage(
                        content="[未执行] 已按主人的要求停止本次运行，本次调用没有发出。",
                        tool_call_id=call_id,
                        name=item.name,
                    )
                )
                continue
            if threshold is not None and threshold > 0 and obs.tool_is_tripped(failures, item.name, threshold):
                count = int(failures.get(item.name, 0) or 0)
                trace.write(
                    "tool_breaker",
                    tool=item.name,
                    failures=count,
                    threshold=threshold,
                )
                messages.append(
                    ToolMessage(
                        content=(
                            f"[未执行] {item.name}：该工具已连续失败 {count} 次，"
                            "已停止重复调用。请换一种做法，或先检查它依赖的环境。"
                        ),
                        tool_call_id=call_id,
                        name=item.name,
                    )
                )
                continue
            if item.decision.action == sandbox.DENY:
                messages.append(rejection_message(item))
                continue
            if item.decision.action == sandbox.APPROVE and tool_runner is None:
                verdict = decisions.get(call_id, "")
                if verdict != approvals_mod.APPROVE:
                    messages.append(
                        rejection_message(item, note="人工未批准")
                    )
                    continue
            if item.name == "delegate_task" and tool_runner is None:
                # 委派单独走：可以并行，权限只落在子任务里（见 _run_delegation）。
                pending.append((len(messages), item, item.decision.action == sandbox.APPROVE))
                messages.append(
                    ToolMessage(content="", tool_call_id=call_id, name=item.name)
                )
                continue
            # 「结果没变化」熔断：同一组参数已经返回过一模一样的内容 N 次。
            # 这一次的答案不会比上一次多任何东西——拦下来，把额度留给别的做法。
            signature = _tool_signature(item)
            seen = signatures.get(signature) or {}
            same_count = int(seen.get("count", 0) or 0)
            if repeat_cap is not None and repeat_cap > 0 and same_count >= repeat_cap:
                trace.write(
                    "tool_repeat_breaker",
                    tool=item.name,
                    repeats=same_count,
                    threshold=repeat_cap,
                )
                messages.append(
                    ToolMessage(
                        content=(
                            f"[未执行] {item.name}：这一组参数已经连续 {same_count} 次"
                            "返回**完全一样**的内容，再调一次也不会有新东西，已停止重复调用。"
                            "请换个做法（换关键词、换网址、换工具），"
                            "或者先把已经拿到的内容用起来。"
                        ),
                        tool_call_id=call_id,
                        name=item.name,
                    )
                )
                continue
            # 已放行、可以跑：先占位，跑完再把结果填回这个位置（保持原有顺序）。
            executable.append((len(messages), item, call_id in auto_approved, signature))
            messages.append(
                ToolMessage(content="", tool_call_id=call_id, name=item.name)
            )

        # 执行：**只读的并行，会改东西的串行**（OpenCode 的做法）。
        # 一次要查几个网址时，串行就是几倍的等待；写文件、记台账、跑命令
        # 照旧按原顺序一个个来，免得同一个文件被两个动作同时改。
        #
        # 顺序上有一处讲究：**子 Agent 先派出去（后台跑）**，父 Agent 同一轮里
        # 做的其它事与它**并行**——子任务跑得越久，父 Agent 越不该干等着。
        for index, item, approved in pending:
            messages[index] = _start_delegation(item, approved=approved)
        if executable:
            results = _run_tools([item for _, item, _, _ in executable])
            for (index, item, auto, signature), message in zip(executable, results):
                if auto:
                    # 自动放行要看得见（契约 v32 第 32.1 条第 6 款）。
                    from .workbench import approval_options

                    label = approval_options.category_label(auto_approved[item.call_id])
                    message = ToolMessage(
                        content=(
                            f"[已按你的习惯自动放行]（{label}这一类以后不再逐条问你）\n"
                            f"{message.content}"
                        ),
                        tool_call_id=message.tool_call_id,
                        name=message.name,
                        additional_kwargs=dict(getattr(message, "additional_kwargs", None) or {}),
                    )
                messages[index] = message
                failed = _tool_failed(message)
                failures = obs.bump_tool_failure(failures, item.name, failed)
                if failed:
                    trace.write("tool_failure", tool=item.name, content=message.content[:200])
                signatures = _remember_signature(signatures, signature, message.content)

        subtask_updates = subagent_registry.updates(thread_id, messages)
        if subtask_updates:
            messages = add_messages(messages, subtask_updates)
        # 记账：这一轮工具产出多少内容（下一轮模型要把它们全吃进去）
        patch = obs.node_patch(
            "",
            None,
            estimated=sum(estimate_tokens(m.content) for m in messages),
            extra={
                "tool_calls": len(calls),
                "failed": sum(1 for m in messages if isinstance(m, ToolMessage) and _tool_failed(m)),
            },
        )
        METER.record_node(obs.NODE_TOOLS, patch)

        stopped = cancel_mod.stop_requested(thread_id)
        return {
            "messages": messages,
            "tool_rounds": int(state.get("tool_rounds", 0) or 0) + 1,
            "turn_rounds": int(state.get("turn_rounds", 0) or 0) + 1,
            "turn_total_rounds": int(state.get("turn_total_rounds", 0) or 0) + 1,
            "tool_failures": failures,
            "tool_signatures": signatures,
            "node_usage": obs.merge_nodes(state.get("node_usage"), obs.NODE_TOOLS, patch),
            # 主人叫停：这一轮就此收场（已经发出的动作另行对账）。
            **(
                {"model_stopped": True, "stop_reason": "stopped_by_user"}
                if stopped
                else {}
            ),
        }

    def _run_tool(item) -> ToolMessage:
        """执行一个已放行的工具调用。

        **接异常交给 LangChain 的 `ToolErrorMiddleware`**（库件），
        措辞仍然是我们的（`tool_gate.tool_error_text`）：
        「工具执行失败：{类型}: {原文}」——一个字都没变。
        """
        from . import native_parts
        from .tool_gate import tool_error_text

        tool = tools_by_name.get(item.name)
        if tool is None:
            return ToolMessage(
                content=f"工具不存在：{item.name}",
                tool_call_id=item.call_id,
                name=item.name,
            )
        started_at = time.time()
        request = native_parts.tool_call_request(
            name=item.name,
            args=item.args,
            call_id=item.call_id,
            tool=tool,
        )

        def _handler(_request: Any) -> ToolMessage:
            if tool_runner is not None:
                return tool_runner(tool, item)
            return execute_one(tool, item)

        middleware = native_parts.tool_error_middleware(
            lambda exc, _request: tool_error_text(exc)
        )
        message = middleware.wrap_tool_call(request, _handler)
        return _stamp_tool_elapsed(message, time.time() - started_at)

    def _run_tools(items: list[Any]) -> list[ToolMessage]:
        """执行一批已放行的调用：**只读的并行，会改东西的串行**。

        为什么这么分：模型一轮里常常要查好几样东西（几个网址、几个文件），
        一个个跑就是几倍的等待（OpenCode 就是并行跑工具调用）。
        但写文件、记台账、报待办、跑命令这些会改东西的，并行会打架
        （同一个文件被两个动作同时改），所以照旧按原来的顺序一个个来。

        **只读那一段交给 LangChain 的 `ToolNode`**（库件自带并行与顺序保证），
        我们不再自己维护一套线程池；**主人看得见的行为照旧**：
        失败措辞、每个工具的耗时、结果顺序、工具返回非字符串时的转法，都没变。

        返回顺序与传入顺序一致——模型看到的工具结果顺序不变。
        """
        if len(items) <= 1:
            return [_run_tool(item) for item in items]
        results: list[ToolMessage | None] = [None] * len(items)
        read_only = [(i, item) for i, item in enumerate(items) if _is_readonly_tool(item.name)]
        others = [(i, item) for i, item in enumerate(items) if not _is_readonly_tool(item.name)]
        if read_only:
            parallel_results = _run_readonly_parallel([item for _, item in read_only])
            for (index, _item), message in zip(read_only, parallel_results):
                results[index] = message
        for index, item in others:
            results[index] = _run_tool(item)
        return [
            message
            if message is not None
            else ToolMessage(content="工具没有返回结果。", tool_call_id="", name="")
            for message in results
        ]

    def _tool_content(item) -> str:
        """执行一个调用，返回**给模型看的正文**。

        异常照旧往上抛（由中间件接住并转成失败提示）——
        这里只负责"跑"和"把结果变成一段文字"。
        """
        tool = tools_by_name.get(item.name)
        if tool is None:
            return f"工具不存在：{item.name}"
        if tool_runner is not None:
            message = tool_runner(tool, item)
        else:
            message = execute_one(tool, item)
        content = getattr(message, "content", message)
        return content if isinstance(content, str) else str(content)

    def _run_readonly_parallel(items: list[Any]) -> list[ToolMessage]:
        """只读工具并行执行（**用 LangChain 的 `ToolNode`**）。

        怎么接的：给每个调用配一个**只认一个字符串参数**的内部小工具
        （参数就是这次调用的 id），把真正要跑的东西藏在闭包里——
        这样库只管"并行地跑、按顺序回"，**我们的执行逻辑一点没改**。

        照旧的东西：失败措辞（「工具执行失败：{类型}: {原文}」）、
        每个工具跑了多久（盖在结果上）、返回顺序（与调用顺序一致）、
        工具返回的不是字符串时（按从前那样转成字符串给模型看）。
        """
        from langchain_core.tools import StructuredTool
        from langgraph.prebuilt import ToolNode
        from langgraph.runtime import Runtime

        from .tool_gate import tool_error_text

        registry: dict[str, Any] = {item.call_id: item for item in items}
        elapsed: dict[str, float] = {}

        def _adapter(payload: str) -> str:
            """内部小工具：参数就是这次调用的 id。"""
            item = registry[payload]
            started_at = time.time()
            try:
                return _tool_content(item)
            finally:
                elapsed[item.call_id] = time.time() - started_at

        adapters = []
        calls = []
        for index, item in enumerate(items):
            adapter_name = f"__apcore_readonly_{index}"
            adapters.append(
                StructuredTool.from_function(
                    _adapter,
                    name=adapter_name,
                    description="内部并行执行用的占位工具（主人看不见）。",
                )
            )
            calls.append(
                {
                    "name": adapter_name,
                    "args": {"payload": item.call_id},
                    "id": item.call_id,
                    "type": "tool_call",
                }
            )

        node = ToolNode(
            tools=adapters,
            handle_tool_errors=lambda exc: tool_error_text(exc),
        )
        runtime = Runtime(context=None, store=None, stream_writer=None, previous=None)
        ai = AIMessage(content="", tool_calls=calls)
        try:
            output = node.invoke({"messages": [ai]}, runtime=runtime)
        except Exception as exc:  # noqa: BLE001  库件不好用就照旧一个个跑
            trace.write("tool_parallel_fallback", error=f"{type(exc).__name__}: {exc}")
            return [_run_tool(item) for item in items]
        produced = output.get("messages", []) if isinstance(output, dict) else list(output)
        by_call_id = {
            getattr(message, "tool_call_id", ""): message for message in produced
        }
        out: list[ToolMessage] = []
        for item in items:
            message = by_call_id.get(item.call_id)
            if message is None:
                out.append(_run_tool(item))
                continue
            content = getattr(message, "content", "")
            out.append(
                _stamp_tool_elapsed(
                    ToolMessage(
                        content=content if isinstance(content, str) else str(content),
                        tool_call_id=item.call_id,
                        name=item.name,
                    ),
                    elapsed.get(item.call_id, 0.0),
                )
            )
        return out

    def _start_delegation(item, *, approved: bool) -> ToolMessage:
        from .subagents.delegate import build_request, delegate_to_text, child_thread

        request = build_request({**item.args, "sub_id": item.call_id})
        workspace = runtime_ctx.get_workspace(thread_id) or ""
        scenario = runtime_ctx.get_scenario(thread_id) or ""
        factory = runtime_ctx.get_model_factory(thread_id)
        return subagent_registry.submit(
            thread_id, child_thread(thread_id, request), item.call_id, request,
            # 登记表把"追加指令"的信箱递进来（契约 v55 第五十四节第 4 款）：
            # 父 Agent 在子任务正在跑的时候补的指令，子 Agent 下一轮就能看到。
            lambda inbox: delegate_to_text(
                request, parent_thread=thread_id, write_approved=approved,
                workspace=workspace, scenario=scenario, budget_task=budget_task_id,
                model_factory=factory, inbox=inbox,
            ),
        )

    def after_tools(state: AgentState) -> str:
        """这一段还能不能接着做。

        三道口径，从硬到软：
        - **一条指令的总量到线**（`max_tool_rounds_per_turn`）→ **撤掉工具，只准说话**；
        - **一段的额度到线**（`max_tool_iterations`）→ 不收尾，自动开下一段接着做；
        - 都没到线 → 继续这一段。

        段上限不按整段对话累计：累计的口径会让第一轮用完额度后，
        后面每一轮都只剩一次机会，表现出来就是"每做一步都得人推一下"。

        **上限不设限时**（默认口径）：这两道都不到线，一直做到模型自己收手。

        总量到线走的是 `speak`（撤工具、只准说话），不是 `finalize`——
        对齐 OpenCode 的"最后一步撤掉工具、让模型只能用文字收尾"：
        收尾那一轮不绑工具，也不套"阶段性结论"的模板。
        """
        total_cap = total_round_cap()
        total = int(state.get("turn_total_rounds", 0) or 0)
        if cancel_mod.stop_requested(thread_id):
            # 主人叫停：不再开下一段，也不再调模型。
            trace.write("stopped_by_user", at="after_tools")
            return END
        if total_cap is not None and total >= total_cap:
            trace.write("turn_cap", rounds=total, cap=total_cap)
            return "speak"
        cap = tool_cap()
        rounds = int(state.get("turn_rounds", 0) or 0)
        if cap is not None and rounds >= cap:
            trace.write("segment_cap", rounds=rounds, cap=cap)
            return "segment"
        return "compress"

    def segment_node(state: AgentState) -> dict[str, Any]:
        """一段额度用完了：开下一段，接着做（不收尾、不等人）。

        开下一段**不算**"自动续跑"额度：段的条数本来就由一条指令的总量闸门
        兜着（总量 100、一段 30，最多开 4 段）。把两者分开算，长任务才不会
        因为开段太多而提前收工。
        """
        trace.write(
            "auto_continue",
            reason="segment_cap",
            continues=int(state.get("auto_continues", 0) or 0),
            segments=int(state.get("segments", 0) or 0) + 1,
            total=int(state.get("turn_total_rounds", 0) or 0),
        )
        return {
            "turn_rounds": 0,
            "segments": int(state.get("segments", 0) or 0) + 1,
            "continuation": SEGMENT_NOTE,
            "done": False,
        }

    def continue_node(state: AgentState) -> dict[str, Any]:
        """模型说"还没做完"：自己接着做（不等人推）。"""
        continues = int(state.get("auto_continues", 0) or 0) + 1
        trace.write(
            "auto_continue",
            reason="model_asks",
            continues=continues,
            total=int(state.get("turn_total_rounds", 0) or 0),
        )
        return {
            "turn_rounds": 0,
            "segments": int(state.get("segments", 0) or 0) + 1,
            "auto_continues": continues,
            "continuation": CONTINUE_NOTE,
            "done": False,
        }

    def verify_node(state: AgentState) -> dict[str, Any]:
        """目标自检：模型说做完了，到底做完没有？

        问一次模型（不绑工具）：目标达成 → 这一轮就此收尾；
        还没做完、且自己能接着做 → 交给 continue 节点，自己接着做；
        缺的是人的决定（【待批】）→ 这一轮停下，把话交给人。

        **两条不许越过的线**（都踩过坑才写下来的）：
        - 自检自己没跑通（接口挂了）→ 不许当成「做完了」，只能报「结果待核实」；
        - 自检的结论格式认不出来 → 保留「未确认」，不许默认当成达成。
        """
        goal = str(state.get("task", "") or "")
        ai = _last_ai(state.get("messages", []))
        answer = _ai_text(ai)
        key = force_model or route(
            estimate_messages(state.get("messages", [])),
            history_depth=len(state.get("messages", [])),
        )
        model = model_for(key, with_tools=False)
        prompt = VERIFY_PROMPT.format(goal=goal[:2000], answer=answer[:4000])
        # 自检同样走统一入口：预算到线、额度到线、主人叫停，一个请求都不发。
        outcome = modelcall.call_model(
            key=key,
            budget_task_id=budget_task_id,
            preflight=model_preflight,
            model=model,
            payload=[
                SystemMessage(content="你是目标自检员，只按要求回答，不要展开。"),
                HumanMessage(content=prompt),
            ],
            thread_id=thread_id,
            trace=trace,
            node=obs.NODE_AGENT,
            estimated_tokens=int(estimate_messages(state.get("messages", []))),
            profile=profile,
        )
        if not outcome.ok:
            # 自检没跑通 ≠ 做完了。这一轮只能报「结果待核实」。
            detail = outcome.detail or outcome.error
            trace.write("verify_error", kind=outcome.kind, error=detail)
            reason = _STOP_REASON_BY_KIND.get(outcome.kind, "verify_failed")
            if reason == "model_error":
                reason = "verify_failed"
            return {
                "verify_note": f"自检没跑通（{detail}），未确认是否达成",
                # 自检没过 → 不许标成完成（模型说「做完了」只是判断输入）。
                "done": False,
                "model_stopped": True,
                "stop_reason": reason,
                "unverified": True,
            }
        content = _ai_text(outcome.message)
        if _needs_human(content):
            # 自检说"还差人的决定"：停下问人，不自己转。
            trace.write("verify", verdict="needs_human", note=content[:200])
            return {
                "verify_note": content[:200],
                "done": False,
                "awaiting_user": True,
                "awaiting_note": content[:300],
                "unverified": True,
            }
        wants = _verify_says_continue(content)
        if not wants and not _verify_says_done(content):
            # 结论格式认不出来：保留「未确认」，不许默认当成达成。
            trace.write("verify", verdict="unclear", note=content[:200])
            return {
                "verify_note": content[:200] or "自检没给出可判读的结论",
                "done": False,
                "stop_reason": "verify_unclear",
                "unverified": True,
            }
        trace.write("verify", verdict="continue" if wants else "done", note=content[:200])
        # 文本自检可建议继续，但不能授予实际产物的验证通过状态。
        return {"verify_note": content[:200], "done": not wants, "unverified": True}

    def after_continue(state: AgentState) -> str:
        """自动续跑的次数到线就收尾（别让机器自己转个不停）。

        口径：一条指令内最多自动续跑 `max_auto_continues` 次。
        开下一段（额度用完）不占这个额度——段的条数由一条指令的总量闸门兜着。

        **上限不设限时**（默认口径）：这一道不到线，续跑到模型自己说做完为止。
        """
        cap = auto_continue_cap()
        if cap is not None and int(state.get("auto_continues", 0) or 0) > cap:
            trace.write("auto_continue_cap", continues=state.get("auto_continues"))
            return "finalize"
        return "compress"

    def after_verify(state: AgentState) -> str:
        """自检说还没做完 → 自己接着做；说做完了 → 这一轮收工。"""
        if _verify_says_continue(str(state.get("verify_note", "") or "")):
            return "continue"
        return END

    def finalize_node(state: AgentState) -> dict[str, Any]:
        payload, report = build_payload(
            state.get("messages", []),
            digest=state.get("digest", ""),
            profile=profile,
            mask_before=state.get("mask_before"),
            tools_tokens=0,  # 收尾这一轮不绑工具，没有签名成本
            # 目标带上：阶段性结论要对着主人的目标说，
            # 不然就变成一堆跟目标无关的流水账。
            goal=str(state.get("task", "") or ""),
            include_task_ledger=constraint_scope == "tenant",
            conversation=conversation,
            plan_mode=plan_mode,
            # 收尾这一轮不绑工具、也不能派子 Agent：不谈委派口径。
            delegation_note="",
        )
        key = force_model or route(
            report.total_tokens, history_depth=len(state.get("messages", []))
        )
        if conversation:
            # 对话轮到线：这是聊天，不是派下来的活。
            # 收尾的话术不能是"阶段性结论／已完成什么／未完成什么"——
            # 那是任务口径；聊天到线就如实说"我查到这儿、这条没查到"，
            # 然后让主人决定要不要接着查。
            final_hint = (
                f"这一条消息的工具调用次数已经到上限"
                f"{_cap_used_text(state, total_round_cap())}。"
                "请直接回答对方这一句：把已经查到的事实讲清楚，"
                "查不到的部分就如实说查不到（不要编、不要反复重试），"
                "一句话说明对方可以怎么做，然后停下。不要再调用工具。"
            )
        else:
            final_hint = (
                f"这一条指令的工具调用总量已经到线"
                f"{_cap_used_text(state, total_round_cap())}。"
                "请基于现有信息给出阶段性结论："
                "已完成什么、证据指针在哪、未完成什么、下一步做什么。不要再调用工具。"
                "并说明主人怎样一句话就能让你接着做（主人回一句话即可，本轮额度会重新计算）。"
            )
        final_payload = list(payload) + [HumanMessage(content=final_hint)]
        model = model_for(key, with_tools=False)
        # 收尾也走统一入口：预算到线之后**不再调用**（闸门在入口这一层）。
        finalize_started_at = time.time()
        outcome = modelcall.call_model(
            key=key,
            budget_task_id=budget_task_id,
            preflight=model_preflight,
            model=model,
            payload=final_payload,
            thread_id=thread_id,
            trace=trace,
            node=obs.NODE_FINALIZE,
            estimated_tokens=int(report.total_tokens),
            over_hard=bool(report.over_hard),
            profile=profile,
            report=report.as_dict(),
        )
        if not outcome.ok:
            detail = outcome.detail or outcome.error
            if outcome.stopped:
                text = (
                    f"[系统] {detail}"
                    "本轮到此为止，已完成的进展都还在。"
                )
                patch_out: dict[str, Any] = {
                    "messages": [AIMessage(content=text)],
                    "model_stopped": True,
                    "stop_reason": _STOP_REASON_BY_KIND.get(outcome.kind, "model_error"),
                    "payload_report": report.as_dict(),
                }
            else:
                # 收尾这一步失败不该把整轮跑崩：跑了一百步的成果得留住，
                # 主人回一句话就能从断点接着做。
                text = (
                    f"[系统] 收尾时模型接口报错：{detail}。"
                    "本轮到此为止，已完成的进展都还在，"
                    "主人回一句话即可从断点接着做。"
                )
                patch_out = {
                    "messages": [AIMessage(content=text)],
                    "model_stopped": True,
                    "stop_reason": "finalize_error",
                    "payload_report": report.as_dict(),
                }
            return patch_out
        ai = outcome.message
        trace.write("finalize", model=key, tokens=report.total_tokens)
        # 收尾保底：模型这一轮要是**什么都没说**（空回复），
        # 不能就这么把一轮交出去——主人看到的是一片空白。
        # 这时按事实给一句人话：这一轮做了多少次工具调用、还差什么、
        # 主人回一句话就能接着做。
        if not _ai_text(ai).strip():
            rounds = int(state.get("turn_total_rounds", 0) or 0)
            ai = AIMessage(
                content=(
                    f"[系统] 这一轮已经到线（工具调用 {rounds} 次），但收尾时没有产出文字结论。\n"
                    "已完成的动作与产物都还在；还没做完的部分需要主人回一句话才能接着做。"
                )
            )
            trace.write("finalize_empty", rounds=rounds)
        # 记账：收尾这一轮同样算钱
        patch = modelcall.record_node_usage(
            key, obs.NODE_FINALIZE, outcome.usage, int(report.total_tokens)
        )
        # 收尾这段也是主人等的一部分：用时照样标上（契约 v30 第 30.6 节）。
        turn_started_at = float(state.get("turn_started_at", 0.0) or 0.0)
        _stamp_reply(
            ai,
            elapsed_seconds=(time.time() - turn_started_at) if turn_started_at else 0.0,
            model_key=key,
            think_seconds=time.time() - finalize_started_at,
        )
        return {
            "messages": [ai],
            "done": True,
            "stop_reason": "execution_limit",
            "unverified": True,
            "node_usage": obs.merge_nodes(state.get("node_usage"), obs.NODE_FINALIZE, patch),
        }

    def speak_node(state: AgentState) -> dict[str, Any]:
        """工具用完了：撤掉工具，让模型用文字把这一段讲清楚（对齐 OpenCode）。

        与 `finalize` 有两处不同：
        - **不绑工具**：这一轮只有嘴没有手——撤了就是撤了，
          模型再想调工具也没得调；
        - **不套模板**：不说"已完成什么／未完成什么／下一步做什么"那套
          阶段性结论模板，让模型按自己的话把现在的情况讲清楚——
          它是刚做完这些事的人，比我们编的模板准。

        失败不挡路：收尾这一步报错不该把整轮跑崩——
        已经做出来的进展都还在，主人回一句话就能从断点接着做。
        """
        payload, report = build_payload(
            state.get("messages", []),
            digest=state.get("digest", ""),
            profile=profile,
            mask_before=state.get("mask_before"),
            tools_tokens=0,  # 这一轮不绑工具，没有签名成本
            goal=str(state.get("task", "") or ""),
            include_task_ledger=constraint_scope == "tenant",
            conversation=conversation,
            plan_mode=plan_mode,
            # 收尾这一轮不能派子 Agent：不谈委派口径。
            delegation_note="",
        )
        key = force_model or route(
            report.total_tokens, history_depth=len(state.get("messages", []))
        )
        if conversation:
            speak_hint = (
                f"这一条消息的工具调用次数已经到上限"
                f"{_cap_used_text(state, total_round_cap())}。"
                "工具已经收起来了，这一轮只能说话。"
                "请直接回答对方这一句：把已经查到的事实讲清楚，"
                "查不到的部分就如实说查不到（不要编、不要反复重试），"
                "一句话说明对方可以怎么做，然后停下。"
            )
        else:
            speak_hint = (
                f"这一条指令的工具调用总量已经到线"
                f"{_cap_used_text(state, total_round_cap())}。"
                "工具已经收起来了，这一轮只能说话，不能再调用任何工具。"
                "请按你自己的话把现在的情况讲清楚："
                "进展到哪一步、已经拿到什么结果、还差什么、卡在哪里"
                "（有就直说，没有就跳过），"
                "以及主人回一句话就能让你从哪儿接着做。"
            )
        final_payload = list(payload) + [HumanMessage(content=speak_hint)]
        model = model_for(key, with_tools=False)
        speak_started_at = time.time()
        outcome = modelcall.call_model(
            key=key,
            budget_task_id=budget_task_id,
            preflight=model_preflight,
            model=model,
            payload=final_payload,
            thread_id=thread_id,
            trace=trace,
            node=obs.NODE_FINALIZE,
            estimated_tokens=int(report.total_tokens),
            over_hard=bool(report.over_hard),
            profile=profile,
            report=report.as_dict(),
        )
        if not outcome.ok:
            detail = outcome.detail or outcome.error
            text = (
                f"[系统] 收尾时模型接口报错：{detail}。"
                "本轮到此为止，已完成的进展都还在，"
                "主人回一句话即可从断点接着做。"
            )
            trace.write("speak_failed", kind=outcome.kind)
            return {
                "messages": [AIMessage(content=text)],
                "model_stopped": True,
                "stop_reason": "finalize_error",
                "unverified": True,
                "tools_withdrawn": True,
                "payload_report": report.as_dict(),
            }
        ai = outcome.message
        trace.write("speak", model=key, tokens=report.total_tokens)
        if not _ai_text(ai).strip():
            rounds = int(state.get("turn_total_rounds", 0) or 0)
            ai = AIMessage(
                content=(
                    f"[系统] 这一轮已经到线（工具调用 {rounds} 次），但收尾时没有产出文字。\n"
                    "已完成的动作与产物都还在；还没做完的部分需要主人回一句话才能接着做。"
                )
            )
            trace.write("speak_empty", rounds=rounds)
        patch = modelcall.record_node_usage(
            key, obs.NODE_FINALIZE, outcome.usage, int(report.total_tokens)
        )
        turn_started_at = float(state.get("turn_started_at", 0.0) or 0.0)
        _stamp_reply(
            ai,
            elapsed_seconds=(time.time() - turn_started_at) if turn_started_at else 0.0,
            model_key=key,
            think_seconds=time.time() - speak_started_at,
        )
        return {
            "messages": [ai],
            "done": True,
            "stop_reason": "execution_limit",
            "unverified": True,
            "tools_withdrawn": True,
            "node_usage": obs.merge_nodes(state.get("node_usage"), obs.NODE_FINALIZE, patch),
        }

    return {
        "compress": compress_node,
        "agent": agent_node,
        "tools": tools_node,
        "finalize": finalize_node,
        "speak": speak_node,
        "verify": verify_node,
        "continue": continue_node,
        "segment": segment_node,
        "after_agent": after_agent,
        "after_tools": after_tools,
        "after_continue": after_continue,
        "after_verify": after_verify,
    }


def build_graph(
    thread_id: str = "default",
    profile: str | None = None,
    model_factory=None,
    checkpointer=None,
    force_model: str | None = None,
    tools_enabled: bool = True,
    extra_tools: Sequence[Any] | None = None,
    scenario: str = "",
    workspace: str = "",
    tools_override: Sequence[Any] | None = None,
    tool_set: str = "",
    tool_runner=None,
    model_preflight=None,
    budget_task_id: str = "",
    constraint_scope: Literal["tenant", "task"] = "tenant",
    conversation: bool = False,
):
    """编译主图。

    checkpointer 切换点只有这一处：默认走 SQLite 持久化后端，
    传入 checkpointer=None 且 settings.ap_state_backend=memory 时退回内存态。

    force_model：钉死一个模型键，跳过自动路由——网页上用户选了哪个模型就用哪个。
    tools_enabled=False：纯聊天模式，不挂工具。
    extra_tools：额外注入的工具（自检与测试用）。
    tool_set：具名工具集（如"只读联网"）。给了就按名字取那一套工具，
    不给就是全套默认工具。名字进运行凭据，续跑能还原同一套。
    scenario：场景（作用域）名——一份配置决定这一轮能用哪些能力。
    workspace：工作根目录（项目目录）。工具的读写与命令都落在它里面；
    不给就用默认根（仓库本身）——这只发生在"这一轮根本没有项目"的时候。
    项目在、但目录已经不在盘上，服务层会明确拒绝，不会走到这个默认根。
    conversation：这一轮是**对话**（客户侧聊天），口径与任务不同：
    不套任务完成口径、不主动汇报账本、寒暄就简短回应。
    """
    nodes = make_nodes(
        TraceWriter(thread_id),
        profile,
        model_factory,
        force_model,
        tools_enabled,
        thread_id,
        extra_tools,
        scenario,
        tools_override=tools_override,
        tool_set=tool_set,
        tool_runner=tool_runner,
        model_preflight=model_preflight,
        budget_task_id=budget_task_id,
        constraint_scope=constraint_scope,
        conversation=conversation,
    )
    graph = StateGraph(AgentState)

    graph.add_node("compress", nodes["compress"])
    graph.add_node("agent", nodes["agent"])
    graph.add_node("tools", nodes["tools"])
    graph.add_node("finalize", nodes["finalize"])
    graph.add_node("speak", nodes["speak"])
    graph.add_node("verify", nodes["verify"])
    graph.add_node("continue", nodes["continue"])
    graph.add_node("segment", nodes["segment"])

    graph.add_edge(START, "compress")
    graph.add_edge("compress", "agent")
    graph.add_conditional_edges(
        "agent",
        nodes["after_agent"],
        {
            "tools": "tools",
            "continue": "continue",
            "verify": "verify",
            # 超窗重试：先去压一次，压完回模型节点。
            "compress": "compress",
            END: END,
        },
    )
    graph.add_conditional_edges(
        "tools",
        nodes["after_tools"],
        # END 也要登记：主人叫停时 after_tools 返回 END，
        # 映射表里没有这一项，LangGraph 就会在查表时抛 KeyError('__end__')，
        # 于是"叫停"被记成"执行失败"，答复还变成一句 '__end__'。
        {
            "compress": "compress",
            "segment": "segment",
            "finalize": "finalize",
            # 工具到线：撤掉工具、只准说话（不是"给阶段性结论"那套模板）。
            "speak": "speak",
            END: END,
        },
    )
    # 自动续跑的两条路都回到 compress → agent：接着往下做，不等人推。
    graph.add_conditional_edges(
        "continue",
        nodes["after_continue"],
        {"compress": "compress", "finalize": "finalize", END: END},
    )
    graph.add_conditional_edges(
        "segment",
        nodes["after_continue"],
        {"compress": "compress", "finalize": "finalize", END: END},
    )
    # 自检说"还没做完" → 接着做；说"做完了" → 这一轮收工。
    graph.add_conditional_edges(
        "verify", nodes["after_verify"], {"continue": "continue", END: END}
    )
    graph.add_edge("finalize", END)
    graph.add_edge("speak", END)

    saver = checkpointer if checkpointer is not None else get_store().saver
    # 登记模型工厂：委派出去的子 Agent 要沿用同一套模型（离线假模型场景必需）
    register_model_factory(thread_id, model_factory)
    from .runtime_ctx import register_budget_task
    register_budget_task(thread_id, budget_task_id or thread_id)
    # 登记场景：委派出去的子 Agent 要沿用同一套能力边界
    register_scenario(thread_id, scenario)
    # 登记工作根目录：工具的读写落在这个目录里（项目目录）
    register_workspace(thread_id, workspace or None)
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
    extra_tools: Sequence[Any] | None = None,
    scenario: str = "",
    workspace: str = "",
    tool_set: str = "",
    conversation: bool = False,
):
    """跑一个任务。

    resume=True 表示从该 thread 的最后一个 checkpoint 接着跑（断点续跑），
    不再重复注入新的 HumanMessage。

    遇到要人工审批的动作时，图会挂起（工具还没跑过），返回的状态里带
    `__interrupt__`；批完用 `ap resume` 从断点继续。

    这一轮的条件（模型、预算档案、工具开关、工具集、场景）会记成**运行凭据**
    放进状态里，续跑时按凭据恢复——同一轮次不换条件（见 `runcfg`）。
    """
    from .tasks.store import TaskStore, Conflict
    if get_settings().task_db_path.exists() and thread_id in TaskStore().managed_checkpoint_keys():
        raise Conflict("受控任务的检查点不能从旧运行入口启动")
    saver = checkpointer if checkpointer is not None else get_store().saver
    # 步数预算跟着工具轮次上限走：上限调大后不能先撞图步数上限。
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": recursion_budget()}

    if resume and saver.get_tuple(config) is None:
        # 该 thread 没有可续的状态，退化成一次全新运行
        resume = False

    creds = runcfg.build(
        profile=profile,
        model=force_model,
        tools=tools_enabled,
        tools_extra=[getattr(t, "name", "") for t in (extra_tools or [])],
        scenario=scenario or "",
        tool_set=tool_set or "",
        conversation=conversation,
    )
    if resume:
        existing = runcfg.from_state(_state_values(saver, config))
        if existing is not None:
            # 续跑按原来的条件：调用方没说要改，就不许悄悄换
            creds = runcfg.reconcile(
                existing,
                profile=profile,
                model=force_model,
                tools=tools_enabled if tools_enabled is not True else None,
                scenario=scenario or None,
                tool_set=tool_set or None,
                # 对话口径以凭据为准：调用方没明确说"这一轮是对话"，
                # 就按凭据还原（不能续着续着把对话续成任务）。
                conversation=True if conversation else None,
            )
            profile = creds[runcfg.FIELD_PROFILE] or None
            force_model = creds[runcfg.FIELD_MODEL] or None
            tools_enabled = bool(creds[runcfg.FIELD_TOOLS])
            scenario = str(creds[runcfg.FIELD_SCENARIO] or "")
            tool_set = str(creds[runcfg.FIELD_TOOL_SET] or "")
            conversation = bool(creds[runcfg.FIELD_CONVERSATION])

    app = build_graph(
        thread_id=thread_id,
        profile=profile,
        model_factory=model_factory,
        checkpointer=checkpointer,
        force_model=force_model,
        tools_enabled=tools_enabled,
        extra_tools=extra_tools,
        scenario=scenario,
        workspace=workspace,
        tool_set=tool_set,
        conversation=conversation,
    )

    if resume:
        result = app.invoke(None, config=config)
    else:
        result = app.invoke(
            {
                "messages": [HumanMessage(content=task)],
                "task": task,
                "run_credentials": creds,
            },
            config=config,
        )

    if snapshot:
        _write_audit_snapshot(thread_id, result, saver)
    _prune_checkpoints(thread_id)
    return result


def _state_values(saver: Any, config: dict[str, Any]) -> dict[str, Any]:
    """从 checkpoint 里读出状态的值（读不到就当空）。"""
    try:
        tup = saver.get_tuple(config)
    except Exception:  # noqa: BLE001 读不到就当没有
        return {}
    if tup is None:
        return {}
    checkpoint = getattr(tup, "checkpoint", None) or {}
    values = checkpoint.get("channel_values") or {}
    return values if isinstance(values, dict) else {}


def suspended(thread_id: str, checkpointer=None) -> bool:
    """这个 thread 是否正挂在等人审批。"""
    app = build_graph(thread_id=thread_id, checkpointer=checkpointer)
    config = {"configurable": {"thread_id": thread_id}}
    try:
        state = app.get_state(config)
    except Exception:  # noqa: BLE001  查不到就当作没挂起
        return False
    return bool(getattr(state, "interrupts", ()))


def resume_task(
    thread_id: str,
    *,
    profile: str | None = None,
    model_factory=None,
    checkpointer=None,
    force_model: str | None = None,
    tools_enabled: bool | None = None,
    snapshot: bool = True,
    extra_tools: Sequence[Any] | None = None,
    scenario: str | None = None,
    workspace: str = "",
    tool_set: str | None = None,
    conversation: bool | None = None,
):
    """从断点继续跑。

    如果上次是挂在等人审批：把待批清单里人已经给出的结论带回图里。
    如果人还没批，抛 PendingApprovalError——继续挂着等答复，
    不默认当成"没批就拒绝"（那会直接把人还没看过的高危动作判死）。

    **按原来的条件续跑**：这一轮用什么模型、什么预算档案、开不开工具、
    什么场景，记在运行凭据里（随 checkpoint 落盘）。续跑时按凭据恢复，
    不看"当下的默认值"——配置早变了，这一轮还是原来那一轮。
    凭据缺失就明确报错，不悄悄按默认值接着跑；
    调用方要换条件也明确拒绝（同一轮次不换条件）。
    """
    from .tasks.store import TaskStore, Conflict
    if get_settings().task_db_path.exists() and thread_id in TaskStore().managed_checkpoint_keys():
        raise Conflict("受控任务的检查点不能从旧恢复入口启动")
    saver = checkpointer if checkpointer is not None else get_store().saver
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": recursion_budget()}

    creds = runcfg.from_state(_state_values(saver, config))
    if creds is None:
        raise runcfg.ResumeCredentialsMissing(
            f"这条任务没有运行凭据，不能按原条件续跑：{thread_id}。"
            "请重新发起一轮（新任务会记下凭据），或用 `ap replay` 看它做过什么。"
        )
    resolved = runcfg.reconcile(
        creds,
        profile=profile,
        model=force_model,
        tools=tools_enabled,
        scenario=scenario,
        tool_set=tool_set,
        conversation=conversation,
    )
    profile = resolved[runcfg.FIELD_PROFILE] or None
    force_model = resolved[runcfg.FIELD_MODEL] or None
    tools_enabled = bool(resolved[runcfg.FIELD_TOOLS])
    scenario = str(resolved[runcfg.FIELD_SCENARIO] or "")
    tool_set = str(resolved[runcfg.FIELD_TOOL_SET] or "")
    # 对话口径按凭据还原：续跑的是同一轮，口径不能换。
    conversation = bool(resolved[runcfg.FIELD_CONVERSATION])
    # 步数预算：按凭据走，但不能低于当前上限算出来的预算——
    # 凭据是老的（上限调大过），照老数字走会先撞图步数上限而不是工具轮次上限。
    recursion_limit = max(int(resolved[runcfg.FIELD_RECURSION_LIMIT] or 0), recursion_budget())
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": recursion_limit}

    app = build_graph(
        thread_id=thread_id,
        profile=profile,
        model_factory=model_factory,
        checkpointer=checkpointer,
        force_model=force_model,
        tools_enabled=tools_enabled,
        extra_tools=extra_tools,
        scenario=scenario,
        workspace=workspace,
        tool_set=tool_set,
        conversation=conversation,
    )

    state = app.get_state(config)
    if not getattr(state, "interrupts", ()):
        # 没挂起：重复 resume 不该重跑一遍，直接把当前状态交回去
        return dict(getattr(state, "values", None) or {})

    still_waiting = approvals_mod.pending(thread_id)
    if still_waiting:
        raise approvals_mod.PendingApprovalError(still_waiting)

    answer = _pending_answer(thread_id)
    if answer is not None:
        result = app.invoke(Command(resume=answer), config=config)
    else:
        result = app.invoke(None, config=config)

    if snapshot:
        _write_audit_snapshot(thread_id, result, saver)
    _prune_checkpoints(thread_id)
    return result


def _pending_answer(thread_id: str) -> dict[str, Any] | None:
    """把该 thread 最近一条申请里人给出的结论整理成恢复用的答复。

    没有申请记录 → 返回 None（说明不是审批挂起，走普通续跑）。
    批过 → 带结论；没批 → 空结论，图里按"人工未批准"处理。
    """
    request = approvals_mod.latest(thread_id)
    if request is None:
        return None
    decisions = {
        item.call_id: item.decision for item in request.items if item.decision
    }
    return {"approval_id": request.id, "decisions": decisions}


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
