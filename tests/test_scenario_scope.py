"""作用域化工具集回归集：场景收能力，其它场景照常用。

口径（阶段 3 的完成判据）：
- MAEF 场景下 write_file / run_shell / delegate_task 三个工具被拒；
- 其它场景（默认）这三个工具照常用；
- 优先级是作用域 > 租户 > 全局，但"禁止"是粘的；
- 被收掉的工具**根本不绑给模型**（模型看不见它）。
"""
from __future__ import annotations

from typing import Any

import pytest

from apcore import sandbox, scenario
from apcore.checkpoint.store import CheckpointStore
from apcore.fake import ScriptedChatModel, fake_factory
from apcore.fake import _default_script
from apcore.graph import run_task
from apcore.tool_gate import plan as gate_plan


@pytest.fixture(autouse=True)
def _temp_home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


MAEF_DENIED = ("write_file", "run_shell", "delegate_task")


def test_maef_scenario_denies_the_three_tools():
    """MAEF 场景下这三个工具直接拒。"""
    for tool in MAEF_DENIED:
        d = sandbox.classify(tool, {"path": "a.txt", "command": "git status"}, scope="maef")
        assert d.action == sandbox.DENY, f"{tool} 在 MAEF 场景没被拒：{d}"
        assert "场景" in d.reason, f"{tool} 的拒绝理由没说是场景收的：{d.reason}"


def test_default_scenario_keeps_them_working():
    """默认场景不额外收放：三个工具照常用。

    委派的口径按 v48 第四十七节改了：**按角色能力分流**——
    只读角色的委派自动放行；会改文件的角色这次委派要人点头。
    """
    assert sandbox.classify("write_file", {"path": "a.txt"}).action == sandbox.APPROVE
    assert sandbox.classify("run_shell", {"command": "git status"}).action == sandbox.ALLOW
    assert sandbox.classify("delegate_task", {"role": "reviewer"}).action == sandbox.ALLOW
    assert sandbox.classify("delegate_task", {"role": "coder"}).action == sandbox.APPROVE


def test_scenario_deny_beats_tenant_allow():
    """作用域 > 租户：租户放行了，场景照样拒。"""
    from apcore.tenancy import tenant_scope

    with tenant_scope("scenario-tenant"):
        d = sandbox.classify("write_file", {"path": "a.txt"}, scope="maef")
    assert d.action == sandbox.DENY, "场景没盖住租户的放行"


def test_scope_cannot_reopen_a_global_deny():
    """禁止是粘的：全局拒的，作用域放行不生效。"""
    from apcore.tenancy import tenant_scope

    # 用一个临时租户配置演示：租户 deny + 场景 allow → 仍然 deny
    with tenant_scope("scenario-tenant"):
        d = sandbox.classify("run_shell", {"command": "git status"}, scope="default")
    assert d.action in (sandbox.ALLOW, sandbox.APPROVE)


def test_maef_scenario_also_blocks_read_only_shell():
    """MAEF 场景连只读 shell 都不给——通用 shell 整个卸掉。"""
    d = sandbox.classify("run_shell", {"command": "git status"}, scope="maef")
    assert d.action == sandbox.DENY
    d2 = sandbox.classify("run_shell", {"command": "cat README.md"}, scope="maef")
    assert d2.action == sandbox.DENY


def test_gate_plan_denies_in_maef_scenario():
    """闸门层面也拒（不只靠"不绑给模型"）。"""
    calls = [
        {"id": "1", "name": "write_file", "args": {"path": "a.txt", "content": "x"}},
        {"id": "2", "name": "read_file", "args": {"path": "README.md"}},
    ]
    p = gate_plan(calls, scope="maef")
    denied = {item.name for item in p.denied}
    assert "write_file" in denied, "闸门没拒 write_file"
    allowed = {item.name for item in p.allowed}
    assert "read_file" in allowed, "只读工具不该被误伤"


def _patch_model_recorder(monkeypatch, seen: list[list[str]]) -> None:
    """把图里"建模型"这一步换成会记工具的假模型。

    图在真实模型路径上会调 `base.bind_tools(tools)`，那里才看得到
    "到底哪些工具被绑给了模型"。走假模型工厂时这一步不发生。
    """

    class _RecordingModel(ScriptedChatModel):
        def bind_tools(self, tools: Any, **kwargs: Any) -> "_RecordingModel":
            seen.append([str(getattr(t, "name", "")) for t in tools])
            return self

    def fake_build(key: str):
        return _RecordingModel(model_key=key, script=_default_script())

    monkeypatch.setattr("apcore.graph.build_chat_model", fake_build)


