"""阶段公用的小工具。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Mapping, Sequence


def python_exe() -> str:
    """跑流水线用的解释器：优先当前解释器。"""
    return sys.executable


def run(
    argv: Sequence[str],
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    timeout: int | None = None,
) -> subprocess.CompletedProcess[str]:
    """跑一条命令，拿回输出。输出按 UTF-8 解，不吞异常。"""
    merged = dict(os.environ)
    if env:
        merged.update(env)
    merged.setdefault("PYTHONIOENCODING", "utf-8")
    return subprocess.run(
        list(argv),
        cwd=str(cwd) if cwd else None,
        env=merged,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def tail(text: str, lines: int = 40) -> list[str]:
    """取输出末尾若干行——报告里只放尾部，别把整屏日志灌进去。"""
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    parts = cleaned.splitlines()
    return parts[-lines:]


def tool_version(argv: Sequence[str]) -> str | None:
    """问一个工具的版本；没装就返回 None（不当作错误）。"""
    try:
        proc = subprocess.run(
            list(argv),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    out = (proc.stdout or "") + (proc.stderr or "")
    for line in out.splitlines():
        if line.strip():
            return line.strip()
    return None
