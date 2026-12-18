"""按 OpenCode 的做法对齐：搜索多源、"结果没变化"熔断、只读并行、日期注入、收尾保底。

这一组回归守的是 2026-12-17 那一轮真实读数暴露出来的缺口：

- 搜索只有一个来源 → 那个来源一限流，模型就只能换个网址一遍遍重试；
- 失败熔断只看"有没有报错" → 那一轮 51 次工具返回**逐字相同**，
  一次都没"失败"，旧熔断一次都没拦住；
- 工具一个个串行跑 → 一轮要查几样东西就是几倍的等待；
- 系统层没有当天日期 → 模型拿训练数据里的旧年份回答"今年什么时候"；
- 收尾那一轮模型要是没说话，主人看到的是一片空白。
"""
from __future__ import annotations

import time

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from apcore.graph import make_nodes
from apcore.trace import TraceWriter


@pytest.fixture(autouse=True)
def _temp_home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _no_keyless_sources(monkeypatch) -> None:
    """这一组用例守的是**自建免费源**之间的行为——把免 key 公共额度源拿掉。

    （免 key 源排在所有自建源之前，见契约第五十八节与
    `tests/test_search_keyless_2026_12_18.py`。）
    """
    from apcore import search_keyless

    monkeypatch.setattr(search_keyless, "available_providers", list)


def _fake_tool(name: str = "read_file"):
    """一个假工具（只用来走闸门与执行路径）。"""

    from langchain_core.tools import tool

    @tool
    def _inner(path: str = "") -> str:
        """假的读文件工具。"""
        return f"内容：{path}"

    _inner.name = name  # type: ignore[attr-defined]
    return _inner


def _state_with_calls(calls: list[dict], **extra) -> dict:
    """造一份只有一条 AI 消息（带工具调用）的状态。"""
    ai = AIMessage(content="", tool_calls=calls)
    state = {"messages": [ai], "tool_failures": {}, "tool_signatures": {}}
    state.update(extra)
    return state


def _nodes(tool_runner, thread_id: str = "t-parallel"):
    return make_nodes(
        TraceWriter(thread_id),
        None,
        None,
        "m27",
        True,
        thread_id,
        None,
        "",
        tools_override=[_fake_tool()],
        tool_runner=tool_runner,
    )


# ---------------------------------------------------------------------------
# 搜索：多源 + 故障转移
# ---------------------------------------------------------------------------


def test_search_falls_over_to_the_next_source(monkeypatch):
    """第一个来源失败 → 自动换下一个，并在回执里写明换过了。"""
    import apcore.search as search_mod

    def _boom(query: str, limit: int):
        raise RuntimeError("被限流了")

    def _ok(query: str, limit: int):
        return [search_mod.Hit(title="广马定档 12 月 20 日", url="https://example.com/a", snippet="正文")]

    monkeypatch.setattr(search_mod, "_so360", _boom)
    monkeypatch.setattr(search_mod, "_bing_rss", _ok)
    monkeypatch.setattr(search_mod, "_duckduckgo", _boom)
    monkeypatch.setattr(search_mod, "_wikipedia", _boom)
    _no_keyless_sources(monkeypatch)

    outcome = search_mod.search("2026 广州马拉松 时间", 3)
    assert outcome.source == "必应 RSS", "没有自动换源"
    assert outcome.hits and outcome.hits[0].title.startswith("广马定档")
    failed = [a for a in outcome.attempts if not a.ok]
    assert failed, "回执里没有写明哪个来源失败了"
    text = search_mod.render(outcome)
    assert "来源：必应 RSS" in text
    assert "360 搜索" in text, "回执里没写换过哪个源"


def test_search_says_why_every_source_failed(monkeypatch):
    """全部来源都没结果 → 如实说没搜到，并列出每个来源各自为什么。"""
    import apcore.search as search_mod

    def _boom(query: str, limit: int):
        raise RuntimeError("HTTP 429")

    for name in ("_so360", "_bing_rss", "_duckduckgo", "_wikipedia"):
        monkeypatch.setattr(search_mod, name, _boom)
    _no_keyless_sources(monkeypatch)

    text = search_mod.search_text("查不到的主题", 3)
    assert "没搜到结果" in text
    assert "360 搜索" in text and "必应 RSS" in text
    assert "HTTP 429" in text, "没有说清每个来源为什么没成"


def test_a_chinese_query_prefers_the_source_that_answers_it(monkeypatch):
    """中文查询先走中文结果更好的来源（实测：必应给的是泛泛的页面）。

    （免 key 的公共额度源排在所有自建源之前，见契约第五十八节；
    这一条守的是**自建源之间**的次序。）
    """
    import apcore.search as search_mod

    order = [label for label, _ in search_mod.source_order("2026 广州马拉松 时间")]
    built_in = [label for label in order
                if label in ("360 搜索", "必应 RSS", "DuckDuckGo Lite", "维基百科检索")]
    assert built_in[0] == "360 搜索", order
    order_en = [label for label, _ in search_mod.source_order("opencode agent steps limit")]
    built_in_en = [label for label in order_en
                   if label in ("360 搜索", "必应 RSS", "DuckDuckGo Lite", "维基百科检索")]
    assert built_in_en[0] == "必应 RSS", order_en


