"""备份与恢复：把租户的数据目录打包带走，出事能原样搬回来。

为什么要有：
数据目录里躺着的是**这一租户的全部资产**——四层记忆、状态库、审批清单、
审计流水、归档。租户一多，这些东西就不再是"随手复制一下"能解决的事了：
必须有一个能一键带走、能一键搬回来、且**搬回来的一定是原来那份**的动作。

口径：
- 备份 = 打包成一个 zip（`<租户目录>/backups/<名字>.zip`），
  外加一份清单（`manifest.json`）：文件名、大小、sha256、备份时间、版本；
- 恢复 = **先校验再落地**：清单里对不上就直接拒绝，不落地半份数据；
- **默认不覆盖**：目录里已经有东西时必须显式 `--force`——
  恢复是破坏性动作，静默覆盖等于把用户的数据悄悄换掉；
- 备份**只打包当前租户自己的目录**，跨租户物理上就拿不到别人的数据；
- 备份产物落在租户自己的 `backups/` 下（运行产物，不入库）。
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

MANIFEST_NAME = "manifest.json"
BACKUP_VERSION = 1


class BackupError(RuntimeError):
    """备份/恢复出了问题（文件坏了、清单对不上、目标已存在）。"""


# --------------------------------------------------------------------------
# 清单
# --------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _iter_files(root: Path) -> list[Path]:
    """要打包的文件（相对 root）。跳过备份目录本身，免得套娃。"""
    out: list[Path] = []
    backups_dir = (root / "backups").resolve()
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        try:
            resolved = p.resolve()
        except OSError:
            continue
        if resolved == backups_dir or backups_dir in resolved.parents:
            continue
        out.append(p)
    return out


def build_manifest(root: Path, files: list[Path]) -> dict[str, Any]:
    entries = []
    for p in files:
        rel = p.relative_to(root).as_posix()
        try:
            size = p.stat().st_size
            digest = _sha256(p)
        except OSError:
            # 扫描期间文件没了（典型的：SQLite 的临时日志文件）。
            # 备份不是快照事务，遇到这种就跳过，别让整个备份失败。
            continue
        entries.append({"path": rel, "size": size, "sha256": digest})
    return {
        "backup_version": BACKUP_VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "source": str(root),
        "file_count": len(entries),
        "total_bytes": sum(int(e["size"]) for e in entries),
        "files": entries,
    }


# --------------------------------------------------------------------------
# 备份
# --------------------------------------------------------------------------


def backups_dir(home: Path | None = None) -> Path:
    """备份产物目录（租户自己的）。"""
    if home is None:
        from .tenancy import ensure_tenant_home

        home = ensure_tenant_home()
    d = home / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def create_backup(
    home: Path | None = None,
    *,
    name: str = "",
    target_dir: Path | None = None,
) -> dict[str, Any]:
    """把当前租户的数据目录打成 zip，返回清单。

    home 不给就用当前租户目录；target_dir 不给就用租户自己的 `backups/`。
    """
    if home is None:
        from .tenancy import ensure_tenant_home

        home = ensure_tenant_home()
    home = Path(home)
    if not home.exists():
        raise BackupError(f"数据目录不存在：{home}")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    explicit = name.strip()
    base = explicit or f"backup-{stamp}"
    base = base.replace("/", "-").replace("\\", "-")
    if not base.endswith(".zip"):
        base += ".zip"

    out_dir = Path(target_dir) if target_dir is not None else backups_dir(home)
    out_dir.mkdir(parents=True, exist_ok=True)
    archive = out_dir / base
    if explicit:
        # 人工指定的名字撞了就报错——别把上一份备份悄悄覆盖掉。
        if archive.exists():
            raise BackupError(f"备份文件已存在：{archive}")
    else:
        # 自动命名：同一秒里连打两份也不会撞（加个序号）。
        index = 2
        while archive.exists():
            archive = out_dir / f"backup-{stamp}-{index}.zip"
            index += 1

    files = _iter_files(home)
    manifest = build_manifest(home, files)
    # 清单与压缩包必须**逐条对得上**——所以清单是边写边记的：
    # 文件真写进去了才进清单。这样恢复时"清单里的文件一定在包里"。
    entries: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="oneagent-backup-") as staging, zipfile.ZipFile(
        archive, "w", compression=zipfile.ZIP_DEFLATED
    ) as zf:
        for entry in manifest["files"]:
            source_path = home / entry["path"]
            # Task business WAL files belong to the live database, not the archive.
            if entry["path"] in ("state/task_runtime.sqlite-wal", "state/task_runtime.sqlite-shm"):
                continue
            if entry["path"] == "state/task_runtime.sqlite":
                snapshot = Path(staging) / "task_runtime.sqlite"
                source = sqlite3.connect(source_path.resolve().as_uri() + "?mode=ro", uri=True)
                target = sqlite3.connect(snapshot)
                try:
                    source.backup(target)
                finally:
                    target.close()
                    source.close()
                source_path = snapshot
                entry = {**entry, "size": snapshot.stat().st_size, "sha256": _sha256(snapshot)}
            try:
                zf.write(source_path, arcname=entry["path"])
            except OSError:
                # 打包时文件没了（又一次临时日志文件）——跳过这一份。
                continue
            entries.append(entry)
        manifest["files"] = entries
        manifest["file_count"] = len(entries)
        manifest["total_bytes"] = sum(int(e["size"]) for e in entries)
        zf.writestr(MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False, indent=2))

    manifest["archive"] = str(archive)
    manifest["archive_size"] = archive.stat().st_size
    return manifest


def list_backups(home: Path | None = None) -> list[dict[str, Any]]:
    """列出备份产物（新的在前）。"""
    d = backups_dir(home)
    out: list[dict[str, Any]] = []
    for p in sorted(d.glob("*.zip"), key=lambda x: x.stat().st_mtime, reverse=True):
        item: dict[str, Any] = {
            "name": p.name,
            "size": p.stat().st_size,
            "path": str(p),
        }
        try:
            with zipfile.ZipFile(p) as zf:
                raw = zf.read(MANIFEST_NAME)
            man = json.loads(raw.decode("utf-8"))
            item["created_at"] = str(man.get("created_at") or "")
            item["file_count"] = int(man.get("file_count") or 0)
        except (OSError, KeyError, json.JSONDecodeError, zipfile.BadZipFile):
            item["created_at"] = ""
            item["file_count"] = 0
        out.append(item)
    return out


# --------------------------------------------------------------------------
# 恢复
# --------------------------------------------------------------------------


def read_manifest(archive: Path) -> dict[str, Any]:
    """读备份里的清单；读不出来就直接报错（损坏的备份不能用来恢复）。"""
    try:
        with zipfile.ZipFile(archive) as zf:
            raw = zf.read(MANIFEST_NAME)
    except KeyError as exc:
        raise BackupError("备份里没有清单文件，不是本平台生成的备份") from exc
    except (OSError, zipfile.BadZipFile) as exc:
        raise BackupError(f"备份文件损坏或读不了：{exc}") from exc
    try:
        man = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupError(f"备份清单读不出来：{exc}") from exc
    if not isinstance(man, dict) or int(man.get("backup_version") or 0) > BACKUP_VERSION:
        raise BackupError("备份版本比当前程序还新，恢复不了")
    return man


def restore_backup(
    archive: Path,
    home: Path | None = None,
    *,
    force: bool = False,
    verify: bool = True,
) -> dict[str, Any]:
    """把备份恢复到数据目录。

    - 先校验：清单里每个文件的 sha256 对不上就整体拒绝（不落地半份）；
    - 目标目录里已经有东西时必须 force=True（恢复是破坏性动作）；
    - 返回恢复了哪些文件。
    """
    archive = Path(archive)
    if not archive.exists():
        raise BackupError(f"备份文件不存在：{archive}")
    if home is None:
        from .tenancy import ensure_tenant_home

        home = ensure_tenant_home()
    home = Path(home)

    manifest = read_manifest(archive)

    # 校验：先把每个文件读出来算哈希，对不上立刻拒绝
    payloads: dict[str, bytes] = {}
    with zipfile.ZipFile(archive) as zf:
        for entry in manifest.get("files") or []:
            rel = str(entry.get("path") or "")
            if not rel:
                continue
            # 防目录穿越：路径必须落在目标目录内
            target = (home / rel).resolve()
            if home.resolve() not in target.parents and target != home.resolve():
                raise BackupError(f"备份里有越界的路径，拒绝恢复：{rel}")
            try:
                data = zf.read(rel)
            except KeyError as exc:
                raise BackupError(f"备份里少了文件：{rel}") from exc
            if verify:
                digest = hashlib.sha256(data).hexdigest()
                if digest != str(entry.get("sha256") or ""):
                    raise BackupError(f"备份里的文件校验不过：{rel}")
            payloads[rel] = data

    if not force and home.exists() and any(home.iterdir()):
        raise BackupError(
            f"目标目录不是空的：{home}。恢复会覆盖现有数据，确认要覆盖请加 --force。"
        )

    written = []
    for rel, data in payloads.items():
        target = home / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        written.append(rel)

    return {
        "archive": str(archive),
        "home": str(home),
        "restored": len(written),
        "files": written,
        "created_at": str(manifest.get("created_at") or ""),
    }
