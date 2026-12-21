"""工具调用配对护栏升级：邻接、顺序、数量（2026-12-19）

上一轮（契约 v60 第五十九节）只保证"每条结果都找得到它的调用"：
有调用缺结果 → 补占位；孤立结果 → 丢掉。

但模型接口的硬要求其实是**三条**：

1. **邻接**：结果必须**紧跟**在发起它的调用后面（中间夹一条别的消息一样拒）；
2. **顺序**：一批调用的结果顺序必须与调用**一致**；
3. **数量**：结果条数必须与调用条数**相等**。

只查第一条的时候，载荷能过自检但接口仍会 400。本轮把护栏补到三条，
并把体检工具（`check_tool_pairs`）同步补到三条。
"""
from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apcore.memory import pairing
from apcore.memory.assemble import build_payload


def _ai(*calls: tuple[str, str]) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {"id": cid, "name": name, "args": {"q": cid}} for cid, name in calls
        ],
    )


def _tool(cid: str, content: str = "结果") -> ToolMessage:
    return ToolMessage(content=content, tool_call_id=cid, name="web_search")


def _ids(message) -> list[str]:
    return [str(tc.get("id", "")) for tc in (getattr(message, "tool_calls", None) or [])]


def _tcid(message) -> str:
    return str(getattr(message, "tool_call_id", "") or "")


# ---------------------------------------------------------------------------
# 1. 顺序：结果顺序必须与调用一致
# ---------------------------------------------------------------------------


def test_results_in_the_wrong_order_are_put_back_in_order():
    """调用顺序是 A、B，结果回成 B、A——接口按顺序核对，会拒。"""
    msgs = [_ai(("call_a", "web_search"), ("call_b", "http_fetch")), _tool("call_b"), _tool("call_a")]
    repair = pairing.repair_tool_pairs(msgs)

    assert repair.reordered_results == 2
    assert repair.dropped_results == 0
    assert repair.filled_calls == 0
    assert [_tcid(m) for m in repair.messages[1:3]] == ["call_a", "call_b"]
    assert pairing.check_tool_pairs(repair.messages) == []


# ---------------------------------------------------------------------------
# 2. 邻接：结果必须紧跟在它的调用后面
# ---------------------------------------------------------------------------


def test_result_not_immediately_after_its_call_is_moved_up():
    """调用和结果中间夹了一条人话——接口照样拒。"""
    msgs = [
        _ai(("call_a", "web_search")),
        HumanMessage(content="插一句"),
        _tool("call_a"),
    ]
    repair = pairing.repair_tool_pairs(msgs)

    assert repair.reordered_results == 1
    assert [type(m).__name__ for m in repair.messages] == [
        "AIMessage",
        "ToolMessage",
        "HumanMessage",
    ]
    assert pairing.check_tool_pairs(repair.messages) == []


def test_interleaved_two_calls_are_grouped_back():
    """两条调用被另一条 AI 消息隔开了——两组各自归位。"""
    msgs = [
        _ai(("call_a", "web_search")),
        _ai(("call_b", "http_fetch")),
        _tool("call_a"),
        _tool("call_b"),
    ]
    repair = pairing.repair_tool_pairs(msgs)
    assert [type(m).__name__ for m in repair.messages] == [
        "AIMessage",
        "ToolMessage",
        "AIMessage",
        "ToolMessage",
    ]
    assert _tcid(repair.messages[1]) == "call_a"
    assert _tcid(repair.messages[3]) == "call_b"
    assert pairing.check_tool_pairs(repair.messages) == []


# ---------------------------------------------------------------------------
# 3. 数量：结果条数必须与调用条数相等
# ---------------------------------------------------------------------------


def test_missing_one_of_two_results_fills_a_placeholder():
    msgs = [_ai(("call_a", "web_search"), ("call_b", "http_fetch")), _tool("call_a")]
    repair = pairing.repair_tool_pairs(msgs)

    assert repair.filled_calls == 1
    assert repair.filled_ids == ["call_b"]
    assert [_tcid(m) for m in repair.messages[1:3]] == ["call_a", "call_b"]
    assert "没有跑完" in repair.messages[2].content
    assert pairing.check_tool_pairs(repair.messages) == []


# ---------------------------------------------------------------------------
# 4. 体检工具同步补到三条
# ---------------------------------------------------------------------------


def test_check_reports_wrong_order():
    msgs = [_ai(("call_a", "web_search"), ("call_b", "http_fetch")), _tool("call_b"), _tool("call_a")]
    problems = pairing.check_tool_pairs(msgs)
    assert any("顺序不一致" in p for p in problems), problems


def test_check_reports_result_not_adjacent():
    msgs = [
        _ai(("call_a", "web_search")),
        HumanMessage(content="插一句"),
        _tool("call_a"),
    ]
    problems = pairing.check_tool_pairs(msgs)
    assert any("没有紧跟" in p for p in problems), problems


def test_check_reports_missing_result():
    msgs = [_ai(("call_a", "web_search"))]
    problems = pairing.check_tool_pairs(msgs)
    assert any("没有对应结果" in p for p in problems), problems


# ---------------------------------------------------------------------------
# 5. 载荷层：发出去之前必须满足三条
# ---------------------------------------------------------------------------


def test_build_payload_output_satisfies_all_three_rules():
    msgs = [
        HumanMessage(content="查一下广州天气"),
        _ai(("call_a", "web_search"), ("call_b", "http_fetch")),
        _tool("call_b"),
        HumanMessage(content="插一句"),
        _tool("call_a"),
        HumanMessage(content="谢谢"),
    ]
    payload, report = build_payload(msgs, conversation=True)

    assert pairing.check_tool_pairs(payload) == []
    assert report.filled_tool_calls == 0
    assert report.dropped_tool_results == 0
    for i, m in enumerate(payload):
        if isinstance(m, AIMessage) and getattr(m, "tool_calls", None):
            ids = _ids(m)
            following = payload[i + 1 : i + 1 + len(ids)]
            assert [_tcid(x) for x in following] == ids


def test_healthy_history_is_left_untouched():
    msgs = [
        HumanMessage(content="查一下广州天气"),
        _ai(("call_a", "web_search")),
        _tool("call_a", "晴，12-20 度"),
        HumanMessage(content="谢谢"),
    ]
    repair = pairing.repair_tool_pairs(msgs)
    assert repair.changed is False
    assert repair.messages == msgs
