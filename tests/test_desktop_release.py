"""桌面发行阶段一的回归：版本握手、一次性身份、运行时发现信息、数据目录。

这一组测试覆盖"双击即用"那套机制的**可测部分**：

- 发行版本与桌面应用版本必须一致（不一致就说明有人改了其中一边）；
- `/v1/meta` 要能报出发行版本与数据格式版本（界面靠它决定能不能进）；
- 桌面主进程带来的一次性令牌要能直接换到身份，且只对本次运行有效；
- 运行时发现信息写完能读回来，**只有进程号与运行标识都对得上时才删**；
- 数据目录的格式版本：数据比程序新 → 明确报错不启动；数据比程序旧 → 先备份再迁移。

端到端的部分（真起一个进程、真开一个窗口）由桌面侧的冒烟脚本覆盖，
这里不重复跑。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from apcore import desktop, release
from apcore.api import app
from apcore.tenancy import authenticate


# --------------------------------------------------------------------------
# 版本纪律：一个版本号贯穿应用、后台、数据格式
# --------------------------------------------------------------------------


def test_release_version_matches_desktop_package():
    """桌面应用的版本号必须与后台的发行版本一致。"""
    package = json.loads(
        (Path(__file__).resolve().parents[1] / "desktop" / "package.json").read_text(encoding="utf-8")
    )
    assert package["version"] == release.RELEASE_VERSION


def test_meta_reports_release_and_data_versions():
    """/v1/meta 要报发行版本与数据格式版本，界面靠它做版本握手。"""
    with TestClient(app) as client:
        meta = client.get("/v1/meta").json()
    assert meta["release_version"] == release.RELEASE_VERSION
    assert meta["data_format_version"] == release.DATA_FORMAT_VERSION


# --------------------------------------------------------------------------
# 一次性身份：桌面主进程带来，用户不用手抄令牌
# --------------------------------------------------------------------------


def test_launch_token_grants_desktop_identity(monkeypatch):
    """正确的一次性令牌换到身份，主体是 desktop，权限是读/跑/批准。"""
    monkeypatch.setenv("AP_LAUNCH_TOKEN", "launch-secret")
    monkeypatch.setenv("AP_LAUNCH_TENANT", "default")
    identity = authenticate("launch-secret", "default", "127.0.0.1")
    assert identity.tenant_id == "default"
    assert identity.principal == "desktop"
    assert {"read", "run", "approve"} <= set(identity.scopes)
    # 一次性身份不含租户管理类权限。
    assert "manage_tenants" not in identity.scopes


def test_launch_token_rejects_wrong_secret(monkeypatch):
    """令牌不对就不能换到身份。"""
    monkeypatch.setenv("AP_LAUNCH_TOKEN", "launch-secret")
    monkeypatch.setenv("AP_LAUNCH_TENANT", "default")
    with pytest.raises(Exception):
        authenticate("wrong-secret", "default", "127.0.0.1")


def test_launch_token_not_accepted_from_other_hosts(monkeypatch):
    """一次性令牌只对本机有效。"""
    monkeypatch.setenv("AP_LAUNCH_TOKEN", "launch-secret")
    monkeypatch.setenv("AP_LAUNCH_TENANT", "default")
    with pytest.raises(Exception):
        authenticate("launch-secret", "default", "10.0.0.9")


def test_launch_token_rejects_other_tenant(monkeypatch):
    """令牌不能拿去用别的租户。"""
    monkeypatch.setenv("AP_LAUNCH_TOKEN", "launch-secret")
    monkeypatch.setenv("AP_LAUNCH_TENANT", "default")
    with pytest.raises(Exception):
        authenticate("launch-secret", "other-tenant", "127.0.0.1")


def test_without_launch_token_no_launch_identity(monkeypatch):
    """没有一次性令牌时，后台照样服务（命令行与脚本必须继续能用）。"""
    monkeypatch.delenv("AP_LAUNCH_TOKEN", raising=False)
    identity = authenticate("", "default", "127.0.0.1")
    assert identity is not None


# --------------------------------------------------------------------------
# 运行时发现信息：发布不了就不提供服务
# --------------------------------------------------------------------------


def test_discovery_roundtrip(tmp_path):
    """发现信息写出去能原样读回来。"""
    info = {"runtimeId": "abc", "pid": 1234, "port": 55555, "authToken": "t"}
    path = desktop.write_discovery(tmp_path, info)
    assert path.exists()
    assert desktop.read_discovery(tmp_path) == info


def test_discovery_remove_requires_matching_pid_and_runtime_id(tmp_path):
    """只有进程号与运行标识都对得上才删——不碰别人写的发现信息。"""
    desktop.write_discovery(tmp_path, {"runtimeId": "abc", "pid": 1234})
    assert desktop.remove_discovery(tmp_path, pid=9999, runtime_id="abc") is False
    assert desktop.remove_discovery(tmp_path, pid=1234, runtime_id="other") is False
    assert desktop.read_discovery(tmp_path) is not None
    assert desktop.remove_discovery(tmp_path, pid=1234, runtime_id="abc") is True
    assert desktop.read_discovery(tmp_path) is None


def test_discovery_read_returns_none_when_unreadable(tmp_path):
    """发现信息读不出来时当作没有——不留半份内容当有效信息。"""
    assert desktop.read_discovery(tmp_path) is None
    desktop.discovery_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
    desktop.discovery_path(tmp_path).write_text("{ not json", encoding="utf-8")
    assert desktop.read_discovery(tmp_path) is None


# --------------------------------------------------------------------------
# 数据目录：发行版落在家目录下的 .one-agent
# --------------------------------------------------------------------------


def test_released_home_is_dot_one_agent():
    assert release.released_home() == Path.home() / ".one-agent"


def test_data_home_from_env_prefers_explicit(tmp_path):
    env = {"AP_HOME": str(tmp_path), "AP_DISTRIBUTED": "1"}
    assert release.data_home_from_env(env) == tmp_path.resolve()


def test_data_home_from_env_uses_released_home_in_distributed_mode():
    env = {"AP_DISTRIBUTED": "1"}
    assert release.data_home_from_env(env) == release.released_home()


def test_data_home_from_env_uses_repo_agent_in_dev_mode():
    env: dict[str, str] = {}
    assert release.data_home_from_env(env).name == ".agent"


def test_migration_writes_version_marker(tmp_path):
    home = tmp_path / ".one-agent"
    release.prepare_data_home(home)
    assert release.read_data_version(home) == release.DATA_FORMAT_VERSION


def test_migration_refuses_when_data_is_newer(tmp_path):
    """数据比程序新 → 明确报错，不迁移、不重置。"""
    home = tmp_path / ".one-agent"
    home.mkdir(parents=True)
    release.data_version_path(home).write_text("999", encoding="utf-8")
    with pytest.raises(release.DataVersionError):
        release.prepare_data_home(home)
    assert release.read_data_version(home) == 999


def test_migration_backs_up_before_upgrading(tmp_path):
    """数据比程序旧 → 先备份，再写新版本号。"""
    home = tmp_path / ".one-agent"
    home.mkdir(parents=True)
    (home / "keep.txt").write_text("x", encoding="utf-8")
    release.data_version_path(home).write_text("0", encoding="utf-8")
    release.prepare_data_home(home)
    backups = list(tmp_path.glob(f"{release.BACKUP_PREFIX}*"))
    assert backups, "迁移前必须留一份备份"
    assert (backups[0] / "keep.txt").read_text(encoding="utf-8") == "x"
    assert release.read_data_version(home) == release.DATA_FORMAT_VERSION
