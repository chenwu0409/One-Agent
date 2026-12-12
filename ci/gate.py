"""本地门禁：推送前的最后一道关，以及对远端仓库的独立审计。

这里做两件互相独立的事：

1. **推送前拦**——只扫"这次推送真正会带上去的东西"：受版本管理的工作区文件，
   加上远端还没有、本地新增的那些提交与文件内容。有命中就拦下这次推送。
2. **远端审计**——把远端仓库重新克隆一份，独立扫一遍。

为什么第 2 件事不能省：本地干净不等于远端干净。历史被改写过、曾经漏推过、
或者别人往远端推过东西，本地都看不出来。要回答"GitHub 上那个仓库里到底
有没有密钥"，只能去扫远端那份。

判定口径与流水线里的两个扫描阶段完全一致（同一套规则、同一份白名单），
所以本地拦下来的和流水线判红的不会打架。
"""

from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .stages import privacy_scan, secret_scan

# 全零的提交号：新分支在远端还不存在。
NULL_SHA = "0" * 40


@dataclass
class GateReport:
    """一次门禁扫描的结论。"""

    scanned_files: int = 0
    scanned_objects: int = 0
    hits: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)
    _seen: set[str] = field(default_factory=set, repr=False)

    def add_hit(self, hit: str) -> None:
        """记一条命中，同一条只记一次。

        同一个文件既在工作区里、又在这次要推的提交里，两处会各报一次——
        那是**一个问题**，报两遍会让人以为有两个问题。
        """
        if hit in self._seen:
            return
        self._seen.add(hit)
        self.hits.append(hit)

    @property
    def ok(self) -> bool:
        """有没有命中。"""
        return not self.hits

    def as_dict(self) -> dict[str, object]:
        return {
            "scanned_files": self.scanned_files,
            "scanned_objects": self.scanned_objects,
            "hits": list(self.hits),
            "details": list(self.details),
            "ok": self.ok,
        }


# --------------------------------------------------------------------------
# git 底层
# --------------------------------------------------------------------------


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _git_ok(root: Path, *args: str) -> bool:
    return _git(root, *args).returncode == 0


def upstream_ref(root: Path) -> str | None:
    """当前分支的上游引用（例如 ``origin/main``）；没有就返回 None。"""
    proc = _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    name = (proc.stdout or "").strip()
    if proc.returncode != 0 or not name or name == "@{u}":
        return None
    return name


def parse_pre_push_lines(text: str) -> list[tuple[str, str]]:
    """解析 pre-push 钩子收到的行。

    每一行的格式是 Git 定的：
    ``<本地引用> <本地提交号> <远端引用> <远端提交号>``。
    远端引用还不存在时，提交号是全零。

    返回 ``[(本地提交号, 远端提交号), ...]``。
    """
    pairs: list[tuple[str, str]] = []
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        local_sha, remote_sha = parts[1], parts[3]
        if len(local_sha) != 40:
            continue
        pairs.append((local_sha, remote_sha))
    return pairs


# --------------------------------------------------------------------------
# 取内容
# --------------------------------------------------------------------------


def _tracked_files(root: Path) -> list[Path]:
    proc = _git(root, "ls-files", "-z")
    if proc.returncode != 0:
        return []
    names = [n for n in (proc.stdout or "").split("\0") if n]
    return [root / n for n in names]


def _objects_in_range(root: Path, base: str | None, tip: str) -> list[tuple[str, str]]:
    """取一个提交区间里的对象：``[(对象号, 路径), ...]``。

    ``base`` 是远端已有的提交号；传 None 表示"远端还没有，全部都要看"。
    树对象不含文本，不看；文件内容（blob）和提交说明（commit）都要看——
    密钥藏在提交说明里也是泄露。
    """
    rev = tip if not base else f"{base}..{tip}"
    proc = _git(root, "rev-list", "--objects", rev)
    if proc.returncode != 0:
        return []
    candidates: list[tuple[str, str]] = []
    for line in (proc.stdout or "").splitlines():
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
    for line in (check.stdout or b"").decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            kinds[parts[0]] = parts[1]

    return [
        (oid, path)
        for oid, path in candidates
        if kinds.get(oid, "") in {"blob", "commit"}
    ]


def _all_objects(root: Path) -> list[tuple[str, str]]:
    """仓库里所有引用可达的对象：``[(对象号, 路径), ...]``。"""
    proc = _git(root, "rev-list", "--objects", "--all")
    if proc.returncode != 0:
        return []
    candidates: list[tuple[str, str]] = []
    for line in (proc.stdout or "").splitlines():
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
    for line in (check.stdout or b"").decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            kinds[parts[0]] = parts[1]

    return [
        (oid, path)
        for oid, path in candidates
        if kinds.get(oid, "") in {"blob", "commit"}
    ]


def _read_objects(root: Path, oids: list[str]) -> dict[str, bytes]:
    """批量读对象内容。"""
    if not oids:
        return {}
    payload = ("\n".join(oids) + "\n").encode("utf-8")
    proc = subprocess.run(
        ["git", "cat-file", "--batch"],
        cwd=str(root),
        input=payload,
        capture_output=True,
    )
    data = proc.stdout
    out: dict[str, bytes] = {}
    pos = 0
    for oid in oids:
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


# --------------------------------------------------------------------------
# 扫描
# --------------------------------------------------------------------------


def _scan_text(text: str, where: str, report: GateReport) -> None:
    """对一段文本跑两套规则，把命中记进报告。"""
    for finding in secret_scan.scan_text(text, where):
        report.add_hit(f"密钥｜{finding.as_text()}")
    for finding in privacy_scan.scan_text(text, where):
        report.add_hit(f"隐私｜{finding.as_text()}")


