"""路径写错了怎么自己修（所有者 2026-12-17 裁决三里"产品自己修"那一半）。

**只修一件事**：路径指不到文件时，在**同一个工作目录里**找出最像的那个文件。

| 判据 | 强度 |
| --- | --- |
| 文件名完全一样（只是目录层级不同） | 最强 |
| 主名一样、扩展名不同 | 次强 |
| 路径字符串接近（差几个字） | 最弱 |

修的规矩：

1. **只在工作目录里找**——不许跑到工作目录外面去（那是越权）。
2. **有歧义就不修**：两个候选一样像，就不猜，把候选列出来让模型自己选
   （模型自己选不算"替人做决定"，它是执行中自己指定的那一半）。
3. **修了就说明白**：用了哪个文件、原路径是什么，一并写进回执里。
"""
from __future__ import annotations

import difflib
from pathlib import Path

#: 最多列几个候选。
MAX_CANDIDATES = 5
#: 最多扫多少个文件（目录很大时不至于把整台机器翻一遍）。
MAX_SCAN = 4000


def _relative_files(root: Path) -> list[str]:
    out: list[str] = []
    try:
        for path in root.rglob("*"):
            if len(out) >= MAX_SCAN:
                break
            if not path.is_file():
                continue
            if any(part.startswith(".") for part in path.relative_to(root).parts):
                continue
            out.append(path.relative_to(root).as_posix())
    except OSError:
        return out
    return sorted(out)


def candidates(root: Path, path: str | Path) -> list[str]:
    """工作目录里最像这个路径的文件（相对路径，从强到弱）。

    找不到就返回空列表（空列表＝没有候选，不修）。
    """
    base = Path(root)
    if not base.is_dir():
        return []
    raw = str(path or "").replace("\\", "/").strip()
    if not raw:
        return []
    relative = raw
    try:
        candidate_path = Path(raw)
        if candidate_path.is_absolute():
            try:
                relative = candidate_path.resolve().relative_to(base.resolve()).as_posix()
            except (ValueError, OSError):
                relative = candidate_path.name
    except OSError:  # pragma: no cover - 极少见的路径错误
        relative = raw
    name = relative.rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0] if "." in name else name
    files = _relative_files(base)

    same_name = [item for item in files if item.rsplit("/", 1)[-1].lower() == name.lower()]
    if same_name:
        return same_name[:MAX_CANDIDATES]
    same_stem = [
        item for item in files
        if item.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower() == stem.lower()
        and stem
    ]
    if same_stem:
        return same_stem[:MAX_CANDIDATES]
    close = difflib.get_close_matches(relative, files, n=MAX_CANDIDATES, cutoff=0.8)
    if close:
        return list(close)
    return [item for item in files if name.lower() and name.lower() in item.lower()][:MAX_CANDIDATES]


def auto_fix(root: Path, path: str | Path) -> tuple[Path | None, str]:
    """尽力把这个路径修到一个真实存在的文件。

    返回 `(修好的路径, 说明)`；修不了就 `(None, "")`。
    **有歧义不修**：候选不止一个时宁可不动。
    """
    found = candidates(root, path)
    if len(found) != 1:
        return None, ""
    target = Path(root) / found[0]
    if not target.is_file():
        return None, ""
    return target, found[0]


__all__ = ["MAX_CANDIDATES", "auto_fix", "candidates"]
