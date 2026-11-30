"""对外 SDK 与多租户隔离的回归集。

守住三件事：

1. **SDK 与 HTTP 说的是同一套话**——同一份契约、同一个业务门面；
2. **流程封在客户端里**——"挂起 → 批 → 恢复"接入方不用自己写状态机；
3. **隔离是真的**——两个租户之间：线程看不见、凭证不串、用量分开。
"""
from __future__ import annotations

import json

import pytest

from apcore import contract
from apcore.sdk import (
    ApcoreClient,
    ApcoreError,
    LocalClient,
    NeedsApprovalError,
    NotFoundError,
    auto_approve_readonly,
    iter_sse_events,
)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """把租户数据目录指到临时目录，别碰真实的 .agent/。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    return tmp_path / "home"


# --------------------------------------------------------------------------
# 客户端基本能力
# --------------------------------------------------------------------------


def test_local_client_runs_and_waits(home):
    """跑一个任务并等到结果——整个等待过程由客户端负责。"""
    client = LocalClient()
    result = client.run_and_wait("读一下项目说明", dry=True)
    # 跑完了但主人还没确认验收 → 「完成待验收」（不是「已验收」）。
    assert result.status == contract.STATUS_AWAITING_ACCEPTANCE
    assert result.status_label == "完成待验收"
    assert result.answer
    assert result.contract_version == contract.CONTRACT_VERSION


def test_local_client_accepts_after_delivery(home):
    """交付完成后，主人点「确认验收」→ 状态变成「已验收」。"""
    client = LocalClient()
    result = client.run_and_wait("读一下项目说明", dry=True)
    assert result.status == contract.STATUS_AWAITING_ACCEPTANCE
    accepted = client.accept(result.run_id)
    assert accepted.status == contract.STATUS_ACCEPTED
    assert accepted.status_label == "已验收"


def test_local_client_reports_typed_not_found(home):
    """查一个不存在的线程 → 类型化错误，不是裸异常。"""
    client = LocalClient()
    with pytest.raises(NotFoundError):
        client.thread_state("no-such-thread")


def test_http_client_reads_contract_meta():
    """HTTP 客户端与本地客户端拿到同一份契约元信息。"""
    from starlette.testclient import TestClient

    from apcore.api import app

    with TestClient(app) as tc:
        client = ApcoreClient(client=tc)
        meta = client.meta()
    assert meta["contract_version"] == contract.CONTRACT_VERSION
    assert set(meta["statuses"]) == set(contract.STATUSES)
    assert set(meta["event_types"]) == set(contract.EVENT_TYPES)


def test_http_client_raises_typed_error(home):
    """服务端返回契约错误体 → 客户端抛对应类型的异常。"""
    from starlette.testclient import TestClient

    from apcore.api import app

    with TestClient(app) as tc:
        client = ApcoreClient(client=tc)
        with pytest.raises(NotFoundError):
            client.thread_state("no-such-thread")


# --------------------------------------------------------------------------
# 审批口径
# --------------------------------------------------------------------------


def test_auto_approve_readonly_only_allows_readonly():
    """默认审批口径：只读放行，改动类拒绝（替人做改动的决定不干）。"""
    from apcore.contract import ApprovalItemView, ApprovalView

    readonly = ApprovalView(
        id="a1",
        thread_id="t",
        items=[ApprovalItemView(call_id="c1", tool="read_file", summary="s", reason="r")],
    )
    assert auto_approve_readonly(readonly) == "approve"

    risky = ApprovalView(
        id="a2",
        thread_id="t",
        items=[ApprovalItemView(call_id="c2", tool="write_file", summary="s", reason="r")],
    )
    assert auto_approve_readonly(risky) == "reject"


# --------------------------------------------------------------------------
# 事件流
# --------------------------------------------------------------------------


def test_sse_lines_are_parsed_into_events():
    """SSE 文本 → 统一事件结构。"""
    lines = [
        "event: run.started",
        'data: {"run_id": "r1"}',
        "",
        "event: run.done",
        'data: {"status": "done"}',
        "",
    ]
    events = list(iter_sse_events(lines))
    assert [e.type for e in events] == ["run.started", "run.done"]
    assert events[0].data["run_id"] == "r1"


def test_sse_envelope_is_unwrapped():
    """服务端发的是 Event 信封，解析后拿到的应该是"事件内容"本身。

    不拆信封的后果：调用方拿到的事件里数据又多套了一层，
    按约定的字段去读全是空的——界面上就表现为"对话区一片空白"。
    """
    lines = [
        "event: run.state",
        'data: {"type": "run.state", "ts": "2026-01-01T00:00:00", '
        '"data": {"thread_id": "t1", "exists": true, "messages": []}}',
        "",
        "event: run.done",
        'data: {"type": "run.done", "ts": "2026-01-01T00:00:01", "data": {"status": "done"}}',
        "",
    ]
    events = list(iter_sse_events(lines))
    assert [e.type for e in events] == ["run.state", "run.done"]
    assert events[0].data["thread_id"] == "t1"
    assert events[0].data["exists"] is True
    assert events[0].ts == "2026-01-01T00:00:00"
    assert events[1].data["status"] == "done"


def test_event_stream_reaches_done(home):
    """事件流要真的能走到"任务结束"——状态回调的参数口径错了就会中途断流。"""
    client = LocalClient()
    run = client.run("读一下项目说明", dry=True)
    import time

    for _ in range(200):
        if client.get_run(run.run_id).status == contract.STATUS_AWAITING_ACCEPTANCE:
            break
        time.sleep(0.05)

    types = []
    for ev in client.events(run.run_id):
        types.append(ev.type)
        if ev.type in (contract.EVENT_RUN_DONE, contract.EVENT_RUN_FAILED):
            break
    assert contract.EVENT_RUN_STARTED in types
    assert contract.EVENT_RUN_DONE in types


# --------------------------------------------------------------------------
# 多租户隔离
# --------------------------------------------------------------------------


def test_threads_are_not_visible_across_tenants(home):
    """A 建的对话，B 看不见。"""
    a = LocalClient(tenant="default")
    b = LocalClient(tenant="team-b")

    run = a.run("A 的任务", dry=True)
    for _ in range(100):
        state = a.get_run(run.run_id)
        if contract.is_terminal(state.status):
            break
        import time

        time.sleep(0.05)

    assert any(t.thread_id == run.run_id for t in a.threads())
    assert all(t.thread_id != run.run_id for t in b.threads())


def test_cross_tenant_thread_read_is_not_found(home):
    """跨租户去读别人的线程 → 当作不存在（不泄露存在性）。"""
    a = LocalClient(tenant="default")
    b = LocalClient(tenant="team-b")
    run = a.run("A 的任务", dry=True)
    with pytest.raises(NotFoundError):
        b.thread_state(run.run_id)


def test_credentials_are_not_shared_across_tenants(home):
    """A 填的接入信息，B 用不上。"""
    a = LocalClient(tenant="default")
    b = LocalClient(tenant="team-b")
    a.set_credential("demo", api_key="sk-aaaabbbbccccdddd")

    from apcore.credentials import effective_credential

    assert effective_credential("demo").api_key == "sk-aaaabbbbccccdddd"
    with b._scope():
        assert effective_credential("demo").api_key == ""


def test_usage_is_billed_per_tenant(home):
    """用量分账：两个租户各记各的。"""
    from apcore.models import METER
    from apcore.tenancy import tenant_scope

    before_a = METER.snapshot("acct-a")["input_tokens"]
    before_b = METER.snapshot("acct-b")["input_tokens"]

    with tenant_scope("acct-a"):
        METER.record("m27", {"input_tokens": 100, "output_tokens": 20})
    with tenant_scope("acct-b"):
        METER.record("m27", {"input_tokens": 50, "output_tokens": 5})

    a_usage = METER.snapshot("acct-a")
    b_usage = METER.snapshot("acct-b")
    assert a_usage["input_tokens"] - before_a == 100
    assert b_usage["input_tokens"] - before_b == 50
    # 进程总量是各租户账的总和
    assert METER.snapshot()["input_tokens"] >= 150


def test_approval_lists_are_not_shared_across_tenants(home):
    """待批清单按租户各存一份。"""
    a = LocalClient(tenant="default")
    b = LocalClient(tenant="team-b")
    assert a.approvals() == []
    assert b.approvals() == []
