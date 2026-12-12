"""一次运行的真实状态：图里的信号 → 对外的状态词。

为什么要有这一层：图只知道自己走到了哪一步（它写 `done`、写 `model_stopped`），
但对外要说人话——「现在在等谁」「为什么停了」「做到哪一步了」。
这一层是**唯一的判定处**：HTTP、SDK、页面都问它，三处就不会各说各话。

三条纪律（都是踩过坑才写下来的）：

1. **模型说「做完了」不算数**。当前文本自检不能验证实际产物；
   在产物证据检查接通前，执行结束统一标为「结果待核实」。
2. **额度到线不是失败**。它是「已暂停」，等主人放行；报成失败会让人以为白干了。
3. **人叫停不是失败**。它是「已停止」，跟「目标完成」分开——两件事混在一起，
   页面就没法告诉主人「这一轮是被你叫停的，不是它做完了」。
"""
from __future__ import annotations

from typing import Any, Mapping

from . import contract

# 图写进状态里的「为什么停了」→ (对外状态, 一句话说明)
#
# 键是图里的 stop_reason，值是这套系统对外统一的说法。
# 新增停止原因时，只改这一张表，三处口径自动跟着走。
_STOP_REASONS: dict[str, tuple[str, str]] = {
    "response_truncated": (
        contract.STATUS_UNVERIFIED,
        "模型响应触及输出上限，未采用为完整结果；本次调用已发生，已有成果保留。",
    ),
    "control_unavailable": (
        contract.STATUS_FAILED,
        "执行前的资源控制检查暂不可用，未发出后续请求；已有成果保留。",
    ),
    "execution_limit": (
        contract.STATUS_UNVERIFIED,
        "本轮执行额度已到线，已保存阶段性结果；任务尚未验证完成。",
    ),
    "stopped_by_user": (
        contract.STATUS_STOPPED,
        "已按你的要求停止本次运行；已经发出的外部动作仍在生效，需要时另行核对。",
    ),
    "rate_limited": (
        contract.STATUS_PAUSED_BUDGET,
        "本租户的模型调用额度已到上限，本轮停下等你放行。",
    ),
    "budget_exhausted": (
        contract.STATUS_PAUSED_BUDGET,
        "这一轮任务自己的预算已用尽，本轮停下等你放行。",
    ),
    "context_exceeded": (
        contract.STATUS_PAUSED_BUDGET,
        "上下文装不下这次请求（已压缩仍超上限），本轮停下等你放行或换长窗口模型。",
    ),
    "model_error": (
        contract.STATUS_FAILED,
        "模型接口调用失败，这一轮没能跑完；已完成的部分还在，可以从断点接着做。",
    ),
    "finalize_error": (
        contract.STATUS_FAILED,
        "收尾时模型接口报错，这一轮没能跑完；已完成的部分还在，可以从断点接着做。",
    ),
    "tool_circuit_break": (
        contract.STATUS_FAILED,
        "工具连续失败，已熔断，这一轮停下。",
    ),
    "route_blocked": (
        contract.STATUS_FAILED,
        "载荷越过该模型的计价档，本轮停下（请压缩上下文或换用长窗口模型）。",
    ),
    "verify_failed": (
        contract.STATUS_UNVERIFIED,
        "目标自检没跑通，没能确认是否做成，结果待核实。",
    ),
    "verify_unclear": (
        contract.STATUS_UNVERIFIED,
        "目标自检的结论格式不明确，按「未确认」处理，结果待核实。",
    ),
}