# ---------------------------------------------------------------------------
# 「结果没变化」熔断
# ---------------------------------------------------------------------------


def test_the_same_result_twice_stops_the_third_identical_call():
    """同一组参数返回同样的内容连续 2 次 → 第 3 次直接拦下。"""
    calls = [{"name": "read_file", "args": {"path": "README.md"}, "id": "c1"}]
    runner = lambda tool, item: ToolMessage(  # noqa: E731
        content="完全一样的内容", tool_call_id=item.call_id, name=item.name
    )
    nodes = _nodes(runner)

    state = _state_with_calls(calls)
    first = nodes["tools"](state)
    second = nodes["tools"]({**state, "tool_signatures": first["tool_signatures"]})
    third = nodes["tools"]({**state, "tool_signatures": second["tool_signatures"]})

    assert "完全一样" in first["messages"][0].content
    assert "完全一样" in second["messages"][0].content
    blocked = third["messages"][0].content
    assert blocked.startswith("[未执行]"), blocked
    assert "完全一样" in blocked, blocked


def test_a_different_result_is_not_blocked():
    """结果变了就不算"没变化"（不能把正常的多步查资料误伤）。"""
    contents = iter(["第一次", "第二次（不同）", "第三次（又不同）"])
    runner = lambda tool, item: ToolMessage(  # noqa: E731
        content=next(contents), tool_call_id=item.call_id, name=item.name
    )
    nodes = _nodes(runner)
    calls = [{"name": "read_file", "args": {"path": "README.md"}, "id": "c1"}]

    state = _state_with_calls(calls)
    first = nodes["tools"](state)
    second = nodes["tools"]({**state, "tool_signatures": first["tool_signatures"]})
    third = nodes["tools"]({**state, "tool_signatures": second["tool_signatures"]})
    for patch in (first, second, third):
        assert not patch["messages"][0].content.startswith("[未执行]")


def test_the_repeat_breaker_can_be_switched_off(monkeypatch):
    """阈值配成 0 = 不熔断（口径与其它上限字段一致）。"""
    import apcore.graph as graph_mod

    monkeypatch.setattr(graph_mod, "repeat_result_threshold", lambda: None)
    contents = iter(["同一个", "同一个", "同一个"])
    runner = lambda tool, item: ToolMessage(  # noqa: E731
        content=next(contents), tool_call_id=item.call_id, name=item.name
    )
    nodes = _nodes(runner)
    calls = [{"name": "read_file", "args": {"path": "README.md"}, "id": "c1"}]
    state = _state_with_calls(calls)
    first = nodes["tools"](state)
    second = nodes["tools"]({**state, "tool_signatures": first["tool_signatures"]})
    assert not second["messages"][0].content.startswith("[未执行]")


# ---------------------------------------------------------------------------
# 只读工具并行
# ---------------------------------------------------------------------------


def test_read_only_tools_run_at_the_same_time():
    """几个只读工具要**同时**跑（不等前一个跑完）。"""
    def runner(tool, item):
        time.sleep(0.4)
        return ToolMessage(
            content=f"读了 {item.args.get('path')}", tool_call_id=item.call_id, name=item.name
        )

    nodes = _nodes(runner)
    calls = [
        {"name": "read_file", "args": {"path": "a"}, "id": "c1"},
        {"name": "read_file", "args": {"path": "b"}, "id": "c2"},
        {"name": "read_file", "args": {"path": "c"}, "id": "c3"},
    ]
    started = time.time()
    patch = nodes["tools"](_state_with_calls(calls))
    elapsed = time.time() - started

    assert elapsed < 1.0, "只读工具还是一个个串行跑的（用了 %.2f 秒）" % elapsed
    # 顺序不变：模型看到的工具结果仍按它发出的顺序
    assert [m.content for m in patch["messages"]] == ["读了 a", "读了 b", "读了 c"]


def test_writing_tools_stay_in_order():
    """会改东西的工具照旧串行（并行会打架）。"""
    from apcore.graph import _is_readonly_tool

    assert _is_readonly_tool("read_file")
    assert _is_readonly_tool("http_fetch")
    assert _is_readonly_tool("web_search")
    assert not _is_readonly_tool("write_file")
    assert not _is_readonly_tool("run_shell")
    assert not _is_readonly_tool("stage_file")


# ---------------------------------------------------------------------------
# 日期注入
# ---------------------------------------------------------------------------


def test_today_is_in_the_system_layer():
    """系统层每轮都带当天日期（模型自己不知道今天是哪天）。"""
    from datetime import datetime

    from apcore.memory.assemble import build_payload

    body, _report = build_payload([], goal="今年什么时候比赛")
    blob = "\n".join(str(getattr(m, "content", "")) for m in body)
    assert "今天是" in blob, "系统层里没有当天日期"
    assert datetime.now().strftime("%Y-%m-%d") in blob, "日期不是当天的"


