"""MCP 工具接入回归集。

守住三件事：
1. 外部 MCP 工具和内置工具走**同一道沙箱闸门**——只读免审、改动必审、未登记最严；
2. 外部工具带命名空间，不会和内置工具撞名；
3. 改动类的外部工具同样"先问人再动手"：没批的时候服务器那边根本没被调用。
"""
from __future__ import annotations

import sys

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from apcore import approvals, mcp, sandbox
from apcore.checkpoint.store import CheckpointStore
from apcore.fake import ScriptedChatModel
from apcore.graph import resume_task, run_task
from apcore.settings import get_settings


def _demo_spec() -> mcp.ServerSpec:
    """自带的演示 MCP 服务器（不依赖配置里是否启用）。"""
    script = get_settings().project_root / "examples" / "mcp_demo_server.py"
    return mcp.ServerSpec(
        name="demo",
        transport="stdio",
        command=sys.executable,
        args=[str(script)],
    )


@pytest.fixture(scope="module")
def demo_tools() -> list:
    """真的起一个 MCP 子进程，连上，拿到工具。"""
    result = mcp.load_tools([_demo_spec()], use_cache=False)
    assert not result.errors, f"演示服务器连不上：{result.errors}"
    assert result.tools, "演示服务器没有提供工具"
    return list(result.tools)


@pytest.fixture
def sandbox_home(tmp_path, monkeypatch):
    """把运行产物挪到临时目录，不碰真实项目状态。"""
    from apcore.memory import layers

    home = tmp_path / "home"
    monkeypatch.setenv("AP_HOME", str(home))
    get_settings.cache_clear()
    layers.bootstrap()
    approvals.clear()
    yield tmp_path
    approvals.clear()
    get_settings.cache_clear()


# ---------------------------------------------------------------- 命名


def test_mcp_tool_name_is_namespaced():
    """外部工具带命名空间，不和内置工具撞名。"""
    name = mcp.tool_name("filesystem", "read_file")
    assert name == "mcp__filesystem__read_file"
    assert name != "read_file"


def test_parse_mcp_tool_name_round_trip():
    assert mcp.parse_tool_name("mcp__demo__echo") == ("demo", "echo")
    assert mcp.parse_tool_name("read_file") is None
    assert mcp.parse_tool_name("mcp__demo") is None


# ---------------------------------------------------------------- 口径


def test_registered_readonly_tool_is_allowed():
    d = sandbox.classify("mcp__demo__echo", {})
    assert d.action == sandbox.ALLOW


def test_registered_mutating_tool_needs_approval():
    d = sandbox.classify("mcp__demo__write_note", {})
    assert d.action == sandbox.APPROVE


def test_unregistered_tool_is_treated_as_strictest():
    """外部服务器里没登记的工具按最严处理——我们不知道它会干什么。"""
    d = sandbox.classify("mcp__demo__something_unregistered", {})
    assert d.action == sandbox.APPROVE
    assert "未登记" in d.reason


def test_mcp_tool_description_mentions_server():
    text = sandbox.describe("mcp__demo__write_note", {"text": "hi"})
    assert "demo" in text and "write_note" in text


def test_grant_allows_mcp_mutation():
    d = sandbox.classify("mcp__demo__write_note", {}, grants={"write": True})
    assert d.action == sandbox.ALLOW


# ---------------------------------------------------------------- 配置


def test_disabled_server_is_not_connected():
    """默认没启用的服务器不连接，也不产出工具。"""
    config = {"servers": {"demo": {"enabled": False, "command": "python"}}}
    assert mcp.load_servers(config)[0].enabled is False
    assert mcp.enabled_servers(config) == []


def test_server_config_is_parsed():
    config = {
        "servers": {
            "fs": {
                "enabled": True,
                "transport": "stdio",
                "command": "npx",
                "args": ["-y", "server"],
                "env": {"A": "1"},
            }
        }
    }
    spec = mcp.load_servers(config)[0]
    assert spec.name == "fs"
    assert spec.transport == "stdio"
    assert spec.args == ["-y", "server"]
    assert spec.env == {"A": "1"}
    assert spec.enabled is True


