import importlib
import json
from threading import Event
from time import monotonic, sleep

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.graph.message import add_messages

from apcore.subagents import registry
from apcore.webui import _message_view
from apcore.workbench.subtask_view import collect


def test_parent_runs_other_tool_before_child_returns(monkeypatch, tmp_path):
    from apcore.checkpoint.store import CheckpointStore
    from apcore.fake import ScriptedChatModel
    from apcore.graph import run_task
    from apcore.settings import get_settings

    release = Event()
    delegate = importlib.import_module("apcore.subagents.delegate")
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    get_settings.cache_clear()
    (tmp_path / "source.txt").write_text("parent-read-witness", encoding="utf-8")

    def work(*args, **kwargs):
        assert release.wait(10)
        return '{"status":"done","summary":"评审结束"}'

    monkeypatch.setattr(delegate, "delegate_to_text", work)
    model = ScriptedChatModel(model_key="fake", script=[
        AIMessage(content="", tool_calls=[
            {"id": "d", "name": "delegate_task", "args": {"role": "reviewer", "objective": "评审"}},
            {"id": "r", "name": "read_file", "args": {"path": "source.txt"}},
        ]),
        AIMessage(content="父任务本轮完成"),
    ])
    try:
        state = run_task(
            "请委派评审并读取材料", thread_id="alignment-independent", workspace=str(tmp_path),
            model_factory=lambda *_: model, checkpointer=store.saver, snapshot=False,
        )
        messages = state["messages"]
        results = {m.tool_call_id: m.content for m in messages if m.type == "tool"}
        assert json.loads(results["d"])["status"] == "running"
        assert "parent-read-witness" in results["r"]
        assert "父任务本轮完成" in messages[-1].content
        release.set()
        deadline = monotonic() + 2
        while not registry.updates("alignment-independent", messages):
            assert monotonic() < deadline
            sleep(0.01)
    finally:
        release.set()
        store.close()
        get_settings.cache_clear()


def test_background_report_and_late_backfill(monkeypatch):
    started = Event()
    release = Event()
    clock = [0]
    monkeypatch.setattr(registry, "monotonic", lambda: clock[0])
    request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}

    def work():
        started.set()
        assert release.wait(5)
        return '{"status":"done","summary":"材料已核对"}'

    original = AIMessage(content="", tool_calls=[
        {"id": "review", "name": "delegate_task", "args": request},
    ])
    slot = registry.submit("alignment-parent", "review-session", "review", request, lambda inbox: work())
    try:
        assert started.wait(2)
        history = add_messages([original], [slot])
        assert collect([_message_view(m) for m in history])[0].status == "running"

        clock[0] = 121
        history = add_messages(history, registry.updates("alignment-parent", history))
        assert collect([_message_view(m) for m in history])[0].status == "timeout"
        assert history[-1].name == "subtask"
        assert "还在跑" in history[-1].content
    finally:
        release.set()
    deadline = monotonic() + 2
    while not (updates := registry.updates("alignment-parent", history)):
        assert monotonic() < deadline
        sleep(0.01)
    history = add_messages(history, updates)
    assert history[1].tool_call_id == "review"
    assert json.loads(history[1].content)["status"] == "done"
    assert collect([_message_view(m) for m in history])[0].status == "done"
    assert [m.name for m in history].count("subtask") == 2
    assert not registry.updates("alignment-parent", history)


def test_continuation_is_scoped_to_parent_and_role():
    request = {
        "role": "coder", "task_id": "T1", "objective": "追加", "continue_sub": "unknown",
    }
    slot = registry.submit("other-parent", "unknown", "continue", request, lambda inbox: None)
    assert json.loads(slot.content)["status"] == "failed"


def test_continue_sub_reuses_checkpoint(tmp_path, monkeypatch):
    from apcore.checkpoint.store import CheckpointStore
    from apcore.fake import ScriptedChatModel
    from apcore.subagents.graph import run_subagent

    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    thread = "sub-alignment-continue-T1"
    model = ScriptedChatModel(model_key="fake", script=[
        AIMessage(content='{"summary":"第一次检查"}'),
        AIMessage(content='{"summary":"补查完成"}'),
    ])
    args = {"role": "reviewer", "task_id": "T1", "objective": "检查记录"}
    try:
        for request in (args, {**args, "objective": "再看附件", "continue_sub": thread}):
            result = run_subagent(
                request, thread_id=thread, checkpointer=store.saver,
                model_factory=lambda *_: model,
            )
            assert result["status"] == "done", result
        history = store.latest(thread).checkpoint["channel_values"]["messages"]
        assert any("第一次检查" in message.content for message in history)
        assert any("再看附件" == message.content for message in history)
        assert result["summary"] == "补查完成"
    finally:
        store.close()


