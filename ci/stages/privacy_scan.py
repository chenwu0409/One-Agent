"""阶段三：个人隐私扫描。

仓库是要公开给协作方看的（虽然现在是私有库，但推送的那一刻起，内容就
可能被看到、被转发、被搜索）。所以除了密钥，还要挡住**个人身份信息**：

- 别人机器上的绝对路径（会暴露使用者账号名）；
- 仓库所有者本人的名字；
- 跑测试的机器名（JUnit 证据里的 ``hostname``）。

判定口径：个人路径里的用户名必须是占位符（``<user>``）或一个通用名
（alice / runner / oneagent 这类），不能是某个真人的账号。
仓库自带的通用名清单在 :data:`GENERIC_HOME_NAMES` 里。

所有者本人的名字在代码里用 Unicode 转义写出，这样扫描器自己的源码里
不会出现真名——否则扫描器就把它自己举报了。
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..config import CIConfig
from ..runner import Stage, StageResult

# 仓库所有者本人的名字（Unicode 转义，源码里不出现真名）。
OWNER_NAME = "\u9648\u6b66"

# 通用用户名：这些不是真人账号，出现它们是正常的。
GENERIC_HOME_NAMES = frozenset(
    {
        "<user>",
        "<用户名>",
        "user",
        "users",
        "alice",
        "bob",
        "carol",
        "tester",
        "runner",
        "ci",
        "ci-runner",
        "github",
        "runner_user",
        "oneagent",
        "app",
        "codex",
        "tmp",
        "temp",
        "nobody",
        "root",
        "build",
        "work",
    }
)

# 机器名：JUnit 证据里的 hostname 只能是中性值。
NEUTRAL_HOSTNAMES = frozenset({"ci-runner", "runner", "localhost", "github-actions"})

_WINDOWS_HOME = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+([^\\/\s\"'<>]+)")
_POSIX_HOME = re.compile(r"/(?:home|Users)/([^/\s\"'<>]+)")
_HOSTNAME_ATTR = re.compile(r"hostname=\"([^\"]*)\"")

# 用户名后面可能跟着标点（散文里的路径常常这样写），比较前先把这些尾巴去掉。
_NAME_TAIL = re.compile(r"[^A-Za-z0-9._\-]+$")


def _home_name(raw: str) -> str:
    """取路径里的用户名，去掉尾部的标点。"""
    return _NAME_TAIL.sub("", raw)


@dataclass(frozen=True)
class PrivacyFinding:
    rule: str
    where: str
    line_no: int
    excerpt: str

    def as_text(self) -> str:
        return f"{self.where}:{self.line_no}  [{self.rule}]  {self.excerpt}"


def _excerpt(text: str, start: int, end: int, width: int = 48) -> str:
    left = max(0, start - 12)
    right = min(len(text), end + 12)
    snippet = text[left:right].replace("\n", " ").replace("\r", " ").strip()
    prefix = "…" if left > 0 else ""
    suffix = "…" if right < len(text) else ""
    return f"{prefix}{snippet[:width]}{suffix}"


def scan_text(text: str, where: str) -> list[PrivacyFinding]:
    findings: list[PrivacyFinding] = []
    seen: set[tuple[str, str, str]] = set()

    def add(rule: str, start: int, end: int) -> None:
        key = (rule, where, text[start:end])
        if key in seen:
            return
        seen.add(key)
        findings.append(
            PrivacyFinding(
                rule=rule,
                where=where,
                line_no=text.count("\n", 0, start) + 1,
                excerpt=_excerpt(text, start, end),
            )
        )

    for match in _WINDOWS_HOME.finditer(text):
        if _home_name(match.group(1)) in GENERIC_HOME_NAMES:
            continue
        add("个人用户目录（Windows）", match.start(), match.end())

    for match in _POSIX_HOME.finditer(text):
        if _home_name(match.group(1)) in GENERIC_HOME_NAMES:
            continue
        add("个人用户目录（POSIX）", match.start(), match.end())

    for match in _HOSTNAME_ATTR.finditer(text):
        if match.group(1) in NEUTRAL_HOSTNAMES:
            continue
        add("机器名", match.start(), match.end())

    start = 0
    while True:
        pos = text.find(OWNER_NAME, start)
        if pos < 0:
            break
        add("所有者姓名", pos, pos + len(OWNER_NAME))
        start = pos + len(OWNER_NAME)

    return findings


def _tracked_files(root: Path) -> list[Path]:
    proc = subprocess.run(
        ["git", "ls-files", "-z"], cwd=str(root), capture_output=True
    )
    if proc.returncode != 0:
        return []
    names = [n for n in proc.stdout.decode("utf-8", "replace").split("\0") if n]
    return [root /n for n in names]


def _history_objects(root: Path) -> list[tuple[str, str, str]]:
    """历史里的所有对象：(对象号, 类型, 路径)。只保留文件内容与提交说明。"""
    proc = subprocess.run(
        ["git", "rev-list", "--objects", "--all"], cwd=str(root), capture_output=True
    )
    if proc.returncode != 0:
        return []
    candidates: list[tuple[str, str]] = []
    for line in proc.stdout.decode("utf-8", "replace").splitlines():
        if not line.strip():
            continue
        parts = line.split(" ", 1)
        candidates.append((parts[0], parts[1] if len(parts) > 1 else ""))

    if not candidates:
        return []
    payload = ("\n".join(oid for oid, _ in candidates) + "\n").encode("utf-8")
    check = subprocess.run(
        ["git", "cat-file", "--batch-check"],
        cwd=str(root),
        input=payload,
        capture_output=True,
    )
    kinds: dict[str, str] = {}
    for line in check.stdout.decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            kinds[parts[0]] = parts[1]

    return [
        (oid, kinds.get(oid, ""), path)
        for oid, path in candidates
        if kinds.get(oid, "") in {"blob", "commit"}
    ]


def _read_blobs(root: Path, ids: list[str]) -> dict[str, bytes]:
    if not ids:
        return {}
    payload = ("\n".join(ids) + "\n").encode("utf-8")
    proc = subprocess.run(
        ["git", "cat-file", "--batch"], cwd=str(root), input=payload, capture_output=True
    )
    data = proc.stdout
    out: dict[str, bytes] = {}
    pos = 0
    for oid in ids:
        nl = data.find(b"\n", pos)
        if nl < 0:
            break
        header = data[pos:nl].decode("ascii", "replace")
        pos = nl + 1
        parts = header.split()
        if len(parts) < 3:
            continue
        try:
            size = int(parts[2])
        except ValueError:
            continue
        out[oid] = data[pos:pos + size]
        pos += size + 1
    return out


class PrivacyScanStage(Stage):
    name = "privacy-scan"
    title = "个人隐私扫描（工作区 + 全部历史）"

    def run(self, config: CIConfig) -> StageResult:
        root = Path(config.repo_root)
        details: list[str] = []
        findings: list[PrivacyFinding] = []

        files = _tracked_files(root)
        scanned = 0
        for path in files:
            try:
                raw = path.read_bytes()
            except OSError:
                continue
            if b"\0" in raw[:8192]:
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            scanned += 1
            findings.extend(scan_text(text, path.relative_to(root).as_posix()))
        details.append(f"工作区：{scanned} 个文本文件已扫")

        objects = _history_objects(root)
        path_of = {oid: path for oid, _, path in objects}
        kind_of = {oid: kind for oid, kind, _ in objects}
        contents = _read_blobs(root, list(path_of))
        hit_objects = 0
        for oid, raw in contents.items():
            if b"\0" in raw[:8192]:
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if kind_of.get(oid) == "commit":
                where = f"提交说明 {oid[:12]}"
            else:
                where = path_of.get(oid) or oid[:12]
            found = scan_text(text, where)
            if found:
                hit_objects += 1
                findings.extend(found)
        details.append(
            f"历史：{len(contents)} 个对象（文件内容与提交说明）已扫，"
            f"其中 {hit_objects} 个有命中"
        )

        if not findings:
            return StageResult(
                name=self.name,
                status="pass",
                summary="没有发现个人身份信息",
                details=details,
            )

        details.append("")
        details.append(f"发现 {len(findings)} 处个人身份信息：")
        for finding in findings[:50]:
            details.append("  " + finding.as_text())
        if len(findings) > 50:
            details.append(f"  …… 还有 {len(findings) - 50} 处未列出")
        details.append("")
        details.append(
            "把本机路径改成占位符 C:\\Users\\<user>；"
            "确实是通用名的话，加进 ci/stages/privacy_scan.py 的 "
            "GENERIC_HOME_NAMES 或 NEUTRAL_HOSTNAMES，并写清理由。"
        )
        return StageResult(
            name=self.name,
            status="fail",
            summary=f"发现 {len(findings)} 处个人身份信息",
            details=details,
        )
