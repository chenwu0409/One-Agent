"""工作台"发了消息没反应"的回归集（2026-12-19）。

两件互相独立的事，都表现为"界面不动"：

1. **压缩分支崩了**：预写摘要是**只认关键字**的取法（`take(thread_id, *,
   mask_before, cut, fingerprint_value)`），压缩节点却按位置传参——一旦走到
   "又摘掉了一段新内容"这条分支（`start > previous_mask`），就直接抛
   `TypeError`，这一轮没有答案，界面看着像"没反应"。

2. **状态库查询拖死界面**：主键是 `(thread_id, checkpoint_ns, checkpoint_id)`，
   按 `checkpoint_id` 排序用不上它——取"最新一条"要把这条会话的历史行全部
   读出来再排序。一场长会话几百条、每条存着整段对话，单次查询几秒，
   界面就一直转圈。补一条 `(thread_id, checkpoint_id)` 索引即可：
   `checkpoint_id` 由 uuid6 生成，本来就是按时间递增的，排序与"取到的仍是
   最新那条"的结论都不变。
"""
from __future__ import annotations

import json
import sqlite3
import time

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apcore.checkpoint.store import CheckpointStore
from apcore.fake import fake_factory
from apcore.fake import ScriptedChatModel
from apcore.graph import build_graph


# --------------------------------------------------------------------------
# 1. 压缩分支：取预写摘要必须按关键字传参
# --------------------------------------------------------------------------


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    # 这条用例要验的就是「观测层记下了用上预写摘要的痕迹」，
    # 所以观测层必须是开的——自己钉住，不靠别的用例没把它关掉。
    monkeypatch.setenv("AP_TRACE", "1")
    from apcore.settings import get_settings

    get_settings.cache_clear()
    return tmp_path


def _tool_history(rounds: int = 30) -> list:
    msgs: list = []
    for i in range(rounds):
        cid = f"c{i}"
        msgs.append(
            AIMessage(
                content=f"第 {i} 步，读 src/mod_{i}.py",
                tool_calls=[
                    {"name": "read_file", "args": {"path": f"src/mod_{i}.py"}, "id": cid}
                ],
            )
        )
        msgs.append(
            ToolMessage(
                content=f"# 内容 {i}\n" + "x = 1\n" * 400,
                tool_call_id=cid,
                name="read_file",
            )
        )
    return msgs