# ---------------------------------------------------------------------------
# 压缩：模型写小结 + 最近原文按 token 预算保留
# ---------------------------------------------------------------------------


def _history(count: int, size: int = 40):
    from langchain_core.messages import HumanMessage

    return [HumanMessage(content=f"第 {i} 条 " + "内容" * size) for i in range(count)]


def test_the_recent_raw_text_is_kept_by_token_budget(tmp_path):
    """最近这一段原文按 **token 预算**保留（OpenCode 的 keep.tokens）。"""
    from apcore.memory import compress as comp_mod
    from apcore.memory.assemble import estimate_messages
    from langchain_core.messages import HumanMessage

    msgs = [
        HumanMessage(content=f"第 {i} 条 " + "内容" * 40)
        for i in range(60)
    ]
    result = comp_mod.compress(
        msgs, profile="m27", force_level="L3", archive_home=tmp_path, keep_tokens=3000
    )
    kept_tokens = estimate_messages(result.kept)
    # 保留区至少是"最近几条消息"，也不该远超 token 预算（单条消息很小）。
    assert kept_tokens <= 3000 + 400, kept_tokens
    assert result.mask_before > 0, "一段都没摘"


def test_the_model_summary_goes_into_the_digest():
    """模型写的小结进摘要卡；指针样、条款样的行一律剔掉。"""
    from apcore.memory.compress import make_digest
    from langchain_core.messages import HumanMessage, ToolMessage

    dropped = [
        HumanMessage(content="把报告写好，不得改动 L0 宪法"),
        ToolMessage(content="读了 src/apcore/graph.py:42 的内容", tool_call_id="c1", name="read_file"),
    ]
    summary = (
        "1. 目标与用户诉求：把报告写好\n"
        "2. 已完成：读了目标文件\n"
        "- `src/apcore/graph.py:99`  ← 这是模型自己编的指针，必须剔掉\n"
        "- C3 不得违反 ← 这是模型自己编的条款，必须剔掉\n"
        "3. 未完成与下一步：写报告\n"
    )
    digest = make_digest(dropped, stage="测试", archive_ref="a.jsonl#x", summary_text=summary)
    assert "模型写的阶段小结" in digest
    assert "把报告写好" in digest
    assert "src/apcore/graph.py:99" not in digest, "模型编的指针留在了摘要卡里"
    assert "- C3 不得违反" not in digest, "模型编的条款留在了摘要卡里"
    # 模板的固定字段与原文抽出的指针仍在（质量那把尺子照常适用）
    assert "constitution.md" in digest
    assert "原文分片" in digest


def test_a_too_short_summary_is_dropped():
    """模型只写一句"做完了"，这种小结没有信息量，不要进摘要卡。"""
    from apcore.memory.compress import make_digest
    from langchain_core.messages import HumanMessage

    digest = make_digest(
        [HumanMessage(content="做完了")],
        stage="测试",
        archive_ref="a.jsonl#x",
        summary_text="做完了",
    )
    assert "模型写的阶段小结" not in digest


# ---------------------------------------------------------------------------
# 收尾保底
# ---------------------------------------------------------------------------


def test_finalize_says_something_even_when_the_model_says_nothing(tmp_path, monkeypatch):
    """收尾那一轮模型没给文字 → 也要给主人一句人话，不能一片空白。

    **口径提醒**：一条指令的工具调用总量到线时走的是 `speak`
    （撤掉工具、只准说话），不是 `finalize`（编排块改的，对齐 OpenCode）。
    两个节点都有"空回复兜底"，这里断言的是**兜底这件事**，
    不绑死某一个节点的措辞。
    """
    import apcore.graph as graph_mod
    from apcore.checkpoint.store import CheckpointStore
    from apcore.fake import ScriptedChatModel

    monkeypatch.setattr(graph_mod, "turn_round_cap", lambda: 1)
    tool_script = [
        AIMessage(
            content="先读一下",
            tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "c1"}],
        )
    ]

    def factory(key: str, with_tools: bool):
        # 带工具的那一路做工具调用；不带工具的那一路（收尾）**什么都不说**。
        script = tool_script if with_tools else [AIMessage(content="")]
        return ScriptedChatModel(model_key=key, script=script)

    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        state = graph_mod.run_task(
            "写一个页面",
            thread_id="t-finalize",
            force_model="m27",
            model_factory=factory,
            checkpointer=scratch.saver,
            snapshot=False,
        )
    finally:
        scratch.close()
    last = [m for m in state.get("messages", []) if isinstance(m, AIMessage)][-1]
    assert str(last.content).strip(), "收尾给了空白"
    # 兜底措辞不绑死节点：`speak` 说"没有产出文字"，`finalize` 说"没有产出文字结论"，
    # 共同点是"如实告诉主人这一轮没说话、并说清怎么接着做"。
    assert "没有产出文字" in str(last.content), str(last.content)
    assert "主人回一句话" in str(last.content), str(last.content)
