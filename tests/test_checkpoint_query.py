"""状态库查询口径回归：新查法结果必须与老查法一致，且不能把整库读一遍。

背景：控制台每 8 秒轮询一次对话列表、每 0.6 秒轮询一次对话内容。
老口径会把整个状态库反序列化一遍（几千条、几十 MB），还占着写库那把锁，
一次查询几十秒，整个服务被按住——页面表现就是"发消息没反应"。
"""
from __future__ import annotations

import sqlite3

import pytest
from langchain_core.messages import HumanMessage

from apcore.checkpoint.store import CheckpointStore
from apcore.fake import fake_factory
from apcore.graph import build_graph

_STORES: list[CheckpointStore] = []


def _store(tmp_path, name: str = "q.db") -> CheckpointStore:
    store = CheckpointStore(tmp_path / name, "sqlite")
    _STORES.append(store)
    return store


@pytest.fixture(autouse=True)
def _close_stores():
    yield
    for store in _STORES:
        store.close()
    _STORES.clear()


def _drive(store: CheckpointStore, thread_id: str, rounds: int) -> None:
    """在一条对话上反复跑，让它攒下多条 checkpoint。"""
    app = build_graph(thread_id=thread_id, model_factory=fake_factory(), checkpointer=store.saver)
    for i in range(rounds):
        app.invoke(
            {"messages": [HumanMessage(content=f"第 {i} 轮")], "task": f"第 {i} 轮"},
            config={"configurable": {"thread_id": thread_id}},
        )


def _spy_serde(store: CheckpointStore) -> list:
    """统计反序列化次数（读一条 checkpoint 就算一次）。"""
    calls: list = []
    serde = store.saver.serde
    original = serde.loads_typed

    def counting(typed):
        calls.append(typed)
        return original(typed)

    serde.loads_typed = counting
    return calls


def test_list_threads_matches_full_scan(tmp_path):
    """新查法列出的对话，与"把整库扫一遍"的老查法逐字段一致。"""
    store = _store(tmp_path)
    for tid, rounds in (("t-a", 3), ("t-b", 2), ("t-c", 1)):
        _drive(store, tid, rounds)

    new_rows = {r["thread_id"]: r for r in store.list_threads()}
    old_rows = {r["thread_id"]: r for r in store._list_threads_generic()}

    assert set(new_rows) == set(old_rows) == {"t-a", "t-b", "t-c"}
    for tid, old in old_rows.items():
        new = new_rows[tid]
        assert new["checkpoints"] == old["checkpoints"], tid
        assert new["last_ts"] == old["last_ts"], tid
        assert new["last_checkpoint_id"] == old["last_checkpoint_id"], tid


def test_latest_matches_full_history_scan(tmp_path):
    """取最新一条，必须与"把这条对话的全部历史扫一遍"的结果一致。"""
    store = _store(tmp_path)
    for tid, rounds in (("t-a", 4), ("t-b", 2)):
        _drive(store, tid, rounds)

    for tid in ("t-a", "t-b"):
        items = sorted(
            store.saver.list({"configurable": {"thread_id": tid}}),
            key=lambda t: (t.checkpoint.get("ts", ""), t.checkpoint.get("id", "")),
        )
        assert items, tid
        assert store.latest(tid).checkpoint.get("id") == items[-1].checkpoint.get("id"), tid
        assert store.has_thread(tid) is True
    assert store.has_thread("没有这条对话") is False


def test_latest_reads_only_a_few_rows(tmp_path):
    """对话历史很长时，取最新一条不能把整条历史读一遍。"""
    store = _store(tmp_path)
    _drive(store, "long", 8)
    total = len(store.checkpoints("long"))
    assert total >= 20, f"这条对话要够长才有意义，实际 {total} 条"

    calls = _spy_serde(store)
    latest = store.latest("long")
    assert latest is not None
    # 只读了几条候选，不是全部历史
    assert len(calls) < total, f"读了 {len(calls)} 条，历史共 {total} 条"


def test_list_threads_reads_only_latest_per_thread(tmp_path):
    """列对话时，每个对话只解最新一条，不是每条历史都解。"""
    store = _store(tmp_path)
    for tid, rounds in (("t-a", 6), ("t-b", 6), ("t-c", 6)):
        _drive(store, tid, rounds)
    total = sum(len(store.checkpoints(tid)) for tid in ("t-a", "t-b", "t-c"))
    assert total >= 30, f"库要大才有意义，实际 {total} 条"

    calls = _spy_serde(store)
    rows = store.list_threads()
    assert len(rows) == 3
    # 每条对话只解几条候选，远少于全部历史
    assert len(calls) < total, f"读了 {len(calls)} 条，全库共 {total} 条"


def test_list_threads_on_missing_db_file(tmp_path):
    """库文件还不存在时也不能报错（走退路）。"""
    store = CheckpointStore(tmp_path / "还没有.db", "sqlite")
    _STORES.append(store)
    assert store.list_threads() == []


def test_broken_row_does_not_break_the_whole_listing(tmp_path):
    """库里有一条类型不明的行时，列对话与取最新一条都不能崩。

    真实发生过：库里出现一条类型列为空的记录，控制台整页查询直接 500，
    页面于是"一片空白"。一条坏行不该拖垮整页。
    """
    store = _store(tmp_path)
    _drive(store, "good", 3)
    _drive(store, "mixed", 2)

    # 塞一条"类型列是空的"坏行（写坏了 / 老版本留下的）
    conn = sqlite3.connect(store.db_path)
    conn.execute(
        "insert into checkpoints (thread_id, checkpoint_ns, checkpoint_id, "
        "parent_checkpoint_id, type, checkpoint, metadata) values (?,?,?,?,?,?,?)",
        ("mixed", "", "ffffffff-0000-0000-0000-000000000000", None, None, b"", None),
    )
    conn.commit()
    conn.close()

    rows = {r["thread_id"]: r for r in store.list_threads()}
    assert "good" in rows and "mixed" in rows

    latest = store.latest("mixed")
    assert latest is not None
    assert latest.checkpoint.get("id"), "取不到这一轮的最新一条"
    assert store.has_thread("mixed") is True
    assert store.has_thread("根本没有这条对话") is False


def test_broken_row_does_not_break_history(tmp_path):
    """回放一条对话时，中间有一条坏行也不该整条读不出来。"""
    store = _store(tmp_path)
    _drive(store, "t", 3)
    before = len(store.checkpoints("t"))

    conn = sqlite3.connect(store.db_path)
    conn.execute(
        "insert into checkpoints (thread_id, checkpoint_ns, checkpoint_id, "
        "parent_checkpoint_id, type, checkpoint, metadata) values (?,?,?,?,?,?,?)",
        ("t", "", "ffffffff-0000-0000-0000-000000000000", None, None, b"", None),
    )
    conn.commit()
    conn.close()

    after = store.checkpoints("t")
    assert len(after) == before, "坏行被跳过了，好行都要在"
    assert all(t.checkpoint for t in after)
