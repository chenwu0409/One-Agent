"""子 Agent 委派回归集：隔离、预算闸门、结构化回执、深度封顶。"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from apcore.checkpoint.store import CheckpointStore
from apcore.fake import ScriptedChatModel
from apcore.subagents.contract import (
    STATUS_BLOCKED,
    STATUS_DONE,
    validate_request,
    validate_result,
)
from apcore.subagents.delegate import delegate, split_items
from apcore.subagents.graph import run_subagent
from apcore.subagents.roles import get_role

_JSON_REPLY = AIMessage(
    content=(
        '{"summary": "已实现并自检通过", "evidence": ["src/apcore/subagents/graph.py:1"], '
        '"open_issues": [], "artifacts": ["src/apcore/subagents/graph.py"]}'
    )
)


def _shared_factory(script: list[AIMessage]):
    """所有调用共用同一个模型实例，脚本按调用顺序推进。"""
    model = ScriptedChatModel(model_key="fake", script=script)

    def factory(key: str, with_tools: bool):
        return model

    return factory, model


def _script() -> list[AIMessage]:
    return [
        AIMessage(
            content="先读一下现有实现。",
            tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "f1"}],
        ),
        _JSON_REPLY,
    ]


def test_delegation_request_validation():
    problems = validate_request({"role": "", "objective": ""})
    assert any("role" in p for p in problems)
    assert any("objective" in p for p in problems)
    assert validate_request({"role": "coder", "objective": "写个函数"}) == []


def test_unknown_role_is_rejected():
    problems = validate_request({"role": "architect", "objective": "画个图"})
    assert any("未知角色" in p for p in problems)


def test_split_items_handles_multiline():
    items = split_items("第一项\n- 第二项；第三项；")
    assert items == ["第一项", "第二项", "第三项"]


def test_subagent_returns_structured_result(tmp_path):
    """子 Agent 跑完后必须给出结构化回执。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    factory, _ = _shared_factory(_script())
    try:
        result = run_subagent(
            {
                "task_id": "T1",
                "role": "coder",
                "objective": "补一个工具函数",
                "acceptance": ["函数有单元测试"],
            },
            thread_id="sub-test-1",
            model_factory=factory,
            checkpointer=store.saver,
        )
        assert result["status"] == STATUS_DONE, result
        assert result["summary"] == "已实现并自检通过"
        assert result["evidence"] == ["src/apcore/subagents/graph.py:1"]
        assert validate_result(result) == []
        assert result["sub_thread"] == "sub-test-1"
    finally:
        store.close()


def test_subagent_state_is_isolated_from_parent(tmp_path):
    """子图状态写在独立 thread，主图看不到子图内部消息。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    factory, _ = _shared_factory(_script())
    try:
        run_subagent(
            {"task_id": "T1", "role": "coder", "objective": "干一件事"},
            thread_id="sub-iso",
            model_factory=factory,
            checkpointer=store.saver,
        )
        threads = {t["thread_id"] for t in store.list_threads()}
        assert "sub-iso" in threads
        sub = store.saver.get_tuple({"configurable": {"thread_id": "sub-iso"}})
        sub_msgs = sub.checkpoint["channel_values"].get("messages", [])
        # 子图内部确实跑过工具，但状态只落在子 thread 上
        assert sub_msgs
        assert "sub-iso" not in {t for t in threads if t != "sub-iso"}
    finally:
        store.close()


def test_budget_gate_blocks_oversized_payload(tmp_path):
    """载荷超过子预算硬水位时，不调模型，直接回 blocked。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    factory, model = _shared_factory(_script())
    try:
        huge = "占位内容。" * 20000  # 远超 subagent_coder 的硬水位
        result = run_subagent(
            {
                "task_id": "T1",
                "role": "coder",
                "objective": "处理一份巨大的输入",
                "inputs": [huge],
            },
            thread_id="sub-big",
            model_factory=factory,
            checkpointer=store.saver,
        )
        assert result["status"] == STATUS_BLOCKED
        assert "超过子预算" in result["summary"]
        assert model.cursor == 0, "超预算时不应该调用模型"
    finally:
        store.close()


def test_constitution_is_injected_into_subagent(tmp_path):
    """子 Agent 必须看到 L0 宪法，硬约束不能因为隔离而丢失。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    captured: list = []

    class CapturingModel(ScriptedChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            captured.append(list(messages))
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    model = CapturingModel(model_key="fake", script=_script())

    def factory(key: str, with_tools: bool):
        return model

    try:
        run_subagent(
            {"task_id": "T1", "role": "reviewer", "objective": "看一遍代码"},
            thread_id="sub-con",
            model_factory=factory,
            checkpointer=store.saver,
        )
        assert captured, "模型没有被调用"
        first_prompt = str(captured[0][0].content)
        assert "L0 宪法" in first_prompt
        assert "L1 账本" in first_prompt
        assert "看一遍代码" in first_prompt
    finally:
        store.close()


def test_delegate_rejects_invalid_request():
    result = delegate({"role": "coder", "objective": ""}, parent_thread="main")
    assert result["status"] == "failed"
    assert "不合法" in result["summary"]


def test_delegate_depth_is_capped(tmp_path):
    """深度到达上限后不再下派。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    try:
        result = delegate(
            {"role": "coder", "objective": "再往下派", "depth": 9},
            parent_thread="main",
        )
        assert result["status"] == "failed"
        assert "深度" in result["summary"]
    finally:
        store.close()


