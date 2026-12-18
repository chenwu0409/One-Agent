"""工具调用配对修复的回归集。

背景（2026-12-18 实测事故）：
主人续跑 2026-12-17 的广马会话时，模型接口报
`400 invalid params, tool call result does not follow tool call (2013)`。

根因：上一轮跑一半被中断，历史里留下一条"带工具调用、却没有对应工具结果"
的 AI 消息；主人再问一句，这条悬空调用被原样带进载荷，接口拒收。

口径：
1. **载荷层修**（`memory/pairing.py`）：有调用、缺结果 → 补占位结果；
   孤立结果（没有对应调用、或结果排在调用前面）→ 丢掉。
2. **历史不动**——那是事实：那次调用确实没跑完。修的是视图。
3. **压缩切点不许拆散配对**（`memory/compress.py::_align_cut`）。
"""
from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apcore.memory import compress as compress_mod
from apcore.memory import pairing
from apcore.memory.assemble import build_payload


def _ai(*calls: tuple[str, str]) -> AIMessage:
    """造一条带工具调用的 AI 消息。calls 是 (id, 名称) 列表。"""
    return AIMessage(
        content="",
        tool_calls=[
            {"id": cid, "name": name, "args": {"q": cid}}
            for cid, name in calls
        ],
    )


def _tool(cid: str, content: str = "结果") -> ToolMessage:
    return ToolMessage(content=content, tool_call_id=cid, name="web_search")


def _ids(message) -> list[str]:
    return [str(tc.get("id", "")) for tc in (getattr(message, "tool_calls", None) or [])]


def _tcid(message) -> str:
    return str(getattr(message, "tool_call_id", "") or "")


# ---------------------------------------------------------------------------
# 1. 有调用、缺结果 → 补占位结果
# ---------------------------------------------------------------------------


def test_dangling_call_gets_placeholder_result():
    msgs = [_ai(("call_a", "web_search")), HumanMessage(content="我要跑广马，怎么穿搭")]
    repair = pairing.repair_tool_pairs(msgs)

    assert repair.filled_calls == 1
    assert repair.dropped_results == 0
    kinds = [type(m).__name__ for m in repair.messages]
    assert kinds == ["AIMessage", "ToolMessage", "HumanMessage"]
    assert _tcid(repair.messages[1]) == "call_a"
    assert "没有跑完" in repair.messages[1].content


def test_placeholder_comes_right_after_its_own_call():
    """补出来的结果必须紧跟在发起它的调用后面，不能跑到别人后面。"""
    msgs = [
        _ai(("call_a", "web_search"), ("call_b", "http_fetch")),
        HumanMessage(content="续跑"),
    ]
    out = pairing.repair_tool_pairs(msgs).messages
    assert [type(m).__name__ for m in out] == [
        "AIMessage",
        "ToolMessage",
        "ToolMessage",
        "HumanMessage",
    ]
    assert [_tcid(m) for m in out[1:3]] == ["call_a", "call_b"]
    assert out[2].name == "http_fetch"


def test_paired_history_is_untouched():
    msgs = [
        _ai(("call_a", "web_search")),
        _tool("call_a"),
        HumanMessage(content="继续"),
    ]
    repair = pairing.repair_tool_pairs(msgs)
    assert repair.changed is False
    assert repair.messages == msgs


# ---------------------------------------------------------------------------
# 2. 孤立结果 → 丢掉
# ---------------------------------------------------------------------------


def test_orphan_result_dropped():
    msgs = [HumanMessage(content="你好"), _tool("call_x"), HumanMessage(content="再问")]
    repair = pairing.repair_tool_pairs(msgs)
    assert repair.dropped_results == 1
    assert not any(isinstance(m, ToolMessage) for m in repair.messages)


def test_result_before_its_call_dropped():
    """结果排在调用前面也是坏的（接口按顺序核对）。"""
    msgs = [_tool("call_a"), _ai(("call_a", "web_search"))]
    repair = pairing.repair_tool_pairs(msgs)
    assert repair.dropped_results == 1
    # 调用留下但没有结果 → 补一条占位
    assert repair.filled_calls == 1


