"""工具轮次按轮算 + 目标没达成就自己接着做。

守住两个口径：
1. **主人下一条指令，工具额度重新算**（不按整段对话累计）。
   累计的口径下，第一轮用完额度后，后面每一轮都只剩一次机会——
   表现出来就是"每做一步都得人推一下"。
2. **目标明确时，Agent 自己跑到做完**：一段额度用完自动开下一段；
   模型说"还没做完"或者目标自检说"没做完"，都自己接着做，不用人推。
"""
from __future__ import annotations

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from apcore.checkpoint.store import CheckpointStore
from apcore.fake import fake_factory
from apcore.graph import run_task


class _ScriptModel(BaseChatModel):
    """按脚本回话的假模型（带工具那一路）。"""

    script: list = []
    cursor: int = 0
    apcore_offline: bool = True

    @property
    def _llm_type(self) -> str:
        return "script-model"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001,ANN201
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001
        idx = min(self.cursor, len(self.script) - 1)
        msg = self.script[idx]
        object.__setattr__(self, "cursor", self.cursor + 1)
        return ChatResult(generations=[ChatGeneration(message=msg)])


class _VerdictModel(BaseChatModel):
    """不带工具那一路（目标自检用）：按脚本回一句话。"""

    script: list = []
    cursor: int = 0
    apcore_offline: bool = True

    @property
    def _llm_type(self) -> str:
        return "verdict-model"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001,ANN201
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001
        idx = min(self.cursor, len(self.script) - 1)
        msg = self.script[idx]
        object.__setattr__(self, "cursor", self.cursor + 1)
        return ChatResult(generations=[ChatGeneration(message=msg)])


def _dual_factory(tool_script: list, verdict_script: list):
    """带工具回工具脚本，不带工具回自检结论。"""

    def factory(key: str, with_tools: bool):
        if with_tools:
            return _ScriptModel(script=tool_script)
        return _VerdictModel(script=verdict_script)

    return factory


