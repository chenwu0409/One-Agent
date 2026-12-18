"""代码编排（Code Mode 等价物）的回归集。

对齐 OpenCode 的 Code Mode（所有者 2026-12-18 拍板「直接上 Code Mode 等价物」），
守住六条：

1. **能编排的就是这一轮已有的工具**：目录里一个不多（授权面不扩大）。
2. **脚本里的每一次调用都过沙箱**：要人批准的工具在脚本里调不了，
   被策略拒的工具照旧拒。
3. **中间值不进上下文**：只有脚本 return 的那一份给模型。
4. **并行**：几个只读工具一起调，等待时间不是加起来的。
5. **沙箱里没有文件系统／网络／定时器**，也逃不出去（拿不到 process／require）。
6. **跑飞了能收住**：死循环会被停掉，如实说超时；调用次数有上限。
"""
from __future__ import annotations

import time

import pytest
from langchain_core.tools import StructuredTool

from apcore import codemode, sandbox


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def _fake_tool(name: str, *, result="ok", delay: float = 0.0, recorder=None):
    """造一个**沙箱认得**的假工具（用真工具的名字，才走真口径）。"""

    def _run(text: str = "") -> str:
        if recorder is not None:
            recorder.append(text)
        if delay:
            time.sleep(delay)
        return result(text) if callable(result) else result

    return StructuredTool.from_function(
        _run, name=name, description=f"测试工具 {name}"
    )


# --------------------------------------------------------------------------
# 1. 目录：只含这一轮已有的工具
# --------------------------------------------------------------------------


def test_catalog_only_holds_this_round_tools():
    """目录里是这一轮绑给模型的那些工具；编排工具自己不开放，委派也不开放。"""
    read = _fake_tool("read_file")
    write = _fake_tool("write_file")
    catalog = codemode.build_catalog([read, write])
    assert set(catalog) == {"read_file", "write_file"}

    # 编排工具自己不开放（不许递归），委派也不开放
    # （委派在主图里有专门的后台编排，放进脚本里回报接不回来）。
    from apcore.tools import code_mode_tool

    code = code_mode_tool([read, write])
    blocked = codemode.build_catalog([read, write, code])
    assert "code_mode" not in blocked
    assert "delegate_task" in codemode.BLOCKED_IN_CODEMODE


def test_code_mode_is_allowed_by_the_sandbox():
    """编排本身不改动任何东西（里面的调用各自过闸门），所以自动放行。"""
    decision = sandbox.classify("code_mode", {"code": "return 1;"})
    assert decision.action == sandbox.ALLOW


# --------------------------------------------------------------------------
# 2. 脚本里的调用照样过沙箱
# --------------------------------------------------------------------------


def test_a_tool_needing_approval_cannot_be_called_inside_a_script(home):
    """要人批准的工具在脚本里调不了（脚本里等不了人）——而且它没真跑。"""
    ran: list[str] = []
    write = _fake_tool("write_file", recorder=ran)
    out = codemode.run_script(
        'return await tools.write_file({text:"x"});', [write], timeout_seconds=20
    )
    assert "需要人工确认" in out
    assert ran == [], "没批准的工具不许真跑"


def test_a_denied_tool_is_refused_inside_a_script(home):
    """被策略拒的工具照旧拒（沙箱那把尺子一个都不松）。"""
    ran: list[str] = []
    shell = _fake_tool("run_shell", recorder=ran)
    out = codemode.run_script(
        'return await tools.run_shell({command:"rm -rf x"});', [shell], timeout_seconds=20
    )
    assert "未执行" in out
    assert ran == []


def test_a_tool_outside_the_catalog_cannot_be_called(home):
    """目录外的工具调不着（模型也没法凭空调）。"""
    ran: list[str] = []
    read = _fake_tool("read_file", recorder=ran)
    out = codemode.run_script(
        'return await tools.write_file({text:"x"});', [read], timeout_seconds=20
    )
    assert "is not a function" in out
    assert ran == []


# --------------------------------------------------------------------------
# 3. 中间值不进上下文，只有 return 的那份给模型
# --------------------------------------------------------------------------


