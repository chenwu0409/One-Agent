"""阶段 1／2：改用 LangChain／LangGraph 原生件之后，**主人看得见的行为一点没变**。

对照表见 `docs/plans/2026-12-17-LangChain原生件采用对照表.md`（文档 ID `LC-ADOPTION` 0.1）。

这一组回归守的是"换了实现之后没换口径"：

1. **压缩的切点**由 `SummarizationMiddleware` 算（它保证 AI 调用与工具结果成对），
   **算不出来就回退我们自己的路**（不许把异常抛给主人）；
2. **模型重试**交给 `ModelRetryMiddleware`，但**判据仍是我们的**——
   超时／断线结果未知，不重试；
3. **工具异常**交给 `ToolErrorMiddleware`，但**措辞一字不变**——
   仍然是「工具执行失败：{类型}: {原文}」；
4. **只读并行**交给 `ToolNode`，但**并行、顺序、每个工具的耗时、失败的认定**都照旧。
"""
from __future__ import annotations

import time

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apcore.graph import _tool_failed, make_nodes
from apcore.trace import TraceWriter


@pytest.fixture(autouse=True)
def _temp_home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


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
    ai = AIMessage(content="", tool_calls=calls)
    state = {"messages": [ai], "tool_failures": {}, "tool_signatures": {}}
    state.update(extra)
    return state


def _nodes(tool_runner, thread_id: str = "t-native"):
    return make_nodes(
        TraceWriter(thread_id),
        None,
        None,
        "m27",
        True,
        thread_id,
        None,
        "",
        tools_override=[_fake_tool("read_file"), _fake_tool("write_file")],
        tool_runner=tool_runner,
    )


# ---------------------------------------------------------------------------
# 阶段 1：压缩的切点交给 SummarizationMiddleware
# ---------------------------------------------------------------------------


def _history(count: int = 60) -> list:
    """造一段历史：中间夹着「AI 调用 ＋ 工具结果」这种成对的消息。"""
    messages: list = [HumanMessage(content="先干活。", id="h0")]
    for index in range(count):
        call_id = f"c{index}"
        messages.append(
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "read_file", "args": {"path": f"p{index}"}, "id": call_id}
                ],
                id=f"ai{index}",
            )
        )
        messages.append(
            ToolMessage(content=f"内容 src/p{index}.py", tool_call_id=call_id, name="read_file", id=f"t{index}")
        )
        messages.append(HumanMessage(content=f"第 {index} 步做完了。", id=f"h{index + 1}"))
    return messages


def test_the_compression_cut_point_comes_from_the_library_part():
    """切点由 LangChain 的 `SummarizationMiddleware` 算（成对保护更严）。"""
    from apcore import native_parts

    messages = _history()
    cut = native_parts.plan_cut_with_middleware(
        messages, level="L3", keep_tokens=200
    )
    assert cut is not None, "库件没给出切点"
    assert 0 < cut < len(messages)
    kept = messages[cut:]
    # 保留区第一条不能是"孤立的工具结果"——它的 AI 调用消息被切掉了，
    # 这种载荷发给模型接口会被直接拒。
    assert not isinstance(kept[0], ToolMessage), "切点把调用与结果拆散了"


def test_the_compression_falls_back_to_our_own_cut(monkeypatch):
    """库件不好用（报错／形状对不上）→ 回退我们自己的路，不抛给主人。"""
    from apcore import native_parts
    from apcore.memory import compress as comp

    def _boom(*_args, **_kwargs):
        raise RuntimeError("库件炸了")

    monkeypatch.setattr(native_parts, "plan_cut_with_middleware", _boom)
    messages = _history()
    cut = comp.plan_cut_preferred(messages, level="L3", keep_tokens=200)
    assert 0 < cut < len(messages)
    kept = messages[cut:]
    assert not isinstance(kept[0], ToolMessage), "回退后的切点也必须成对"


def test_the_cut_never_splits_an_ai_call_from_its_result():
    """切点落在合法边界上：AI 调用与工具结果成对出现。"""
    from apcore.memory import compress as comp

    messages = _history()
    cut = comp.plan_cut_preferred(messages, level="L3", keep_tokens=200)
    kept = messages[cut:]
    call_ids = {
        tc["id"]
        for message in kept
        if isinstance(message, AIMessage)
        for tc in (getattr(message, "tool_calls", None) or [])
    }
    for message in kept:
        if isinstance(message, ToolMessage):
            assert message.tool_call_id in call_ids, "保留区里有落单的���具结果"


def test_the_digest_and_the_archive_still_come_from_us(tmp_path):
    """切点换了算法，**归档与摘要卡照旧由我们做**（掩码式，不是替换式）。"""
    from apcore.memory import compress as comp

    messages = _history()
    cut = comp.plan_cut_preferred(messages, level="L3", keep_tokens=200)
    result = comp.compress(
        messages,
        stage="native",
        force_level="L3",
        archive_home=tmp_path,
        start=cut,
    )
    assert result.archive_path, "被摘掉的那一段必须进归档"
    assert "## 阶段摘要卡" in result.digest
    assert "src/p0.py" in result.digest, "证据指针没了"
    # 掩码式：原消息一条不少地留在结果里，只是下一轮不发给模型。
    assert len(result.kept) == len(messages) - cut


