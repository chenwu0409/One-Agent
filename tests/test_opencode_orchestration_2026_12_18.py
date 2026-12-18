"""编排块（主循环与上下文）对齐 OpenCode 的回归集。

五条验收（所有者 2026-12-18 拍板的口径）：

1. **超窗先压一次再发**：装不下就压一次（压到最狠的一级），压完重建载荷再发；
   压完还装不下，才照旧不发——绝不把装不下的请求发出去被上游拒。
2. **压缩有提前量**：离该压的线还差一截，就在后台先把摘要写好；
   写不出来、用不上，都只是"没命中"，**不报错、不挡路**
   （白花一次模型调用是所有者明确接受的代价）。
3. **buffer 按窗口百分比**：压缩起点按模型窗口留空比例算；
   **保留量仍按 token 预算（15000）**，一个字没改。
4. **手动压缩的重复请求会合并**：同一条会话正在压的时候再喊一声，
   不另起一次压缩——等在途那次压完，返回同一次的结果。
5. **步数到线撤工具、只准说话**：不是"给阶段性结论"那套模板。
"""
from __future__ import annotations

import threading
import time

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apcore.fake import ScriptedChatModel


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    return tmp_path


def _recording_model(script):
    """一个会把每次**真正发出去的请求**记下来的假模型。"""
    sent: list[list[str]] = []

    class _M(ScriptedChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            sent.append([str(getattr(m, "content", "") or "") for m in messages])
            return super()._generate(
                messages, stop=stop, run_manager=run_manager, **kwargs
            )

    return _M(script=script), sent


def _tool_history(rounds: int = 30) -> list:
    """交替的"人类诉求 → 工具调用 → 工具结果"历史（够长，压了才有收益）。"""
    msgs: list = []
    for i in range(rounds):
        cid = f"c{i}"
        msgs.append(
            AIMessage(
                content=f"第 {i} 步，读 src/mod_{i}.py",
                tool_calls=[
                    {"name": "read_file", "args": {"path": f"src/mod_{i}.py"}, "id": cid}
                ],
            )
        )
        msgs.append(
            ToolMessage(
                content=f"# 内容 {i}\n" + "x = 1\n" * 400,
                tool_call_id=cid,
                name="read_file",
            )
        )
    return msgs


# --------------------------------------------------------------------------
# 1. 超窗先压一次再发
# --------------------------------------------------------------------------


def test_over_window_compresses_once_then_refuses_to_send(home, monkeypatch):
    """装不下 → 先压一次 → 压完还装不下就照旧不发（一次请求都不发出去）。"""
    from apcore.graph import make_nodes
    from apcore.models import ModelSpec
    from apcore.trace import TraceWriter

    spec = ModelSpec(
        key="tiny",
        model="tiny",
        base_url="http://local",
        api_key="k",
        context_window=1000,
        max_output=100,
        price_in=0.0,
        price_out=0.0,
        price_cache_in=0.0,
        price_cache_write=0.0,
        local=False,
        disable_thinking=False,
    )
    monkeypatch.setattr("apcore.models.get_spec", lambda key: spec)

    model, sent = _recording_model([AIMessage(content="本轮完成")])
    nodes = make_nodes(
        TraceWriter("orchestration-window"),
        force_model="tiny",
        tools_enabled=False,
        model_factory=lambda key, with_tools: model,
        thread_id="orchestration-window",
    )
    messages = [HumanMessage(content="任务：" + "内容" * 2000)]
    state = {"task": "写点东西", "messages": messages}

    # 第一次：装不下 → 不发请求，改成"先去压一次"。
    patch = nodes["agent"](state)
    assert patch["route_compress"] is True
    assert patch["compress_forced"] is True
    assert patch["window_retry"] == 1
    assert sent == [], "装不下的请求一个都不许发出去"
    assert nodes["after_agent"]({**state, **patch}) == "compress"

    # 压完：标记清掉（不然会一直压下去）。
    out = nodes["compress"]({**state, **patch})
    assert out["route_compress"] is False
    assert out["compress_forced"] is False

    # 压完还装不下 → 照旧不发，如实说装不下。
    again = nodes["agent"]({**state, **patch, **out})
    assert again["model_stopped"] is True
    assert again["stop_reason"] == "context_exceeded"
    assert all("本轮完成" not in text for call in sent for text in call)


# --------------------------------------------------------------------------
# 2. 提前量：后台预写摘要
# --------------------------------------------------------------------------


def test_prewarm_writes_in_background_and_never_breaks_the_flow():
    """预写：写不出来只是"没命中"；对得上才给，对不上当没写过。"""
    from apcore.memory import prewarm

    def boom():
        raise RuntimeError("写不出来")

    assert prewarm.maybe(
        "orchestration-prewarm-fail",
        mask_before=0,
        cut=2,
        fingerprint_value="fp",
        summary_fn=boom,
    ) is True
    deadline = time.monotonic() + 5
    while prewarm.status("orchestration-prewarm-fail")["state"] == "running":
        assert time.monotonic() < deadline
        time.sleep(0.01)
    # 写不出来 → 当没写过，不报错。
    assert prewarm.take(
        "orchestration-prewarm-fail", mask_before=0, cut=2, fingerprint_value="fp"
    ) == ""

    assert prewarm.maybe(
        "orchestration-prewarm-ok",
        mask_before=0,
        cut=2,
        fingerprint_value="fp",
        summary_fn=lambda: "写好的摘要",
    ) is True
    deadline = time.monotonic() + 5
    while prewarm.status("orchestration-prewarm-ok")["state"] != "ready":
        assert time.monotonic() < deadline
        time.sleep(0.01)
    # 对不上（中间又来了新消息、切点挪了位）→ 不拿半对不对的摘要去冒充。
    assert prewarm.take(
        "orchestration-prewarm-ok", mask_before=0, cut=2, fingerprint_value="别的"
    ) == ""
    # 取走之后这一轮就算用掉了；下一次可以再预写一份新的。
    assert prewarm.maybe(
        "orchestration-prewarm-ok",
        mask_before=0,
        cut=2,
        fingerprint_value="fp",
        summary_fn=lambda: "写好的摘要",
    ) is True


def test_agent_starts_background_prewarm_near_the_compression_line(home, monkeypatch):
    """离该压的线还差一截 → 后台开始预写；这一轮照常跑，不等它。"""
    from apcore.graph import make_nodes
    from apcore.memory import compress as comp
    from apcore.memory import prewarm
    from apcore.trace import TraceWriter

    # 把"该压的线"挪到很低，好让这一轮就够得着。
    monkeypatch.setattr(comp, "compression_start_point", lambda *a, **k: 100)

    model, _sent = _recording_model([AIMessage(content="本轮完成")])
    nodes = make_nodes(
        TraceWriter("orchestration-prewarm-start"),
        tools_enabled=False,
        model_factory=lambda key, with_tools: model,
        thread_id="orchestration-prewarm-start",
    )
    state = {"task": "干活", "messages": _tool_history()}
    out = nodes["agent"](state)
    # 这一轮**不等**预写：模型照常调了、也照常出了话。
    assert out["done"] is True

    deadline = time.monotonic() + 5
    while prewarm.status("orchestration-prewarm-start")["state"] not in (
        "running",
        "ready",
    ):
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_compress_uses_the_prewritten_summary(home, monkeypatch):
    """压缩节点取用预写好的摘要（对得上才用）。"""
    from apcore.graph import make_nodes
    from apcore.memory import compress as comp
    from apcore.trace import TraceWriter

    monkeypatch.setattr(comp, "decide_level", lambda *a, **k: "L4")
    monkeypatch.setattr(
        "apcore.graph.prewarm.take",
        lambda *a, **k: (
            "预写好的摘要：这一段读了 18 个文件，做完了前 9 步，"
            "剩下的一半还差着，下一步接着读剩下的文件。"
        ),
    )
    model, _sent = _recording_model([AIMessage(content="摘要")])
    nodes = make_nodes(
        TraceWriter("orchestration-prewarm"),
        tools_enabled=False,
        model_factory=lambda key, with_tools: model,
        thread_id="orchestration-prewarm",
    )
    out = nodes["compress"]({"task": "干活", "messages": _tool_history()})
    assert "预写好的摘要" in str(out.get("digest", ""))


# --------------------------------------------------------------------------
# 3. buffer 按窗口百分比，保留量仍 15000
# --------------------------------------------------------------------------


def test_window_buffer_line_and_keep_tokens(home):
    """压缩起点按窗口留空比例算；最近保留的原文仍按 15000 token 算。"""
    from apcore.memory import compress as comp
    from apcore.settings import (
        compact_buffer_min_tokens,
        compact_buffer_ratio,
        compact_keep_tokens,
    )

    assert compact_keep_tokens() == 15000

    window = 100000
    reserve = 4000
    expected = (
        window
        - reserve
        - max(compact_buffer_min_tokens(), int(window * compact_buffer_ratio()))
    )
    assert comp.window_trigger(window, reserve) == expected

    # 到了这条线就该开压（不再等预算档自己的软线）。
    assert comp.decide_level(
        expected + 1, None, window=window, reserve=reserve
    ) in ("L3", "L4")
    # 还没到线就不压。
    assert comp.decide_level(
        expected - 1, None, window=window, reserve=reserve
    ) == "none"


# --------------------------------------------------------------------------
# 4. 手动压缩的重复请求会合并
# --------------------------------------------------------------------------


def test_manual_compact_merges_duplicate_requests(monkeypatch):
    """同一条会话正在压时再喊一声 → 不压第二次，等在途那次、返回同一次结果。"""
    from apcore import compaction

    calls: list[str] = []
    started = threading.Event()
    release = threading.Event()

    def fake_locked(thread_id, *, profile, stage):
        calls.append(thread_id)
        started.set()
        assert release.wait(10)
        return compaction.CompactOutcome(ok=True, detail="压好了", gain=100)

    monkeypatch.setattr(compaction, "_compact_locked", fake_locked)

    results: dict[str, object] = {}

    def first():
        results["first"] = compaction.compact_thread("orchestration-merge")

    def second():
        results["second"] = compaction.compact_thread("orchestration-merge")

    t1 = threading.Thread(target=first)
    t1.start()
    assert started.wait(5)
    t2 = threading.Thread(target=second)
    t2.start()
    time.sleep(0.2)
    release.set()
    t1.join(10)
    t2.join(10)

    assert calls == ["orchestration-merge"], "重复请求不许再压一次"
    assert results["second"].detail == "压好了"
    assert results["second"].ok is True


# --------------------------------------------------------------------------
# 5. 步数到线：撤工具、只准说话
# --------------------------------------------------------------------------


def test_step_limit_withdraws_tools_and_only_allows_speaking(home, monkeypatch):
    """工具到线 → 撤掉工具、只准说话（不套"阶段性结论"那套模板）。"""
    from apcore.graph import make_nodes
    from apcore.trace import TraceWriter

    monkeypatch.setattr("apcore.graph.turn_round_cap", lambda: 5)

    model, sent = _recording_model([AIMessage(content="我做到这儿了。")])
    with_tools: list[bool] = []

    def factory(key, with_tools_flag):
        with_tools.append(with_tools_flag)
        return model

    nodes = make_nodes(
        TraceWriter("orchestration-speak"),
        tools_enabled=True,
        model_factory=factory,
        thread_id="orchestration-speak",
    )
    state = {
        "task": "干到一半的活",
        "messages": _tool_history(4) + [HumanMessage(content="继续")],
        "turn_total_rounds": 5,
        "turn_rounds": 5,
    }

    # 到线 → 走"撤工具、只准说话"那条路，不是"给阶段性结论"。
    assert nodes["after_tools"](state) == "speak"

    out = nodes["speak"](state)
    assert out["tools_withdrawn"] is True
    assert out["done"] is True
    assert out["stop_reason"] == "execution_limit"

    # 这一轮没有绑工具。
    assert with_tools == [False]
    # 话术里说的是"工具收起来了，只准说话"，不是阶段性结论模板。
    hint = sent[-1][-1]
    assert "工具已经收起来了" in hint
    assert "阶段性结论" not in hint
    assert "证据指针" not in hint
