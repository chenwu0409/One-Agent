"""「Agent 做了什么」的过程明细（契约 v25 第 25.3 节）。

这一组守住三件事：

1. **工具调用与工具结果归到同一段**——界面上一个折叠块＝"这一段做了什么"；
2. **思考过程单独成项**，不混进正文；
3. **只给内部主体**：客户身份拿不到过程明细，正文照旧是裁剪过的。
"""
from __future__ import annotations

import pytest

from apcore import contract, service
from apcore.workbench import project_api
from apcore.tenancy import Identity

RAW = [
    {"type": "human", "content": "看一下项目里的说明文件"},
    {"type": "ai", "content": "<think>先读说明文件</think>"},
    {"type": "ai", "content": "",
     "tool_calls": [{"id": "c1", "name": "read_file",
                     "args": {"path": "README.md"}}]},
    {"type": "tool", "name": "read_file", "content": "这是项目说明", "status": "success"},
    {"type": "ai", "content": "项目说明里写了三件事。"},
]


def _identity(scopes=contract.SCOPES) -> Identity:
    return Identity(tenant_id="surface", principal="admin", scopes=frozenset(scopes))


@pytest.fixture()
def _messages(monkeypatch):
    monkeypatch.setattr(service, "thread_messages", lambda *args, **kwargs: list(RAW))

    class _Run:
        status = "idle"

    monkeypatch.setattr(service, "get_run", lambda *args, **kwargs: _Run())
    monkeypatch.setattr(project_api, "_visible_conversation",
                        lambda conversation_id, identity: {"conversation_id": conversation_id})


def test_tool_call_and_result_share_one_segment():
    """发起与结果归到同一段——**合成一条**（契约 v34 第 34.2 条第 3 款）。

    以前是拆成两行（"已发起"一行、"已完成"一行），主人要点两下才看得到
    "跑的是什么、跑出了什么"；现在一条就够。
    """
    from apcore.workbench import process_view

    segments = process_view.segments(RAW)
    # 第 2 条（索引 2）是带工具调用的助手消息：发起与结果合成一条。
    entries = [item for item in segments[2] if item["kind"] == "tool"]
    assert len(entries) == 1, entries
    assert entries[0]["name"] == "read_file"
    assert entries[0]["status"] == "已完成"
    assert "这是项目说明" in entries[0]["result"]


def test_thinking_is_its_own_action():
    """思考单独成项，不混进正文。"""
    from apcore.workbench import process_view

    segments = process_view.segments(RAW)
    thinking = [item for item in segments[1] if item["kind"] == "thinking"]
    assert thinking and "先读说明文件" in thinking[0]["detail"]


def test_internal_identity_gets_actions_customer_does_not(_messages):
    """带"人批准"权限的内部主体拿得到过程明细；客户身份拿不到。"""
    approver = project_api.messages("conv-1", _identity())
    assert approver.items[-1].actions, "内部主体应看到这一段做了什么"

    customer = project_api.messages(
        "conv-1", _identity((contract.SCOPE_READ, contract.SCOPE_RUN)), view="client")
    assert customer.items[-1].actions == [], "客户身份拿不到过程明细"
    assert "<think>" not in customer.items[-1].content


LIVE_RAW = [
    {"type": "human", "content": "看一下项目里的说明文件"},
    {"type": "ai", "content": "<think>先读说明文件</think>"},
    {"type": "ai", "content": "",
     "tool_calls": [{"id": "c1", "name": "read_file",
                     "args": {"path": "README.md"}}]},
    {"type": "tool", "name": "read_file", "content": "这是项目说明", "status": "success"},
]


def test_live_actions_show_the_part_that_is_still_running(monkeypatch):
    """这一轮还没落成正文的那一段，单独给界面做「正在做什么」（契约 v26 第 26.1 节）。"""
    monkeypatch.setattr(service, "thread_messages", lambda *args, **kwargs: list(LIVE_RAW))

    class _Run:
        status = "running"

    monkeypatch.setattr(service, "get_run", lambda *args, **kwargs: _Run())
    monkeypatch.setattr(project_api, "_visible_conversation",
                        lambda conversation_id, identity: {"conversation_id": conversation_id})

    approver = project_api.messages("conv-1", _identity())
    assert approver.live_actions, "还没落成正文的那一段应当单独给出来"
    names = [item.name for item in approver.live_actions]
    assert "read_file" in names

    customer = project_api.messages(
        "conv-1", _identity((contract.SCOPE_READ, contract.SCOPE_RUN)), view="client")
    assert customer.live_actions == [], "客户身份拿不到「正在做什么」"


def test_stream_pushes_when_only_actions_change(monkeypatch):
    """过程明细变了也要推一次——不然界面上的「正在做什么」不会动。

    这正是所有者 2026-12-14 反馈的现象：只看正文长度时，
    只有工具动作、没有正文变化的那一段推不出去。
    """
    from apcore.workbench.project_api import ActionView

    state = {"step": 0}

    def _items(conversation_id, identity, customer=True):
        state["step"] += 1
        # 状态与正文一直不变，只有"正在做什么"在变。
        return ("running", (), [
            ActionView(kind="tool", name="read_file", detail=f"第 {state['step']} 次",
                       status="已发起"),
        ])

    monkeypatch.setattr(project_api, "_visible_conversation",
                        lambda conversation_id, identity: {"conversation_id": conversation_id})
    monkeypatch.setattr(project_api, "_conversation_items", _items)

    snapshots = list(project_api.conversation_stream(
        "conv-1", _identity(), interval=0.01, max_seconds=1, idle_ticks=2,
    ))
    assert len(snapshots) >= 2, "过程明细变了就该再推一次"
    assert snapshots[0].live_actions, "推送里要带着正在做什么"
