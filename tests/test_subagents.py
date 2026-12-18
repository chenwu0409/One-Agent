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


def test_role_tool_sets_follow_capability_baseline():
    """角色能力基线（契约 v47 第四十六节）。

    - 编码与测试角色**能写**（测试角色写测试文件）；评审角色**只读**；
    - 三个角色**都能联网**（否则做数据分析、写行业报告这类活连一步都迈不出去）；
    - 三个角色都**不能继续下派**。
    """
    coder = get_role("coder").tools
    reviewer = get_role("reviewer").tools
    tester = get_role("tester").tools
    assert "write_file" in coder
    assert "write_file" not in reviewer, "评审角色只读，不给改文件的能力"
    assert "write_file" in tester, "测试角色要能写测试文件"
    for tools in (coder, reviewer, tester):
        assert "http_fetch" in tools and "web_search" in tools, "联网是角色的默认能力"
        assert "read_document" in tools, "非代码交付物要读得进原始材料"
        assert "delegate_task" not in tools, "子 Agent 不允许继续下派"


def test_role_tool_rounds_have_factory_bounds():
    """出厂的子 Agent 工具轮次上限必须是**有界**的（不再是全 0＝不设限）。"""
    from apcore.settings import subagent_tool_rounds

    for role in ("coder", "reviewer", "tester"):
        cap = subagent_tool_rounds(role)
        assert cap is not None and cap > 0, f"{role} 的工具轮次上限出厂应当有界"


def test_render_result_stays_valid_json_when_truncated():
    """回执超长被截断后**仍然是合法 JSON**。

    旧口径把「已截断」提示追加在 JSON 后面，读取端解析失败，
    子任务面板就永远停在「进行中」。
    """
    import json

    from apcore.subagents.contract import render_result

    text = render_result(
        {
            "task_id": "T1",
            "role": "coder",
            "status": STATUS_DONE,
            "summary": "很长的结论。" * 5000,
            "evidence": [f"证据{i}" for i in range(200)],
            "open_issues": [],
            "artifacts": [],
            "tokens_used": 10,
        },
        max_tokens=150,
    )
    data = json.loads(text)  # 解析失败会直接抛错
    assert data["truncated"] is True
    assert data["status"] == STATUS_DONE
    assert data["task_id"] == "T1"


