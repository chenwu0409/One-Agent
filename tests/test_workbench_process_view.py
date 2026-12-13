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
    """发起与结果归到同一段。"""
    from apcore.workbench import process_view

    segments = process_view.segments(RAW)
    # 第 2 条（索引 2）是带工具调用的助手消息：它自己带"已发起"，
    # 后面那条工具结果也归它。
    names = [(item["name"], item["status"]) for item in segments[2]]
    assert ("read_file", "已发起") in names
    assert ("read_file", "success") in names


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
