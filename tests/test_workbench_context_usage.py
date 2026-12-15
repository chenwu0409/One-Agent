"""上下文占用（契约 v39 第三十九节）。

这一组守住三件事：

1. **用掉的**是上一次真正送进模型的那份载荷的 token 估算——
   不是整段对话的原始长度（模型看不见的东西不算占窗口）；
2. **分母**是真正用得上去的天花板（预算档案里的 `effective`），
   不是模型标称的窗口；
3. **量不到就不显示**——界面不拿别的数凑一条水位线。
"""
from __future__ import annotations

import pytest

from apcore import contract, service
from apcore.tenancy import Identity
from apcore.workbench import context_view, project_api


def _identity(scopes=contract.SCOPES) -> Identity:
    return Identity(tenant_id="surface", principal="admin", scopes=frozenset(scopes))


def test_used_tokens_come_from_the_payload_report():
    """用掉的＝送进模型那份载荷的估算（`payload_report.total_tokens`）。"""
    usage = context_view.context_usage({"total_tokens": 58800}, "m27")
    assert usage.available is True
    assert usage.used_tokens == 58800
    # m27 的有效天花板是 140000：58800 / 140000 ≈ 42%。
    assert usage.effective == 140000
    assert usage.percent == pytest.approx(0.42, abs=0.001)


def test_the_denominator_is_the_usable_ceiling_not_the_nominal_window():
    """分母是 `effective`（用得上去的天花板），不是标称的 `context_window`。"""
    usage = context_view.context_usage({"total_tokens": 58800}, "m27")
    assert usage.context_window == 204800
    assert usage.effective == 140000
    assert usage.percent < 0.5, "拿标称窗口当分母会把占比算小"


def test_the_profile_actually_used_decides_the_window():
    """换模型就换窗口——不能拿默认档案顶替（占比会算错）。"""
    m27 = context_view.context_usage({"total_tokens": 58800}, "m27")
    m3 = context_view.context_usage({"total_tokens": 58800}, "m3")
    assert m27.effective == 140000
    assert m3.effective == 700000
    assert m3.percent < m27.percent
    assert m3.profile == "m3"


def test_the_two_compression_lines_are_reported():
    """离软线／硬线还有多远——这是主人最想提前知道的事。"""
    usage = context_view.context_usage(
        {"total_tokens": 130000, "over_soft": True}, "m27"
    )
    assert usage.soft == 120000
    assert usage.hard == 150000
    assert usage.over_soft is True
    assert usage.to_soft == 120000 - 130000
    assert usage.to_hard == 150000 - 130000


def test_nothing_to_measure_means_no_gauge():
    """量不到就不显示（`available=False`）——不拿别的数凑一条水位线。"""
    usage = context_view.context_usage({}, "m27")
    assert usage.available is False
    assert usage.used_tokens == 0
    assert usage.percent == 0.0


def test_the_service_reads_the_running_round(monkeypatch):
    """服务层按这一轮的实际档案取数。"""
    from apcore import webui

    monkeypatch.setattr(
        webui,
        "thread_usage_view",
        lambda thread_id, store=None: {
            "exists": True,
            "payload_report": {"total_tokens": 42000},
            "run_credentials": {"profile": "m3"},
        },
    )
    usage = service.thread_context("conv-1", _identity())
    assert usage.available is True
    assert usage.used_tokens == 42000
    assert usage.profile == "m3"


def test_the_conversation_carries_the_gauge(monkeypatch):
    """会话消息响应里带着水位线——界面据此画那一格。"""
    monkeypatch.setattr(service, "thread_messages", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        service,
        "thread_context",
        lambda *args, **kwargs: context_view.context_usage(
            {"total_tokens": 58800}, "m27"
        ),
    )

    class _Run:
        status = "idle"

    monkeypatch.setattr(service, "get_run", lambda *args, **kwargs: _Run())
    monkeypatch.setattr(
        project_api,
        "_visible_conversation",
        lambda conversation_id, identity: {"conversation_id": conversation_id},
    )

    snapshot = project_api.messages("conv-1", _identity())
    assert snapshot.context.available is True
    assert snapshot.context.used_tokens == 58800
    assert snapshot.context.percent == pytest.approx(0.42, abs=0.001)


def test_a_new_conversation_has_no_gauge(monkeypatch):
    """还没跑过的会话没有水位线——不显示，不报错。"""
    monkeypatch.setattr(service, "thread_messages", lambda *args, **kwargs: [])

    class _Run:
        status = "new"

    monkeypatch.setattr(service, "get_run", lambda *args, **kwargs: _Run())
    monkeypatch.setattr(
        project_api,
        "_visible_conversation",
        lambda conversation_id, identity: {"conversation_id": conversation_id},
    )
    monkeypatch.setattr(
        service,
        "thread_context",
        lambda *args, **kwargs: context_view.ContextUsage(),
    )

    snapshot = project_api.messages("conv-1", _identity())
    assert snapshot.context.available is False