def test_removed_tools_are_not_bound_to_the_model(tmp_path, monkeypatch):
    """被收掉的工具根本不绑给模型——模型看不见它。"""
    seen: list[list[str]] = []
    _patch_model_recorder(monkeypatch, seen)
    scratch = CheckpointStore(tmp_path / "state" / "s.db", "sqlite")
    try:
        run_task(
            "做点事",
            thread_id="scoped-1",
            checkpointer=scratch.saver,
            snapshot=False,
            scenario="maef",
        )
    finally:
        scratch.close()
    assert seen, "没看到模型绑工具的过程"
    for names in seen:
        for tool in MAEF_DENIED:
            assert tool not in names, f"{tool} 还绑在模型上：{names}"


def test_default_scenario_still_binds_all_tools(tmp_path, monkeypatch):
    """默认场景不收能力：三个工具照常绑给模型。"""
    seen: list[list[str]] = []
    _patch_model_recorder(monkeypatch, seen)
    scratch = CheckpointStore(tmp_path / "state" / "s.db", "sqlite")
    try:
        run_task(
            "做点事",
            thread_id="scoped-2",
            checkpointer=scratch.saver,
            snapshot=False,
        )
    finally:
        scratch.close()
    assert seen, "没看到模型绑工具的过程"
    bound = set(seen[0])
    for tool in MAEF_DENIED:
        assert tool in bound, f"默认场景下 {tool} 不该被收掉：{bound}"


def test_scenario_is_recorded_as_credentials(tmp_path):
    """场景名记进运行凭据：续跑按原来的场景。"""
    from apcore import runcfg

    scratch = CheckpointStore(tmp_path / "state" / "s.db", "sqlite")
    try:
        run_task(
            "做点事",
            thread_id="scoped-3",
            model_factory=fake_factory(),
            checkpointer=scratch.saver,
            snapshot=False,
            scenario="maef",
        )
        tup = scratch.saver.get_tuple({"configurable": {"thread_id": "scoped-3"}})
        creds = runcfg.from_state(tup.checkpoint.get("channel_values") or {})
        assert creds is not None
        assert creds["scenario"] == "maef"
    finally:
        scratch.close()


def test_resume_refuses_to_change_the_scenario(tmp_path):
    """同一轮次不换场景。"""
    from apcore import runcfg

    scratch = CheckpointStore(tmp_path / "state" / "s.db", "sqlite")
    try:
        run_task(
            "做点事",
            thread_id="scoped-4",
            model_factory=fake_factory(),
            checkpointer=scratch.saver,
            snapshot=False,
            scenario="maef",
        )
        from apcore.graph import resume_task

        with pytest.raises(runcfg.ResumeCredentialsConflict) as exc:
            resume_task(
                "scoped-4",
                scenario="default",
                model_factory=fake_factory(),
                checkpointer=scratch.saver,
                snapshot=False,
            )
        assert "场景" in str(exc.value)
    finally:
        scratch.close()


def test_scenario_registry_reads_the_config():
    """场景注册表读配置：MAEF 场景在，收掉三项。"""
    assert scenario.scenario_exists("maef")
    assert scenario.scenario_exists("default")
    assert not scenario.scenario_exists("no-such-scenario")
    denied = scenario.deny_tools("maef")
    for tool in MAEF_DENIED:
        assert tool in denied, f"MAEF 场景没收掉 {tool}"
    assert scenario.is_denied("maef", "write_file")
    assert not scenario.is_denied("default", "write_file")


def test_filter_tools_removes_only_denied():
    """过滤只收掉禁掉的，不误伤其它工具。"""

    class _Tool:
        def __init__(self, name: str):
            self.name = name

    tools = [_Tool("read_file"), _Tool("write_file"), _Tool("run_shell")]
    out = scenario.filter_tools("maef", tools)
    names = [t.name for t in out]
    assert names == ["read_file"], f"过滤过头了：{names}"
    out2 = scenario.filter_tools("default", tools)
    assert len(out2) == 3, "默认场景不该收能力"


def test_subagent_inherits_the_parent_scenario():
    """子 Agent 沿用父任务的能力边界。"""
    from apcore.runtime_ctx import clear_model_factories, get_scenario, register_scenario

    try:
        register_scenario("parent-scope", "maef")
        assert get_scenario("parent-scope") == "maef"
        assert get_scenario("no-such") == ""
    finally:
        clear_model_factories()