def test_readonly_role_never_inherits_parent_write(monkeypatch, tmp_path):
    from apcore.checkpoint.store import CheckpointStore
    from apcore.runtime_ctx import register_grants

    delegate = importlib.import_module("apcore.subagents.delegate")
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    monkeypatch.setattr("apcore.checkpoint.store.get_store", lambda: store)
    register_grants("alignment-owner", {"write": True, "delegate": True})

    def run(request, **kwargs):
        assert kwargs["grants"] == {}
        return {"status": "done"}

    monkeypatch.setattr(delegate, "run_subagent", run)
    try:
        result = delegate.delegate(
            {"role": "reviewer", "objective": "只读评审", "task_id": "T1"},
            parent_thread="alignment-owner", write_approved=True,
        )
        assert result["status"] == "done"
    finally:
        register_grants("alignment-owner", {})
        store.close()


# ---------------------------------------------------------------------------
# 所有者 2026-12-18 补拍的两条：追加指令并进正在跑的那一轮、完成��自动叫醒父 Agent
# ---------------------------------------------------------------------------


def test_append_instruction_joins_the_running_round():
    """子任务正在跑时追加指令：不拒绝，并进那一轮（不新起一条子任务）。"""
    started = Event()
    release = Event()
    request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
    inbox_box = {}

    def work(inbox):
        started.set()
        inbox_box["inbox"] = inbox
        assert release.wait(5)
        return '{"status":"done","summary":"材料已核对"}'

    slot = registry.submit("append-parent", "append-session", "call-1", request, work)
    try:
        assert started.wait(2)
        append = registry.submit(
            "append-parent", "append-session", "call-2",
            {**request, "objective": "再看看附件", "continue_sub": "append-session"},
            lambda inbox: '{"status":"done","summary":"不该执行"}',
        )
        payload = json.loads(append.content)
        assert payload["status"] == "merged", payload
        assert "已并入正在跑的这一轮" in payload["summary"], payload
        # 指令进了信箱：子 Agent 下一轮取走就能看到。
        items = inbox_box["inbox"]()
        assert len(items) == 1, items
        assert "再看看附件" in items[0]
    finally:
        release.set()


def test_append_to_unknown_session_is_still_refused():
    request = {
        "role": "coder", "task_id": "T1", "objective": "追加", "continue_sub": "nowhere",
    }
    slot = registry.submit("append-parent-2", "nowhere", "call-x", request, lambda inbox: None)
    assert json.loads(slot.content)["status"] == "failed"


def test_child_sees_appended_instruction_in_next_round(tmp_path, monkeypatch):
    """子 Agent 的下一轮动作里能看到追加进来的那条指令。"""
    from apcore.checkpoint.store import CheckpointStore
    from apcore.fake import ScriptedChatModel
    from apcore.subagents.graph import run_subagent

    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    model = ScriptedChatModel(model_key="fake", script=[
        AIMessage(content='{"summary":"第一轮"}'),
        AIMessage(content='{"summary":"看完追加指令"}'),
    ])
    pending = [["## 追加指令\n再看一遍附件"]]
    try:
        result = run_subagent(
            {"role": "reviewer", "task_id": "T1", "objective": "核对材料"},
            thread_id="sub-append-T1", checkpointer=store.saver,
            model_factory=lambda *_: model,
            inbox=lambda: pending.pop(0) if pending else [],
        )
        assert result["status"] == "done", result
        history = store.latest("sub-append-T1").checkpoint["channel_values"]["messages"]
        assert any("再看一遍附件" in str(m.content) for m in history)
    finally:
        store.close()


