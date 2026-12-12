"""对话轮的状态文案：聊天里不该出现任务口径。

实测出来的毛病（2026-12-12）：工作台里问一句"广州马拉松的路线图"，
模型答得好好的，界面却显示「结果待核实」「任务尚未验证完成」——
那是**任务**的说法（交付物要不要验收）。聊天里根本没有交付物这回事：
对方问一句话，回一句就是回完了。

这一层改在两处：
- `runstate`：停止原因与结束说明按对话/任务两套话术；
- `contract.status_label`：同一套状态码，聊天用另一套人话标签。

这些测试盯住：
1. 对话轮的状态说明里不出现「交付物」「独立检查」「任务尚未验证完成」；
2. 任务轮的说明一个字都不许被改掉（任务那套口径不能被聊天带跑）；
3. 状态标签在聊天里是「已回复」，任务里仍是「结果待核实」；
4. 判定看的是运行凭据里记的对话口径（跟着状态落盘，重启后也准）。
"""
from __future__ import annotations

from apcore import contract, runstate

# 任务口径里出现、聊天里不许出现的词。
_TASK_ONLY_WORDS = ("交付物", "独立检查", "任务尚未验证完成", "验收")


def _conversation_state(**extra):
    """一份带对话口径凭据的运行状态。"""
    state = {"run_credentials": {"conversation": True}}
    state.update(extra)
    return state


def test_conversation_execution_limit_does_not_speak_in_task_terms():
    """对话轮到额度线：说的是"答复给到哪了"，不是"任务尚未验证完成"。"""
    status, detail = runstate.classify(
        _conversation_state(stop_reason="execution_limit", done=True, unverified=True)
    )
    assert status == contract.STATUS_UNVERIFIED
    for word in _TASK_ONLY_WORDS:
        assert word not in detail, f"聊天里不该说「{word}」：{detail}"
    assert "工具调用次数" in detail


def test_conversation_done_says_it_answered():
    """对话轮正常答完：说"已经答复完了"，不说"交付物待核实"。"""
    status, detail = runstate.classify(_conversation_state(done=True))
    assert status == contract.STATUS_UNVERIFIED
    assert "答复完" in detail
    for word in _TASK_ONLY_WORDS:
        assert word not in detail, f"聊天里不该说「{word}」：{detail}"


def test_conversation_awaiting_user_says_waiting_for_a_reply():
    """对话轮要人回话：说"等你回话"。"""
    status, detail = runstate.classify(_conversation_state(awaiting_user=True))
    assert status == contract.STATUS_AWAITING_USER
    assert "等你回" in detail


def test_task_wording_is_untouched():
    """任务轮那套说法一个字都不许被改（聊天不能把任务带跑）。"""
    status, detail = runstate.classify({"stop_reason": "execution_limit", "done": True})
    assert status == contract.STATUS_UNVERIFIED
    assert "任务尚未验证完成" in detail

    status, detail = runstate.classify({"done": True})
    assert status == contract.STATUS_UNVERIFIED
    assert "交付物" in detail and "独立检查" in detail


def test_conversation_status_label_is_chat_wording():
    """同一个状态码，聊天用聊天的话。"""
    assert contract.status_label(contract.STATUS_UNVERIFIED, conversation=True) == "已回复"
    assert contract.status_label(contract.STATUS_UNVERIFIED) == "结果待核实"
    assert contract.status_label(contract.STATUS_AWAITING_USER, conversation=True) == "等你回话"
    assert contract.status_label(contract.STATUS_FAILED, conversation=True) == "没答完"
    # 任务那套标签一个字都不许动。
    assert contract.status_label(contract.STATUS_UNVERIFIED) == "结果待核实"
    assert contract.status_label(contract.STATUS_AWAITING_ACCEPTANCE) == "完成待验收"


def test_conversation_is_detected_from_run_credentials():
    """判定看的是凭据里记的对话口径（它跟着状态落盘）。"""
    assert runstate._is_conversation({"run_credentials": {"conversation": True}}) is True
    assert runstate._is_conversation({"run_credentials": {"conversation": False}}) is False
    assert runstate._is_conversation({}) is False
    # 任务轮没有对话标记 → 走任务那套。
    status, detail = runstate.classify(
        {"run_credentials": {"conversation": False}, "stop_reason": "execution_limit"}
    )
    assert "任务尚未验证完成" in detail


def test_conversation_stop_reasons_all_have_chat_wording():
    """对话那套表要盖住任务那套的每一个停止原因（不许漏，漏了就退回任务口径）。"""
    missing = set(runstate._STOP_REASONS) - set(runstate._CONVERSATION_STOP_REASONS)
    assert not missing, f"这些停止原因还没有聊天说法：{sorted(missing)}"
    for reason, (status, detail) in runstate._CONVERSATION_STOP_REASONS.items():
        assert status in contract.STATUSES, reason
        assert detail.strip(), reason
        for word in _TASK_ONLY_WORDS:
            assert word not in detail, f"{reason} 的聊天说法里不该出现「{word}」：{detail}"


def test_thread_view_carries_the_conversation_flag():
    """状态快照要带出对话口径（页面与判定都要靠它）。"""
    from apcore import webui

    assert callable(webui.thread_view)
    source = webui.thread_view.__doc__ or ""
    assert source  # 快照有说明，不是一堆裸字段
    # 快照里带出凭据与对话标记，判定处才有依据。
    import inspect

    body = inspect.getsource(webui.thread_view)
    assert "run_credentials" in body
    assert "conversation" in body
