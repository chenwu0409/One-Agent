"""自迭代最后一环的回归：跑一轮评测之前，先自动收录新攒的对话。

要证明三件业务事：
1. **看得见**：状态库里够格但还没收进样本库的对话，条数说得清；
2. **收得进**：跑一轮之前自动把它们收进自动收录目录，冒烟的照样拒；
3. **不重复**：已经收过的对话不会被反复收，"又新攒了多少"才准。

全程在临时目录里跑，不碰主人真实的样本库与状态库。
"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apcore.checkpoint.store import CheckpointStore
from apcore.eval import cases as case_mod
from apcore.eval import cycle as cycle_mod


def _good_messages() -> list:
    """够格的对话：有真诉求、有可核对的证据指针、消息够多。"""
    return [
        HumanMessage(content="帮我看看 src/apcore/graph.py:42 的上下文装配有没有漏"),
        AIMessage(
            content="先读文件。",
            tool_calls=[
                {"name": "read_file", "args": {"path": "src/apcore/graph.py"}, "id": "c1"}
            ],
        ),
        ToolMessage(
            content="def build_payload(...):\n    # 见 src/apcore/graph.py:42\n",
            tool_call_id="c1",
            name="read_file",
        ),
        AIMessage(content="装配逻辑在 src/apcore/graph.py:42，已读到。"),
        HumanMessage(content="那把 src/apcore/memory/compress.py:120 的摘要卡也看一下"),
        AIMessage(
            content="好。",
            tool_calls=[
                {
                    "name": "read_file",
                    "args": {"path": "src/apcore/memory/compress.py"},
                    "id": "c2",
                }
            ],
        ),
        ToolMessage(
            content="def make_digest(...):\n    # 见 src/apcore/memory/compress.py:120\n",
            tool_call_id="c2",
            name="read_file",
        ),
        AIMessage(content="摘要卡逻辑在 src/apcore/memory/compress.py:120。"),
    ]


def _smoke_messages() -> list:
    """冒烟对话：消息够多，但全是"说句话"这种。"""
    return [
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
    ]


def _seed(store: CheckpointStore, thread_id: str, messages) -> None:
    from langgraph.checkpoint.base import empty_checkpoint

    ck = empty_checkpoint()
    ck["channel_values"] = {"messages": list(messages)}
    ck["channel_versions"] = {"messages": "1"}
    ck["versions_seen"] = {}
    ck["id"] = f"cp-{thread_id}-1"
    cfg = {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}
    store.saver.put(cfg, ck, {}, {"messages": "1"})


@pytest.fixture(autouse=True)
def eval_env(tmp_path, monkeypatch):
    """临时目录隔离：样本库与状态库都指到临时目录。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(tmp_path / "samples"))
    monkeypatch.setenv("AP_STATE_DB", str(tmp_path / "cp.db"))
    from apcore.settings import get_settings

    get_settings.cache_clear()

    from apcore.checkpoint import store as store_mod
    from apcore.checkpoint.store import get_store

    store = get_store()
    try:
        yield store
    finally:
        for key, st in list(store_mod._STORES.items()):
            if str(st.db_path).startswith(str(tmp_path)):
                try:
                    st.close()
                except Exception:  # noqa: BLE001
                    pass
                store_mod._STORES.pop(key, None)
        get_settings.cache_clear()


def test_状态库里够格但没收过的对话数得清(eval_env) -> None:
    """还没收进样本库的够格对话要看得见——主人在本平台真干过活。"""
    _seed(eval_env, "t-good", _good_messages())
    _seed(eval_env, "t-smoke", _smoke_messages())

    pending = cycle_mod.count_pending_real(store=eval_env)
    assert pending == 1, "冒烟对话不该算进真干过的活"


def test_够格真实对话总数含还没收的(eval_env) -> None:
    """计数口径：已入库的够格真实样本 + 状态库里还没收的够格对话。"""
    _seed(eval_env, "t-good", _good_messages())

    total, real_total, pending = cycle_mod.survey(store=eval_env)
    assert pending == 1
    assert real_total >= pending
    # 已入库的那部分没变，真实总数只多出还没收的那些
    assert real_total == cycle_mod.count_samples()[1] + pending


def test_收割只收没收过的(eval_env) -> None:
    """跑一轮之前自动收录：收新的，不重复收旧的。"""
    _seed(eval_env, "t-good", _good_messages())

    first = case_mod.harvest_new_cases(store=eval_env)
    assert len(first.written) == 1
    assert first.written[0].exists()
    assert first.written[0].name == "real-t-good.json"

    # 再收割一次：不该重复收
    second = case_mod.harvest_new_cases(store=eval_env)
    assert not second.written, "已经收过的对话被重复收录了"
    assert cycle_mod.count_pending_real(store=eval_env) == 0


def test_收割拒掉冒烟对话并说清原因(eval_env) -> None:
    """冒烟的照样拒，而且要说为什么。"""
    _seed(eval_env, "t-smoke", _smoke_messages())

    report = case_mod.harvest_new_cases(store=eval_env)
    assert not report.written
    reasons = dict(report.skipped)
    assert "t-smoke" in reasons
    assert "诉求" in "；".join(reasons["t-smoke"])


def test_收割落在自动收录目录不进版本管理(eval_env) -> None:
    """自动收录的是运行产物：不许写进人工入库那份。"""
    from apcore.settings import get_settings

    _seed(eval_env, "t-good", _good_messages())
    case_mod.harvest_new_cases(store=eval_env)

    samples_root = get_settings().eval_samples_dir
    assert case_mod.auto_samples_dir().is_relative_to(samples_root)
    assert not case_mod.real_samples_dir().exists() or not list(
        case_mod.real_samples_dir().glob("*.json")
    ), "自动收录写进了人工入库目录"
