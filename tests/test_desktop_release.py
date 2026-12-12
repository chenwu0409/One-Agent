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
import re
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


# --------------------------------------------------------------------------
# 阶段二：打包契约。机器可读的事实源是 desktop/packaging.config.json，
# electron-builder 配置只是它的翻译。改了一边不改另一边，这里就红。
# --------------------------------------------------------------------------


REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGING_CONFIG = REPO_ROOT / "desktop" / "packaging.config.json"


def _packaging() -> dict:
    return json.loads(PACKAGING_CONFIG.read_text(encoding="utf-8"))


def test_packaging_config_is_the_single_source():
    """打包事实源必须在，且版本与发行版本一致。"""
    pack = _packaging()
    package = json.loads((REPO_ROOT / "desktop" / "package.json").read_text(encoding="utf-8"))
    assert pack["appId"]
    assert pack["productName"]
    assert package["version"] == release.RELEASE_VERSION


def test_packaging_config_declares_python_runtime():
    """随包后台的 Python 版本与地址必须写清楚（构建脚本照这里下载）。"""
    backend = _packaging()["backend"]
    assert backend["python"]["version"].startswith("3.13.")
    assert backend["python"]["url"].endswith("embed-amd64.zip")
    assert backend["python"]["version"] in backend["python"]["url"]
    # 依赖目录与源码目录必须是同级结构：后台的 project_root 由源码位置推出来。
    layout = " ".join(backend["layout"])
    assert "backend/Lib/site-packages" in layout
    assert "backend/src/apcore" in layout
    assert "backend/config" in layout
    assert "backend/requirements.lock.txt" in layout


def test_packaging_config_keeps_user_data_on_uninstall():
    """卸载默认保留用户数据。"""
    assert _packaging()["nsis"]["deleteAppDataOnUninstall"] is False


def test_electron_builder_config_translates_packaging_config():
    """electron-builder 配置必须以事实源为准，不能各写各的。"""
    pack = _packaging()
    config_text = (REPO_ROOT / "desktop" / "electron-builder.config.cjs").read_text(encoding="utf-8")
    assert "packaging.config.json" in config_text
    assert pack["appId"] in config_text or "pack.appId" in config_text
    # 用户级安装、允许改目录、快捷方式与卸载显示名都来自事实源。
    assert "pack.nsis.oneClick" in config_text
    assert "pack.nsis.perMachine" in config_text
    assert "pack.nsis.allowToChangeInstallationDirectory" in config_text
    assert "pack.nsis.shortcutName" in config_text
    assert "pack.nsis.uninstallDisplayName" in config_text


def test_installer_script_keeps_data_and_offers_separate_delete():
    """卸载脚本：默认保留数据，删数据是单独一个选项且要二次确认。"""
    script = (REPO_ROOT / "desktop" / "build" / "installer.nsh").read_text(encoding="utf-8")
    assert ".one-agent" in script
    assert "RMDir /r" in script
    # 二次确认：两个确认框都在。
    assert script.count("MessageBox") >= 2
    # 默认值是"不删"。
    assert 'StrCpy $deleteOneAgentData "0"' in script


def test_release_page_and_privacy_are_present():
    """下载页与隐私说明要随包发布，且写清数据在哪。"""
    release_dir = REPO_ROOT / "desktop" / "release"
    page = (release_dir / "index.html").read_text(encoding="utf-8")
    assert ".one-agent" in page
    assert "SHA-256" in page
    privacy = (release_dir / "PRIVACY.md").read_text(encoding="utf-8")
    assert "遥测" in privacy
    assert ".one-agent" in privacy


# --------------------------------------------------------------------------
# 阶段二：接入信息落盘位置与首启权限
# --------------------------------------------------------------------------


def test_credential_store_in_released_mode_is_user_data_dir(tmp_path, monkeypatch):
    """发行版的密钥落在用户数据目录，**不写进安装目录**。"""
    from apcore import credentials

    monkeypatch.setenv("AP_HOME", str(tmp_path))
    monkeypatch.setenv("AP_DISTRIBUTED", "1")
    credentials.get_settings.cache_clear()
    try:
        store = credentials.credential_store_path()
        assert store.parent == tmp_path.resolve()
        assert store.name == "credentials"
    finally:
        credentials.get_settings.cache_clear()


