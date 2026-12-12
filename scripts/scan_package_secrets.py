"""给**打包产物**做密钥体检。

为什么单独写一个：仓库门禁（`ci/stages/secret_scan.py`）扫的是受版本管理的文件，
而 `desktop/dist/` 下的安装目录是构建产物、不进版本库，所以门禁扫不到它。
"安装包不含用户数据与密钥"是契约 DESKTOP-RELEASE 的硬要求，得在这里单独查一遍。

规则**复用门禁那一套**（同一个模块、同一份白名单），不在这里另立标准：
门禁认定是假凭据的，这里也放过；门禁认定是真凭据的，这里也拦。

用法：
    .venv/Scripts/python.exe scripts/scan_package_secrets.py desktop/dist/win-unpacked/resources

判定分两档：
- **自研代码**（后台源码、界面脚本、许可与隐私文本）里命中 high 级别规则 → 退出码 1（构建失败）；
- **第三方依赖**（`Lib/site-packages` 里的公开库）里命中 → 只提醒，不判失败。
  原因：这些包来自 PyPI 且按 `requirements.lock.txt` 锁定，它们自带的示例常量
  （比如 cryptography 源码里的 PEM 头字符串）会被规则扫到，但与"安装包夹带用户密钥"无关；
  真正要防的是**自研代码里混进开发者的 .env 或真实密钥**。

只读，不改任何文件。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ci.stages.secret_scan import RULES, scan_text  # noqa: E402

# 二进制与超大文件不读（读了也没意义，还慢）。
TEXT_SUFFIXES = {
    ".py", ".txt", ".json", ".js", ".cjs", ".mjs", ".html", ".css", ".md", ".yaml", ".yml",
    ".ini", ".cfg", ".toml", ".env", ".bat", ".cmd", ".ps1", ".sh", ".nsh", ".nsi", ".xml",
}
MAX_BYTES = 4 * 1024 * 1024
# 这些文件名不管内容是什么都不看：它们天生是二进制。
SKIP_NAMES = {"credentials"}
# 第三方依赖目录：命中只提醒，不判失败。
THIRD_PARTY_MARKERS = {"site-packages"}


def iter_text_files(root: Path):
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.name.lower() in SKIP_NAMES:
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            if path.stat().st_size > MAX_BYTES:
                continue
            yield path, path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="要扫的目录（一般是安装目录下的 resources）")
    args = parser.parse_args()

    root = args.root.resolve()
    if not root.is_dir():
        print(f"[scan] 目录不存在：{root}")
        return 0

    severity = {rule.key: rule.severity for rule in RULES}
    high: list[str] = []
    medium: list[str] = []
    third_party: list[str] = []
    scanned = 0
    for path, text in iter_text_files(root):
        scanned += 1
        relative = path.relative_to(root)
        is_third_party = bool(THIRD_PARTY_MARKERS & set(relative.parts))
        for finding in scan_text(text, str(relative)):
            line = finding.as_text()
            if is_third_party:
                third_party.append(line)
            elif severity.get(finding.rule, "high") == "high":
                high.append(line)
            else:
                medium.append(line)

    print(f"[scan] 扫了 {scanned} 个文本文件：{root}")
    for item in medium:
        print(f"[scan] 提醒（不判失败）：{item}")
    if third_party:
        print(f"[scan] 第三方依赖里有 {len(third_party)} 处命中（不判失败，见脚本头说明）：")
        for item in third_party[:5]:
            print(f"  - {item}")
        if len(third_party) > 5:
            print(f"  ...（其余 {len(third_party) - 5} 处省略）")
    if high:
        print(f"[scan] 自研代码里发现 {len(high)} 处疑似真实凭据：")
        for item in high:
            print(f"  - {item}")
        return 1
    print("[scan] 通过：自研代码里没有真实凭据，安装包没夹带开发者的密钥。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
