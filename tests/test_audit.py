"""审计流水与脱敏体检的回归集。

要守住的不变量：
- 关键动作都留痕（改凭证、撤约束、写宪法、停租户、签发令牌）；
- **审计里不出现明文密钥**（字段值一律掩码）；
- 体检抓得住漏进日志与 trace 的明文密钥（只报告位置与掩码，不删改）；
- 跨租户看不见审计流水；
- 写审计失败不阻断业务。
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from apcore import audit as audit_mod
from apcore import contract, service
from apcore.api import app
from apcore.tenancy import Identity, tenant_scope


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    return tmp_path


@pytest.fixture()
def admin():
    return Identity(
        tenant_id="default", principal="doc", scopes=frozenset(contract.SCOPES)
    )


def test_key_actions_are_audited(home, admin):
    with tenant_scope("default"):
        service.set_credential(
            contract.CredentialRequest(provider="minimax", api_key="sk-test-abcdefghijklmnop"),
            admin,
        )
        entries = service.list_audit(admin)
    events = {e.event for e in entries}
    assert "credential.set" in events
    entry = [e for e in entries if e.event == "credential.set"][0]
    assert entry.actor == "doc"
    assert entry.ts


def test_audit_never_stores_plaintext_secret(home, admin):
    with tenant_scope("default"):
        service.set_credential(
            contract.CredentialRequest(provider="minimax", api_key="sk-test-abcdefghijklmnop"),
            admin,
        )
        raw = audit_mod.audit_path("default").read_text(encoding="utf-8")
    assert "sk-test-abcdefghijklmnop" not in raw


def test_redact_masks_secret_fields():
    out = audit_mod.redact({"api_key": "abcdefghijklmnop", "provider": "minimax"})
    assert "abcdefghijklmnop" not in str(out)
    assert out["provider"] == "minimax"


def test_redact_masks_secret_looking_values():
    out = audit_mod.redact({"note": "sk-abcdefghijklmnopqrst"})
    assert "sk-abcdefghijklmnopqrst" not in str(out)


def test_scan_finds_leaked_secret_in_trace(home, admin):
    trace = audit_mod.audit_path("default").parent
    trace.mkdir(parents=True, exist_ok=True)
    (trace / "leak.jsonl").write_text(
        '{"cmd": "curl -H Authorization: Bearer abcdefghijklmnopqrstuvwxyz012345"}\n',
        encoding="utf-8",
    )
    with tenant_scope("default"):
        report = service.scan_secrets(admin)
    assert report.clean is False
    assert report.findings
    hit = report.findings[0]
    assert hit.line >= 1
    assert hit.kind
    # 只给掩码，不给原文
    assert "abcdefghijklmnopqrstuvwxyz012345" not in str(report.model_dump())


def test_scan_is_clean_when_nothing_leaked(home, admin):
    with tenant_scope("default"):
        report = service.scan_secrets(admin)
    assert report.clean is True
    assert report.findings == []


def test_scan_does_not_delete_the_file(home, admin):
    trace = audit_mod.audit_path("default").parent
    trace.mkdir(parents=True, exist_ok=True)
    leak = trace / "leak.jsonl"
    leak.write_text("token=abcdefghijklmnopqrstuv\n", encoding="utf-8")
    with tenant_scope("default"):
        service.scan_secrets(admin)
    assert leak.exists(), "体检把证据删了"
    assert leak.read_text(encoding="utf-8").strip()


def test_other_tenant_sees_no_audit(home, admin):
    with tenant_scope("default"):
        service.set_credential(
            contract.CredentialRequest(provider="minimax", api_key="sk-test-abcdefghijklmnop"),
            admin,
        )
    other = Identity(tenant_id="tenant-b", principal="b", scopes=frozenset({"read"}))
    with tenant_scope("tenant-b"):
        assert service.list_audit(other) == []


def test_export_formats(home, admin):
    with tenant_scope("default"):
        audit_mod.record("demo.event", tenant_id="default", actor="doc")
        jsonl = service.export_audit(admin, fmt="jsonl")
        csv_text = service.export_audit(admin, fmt="csv")
    assert "demo.event" in jsonl
    assert "demo.event" in csv_text
    assert csv_text.splitlines()[0].startswith("ts,")


def test_export_rejects_unknown_format(home, admin):
    with tenant_scope("default"):
        with pytest.raises(service.ServiceError) as exc:
            service.export_audit(admin, fmt="xml")
    assert exc.value.code == contract.ERROR_INVALID


def test_summary_counts_events(home, admin):
    with tenant_scope("default"):
        audit_mod.record("a.b", tenant_id="default")
        audit_mod.record("a.b", tenant_id="default")
        audit_mod.record("c.d", tenant_id="default")
        data = service.audit_summary(admin)
    assert data.total >= 3
    assert data.events.get("a.b", 0) >= 2


def test_http_audit_endpoints(home):
    with tenant_scope("default"):
        audit_mod.record("http.event", tenant_id="default", actor="doc")
    with TestClient(app) as tc:
        resp = tc.get("/v1/audit")
        assert resp.status_code == 200
        assert any(i["event"] == "http.event" for i in resp.json()["items"])

        resp = tc.get("/v1/audit/summary")
        assert resp.status_code == 200
        assert resp.json()["total"] >= 1

        resp = tc.get("/v1/audit/export?fmt=jsonl")
        assert resp.status_code == 200
        assert "http.event" in resp.json()["content"]

        resp = tc.post("/v1/audit/scan")
        assert resp.status_code == 200
        assert "clean" in resp.json()


def test_audit_write_failure_does_not_break_business(home, admin, monkeypatch):
    """审计写失败不能让业务动作失败（与"写记忆失败不阻断"同一口径）。"""

    def _boom(*args, **kwargs):
        raise OSError("磁盘满了")

    monkeypatch.setattr(audit_mod, "record", _boom)
    with tenant_scope("default"):
        # 审计写不进去，业务照常做完
        state = service.set_credential(
            contract.CredentialRequest(provider="minimax", api_key="sk-x-abcdefghijklm"),
            admin,
        )
    assert state.has_key is True


def test_read_scope_can_read_audit(home):
    with tenant_scope("default"):
        audit_mod.record("reader.event", tenant_id="default")
    reader = Identity(tenant_id="default", principal="reader", scopes=frozenset({"read"}))
    with tenant_scope("default"):
        entries = service.list_audit(reader)
    assert any(e.event == "reader.event" for e in entries)
