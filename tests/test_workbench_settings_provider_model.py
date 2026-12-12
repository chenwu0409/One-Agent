"""设置页两个配置位（契约 v19 第十九节）。

设置页拆成两块：**服务来源**（地址 + 密钥）与**模型**（只填模型名）。
本回归盯住的是拆开之后必须成立的几件事：

1. **来源级连通性测试单独一条入口**（`POST /v1/providers/test`）——
   它只回答"这个服务接上了吗"，不涉及具体模型。
2. **模型位复用来源位已配好的接入信息**——
   登记模型只填模型名，地址与密钥用来源位存好的那份，模型位不重复填。
3. **来源没配好就明确拒绝**——不静默失败，也不拿默认值凑数。
4. **运行时模型跟随来源当前的接入信息**——
   改了来源的密钥，挂在它下面的模型跟着走。
5. **桌面路由白名单含这四个新入口**——不然界面调不到。
6. **测完连通性不清空已填内容**（界面侧口径）。

实测口径：真实 HTTP 请求 + 真实凭证存储（不连外网，来源级测试用假的上游）。
"""
from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.tenancy import Tenant, TokenSpec

ROOT = Path(__file__).resolve().parents[1]
TENANT_ID = "setting-test"


@pytest.fixture()
def clients(tmp_path, monkeypatch):
    """两个身份：内部（能管接入信息）与客户（只能读跑）。"""
    from apcore import tenancy

    monkeypatch.setenv("AP_SETTING_TEST_TOKEN", "token-internal")
    monkeypatch.setenv("AP_SETTING_TEST_TOKEN_CUSTOMER", "token-customer")
    internal = (contract.SCOPE_READ, contract.SCOPE_RUN, contract.SCOPE_APPROVE,
                contract.SCOPE_MANAGE_CREDENTIALS)
    customer = (contract.SCOPE_READ, contract.SCOPE_RUN)
    tenant = Tenant(
        id=TENANT_ID, home=tmp_path / "tenant", scopes=internal,
        tokens=(
            TokenSpec(env="AP_SETTING_TEST_TOKEN", principal="desktop", scopes=internal),
            TokenSpec(env="AP_SETTING_TEST_TOKEN_CUSTOMER", principal="alice", scopes=customer),
        ),
        auth_required=True,
    )
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {TENANT_ID: tenant})
    _forget_credentials()
    client = TestClient(app)

    def call(who: str, method: str, path: str, **kwargs):
        token = "token-internal" if who == "internal" else "token-customer"
        return client.request(
            method, path,
            headers={"Authorization": f"Bearer {token}", "X-Ap-Tenant": TENANT_ID},
            **kwargs,
        )

    yield call
    _forget_credentials()


def _forget_credentials() -> None:
    """清掉后台内存里的接入信息（免得上一条用例的残留影响下一条）。"""
    from apcore.credentials import _STORE

    with _STORE.lock:
        _STORE.items.clear()


@pytest.fixture()
def fake_upstream(monkeypatch):
    """把来源级测试指到一个假的上游：不连外网，只回一份模型清单。"""
    from apcore import models

    def _fake(*, base_url: str, api_key: str = "", timeout: int = 20):
        return {"ok": True, "latency_ms": 7, "models": ["model-a", "model-b"], "error": ""}

    monkeypatch.setattr(models, "list_provider_models", _fake)
    return _fake


def _save_credential(clients, provider: str, base_url: str, api_key: str):
    saved = clients("internal", "POST", "/v1/credentials",
                    json={"provider": provider, "base_url": base_url, "api_key": api_key,
                          "persist": False})
    assert saved.status_code == 200, saved.text
    return saved.json()


# ---------------------------------------------------------------- 来源位

def test_provider_test_has_its_own_entry(clients, fake_upstream):
    """来源级连通性测试走自己那条入口，返回这个来源下的模型清单。"""
    _save_credential(clients, "custom", "https://example.test/v1", "sk-test-key")
    answered = clients("internal", "POST", "/v1/providers/test",
                       json={"provider": "custom"})
    assert answered.status_code == 200, answered.text
    body = answered.json()
    assert body["ok"] is True
    assert body["models"] == ["model-a", "model-b"]
    assert body["base_url"] == "https://example.test/v1"


def test_provider_test_uses_the_address_just_typed(clients, monkeypatch):
    """地址与密钥可以现填现测，不必先保存。"""
    from apcore import models

    seen = {}

    def _fake(*, base_url: str, api_key: str = "", timeout: int = 20):
        seen["base_url"] = base_url
        seen["api_key"] = api_key
        return {"ok": True, "latency_ms": 1, "models": [], "error": ""}

    monkeypatch.setattr(models, "list_provider_models", _fake)
    answered = clients("internal", "POST", "/v1/providers/test",
                       json={"provider": "custom", "base_url": "https://typed.test/v1",
                             "api_key": "sk-typed"})
    assert answered.status_code == 200, answered.text
    assert seen["base_url"] == "https://typed.test/v1"
    assert seen["api_key"] == "sk-typed"


def test_provider_test_does_not_save_anything(clients, fake_upstream):
    """连通性测试只是看一眼通不通，不落盘。"""
    from apcore import tenancy
    from apcore.credentials import runtime_credential

    clients("internal", "POST", "/v1/providers/test",
            json={"provider": "custom", "base_url": "https://example.test/v1",
                  "api_key": "sk-not-saved"})
    with tenancy.tenant_scope(TENANT_ID):
        assert runtime_credential("custom") is None


