"""Internal version guard at the native write, never a model-supplied authorization."""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib,os,stat
from pathlib import Path

_GUARD=ContextVar("conditional_project_write",default=None)
MAX_EDIT_BYTES=8*1024*1024
_WINDOWS_PROTECTION_AVAILABLE=os.name=="nt"


class WriteVersionConflict(RuntimeError):
    code="write_version_changed"


@contextmanager
def write_condition(condition):
    token=_GUARD.set(condition)
    try:yield
    finally:_GUARD.reset(token)


def write_if_guarded(target: Path,content: bytes) -> bool:
    condition=_GUARD.get()
    if condition is None:return False
    path,expected=condition
    if target!=Path(path) or len(content)>MAX_EDIT_BYTES:
        raise WriteVersionConflict("protected edit target or size differs from its approved condition")
    if not _WINDOWS_PROTECTION_AVAILABLE:raise WriteVersionConflict("atomic protected editing is unavailable on this platform")
    import ctypes,msvcrt
    from ctypes import wintypes
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    create=kernel.CreateFileW
    create.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    create.restype=wintypes.HANDLE
    close=kernel.CloseHandle;close.argtypes=[wintypes.HANDLE];close.restype=wintypes.BOOL
    # Existing file only. Deny concurrent WRITE/DELETE sharing; do not truncate at open.
    handle=create(str(target),0x80000000|0x40000000,0x1,None,3,0x80|0x00200000,None)
    if handle==ctypes.c_void_p(-1).value:
        raise WriteVersionConflict("protected edit target changed or is held by another writer")
    try:
        fd=msvcrt.open_osfhandle(handle,os.O_RDWR|os.O_BINARY);handle=None
        with os.fdopen(fd,'r+b',buffering=0) as stream:
            metadata=os.fstat(stream.fileno())
            if (not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink!=1 or target.is_symlink() or
                    target.resolve(strict=True)!=target or metadata.st_size>MAX_EDIT_BYTES):
                raise WriteVersionConflict("protected edit requires the same ordinary single-link file")
            raw=stream.read(MAX_EDIT_BYTES+1)
            if hashlib.sha256(raw).hexdigest()!=expected:
                raise WriteVersionConflict("protected edit preimage differs from the observed version")
            # Exceptions after this point are unknown effects, never a not-written proof.
            stream.seek(0);stream.truncate()
            offset=0
            while offset<len(content):
                written=stream.write(content[offset:])
                if not written:raise OSError("protected write made no progress")
                offset+=written
            stream.flush();os.fsync(stream.fileno())
        return True
    finally:
        if handle is not None:close(handle)
