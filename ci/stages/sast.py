"""阶段四：静态安全扫描（SAST）。

用 Bandit 扫产品代码（``src/``），报出**中等及以上严重度且中等及以上置信度**
的问题。判定口径是"基线 + 新增"：

- 已经在基线里、并且写清了理由的命中 → 记为已接受，不算失败；
- 基线之外的任何新命中 → 失败。

这样门禁不是摆设：新增一处 ``shell=True``、新增一处不带超时的外部请求，
都会立刻变红；而仓库原有的、逐条有理由的历史命中不会天天打扰人。

基线在 :data:`SUPPRESSIONS` 里，每条都写了"为什么这条可以接受"。
匹配键是「规则编号 + 文件 + 那一行代码」，不是行号——代码挪了位置，
基线仍然对得上；但换一行写法，就不再被基线放过。

工具没装时：本地模式记为跳过（并尝试装一次），托管模式记为失败
（门禁上"没跑"和"跑过"必须分得开）。
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..config import CIConfig
from ..runner import Stage, StageResult
from . import _util

BANDIT_REQUIREMENT = "bandit>=1.7,<2"

# --------------------------------------------------------------------------
# 已接受的历史命中（每条都写了理由）
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Suppression:
    """一条已接受的命中。"""

    rule: str
    path: str
    code: str
    reason: str


SUPPRESSIONS: tuple[Suppression, ...] = (
    Suppression(
        rule="B324",
        path="src/apcore/approvals.py",
        code='digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:10]',
        reason="审批条目的编号指纹，只用来判重，不是安全用途，也不参与任何鉴权判定。",
    ),
    Suppression(
        rule="B608",
        path="src/apcore/checkpoint/store.py",
        code='f"delete from checkpoints where thread_id = ? and checkpoint_id not in ({placeholders})",',
        reason="拼进 SQL 的只有问号占位符的个数（由列表长度算出），值全部走参数绑定，"
               "没有把外部内容拼进语句。",
    ),
    Suppression(
        rule="B608",
        path="src/apcore/checkpoint/store.py",
        code='f"delete from writes where thread_id = ? and checkpoint_id not in ({placeholders})",',
        reason="同上：占位符个数由列表长度算出，值全部走参数绑定。",
    ),
    Suppression(
        rule="B108",
        path="src/apcore/execution/isolated_worker.py",
        code="'--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',",
        reason="这是 bubblewrap 沙箱的挂载参数：在沙箱内部挂一个空的 /tmp，"
               "不是宿主上创建临时文件。",
    ),
    Suppression(
        rule="B108",
        path="src/apcore/execution/isolated_worker.py",
        code="'--chdir', '/project', '--setenv', 'PATH', '/usr/bin', '--setenv', 'HOME', '/tmp']",
        reason="同上：沙箱内部把 HOME 指到沙箱自己的 tmpfs，不是宿主临时文件。",
    ),
    Suppression(
        rule="B314",
        path="src/apcore/execution/isolated_worker.py",
        code="cases=list(ET.fromstring(report.read_bytes()).iter('testcase'))",
        reason="解析的是沙箱自己跑出来的 JUnit 报告，且有大小上限，"
               "不是外部不可信输入。",
    ),
    Suppression(
        rule="B314",
        path="src/apcore/tools.py",
        code="root = ET.fromstring(text)",
        reason="解析的是搜索服务返回的 RSS：输入长度有上限（_MAX_FETCH_BYTES），"
               "并且解析前先拒绝带 DOCTYPE/ENTITY 声明的内容（实体膨胀这类攻击进不来），"
               "解析失败一律如实报错，不当数据用。",
    ),
    Suppression(
        rule="B310",
        path="src/apcore/tools.py",
        code="with urllib.request.urlopen(req, timeout=20) as resp:",
        reason="三处（搜索结果页、查地名、查天气）：地址都是本文件写死的 https 常量，"
               "调用前统一过域名白名单（_domain_allowed），并且都带 20 秒超时。",
    ),
    Suppression(
        rule="B324",
        path="src/apcore/memory/compress.py",
        code='return f"{stamp}-{hashlib.sha1(raw.encode()).hexdigest()[:8]}"',
        reason="分片名的去重后缀，不是安全用途。",
    ),
    Suppression(
        rule="B113",
        path="src/apcore/projects.py",
        code="previous = requests.get(key)",
        reason="误报：这里的 requests 是本地字典变量（请求台账），不是 requests 库，"
               "不涉及网络调用，因此没有超时可设。",
    ),
    Suppression(
        rule="B324",
        path="src/apcore/textnorm.py",
        code='return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:length]',
        reason="约束条目的指纹，只用来判是不是同一条，不参与鉴权。",
    ),
    Suppression(
        rule="B310",
        path="src/apcore/tools.py",
        code="with urllib.request.urlopen(req, timeout=max(1, int(timeout_seconds))) as resp:",
        reason="调用前已经强制只收 http/https，并按域名白名单放行；"
               "读取的是外部网页内容，本身就是要取的东西。",
    ),
    Suppression(
        rule="B324",
        path="src/apcore/tools.py",
        code='spill = _spill(f"http-{hashlib.sha1(text.encode()).hexdigest()[:10]}.txt", text)',
        reason="超长内容的落盘文件名指纹，不是安全用途。",
    ),
    Suppression(
        rule="B324",
        path="src/apcore/tools.py",
        code='spill = _spill(f"read-{hashlib.sha1(text.encode()).hexdigest()[:10]}.txt", text)',
        reason="超长内容的落盘文件名指纹，不是安全用途。",
    ),
    Suppression(
        rule="B324",
        path="src/apcore/tools.py",
        code="sha = hashlib.sha1(content.encode()).hexdigest()[:12]",
        reason="产物登记用的短指纹，不是安全用途。",
    ),
    Suppression(
        rule="B602",
        path="src/apcore/tools.py",
        code="shell=True,",
        reason="命令执行本身就是这个产品的能力：调用前有危险命令拦截清单，"
               "并且执行要过人工确认闸门。这是产品设计，不是疏漏。",
    ),
    Suppression(
        rule="B324",
        path="src/apcore/tools.py",
        code='spill = _spill(f"shell-{hashlib.sha1(out.encode()).hexdigest()[:10]}.log", out)',
        reason="超长输出的落盘文件名指纹，不是安全用途。",
    ),
)


def _install_bandit(python: str) -> bool:
    """装一下 bandit；装不上就返回 False。"""
    proc = subprocess.run(
        [python, "-m", "pip", "install", BANDIT_REQUIREMENT],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    return proc.returncode == 0


def _bandit_available(python: str) -> bool:
    try:
        proc = subprocess.run(
            [python, "-m", "bandit", "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


class SastStage(Stage):
    name = "sast"
    title = "静态安全扫描（Bandit）"

    def run(self, config: CIConfig) -> StageResult:
        root = Path(config.repo_root)
        python = _util.python_exe()
        details: list[str] = []

        if not _bandit_available(python):
            details.append("本机没有 Bandit，尝试安装…")
            if not _install_bandit(python):
                message = "装不上 Bandit（多半是没网）。"
                if config.strict:
                    return StageResult(
                        name=self.name,
                        status="fail",
                        summary=message + "托管模式要求静态扫描必须真的跑过。",
                        details=details,
                    )
                return StageResult(
                    name=self.name,
                    status="skip",
                    summary=message + "本地模式记为跳过。",
                    details=details,
                )

        proc = _util.run(
            [python, "-m", "bandit", "-r", "src", "-ll", "-q", "-f", "json"],
            cwd=root,
            timeout=config.stage_timeout_s,
        )
        raw = (proc.stdout or "").strip()
        if not raw:
            return StageResult(
                name=self.name,
                status="fail",
                summary="Bandit 没有产出结果",
                details=_util.tail(proc.stdout + "\n" + proc.stderr, 20),
            )
        try:
            report = json.loads(raw.lstrip("\ufeff"))
        except json.JSONDecodeError as exc:
            return StageResult(
                name=self.name,
                status="fail",
                summary=f"Bandit 的结果读不出来：{exc}",
                details=_util.tail(raw, 20),
            )

        results = report.get("results") or []
        details.append(f"Bandit 报出 {len(results)} 处命中（中等及以上严重度与置信度）")

        accepted: list[str] = []
        fresh: list[str] = []
        for item in results:
            rule = str(item.get("test_id", "?"))
            path = str(item.get("filename", "")).replace("\\", "/")
            line_no = int(item.get("line_number") or 0)
            snippet = _source_line(root, path, line_no)
            reason = _match_suppression(rule, path, snippet)
            where = f"{path}:{line_no}"
            if reason:
                accepted.append(f"  {where}  [{rule}] 已接受 — {reason}")
            else:
                fresh.append(
                    f"  {where}  [{rule}] {item.get('issue_text', '')}\n"
                    f"      代码：{snippet}"
                )

        details.append(f"已接受（基线内、有理由）：{len(accepted)} 处")
        for line in accepted:
            details.append(line)

        if fresh:
            details.append("")
            details.append(f"新增命中（基线之外）：{len(fresh)} 处")
            details.extend(fresh)
            details.append("")
            details.append(
                "确认没问题就把（规则、文件、那一行代码、理由）加进 "
                "ci/stages/sast.py 的 SUPPRESSIONS；"
                "是真问题就改代码，别把门禁调松。"
            )
            return StageResult(
                name=self.name,
                status="fail",
                summary=f"新增 {len(fresh)} 处静态扫描命中",
                details=details,
            )

        return StageResult(
            name=self.name,
            status="pass",
            summary=f"没有新增静态扫描命中（{len(accepted)} 处基线命中已接受）",
            details=details,
        )


def _source_line(root: Path, path: str, line_no: int) -> str:
    """取文件里第 line_no 行的代码（去掉缩进）。"""
    if line_no <= 0:
        return ""
    try:
        lines = (root / path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    if line_no > len(lines):
        return ""
    return lines[line_no - 1].strip()


def _match_suppression(rule: str, path: str, snippet: str) -> str:
    """这条命中有没有基线理由。"""
    for item in SUPPRESSIONS:
        if item.rule == rule and item.path == path and item.code == snippet:
            return item.reason
    return ""