def test_provider_test_says_what_is_missing(clients):
    """缺地址或缺密钥时明确说缺什么，不给一句"不通"。"""
    no_url = clients("internal", "POST", "/v1/providers/test",
                     json={"provider": "custom", "base_url": "", "api_key": "sk-x"})
    assert no_url.status_code == 200
    assert "地址" in no_url.json()["error"]

    no_key = clients("internal", "POST", "/v1/providers/test",
                     json={"provider": "custom", "base_url": "https://example.test/v1",
                           "api_key": ""})
    assert no_key.status_code == 200
    assert "API Key" in no_key.json()["error"]


# ---------------------------------------------------------------- 模型位

def test_model_entry_reuses_the_provider_credential(clients, fake_upstream):
    """模型位只填模型名：地址与密钥用来源位存好的那份。"""
    _save_credential(clients, "custom", "https://example.test/v1", "sk-test-key")
    added = clients("internal", "POST", "/v1/models",
                    json={"provider": "custom", "model": "my-model"})
    assert added.status_code == 200, added.text
    body = added.json()
    assert body["model"] == "my-model"
    assert body["base_url"] == "https://example.test/v1"
    assert body["runtime"] is True

    from apcore import models

    spec = models.get_spec(body["key"])
    assert spec.base_url == "https://example.test/v1"
    assert spec.api_key == "sk-test-key"


def test_model_entry_is_refused_when_the_provider_is_not_ready(clients, fake_upstream):
    """来源位还没配好就明确拒绝，不静默失败。"""
    refused = clients("internal", "POST", "/v1/models",
                      json={"provider": "not-configured", "model": "my-model"})
    assert refused.status_code == 400, refused.text
    assert "服务来源" in refused.json()["message"]


def test_model_entry_needs_a_key_for_sources_that_need_one(clients, fake_upstream):
    """需要密钥的来源：没配密钥就明确拒绝。"""
    _save_credential(clients, "custom", "https://example.test/v1", "")
    refused = clients("internal", "POST", "/v1/models",
                      json={"provider": "custom", "model": "my-model"})
    assert refused.status_code == 400, refused.text
    assert "API Key" in refused.json()["message"]


def test_runtime_model_follows_the_current_provider_credential(clients, fake_upstream):
    """改了来源的密钥，挂在它下面的模型跟着走。"""
    _save_credential(clients, "custom", "https://example.test/v1", "sk-old")
    added = clients("internal", "POST", "/v1/models",
                    json={"provider": "custom", "model": "my-model"})
    key = added.json()["key"]

    from apcore import models

    assert models.get_spec(key).api_key == "sk-old"

    _save_credential(clients, "custom", "https://example.test/v1", "sk-new")
    assert models.get_spec(key).api_key == "sk-new"

    # 来源被清掉密钥，模型也就不再有密钥。
    cleared = clients("internal", "DELETE", "/v1/credentials/custom")
    assert cleared.status_code == 200, cleared.text
    assert models.get_spec(key).api_key == ""


# ---------------------------------------------------------------- 权限

def test_customer_token_cannot_touch_the_two_config_slots(clients, fake_upstream):
    """没有"管理接入信息"权限的客户令牌不能登记接入信息或模型。"""
    assert clients("customer", "POST", "/v1/providers/test",
                   json={"provider": "custom"}).status_code == 403
    assert clients("customer", "POST", "/v1/models",
                   json={"provider": "custom", "model": "x"}).status_code == 403
    assert clients("customer", "POST", "/v1/credentials",
                   json={"provider": "custom", "api_key": "sk-x"}).status_code == 403


def test_desktop_identity_carries_the_needed_scope():
    """桌面那枚一次性身份带着"管理接入信息"的权限，设置页才调得动。"""
    from apcore import tenancy

    assert contract.SCOPE_MANAGE_CREDENTIALS in tenancy.LAUNCH_SCOPES


# ---------------------------------------------------------------- 路由与界面

def test_both_entries_are_on_the_http_surface():
    """两个配置位都有对外入口。"""
    paths = app.openapi()["paths"]
    assert "/v1/providers/test" in paths
    assert "/v1/models" in paths
    assert "post" in paths["/v1/providers/test"]
    assert "post" in paths["/v1/models"]


def test_desktop_route_allowlist_has_the_new_entries():
    """桌面白名单含这四个新入口——不然界面调不到。"""
    text = (ROOT / "desktop" / "main.cjs").read_text(encoding="utf-8")
    for name, route in (
        ("testProvider", "/v1/providers/test"),
        ("registerModel", "'POST', '/v1/models'"),
        ("setCredential", "'POST', '/v1/credentials'"),
        ("clearCredential", "/v1/credentials/"),
    ):
        assert name in text, name
        assert route in text, route


def test_settings_page_keeps_what_was_typed():
    """测完连通性、重绘之后，已填的地址与模型名还在。"""
    text = (ROOT / "desktop" / "renderer" / "app.js").read_text(encoding="utf-8")
    # 表单值存在界面状态里（不是只活在 DOM 变量里）。
    assert "state.settings" in text
    assert "settingsDraft" in text
    assert "boundInput" in text
    # 重绘不清空已填内容：整块清空只发生在"切换身份"时。
    assert text.count("state.settings = {") == 1
    assert "function clearIdentity" in text
    # 模型位不再重复填地址与密钥（登记模型只给来源与模型名）。
    assert "registerModel" in text
    register_call = text[text.index("api.call('registerModel'"):].split("}),")[0]
    assert "base_url" not in register_call
    assert "api_key" not in register_call