# 对话轮（聊天）的停止原因 → (对外状态, 一句话说明)
#
# 聊天与任务不是一回事：对方问的是一句话，不是一份要验收的交付物。
# 所以任务那套「任务尚未验证完成」「交付物尚未经过独立检查」的话不能搬过来——
# 聊天里该说的是「答复给到哪了、哪部分没查到」。
_CONVERSATION_STOP_REASONS: dict[str, tuple[str, str]] = {
    "response_truncated": (
        contract.STATUS_UNVERIFIED,
        "回复写到一半触到了输出上限，没说完；已经说出来的部分还在。",
    ),
    "control_unavailable": (
        contract.STATUS_FAILED,
        "回复前的资源检查暂时用不了，这一轮没能答完。",
    ),
    "execution_limit": (
        contract.STATUS_UNVERIFIED,
        "这一条消息的工具调用次数到上限了；查到的部分答复里已经说清，没查到的也如实说了。",
    ),
    "stopped_by_user": (
        contract.STATUS_STOPPED,
        "已按你的要求停下这一条回复。",
    ),
    "rate_limited": (
        contract.STATUS_PAUSED_BUDGET,
        "模型调用额度到上限了，这一条先停在这儿；放行后可以接着问。",
    ),
    "budget_exhausted": (
        contract.STATUS_PAUSED_BUDGET,
        "这一条消息自己的额度用完了，先停在这儿；放行后可以接着问。",
    ),
    "context_exceeded": (
        contract.STATUS_PAUSED_BUDGET,
        "上下文装不下这次请求（压缩过还是超了），先停在这儿。",
    ),
    "model_error": (
        contract.STATUS_FAILED,
        "这次调模型没成功，没能答完；可以再问一次。",
    ),
    "finalize_error": (
        contract.STATUS_FAILED,
        "收尾时调模型报错，这条回复没能答完；可以再问一次。",
    ),
    "tool_circuit_break": (
        contract.STATUS_FAILED,
        "工具连续失败，这条回复先停下了。",
    ),
    "route_blocked": (
        contract.STATUS_FAILED,
        "这次请求太长，当前模型吃不下，先停下了。",
    ),
    "verify_failed": (
        contract.STATUS_UNVERIFIED,
        "这条回复没能确认清楚，按「未确认」处理。",
    ),
    "verify_unclear": (
        contract.STATUS_UNVERIFIED,
        "这条回复的结论不明确，按「未确认」处理。",
    ),
}


def _is_conversation(state: Mapping[str, Any] | None) -> bool:
    """这一轮是不是「对话」（聊天）口径。

    判据：运行凭据里记着 `conversation`。凭据跟着状态一起落盘，
    所以进程重启后判断也还是准的。
    """
    creds = (state or {}).get("run_credentials")
    if isinstance(creds, Mapping):
        return bool(creds.get("conversation"))
    return bool((state or {}).get("conversation"))


def stop_reason_detail(reason: str) -> str:
    """某个停止原因的人话说明（认不出来就说「已停止」）。"""
    entry = _STOP_REASONS.get(str(reason))
    return entry[1] if entry else "这一轮已停下。"


def classify(state: Mapping[str, Any] | None) -> tuple[str, str]:
    """从图的状态判定这次运行的处境。

    返回 `(状态, 一句话说明)`。状态是 `contract.STATUSES` 里的一个，
    说明是给主人看的——不用再翻日志才知道卡在哪。

    对话轮（聊天）自动换一套话术：聊天里没有「交付物待验收」这回事，
    说的是「答复给到哪了、哪部分没查到」。

    注意：这个函数只回答「结束时的处境」。还在跑的时候状态就是
    `running`（由服务层负责），不要拿它去判一个活着的任务。
    """
    st = state or {}
    conversation = _is_conversation(st)
    table = _CONVERSATION_STOP_REASONS if conversation else _STOP_REASONS
    reason = str(st.get("stop_reason") or "")
    if reason and reason in table:
        status, detail = table[reason]
        extra = str(st.get("stop_note") or "").strip()
        return status, (f"{detail}{extra}" if extra else detail)
    if reason:
        # 认识不出的停止原因：当成停了，但话要说清楚，别装懂。
        return contract.STATUS_STOPPED, f"这一轮已停下（{reason}）。"
    if bool(st.get("awaiting_user")):
        note = str(st.get("awaiting_note") or "").strip()
        if conversation:
            return (
                contract.STATUS_AWAITING_USER,
                note or "这一条要你回一句话才继续，等你回。",
            )
        return contract.STATUS_AWAITING_USER, note or "这一步要你拍板或给信息，等你处理。"
    if bool(st.get("done")):
        if conversation:
            # 对话轮的交付物就是这段答复本身：没有要验收的东西。
            return contract.STATUS_UNVERIFIED, "这一条已经答复完了。"
        return (
            contract.STATUS_UNVERIFIED,
            "本轮执行已结束；实际交付物尚未经过独立检查，结果待核实。",
        )
    # 走到头了但说不清做到哪一步：不能当成完成（这是「自检失败不能标记完成」
    # 那条纪律的兜底）。
    if conversation:
        return contract.STATUS_UNVERIFIED, "这条回复结束了，但没能确认答到哪一步。"
    return contract.STATUS_UNVERIFIED, "这一轮结束了，但没能确认是否做完，结果待核实。"


def classify_view(view: Mapping[str, Any] | None) -> tuple[str, str]:
    """从一个 thread 的状态快照（`webui.thread_view`）判定处境。

    快照里没有「结束」的信号时（还在跑），返回 `running`——这是唯一一处
    把「还在跑」和「跑完了」分开的地方。
    """
    v = view or {}
    if not v.get("exists"):
        return contract.STATUS_RUNNING, ""
    if not v.get("done") and not v.get("stop_reason") and not v.get("awaiting_user"):
        return contract.STATUS_RUNNING, ""
    return classify(v)
