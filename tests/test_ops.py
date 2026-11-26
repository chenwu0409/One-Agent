"""生产化运维的回归集：备份恢复、健康检查、限流。

要守住的不变量：
- **备份能打出来**：清单里有大小与 sha256；
- **恢复前先校验**：文件对不上就整体拒绝，不落地半份数据；
- **恢复不静默覆盖**：目标目录非空时必须显式 force；
- **健康检查分得清**：活着与能干活是两回事，且不泄露目录绝对路径；
- **限流按花费上限拦得住**：超上限后提交被拒（429）；
- **限流拦不住离线假模型**：演练不该被自己的额度拦下；
- **跨租户不串**：备份与限流账本都是各租户自己的。
"""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from apcore import backup as backup_mod
from apcore import contract, ratelimit as rl, service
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


@pytest.fixture()
def limited(monkeypatch):
    """把限流上限压到 0.001 元（窗口 24 小时）。"""
    monkeypatch.setattr(
        rl,
        "rate_limit_config",
        lambda: {"window_hours": 24.0, "max_cost_cny": 0.001},
    )


# --------------------------------------------------------------------------
# 备份
# --------------------------------------------------------------------------


def test_backup_manifest_has_size_and_sha256(home, admin):
    root = home / "tenant"
    root.mkdir()
    (root / "a.md").write_text("红线：不得改写证据。\n", encoding="utf-8")
    (root / "sub").mkdir()
    (root / "sub" / "b.json").write_text('{"ok": true}', encoding="utf-8")

    manifest = backup_mod.create_backup(home=root)
    assert manifest["file_count"] == 2
    entries = {e["path"]: e for e in manifest["files"]}
    assert set(entries) == {"a.md", "sub/b.json"}
    for entry in entries.values():
        assert len(entry["sha256"]) == 64
        assert entry["size"] > 0


def test_backup_skips_its_own_output_dir(home):
    root = home / "tenant"
    root.mkdir()
    (root / "a.md").write_text("x", encoding="utf-8")
    backup_mod.create_backup(home=root)
    # 第二份备份不能把上一份备份打进去（否则套娃）
    manifest = backup_mod.create_backup(home=root)
    assert all(not p.startswith("backups/") for p in (e["path"] for e in manifest["files"]))


def test_restore_verifies_before_writing(home):
    root = home / "tenant"
    root.mkdir()
    (root / "a.md").write_text("原样", encoding="utf-8")
    manifest = backup_mod.create_backup(home=root)
    archive = Path(manifest["archive"])

    # 篡改一个字节
    broken = home / "broken.zip"
    with zipfile.ZipFile(archive) as src, zipfile.ZipFile(broken, "w") as dst:
        for name in src.namelist():
            data = src.read(name)
            if name == "a.md":
                data = data + b"tampered"
            dst.writestr(name, data)

    target = home / "restored"
    target.mkdir()
    with pytest.raises(backup_mod.BackupError):
        backup_mod.restore_backup(broken, home=target, force=True)
    # 校验不过 → 整体拒绝，不落地半份数据
    assert not any(target.iterdir())


def test_restore_refuses_non_empty_target_without_force(home):
    root = home / "tenant"
    root.mkdir()
    (root / "a.md").write_text("原样", encoding="utf-8")
    manifest = backup_mod.create_backup(home=root)

    with pytest.raises(backup_mod.BackupError):
        backup_mod.restore_backup(Path(manifest["archive"]), home=root)
    # 原文件没被动过
    assert (root / "a.md").read_text(encoding="utf-8") == "原样"

    result = backup_mod.restore_backup(Path(manifest["archive"]), home=root, force=True)
    assert result["restored"] == 1
    assert (root / "a.md").read_text(encoding="utf-8") == "原样"