def test_wait_threshold_is_configurable(monkeypatch):
    """等待阈值走配置：到线先报「还在跑」，不是写死在代码里。"""
    clock = [0]
    monkeypatch.setattr(registry, "monotonic", lambda: clock[0])
    monkeypatch.setattr(registry, "subagent_wait_seconds", lambda: 10)
    request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
    release = Event()
    started = Event()

    def work(inbox):
        started.set()
        assert release.wait(5)
        return '{"status":"done","summary":"材料已核对"}'

    slot = registry.submit("threshold-parent", "threshold-session", "call-1", request, work)
    try:
        assert started.wait(2)
        history = add_messages([AIMessage(content="", tool_calls=[
            {"id": "call-1", "name": "delegate_task", "args": request},
        ])], [slot])
        clock[0] = 11
        updates = registry.updates("threshold-parent", history)
        assert updates, "到线后应该先报一条「还在跑」"
        assert "还在跑" in updates[-1].content
    finally:
        release.set()


def test_finished_report_comes_before_still_running():
    """子任务收口时报的是「已完成」；不会先报一条「还在跑」再报「已完成」。"""
    request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
    slot = registry.submit(
        "order-parent", "order-session", "call-1", request,
        lambda inbox: '{"status":"done","summary":"材料已核对"}',
    )
    history = add_messages([AIMessage(content="", tool_calls=[
        {"id": "call-1", "name": "delegate_task", "args": request},
    ])], [slot])
    deadline = monotonic() + 5
    while not (updates := registry.updates("order-parent", history)):
        assert monotonic() < deadline
        sleep(0.01)
    assert "已完成" in updates[-1].content
    assert "还在跑" not in updates[-1].content


def test_panel_shows_one_row_per_subtask():
    """追加指令并进正在跑的那一轮 → 面板上还是一条子任务。"""
    request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
    original = AIMessage(content="", tool_calls=[
        {"id": "call-1", "name": "delegate_task", "args": request},
    ])
    first = ToolMessage(
        content=json.dumps({"sub_thread": "s1", "status": "running", "summary": "已派出"}),
        tool_call_id="call-1", name="delegate_task", id="delegate:call-1",
    )
    appended = AIMessage(content="", tool_calls=[
        {"id": "call-2", "name": "delegate_task", "args": {**request, "continue_sub": "s1"}},
    ])
    merged = ToolMessage(
        content=json.dumps({"sub_thread": "s1", "status": "merged", "summary": "已并入"}),
        tool_call_id="call-2", name="delegate_task", id="delegate:call-2",
    )
    history = add_messages(add_messages([original], [first]), [appended, merged])
    items = collect([_message_view(m) for m in history])
    assert len(items) == 1, items
    assert items[0].sub_thread == "s1"


def test_background_execution_is_process_local():
    """服务重启后后台子任务不会自己继续——界面上的话要说清这一点。"""
    request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
    release = Event()
    started = Event()

    def work(inbox):
        started.set()
        assert release.wait(5)
        return '{"status":"done","summary":"材料已核对"}'

    slot = registry.submit("restart-parent", "restart-session", "call-1", request, work)
    try:
        assert started.wait(2)
        payload = json.loads(slot.content)
        assert "服务重启" in payload["summary"], payload
    finally:
        release.set()
        # 模拟服务重启：进程内登记表清空。
        registry.reset()
    # 重启后界面仍然照实说：这是在本进程内跑的后台执行。
    assert json.loads(slot.content)["status"] == "running"
    assert "服务重启后它不会自动继续" in json.loads(slot.content)["summary"]


def test_registry_entries_are_reclaimed(monkeypatch):
    """登记表不能只涨不落：跑完一段时间的条目要回收。"""
    clock = [0]
    monkeypatch.setattr(registry, "monotonic", lambda: clock[0])
    monkeypatch.setattr(registry, "subagent_registry_ttl_seconds", lambda: 100)
    request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
    registry.submit(
        "gc-parent", "gc-session", "call-1", request,
        lambda inbox: '{"status":"done","summary":"材料已核对"}',
    )
    deadline = monotonic() + 5
    while registry._calls and registry._calls[("gc-parent", "call-1")].finished is None:
        assert monotonic() < deadline
        sleep(0.01)
    clock[0] = 1000
    registry.submit(
        "gc-parent", "gc-session-2", "call-2", request,
        lambda inbox: '{"status":"done","summary":"材料已核对"}',
    )
    assert ("gc-parent", "call-1") not in registry._calls


