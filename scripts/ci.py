"""持续集成流水线的入口。

本地跑：

    python scripts/ci.py

切到 GitHub Actions 那一套口径：

    CI_MODE=github python scripts/ci.py
    # 或者
    python scripts/ci.py --mode github

开关的取值来自环境变量 ``CI_MODE``（别名 ``ONE_AGENT_CI_MODE``），
命令行上的 ``--mode`` 优先级更高。不设就是本机。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _force_utf8_output() -> None:
    """把标准输出/错误统一成 UTF-8。

    自托管运行器那台机器的控制台代码页是 GBK，输出一旦被重定向到文件，
    Python 会拿 GBK 去编码阶段名里的符号（▶），直接抛
    ``UnicodeEncodeError``，流水线在第一个阶段就崩。这里统一成 UTF-8，
    遇到编不出来的字符用替代字符兜底，保证不因编码问题中断。
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


_force_utf8_output()

REPO_ROOT = Path(__file__).resolve().parents[1]
for _path in (REPO_ROOT, REPO_ROOT / "src"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from ci.config import (  # noqa: E402
    MODE_ENV,
    MODE_ENV_ALIAS,
    MODE_GITHUB,
    MODE_LOCAL,
    CIConfig,
    ModeError,
    describe_switch,
    resolve_mode,
)
from ci.runner import build_stages, run_pipeline  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="scripts/ci.py",
        description="One Agent 持续集成流水线（本地 / GitHub Actions 一个开关）",
    )
    parser.add_argument(
        "--mode",
        choices=[MODE_LOCAL, MODE_GITHUB],
        default=None,
        help=(
            f"跑在哪：{MODE_LOCAL}（本机，默认）或 {MODE_GITHUB}（托管运行器）。"
            f"不写就按环境变量 {MODE_ENV}／{MODE_ENV_ALIAS} 走。"
        ),
    )
    parser.add_argument(
        "--stage",
        action="append",
        default=[],
        dest="stages",
        metavar="名字",
        help="只跑指定的阶段（可重复）。不写就全跑。",
    )
    parser.add_argument(
        "--list-stages",
        action="store_true",
        help="列出所有阶段然后退出。",
    )
    parser.add_argument(
        "--fail-fast",
        action="store_true",
        help="第一个阶段失败就停下，不跑后面的。",
    )
    parser.add_argument(
        "--json-report",
        type=Path,
        default=None,
        metavar="路径",
        help="把结论写成一份 JSON 报告。",
    )
    args = parser.parse_args(argv)

    try:
        mode = args.mode or resolve_mode()
    except ModeError as exc:
        print(f"开关有问题：{exc}", file=sys.stderr)
        return 2

    stages = build_stages()

    if args.list_stages:
        print("流水线阶段：")
        for stage in stages:
            print(f"  {stage.name:<16} {stage.describe()}")
        print()
        print(describe_switch())
        return 0

    config = CIConfig(
        mode=mode,
        repo_root=REPO_ROOT,
        fail_fast=args.fail_fast,
        selected_stages=tuple(args.stages),
        json_report=args.json_report,
    )

    print(describe_switch())
    print()

    try:
        return run_pipeline(config, lambda: stages)
    except ValueError as exc:
        print(f"阶段选择有问题：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
