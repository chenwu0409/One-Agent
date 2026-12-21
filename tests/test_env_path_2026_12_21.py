# -*- coding: utf-8 -*-
"""接入信息（Key）放哪儿：开发期与发行版各一处，读写同一个位置（2026-12-21）。

为什么有这一组回归：
打包之后后台从**安装目录**里起，"程序自己的目录"是**程序文件**
（升级会被覆盖、卸载会删掉），密钥混在里面既不合发行纪律
（安装包不含密钥、卸载保留用户数据），也可能**没有写权限**。
所以发行版把接入信息放在**用户数据目录**里
（`%USERPROFILE%\\.one-agent\\credentials`，按《桌面发行与版本纪律契约》第 4 节），
并且**一律用绝对路径**——不再靠"相对路径 + 当前工作目录"去猜。

这几条守的就是那两件事：
1. 发行版：读得到、也写得到**用户数据目录**里那个文件（哪怕后台的工作目录在别处）；
2. 开发期：行为一个字没变（还是仓库根的 `.env`）。
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from apcore import credentials as cred
from apcore import settings as settings_mod
from apcore.settings import get_settings, settings_env_path


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    """每个用例都从"干净的开发期环境"出发，跑完把配置缓存清掉。"""
    monkeypatch.delenv("AP_DISTRIBUTED", raising=False)
    monkeypatch.delenv("AP_HOME", raising=False)
    monkeypatch.delenv("MINIMAX_API_KEY", raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# --------------------------------------------------------------------------
# 开发期：仓库根的 .env（行为不变）
# --------------------------------------------------------------------------

def test_dev_path_is_repo_root_env():
    """开发期的接入信息文件仍是**仓库根的 `.env`**（行为一个字没变）。"""
    assert settings_env_path() == settings_mod.PROJECT_ROOT / ".env"
    assert settings_env_path().is_absolute()


def test_dev_reads_and_writes_repo_root_env(monkeypatch, tmp_path):
    """开发期读得到、写回同一个文件（这里指到临时目录，不往真仓库里写）。"""
    env_file = tmp_path / ".env"
    monkeypatch.setattr(settings_mod, "settings_env_path", lambda: env_file)
    monkeypatch.setattr(cred, "settings_env_path", lambda: env_file)

    env_file.write_text("MINIMAX_API_KEY=sk-dev-file\n", encoding="utf-8")
    get_settings.cache_clear()
    assert get_settings().minimax_api_key == "sk-dev-file"

    written = cred.persist_to_env("minimax", api_key="sk-dev-written")
    assert Path(written) == env_file
    assert "MINIMAX_API_KEY=sk-dev-written" in env_file.read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# 发行版：用户数据目录里的 credentials
# --------------------------------------------------------------------------

def test_release_uses_user_data_dir_not_install_dir(monkeypatch, tmp_path):
    """发行版的接入信息落在**用户数据目录**，不在程序目录里。"""
    home = tmp_path / "userdata"
    monkeypatch.setenv("AP_DISTRIBUTED", "1")
    monkeypatch.setenv("AP_HOME", str(home))

    path = settings_env_path()
    assert path == home / "credentials"
    assert path.is_absolute()
    # 关键：位置由**用户数据目录**决定，跟后台进程的工作目录无关。
    assert path.parent == home


def test_release_reads_key_from_user_data_dir(monkeypatch, tmp_path):
    """发行版读得到用户数据目录里的 Key（绝对路径，不看工作目录）。"""
    home = tmp_path / "userdata"
    home.mkdir(parents=True)
    monkeypatch.setenv("AP_DISTRIBUTED", "1")
    monkeypatch.setenv("AP_HOME", str(home))
    # 把工作目录挪到别处——以前正是这一步让程序"读不到 .env"。
    elsewhere = tmp_path / "somewhere-else"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    (home / "credentials").write_text("MINIMAX_API_KEY=sk-from-user-data\n", encoding="utf-8")
    get_settings.cache_clear()
    assert get_settings().minimax_api_key == "sk-from-user-data"
    assert get_settings().env_file_path == home / "credentials"


def test_release_writes_key_to_user_data_dir(monkeypatch, tmp_path):
    """发行版勾「记住」→ 写回**同一个**位置，目录不存在时自己建。"""
    home = tmp_path / "userdata"
    monkeypatch.setenv("AP_DISTRIBUTED", "1")
    monkeypatch.setenv("AP_HOME", str(home))
    assert not home.exists()

    written = cred.persist_to_env("minimax", api_key="sk-persisted")
    target = home / "credentials"
    assert Path(written) == target
    assert target.exists(), "接入信息文件应该被写出来"
    assert "MINIMAX_API_KEY=sk-persisted" in target.read_text(encoding="utf-8")
    # 写完本次进程立刻生效，不用重启。
    assert cred.effective_credential("minimax").api_key == "sk-persisted"


def test_release_env_file_is_never_inside_the_install_dir(monkeypatch, tmp_path):
    """发行版的接入信息文件**不在**安装目录底下（升级/卸载不牵连密钥）。"""
    install = tmp_path / "install"
    userdata = tmp_path / "userdata"
    install.mkdir(parents=True)
    monkeypatch.setenv("AP_DISTRIBUTED", "1")
    monkeypatch.setenv("AP_HOME", str(userdata))
    monkeypatch.chdir(install)

    path = settings_env_path()
    assert install not in path.parents
    assert str(path).startswith(str(userdata))


def test_settings_cache_follows_distributed_flag(monkeypatch, tmp_path):
    """发行标志变了 → 换一份配置（接入信息文件的位置也跟着换）。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "userdata"))
    get_settings.cache_clear()
    dev = get_settings()
    assert dev.env_file_path == settings_mod.PROJECT_ROOT / ".env"

    monkeypatch.setenv("AP_DISTRIBUTED", "1")
    get_settings.cache_clear()
    release = get_settings()
    assert release.env_file_path == tmp_path / "userdata" / "credentials"


def test_env_var_still_wins_over_file(monkeypatch, tmp_path):
    """环境变量照旧压过文件（主人临时换一把 Key，不必改文件）。"""
    home = tmp_path / "userdata"
    home.mkdir(parents=True)
    monkeypatch.setenv("AP_DISTRIBUTED", "1")
    monkeypatch.setenv("AP_HOME", str(home))
    (home / "credentials").write_text("MINIMAX_API_KEY=sk-from-file\n", encoding="utf-8")
    monkeypatch.setenv("MINIMAX_API_KEY", "sk-from-env")
    get_settings.cache_clear()

    from apcore.settings import resolve_api_key

    assert resolve_api_key("MINIMAX_API_KEY") == "sk-from-env"
    assert os.environ["MINIMAX_API_KEY"] == "sk-from-env"