# ---------------------------------------------------------------------------
# 所有者 2026-12-18 补拍的第二条：子任务完成后自动叫醒父 Agent
# ---------------------------------------------------------------------------


def _parent_first_round(tmp_path, monkeypatch, thread: str):
    """让父会话跑完一轮（模型回一句话，这一轮就结束）。

    返回（断点库, 假模型）：假模型的游标走到 2 就说明父会话又跑了一轮。
    """
    from apcore.checkpoint.store import CheckpointStore
    from apcore.fake import ScriptedChatModel
    from apcore.graph import run_task

    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    # 叫醒那一轮自己重建图，图会自己去拿全局断点库——两处都要指到同一个库。
    monkeypatch.setattr("apcore.checkpoint.store.get_store", lambda: store)
    monkeypatch.setattr("apcore.graph.get_store", lambda: store)
    model = ScriptedChatModel(model_key="fake", script=[
        AIMessage(content="第一轮：我先派个活。"),
        AIMessage(content="第二轮：子任务的结果我看到了，接着做。"),
    ])

    def factory(key, with_tools):
        return model

    run_task(
        "先派个子任务", thread_id=thread, model_factory=factory,
        checkpointer=store.saver, tools_enabled=False, conversation=True,
    )
    return store, model


def _wait_until(predicate, seconds: float = 20):
    deadline = monotonic() + seconds
    while not predicate():
        assert monotonic() < deadline, "等得太久了"
        sleep(0.02)


def test_subtask_completion_wakes_parent(tmp_path, monkeypatch):
    """子任务完成后，父会话自动再跑一轮，父模型读得到那条回报。"""
    from apcore.subagents import wake

    store, model = _parent_first_round(tmp_path, monkeypatch, "wake-parent")
    try:
        request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
        registry.submit(
            "wake-parent", "wake-sub", "call-1", request,
            lambda inbox: '{"status":"done","summary":"材料已核对"}',
        )
        _wait_until(lambda: model.cursor >= 2)

        def parent_history():
            latest = store.latest("wake-parent")
            values = latest.checkpoint.get("channel_values", {}) or {}
            return values.get("messages", []) or []

        _wait_until(lambda: any("第二轮" in str(m.content) for m in parent_history()))
        history = parent_history()
        assert any("子任务回报" in str(m.content) for m in history), history
        # 叫醒次数看得见。
        assert wake.counts().get("wake-parent") == 1
    finally:
        store.close()


def test_wake_is_skipped_while_parent_is_running(monkeypatch):
    """父会话自己还在跑 → 不叫醒（它自己下一轮就会读到回报）。"""
    from apcore.subagents import wake

    monkeypatch.setattr(wake, "_parent_state", lambda parent: {"done": False})
    request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
    registry.submit(
        "busy-parent", "busy-sub", "call-1", request,
        lambda inbox: '{"status":"done","summary":"材料已核对"}',
    )
    _wait_until(lambda: registry._calls[("busy-parent", "call-1")].finished is not None)
    receipt = json.loads(registry._calls[("busy-parent", "call-1")].receipt)
    assert receipt["wake"]["status"] == "skipped", receipt
    assert receipt["wake"]["reason"] == "busy", receipt
    assert "busy-parent" not in wake.counts()


def test_wake_is_skipped_after_stop(monkeypatch):
    """父会话已被叫停 → 不叫醒，回报照常留在会话里等人看。"""
    from apcore.subagents import wake

    monkeypatch.setattr("apcore.cancel.stop_requested", lambda run_id: True)
    monkeypatch.setattr(wake, "_parent_state", lambda parent: {"done": True})
    request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
    registry.submit(
        "stopped-parent", "stopped-sub", "call-1", request,
        lambda inbox: '{"status":"done","summary":"材料已核对"}',
    )
    _wait_until(lambda: registry._calls[("stopped-parent", "call-1")].finished is not None)
    receipt = json.loads(registry._calls[("stopped-parent", "call-1")].receipt)
    assert receipt["wake"]["status"] == "skipped", receipt
    assert receipt["wake"]["reason"] == "stopped", receipt
    assert "stopped-parent" not in wake.counts()


