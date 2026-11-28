"""工具轮次按轮算：一条指令要能自己连着做下去。

守住的正是这个口径：**主人下一条指令，工具额度重新算**。
按整段对话累计的口径下，第一轮用完额度后，后面每一轮都只剩一次机会——
表现出来就是"每做一步都得人推一下"（网页上写一个页面，来回推了十几次）。
"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from apcore.checkpoint.store import CheckpointStore
from apcore.fake import fake_factory
from apcore.graph import run_task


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


def test_the_cap_still_stops_a_runaway_turn(tmp_path, monkeypatch):
    """上限仍然是安全阀：用完就收尾，不无限跑。"""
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
        assert _tool_calls(state) == 2, "上限没有生效"
        assert int(state.get("turn_rounds", 0)) == 2
        assert state.get("done") is True
    finally:
        scratch.close()


def test_default_budget_is_big_enough_for_one_page_of_work():
    """默认额度要够写一个页面（装环境、写文件、开浏览器验证都放得下）。"""
    from apcore.settings import recursion_budget, tool_cap

    assert tool_cap() >= 10
    # 图的步数预算要跟着额度走，不然会先撞步数上限而不是工具轮次上限
    assert recursion_budget() >= tool_cap() * 3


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
    assert int(state.get("tool_cap", 0)) >= 10
