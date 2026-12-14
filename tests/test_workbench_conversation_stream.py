"""工作台会话推送与对外正文（契约 v14 第十四节）。

这一组守住三件事：
1. 会话状态推送端点客户令牌可访问（白名单内），不可见会话被拒；
2. 推给界面的是**对外正文**：模型思考过程与产品加的通道标记都不出现；
3. 状态与正文都没变时不重复推（不制造无意义的刷新）。

**不调用模型、不消耗额度**：本地临时目录、本地令牌、假的状态读取。
"""
from __future__ import annotations

import json

import pytest
from starlette.testclient import TestClient

from apcore import contract, service, tenancy
from apcore.api import app
from apcore.tenancy import Identity, Tenant, TokenSpec
from apcore.workbench.access import customer_route_allowed
from apcore.workbench import project_api

TOKEN_ENV = "ONE_AGENT_WORKBENCH_STREAM_TOKEN"
TOKEN_VALUE = "workbench-stream-test-token"

#: 带内部包装的消息：思考过程与产品加的通道标记都不该进界面。
RAW_MESSAGES = [
    {"type": "human", "content": "【原话（逐字，不得改写）】\n广州天气怎样？"},
    {"type": "ai", "content": "<think>内部思考过程\n</think>\n目前查不到实时天气。\n\n【待批】"},
]


@pytest.fixture(scope="module")
def customer_client(tmp_path_factory):
    root = tmp_path_factory.mktemp("workbench-stream")
    patch = pytest.MonkeyPatch()
    patch.setenv("AP_HOME", str(root / "ap"))
    patch.setenv(TOKEN_ENV, TOKEN_VALUE)
    scopes = (contract.SCOPE_READ, contract.SCOPE_RUN)
    tenant = Tenant(id="surface", home=root / "tenant", scopes=scopes,
                    tokens=(TokenSpec(env=TOKEN_ENV, principal="customer", scopes=scopes),),
                    auth_required=True)
    patch.setattr(tenancy, "load_tenants", lambda: {"surface": tenant})
    try:
        with TestClient(app) as http:
            yield http, {"Authorization": f"Bearer {TOKEN_VALUE}", "X-Ap-Tenant": "surface"}
    finally:
        patch.undo()


def _identity(scopes=contract.SCOPES) -> Identity:
    return Identity(tenant_id="surface", principal="admin", scopes=frozenset(scopes))


def test_stream_route_is_inside_the_customer_allowlist():
    """会话推送是只读的客户安全路径（否则界面拿不到自动刷新）。"""
    assert customer_route_allowed("GET", "/v3/workbench/conversations/conv-1/stream") is True
    assert customer_route_allowed("POST", "/v3/workbench/conversations/conv-1/stream") is False


def test_customer_identity_can_open_the_stream(customer_client):
    """客户令牌能订阅会话推送（不是 403）。"""
    http, headers = customer_client
    with http.stream("GET", "/v3/workbench/conversations/conv-missing/stream?seconds=1",
                     headers=headers) as response:
        assert response.status_code in (200, 404), response.status_code


def test_client_view_strips_internal_wrappers(monkeypatch):
    """对外正文：思考过程与产品加的通道标记都不出现（v14 第 14.5 节）。"""
    monkeypatch.setattr(service, "thread_messages", lambda *args, **kwargs: list(RAW_MESSAGES))

    class _Run:
        status = "awaiting_user"

    monkeypatch.setattr(service, "get_run", lambda *args, **kwargs: _Run())
    monkeypatch.setattr(project_api, "_visible_conversation",
                        lambda conversation_id, identity: {"conversation_id": conversation_id})

    customer = _identity((contract.SCOPE_READ, contract.SCOPE_RUN))
    view = project_api.messages("conv-1", customer, view="client")
    assert "<think>" not in view.items[1].content
    assert "内部思考过程" not in view.items[1].content
    assert "【原话（逐字，不得改写）】" not in view.items[0].content
    assert view.items[0].content.strip() == "广州天气怎样？"
    assert view.items[1].content.endswith("【待批】")


def test_internal_view_is_unchanged_without_client_flag(monkeypatch):
    """不带 client 标记时口径不变：内部主体仍拿原文（v10 第十节）。"""
    monkeypatch.setattr(service, "thread_messages", lambda *args, **kwargs: list(RAW_MESSAGES))

    class _Run:
        status = "awaiting_user"

    monkeypatch.setattr(service, "get_run", lambda *args, **kwargs: _Run())
    monkeypatch.setattr(project_api, "_visible_conversation",
                        lambda conversation_id, identity: {"conversation_id": conversation_id})

    approver = _identity()
    view = project_api.messages("conv-1", approver)
    assert "<think>" in view.items[1].content


def test_stream_pushes_only_on_change(monkeypatch):
    """状态与正文都没变时不重复推（不制造无意义的刷新）。"""
    calls = {"count": 0}

    def _items(conversation_id, identity, *, customer):
        calls["count"] += 1
        return "awaiting_user", tuple(
            project_api.ConversationMessage(role=message["type"], content=message["content"])
            for message in RAW_MESSAGES), []

    monkeypatch.setattr(project_api, "_conversation_items", _items)
    monkeypatch.setattr(project_api, "_visible_conversation",
                        lambda conversation_id, identity: {"conversation_id": conversation_id})

    snapshots = list(project_api.conversation_stream(
        "conv-1", _identity(), interval=0.01, max_seconds=5, idle_ticks=2))
    assert len(snapshots) == 1, "内容没变就不该再推"
    assert snapshots[0].status == "awaiting_user"


def test_stream_event_carries_the_customer_projection(monkeypatch):
    """推出去的每一帧都是对外正文。"""
    monkeypatch.setattr(service, "thread_messages", lambda *args, **kwargs: list(RAW_MESSAGES))

    class _Run:
        status = "awaiting_user"

    monkeypatch.setattr(service, "get_run", lambda *args, **kwargs: _Run())
    monkeypatch.setattr(project_api, "_visible_conversation",
                        lambda conversation_id, identity: {"conversation_id": conversation_id})

    snapshots = list(project_api.conversation_stream(
        "conv-1", _identity(), interval=0.01, max_seconds=5, idle_ticks=1))
    payload = json.loads(json.dumps(snapshots[0].model_dump(), ensure_ascii=False))
    assert "<think>" not in json.dumps(payload, ensure_ascii=False)