def test_wake_is_skipped_while_waiting_for_approval(monkeypatch):
    """父会话正等人拍板 → 不叫醒。"""
    from apcore.subagents import wake

    monkeypatch.setattr("apcore.approvals.pending", lambda thread_id=None: [object()])
    monkeypatch.setattr(wake, "_parent_state", lambda parent: {"done": True})
    request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
    registry.submit(
        "approval-parent", "approval-sub", "call-1", request,
        lambda inbox: '{"status":"done","summary":"材料已核对"}',
    )
    _wait_until(lambda: registry._calls[("approval-parent", "call-1")].finished is not None)
    receipt = json.loads(registry._calls[("approval-parent", "call-1")].receipt)
    assert receipt["wake"]["status"] == "skipped", receipt
    assert receipt["wake"]["reason"] == "awaiting_approval", receipt


def test_wake_is_skipped_while_parent_run_is_in_flight(monkeypatch):
    """父会话这一轮还在跑（进程内记录）→ 不叫醒。

    断点里留着的还是上一轮的"已完成"，所以只看断点会误判成"可以叫"；
    这里守的是"此刻是不是正在跑"这一条。
    """
    from apcore.subagents import wake

    monkeypatch.setattr(wake, "_parent_state", lambda parent: {"done": True})
    monkeypatch.setattr("apcore.service.is_running", lambda run_id: True)
    request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
    registry.submit(
        "inflight-parent", "inflight-sub", "call-1", request,
        lambda inbox: '{"status":"done","summary":"材料已核对"}',
    )
    _wait_until(lambda: registry._calls[("inflight-parent", "call-1")].finished is not None)
    receipt = json.loads(registry._calls[("inflight-parent", "call-1")].receipt)
    assert receipt["wake"]["status"] == "skipped", receipt
    assert receipt["wake"]["reason"] == "busy", receipt
    assert "inflight-parent" not in wake.counts()


def test_wake_count_has_a_cap(tmp_path, monkeypatch):
    """叫醒有次数上限：到线就不再自动叫醒（0 表示不设限）。"""
    from apcore.subagents import wake

    monkeypatch.setattr(wake, "subagent_wake_continues", lambda: 1)
    store, model = _parent_first_round(tmp_path, monkeypatch, "cap-parent")
    try:
        request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
        registry.submit(
            "cap-parent", "cap-sub", "call-1", request,
            lambda inbox: '{"status":"done","summary":"材料已核对"}',
        )
        _wait_until(lambda: model.cursor >= 2)
        registry.submit(
            "cap-parent", "cap-sub-2", "call-2", request,
            lambda inbox: '{"status":"done","summary":"材料已核对"}',
        )
        _wait_until(lambda: registry._calls[("cap-parent", "call-2")].finished is not None)
        receipt = json.loads(registry._calls[("cap-parent", "call-2")].receipt)
        assert receipt["wake"]["status"] == "skipped", receipt
        assert receipt["wake"]["reason"] == "limit", receipt
        assert model.cursor == 2, "到上限之后不该再调模型"
    finally:
        store.close()


def test_wake_cost_is_charged_to_parent_task(tmp_path, monkeypatch):
    """叫醒这次模型调用，花费记在父任务账上（不另立账）。"""
    from apcore import budget as budget_mod

    charged: list[str] = []
    real_check = budget_mod.check
    real_reserve = budget_mod.reserve_call

    def check(task_id, *args, **kwargs):
        charged.append(str(task_id))
        return real_check(task_id, *args, **kwargs)

    def reserve(task_id, *args, **kwargs):
        charged.append(str(task_id))
        return real_reserve(task_id, *args, **kwargs)

    monkeypatch.setattr(budget_mod, "check", check)
    monkeypatch.setattr(budget_mod, "reserve_call", reserve)
    store, model = _parent_first_round(tmp_path, monkeypatch, "cost-parent")
    try:
        charged.clear()
        request = {"role": "reviewer", "task_id": "T1", "objective": "核对材料"}
        registry.submit(
            "cost-parent", "cost-sub", "call-1", request,
            lambda inbox: '{"status":"done","summary":"材料已核对"}',
        )
        _wait_until(lambda: model.cursor >= 2)
        assert charged, "叫醒这一轮没有走预算记账"
        assert set(charged) == {"cost-parent"}, charged
    finally:
        store.close()
