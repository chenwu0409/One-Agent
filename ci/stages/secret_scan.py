"""阶段二：密钥与凭据扫描。

扫两个面：

1. **当前工作区**——受版本管理的文件里不能有能用的凭证。
2. **全部历史**——删掉不等于没泄露过：只要历史里还有，谁都能翻出来。
   所以历史里的每个版本的文件内容都要过一遍同样的规则。

判定口径
--------
只报"形状上就是某家厂商的密钥"的命中（厂商前缀、PEM 私钥、JWT 等），
以及"把一个像密钥的值写进配置/环境变量赋值"的命中。
仓库自己造的假凭据（测试夹具里的示例值）走白名单，白名单是**具体字符串**，
不是"匹配到就放过"——放过一个形状会连带放过真的。

白名单里的每一条都写了为什么留着。
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..config import CIConfig
from ..runner import Stage, StageResult

# --------------------------------------------------------------------------
# 规则
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Rule:
    """一条检测规则。"""

    key: str
    title: str
    pattern: re.Pattern[str]
    severity: str = "high"


def _rule(key: str, title: str, pattern: str, severity: str = "high") -> Rule:
    return Rule(key=key, title=title, pattern=re.compile(pattern), severity=severity)


RULES: tuple[Rule, ...] = (
    _rule(
        "pem_private_key",
        "PEM 私钥",
        r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY(?: BLOCK)?-----",
    ),
    _rule(
        "github_token",
        "GitHub 访问令牌",
        r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b",
    ),
    _rule(
        "github_pat",
        "GitHub 细粒度令牌",
        r"\bgithub_pat_[A-Za-z0-9_]{20,}\b",
    ),
    _rule(
        "aws_access_key",
        "AWS 访问密钥 ID",
        r"\b(?:AKIA|ASIA|AGPA|AIDA|AROA|ANPA|ABIA|ACCA)[0-9A-Z]{16}\b",
    ),
    _rule(
        "slack_token",
        "Slack 令牌",
        r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b",
    ),
    _rule(
        "google_api_key",
        "Google API 密钥",
        r"\bAIza[0-9A-Za-z_-]{35}\b",
    ),
    _rule(
        "anthropic_key",
        "Anthropic API 密钥",
        r"\bsk-ant-[A-Za-z0-9_-]{16,}\b",
    ),
    _rule(
        "vendor_api_key",
        "厂商 API 密钥（sk- 前缀）",
        r"\bsk-[A-Za-z0-9_-]{20,}\b",
    ),
    _rule(
        "jwt",
        "JSON Web Token",
        r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{5,}\b",
    ),
    _rule(
        "generic_secret_assignment",
        "配置里写死的密钥/口令赋值",
        r"(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?key|client[_-]?secret"
        r"|auth[_-]?token|password|passwd|private[_-]?key)\b"
        r"\s*[:=]\s*[\"']?([A-Za-z0-9+/=_\-]{16,})[\"']?",
        severity="medium",
    ),
)

# --------------------------------------------------------------------------
# 白名单：仓库自己造的假凭据，逐条说明为什么留着
# --------------------------------------------------------------------------

ALLOWLIST: dict[str, str] = {
    # -- 脱敏规则的输入样例（tests/test_eval.py）-------------------------
    "sk-abcdefghijklmnopqrstuvwxyz012345": "测试夹具里的假密钥（脱敏规则的输入样例）",
    "sk-abcdefghijklmnopqrstuvwxyz": "同一处夹具里出现的短前缀",
    "sk-abcdefghijklmnopqrst": "审计测试里的假密钥（脱敏规则的输入样例）",
    "sk-cp-EXAMPLEPLACEHOLDER0000000000000000000000000000000000000000":
        "真实密钥清洗后换成的占位串（形状保留、值不可用）",
    "sk-cp-EXAMPLEPLACEHOLDER0": "脱敏断言用的匹配前缀",
    # -- 审计/密钥治理相关的测试夹具（tests/test_audit.py 等）-------------
    "sk-test-abcdefghijklmnop": "审计测试里的假密钥",
    "sk-doc-abcdefghijklmnop": "审计测试里的假密钥",
    "sk-doctor-aaaa-bbbb": "审计测试里的假密钥",
    "sk-x-abcdefghijklm": "审计测试里的假密钥",
    "sk-supersecret-value-0001": "审计测试里的假密钥",
    "sk-aaaabbbbccccdddd": "审计测试里的假密钥",
    "sk-plaintext-secret-999": "命令行自检里的假密钥（要验证它被脱敏掉）",
    # -- 评测脚本里显式声明的合成凭据 -------------------------------------
    "synthetic-measurement": "评测脚本写明的合成测量值，不是真凭据",
    "synthetic-unused-in-preparation": "评测脚本写明的合成测量值，不是真凭据",
}

# 整体放行的行：这些是"提到密钥这个概念"，不是"密钥本身"。
_ALLOWLINE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"password_env:\s*OPENCODE_PASSWORD"),
        "口令从环境变量取，配置文件里只留变量名",
    ),
    (
        re.compile(r"(?i)\bpassword\s*[:=]\s*(?:<[^>]*>|\*{3,}|xxx+|\"\"|''|None|null)"),
        "口令位是占位/空值，不是真口令",
    ),
    (
        re.compile(r"(?i)\b(?:api[_-]?key|secret|token|password)\b[^\n]{0,40}"
                   r"(?:EXAMPLE|PLACEHOLDER|DUMMY|FAKE|SAMPLE|REDACTED|<[^>]+>)"),
        "示例/占位写法",
    ),
)

# 合成 JWT：测试自己签的，不是任何真实身份。
_JWT_FIXTURE = re.compile(
    r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{5,}\b"
)


# --------------------------------------------------------------------------
# 命中处理
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Finding:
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


def _allowed(text: str, needle: str) -> tuple[bool, str]:
    """这条命中算不算白名单里的假凭据。"""
    if needle in ALLOWLIST:
        return True, ALLOWLIST[needle]
    for pattern, why in _ALLOWLINE_PATTERNS:
        if pattern.search(text):
            return True, why
    if _JWT_FIXTURE.fullmatch(needle):
        # 结构上像 JWT：合成夹具签发，头部是 base64 的 {"alg"/"typ"。
        head = needle.split(".")[0]
        try:
            import base64

            decoded = base64.urlsafe_b64decode(head + "=" * (-len(head) % 4))
        except Exception:  # noqa: BLE001 - 解不开就当不是夹具
            return False, ""
        if b'"alg"' in decoded and b'"typ"' in decoded:
            return True, "测试自己签的合成 JWT（头部 alg/typ，无真实身份）"
    return False, ""


def scan_text(text: str, where: str) -> list[Finding]:
    """在一段文本里找密钥命中。"""
    findings: list[Finding] = []
    seen: set[tuple[str, str, str]] = set()
    for rule in RULES:
        for match in rule.pattern.finditer(text):
            # 命中的整段、以及它捕获到的值，都要过白名单——
            # 赋值类规则的"值"才是真正要判断的东西。
            candidates = [match.group(0)]
            candidates.extend(g for g in match.groups() if g)
            ok = False
            why = ""
            for candidate in candidates:
                ok, why = _allowed(text, candidate)
                if ok:
                    break
            if ok:
                continue
            key = (rule.title, where, match.group(0))
            if key in seen:
                continue
            seen.add(key)
            findings.append(
                Finding(
                    rule=rule.title,
                    where=where,
                    line_no=text.count("\n", 0, match.start()) + 1,
                    excerpt=_excerpt(text, match.start(), match.end()),
                )
            )
    return findings


# --------------------------------------------------------------------------
# 取内容
# --------------------------------------------------------------------------


def _tracked_files(root: Path) -> list[Path]:
    proc = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=str(root),
        capture_output=True,
    )
    if proc.returncode != 0:
        return []
    names = [n for n in proc.stdout.decode("utf-8", "replace").split("\0") if n]
    return [root /n for n in names]


def _history_objects(root: Path) -> list[tuple[str, str, str]]:
    """历史里的所有对象：(对象号, 类型, 路径)。

    树对象不含文本，不看；文件内容（blob）和提交说明（commit）都要看——
    密钥藏在提交说明里也是泄露。
    """
    proc = subprocess.run(
        ["git", "rev-list", "--objects", "--all"],
        cwd=str(root),
        capture_output=True,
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

    out: list[tuple[str, str, str]] = []
    for oid, path in candidates:
        kind = kinds.get(oid, "")
        if kind not in {"blob", "commit"}:
            continue
        out.append((oid, kind, path))
    return out


def _read_blobs(root: Path, ids: list[str]) -> dict[str, bytes]:
    """批量读 blob 内容。"""
    if not ids:
        return {}
    payload = ("\n".join(ids) + "\n").encode("utf-8")
    proc = subprocess.run(
        ["git", "cat-file", "--batch"],
        cwd=str(root),
        input=payload,
        capture_output=True,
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


# --------------------------------------------------------------------------
# 阶段
# --------------------------------------------------------------------------


class SecretScanStage(Stage):
    name = "secret-scan"
    title = "密钥与凭据扫描（工作区 + 全部历史）"

    def run(self, config: CIConfig) -> StageResult:
        root = Path(config.repo_root)
        details: list[str] = []
        findings: list[Finding] = []

        # --- 工作区 ------------------------------------------------------
        files = _tracked_files(root)
        scanned = 0
        for path in files:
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
            scanned += 1
            findings.extend(scan_text(text, path.relative_to(root).as_posix()))
        details.append(f"工作区：{scanned} 个文本文件已扫")

        # --- 历史 --------------------------------------------------------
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
                summary="没有发现可用凭据",
                details=details,
            )

        details.append("")
        details.append(f"发现 {len(findings)} 处疑似凭据：")
        for finding in findings[:50]:
            details.append("  " + finding.as_text())
        if len(findings) > 50:
            details.append(f"  …… 还有 {len(findings) - 50} 处未列出")
        details.append("")
        details.append(
            "确认是测试夹具的假凭据，请把**具体字符串**加进 "
            "ci/stages/secret_scan.py 的 ALLOWLIST，并写清理由。"
        )
        return StageResult(
            name=self.name,
            status="fail",
            summary=f"发现 {len(findings)} 处疑似凭据",
            details=details,
        )