def _recording_model(script):
    sent: list[list[str]] = []

    class _M(ScriptedChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            sent.append([str(getattr(m, "content", "") or "") for m in messages])
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    return _M(script=script), sent


def test_compress_takes_prewarmed_summary_without_crashing(home, monkeypatch):
    """真的有一份预写好的摘要时，压缩节点要用上它——而且不许崩。

    这条路径（`start > previous_mask`）以前按位置传参，直接抛
    `TypeError: take() takes 1 positional argument but 4 were given`。
    """
    from apcore.graph import make_nodes
    from apcore.memory import compress as comp
    from apcore.memory import prewarm
    from apcore.trace import TraceWriter

    thread_id = "compress-prewarm-kwargs"
    messages = _tool_history(30)
    mask_before, cut = 0, 20

    # 先在后台把摘要写好（真实 prewarm，不打桩）。
    assert prewarm.maybe(
        thread_id,
        mask_before=mask_before,
        cut=cut,
        fingerprint_value=prewarm.fingerprint(messages, mask_before, cut),
        summary_fn=lambda: (
            "预写好的摘要：这一段读了 20 个文件，做完了前 9 步，"
            "剩下的一半还差着，下一步接着读剩下的文件。"
        ),
    ) is True
    deadline = time.monotonic() + 5
    while prewarm.status(thread_id)["state"] != "ready":
        assert time.monotonic() < deadline, "预写没写好"
        time.sleep(0.01)

    monkeypatch.setattr(comp, "decide_level", lambda *a, **k: "L4")
    monkeypatch.setattr(comp, "plan_cut_preferred", lambda *a, **k: cut)

    model, _sent = _recording_model([AIMessage(content="摘要")])
    nodes = make_nodes(
        TraceWriter("compress-prewarm-kwargs"),
        tools_enabled=False,
        model_factory=lambda key, with_tools: model,
        thread_id=thread_id,
    )
    out = nodes["compress"](
        {"task": "干活", "messages": messages, "mask_before": mask_before}
    )
    assert "模型写的阶段小结" in str(out.get("digest", ""))

    # 观测层也要留下"用上了预写摘要"的痕迹。
    trace_file = home / "home" / "trace" / f"{thread_id}.jsonl"
    events = [
        json.loads(line)
        for line in trace_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert any(e.get("event") == "prewarm_used" for e in events), events


def test_prewarm_take_only_accepts_keyword_arguments():
    """取预写摘要的接口只认关键字——这条纪律由测试钉住。"""
    from apcore.memory import prewarm

    with pytest.raises(TypeError):
        prewarm.take("线程", 0, 2, "指纹")  # type: ignore[misc]


# --------------------------------------------------------------------------
# 2. 状态库：补索引，取最新走索引
# --------------------------------------------------------------------------

_STORES: list[CheckpointStore] = []


@pytest.fixture(autouse=True)
def _close_stores():
    yield
    for store in _STORES:
        store.close()
    _STORES.clear()


def _store(tmp_path, name: str = "s.db") -> CheckpointStore:
    store = CheckpointStore(tmp_path / name, "sqlite")
    _STORES.append(store)
    return store


def _drive(store: CheckpointStore, thread_id: str, rounds: int) -> None:
    app = build_graph(
        thread_id=thread_id, model_factory=fake_factory(), checkpointer=store.saver
    )
    for i in range(rounds):
        app.invoke(
            {"messages": [HumanMessage(content=f"第 {i} 轮")], "task": f"第 {i} 轮"},
            config={"configurable": {"thread_id": thread_id}},
        )


def test_store_creates_the_thread_order_index(tmp_path):
    """开库就会补上 `(thread_id, checkpoint_id)` 索引。"""
    store = _store(tmp_path)
    _drive(store, "t-a", 3)
    conn = sqlite3.connect(store.db_path)
    names = [
        r[0]
        for r in conn.execute(
            "select name from sqlite_master where type='index' and tbl_name='checkpoints'"
        )
    ]
    conn.close()
    assert "idx_checkpoints_thread_cid" in names


def test_latest_query_uses_the_index(tmp_path):
    """取最新一条必须走索引，不能再把这条会话的历史全读出来排序。"""
    store = _store(tmp_path)
    _drive(store, "t-a", 4)
    conn = sqlite3.connect(store.db_path)
    plan = [
        r[-1]
        for r in conn.execute(
            "explain query plan select checkpoint_ns, checkpoint_id, type, checkpoint "
            "from checkpoints where thread_id = ? order by checkpoint_id desc limit 4",
            ("t-a",),
        )
    ]
    conn.close()
    assert any("idx_checkpoints_thread_cid" in p for p in plan), plan
    assert not any("TEMP B-TREE" in p for p in plan), plan


def test_latest_is_still_the_newest_one_after_indexing(tmp_path):
    """补索引只改快慢，不改"取到的还是最新那条"这个结论。"""
    store = _store(tmp_path)
    _drive(store, "t-a", 5)
    items = sorted(
        store.saver.list({"configurable": {"thread_id": "t-a"}}),
        key=lambda t: (t.checkpoint.get("ts", ""), t.checkpoint.get("id", "")),
    )
    assert items
    assert store.latest("t-a").checkpoint.get("id") == items[-1].checkpoint.get("id")


def test_latest_spans_multiple_checkpoint_namespaces(tmp_path):
    """同一条会话有多个子图命名空间时，取到的仍是最新那条。"""
    store = _store(tmp_path)
    _drive(store, "t-a", 2)
    serde = store.saver.serde
    conn = sqlite3.connect(store.db_path)
    row = conn.execute(
        "select type, checkpoint from checkpoints where thread_id = ? limit 1",
        ("t-a",),
    ).fetchone()
    assert row
    data = serde.loads_typed((row[0], row[1]))
    data["ts"] = "9999-01-01T00:00:00+00:00"
    data["id"] = "zzz-最新的那一条"
    new_type, new_blob = serde.dumps_typed(data)
    conn.execute(
        "insert into checkpoints (thread_id, checkpoint_ns, checkpoint_id, "
        "parent_checkpoint_id, type, checkpoint, metadata) values (?,?,?,?,?,?,?)",
        (
            "t-a",
            "子图",
            "ffffffff-ffff-6fff-8000-000000000000",
            None,
            new_type,
            new_blob,
            None,
        ),
    )
    conn.commit()
    conn.close()
    latest = store.latest("t-a")
    assert latest is not None
    assert latest.config["configurable"]["checkpoint_ns"] == "子图"
    assert latest.checkpoint.get("id") == "zzz-最新的那一条"