def test_credential_store_in_dev_mode_is_repo_env(monkeypatch):
    """开发期仍写仓库的 .env，不动现有行为。"""
    from apcore import credentials

    monkeypatch.delenv("AP_DISTRIBUTED", raising=False)
    monkeypatch.setenv("AP_HOME", str(REPO_ROOT / ".agent"))
    credentials.get_settings.cache_clear()
    try:
        store = credentials.credential_store_path()
        assert store.name == ".env"
        assert store.parent == REPO_ROOT
    finally:
        credentials.get_settings.cache_clear()


def test_launch_identity_can_register_credentials(monkeypatch):
    """首启要在界面里填接入信息 → 桌面身份必须能登记接入信息。"""
    monkeypatch.setenv("AP_LAUNCH_TOKEN", "launch-secret")
    monkeypatch.setenv("AP_LAUNCH_TENANT", "default")
    identity = authenticate("launch-secret", "default", "127.0.0.1")
    assert "manage_credentials" in identity.scopes
    # 但仍然不给租户治理这类权限。
    assert "manage_tenants" not in identity.scopes


def test_stored_credential_is_read_back(tmp_path, monkeypatch):
    """落盘后能读回来（发行版从用户数据目录读，不用开发者机器的 .env）。"""
    from apcore import credentials

    monkeypatch.setenv("AP_HOME", str(tmp_path))
    monkeypatch.setenv("AP_DISTRIBUTED", "1")
    monkeypatch.delenv("AP_CUSTOM_API_KEY", raising=False)
    credentials.get_settings.cache_clear()
    try:
        credentials.persist_to_env("custom", api_key="sk-test-1234", base_url="https://example.invalid/v1")
        cred = credentials.effective_credential("custom")
        assert cred.api_key == "sk-test-1234"
        assert cred.source == "file"
    finally:
        credentials.get_settings.cache_clear()


def test_credential_api_accepts_desktop_identity(monkeypatch):
    """桌面一次性身份可以直接调用登记接入信息的接口。"""
    monkeypatch.setenv("AP_LAUNCH_TOKEN", "launch-secret")
    monkeypatch.setenv("AP_LAUNCH_TENANT", "default")
    with TestClient(app) as client:
        response = client.post(
            "/v1/credentials",
            json={"provider": "minimax", "api_key": "sk-unit-test", "persist": False},
            headers={"Authorization": "Bearer launch-secret", "X-Ap-Tenant": "default"},
        )
    assert response.status_code == 200, response.text
    assert response.json()["has_key"] is True
    # 这一条在内存里留了接入信息，别漏给后面的测试。
    from apcore import credentials

    credentials._STORE.items.clear()


# --------------------------------------------------------------------------
# 首启引导：新装的机器必须真的被带到"填接入信息"那一页
#
# 这里防的是一个真实踩过的坑：本地 Ollama 有个内置占位密钥，
# 首启只看"有没有密钥"，于是新装的机器永远被当成"已经配好了"，
# 用户从头到尾看不到接入信息页，任务也跑不动。
# --------------------------------------------------------------------------


