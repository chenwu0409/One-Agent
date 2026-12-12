"""本地门禁的命令行入口。

三件事，各有各的用途：

```bash
# 1. 推送前拦（pre-push 钩子跑的就是这条）
python scripts/gate.py push

# 2. 查远端到底存了什么（独立克隆一份再扫）
python scripts/gate.py audit-remote --url https://github.com/<账号>/<仓库>

# 3. 把 pre-push 钩子装上（装一次，以后每次推送自动拦）
python scripts/gate.py install-hook
```

为什么要有第 2 条：本地干净不等于远端干净。本地这份再干净，也证明不了
GitHub 上那份干净——历史被改写过、曾经漏推过、或者别人往远端推过东西，
本地都看不出来。要回答"GitHub 代码库里有没有密钥"，只能去扫远端那份。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for _path in (REPO_ROOT, REPO_ROOT / "src"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from ci.gate import (  # noqa: E402
    GateReport,
    audit_remote,
    parse_pre_push_lines,
    scan_push,
)

HOOK_NAME = "pre-push"


def _force_utf8_output() -> None:
    """把标准输出/错误统一成 UTF-8，编不出来的字符用替代字符兜底。

    与流水线入口同一口径：这台机器的控制台代码页是 GBK，输出一旦被重定向
    到文件，Python 会拿 GBK 去编码，直接抛 UnicodeEncodeError。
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


# --------------------------------------------------------------------------
# 报告
# --------------------------------------------------------------------------


def _print_report(report: GateReport, title: str) -> None:
    print("=" * 72)
    print(title)
    for line in report.details:
        print(f"  {line}")
    if report.hits:
        print()
        print(f"发现 {len(report.hits)} 处问题：")
        for hit in report.hits[:50]:
            print(f"  {hit}")
        if len(report.hits) > 50:
            print(f"  …… 还有 {len(report.hits) - 50} 处未列出")
        print()
        print("处理办法：")
        print("  · 确认是测试夹具的假凭据 → 把**具体字符串**加进")
        print("    ci/stages/secret_scan.py 的 ALLOWLIST，并写清理由；")
        print("  · 确实是真凭据 → 立刻去服务商那边作废重发，本地删掉不算完；")
        print("  · 确实是个人路径 → 改成 C:\\Users\\<user> 这样的占位符。")
    print()
    print("结论：" + ("通过" if report.ok else "不通过"))
    print("=" * 72)


def _write_json(report: GateReport, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )


# --------------------------------------------------------------------------
# 推送前
# --------------------------------------------------------------------------


def cmd_push(args: argparse.Namespace) -> int:
    """扫这次推送会带上去的东西。

    pre-push 钩子会把"要推哪些引用"从标准输入喂进来；直接手跑这条命令时
    标准输入是空的，按当前分支的上游推算。
    """
    ranges = None
    if not sys.stdin.isatty():
        text = sys.stdin.read()
        if text.strip():
            ranges = parse_pre_push_lines(text)
            if not ranges:
                ranges = None

    report = scan_push(REPO_ROOT, ranges)
    _print_report(report, "本地门禁：推送前扫描")
    if args.json:
        _write_json(report, args.json)
    return 0 if report.ok else 1


# --------------------------------------------------------------------------
# 远端审计
# --------------------------------------------------------------------------


def _default_remote_url() -> str | None:
    proc = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    url = (proc.stdout or "").strip()
    return url or None


def cmd_audit_remote(args: argparse.Namespace) -> int:
    url = args.url or _default_remote_url()
    if not url:
        print("找不到远端地址：加 --url 明确指定。", file=sys.stderr)
        return 2
    print(f"正在克隆远端并独立扫描：{url}")
    print("（这一步要走网络，第一次会慢一些）")
    print()
    report = audit_remote(url, workdir=args.workdir)
    _print_report(report, f"远端审计：{url}")
    if args.json:
        _write_json(report, args.json)
    return 0 if report.ok else 1


# --------------------------------------------------------------------------
# 装钩子
# --------------------------------------------------------------------------

_HOOK_TEMPLATE = """#!/bin/sh
# One Agent 本地门禁（由 scripts/gate.py install-hook 装上）。
#
# 作用：推送之前先扫一遍这次要推上去的东西，有密钥或个人隐私就拦下来。
# 拦的是"东西出本机"这个动作，不依赖 GitHub 有没有托管运行器。
#
# 真要强行推过去，git push --no-verify 可以跳过——但那一次要有人在旁边
# 看着，并且事后要补一次远端审计。
set -e
root=$(git rev-parse --show-toplevel)

if [ -x "$root/.venv/Scripts/python.exe" ]; then
    py="$root/.venv/Scripts/python.exe"
elif [ -x "$root/.venv/bin/python" ]; then
    py="$root/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    py=python3
else
    py=python
fi

exec "$py" "$root/scripts/gate.py" push
"""


def cmd_install_hook(args: argparse.Namespace) -> int:
    hooks_dir = REPO_ROOT / ".git" / "hooks"
    if not hooks_dir.is_dir():
        print("这个目录不是 git 仓库（或用的是 worktree 布局），装不了钩子。", file=sys.stderr)
        return 2
    hooks_dir.mkdir(parents=True, exist_ok=True)
    target = hooks_dir / HOOK_NAME
    if target.exists() and not args.force:
        print(f"{target} 已经存在了。加 --force 覆盖。")
        return 1
    target.write_text(_HOOK_TEMPLATE, encoding="utf-8", newline="\n")
    try:
        target.chmod(0o755)
    except OSError:
        pass  # Windows 上权限位没有意义，git 照样会跑
    print(f"装好了：{target}")
    print("以后每次 git push 之前会自动扫一遍；有命中就推不出去。")
    print("（真要强行推：git push --no-verify）")
    return 0


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="scripts/gate.py",
        description="One Agent 本地门禁（推送前拦 + 远端审计）",
    )
    sub = parser.add_subparsers(dest="command")

    push = sub.add_parser("push", help="扫这次推送会带上去的东西")
    push.add_argument("--json", type=Path, default=None, help="写一份 JSON 报告")
    push.set_defaults(func=cmd_push)

    audit = sub.add_parser("audit-remote", help="克隆远端仓库独立扫描")
    audit.add_argument("--url", default=None, help="远端地址；不写就用 origin 的")
    audit.add_argument("--workdir", type=Path, default=None, help="把克隆放在哪")
    audit.add_argument("--json", type=Path, default=None, help="写一份 JSON 报告")
    audit.set_defaults(func=cmd_audit_remote)

    install = sub.add_parser("install-hook", help="把 pre-push 钩子装上")
    install.add_argument("--force", action="store_true", help="覆盖已有的钩子")
    install.set_defaults(func=cmd_install_hook)

    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        args = parser.parse_args(["push", *(argv or [])])
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