@pytest.fixture(autouse=True)
def _temp_home(tmp_path, monkeypatch):
    """测试不碰真实的 .agent 目录。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _script(steps: int) -> list[AIMessage]:
    """脚本：先连着做 `steps` 步工具调用，再给一句收尾的话。"""
    out: list[AIMessage] = []
    for i in range(steps):
        out.append(
            AIMessage(
                content=f"第 {i + 1} 步",
                tool_calls=[
                    {"name": "read_file", "args": {"path": "README.md"}, "id": f"call_{i}"}
                ],
            )
        )
    out.append(AIMessage(content="做完了。"))
    return out


def _tool_calls(state: dict) -> int:
    return sum(1 for m in state.get("messages", []) if isinstance(m, ToolMessage))


def _tool_step(i: int) -> AIMessage:
    return AIMessage(
        content=f"第 {i + 1} 步",
        tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": f"call_{i}"}],
    )


def test_one_instruction_can_loop_past_the_old_cap(tmp_path):
    """一条指令内连着做 8 步（旧上限只有 5），要能一口气做完。"""
    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        state = run_task(
            "写一个页面",
            thread_id="t1",
            force_model="m27",
            model_factory=fake_factory(_script(8)),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        assert _tool_calls(state) == 8, "工具调用只跑了 %s 次" % _tool_calls(state)
        assert int(state.get("turn_rounds", 0)) == 8
        assert int(state.get("tool_rounds", 0)) == 8
        assert state.get("done") is True
    finally:
        scratch.close()


def test_a_new_instruction_resets_the_turn_counter(tmp_path):
    """主人再下一条指令 → 本轮额度重新算（总数继续累计）。"""
    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        first = run_task(
            "第一步",
            thread_id="t1",
            force_model="m27",
            model_factory=fake_factory(_script(2)),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        assert int(first.get("turn_rounds", 0)) == 2
        assert int(first.get("tool_rounds", 0)) == 2

        second = run_task(
            "继续",
            thread_id="t1",
            force_model="m27",
            model_factory=fake_factory(_script(2)),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        # 本轮重新算：还是 2，不是 4
        assert int(second.get("turn_rounds", 0)) == 2, (
            "本轮计数没有重置：%s" % second.get("turn_rounds")
        )
        # 总数继续累计（能看出这一条对话一共做了多少次）
        assert int(second.get("tool_rounds", 0)) == 4
    finally:
        scratch.close()


def test_a_segment_cap_opens_the_next_segment(tmp_path, monkeypatch):
    """一段额度用完不收尾：自动开下一段，接着做。"""
    import apcore.graph as graph_mod

    monkeypatch.setattr(graph_mod, "tool_cap", lambda: 2)
    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        state = run_task(
            "写一个页面",
            thread_id="t1",
            force_model="m27",
            model_factory=fake_factory(_script(8)),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        assert _tool_calls(state) == 8, "一段用完就停了，没有自动接上"
        assert int(state.get("segments", 0)) >= 3
        # 开下一段不占"自动续跑"的额度（额度只留给模型自己说还没做完）
        assert int(state.get("auto_continues", 0)) == 0
        assert state.get("done") is True
    finally:
        scratch.close()


def test_the_total_cap_still_stops_a_runaway_turn(tmp_path, monkeypatch):
    """一条指令的总量到线才收尾（安全阀，不让它自己转个不停）。"""
    import apcore.graph as graph_mod

    monkeypatch.setattr(graph_mod, "turn_round_cap", lambda: 3)
    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        state = run_task(
            "写一个页面",
            thread_id="t1",
            force_model="m27",
            model_factory=fake_factory(_script(8)),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        assert _tool_calls(state) == 3, "总量上限没有生效"
        assert state.get("done") is True
    finally:
        scratch.close()


def test_the_agent_keeps_going_when_it_says_not_done(tmp_path):
    """模型说"还没做完"（写了【继续】）→ 自己接着做，不用人推。"""
    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        script = [
            _tool_step(0),
            _tool_step(1),
            AIMessage(content="还没做完，接着做。【继续】"),
            _tool_step(2),
            _tool_step(3),
            AIMessage(content="这次真做完了。"),
        ]
        state = run_task(
            "写一个页面",
            thread_id="t1",
            force_model="m27",
            model_factory=_dual_factory(script, [AIMessage(content="【达成】目标已达成")]),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        assert _tool_calls(state) == 4, "模型说还没做完，Agent 却停下来了"
        assert int(state.get("auto_continues", 0)) >= 1
        assert state.get("done") is True
    finally:
        scratch.close()


def test_it_stops_and_asks_when_a_human_decision_is_needed(tmp_path):
    """模型说"要人来拍板"（【待批】）→ 停下来问人，不自己转个不停。"""
    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        script = [
            _tool_step(0),
            AIMessage(content="我需要知道用哪个配色方案，你定一下。【待批】"),
            _tool_step(1),
        ]
        state = run_task(
            "写一个页面",
            thread_id="t1",
            force_model="m27",
            model_factory=_dual_factory(script, [AIMessage(content="【继续】还差点什么")]),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        assert _tool_calls(state) == 1, "要人拍板的时候不该自己接着往下做"
        assert state.get("done") is True
        assert int(state.get("auto_continues", 0)) == 0
    finally:
        scratch.close()


def test_the_goal_check_can_send_it_back_to_work(tmp_path):
    """目标自检说"还没做完" → 自己接着做（不用人推）。"""
    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        script = [
            _tool_step(0),
            _tool_step(1),
            AIMessage(content="我做完了。"),
            _tool_step(2),
            AIMessage(content="这次真做完了。"),
        ]
        verdicts = [
            AIMessage(content="【继续】还差一步没做完。"),
            AIMessage(content="【达成】目标已达成。"),
        ]
        state = run_task(
            "写一个页面",
            thread_id="t1",
            force_model="m27",
            model_factory=_dual_factory(script, verdicts),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        assert _tool_calls(state) == 3, "自检说没做完，Agent 却停下来了"
        assert int(state.get("auto_continues", 0)) >= 1
        assert state.get("done") is True
    finally:
        scratch.close()


def test_the_goal_is_told_to_the_model(tmp_path):
    """目标要真的送到模型面前（不然它不知道什么才叫"做完"）。"""
    seen: list = []

    class _Capture(_ScriptModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001
            seen.append(messages)
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        def factory(key: str, with_tools: bool):
            return _Capture(script=[AIMessage(content="做完了。")])

        run_task(
            "把广州马拉松页面写好并验证",
            thread_id="t1",
            force_model="m27",
            model_factory=factory,
            checkpointer=scratch.saver,
            snapshot=False,
        )
        assert seen, "模型一次都没被调用"
        blob = "\n".join(
            str(getattr(m, "content", "")) for m in (seen[0] or [])
        )
        assert "把广州马拉松页面写好并验证" in blob, "目标没送到模型面前"
    finally:
        scratch.close()


def test_the_model_is_told_how_much_budget_is_left(tmp_path):
    """额度实况要送到模型面前。

    实测踩过的坑：模型看不见计数器，额度还剩一大截它却以为"没额度了"，
    写一句「需要更多额度」就停下。有了实况它自己就知道还能不能接着做。
    """
    seen: list = []

    class _Capture(_ScriptModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001
            seen.append(messages)
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        def factory(key: str, with_tools: bool):
            return _Capture(script=[AIMessage(content="做完了。")])

        run_task(
            "写一个页面",
            thread_id="t1",
            force_model="m27",
            model_factory=factory,
            checkpointer=scratch.saver,
            snapshot=False,
        )
        blob = "\n".join(
            str(getattr(m, "content", "")) for m in (seen[0] or [])
        )
        assert "额度实况" in blob, "额度实况没送到模型面前"
    finally:
        scratch.close()


def test_default_caps_are_unlimited():
    """默认**不设限**（所有者 2026-12-15 定的口径，契约 v38 第三十八节）。

    0 或负数 = 不设限；返回 None 就是"没有上限"。
    """
    from apcore.settings import auto_continue_cap, tool_cap, turn_round_cap

    assert tool_cap() is None
    assert turn_round_cap() is None
    assert auto_continue_cap() is None


def test_a_zero_or_negative_limit_means_unlimited(monkeypatch):
    """配成 0 或 -1 都算"不设限"；配成正数就是那个上限。"""
    from apcore import settings

    monkeypatch.setattr(settings, "limits", lambda: {"max_tool_iterations": 0})
    assert settings.tool_cap() is None
    monkeypatch.setattr(settings, "limits", lambda: {"max_tool_iterations": -1})
    assert settings.tool_cap() is None
    monkeypatch.setattr(settings, "limits", lambda: {"max_tool_iterations": 7})
    assert settings.tool_cap() == 7


def test_the_step_budget_follows_the_cap_when_one_is_set(monkeypatch):
    """上限设了，图的步数预算要跟着放大（否则先撞步数上限）。"""
    from apcore import settings

    monkeypatch.setattr(
        settings, "limits", lambda: {"max_tool_rounds_per_turn": 20}
    )
    assert settings.recursion_budget() >= 20 * 3
    # 不设限时给的是跑飞保护值（不是 0，也不是无限）。
    monkeypatch.setattr(settings, "limits", lambda: {"max_tool_rounds_per_turn": 0})
    assert settings.recursion_budget() == settings.RUNAWAY_STEP_GUARD


def test_web_console_second_message_resets_the_counter(tmp_path, monkeypatch):
    """网页上再发一条消息 → 本轮额度重新算（真实 HTTP 路径）。"""
    import time

    from starlette.testclient import TestClient

    from apcore import contract, tenancy
    from apcore.api import app
    from apcore.fake import fake_factory as real_factory
    from apcore.tenancy import Tenant, TokenSpec

    monkeypatch.setenv("AP_TEST_TOKEN_A", "token-a")

    def _tenants():
        return {
            "t-a": Tenant(
                id="t-a",
                name="A 组",
                home=tmp_path / "a",
                scopes=contract.SCOPES,
                tokens=(TokenSpec(env="AP_TEST_TOKEN_A", principal="svc-a"),),
                auth_required=True,
            )
        }

    monkeypatch.setattr(tenancy, "load_tenants", _tenants)
    # 离线假模型：每轮连着做两步再收尾（跟真实网页路径一样）
    monkeypatch.setattr(
        "apcore.fake.fake_factory",
        lambda script=None: real_factory(_script(2)),
    )

    headers = {"Authorization": "Bearer token-a", "X-Ap-Tenant": "t-a"}
    with TestClient(app) as tc:
        for _ in range(2):
            r = tc.post(
                "/v1/runs",
                json={"task": "继续做", "thread_id": "web-1", "dry": True},
                headers=headers,
            )
            assert r.status_code == 200, r.text
            assert r.json()["thread_id"] == "web-1"
            # 等这一轮跑完再发下一条（跟人用网页的节奏一样）
            for _ in range(200):
                run = tc.get("/v1/runs/web-1", headers=headers)
                if run.status_code == 200 and run.json().get("status") == "done":
                    break
                time.sleep(0.1)

        state: dict = {}
        for _ in range(100):
            r = tc.get("/v1/threads/web-1", headers=headers)
            if r.status_code == 200:
                state = r.json()
                if int(state.get("tool_rounds", 0)) >= 4:
                    break
            time.sleep(0.1)

    assert int(state.get("tool_rounds", 0)) == 4, state.get("tool_rounds")
    assert int(state.get("turn_rounds", 0)) == 2, (
        "网页上再发一条消息，本轮计数没有重置：%s" % state.get("turn_rounds")
    )
    # 上限字段：0 = 不设限（默认口径，契约 v38 第三十八节）。
    assert int(state.get("tool_cap", 0)) == 0
    assert int(state.get("turn_round_cap", 0)) == 0
