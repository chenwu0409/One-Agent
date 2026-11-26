"""访问令牌的回归集：签发出来的令牌，必须"能用、能收、能查"。

保护的不变量：
- 签发的令牌能通过鉴权，主体与权限范围与登记的一致；
- 明文只出现一次（落盘只有哈希）；
- 吊销后立即失效；过期自动失效；
- 令牌不跨租户；
- 多把令牌并存，吊销一把不影响另一把；
- 对外视图只有元信息与掩码，没有明文；
- 没有"管令牌"权限的人签发不了令牌。
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from apcore import contract
from apcore.tenancy import Identity, TenantError, authenticate, tenant_scope


def _issue(tenant="default", **kwargs):
    from apcore import tokens as tokens_mod

    with tenant_scope(tenant):
        return tokens_mod.issue(tenant, **kwargs)


def test_issued_token_authenticates(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    record, secret = _issue(principal="svc-a", scopes=["run", "read"])
    ident = authenticate(token=secret, remote_host="127.0.0.1")
    assert ident.tenant_id == "default"
    assert ident.principal == "svc-a"
    assert set(ident.scopes) == {"run", "read"}
    assert record["id"]


def test_plaintext_never_hits_disk(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    from apcore import tokens as tokens_mod

    record, secret = _issue(principal="svc-a")
    ledger = tokens_mod.ledger_path("default").read_text(encoding="utf-8")
    assert secret not in ledger
    assert record["hash"] in ledger


def test_revoked_token_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    from apcore import tokens as tokens_mod

    record, secret = _issue()
    tokens_mod.revoke("default", record["id"])
    with pytest.raises(TenantError) as exc:
        authenticate(token=secret, remote_host="127.0.0.1")
    assert exc.value.code == "unauthenticated"


def test_expired_token_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    past = (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds")
    _, secret = _issue(expires_at=past)
    with pytest.raises(TenantError) as exc:
        authenticate(token=secret, remote_host="127.0.0.1")
    assert exc.value.code == "unauthenticated"


def test_token_cannot_cross_tenant(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    _, secret = _issue()
    with pytest.raises(TenantError) as exc:
        authenticate(token=secret, tenant_hint="other", remote_host="127.0.0.1")
    assert exc.value.code == "forbidden"


def test_two_tokens_are_independent(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    from apcore import tokens as tokens_mod

    first, first_secret = _issue(label="调度器")
    second, second_secret = _issue(label="控制台")
    tokens_mod.revoke("default", first["id"])
    # 吊销一把，另一把照常能用
    assert authenticate(token=second_secret, remote_host="127.0.0.1").tenant_id == "default"
    with pytest.raises(TenantError):
        authenticate(token=first_secret, remote_host="127.0.0.1")
    # 两把都在台账里
    ids = {r["id"] for r in tokens_mod.list_tokens("default")}
    assert {first["id"], second["id"]} <= ids


def test_view_has_no_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    from apcore import tokens as tokens_mod

    _, secret = _issue(label="调度器")
    view = tokens_mod.view(tokens_mod.list_tokens("default")[0])
    assert secret not in str(view)
    assert view["masked"].startswith(tokens_mod.TOKEN_PREFIX)
    assert view["status"] == "active"


def test_audit_trail_records_issue_and_revoke(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    from apcore import tokens as tokens_mod

    record, _ = _issue()
    tokens_mod.revoke("default", record["id"])
    events = {a.get("event") for a in tokens_mod.read_audit("default")}
    assert {"token.issued", "token.revoked"} <= events


def test_service_requires_manage_tokens_scope(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    from apcore import service

    weak = Identity(tenant_id="default", principal="reader", scopes=frozenset({"read"}))
    with tenant_scope("default"):
        with pytest.raises(Exception):
            service.issue_token(contract.TokenIssueRequest(principal="x"), weak)


def test_service_rejects_unknown_scope(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    from apcore import service

    ident = Identity(
        tenant_id="default", principal="admin", scopes=frozenset(contract.SCOPES)
    )
    with tenant_scope("default"):
        with pytest.raises(service.ServiceError) as exc:
            service.issue_token(contract.TokenIssueRequest(scopes=["god_mode"]), ident)
    assert exc.value.code == contract.ERROR_INVALID


def test_service_issue_and_revoke(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    from apcore import service

    ident = Identity(
        tenant_id="default", principal="admin", scopes=frozenset(contract.SCOPES)
    )
    with tenant_scope("default"):
        issued = service.issue_token(
            contract.TokenIssueRequest(principal="svc", scopes=["run"], label="调度器"), ident
        )
        assert issued.secret
        listed = service.list_tokens(ident)
        assert len(listed) == 1
        assert listed[0].status == "active"
        service.revoke_token(issued.token.id, ident)
        assert service.list_tokens(ident)[0].status == "revoked"