def test_only_the_returned_part_reaches_the_model(home):
    """中间值只在脚本里流转；给模型的只有 return 出来的那一份。"""
    seen: list[str] = []

    def _body(text: str = "") -> str:
        seen.append(text)
        return "原始返回：" + text + "（很长很长的一段原始内容）"

    read = _fake_tool("read_file", result=_body)
    out = codemode.run_script(
        'const raw = await tools.read_file({text:"秘密中间值"});\n'
        "const short = raw.slice(0, 3);\n"
        "return short;",
        [read],
        timeout_seconds=20,
    )
    assert out.startswith("原始")
    assert "秘密中间值" not in out, "中间值不该进上下文"
    assert seen == ["秘密中间值"], "工具确实被调了"


# --------------------------------------------------------------------------
# 4. 并行
# --------------------------------------------------------------------------


def test_readonly_calls_run_in_parallel(home):
    """几个只读工具一起调：等待时间不是加起来的。"""
    search = _fake_tool("web_search", delay=1.0)
    fetch = _fake_tool("http_fetch", delay=1.0)
    started = time.monotonic()
    out = codemode.run_script(
        "const [a, b] = await Promise.all([\n"
        '  tools.web_search({text:"一"}),\n'
        '  tools.http_fetch({text:"二"})\n'
        "]);\n"
        'return a + "|" + b;',
        [search, fetch],
        timeout_seconds=30,
    )
    elapsed = time.monotonic() - started
    assert "ok|ok" in out
    assert elapsed < 1.8, f"两个 1 秒的调用应当并行（实际 {elapsed:.1f} 秒）"


# --------------------------------------------------------------------------
# 5. 沙箱：没有文件系统／网络／定时器，也逃不出去
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        "return typeof process;",
        "return typeof require;",
        "return typeof fetch;",
        "return typeof setTimeout;",
        "return typeof Buffer;",
        "return typeof globalThis.process;",
    ],
)
def test_the_script_cannot_reach_the_outside_world(home, code):
    """脚本里拿不到进程、模块、网络、定时器。"""
    read = _fake_tool("read_file")
    out = codemode.run_script(code, [read], timeout_seconds=20)
    assert "undefined" in out, f"这段脚本竟然摸到了外面的东西：{out}"
    assert "脚本执行出错" not in out


@pytest.mark.parametrize(
    "code",
    [
        "return eval('1+1');",
        "return this.constructor.constructor('return process')();",
        "return ({}).constructor.constructor('return process')();",
        "return [].constructor.constructor('return process')();",
    ],
)
def test_the_script_cannot_build_a_function_to_escape(home, code):
    """代码生成被关掉：脚本构造不出新的函数，也逃不出沙箱。"""
    read = _fake_tool("read_file")
    out = codemode.run_script(code, [read], timeout_seconds=20)
    assert "脚本执行出错" in out, f"这段脚本竟然跑成了：{out}"
    assert "version" not in out, "它摸到了外面的进程对象"


# --------------------------------------------------------------------------
# 6. 跑飞了能收住
# --------------------------------------------------------------------------


def test_a_runaway_script_is_stopped(home):
    """死循环会被停掉，如实说超时（不把会话卡死）。"""
    read = _fake_tool("read_file")
    started = time.monotonic()
    out = codemode.run_script("while (true) {}", [read], timeout_seconds=6)
    elapsed = time.monotonic() - started
    assert "超时" in out
    assert elapsed < 20


def test_the_number_of_calls_is_capped(home):
    """脚本自己跑飞了也不能无限调工具。"""
    ran: list[str] = []
    read = _fake_tool("read_file", recorder=ran)
    out = codemode.run_script(
        "for (let i = 0; i < 50; i++) { await tools.read_file({text: String(i)}); }\n"
        "return 'done';",
        [read],
        timeout_seconds=30,
        max_calls=5,
    )
    assert "上限" in out
    assert len(ran) <= 6


def test_without_a_runtime_it_says_so(home, monkeypatch):
    """这台机器上没有能跑 JS 的运行时 → 如实说做不了（不假装能做）。"""
    monkeypatch.setattr(codemode, "launcher", lambda: None)
    out = codemode.run_script("return 1;", [_fake_tool("read_file")], timeout_seconds=5)
    assert "没有可用的 JavaScript 运行时" in out