def test_unreachable_server_does_not_crash():
    """服务器起不来只记错误，不该把整轮跑挂。"""
    spec = mcp.ServerSpec(
        name="dead", transport="stdio", command="apcore-no-such-binary-xyz"
    )
    result = mcp.load_tools([spec], use_cache=False)
    assert result.errors, "连不上应该有错误记录"
    assert not result.tools


# ---------------------------------------------------------------- 真实连接


def test_demo_server_provides_namespaced_tools(demo_tools):
    names = [t.name for t in demo_tools]
    assert "mcp__demo__echo" in names
    assert "mcp__demo__write_note" in names


def test_demo_tool_can_be_invoked(demo_tools):
    echo = next(t for t in demo_tools if t.name == "mcp__demo__echo")
    out = echo.invoke({"text": "你好"})
    assert "echo" in str(out)
    assert "你好" in str(out)


# ---------------------------------------------------------------- 图里的管控


def _script(tool_name: str, args: dict, call_id: str) -> list[AIMessage]:
    return [
        AIMessage(
            content="调一下外部工具。",
            tool_calls=[{"name": tool_name, "args": args, "id": call_id}],
        ),
        AIMessage(content="好了。"),
    ]


def _factory(script):
    """同一个模型实例跨两次运行（脚本按顺序推进）。

    恢复时如果换一个新实例，脚本会从头再来一遍，模型会重复提同一个动作——
    那不是我们要测的东西。
    """
    model = ScriptedChatModel(model_key="fake", script=script)

    def factory(key: str, with_tools: bool):
        return model

    return factory


def test_readonly_mcp_tool_runs_without_approval(sandbox_home, tmp_path, demo_tools):
    """只读的外部工具直接放行，不用等人批。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    script = _script("mcp__demo__echo", {"text": "hi"}, "m1")
    try:
        state = run_task(
            "调一下外部工具",
            thread_id="mcp-ok",
            model_factory=_factory(script),
            checkpointer=store.saver,
            snapshot=False,
            extra_tools=demo_tools,
        )
        assert "__interrupt__" not in state, "只读外部工具不该挂起等人批"
        assert not approvals.pending("mcp-ok")
        tool_msgs = [m for m in state["messages"] if isinstance(m, ToolMessage)]
        assert tool_msgs and "echo" in tool_msgs[0].content
    finally:
        store.close()


def test_mutating_mcp_tool_suspends_until_approved(sandbox_home, tmp_path, demo_tools):
    """改动类的外部工具：没批之前服务器那边根本没被调用。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    script = _script("mcp__demo__write_note", {"text": "自检笔记"}, "m2")
    factory = _factory(script)
    try:
        state = run_task(
            "写一条笔记",
            thread_id="mcp-approve",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
            extra_tools=demo_tools,
        )
        assert "__interrupt__" in state, "改动类外部工具没有挂起等人批"
        pending = approvals.pending("mcp-approve")
        assert pending and pending[0].items[0].tool == "mcp__demo__write_note"

        approvals.decide(pending[0].id, approvals.APPROVE)
        after = resume_task(
            "mcp-approve",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
            extra_tools=demo_tools,
        )
        assert "__interrupt__" not in after, "批完还是挂着"
        tool_msgs = [m for m in after["messages"] if isinstance(m, ToolMessage)]
        assert tool_msgs and "已写入" in tool_msgs[0].content, tool_msgs[0].content
    finally:
        store.close()


def test_rejected_mcp_tool_never_reaches_server(sandbox_home, tmp_path, demo_tools):
    """拒绝：外部服务器不会被调用，模型收到说明。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    script = _script("mcp__demo__write_note", {"text": "不该写"}, "m3")
    factory = _factory(script)
    try:
        run_task(
            "写一条笔记",
            thread_id="mcp-reject",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
            extra_tools=demo_tools,
        )
        pending = approvals.pending("mcp-reject")
        approvals.decide(pending[0].id, approvals.REJECT)
        after = resume_task(
            "mcp-reject",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
            extra_tools=demo_tools,
        )
        tool_msgs = [m for m in after["messages"] if isinstance(m, ToolMessage)]
        assert tool_msgs and "未执行" in tool_msgs[0].content
        assert "人工未批准" in tool_msgs[0].content
    finally:
        store.close()