def scan_worktree(root: Path, report: GateReport | None = None) -> GateReport:
    """扫工作区里受版本管理的文件。"""
    report = report or GateReport()
    for path in _tracked_files(root):
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\0" in raw[:8192]:
            continue  # 二进制
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        report.scanned_files += 1
        try:
            where = path.relative_to(root).as_posix()
        except ValueError:
            where = path.name
        _scan_text(text, where, report)
    report.details.append(f"工作区：{report.scanned_files} 个文本文件已扫")
    return report


def scan_objects(
    root: Path,
    objects: list[tuple[str, str]],
    report: GateReport | None = None,
) -> GateReport:
    """扫一批对象（文件内容与提交说明）。"""
    report = report or GateReport()
    if not objects:
        report.details.append("历史：没有新增对象")
        return report

    path_of = {oid: path for oid, path in objects}
    contents = _read_objects(root, list(path_of))
    hit_objects = 0
    for oid, raw in contents.items():
        if b"\0" in raw[:8192]:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        path = path_of.get(oid) or ""
        where = f"提交说明 {oid[:12]}" if not path else path
        before = len(report.hits)
        _scan_text(text, where, report)
        if len(report.hits) > before:
            hit_objects += 1
    report.scanned_objects += len(contents)
    report.details.append(
        f"历史：{len(contents)} 个对象（文件内容与提交说明）已扫，"
        f"其中 {hit_objects} 个有命中"
    )
    return report


def scan_push(
    root: Path,
    ranges: list[tuple[str, str]] | None = None,
) -> GateReport:
    """扫"这次推送会带上去的东西"。

    ``ranges`` 是 ``[(本地提交号, 远端已有提交号), ...]``；不传就按当前分支的
    上游推算（没有上游就当全部都是新的）。
    """
    report = GateReport()
    scan_worktree(root, report)

    if ranges is None:
        upstream = upstream_ref(root)
        base = None
        if upstream:
            proc = _git(root, "rev-parse", "--verify", upstream)
            if proc.returncode == 0:
                base = (proc.stdout or "").strip() or None
        proc = _git(root, "rev-parse", "HEAD")
        tip = (proc.stdout or "").strip()
        if not tip:
            report.details.append("历史：仓库里还没有提交，没有可扫的历史")
            return report
        ranges = [(tip, base or NULL_SHA)]

    seen: set[str] = set()
    objects: list[tuple[str, str]] = []
    for tip, base in ranges:
        effective_base = None if base == NULL_SHA else base
        for oid, path in _objects_in_range(root, effective_base, tip):
            if oid in seen:
                continue
            seen.add(oid)
            objects.append((oid, path))

    scan_objects(root, objects, report)
    return report


def scan_local_history(root: Path) -> GateReport:
    """扫本地仓库的全部历史（不看远端）。"""
    report = GateReport()
    scan_worktree(root, report)
    scan_objects(root, _all_objects(root), report)
    return report


# --------------------------------------------------------------------------
# 远端审计
# --------------------------------------------------------------------------


def audit_remote(
    remote_url: str,
    workdir: Path | None = None,
    include_pull_refs: bool = True,
) -> GateReport:
    """把远端仓库克隆一份，独立扫一遍。

    这是唯一能回答"GitHub 上那个仓库里到底有没有密钥"的做法——本地那份
    再干净，也证明不了远端那份干净。
    """
    report = GateReport()
    tmp = None
    try:
        if workdir is None:
            tmp = tempfile.mkdtemp(prefix="one-agent-remote-audit-")
            clone_root = Path(tmp) / "repo"
        else:
            workdir.mkdir(parents=True, exist_ok=True)
            clone_root = workdir / "repo"

        proc = subprocess.run(
            ["git", "clone", "--mirror", "--quiet", remote_url, str(clone_root)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            report.details.append(
                "远端克隆失败：" + ((proc.stderr or proc.stdout or "").strip()[:300])
            )
            report.add_hit("远端审计｜无法克隆远端仓库，审计未完成")
            return report

        if include_pull_refs:
            fetch = subprocess.run(
                [
                    "git",
                    "-C",
                    str(clone_root),
                    "fetch",
                    "--quiet",
                    "origin",
                    "+refs/pull/*:refs/remotes/pull/*",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if fetch.returncode != 0:
                report.details.append(
                    "拉取 PR 引用失败（不影响主分支的结论）："
                    + (fetch.stderr or "").strip()[:200]
                )

        report.details.append(f"远端：{remote_url}")
        scan_objects(clone_root, _all_objects(clone_root), report)
        return report
    finally:
        if tmp is not None:
            import shutil

            shutil.rmtree(tmp, ignore_errors=True)


def _main(argv: list[str] | None = None) -> int:  # pragma: no cover - 命令行
    import argparse
    import json
    import sys

    parser = argparse.ArgumentParser(prog="ci.gate", description="本地门禁")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--push", action="store_true", help="扫这次推送会带上去的东西")
    group.add_argument("--local", action="store_true", help="扫本地工作区与全部历史")
    group.add_argument("--remote", metavar="地址", help="克隆远端仓库独立审计")
    parser.add_argument("--json", type=Path, default=None, help="写一份 JSON 报告")
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parents[1]
    if args.remote:
        report = audit_remote(args.remote)
    elif args.local:
        report = scan_local_history(root)
    else:
        report = scan_push(root)

    print("=" * 72)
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
    print("结论：" + ("通过" if report.ok else "不通过"))
    print("=" * 72)

    if args.json:
        args.json.write_text(
            json.dumps(report.as_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return 0 if report.ok else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
