"""发行版本、数据格式版本与数据目录准备。

桌面发行的版本纪律（见 `docs/contracts/desktop-release.md`）在这里落成代码：

- **一个版本号贯穿四件东西**：桌面应用（`desktop/package.json` 的 `version`）、
  后台程序（本模块的 `RELEASE_VERSION`）、数据格式版本（`DATA_FORMAT_VERSION`）、
  对外契约版本（`contract.CONTRACT_VERSION`）。界面版本与后台版本必须一致，
  不一致时的处置口径见契约第 3 节。
- **数据目录**：发行版固定 `%USERPROFILE%\\.one-agent`（`~/.one-agent`），
  由后台在运行时创建，不由安装程序创建，卸载时不删除。
- **数据格式版本**：数据目录里放一个 `data-version` 标记文件。
  目录结构变化时先备份、再按数据格式版本向前迁移；迁移失败或数据比程序新时
  **不启动**，并明确告诉用户"你的数据是第几版、这版程序只认第几版"。
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

# 发行版本：必须与 desktop/package.json 的 version 一致（tests/test_desktop_release.py 核对）。
RELEASE_VERSION = "0.1.0"

# 数据格式版本：数据目录结构的版本号。
DATA_FORMAT_VERSION = 1

# 数据目录里的版本标记文件。
DATA_VERSION_FILE = "data-version"

# 迁移前备份目录的固定前缀。
BACKUP_PREFIX = "backup-before-v"


class DataVersionError(RuntimeError):
    """数据目录的格式版本与这版程序对不上，且不能安全地处理。"""


def released_home() -> Path:
    """发行版的数据目录：用户家目录下的 `.one-agent`。"""
    return Path.home() / ".one-agent"


def data_version_path(home: Path) -> Path:
    """数据目录里的数据格式版本标记文件。"""
    return Path(home) / DATA_VERSION_FILE


def read_data_version(home: Path) -> int:
    """读数据目录的格式版本；没有标记或读不出来时当作 0（比任何版本都旧）。"""
    path = data_version_path(Path(home))
    try:
        text = path.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return 0
    try:
        return int(text)
    except ValueError:
        return 0


def _backup(home: Path) -> Path:
    """迁移前把现有数据目录复制一份备份，返回备份目录。"""
    parent = Path(home).parent
    target = parent / f"{BACKUP_PREFIX}{DATA_FORMAT_VERSION}"
    index = 0
    while target.exists():
        index += 1
        target = parent / f"{BACKUP_PREFIX}{DATA_FORMAT_VERSION}-{index}"
    shutil.copytree(Path(home), target, ignore=shutil.ignore_patterns("trace", "archive"))
    return target


def migrate_data_home(home: Path) -> Path:
    """把数据目录向前迁移到当前数据格式版本。

    规则（契约第 4 节）：
    - 数据比程序新 → **不迁移、不启动**，明确报出版本号；
    - 数据比程序旧 → 先备份，再迁移；迁移失败 → 保留备份并报错，不静默重置；
    - 没有标记文件 → 视为旧数据目录首次使用，只写标记，不备份（没有旧结构可保）；
    - 版本相同 → 什么都不做。
    """
    home = Path(home)
    marker = data_version_path(home)
    had_marker = marker.exists()
    home.mkdir(parents=True, exist_ok=True)
    found = read_data_version(home)
    if found > DATA_FORMAT_VERSION:
        raise DataVersionError(
            f"你的数据是第 {found} 版，这版程序只认第 {DATA_FORMAT_VERSION} 版。"
            f"请升级 One Agent 工作台到最新版后再打开。"
        )
    if had_marker and found < DATA_FORMAT_VERSION:
        # 迁移前先备份：迁移失败时要能回到迁移前的状态。
        _backup(home)
    if not marker.exists() or marker.read_text(encoding="utf-8").strip() != str(DATA_FORMAT_VERSION):
        marker.write_text(f"{DATA_FORMAT_VERSION}\n", encoding="utf-8")
    return home


def prepare_data_home(home: Path) -> Path:
    """后台运行时准备数据目录：建目录、必要时迁移、写下版本标记。"""
    return migrate_data_home(home)


def data_home_from_env(env: dict[str, str] | None = None) -> Path:
    """按环境变量决定数据目录：显式指定 > 发行模式 > 开发目录。"""
    env = os.environ if env is None else env
    explicit = (env.get("AP_HOME") or "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()
    if (env.get("AP_DISTRIBUTED") or "").strip() not in {"", "0", "false", "False"}:
        return released_home()
    return Path(__file__).resolve().parents[2] / ".agent"
