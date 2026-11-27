"""评测对外接口的回归集。

评测集自动吸收真实干活样本之后，主人得有个地方能看到"现在库里有什么、
红线活下来多少、真干活的对话收进来没有"。这个回归集守住：

1. **HTTP 三个接口能用**：样本库现状、评测报告、点一下收录；
2. **SDK 两个实现说的是同一套话**：走网络的和进程内的都带上了这三个方法；
3. **控制台有"评测"面板**，薄客户端里有对应方法（页面不自己拼 URL）；
4. **权限档沿用既有两档**：看与拉报告要 `read`，收录要 `manage_ops`——
   不新增权限档，也不多给权限；
5. **收录走的还是同一条够格判据**：够格的收进来，冒烟的拒掉并说清理由。
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from apcore import contract, service
from apcore.api import app
from apcore.sdk.client import ApcoreClient, LocalClient
from apcore.tenancy import Identity
from apcore.webui import client_js, console_page


GOOD_MESSAGES = [
    {"role": "user", "content": "帮我看看 src/apcore/graph.py:42 的上下文装配逻辑有没有漏"},
    {"role": "assistant", "content": "先读文件。"},
    {"role": "tool", "content": "def build_payload(...):\n    # 见 src/apcore/graph.py:42\n"},
    {"role": "assistant", "content": "装配逻辑在 src/apcore/graph.py:42，已读到。"},
    {"role": "user", "content": "那把 src/apcore/memory/compress.py:120 的摘要卡也看一下"},
    {"role": "assistant", "content": "好。"},
    {"role": "tool", "content": "def make_digest(...):\n    # 见 src/apcore/memory/compress.py:120\n"},
    {"role": "assistant", "content": "摘要卡逻辑在 src/apcore/memory/compress.py:120。"},
]

SMOKE_MESSAGES = [
    {"role": "user", "content": "说句话"},
    {"role": "assistant", "content": "在。"},
] * 4


def _seed_thread(store, thread_id: str, payloads: list[dict]) -> None:
    """往临时状态库里塞一条对话。"""
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langgraph.checkpoint.base import empty_checkpoint

    msgs = []
    for i, p in enumerate(payloads):
        if p["role"] == "user":
            msgs.append(HumanMessage(content=p["content"]))
        elif p["role"] == "assistant":
            msgs.append(AIMessage(content=p["content"]))
        else:
            msgs.append(ToolMessage(content=p["content"], tool_call_id=f"c{i}"))

    ck = empty_checkpoint()
    ck["channel_values"] = {"messages": msgs}
    ck["channel_versions"] = {"messages": "1"}
    ck["versions_seen"] = {}
    ck["id"] = f"cp-{thread_id}-1"
    cfg = {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}
    store.saver.put(cfg, ck, {}, {"messages": "1"})


@pytest.fixture()
def eval_env(tmp_path, monkeypatch):
    """临时数据目录 + 临时样本库 + 一条够格的对话、一条冒烟对话。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(tmp_path / "samples"))
    monkeypatch.setenv("AP_STATE_DB", str(tmp_path / "cp.db"))
    from apcore.settings import get_settings

    get_settings.cache_clear()

    from apcore.checkpoint.store import get_store

    store = get_store()
    _seed_thread(store, "t-good", GOOD_MESSAGES)
    _seed_thread(store, "t-smoke", SMOKE_MESSAGES)
    try:
        yield store
    finally:
        from apcore.checkpoint import store as store_mod

        for key, st in list(store_mod._STORES.items()):
            if str(st.db_path).startswith(str(tmp_path)):
                try:
                    st.close()
                except Exception:  # noqa: BLE001
                    pass
                store_mod._STORES.pop(key, None)
        get_settings.cache_clear()


def test_http_lists_samples(eval_env):
    """样本库现状看得见：有多少条、分别来自哪里。"""
    with TestClient(app) as tc:
        resp = tc.get("/v1/eval/samples")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["total"] >= 1
        assert body["by_source"].get("synthetic", 0) >= 1
        assert any(item["source"] == "synthetic" for item in body["items"])


def test_http_report_has_red_line_metrics(eval_env):
    """报告里红线存活率与可见率都在（红线是硬门槛，可见性只报告）。"""
    with TestClient(app) as tc:
        resp = tc.get("/v1/eval/report")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert "survived_ratio" in body
        assert "visible_ratio" in body
        assert body["total_cases"] >= 1
        assert body["archive_ok"] is True


def test_http_collect_only_takes_qualified_conversations(eval_env):
    """点一下收录：够格的收进来，冒烟的拒掉并说清为什么。"""
    with TestClient(app) as tc:
        before = tc.get("/v1/eval/samples").json()
        resp = tc.post("/v1/eval/collect", json={})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["collected"], f"够格的对话没收进来：{body}"
        skipped_ids = [s["thread_id"] for s in body["skipped"]]
        assert "t-smoke" in skipped_ids, "冒烟对话被收进来了"
        reason = next(
            s["reasons"] for s in body["skipped"] if s["thread_id"] == "t-smoke"
        )
        assert reason, "拒了冒烟对话却没说明为什么"

        after = tc.get("/v1/eval/samples").json()
        assert after["total"] > before["total"]
        assert after["by_source"].get("auto", 0) >= 1


def test_collect_needs_manage_ops_scope(eval_env):
    """收录是写样本库的动作，要运维那一档权限；只读的看得到但收不进来。"""
    reader = Identity(
        tenant_id="default", principal="reader", scopes=frozenset({"read"})
    )
    with pytest.raises(Exception) as exc:
        service.eval_collect(reader)
    assert "manage_ops" in str(exc.value)


def test_samples_and_report_need_read_scope(eval_env):
    """看样本库、拉报告要 read 权限。"""
    nobody = Identity(
        tenant_id="default", principal="nobody", scopes=frozenset()
    )
    with pytest.raises(Exception):
        service.eval_samples(nobody)
    with pytest.raises(Exception):
        service.eval_report(nobody)


def test_sdk_clients_expose_eval_methods():
    """SDK 两个实现都带上了这三个方法（语义一致，接入方不用记两套）。"""
    for cls in (ApcoreClient, LocalClient):
        for method in ("eval_samples", "eval_report", "eval_collect"):
            assert hasattr(cls, method), f"{cls.__name__} 缺方法 {method}"


def test_local_client_returns_same_shapes(eval_env):
    """进程内客户端拿到的结构和 HTTP 一致。"""
    client = LocalClient()
    samples = client.eval_samples()
    assert isinstance(samples, contract.EvalSamplesView)
    assert samples.total >= 1
    report = client.eval_report()
    assert isinstance(report, contract.EvalReportView)
    assert report.total_cases >= 1


def test_console_has_eval_panel():
    """控制台有"评测"标签与面板，薄客户端里有对应方法。"""
    html = console_page()
    js = client_js()
    assert 'id="tab-eval"' in html
    assert 'id="panel-eval"' in html
    for method in ("evalSamples", "evalReport", "evalCollect"):
        assert method in js
    # 页面里不自己拼 URL（与既有口径一致）
    assert "fetch(" not in html


def test_scopes_were_not_extended():
    """不新增权限档：评测沿用既有的 read / manage_ops。"""
    assert "manage_eval" not in contract.SCOPES
    assert len(contract.SCOPES) == 8
