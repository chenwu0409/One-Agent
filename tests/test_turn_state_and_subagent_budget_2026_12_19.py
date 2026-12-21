"""2026-12-19 回归：上一轮的错不当成这一轮的结果；子 Agent 在预算内真的产出。

两件事，各自有根因：

1. **旧账当新账**：停止原因写在跨轮保留的状态里。上一轮调模型报错
   （`stop_reason="model_error"`），主人再问一句、这一轮真跑成了，
   对外报的仍然是「没答完／执行失败」。修法：模型调用成功时把上一轮的
   停止原因清掉（「主人叫停」不清——那是主人自己的动作）。

2. **子 Agent 零产出**：子图的载荷从来不做「旧工具结果遮蔽」，每查一次
   就把整份结果留在历史里，几轮下来顶穿子预算硬水位 → 被拒 → 父 Agent
   只拿到一句「超过硬水位」。修法：子图载荷按 `tool_mask_keep` 遮蔽，
   并且在**载荷层**（不是状态层）按预算装下——状态是事实，载荷是视图。
"""
from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apcore import runstate
from apcore.graph import _cleared_stop
from apcore.memory.assemble import estimate_messages
from apcore.subagents.graph import _assemble_payload
from apcore.subagents.roles import get_role


# ---------------------------------------------------------------------------
# 1. 上一轮的停止原因不再代表这一轮
# ---------------------------------------------------------------------------


def test_stale_model_error_is_cleared_after_a_successful_call():
    state = {"stop_reason": "model_error", "stop_note": "invalid params"}
    cleared = _cleared_stop(state)
    assert cleared == {"stop_reason": "", "stop_note": ""}


def test_user_stop_is_not_cleared():
    """主人叫停是主人自己的动作，不能被后一轮悄悄抹掉。"""
    state = {"stop_reason": "stopped_by_user"}
    assert _cleared_stop(state) == {}


def test_no_stop_reason_means_nothing_to_clear():
    assert _cleared_stop({}) == {}
    assert _cleared_stop({"stop_reason": ""}) == {}


def test_stale_error_would_have_been_reported_as_failed():
    """复现原症状：带着上一轮的错，状态会被判成「没答完」。"""
    stale = {
        "stop_reason": "model_error",
        "stop_note": "tool call result does not follow tool call",
        "awaiting_user": False,
        "done": True,
        "conversation": "conv-1",
    }
    status, _detail = runstate.classify(stale)
    assert status == "failed"

    fixed = {**stale, **_cleared_stop(stale)}
    status, _detail = runstate.classify(fixed)
    assert status == "unverified", fixed


def test_a_new_turn_clears_the_previous_failure(tmp_path, monkeypatch):
    """主图实跑一轮：上一轮报过错，这一轮答成了 → 状态里不再挂着那个错。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.fake import ScriptedChatModel
    from apcore.graph import make_nodes
    from apcore.models import ModelSpec
    from apcore.trace import TraceWriter

    spec = ModelSpec(
        key="tiny",
        model="tiny",
        base_url="http://local",
        api_key="k",
        context_window=100000,
        max_output=100,
        price_in=0.0,
        price_out=0.0,
        price_cache_in=0.0,
        price_cache_write=0.0,
        local=False,
        disable_thinking=False,
    )
    monkeypatch.setattr("apcore.models.get_spec", lambda key: spec)
    model = ScriptedChatModel(model_key="tiny", script=[AIMessage(content="已经查完了，这是结论。")])
    nodes = make_nodes(
        TraceWriter("turn-state-test"),
        force_model="tiny",
        tools_enabled=False,
        model_factory=lambda key, with_tools: model,
        thread_id="turn-state-test",
    )
    state = {
        "task": "查一下",
        "messages": [HumanMessage(content="再问一次")],
        "stop_reason": "model_error",
        "stop_note": "上一轮的错",
    }
    patch = nodes["agent"](state)
    assert patch["stop_reason"] == ""
    assert patch["stop_note"] == ""
    assert patch["done"] is True
    status, _detail = runstate.classify({**state, **patch})
    assert status == "unverified"


# ---------------------------------------------------------------------------
# 2. 子 Agent 的载荷：遮蔽旧工具结果 + 按预算装下
# ---------------------------------------------------------------------------


def _big_result(cid: str, size: int = 4000) -> ToolMessage:
    return ToolMessage(content="查到的网页内容。" * size, tool_call_id=cid, name="web_search")


def _state_with_results(count: int) -> dict:
    messages: list = [HumanMessage(content="查一下广州马拉松的日期和天气")]
    for i in range(count):
        cid = f"c{i}"
        messages.append(
            AIMessage(content="", tool_calls=[{"name": "web_search", "args": {"q": f"查询{i}"}, "id": cid}])
        )
        messages.append(_big_result(cid))
    return {"messages": messages, "role": "researcher", "task_id": "T1", "objective": "查日期和天气"}


def test_old_tool_results_are_masked_in_subagent_payload():
    """旧工具结果要被遮蔽：子 Agent 每轮都带全量结果，载荷必然顶穿。"""
    role = get_role("researcher")
    state = _state_with_results(4)
    payload = _assemble_payload(state, role, mask_keep=1)
    masked = [m for m in payload if isinstance(m, ToolMessage) and "旧工具结果已遮蔽" in str(m.content)]
    assert len(masked) == 3, [str(m.content)[:40] for m in masked]


def test_subagent_payload_fits_the_hard_line():
    """顶穿硬水位时要在**载荷层**装下——状态里的消息一条不少。"""
    role = get_role("researcher")
    budget = __import__("apcore.settings", fromlist=["budget_for"]).budget_for(role.budget_profile)
    hard = int(budget["hard"])
    state = _state_with_results(12)
    payload = _assemble_payload(state, role, target=hard)
    assert estimate_messages(payload) <= hard
    # 事实没丢：状态里的消息还是那些。
    assert len(state["messages"]) == 25


def test_dropping_old_messages_tells_the_model():
    """丢了早期消息，要告诉模型一声：别重复已经查过的事。"""
    role = get_role("researcher")
    state = _state_with_results(12)
    payload = _assemble_payload(state, role, target=6000)
    notes = [m for m in payload if isinstance(m, HumanMessage) and "已移出" in str(m.content)]
    assert notes, "丢了早期消息却没告诉模型"


def test_tool_pairs_stay_valid_after_fitting():
    """装下之后，调用与结果仍然成对（否则接口直接 400）。"""
    from apcore.memory import pairing

    role = get_role("researcher")
    state = _state_with_results(6)
    payload = _assemble_payload(state, role, target=6000)
    body = payload[1:]
    report = pairing.check_tool_pairs(body)
    assert report == [], report
