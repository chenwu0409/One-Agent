"""约束台账对外接口的回归集。

用户说过的约束是用户资产，外部系统要能查得到、也撤得掉。
守住的不变量：
- HTTP / SDK 都能列出当前生效的约束；
- 撤销是**追加一条撤销记录**，不删历史；
- 撤销一条不存在的约束按"不存在"处理（404），不泄露别的租户的存在性；
- 读台账要读权限，撤台账要"给结论"那一档权限；
- 跨租户看不见。
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.memory import layers
from apcore.tenancy import Identity, tenant_scope


@pytest.fixture()
def with_constraint(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    with tenant_scope("default"):
        entry_id = layers.append_constraint(
            "以后改动前必须先跑回归测试。", source="test", fp="fp-test"
        )
    return entry_id


def test_http_lists_constraints(with_constraint):
    with TestClient(app) as tc:
        resp = tc.get("/v1/constraints")
        assert resp.status_code == 200
        ids = [i["id"] for i in resp.json()["items"]]
        assert with_constraint in ids


def test_http_revoke_appends_record(with_constraint):
    with TestClient(app) as tc:
        resp = tc.post(f"/v1/constraints/{with_constraint}/revoke")
        assert resp.status_code == 200
        assert resp.json()["replaces"] == with_constraint

        active = [i["id"] for i in tc.get("/v1/constraints").json()["items"]]
        assert with_constraint not in active

        everything = tc.get("/v1/constraints?include_all=true").json()["items"]
        assert with_constraint in [i["id"] for i in everything], "撤销把历史删了"


def test_revoke_unknown_is_not_found(with_constraint):
    with TestClient(app) as tc:
        resp = tc.post("/v1/constraints/K-999/revoke")
        assert resp.status_code == 404
        assert resp.json()["error"] == contract.ERROR_NOT_FOUND


def test_sdk_lists_and_revokes(with_constraint):
    from apcore.sdk import LocalClient

    client = LocalClient(tenant="default")
    listed = client.list_constraints()
    assert any(c.id == with_constraint for c in listed)

    revoked = client.revoke_constraint(with_constraint)
    assert revoked.replaces == with_constraint
    assert all(c.id != with_constraint for c in client.list_constraints())


def test_read_scope_can_list_but_not_revoke(with_constraint):
    from apcore import service
    from apcore.tenancy import TenantError

    reader = Identity(tenant_id="default", principal="reader", scopes=frozenset({"read"}))
    with tenant_scope("default"):
        assert service.list_constraints(reader)
        with pytest.raises(TenantError) as exc:
            service.revoke_constraint(with_constraint, reader)
    assert exc.value.code == contract.ERROR_FORBIDDEN


def test_other_tenant_sees_nothing(with_constraint):
    from apcore import service

    ident = Identity(
        tenant_id="tenant-b", principal="b", scopes=frozenset({"read", "approve"})
    )
    with tenant_scope("tenant-b"):
        assert service.list_constraints(ident) == []