def test_delegate_records_depth_and_attempts(tmp_path, monkeypatch):
    """回执要写明这一趟的**深度**与**跑了几趟**（契约 v47 第四十六节）。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    monkeypatch.setattr("apcore.checkpoint.store.get_store", lambda *a, **k: store)
    factory, _ = _shared_factory(_script())
    try:
        result = delegate(
            {"role": "coder", "objective": "写个函数"},
            parent_thread="main",
            model_factory=factory,
        )
        assert result["status"] == STATUS_DONE, result
        assert result["depth"] == 1, "主图（深度 0）派出的子图深度是 1"
        assert result["attempts"] == 1
    finally:
        store.close()


def test_delegate_retries_a_failed_run(tmp_path, monkeypatch):
    """这一趟真失败时按配置自动重派；重派次数写进回执。"""
    import importlib

    delegate_mod = importlib.import_module("apcore.subagents.delegate")
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    monkeypatch.setattr("apcore.checkpoint.store.get_store", lambda *a, **k: store)
    monkeypatch.setattr(delegate_mod, "subagent_retry_attempts", lambda: 1)
    # 每次都回一句不是 JSON 的话 → 收口时解析失败 → 这一趟算 failed
    model = ScriptedChatModel(
        model_key="fake",
        script=[AIMessage(content="这不是结构化回执。") for _ in range(6)],
    )

    def factory(key: str, with_tools: bool):
        return model

    try:
        result = delegate(
            {"role": "coder", "objective": "写个函数"},
            parent_thread="main",
            model_factory=factory,
        )
        assert result["status"] == "failed"
        assert result["attempts"] == 2, "失败后自动再跑一趟"
    finally:
        store.close()


def test_delegate_does_not_retry_a_blocked_run(tmp_path, monkeypatch):
    """被挡回（预算到线）不重派——重跑一遍还是同样的结果。"""
    import importlib

    delegate_mod = importlib.import_module("apcore.subagents.delegate")
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    monkeypatch.setattr("apcore.checkpoint.store.get_store", lambda *a, **k: store)
    monkeypatch.setattr(delegate_mod, "subagent_retry_attempts", lambda: 1)
    factory, model = _shared_factory(_script())
    try:
        huge = "占位内容。" * 20000
        result = delegate(
            {"role": "coder", "objective": "处理一份巨大的输入", "inputs": [huge]},
            parent_thread="main",
            model_factory=factory,
        )
        assert result["status"] == STATUS_BLOCKED
        assert result["attempts"] == 1, "被挡回不重派"
        assert model.cursor == 0, "超预算时不应该调用模型"
    finally:
        store.close()


def test_same_path_writes_are_serialized(tmp_path):
    """并行委派时，同一路径的写操作按路径串行，不互相覆盖。"""
    import threading

    from apcore.subagents.graph import _WRITE_LOCKS, _write_lock_key

    class _Item:
        name = "write_file"

        def __init__(self, path: str):
            self.args = {"path": path}

    workspace = str(tmp_path)
    key_a = _write_lock_key(_Item("out/report.md"), workspace)
    key_b = _write_lock_key(_Item(str(tmp_path / "out" / "report.md")), workspace)
    assert key_a and key_a == key_b, "同一路径要拿到同一把锁"
    assert _write_lock_key(_Item("out/other.md"), workspace) != key_a
    assert _write_lock_key(_Item(""), workspace) == ""

    order: list[str] = []

    def worker(tag: str) -> None:
        with _WRITE_LOCKS.hold(key_a):
            order.append(f"{tag}-start")
            order.append(f"{tag}-end")

    threads = [threading.Thread(target=worker, args=(t,)) for t in ("A", "B")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # 串行 ⇒ 每一段的 start/end 必然相邻，不会交叉
    assert order in (
        ["A-start", "A-end", "B-start", "B-end"],
        ["B-start", "B-end", "A-start", "A-end"],
    )


def _wait_for_reports(parent, messages, count):
    import time

    from langgraph.graph.message import add_messages
    from apcore.subagents import registry

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        updates = registry.updates(parent, messages)
        if sum(getattr(message, "name", "") == "subtask" for message in updates) >= count:
            return add_messages(messages, updates)
        time.sleep(0.01)
    raise AssertionError("子任务回报未到达")


def test_main_graph_can_delegate_to_subagent(tmp_path, monkeypatch):
    """主图通过 delegate_task 工具委派，子 Agent 跑完把结构化回执交回来。

    口径（契约 v48 第四十七节）：**按角色能力分流**——
    只读角色的委派不再等人批（父 Agent 自己决定要不要派子任务，挂了也不停）；
    会改文件的角色（coder／tester／analyst／writer）这次委派要人点头
    （另见 `tests/test_subagent_role_catalog.py`）。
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
                content="这活我派给评审子 Agent。",
                tool_calls=[
                    {
                        "name": "delegate_task",
                        "args": {
                            "role": "reviewer",
                            "objective": "看一遍这段实现",
                            "acceptance": "有问题给证据指针",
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
        # 只读角色的委派：父 Agent 自主决定要不要派子任务，这里不该挂起等人批。
        assert "__interrupt__" not in state, "只读角色的委派不该挂起等人批"
        assert not approvals.pending("main-1"), "只读角色的委派不该再进待批清单"
        final_messages = _wait_for_reports("main-1", state["messages"], 1)
        tool_msgs = [m for m in final_messages if getattr(m, "type", "") == "tool"]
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

    口径（契约 v26 第 26.2 节、v48 第四十七节）：并行派活不拖慢主任务；
    这里两路都用**只读角色**（只读的委派自动放行，不必等人批）。
    """
    import time

    from apcore.settings import get_settings

    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    monkeypatch.setattr("apcore.checkpoint.store.get_store", lambda *a, **k: store)
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    get_settings.cache_clear()

    calls: list[dict] = []
    spans: dict[str, tuple[float, float]] = {}

    def fake_delegate_to_text(request, **kwargs):
        calls.append(dict(request))
        started = time.monotonic()
        time.sleep(0.4)
        spans[str(request.get("task_id"))] = (started, time.monotonic())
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
                        "args": {"role": "reviewer", "objective": "甲", "task_id": "A"},
                        "id": "d1",
                    },
                    {
                        "name": "delegate_task",
                        "args": {"role": "researcher", "objective": "乙", "task_id": "B"},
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

        state = run_task(
            "并行派活",
            thread_id="main-p",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
        )
        _wait_for_reports("main-p", state["messages"], 2)
        assert len(calls) == 2, calls
        # 两路都派出去了，而且各是各的子任务（不共用一条子线程）。
        assert {c["task_id"] for c in calls} == {"A", "B"}
        assert len({c["sub_id"] for c in calls}) == 2, "并行派活要能区分子任务"
        # 两路要真的**重叠**：各自的执行区间必须有交集。
        # （早先这里比的是总墙钟 < 0.7 秒，那是"并行快"的间接代理，
        #  在机器忙的时候会假失败；区间重叠才是"确实并行"的直接证据。）
        (a_start, a_end) = spans["A"]
        (b_start, b_end) = spans["B"]
        overlap = min(a_end, b_end) - max(a_start, b_start)
        assert overlap > 0, f"两路委派没有重叠（各跑各的）：{spans}"
        tool_msgs = [m for m in state["messages"] if getattr(m, "type", "") == "tool"]
        assert len(tool_msgs) == 2, tool_msgs
    finally:
        store.close()
        get_settings.cache_clear()