def test_restore_rejects_path_traversal(home):
    root = home / "tenant"
    root.mkdir()
    (root / "a.md").write_text("x", encoding="utf-8")
    archive = home / "evil.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("manifest.json", json.dumps({
            "backup_version": 1,
            "created_at": "2026-01-01T00:00:00",
            "file_count": 1,
            "total_bytes": 1,
            "files": [{
                "path": "../escaped.txt",
                "size": 1,
                "sha256": hashlib.sha256(b"x").hexdigest(),
            }],
        }))
        zf.writestr("../escaped.txt", "x")

    target = home / "restored"
    target.mkdir()
    with pytest.raises(backup_mod.BackupError):
        backup_mod.restore_backup(archive, home=target, force=True)
    assert not (home / "escaped.txt").exists()


def test_backup_and_restore_through_service(home, admin):
    with tenant_scope("default"):
        (Path(home) / "memory.md").write_text("内容", encoding="utf-8")
        manifest = service.create_backup(admin, name="demo")
        assert manifest.file_count >= 1

        items = service.list_backups(admin)
        assert any(i.name == "demo.zip" for i in items)

        # 目录非空 → 必须显式 force
        with pytest.raises(service.ServiceError) as exc:
            service.restore_backup(contract.RestoreRequest(name="demo.zip"), admin)
        assert exc.value.code == contract.ERROR_CONFLICT

        result = service.restore_backup(
            contract.RestoreRequest(name="demo.zip", force=True), admin
        )
        assert result.restored >= 1
        assert result.verified

        # 备份与恢复都留痕
        events = {e.event for e in service.list_audit(admin)}
        assert "backup.created" in events
        assert "backup.restored" in events


def test_restore_missing_backup_is_not_found(home, admin):
    with tenant_scope("default"):
        with pytest.raises(service.ServiceError) as exc:
            service.restore_backup(contract.RestoreRequest(name="nope.zip"), admin)
        assert exc.value.code == contract.ERROR_NOT_FOUND


def test_backups_are_tenant_scoped(home, admin):
    with tenant_scope("default"):
        (Path(home) / "a.md").write_text("x", encoding="utf-8")
        service.create_backup(admin, name="mine")
        items = service.list_backups(admin)
    assert any(i.name == "mine.zip" for i in items)

    other = Identity(tenant_id="other", principal="b", scopes=frozenset(contract.SCOPES))
    with tenant_scope("other"):
        assert service.list_backups(other) == []


# --------------------------------------------------------------------------
# 健康检查
# --------------------------------------------------------------------------


def test_health_separates_live_and_ready(home):
    view = service.health()
    assert view.live is True
    assert view.ready is True
    assert view.checks
    assert set(view.checks) >= {"storage", "config"}


def test_health_does_not_leak_paths(home):
    blob = json.dumps(service.health().model_dump(), ensure_ascii=False)
    assert str(home) not in blob
    assert ":\\" not in blob


def test_health_endpoints(home):
    client = TestClient(app)
    live = client.get("/health/live")
    ready = client.get("/health/ready")
    assert live.status_code == 200
    assert ready.status_code == 200
    assert live.json()["live"] is True
    assert ready.json()["ready"] is True
    # 存活探针不碰依赖：不该带依赖检查项
    assert "checks" not in live.json()


def test_health_reports_not_ready_when_storage_broken(home, monkeypatch):
    from apcore import health as health_mod

    monkeypatch.setattr(
        health_mod, "_check_home", lambda: (False, "数据目录不可写")
    )
    view = health_mod.check()
    assert view.live is True
    assert view.ready is False
    assert "storage" in view.reason


# --------------------------------------------------------------------------
# 限流
# --------------------------------------------------------------------------


def test_rate_limit_rejects_run_when_exceeded(home, admin, limited):
    with tenant_scope("default"):
        rl.record_spend(1.0, calls=1)
        assert rl.check()["exceeded"] is True
        with pytest.raises(service.ServiceError) as exc:
            service.submit_run(contract.RunRequest(task="花钱的活"), admin)
    assert exc.value.code == contract.ERROR_RATE_LIMITED
    assert contract.error_status(exc.value.code) == 429


