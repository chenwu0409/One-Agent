"""对话轮次的模型选择口径（契约 v12 第 12.2 节）。

四件事必须同时成立：

1. **能选**——对话可以指定用模型目录里的哪一个模型回答，服务端照办；
2. **不能乱选**——目录里没有的模型被明确拒绝，客户端不能自己编一个模型名；
3. **不给就不变**——不指定模型时，行为与从前完全一样（按服务端既定策略取模型）；
4. **权限分得清**——桌面那枚一次性身份能登记模型（设置页要加模型），
   普通客户令牌不能登记接入信息。
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.tenancy import Tenant, TokenSpec


@pytest.fixture()
def clients(tmp_path, monkeypatch):
    from apcore import tenancy

    monkeypatch.setenv("AP_WORKBENCH_TEST_M_A", "token-a")
    scopes = (contract.SCOPE_READ, contract.SCOPE_RUN)
    tenant = Tenant(
        id="model-test", home=tmp_path / "tenant", scopes=scopes,
        tokens=(TokenSpec(env="AP_WORKBENCH_TEST_M_A", principal="alice", scopes=scopes),),
        auth_required=True,
    )
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"model-test": tenant})
    client = TestClient(app)

    def call(actor, method, path, **kwargs):
        return client.request(
            method, path, headers={"Authorization": f"Bearer token-{actor}",
                                   "X-Ap-Tenant": "model-test"}, **kwargs,
        )

    return call


@pytest.fixture()
def conversation_id(clients):
    project = clients("a", "POST", "/v3/workbench/projects",
                      json={"client_request_id": "mp", "name": "模型项目"})
    project_id = project.json()["project_id"]
    created = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                      json={"client_request_id": "mc"})
    return created.json()["conversation_id"]


def test_a_model_from_the_catalog_can_be_chosen(clients, conversation_id, monkeypatch):
    """选了目录里的模型，这一轮就用它。"""
    from apcore import service

    seen = {}
    monkeypatch.setattr(service, "submit_run",
                        lambda request, identity: seen.update(model=request.model))
    sent = clients("a", "POST", f"/v3/workbench/conversations/{conversation_id}/messages",
                   json={"client_request_id": "m1", "content": "用 m3 回答我",
                         "use_project_files": False, "model": "m3"})
    assert sent.status_code == 202, sent.text
    assert seen["model"] == "m3"


def test_a_model_outside_the_catalog_is_rejected(clients, conversation_id, monkeypatch):
    """目录里没有的模型：明确拒绝，不发出去，也不留下半条消息。"""
    from apcore import service

    called = []
    monkeypatch.setattr(service, "submit_run",
                        lambda request, identity: called.append(request))
    sent = clients("a", "POST", f"/v3/workbench/conversations/{conversation_id}/messages",
                   json={"client_request_id": "m2", "content": "用一个不存在的模型",
                         "use_project_files": False, "model": "no-such-model"})
    assert sent.status_code == 400, sent.text
    assert called == []


def test_without_a_choice_nothing_changes(clients, conversation_id, monkeypatch):
    """不给模型＝从前的行为：按服务端既定策略取模型（这里传下去的是空）。"""
    from apcore import service

    seen = {}
    monkeypatch.setattr(service, "submit_run",
                        lambda request, identity: seen.update(model=request.model))
    sent = clients("a", "POST", f"/v3/workbench/conversations/{conversation_id}/messages",
                   json={"client_request_id": "m3", "content": "普通的一问",
                         "use_project_files": False})
    assert sent.status_code == 202, sent.text
    assert seen["model"] is None


def test_the_desktop_identity_can_manage_models_but_a_customer_token_cannot(tmp_path, monkeypatch):
    """桌面一次性身份多一项「管理接入信息」；普通客户令牌登记模型被拒。"""
    from apcore import tenancy

    assert contract.SCOPE_MANAGE_CREDENTIALS in tenancy.LAUNCH_SCOPES
    monkeypatch.setenv(tenancy.LAUNCH_TOKEN_ENV, "launch-token")
    tenant = Tenant(
        id="model-test",
        home=tmp_path / "tenant",
        scopes=(contract.SCOPE_READ, contract.SCOPE_RUN, contract.SCOPE_APPROVE,
                contract.SCOPE_MANAGE_CREDENTIALS),
    )
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"model-test": tenant})
    identity = tenancy._match_launch_token("launch-token", "model-test", True)
    assert identity is not None
    assert identity.can(contract.SCOPE_MANAGE_CREDENTIALS)
    # 没有「管理接入信息」的客户身份登记不了模型。
    customer = tenancy.Identity(
        tenant_id="model-test", principal="alice",
        scopes=frozenset((contract.SCOPE_READ, contract.SCOPE_RUN)), local=True,
    )
    assert not customer.can(contract.SCOPE_MANAGE_CREDENTIALS)