def test_an_empty_catalog_says_so(home):
    """这一轮没有可编排的工具 → 如实说，别默默返回空。"""
    out = codemode.run_script("return 1;", [], timeout_seconds=5)
    assert "没有可以编排的工具" in out


# --------------------------------------------------------------------------
# 7. 图那一侧：绑得上，且不扩大授权面
# --------------------------------------------------------------------------


def _record_bound_tools(monkeypatch) -> list[list]:
    """把图里"建模型"这一步换成会记工具的假模型。

    图在真实模型路径上会调 `base.bind_tools(tools)`，那里才看得到
    "到底哪些工具被绑给了模型"。
    """
    from apcore.fake import ScriptedChatModel, _default_script

    seen: list[list] = []

    class _RecordingModel(ScriptedChatModel):
        def bind_tools(self, tools, **kwargs):  # noqa: ANN001,ANN201
            seen.append(list(tools))
            return self

    def fake_build(key: str):
        return _RecordingModel(model_key=key, script=_default_script())

    monkeypatch.setattr("apcore.graph.build_chat_model", fake_build)
    return seen


def _run_one_turn(home, monkeypatch, seen, **kwargs):
    """跑一轮（用离线假模型），把绑工具的过程记下来。"""
    from apcore.checkpoint.store import CheckpointStore
    from apcore.graph import run_task

    scratch = CheckpointStore(home / "state" / "s.db", "sqlite")
    try:
        run_task(
            "做点事",
            thread_id=kwargs.pop("thread_id", "cm-graph-1"),
            checkpointer=scratch.saver,
            snapshot=False,
            **kwargs,
        )
    finally:
        scratch.close()
    assert seen, "没看到模型绑工具的过程"
    return seen[-1]


def test_the_graph_binds_code_mode_with_this_round_tools_only(home, monkeypatch):
    """图里绑上编排工具；它能编排的就是这一轮已绑的那些工具。"""
    monkeypatch.setattr(codemode, "runtime_available", lambda: True)
    monkeypatch.setattr("apcore.graph.code_mode_enabled", lambda: True)
    seen = _record_bound_tools(monkeypatch)

    bound = _run_one_turn(
        home, monkeypatch, seen, tool_set="readonly_network"
    )
    names = [str(getattr(t, "name", "")) for t in bound]
    assert "code_mode" in names, "图里没绑上编排工具"

    # 编排工具的目录里只有这一轮已绑的工具（授权面不扩大）。
    code_tool = next(t for t in bound if getattr(t, "name", "") == "code_mode")
    description = str(getattr(code_tool, "description", "") or "")
    assert "tools.http_fetch" in description
    assert "tools.web_search" in description
    # 委派不开放给脚本（回报接不回来）。
    assert "tools.delegate_task" not in description


def test_the_graph_does_not_bind_code_mode_without_a_runtime(home, monkeypatch):
    """这台机器上没有 JS 运行时 → 不绑（模型看不到它，也不会白等）。"""
    monkeypatch.setattr(codemode, "runtime_available", lambda: False)
    monkeypatch.setattr("apcore.graph.code_mode_enabled", lambda: True)
    seen = _record_bound_tools(monkeypatch)

    bound = _run_one_turn(home, monkeypatch, seen, tool_set="readonly_network")
    names = [str(getattr(t, "name", "")) for t in bound]
    assert "code_mode" not in names


def test_the_graph_does_not_bind_code_mode_when_switched_off(home, monkeypatch):
    """开关关掉 → 不绑（退回普通工具调用）。"""
    monkeypatch.setattr(codemode, "runtime_available", lambda: True)
    monkeypatch.setattr("apcore.graph.code_mode_enabled", lambda: False)
    seen = _record_bound_tools(monkeypatch)

    bound = _run_one_turn(home, monkeypatch, seen, tool_set="readonly_network")
    names = [str(getattr(t, "name", "")) for t in bound]
    assert "code_mode" not in names
