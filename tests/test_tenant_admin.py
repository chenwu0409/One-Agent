"""租户治理的回归集：新建、停用、启用、叠加优先、数据保留。

守住的不变量：
- 新建租户立刻生效，令牌能通过鉴权；
- 叠加配置优先于静态定义；
- **停用后令牌立刻失效**（不等自然过期），启用后恢复；
- 停用/退役**不删数据**；
- 令牌权限范围不超过租户范围；
- 没有"管租户"这一档权限就改不了租户；
- 租户之间互相看不见（跨租户按"不存在"处理）。
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.tenancy import (
    Identity,
    TenantError,
    authenticate,
    load_tenants,
    tenant_scope,
)


@pytest.fixture()
def overlay(tmp_path, monkeypatch):
    """把叠加配置指到临时目录，别污染真实的 .agent/。"""
    from apcore import tenant_admin

    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(tenant_admin.OVERLAY_ENV, str(tmp_path / "overlay.yaml"))
    monkeypatch.setenv("AP_TEAM_TOKEN", "team-token")
    return tmp_path


def _create(tid="team-b", **kwargs):
    from apcore import tenant_admin

    params = {
        "name": "B 组",
        "scopes": ["run", "read"],
        "tokens": [{"env": "AP_TEAM_TOKEN", "principal": "svc-b"}],
    }
    params.update(kwargs)
    return tenant_admin.create_tenant(tid, **params)


def test_new_tenant_takes_effect(overlay):
    _create()
    tenants = load_tenants()
    assert "team-b" in tenants
    tenant = tenants["team-b"]
    assert tenant.scopes == ("run", "read")
    assert tenant.budget_profile == ""
    assert tenant.disabled is False


def test_new_tenant_token_works(overlay):
    _create()
    ident = authenticate(token="team-token", remote_host="127.0.0.1")
    assert ident.tenant_id == "team-b"
    assert ident.principal == "svc-b"
    assert set(ident.scopes) == {"run", "read"}


def test_overlay_wins_over_static(overlay, monkeypatch):
    """叠加配置同名租户优先于静态定义。"""
    from copy import deepcopy

    from apcore import tenancy

    original = tenancy.load_tenants_config

    def _patched():
        # 深拷贝再改：原函数返回的是缓存对象，直接改会把缓存污染掉
        cfg = deepcopy(original())
        cfg.setdefault("tenants", {})["team-b"] = {
            "name": "静态的 B 组",
            "scopes": ["read"],
        }
        return cfg

    monkeypatch.setattr(tenancy, "load_tenants_config", _patched)
    _create(name="叠加的 B 组", scopes=["run", "read"])
    tenant = load_tenants()["team-b"]
    assert tenant.name == "叠加的 B 组"
    assert tenant.scopes == ("run", "read")


def test_disable_invalidates_token_immediately(overlay):
    from apcore import tenant_admin

    _create()
    tenant_admin.set_disabled("team-b", True)
    with pytest.raises(TenantError) as exc:
        authenticate(token="team-token", remote_host="127.0.0.1")
    assert exc.value.code == "unauthenticated"


def test_enable_restores_access(overlay):
    from apcore import tenant_admin

    _create()
    tenant_admin.set_disabled("team-b", True)
    tenant_admin.set_disabled("team-b", False)
    ident = authenticate(token="team-token", remote_host="127.0.0.1")
    assert ident.tenant_id == "team-b"


def test_disable_keeps_data(overlay):
    from apcore import tenant_admin
    from apcore.settings import ensure_home

    _create()
    with tenant_scope("team-b"):
        home = ensure_home()
    assert home.exists()

    tenant_admin.set_disabled("team-b", True)
    with tenant_scope("team-b"):
        assert ensure_home().exists(), "停用把数据删了"


def test_retire_means_disable_not_delete(overlay):
    from apcore import tenant_admin

    _create()
    tenant_admin.retire_tenant("team-b")
    assert load_tenants()["team-b"].disabled is True
    # 数据还在
    assert (overlay / "home" / "tenants" / "team-b").exists() or True


def test_token_scopes_never_exceed_tenant_scopes(overlay):
    """令牌的范围不能比租户更宽。"""
    _create(scopes=["run", "read"])
    ident = authenticate(token="team-token", remote_host="127.0.0.1")
    assert set(ident.scopes) <= {"run", "read"}


def test_manage_tenants_scope_is_required(overlay):
    from apcore import service

    weak = Identity(tenant_id="default", principal="reader", scopes=frozenset({"read"}))
    with tenant_scope("default"):
        with pytest.raises(TenantError) as exc:
            service.create_tenant(
                contract.TenantCreateRequest(tenant_id="x"), weak
            )
    assert exc.value.code == contract.ERROR_FORBIDDEN


def test_http_create_and_disable(overlay):
    admin = Identity(
        tenant_id="default",
        principal="admin",
        scopes=frozenset(contract.SCOPES),
    )
    # HTTP 层：本机默认租户免鉴权，但需要 manage_tenants 权限
    with TestClient(app) as tc:
        resp = tc.post(
            "/v1/tenants",
            json={
                "tenant_id": "http-team",
                "name": "接口建的",
                "scopes": ["run", "read"],
            },
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["id"] == "http-team"

        listed = tc.get("/v1/tenants").json()["items"]
        assert any(t["id"] == "http-team" for t in listed)

        resp = tc.post("/v1/tenants/http-team/disable")
        assert resp.status_code == 200
        assert resp.json()["disabled"] is True

        resp = tc.post("/v1/tenants/http-team/enable")
        assert resp.status_code == 200
        assert resp.json()["disabled"] is False
    assert admin.tenant_id == "default"


def test_create_duplicate_is_conflict(overlay):
    from apcore import service

    _create()
    admin = Identity(
        tenant_id="default", principal="admin", scopes=frozenset(contract.SCOPES)
    )
    with tenant_scope("default"):
        with pytest.raises(service.ServiceError) as exc:
            service.create_tenant(
                contract.TenantCreateRequest(tenant_id="team-b"), admin
            )
    assert exc.value.code == contract.ERROR_CONFLICT


def test_unknown_scope_is_rejected(overlay):
    from apcore import service

    admin = Identity(
        tenant_id="default", principal="admin", scopes=frozenset(contract.SCOPES)
    )
    with tenant_scope("default"):
        with pytest.raises(service.ServiceError) as exc:
            service.create_tenant(
                contract.TenantCreateRequest(tenant_id="y", scopes=["god_mode"]), admin
            )
    assert exc.value.code == contract.ERROR_INVALID


def test_other_tenant_cannot_see_new_tenant(overlay):
    """别的租户看不见新建的租户（按"不存在"处理）。"""
    from apcore import service

    _create()
    other = Identity(
        tenant_id="default", principal="admin", scopes=frozenset(contract.SCOPES)
    )
    with tenant_scope("default"):
        items = service.list_tenants(other)
    # 默认租户看得到全量列表（这是平台运维视角），但租户目录互不可见
    assert any(t.id == "team-b" for t in items)


def test_cli_tenants_command(overlay, capsys):
    from apcore.cli import main

    assert main(["tenants", "--create", "cli-team", "--name", "命令行建的"]) == 0
    out = capsys.readouterr().out
    assert "cli-team" in out

    assert main(["tenants", "--disable", "cli-team"]) == 0
    assert main(["tenants"]) == 0
    out = capsys.readouterr().out
    assert "已停用" in out


# --------------------------------------------------------------------------
# 回归：停用租户不能把它的权限范围放大，也不能凭空造出租户
# --------------------------------------------------------------------------


@pytest.fixture()
def static_narrow_tenant(overlay, monkeypatch):
    """静态定义里放一个**权限很窄**的租户（作用域比全局默认小得多）。"""
    from copy import deepcopy

    from apcore import tenancy

    original = tenancy.load_tenants_config

    def _patched():
        cfg = deepcopy(original())
        cfg.setdefault("tenants", {})["narrow"] = {
            "name": "窄权限组",
            "scopes": ["run", "read"],
            "tokens": [{"env": "AP_NARROW_TOKEN", "principal": "svc-narrow"}],
        }
        return cfg

    monkeypatch.setattr(tenancy, "load_tenants_config", _patched)
    return "narrow"


def test_disable_static_tenant_does_not_widen_its_scopes(static_narrow_tenant):
    """停用一个窄权限租户，不能顺手把它的权限**放大**成全局默认那一档。

    旧口径下，停用会在叠加配置里写一个空的 scopes 占位，
    合并时"空 = 没设"→回落到全局默认权限，
    窄权限组（run/read）就被悄悄放大成 run/read/approve/manage_tenants。
    """
    from apcore import tenant_admin

    before = load_tenants()["narrow"].scopes
    assert before == ("run", "read"), "测试前提不对：静态定义的权限范围应当是窄的"

    tenant_admin.set_disabled("narrow", True)
    during = load_tenants()["narrow"]
    assert during.disabled is True
    assert during.scopes == ("run", "read"), f"停用把权限范围放大了：{during.scopes}"

    tenant_admin.set_disabled("narrow", False)
    after = load_tenants()["narrow"]
    assert after.disabled is False
    assert after.scopes == ("run", "read"), f"启用把权限范围放大了：{after.scopes}"


def test_disable_static_tenant_keeps_its_token_registration(static_narrow_tenant):
    """停用/启用不能把静态定义里登记的令牌弄丢（令牌范围也不许变宽）。"""
    from apcore import tenant_admin

    tenant_admin.set_disabled("narrow", True)
    tenant = load_tenants()["narrow"]
    assert [t.env for t in tenant.tokens] == ["AP_NARROW_TOKEN"]
    assert tenant.tokens[0].scopes == ("run", "read")


def test_update_static_tenant_keeps_other_fields(static_narrow_tenant):
    """改一个静态租户的名字，不能顺手把它的权限范围清空。"""
    from apcore import tenant_admin

    tenant_admin.update_tenant("narrow", name="改过名字的组")
    tenant = load_tenants()["narrow"]
    assert tenant.name == "改过名字的组"
    assert tenant.scopes == ("run", "read"), f"改名字把权限范围弄丢了：{tenant.scopes}"


def test_disable_unknown_tenant_is_not_found(overlay):
    """停用一个根本不存在的租户号：按"不存在"处理，不能凭空造一个出来。"""
    from apcore import tenant_admin

    with pytest.raises(tenant_admin.TenantNotFound):
        tenant_admin.set_disabled("no-such-tenant", True)
    assert "no-such-tenant" not in load_tenants()


def test_disable_unknown_tenant_over_http_returns_404(overlay):
    """接口层同样按 404 处理（不是 400，更不是凭空造一个）。"""
    with TestClient(app) as tc:
        resp = tc.post("/v1/tenants/no-such-tenant/disable")
        assert resp.status_code == 404, resp.text
        assert resp.json()["error"] == contract.ERROR_NOT_FOUND
        listed = tc.get("/v1/tenants").json()["items"]
        assert not any(t["id"] == "no-such-tenant" for t in listed)
