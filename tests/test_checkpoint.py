"""持久化 checkpoint 回归集：断电重启不丢状态、能续跑、能回放、能留审计快照。"""
from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apcore.checkpoint.audit import list_snapshots, list_summaries, snapshot_state
from apcore.checkpoint.replay import replay_timeline
from apcore.checkpoint.store import CheckpointStore
from apcore.fake import fake_factory
from apcore.graph import build_graph
from apcore.settings import get_settings


_STORES: list[CheckpointStore] = []


def _store(tmp_path, name: str = "cp.db") -> CheckpointStore:
    store = CheckpointStore(tmp_path / name, "sqlite")
    _STORES.append(store)
    return store


@pytest.fixture(autouse=True)
def _close_stores():
    """每个用例结束关闭 sqlite 连接，避免资源泄漏告警。"""
    yield
    for store in _STORES:
        store.close()
    _STORES.clear()


def _run(app, thread_id: str, task: str = "读 README", **cfg):
    return app.invoke(
        {"messages": [HumanMessage(content=task)], "task": task},
        config={"configurable": {"thread_id": thread_id}, **cfg},
    )


def test_state_survives_store_reopen(tmp_path):
    """关库重开（等价于进程重启）后，状态还在。"""
    store = _store(tmp_path)
    app = build_graph(thread_id="t1", model_factory=fake_factory(), checkpointer=store.saver)
    _run(app, "t1")
    store.close()

    reopened = _store(tmp_path)
    tup = reopened.saver.get_tuple({"configurable": {"thread_id": "t1"}})
    assert tup is not None
    values = tup.checkpoint.get("channel_values", {})
    assert values.get("task") == "读 README"
    assert len(values.get("messages", [])) >= 3


def test_threads_are_isolated(tmp_path):
    """两个 thread 的状态互不串台。"""
    store = _store(tmp_path)
    app = build_graph(thread_id="a", model_factory=fake_factory(), checkpointer=store.saver)
    _run(app, "a", "任务 A")
    app_b = build_graph(thread_id="b", model_factory=fake_factory(), checkpointer=store.saver)
    _run(app_b, "b", "任务 B")

    ta = store.saver.get_tuple({"configurable": {"thread_id": "a"}})
    tb = store.saver.get_tuple({"configurable": {"thread_id": "b"}})
    assert ta.checkpoint["channel_values"]["task"] == "任务 A"
    assert tb.checkpoint["channel_values"]["task"] == "任务 B"
    assert {t["thread_id"] for t in store.list_threads()} == {"a", "b"}


def test_interrupted_run_resumes_from_checkpoint(tmp_path):
    """中途被截断的 run，重开库后能从 checkpoint 接着跑完。"""
    store = _store(tmp_path)
    app = build_graph(thread_id="r1", model_factory=fake_factory(), checkpointer=store.saver)
    try:
        _run(app, "r1", recursion_limit=2)
    except Exception:  # noqa: BLE001  递归上限触发即视为"被中断"
        pass
    before = store.saver.get_tuple({"configurable": {"thread_id": "r1"}})
    assert before is not None
    before_count = len(before.checkpoint["channel_values"].get("messages", []))
    store.close()

    reopened = _store(tmp_path)
    app2 = build_graph(thread_id="r1", model_factory=fake_factory(), checkpointer=reopened.saver)
    out = app2.invoke(
        None, config={"configurable": {"thread_id": "r1"}, "recursion_limit": 30}
    )
    messages = out.get("messages", [])
    assert len(messages) > before_count, "续跑没有接着 checkpoint 往下走"
    assert any(isinstance(m, HumanMessage) for m in messages)


def test_audit_snapshot_records_state(tmp_path, monkeypatch):
    """审计快照落盘，内容包含任务与消息，可用于事后追责。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    get_settings.cache_clear()
    try:
        path = snapshot_state(
            "s1",
            {"task": "落库检查", "step": 3, "messages": [HumanMessage(content="hi")]},
            checkpoint_id="cp-1",
            source="test",
        )
        assert path.exists()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["task"] == "落库检查"
        assert data["step"] == 3
        assert len(data["messages"]) == 1
        assert list_snapshots("s1")
    finally:
        get_settings.cache_clear()


def test_replay_timeline_reports_checkpoints(tmp_path):
    """回放报告能还原 thread 的 checkpoint 时间线。"""
    store = _store(tmp_path)
    app = build_graph(thread_id="p1", model_factory=fake_factory(), checkpointer=store.saver)
    _run(app, "p1")

    report = replay_timeline("p1", store, include_trace=False)
    assert report["thread_id"] == "p1"
    assert report["checkpoints"] >= 1
    first = report["timeline"][0]
    assert first["checkpoint_id"]
    # 至少有一个 checkpoint 已经带上消息与 token（起始 checkpoint 还没写入历史）
    assert any(item["messages"] >= 1 and item["tokens"] > 0 for item in report["timeline"])


def test_summary_snapshot_keeps_no_full_file(tmp_path, monkeypatch):
    """摘要档：只追加索引记录，不落消息全文。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    get_settings.cache_clear()
    try:
        path = snapshot_state(
            "s2",
            {"task": "只留摘要", "step": 1, "messages": [HumanMessage(content="hi")]},
            checkpoint_id="cp-sum",
            source="auto",
            full=False,
        )
        assert path.name.endswith(".index.jsonl")
        assert not list_snapshots("s2"), "摘要档不应该落完整快照文件"
        records = list_summaries("s2")
        assert len(records) == 1
        assert records[0]["task"] == "只留摘要"
        assert records[0]["messages"] == 1
        assert records[0]["snapshot_file"] is None
    finally:
        get_settings.cache_clear()


def test_prune_keeps_newest_checkpoints(tmp_path):
    """清理：每个 thread 只保留最近 N 个 checkpoint。"""
    store = _store(tmp_path)
    app = build_graph(thread_id="k1", model_factory=fake_factory(), checkpointer=store.saver)
    _run(app, "k1")
    total = len(store.checkpoints("k1"))
    assert total > 3

    removed = store.prune_thread("k1", keep=2)
    kept = store.checkpoints("k1")
    # 保留最近 2 个，外加最老那条的父节点（防断链），因此剩 3 个
    assert removed == total - len(kept)
    assert len(kept) == 3
    # 保留的是最新的两个
    assert kept[-1].checkpoint["ts"] >= kept[0].checkpoint["ts"]
    # 清理后 thread 仍可继续使用
    app2 = build_graph(thread_id="k1", model_factory=fake_factory(), checkpointer=store.saver)
    out = app2.invoke(
        None, config={"configurable": {"thread_id": "k1"}, "recursion_limit": 30}
    )
    assert out.get("messages")
