"""统一的审计流水与脱敏体检。

为什么要有这一层：
今天各处的"留痕"是各写各的——令牌签发写一条、宪法写入自己写台账、
工具调用写 trace。出了事要复盘，只能一个地方一个地方翻，而且翻出来的东西
**不一定不漏密钥**：trace 里写进了一段带 API Key 的命令行，就是一次泄露。

所以这一层做两件事：

1. **统一审计流水**（谁、何时、做了什么、结果），落在租户自己的目录里，
   按租户可查、可导出。写审计的动作本身**不写明文密钥**——只记"改了凭证"，
   不记"改成什么 Key"。

2. **脱敏体检**：定期扫一遍租户目录里的日志与 trace，看有没有明文密钥、
   令牌、口令漏进去；命中就报告（只给掩码与位置，不把泄露内容再抄一遍）。

口径：

- **审计写失败不阻断业务**：审计是"事后能查"的东西，不是业务的前置条件。
  写不进去只记一笔，不让任务失败。
- **审计不记明文**：任何写进审计的字段都要先过一遍脱敏（见 `redact`）。
- **体检只报告不删改**：发现泄露只报告位置与类型，改不改由人决定——
  自动删日志可能把唯一的证据也删了。
- **跨租户不可见**：审计按租户分文件；跨租户汇总要走管理级权限。
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

# 审计流水文件名（落在租户目录的 trace/ 下）
AUDIT_FILE = "audit.jsonl"

# 写审计的锁（多线程下不串行化写坏行）
_LOCK = threading.Lock()

# --------------------------------------------------------------------------
# 脱敏：写进审计前统一过一遍
# --------------------------------------------------------------------------

# 需要脱敏的字段名（大小写不敏感）
_SECRET_FIELD_HINTS = (
    "api_key",
    "apikey",
    "key",
    "secret",
    "password",
    "passwd",
    "pwd",
    "token",
    "authorization",
    "credential",
    "bearer",
)

# 掩码：只露前 4 位与后 2 位
_MASK = "***"


def mask_value(value: str) -> str:
    """把一个可能含密钥的值变成掩码。"""
    if not value:
        return ""
    if len(value) <= 6:
        return _MASK
    return f"{value[:4]}{_MASK}{value[-2:]}"


def redact(fields: dict[str, Any]) -> dict[str, Any]:
    """把字段里的密钥类值全部换成掩码（其余原样保留）。"""
    out: dict[str, Any] = {}
    for key, value in fields.items():
        if isinstance(value, dict):
            out[key] = redact(value)
            continue
        name = str(key).lower()
        if any(hint in name for hint in _SECRET_FIELD_HINTS) and value not in (None, "", [], {}):
            out[key] = mask_value(str(value))
            continue
        if isinstance(value, str) and _looks_like_secret(value):
            out[key] = mask_value(value)
            continue
        out[key] = value
    return out


# 明文密钥的常见形态（体检用）
SECRET_PATTERNS: tuple[tuple[str, str], ...] = (
    ("openai风格密钥", r"\bsk-[A-Za-z0-9_\-]{16,}"),
    ("平台签发的令牌", r"\bapt_[0-9a-f]{4,}_[A-Za-z0-9_\-]{16,}"),
    ("Bearer 头", r"\bBearer\s+[A-Za-z0-9._\-]{16,}"),
    ("api_key 字段", r"(?i)\bapi[_-]?key\b\s*[:=]\s*[\"']?[A-Za-z0-9_\-]{12,}"),
    ("password 字段", r"(?i)\bpass(word|wd)?\b\s*[:=]\s*[\"']?[^\s\"']{6,}"),
    ("secret 字段", r"(?i)\bsecret\b\s*[:=]\s*[\"']?[A-Za-z0-9_\-]{12,}"),
)


def _looks_like_secret(value: str) -> bool:
    """一个字符串本身就像密钥（且不像普通词）。"""
    if len(value) < 16 or " " in value:
        return False
    for _name, pattern in SECRET_PATTERNS:
        if re.search(pattern, value):
            return True
    return False


def scan_text(text: str) -> list[dict[str, Any]]:
    """扫一段文本，返回命中的敏感片段（只给掩码与类型）。"""
    hits: list[dict[str, Any]] = []
    for name, pattern in SECRET_PATTERNS:
        for match in re.finditer(pattern, text):
            raw = match.group(0)
            hits.append(
                {
                    "kind": name,
                    "masked": mask_value(raw),
                    "length": len(raw),
                    "offset": match.start(),
                }
            )
    return hits


# --------------------------------------------------------------------------
# 审计流水
# --------------------------------------------------------------------------


def audit_path(tenant_id: str | None = None) -> Path:
    """某个租户的审计流水文件（落在它自己的目录里）。"""
    from .tenancy import tenant_home

    return tenant_home(tenant_id) / "trace" / AUDIT_FILE


def record(event: str, *, tenant_id: str | None = None, **fields: Any) -> dict[str, Any]:
    """写一条审计流水。

    返回写进去的那条记录（写失败也返回，只是没有落盘标记）。
    写审计失败**不抛错**——审计是事后能查的东西，不该让业务失败。
    """
    entry = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "event": str(event),
        **redact(fields),
    }
    try:
        path = audit_path(tenant_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK:
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
        entry["persisted"] = True
    except OSError:
        entry["persisted"] = False
    return entry


def read(
    tenant_id: str | None = None,
    *,
    limit: int = 200,
    event: str = "",
    since: str = "",
) -> list[dict[str, Any]]:
    """读审计流水（最近的在前）。"""
    path = audit_path(tenant_id)
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if not isinstance(item, dict):
                continue
            if event and item.get("event") != event:
                continue
            if since and str(item.get("ts", "")) < since:
                continue
            out.append(item)
    except OSError:
        return []
    if limit > 0:
        out = out[-limit:]
    return list(reversed(out))


def export(tenant_id: str | None = None, *, fmt: str = "jsonl") -> str:
    """导出审计流水（`jsonl` 或 `csv`），供外部归档。"""
    items = read(tenant_id, limit=0)
    if fmt == "csv":
        import csv
        import io

        buffer = io.StringIO()
        columns: list[str] = []
        for item in items:
            for key in item:
                if key not in columns:
                    columns.append(key)
        writer = csv.DictWriter(buffer, fieldnames=columns or ["ts", "event"])
        writer.writeheader()
        for item in items:
            writer.writerow({k: item.get(k, "") for k in columns})
        return buffer.getvalue()
    return "".join(
        json.dumps(item, ensure_ascii=False, default=str) + "\n" for item in items
    )


def summary(tenant_id: str | None = None) -> dict[str, Any]:
    """审计概览：各类事件各多少条、最近一次发生时间。"""
    items = read(tenant_id, limit=0)
    counts: dict[str, int] = {}
    latest: dict[str, str] = {}
    for item in items:
        key = str(item.get("event", ""))
        counts[key] = counts.get(key, 0) + 1
        ts = str(item.get("ts", ""))
        if ts > latest.get(key, ""):
            latest[key] = ts
    return {
        "total": len(items),
        "events": counts,
        "latest": latest,
    }


# --------------------------------------------------------------------------
# 脱敏体检
# --------------------------------------------------------------------------


def _scan_targets(tenant_id: str | None = None) -> list[Path]:
    """要体检的文件：租户目录里的日志与 trace（文本文件）。"""
    from .tenancy import tenant_home

    home = tenant_home(tenant_id)
    targets: list[Path] = []
    for sub in ("trace", "state", "digest"):
        folder = home / sub
        if not folder.exists():
            continue
        for path in folder.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix.lower() in (".db", ".sqlite", ".sqlite3", ".png", ".gz"):
                continue
            targets.append(path)
    return targets


def scan(tenant_id: str | None = None) -> dict[str, Any]:
    """体检：租户目录里有没有明文密钥漏进日志与 trace。

    只报告（文件、位置、类型、掩码），不删改——自动删可能把唯一的证据删了。
    """
    findings: list[dict[str, Any]] = []
    scanned = 0
    for path in _scan_targets(tenant_id):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        scanned += 1
        for number, line in enumerate(text.splitlines(), start=1):
            for hit in scan_text(line):
                findings.append(
                    {
                        "file": str(path),
                        "line": number,
                        "kind": hit["kind"],
                        "masked": hit["masked"],
                    }
                )
    return {
        "scanned_files": scanned,
        "findings": findings,
        "clean": not findings,
    }