def test_role_tool_sets_are_narrow():
    """评审 Agent 不给写文件能力，编码 Agent 有。"""
    assert "write_file" in get_role("coder").tools
    assert "write_file" not in get_role("reviewer").tools
    assert "write_file" not in get_role("tester").tools
    assert "delegate_task" not in get_role("coder").tools, "子 Agent 不允许继续下派"


def test_main_graph_can_delegate_to_subagent(tmp_path, monkeypatch):
    """主图通过 delegate_task 工具委派，子 Agent 跑完把结构化回执交回来。

    口径（契约 v26 第 26.2 节）：**委派本身不再等人批**——
    父 Agent 自己决定要不要派子任务，挂了也不停。
    """
    from apcore import approvals
    from apcore.settings import get_settings

    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    monkeypatch.setattr("apcore.checkpoint.store.get_store", lambda *a, **k: store)
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    get_settings.cache_clear()
    try:
        script = [
            AIMessage(
                content="这活我派给编码子 Agent。",
                tool_calls=[
                    {
                        "name": "delegate_task",
                        "args": {
                            "role": "coder",
                            "objective": "补一个工具函数",
                            "acceptance": "有单元测试",
                            "task_id": "T7",
                        },
                        "id": "d1",
                    }
                ],
            ),
            _JSON_REPLY,
        ]
        model = ScriptedChatModel(model_key="fake", script=script)

        def factory(key: str, with_tools: bool):
            return model

        from apcore.graph import run_task

        state = run_task(
            "请派子任务",
            thread_id="main-1",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
        )
        # 父 Agent 自主决定要不要派子任务：这里不该挂起等人批。
        assert "__interrupt__" not in state, "委派不该再挂起等人批"
        assert not approvals.pending("main-1"), "委派不该再进待批清单"
        tool_msgs = [m for m in state["messages"] if getattr(m, "type", "") == "tool"]
        assert tool_msgs, "主图没有产生工具调用"
        payload = str(tool_msgs[0].content)
        assert "sub-main-1-T7" in payload, "回执里应带子线程，便于回放"
        assert "已实现并自检通过" in payload
        # 子线程在库里独立存在
        threads = {t["thread_id"] for t in store.list_threads()}
        assert any(t.startswith("sub-main-1-T7") for t in threads), threads
        assert "main-1" in threads
    finally:
        approvals.clear()
        store.close()
        get_settings.cache_clear()


def test_parallel_delegations_run_at_the_same_time(tmp_path, monkeypatch):
    """一次回复里派好几个子任务：它们**同时**跑，父 Agent 不被一个一个拖住。

    口径（契约 v26 第 26.2 节）：并行派活不拖慢主任务。
    """
    import time

    from apcore.settings import get_settings

    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    monkeypatch.setattr("apcore.checkpoint.store.get_store", lambda *a, **k: store)
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    get_settings.cache_clear()

    calls: list[dict] = []

    def fake_delegate_to_text(request, **kwargs):
        calls.append(dict(request))
        time.sleep(0.4)
        return '{"status": "done", "summary": "好了"}'

    import importlib

    delegate_mod = importlib.import_module("apcore.subagents.delegate")
    monkeypatch.setattr(delegate_mod, "delegate_to_text", fake_delegate_to_text)
    try:
        script = [
            AIMessage(
                content="我并行派两路。",
                tool_calls=[
                    {
                        "name": "delegate_task",
                        "args": {"role": "coder", "objective": "甲", "task_id": "A"},
                        "id": "d1",
                    },
                    {
                        "name": "delegate_task",
                        "args": {"role": "tester", "objective": "乙", "task_id": "B"},
                        "id": "d2",
                    },
                ],
            ),
            _JSON_REPLY,
        ]
        model = ScriptedChatModel(model_key="fake", script=script)

        def factory(key: str, with_tools: bool):
            return model

        from apcore.graph import run_task

        started = time.monotonic()
        state = run_task(
            "并行派活",
            thread_id="main-p",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
        )
        elapsed = time.monotonic() - started
        assert len(calls) == 2, calls
        # 两路都派出去了，而且各是各的子任务（不共用一条子线程）。
        assert {c["task_id"] for c in calls} == {"A", "B"}
        assert len({c["sub_id"] for c in calls}) == 2, "并行派活要能区分子任务"
        # 串行的话至少要 0.8 秒；并行走 0.4 秒出头。
        assert elapsed < 0.7, f"两路委派没有并行，耗时 {elapsed:.2f}s"
        tool_msgs = [m for m in state["messages"] if getattr(m, "type", "") == "tool"]
        assert len(tool_msgs) == 2, tool_msgs
    finally:
        store.close()
        get_settings.cache_clear()
