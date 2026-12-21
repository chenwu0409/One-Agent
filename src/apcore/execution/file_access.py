"""Server-owned boundaries for ordinary project file capabilities."""
from dataclasses import dataclass
import os
from pathlib import Path
import stat


class FileAccessDenied(PermissionError):
    def __init__(self, reason_code: str):
        self.reason_code = reason_code
        super().__init__("普通文件能力不能访问该受保护路径：" + reason_code)


@dataclass(frozen=True)
class FileAccessPolicy:
    private_roots: tuple[Path, ...]
    installation_root: Path
    checkpoint_files: tuple[Path, ...]
    active_env_file: Path

    def check(self, path: Path, *, write: bool = False) -> Path:
        target = path.resolve()
        if any(target.is_relative_to(root.resolve()) for root in self.private_roots):
            raise FileAccessDenied("runtime_private")
        if write and target.is_relative_to(self.installation_root.resolve()):
            raise FileAccessDenied("installation_write")
        name = target.name.casefold()
        if (name == ".env" or name.startswith(".env.")) and name not in {".env.example", ".env.sample", ".env.template"}:
            raise FileAccessDenied("credential_file")
        if target == self.active_env_file.resolve():
            raise FileAccessDenied("credential_file")
        if any(target == checkpoint.resolve() for checkpoint in self.checkpoint_files):
            raise FileAccessDenied("checkpoint_file")
        if os.name == "nt" and any(":" in part for part in target.parts[1:]):
            raise FileAccessDenied("alternate_stream")
        try:
            metadata = target.stat()
        except FileNotFoundError:
            return target
        except OSError as exc:
            raise FileAccessDenied("path_metadata_unavailable") from exc
        if stat.S_ISREG(metadata.st_mode) and metadata.st_nlink > 1:
            raise FileAccessDenied("hardlink_unsupported")
        return target


def current_policy() -> FileAccessPolicy:
    from ..settings import get_settings
    from ..tenancy import list_tenants
    try:
        settings = get_settings()
        roots = {settings.agent_home.resolve(), settings.tenant_home.resolve()}
        roots.update(tenant.home.resolve() for tenant in list_tenants())
        checkpoints = {settings.state_db_path.resolve()}
        if settings.ap_state_db:
            configured = Path(settings.ap_state_db).expanduser()
            checkpoints.add((settings.project_root / configured).resolve())
        files = tuple(path.with_name(path.name+suffix) for path in checkpoints for suffix in ("", "-wal", "-shm", "-journal"))
        return FileAccessPolicy(private_roots=tuple(roots), installation_root=settings.project_root.resolve(),
            checkpoint_files=files, active_env_file=settings.env_file_path)
    except Exception as exc:
        raise FileAccessDenied("control_policy_unavailable") from exc


def check_project_path(path: Path, *, write: bool = False) -> Path:
    return current_policy().check(path, write=write)
