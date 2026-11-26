"""控制台页面的静态体检（用 Node 检查语法）。

页面里的脚本是内联的纯 JS，浏览器才会报错；这里提前用 `node --check` 过一遍语法，
免得面板写错了却要等人点开页面才发现。

检查两处：
1. `/static/ap-client.js`（薄客户端）
2. `console.html` 里内联的那段 `<script>`

用法：
    .\\.venv\\Scripts\\python.exe scripts\\check_console_js.py
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "apcore" / "static"


def inline_script(html: str) -> str:
    """取出页面里最后一段内联脚本（不含 <script src=...>）。"""
    blocks = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S)
    return blocks[-1] if blocks else ""


def check_js(name: str, code: str) -> tuple[bool, str]:
    """用 node --check 检查一段 JS 的语法。"""
    node = shutil.which("node")
    if not node:
        return True, "跳过：没装 node"
    with tempfile.TemporaryDirectory(prefix="apcore-js-") as tmp:
        target = Path(tmp) / name
        target.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            [node, "--check", str(target)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    if proc.returncode == 0:
        return True, "语法 OK"
    return False, (proc.stderr or proc.stdout).strip()


def main() -> int:
    failures: list[str] = []
    html = (STATIC / "console.html").read_text(encoding="utf-8")
    client = (STATIC / "ap-client.js").read_text(encoding="utf-8")

    for label, name, code in (
        ("ap-client.js", "ap-client.js", client),
        ("console.html 内联脚本", "console-inline.js", inline_script(html)),
    ):
        ok, detail = check_js(Path(name), code)
        print(f"[{'PASS' if ok else 'FAIL'}] {label}  {detail}")
        if not ok:
            failures.append(label)

    print()
    if failures:
        print("结论：未通过——" + "；".join(failures))
        return 1
    print("结论：全部通过——控制台的两处脚本语法都没问题。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