def test_duplicate_result_dropped():
    msgs = [_ai(("call_a", "web_search")), _tool("call_a"), _tool("call_a", "再来一次")]
    repair = pairing.repair_tool_pairs(msgs)
    assert repair.dropped_results == 1
    assert repair.filled_calls == 0


# ---------------------------------------------------------------------------
# 3. 载荷层：真的发出去之前必须成对
# ---------------------------------------------------------------------------


def test_build_payload_repairs_the_real_incident_shape():
    """复刻事故现场：悬空调用 + 主人的新问题。"""
    msgs = [
        HumanMessage(content="我要跑2026年广州马拉松，要怎么穿搭"),
        _ai(
            ("call_Bhn7A5NpPXrTGuzm8WT8UwdV", "web_search"),
            ("call_r6lo1bSA1j4xnEwIXOKqfc4r", "http_fetch"),
        ),
        HumanMessage(content="我要跑2026年广州马拉松，要怎么穿搭"),
    ]
    payload, report = build_payload(msgs, conversation=True)

    assert report.filled_tool_calls == 2
    assert report.dropped_tool_results == 0
    assert pairing.check_tool_pairs(payload) == []

    # 每个调用后面紧跟自己的结果
    for i, m in enumerate(payload):
        if isinstance(m, AIMessage) and getattr(m, "tool_calls", None):
            ids = _ids(m)
            following = payload[i + 1 : i + 1 + len(ids)]
            assert [_tcid(x) for x in following] == ids


def test_build_payload_drops_orphan_results():
    msgs = [HumanMessage(content="你好"), _tool("call_x"), HumanMessage(content="再问")]
    payload, report = build_payload(msgs, conversation=True)
    assert report.dropped_tool_results == 1
    assert pairing.check_tool_pairs(payload) == []


def test_build_payload_leaves_normal_history_alone():
    msgs = [
        HumanMessage(content="查一下广州天气"),
        _ai(("call_a", "web_search")),
        _tool("call_a", "晴，12-20 度"),
        HumanMessage(content="谢谢"),
    ]
    payload, report = build_payload(msgs, conversation=True)
    assert report.filled_tool_calls == 0
    assert report.dropped_tool_results == 0
    from langchain_core.messages import SystemMessage

    assert [m for m in payload if not isinstance(m, SystemMessage)] == msgs


# ---------------------------------------------------------------------------
# 4. 压缩切点不许拆散配对
# ---------------------------------------------------------------------------


def test_align_cut_never_leaves_orphan_results():
    """切点落在工具结果中间时，整段结果要么一起留下，要么一起丢掉。"""
    msgs = [
        HumanMessage(content="开始"),
        _ai(("call_a", "web_search"), ("call_b", "web_search")),
        _tool("call_a", "A 的结果"),
        _tool("call_b", "B 的结果"),
        HumanMessage(content="然后呢"),
    ]
    # 切点落在两条结果中间
    start = compress_mod._align_cut(msgs, 3)
    kept = msgs[start:]
    assert pairing.check_tool_pairs(kept) == []


def test_align_cut_drops_whole_orphan_block():
    """调用消息被切得太远时，同一段结果整段丢掉，不留孤儿。"""
    filler = [HumanMessage(content=f"第 {i} 句") for i in range(25)]
    msgs = [
        _ai(("call_a", "web_search")),
        *filler,
        _tool("call_a", "A 的结果"),
        _tool("call_b", "B 的结果"),
        HumanMessage(content="然后呢"),
    ]
    # 切点落在两条结果中间；调用消息在 20 条之外，挪不回来
    start = compress_mod._align_cut(msgs, 26)
    kept = msgs[start:]
    assert not any(isinstance(m, ToolMessage) for m in kept)
    assert pairing.check_tool_pairs(kept) == []


# ---------------------------------------------------------------------------
# 5. 体检工具
# ---------------------------------------------------------------------------


def test_check_tool_pairs_reports_both_kinds():
    msgs = [
        _ai(("call_a", "web_search")),
        _tool("call_b", "别的结果"),
        _ai(("call_c", "web_search")),
    ]
    problems = pairing.check_tool_pairs(msgs)
    assert any("没有对应调用" in p for p in problems)
    assert any("没有对应结果" in p for p in problems)
