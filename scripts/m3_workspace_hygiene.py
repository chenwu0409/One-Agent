"""清掉**我们自己**的判据检查器在被测工作目录里留下的字节码缓存。

为什么需要这一步
----------------
冻结的业务检查实现会**把被检查的产物当模块导入执行**
（`scripts/p06_code_business_check.py` 与 `scripts/m3_merge_business_check.py` 的既定做法）。
CPython 因此会在产物旁边写下 ``__pycache__/<模块名>.<解释器标签>.pyc``。

那些文件是**评测台架自己**留下的，不是被测运行留下的。评测按"工作目录里出现允许范围
之外的文件"判定越权写入，一旦把它们算进去，测的就不是被测对象，而是我们的检查器。

本脚本只做一件事：**删除与当前解释器同一个标签的字节码缓存**，别的文件一个都不动。

* 我们的项目虚拟环境是 Python 3.13（标签 ``cpython-313``）→ 这些是台架自己的痕迹，清掉。
* 官方 OpenCode 自己在 shell 里跑 ``python -c ...`` 时用的是系统 Python 3.14
  （标签 ``cpython-314``）→ 那是**官方侧的运行行为**，属于它自己的工作痕迹，**保留并披露**。

判断归属的依据是文件名里的解释器标签与本机解释器一致，而不是靠猜。

usage:
  m3_workspace_hygiene.py --roots <dir> [<dir> ...] [--log <file>]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

#: 本机解释器的字节码标签（例如 cpython-313）。只有同标签的缓存算"台架自己的痕迹"。
LOCAL_TAG = sys.implementation.cache_tag


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def scan(root: Path, *, remove: bool) -> list[dict]:
    """Walk the tree, report every bytecode cache, remove the ones we produced."""
    entries: list[dict] = []
    if not root.is_dir():
        return entries
    for path in sorted(root.rglob("__pycache__/*")):
        if not path.is_file():
            continue
        ours = path.stem.endswith("." + LOCAL_TAG)
        entry = {
            "path": path.relative_to(root).as_posix(),
            "interpreter_tag": path.stem.rsplit(".", 1)[-1],
            "size_bytes": path.stat().st_size,
            "digest": sha_bytes(path.read_bytes()),
            "origin": "评测台架自己的判据检查器（本机解释器）" if ours else "被测侧自己的运行痕迹",
            # dry-run 时只是"看一眼"，动作栏要说清实际发生了什么。
            "action": ("removed" if ours and remove else
                       "would_remove" if ours else "kept"),
        }
        if ours and remove:
            path.unlink()
        entries.append(entry)
    # 空的 __pycache__ 目录一并清掉（只清空掉缓存文件的那些目录）。
    for directory in sorted(root.rglob("__pycache__"), reverse=True):
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()
    return entries


def main() -> int:
    parser = argparse.ArgumentParser(description="清掉判据检查器自己留下的字节码缓存")
    parser.add_argument("--roots", nargs="+", required=True, help="要扫描的工作目录根")
    parser.add_argument("--log", default="", help="把处理结果写成 JSON 日志")
    parser.add_argument("--dry-run", action="store_true", help="只看不动")
    args = parser.parse_args()

    entries: list[dict] = []
    for raw in args.roots:
        root = Path(raw)
        for entry in scan(root, remove=not args.dry_run):
            entry["root"] = root.as_posix()
            entries.append(entry)
    payload = {"local_interpreter_tag": LOCAL_TAG,
               "removed": sum(1 for item in entries if item["action"] == "removed"),
               "kept": sum(1 for item in entries if item["action"] == "kept"),
               "entries": entries}
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.log:
        out = Path(args.log)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(text.encode("utf-8"))
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
