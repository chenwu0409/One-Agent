"""依赖基线：把"这台机器装的到底是哪一版"变成可自检的硬事实。

背景：骨架最初由外部工具生成，依赖声明只写了很旧的下限（langgraph>=0.2.60 之类），
且没有上界也没有锁文件。声明与实际运行版本一旦脱节，问题不会在自检里暴露，
只会在换机器或线上才炸。

这里的做法：
- requirements.lock.txt 锁定精确版本（pip freeze 生成）；
- pyproject.toml 声明"下界=实测通过版本，上界=下个大版本之前"；
- doctor 的第 10 项逐项比对"锁文件 vs 当前环境"，漂移即 FAIL，并给出刷新命令。
"""
from __future__ import annotations

import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from .settings import get_settings

LOCK_FILE = "requirements.lock.txt"
_LINE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*==\s*([A-Za-z0-9_.\-\+!]+)\s*$")


def lock_path() -> Path:
    return get_settings().project_root / LOCK_FILE


def locked_versions(path: Path | None = None) -> dict[str, str]:
    """读取锁文件里的 name==version。"""
    target = path or lock_path()
    if not target.exists():
        return {}
    out: dict[str, str] = {}
    for line in target.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        m = _LINE.match(line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def installed_versions(names: list[str]) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for name in names:
        try:
            out[name] = version(name)
        except PackageNotFoundError:
            out[name] = None
    return out


def compare_dependencies(path: Path | None = None) -> dict[str, Any]:
    """比对锁文件与当前环境，返回漂移明细。"""
    locked = locked_versions(path)
    if not locked:
        return {"ok": False, "reason": "缺少锁文件", "drift": [], "checked": 0}
    actual = installed_versions(sorted(locked))
    drift: list[dict[str, Any]] = []
    for name, pinned in sorted(locked.items()):
        got = actual.get(name)
        if got != pinned:
            drift.append({"name": name, "locked": pinned, "installed": got})
    return {
        "ok": not drift,
        "reason": "" if not drift else "版本漂移",
        "drift": drift,
        "checked": len(locked),
    }


def refresh_hint() -> str:
    return (
        "刷新方式：.\\.venv\\Scripts\\python.exe -m pip install -U <包名> "
        "然后 .\\.venv\\Scripts\\python.exe -m pip freeze > requirements.lock.txt"
    )