# ---------------------------------------------------------------------------
# 阶段 1：模型重试交给 ModelRetryMiddleware（判据仍是我们���）
# ---------------------------------------------------------------------------


def test_the_retry_part_is_the_library_one_but_the_verdict_is_ours(monkeypatch, tmp_path):
    """重试由库件驱动；**超时仍然不重试**（结果未知，重发可能重复扣费）。"""
    from apcore import modelcall

    monkeypatch.setenv("AP_HOME", str(tmp_path))
    monkeypatch.setattr(modelcall.rl, "gate", lambda model: {"allowed": True})
    monkeypatch.setattr(
        modelcall,
        "limits",
        lambda: {"model_call_retry_attempts": 3, "model_call_retry_delay": 0},
    )

    class Flaky:
        def __init__(self, error_text: str):
            self.error_text = error_text
            self.calls = 0

        def invoke(self, payload):
            self.calls += 1
            raise RuntimeError(self.error_text)

    busy = Flaky("Error code: 529 - 当前模型负载过载，请稍后重试")
    outcome = modelcall.call_model(key="m27", model=busy, payload=[], thread_id="t")
    assert not outcome.ok
    assert busy.calls == 3, "上游过载应该重试到 3 次"
    assert "已自动重试 2 次" in outcome.detail

    timeout = Flaky("TimeoutError: possibly dispatched")
    outcome = modelcall.call_model(key="m27", model=timeout, payload=[], thread_id="t")
    assert not outcome.ok
    assert outcome.kind == modelcall.KIND_TIMEOUT
    assert timeout.calls == 1, "结果未知时重发就是重复扣费，不许重试"


# ---------------------------------------------------------------------------
# 阶段 1：工具异常交给 ToolErrorMiddleware（措辞一字不变）
# ---------------------------------------------------------------------------


def test_a_failing_tool_still_says_the_same_words():
    """工具失败的那句话一个字都没改。"""
    from apcore.tool_gate import execute_one
    from apcore.tool_gate import PlannedCall
    from apcore.sandbox import Decision

    class Boom:
        name = "read_file"

        def invoke(self, args):
            raise ValueError("炸了")

    item = PlannedCall(
        call={"name": "read_file", "args": {"path": "a"}, "id": "c1"},
        decision=Decision(action="allow", reason=""),
    )
    message = execute_one(Boom(), item)
    assert message.content.startswith("工具执行失败："), message.content
    assert "ValueError: 炸了" in message.content
    assert _tool_failed(message), "失败还是得被认成失败（熔断认这份口径）"


# ---------------------------------------------------------------------------
# 阶段 2：只读并行交给 ToolNode（并行、顺序、耗时、失败都照旧）
# ---------------------------------------------------------------------------


def test_read_only_tools_still_run_together_and_keep_their_order():
    """只读的照旧同时跑，**结果顺序与调用顺序一致**。"""

    def runner(tool, item):
        time.sleep(0.4)
        return ToolMessage(
            content=f"读了 {item.args.get('path')}",
            tool_call_id=item.call_id,
            name=item.name,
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
    assert [m.content for m in patch["messages"]] == ["读了 a", "读了 b", "读了 c"]
    # 每个工具跑了多久，仍然盖在结果上（主人看得见"这一下等了多久"）。
    for message in patch["messages"]:
        seconds = (message.additional_kwargs or {}).get("apcore_elapsed_seconds")
        assert seconds is not None, "工具耗时不见了"
        assert seconds >= 0.3, seconds


def test_a_failing_read_only_tool_is_still_counted_as_a_failure():
    """只读工具失败：仍然是失败提示，也仍然计入失败次数。"""

    def runner(tool, item):
        raise RuntimeError("读不到")

    nodes = _nodes(runner)
    calls = [{"name": "read_file", "args": {"path": "a"}, "id": "c1"}]
    patch = nodes["tools"](_state_with_calls(calls))
    message = patch["messages"][0]
    assert message.content.startswith("工具执行失败："), message.content
    assert _tool_failed(message)
    assert patch["tool_failures"].get("read_file") == 1


def test_writing_tools_are_still_serial():
    """会改东西的照旧一个一个来（并行会打架）。"""
    order: list[str] = []

    def runner(tool, item):
        order.append(f"开始 {item.name}")
        time.sleep(0.2)
        order.append(f"结束 {item.name}")
        return ToolMessage(
            content=f"写了 {item.name}", tool_call_id=item.call_id, name=item.name
        )

    nodes = _nodes(runner)
    calls = [
        {"name": "write_file", "args": {"path": "a"}, "id": "c1"},
        {"name": "write_file", "args": {"path": "b"}, "id": "c2"},
    ]
    patch = nodes["tools"](_state_with_calls(calls))

    assert order == [
        "开始 write_file",
        "结束 write_file",
        "开始 write_file",
        "结束 write_file",
    ], "写工具被并行跑了"
    assert [m.content for m in patch["messages"]] == ["写了 write_file", "写了 write_file"]