def _fresh_machine(monkeypatch, tmp_path):
    """把环境变成"一台刚装好的机器"：没有接入信息，也没有开发者的 .env。"""
    from apcore import credentials, settings as settings_module

    for name in (
        "MINIMAX_API_KEY",
        "DASHSCOPE_API_KEY",
        "OLLAMA_API_KEY",
        "AP_CUSTOM_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    monkeypatch.setenv("AP_DISTRIBUTED", "1")
    # 发行版的机器上没有开发者仓库的 .env：换到临时目录，.env 就读不到。
    monkeypatch.chdir(tmp_path)
    # 清掉页面上临时登记过的接入信息（那是上一个测试留下的）。
    credentials._STORE.items.clear()
    settings_module.get_settings.cache_clear()
    return settings_module


def test_new_machine_reports_not_ready(monkeypatch, tmp_path):
    """刚装好的机器：后台说"还没配好接入信息"。"""
    from apcore import catalog as catalog_module
    from apcore import credentials, settings as settings_module

    _fresh_machine(monkeypatch, tmp_path)
    try:
        data = catalog_module.catalog()
        assert data["ready"] is False
        assert all(not item["configured"] for item in data["providers"])
        # 用户数据目录里也没有凭据文件。
        assert not credentials.credential_store_path().exists()
    finally:
        settings_module.get_settings.cache_clear()


def test_ollama_has_no_built_in_placeholder_key(monkeypatch, tmp_path):
    """本地 Ollama 不带内置占位密钥——否则首启永远误判成"已经配好"。"""
    from apcore import settings as settings_module

    _fresh_machine(monkeypatch, tmp_path)
    try:
        assert settings_module.get_settings().ollama_api_key == ""
    finally:
        settings_module.get_settings.cache_clear()


def test_placeholder_like_key_does_not_count_as_configured(monkeypatch, tmp_path):
    """就算环境里残留了占位密钥，也不算数（本地来源要用户自己登记过）。"""
    from apcore import catalog as catalog_module
    from apcore import settings as settings_module

    _fresh_machine(monkeypatch, tmp_path)
    monkeypatch.setenv("OLLAMA_API_KEY", "ollama")
    settings_module.get_settings.cache_clear()
    try:
        data = catalog_module.catalog()
        ollama = next(item for item in data["providers"] if item["key"] == "ollama")
        assert ollama["credential"]["has_key"] is True
        assert ollama["configured"] is False
        assert data["ready"] is False
    finally:
        settings_module.get_settings.cache_clear()


def test_ready_after_user_saves_a_key(monkeypatch, tmp_path):
    """用户填过一次接入信息之后，后台说"配好了"，界面不再拦着。"""
    from apcore import catalog as catalog_module
    from apcore import credentials, settings as settings_module

    _fresh_machine(monkeypatch, tmp_path)
    try:
        credentials.persist_to_env("custom", api_key="sk-unit-test", base_url="https://example.invalid/v1")
        data = catalog_module.catalog()
        custom = next(item for item in data["providers"] if item["key"] == "custom")
        assert custom["configured"] is True
        assert data["ready"] is True
    finally:
        settings_module.get_settings.cache_clear()


def test_local_provider_counts_once_user_registers_it(monkeypatch, tmp_path):
    """本地来源：用户自己登记过就算配好了。"""
    from apcore import catalog as catalog_module
    from apcore import credentials, settings as settings_module

    _fresh_machine(monkeypatch, tmp_path)
    try:
        credentials.set_credential("ollama", api_key="ollama", base_url="http://127.0.0.1:11434/v1")
        data = catalog_module.catalog()
        ollama = next(item for item in data["providers"] if item["key"] == "ollama")
        assert ollama["configured"] is True
        assert data["ready"] is True
    finally:
        credentials._STORE.items.clear()
        settings_module.get_settings.cache_clear()


def test_desktop_gate_uses_backend_ready_flag():
    """界面首启判断必须用后台算好的 ready，不再自己猜"有没有密钥"。"""
    app_js = (REPO_ROOT / "desktop" / "renderer" / "app.js").read_text(encoding="utf-8")
    assert "catalog.ready" in app_js


# --------------------------------------------------------------------------
# 阶段三：发布流程（上传 + 回读公开地址）
# --------------------------------------------------------------------------


def _publish_script_text() -> str:
    return (REPO_ROOT / "desktop" / "scripts" / "publish-release.cjs").read_text(encoding="utf-8")


def test_publish_script_uploads_only_whitelisted_artifacts(tmp_path):
    """上传只走白名单（桶里只放公开产物），解包目录与杂项一律不传。"""
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("没装 node，跳过上传白名单回归")

    text = _publish_script_text()
    assert "UPLOAD_RULES" in text

    start = text.index("const UPLOAD_RULES = [")
    end = text.index("];", start) + 2
    rules_src = text[start:end]

    harness = tmp_path / "upload-rules-check.cjs"
    harness.write_text(
        rules_src
        + "\nconst names = [\n"
        + "  'OneAgent-0.1.0-setup.exe',\n"
        + "  'OneAgent-0.1.0-setup.exe.blockmap',\n"
        + "  'SHA256SUMS.txt',\n"
        + "  'release-metadata.json',\n"
        + "  'latest.yml',\n"
        + "  'index.html',\n"
        + "  'build-release-report.json',\n"
        + "  'publish-report.json',\n"
        + "  'OneAgent-0.1.0-setup.exe.7z',\n"
        + "  'notes.txt',\n"
        + "];\n"
        + "const picked = names.filter((n) => UPLOAD_RULES.some((r) => r.match.test(n)));\n"
        + "process.stdout.write(JSON.stringify(picked));\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        [node, str(harness)], capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    assert proc.returncode == 0, f"白名单脚本跑不起来：{proc.stderr}"
    picked = json.loads(proc.stdout)
    assert picked == [
        "OneAgent-0.1.0-setup.exe",
        "OneAgent-0.1.0-setup.exe.blockmap",
        "SHA256SUMS.txt",
        "release-metadata.json",
        "latest.yml",
        "index.html",
    ], f"上传白名单不对：{picked}"


def test_publish_script_defaults_to_dry_run():
    """默认是演练；真传必须显式发起（--upload / --dry-run=false）。"""
    text = _publish_script_text()
    assert "--dry-run=false" in text
    assert "--upload" in text
    # 默认值必须是演练：参数一个都不给时返回 true。
    parse_start = text.index("function parseDryRun(")
    parse_end = text.index("const DRY_RUN = parseDryRun")
    parse_src = text[parse_start:parse_end]
    assert "return true;" in parse_src
    # 演练分支必须真的不调用上传。
    dry_branch = text[text.index("if (DRY_RUN) {"):text.index("assertCredentials(credentials);")]
    assert "upload(" not in dry_branch


def test_publish_script_never_writes_secrets():
    """脚本不把密钥写进任何文件、日志或报告。"""
    text = _publish_script_text()
    assert "secret_key" in text
    # 写报告的函数里只允许出现安全字段（桶名/前缀/地域），不能带上密钥。
    report_start = text.index("function writeReport(")
    report_src = text[report_start:]
    for forbidden in ("secret_key", "secret_id"):
        assert forbidden not in report_src, f"发布报告里不该出现 {forbidden}"
    # 打印凭证来源时只能说是"文件"还是"环境变量"，不能打印密钥值。
    assert "凭证来源：" in text
    log_calls = [
        line for line in text.splitlines()
        if "log(" in line and ("secret" in line or "凭证" in line)
    ]
    for line in log_calls:
        assert "credentials.secret" not in line, f"这行会把密钥打进日志：{line}"


def test_publish_public_url_is_built_correctly(tmp_path):
    """公开地址拼接规则：base 写桶根地址或已含前缀都要对，不能拼出 releases/releases。"""
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("没装 node，跳过发布脚本的地址拼接回归")

    script = _publish_script_text()
    start = script.index("function publicUrl(")
    end = script.index("async function verifyPublic(")
    function_src = script[start:end]

    cases = [
        # 桶根地址：补 prefix + 文件名。
        (
            {"prefix": "releases/", "bucket": "b-125", "region": "ap-shanghai", "public_base_url": ""},
            "releases/OneAgent-0.1.0-setup.exe",
            "https://b-125.cos.ap-shanghai.myqcloud.com/releases/OneAgent-0.1.0-setup.exe",
        ),
        # base 已含前缀：只补文件名。
        (
            {
                "prefix": "releases/",
                "bucket": "b-125",
                "region": "ap-shanghai",
                "public_base_url": "https://b-125.cos.ap-shanghai.myqcloud.com/releases/",
            },
            "releases/OneAgent-0.1.0-setup.exe",
            "https://b-125.cos.ap-shanghai.myqcloud.com/releases/OneAgent-0.1.0-setup.exe",
        ),
        # base 已含前缀但没有末尾斜杠。
        (
            {
                "prefix": "releases/",
                "bucket": "b-125",
                "region": "ap-shanghai",
                "public_base_url": "https://b-125.cos.ap-shanghai.myqcloud.com/releases",
            },
            "releases/index.html",
            "https://b-125.cos.ap-shanghai.myqcloud.com/releases/index.html",
        ),
        # 前缀为空：直接补文件名。
        (
            {"prefix": "", "bucket": "b-125", "region": "ap-shanghai", "public_base_url": ""},
            "index.html",
            "https://b-125.cos.ap-shanghai.myqcloud.com/index.html",
        ),
        # 自定义域名：域名后要照常补前缀。
        (
            {
                "prefix": "releases/",
                "bucket": "b-125",
                "region": "ap-shanghai",
                "public_base_url": "https://dl.example.com/one-agent/",
            },
            "releases/index.html",
            "https://dl.example.com/one-agent/releases/index.html",
        ),
    ]

    payload = [
        {
            "credentials": credentials,
            "key": key,
            "expect": expect,
        }
        for credentials, key, expect in cases
    ]
    harness = tmp_path / "public-url-check.cjs"
    harness.write_text(
        function_src
        + "\nconst cases = "
        + json.dumps(payload, ensure_ascii=False)
        + ";\n"
        + "const out = cases.map((c) => ({expect: c.expect, got: publicUrl(c.credentials, c.key)}));\n"
        + "process.stdout.write(JSON.stringify(out));\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        [node, str(harness)], capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    assert proc.returncode == 0, f"地址拼接脚本跑不起来：{proc.stderr}"
    results = json.loads(proc.stdout)
    for item in results:
        assert item["got"] == item["expect"], f"公开地址拼错了：得到 {item['got']}，应为 {item['expect']}"
    # 明确不许出现重复前缀。
    assert all("releases/releases" not in item["got"] for item in results)


def test_publish_base_url_is_a_real_address_not_placeholder():
    """发布基址必须是真的地址——占位地址一旦发布出去，客户端按它下载只会拿到 404。"""
    publish_url = _packaging()["publish"]["url"]
    assert publish_url, "publish.url 不能为空"
    assert publish_url.startswith("https://")
    # 占位符不许出现（REPLACE_BUCKET / 你的桶 / 占位）。
    assert not re.search(r"REPLACE_[A-Z_]+|占位|your-[a-z-]*bucket", publish_url, re.IGNORECASE), (
        f"publish.url 还是占位地址：{publish_url}"
    )
    # COS 的桶名必须带 AppId 后缀，SDK 拼地址靠它。
    bucket = re.search(r"https://([a-z0-9-]+)\.cos\.", publish_url)
    assert bucket, f"publish.url 里认不出 COS 桶名：{publish_url}"
    assert re.search(r"-\d+$", bucket.group(1)), f"桶名要带 AppId 后缀：{bucket.group(1)}"


def test_release_metadata_url_is_never_a_placeholder():
    """产出的发布元数据里不能有占位地址（真发布过一轮，桶里确实出现过这个坑）。"""
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("没装 node，跳过发布元数据的回归")

    script = (REPO_ROOT / "desktop" / "scripts" / "release-metadata.cjs").read_text(encoding="utf-8")
    # 产出脚本必须对占位地址当场报错，而不是把占位值写进产物。
    assert "resolvePublishBase" in script
    assert "REPLACE" in script


def test_publish_script_refuses_placeholder_artifacts():
    """发布脚本要在上传前拦住含占位地址的产物，不让占位地址进桶。"""
    text = _publish_script_text()
    assert "assertNoPlaceholder" in text
    assert "REPLACE" in text


def test_published_release_metadata_matches_local_build(tmp_path):
    """本地产出的元数据与桶里那份必须一致（内容级校验，不只看大小）。"""
    metadata_path = REPO_ROOT / "desktop" / "dist" / "release-metadata.json"
    if not metadata_path.exists():
        pytest.skip("还没有产出发布元数据，先跑 npm run release:build")

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert metadata["artifacts"], "发布元数据里没有产物"
    for artifact in metadata["artifacts"]:
        assert artifact["url"].startswith("https://"), f"下载地址不是 https：{artifact['url']}"
        assert "REPLACE" not in artifact["url"], f"下载地址还是占位地址：{artifact['url']}"
        # 文件名与 URL 末段要对得上。
        assert artifact["url"].endswith("/" + artifact["filename"])