def test_rate_limit_allows_when_under_cap(home, admin, limited):
    with tenant_scope("default"):
        rl.record_spend(0.0001, calls=1)
        assert rl.check()["exceeded"] is False
        # 闸门放行
        assert rl.gate()["allowed"] is True
        # 提交也放行（用演练模式：这一条只需要证明"没被拦"，
        # 不需要真的去调模型——后台线程会活过本用例，
        # 真调模型既花钱，又会在用例结束后往别的目录里写东西）
        resp = service.submit_run(contract.RunRequest(task="便宜的活", dry=True), admin)
    assert resp.run_id


def test_rate_limit_ledger_lives_in_tenant_dir(home):
    with tenant_scope("default"):
        rl.record_spend(1.0, calls=1)
        path = rl.ledger_path()
    assert path.exists()
    assert path.name == "spend_ledger.json"
    assert path.parent.name == "state"
    assert path.parent.parent == Path(home)


def test_rate_limit_ledgers_do_not_mix_tenants(home):
    with tenant_scope("default"):
        rl.record_spend(5.0, calls=1)
        assert rl.snapshot()["cost_cny"] == 5.0
    with tenant_scope("other"):
        assert rl.snapshot()["cost_cny"] == 0.0


def test_offline_model_is_not_rate_limited(home, limited):
    from apcore.fake import ScriptedChatModel

    with tenant_scope("default"):
        rl.record_spend(1.0, calls=1)
        assert rl.check()["exceeded"] is True
        fake = ScriptedChatModel(script=[])
        assert rl.gate(fake)["allowed"] is True
        # 离线假模型的用量也不记账
        assert rl.record_model_call("m27", fake) == 0.0


def test_rate_limit_reset_clears_ledger(home, admin, limited):
    with tenant_scope("default"):
        rl.record_spend(1.0, calls=1)
        assert rl.snapshot()["exceeded"] is True
        view = service.reset_rate_limit(admin)
        assert view.cost_cny == 0.0
        assert view.exceeded is False


def test_rate_limit_status_requires_read_scope(home):
    from apcore.tenancy import TenantError

    ro = Identity(
        tenant_id="default", principal="ro", scopes=frozenset({"read"})
    )
    with tenant_scope("default"):
        view = service.rate_limit_status(ro)
    assert view.enabled is True

    no_right = Identity(tenant_id="default", principal="x", scopes=frozenset())
    with tenant_scope("default"):
        with pytest.raises(TenantError) as exc:
            service.rate_limit_status(no_right)
    assert exc.value.code == contract.ERROR_FORBIDDEN


def test_rate_limit_reset_requires_manage_ops(home):
    from apcore.tenancy import TenantError

    weak = Identity(tenant_id="default", principal="x", scopes=frozenset({"read"}))
    with tenant_scope("default"):
        with pytest.raises(TenantError):
            service.reset_rate_limit(weak)


def test_rate_limit_endpoints(home, limited):
    client = TestClient(app)
    with tenant_scope("default"):
        rl.record_spend(1.0, calls=1)
    status = client.get("/v1/rate-limit")
    assert status.status_code == 200
    assert status.json()["exceeded"] is True

    reset = client.post("/v1/rate-limit/reset")
    assert reset.status_code == 200
    assert reset.json()["exceeded"] is False


def test_rate_limited_run_returns_429_over_http(home, limited):
    client = TestClient(app)
    with tenant_scope("default"):
        rl.record_spend(1.0, calls=1)
    resp = client.post("/v1/runs", json={"task": "花钱的活"})
    assert resp.status_code == 429
    assert resp.json()["error"] == contract.ERROR_RATE_LIMITED


# --------------------------------------------------------------------------
# SDK 双实现一致
# --------------------------------------------------------------------------


def test_sdk_local_and_http_agree(home):
    from apcore.sdk import ApcoreClient, LocalClient

    local = LocalClient()
    local_client = TestClient(app)
    http = ApcoreClient(client=local_client)

    for client, name in ((local, "sdk-local"), (http, "sdk-http")):
        view = client.health()
        assert view.live is True
        manifest = client.create_backup(name)
        assert manifest.file_count >= 0
        assert any(i.name == f"{name}.zip" for i in client.list_backups())
        assert client.rate_limit_status().enabled in (True, False)

    assert http.rate_limit_status().max_cost_cny == local.rate_limit_status().max_cost_cny
