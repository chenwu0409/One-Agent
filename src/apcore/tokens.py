"""访问令牌的签发、吊销与轮换。

为什么要有这一层：租户要能通，今天只有一条路——有人手工把密钥写进环境变量，
配置文件里只写变量名。没有签发动作（谁给谁发）、没有吊销动作（人走了怎么断）、
没有有效期（泄露了只能手工换）。

这一层补上生产形态的令牌：

1. **只存哈希**：落盘只有 sha256 哈希，明文只在签发那一次返回一次，之后查不到。
   与凭证管理同一口径（回显只给掩码），但这里更进一步——连掩码之外的原文都不留。
2. **吊销即时生效**：吊销后下一次调用就失败，不等进程重启。
3. **有期限**：每个令牌可设有效期，到期自动失效。
4. **不跨租户**：令牌只对签发它的那个租户有效；台账落在租户自己的目录里。
5. **留痕**：签发、吊销都写审计流水（谁、何时、对哪把令牌）。

与静态令牌的关系：租户配置里用环境变量登记的令牌（`env: NAME`）继续有效——
那是部署期手工配置的"长期钥匙"，不该被这次改动打断；这里签发的是平台自己
管理的"可轮换钥匙"。两者都走 `tenancy.authenticate()`，静态令牌先匹配。

令牌格式：`apt_<令牌号>_<随机串>`。令牌号不是秘密（只用来定位），随机串才是。
比对一律用 `hmac.compare_digest`。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# 令牌前缀：一眼看出这是平台签发的令牌（不是环境变量里那把静态钥匙）
TOKEN_PREFIX = "apt_"

# 令牌状态
STATUS_ACTIVE = "active"
STATUS_EXPIRED = "expired"
STATUS_REVOKED = "revoked"

# 默认有效期（天）。0 = 永不过期，由签发方显式要求。
DEFAULT_TTL_DAYS = 30

# 最后一次使用时间最多每 5 分钟回写一次（避免每个请求都写盘）
_LAST_USED_THROTTLE_SEC = 300

_LOCK = threading.Lock()
# 令牌台账缓存：路径 → (mtime, size, 记录列表)
_CACHE: dict[str, tuple[float, int, list[dict[str, Any]]]] = {}


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now()


def _stamp(moment: datetime | None = None) -> str:
    return (moment or _now()).isoformat(timespec="seconds")


def hash_secret(secret: str) -> str:
    """令牌明文的哈希（落盘只存这个）。"""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def new_secret() -> str:
    """一段不可预测的随机串。"""
    return secrets.token_urlsafe(32)


def mask_token(plaintext: str) -> str:
    """给界面看的掩码：只露前缀和头几位。"""
    if not plaintext:
        return ""
    if len(plaintext) <= 12:
        return TOKEN_PREFIX + "****"
    return plaintext[: len(TOKEN_PREFIX) + 6] + "****"


def _parse(plaintext: str) -> tuple[str, str]:
    """拆出令牌号与随机串。"""
    body = plaintext.strip()
    if body.startswith(TOKEN_PREFIX):
        body = body[len(TOKEN_PREFIX) :]
    token_id, _, secret = body.partition("_")
    return token_id, secret


# --------------------------------------------------------------------------
# 台账读写
# --------------------------------------------------------------------------


def ledger_path(tenant_id: str) -> Path:
    """某个租户的令牌台账文件（在租户自己的目录里）。"""
    from .tenancy import tenant_home

    return tenant_home(tenant_id) / "tokens.json"


def _read_ledger(path: Path) -> list[dict[str, Any]]:
    """读台账（带 mtime 缓存，避免每个请求都读盘）。"""
    key = str(path)
    try:
        stat = path.stat()
    except FileNotFoundError:
        _CACHE.pop(key, None)
        return []
    cached = _CACHE.get(key)
    if cached and cached[0] == stat.st_mtime and cached[1] == stat.st_size:
        return [dict(r) for r in cached[2]]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # 台账坏了不能把服务打挂：当空台账处理（令牌验不过，等于全被拒）
        return []
    records = [dict(r) for r in (data.get("tokens") or []) if isinstance(r, dict)]
    _CACHE[key] = (stat.st_mtime, stat.st_size, [dict(r) for r in records])
    return records


def _write_ledger(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "tokens": records}
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    _CACHE.pop(str(path), None)


def list_tokens(tenant_id: str) -> list[dict[str, Any]]:
    """某租户名下的全部令牌记录（含已吊销/已过期的）。"""
    return _read_ledger(ledger_path(tenant_id))


# --------------------------------------------------------------------------
# 状态判定
# --------------------------------------------------------------------------


def status_of(record: dict[str, Any], now: datetime | None = None) -> str:
    """令牌当前状态：active / expired / revoked。"""
    if record.get("revoked_at"):
        return STATUS_REVOKED
    expires_at = str(record.get("expires_at") or "")
    if expires_at:
        try:
            deadline = datetime.fromisoformat(expires_at)
        except ValueError:
            return STATUS_ACTIVE
        if (now or _now()) > deadline:
            return STATUS_EXPIRED
    return STATUS_ACTIVE


def is_usable(record: dict[str, Any], now: datetime | None = None) -> bool:
    return status_of(record, now) == STATUS_ACTIVE


# --------------------------------------------------------------------------
# 签发 / 吊销
# --------------------------------------------------------------------------


def issue(
    tenant_id: str,
    *,
    principal: str = "",
    scopes: list[str] | tuple[str, ...] = (),
    label: str = "",
    ttl_days: int | None = DEFAULT_TTL_DAYS,
    expires_at: str = "",
    issued_by: str = "",
) -> tuple[dict[str, Any], str]:
    """签发一把新令牌。返回 (记录, 明文)。

    明文只在这一次返回：落盘只有哈希，之后谁都查不出来，丢了只能重发。
    """
    token_id = secrets.token_hex(6)
    secret = new_secret()
    plaintext = f"{TOKEN_PREFIX}{token_id}_{secret}"

    now = _now()
    deadline = ""
    if expires_at:
        deadline = expires_at
    elif ttl_days:
        deadline = _stamp(now + timedelta(days=int(ttl_days)))

    record = {
        "id": token_id,
        "tenant": tenant_id,
        "principal": principal or "svc",
        "scopes": [str(s) for s in scopes],
        "label": label,
        "created_at": _stamp(now),
        "expires_at": deadline,
        "revoked_at": "",
        "last_used_at": "",
        "issued_by": issued_by,
        "hash": hash_secret(plaintext),
    }

    path = ledger_path(tenant_id)
    with _LOCK:
        records = _read_ledger(path)
        records.append(record)
        _write_ledger(path, records)

    audit(tenant_id, "token.issued", token_id=token_id, principal=record["principal"],
          label=label, scopes=record["scopes"], expires_at=deadline, by=issued_by)
    return dict(record), plaintext


def revoke(tenant_id: str, token_id: str, *, revoked_by: str = "") -> dict[str, Any]:
    """吊销一把令牌（记下吊销时间，不删记录——留痕要能查）。"""
    path = ledger_path(tenant_id)
    with _LOCK:
        records = _read_ledger(path)
        for rec in records:
            if rec.get("id") == token_id:
                if not rec.get("revoked_at"):
                    rec["revoked_at"] = _stamp()
                    _write_ledger(path, records)
                audit(tenant_id, "token.revoked", token_id=token_id,
                      principal=rec.get("principal", ""), by=revoked_by)
                return dict(rec)
    return {}


# --------------------------------------------------------------------------
# 校验
# --------------------------------------------------------------------------


def _all_tenants() -> list[str]:
    from .tenancy import load_tenants

    return list(load_tenants().keys())


def find_by_secret(plaintext: str, tenant_ids: list[str] | None = None) -> tuple[str, dict[str, Any]] | None:
    """拿令牌明文去找记录。找到就返回 (租户, 记录)，找不到返回 None。

    令牌自己决定租户：令牌号只是定位用的，命中后必须逐字比对哈希。
    """
    secret = (plaintext or "").strip()
    if not secret:
        return None
    token_id, tail = _parse(secret)
    if not token_id or not tail:
        return None
    candidate_hash = hash_secret(secret)
    for tenant_id in tenant_ids if tenant_ids is not None else _all_tenants():
        for rec in _read_ledger(ledger_path(tenant_id)):
            if rec.get("id") != token_id:
                continue
            stored = str(rec.get("hash") or "")
            if stored and hmac.compare_digest(stored, candidate_hash):
                return tenant_id, dict(rec)
    return None


def touch(tenant_id: str, token_id: str) -> None:
    """回写"最后一次使用时间"（节流：最多 5 分钟写一次盘）。"""
    path = ledger_path(tenant_id)
    with _LOCK:
        records = _read_ledger(path)
        changed = False
        for rec in records:
            if rec.get("id") != token_id:
                continue
            last = str(rec.get("last_used_at") or "")
            now = _now()
            if last:
                try:
                    if (now - datetime.fromisoformat(last)).total_seconds() < _LAST_USED_THROTTLE_SEC:
                        return
                except ValueError:
                    pass
            rec["last_used_at"] = _stamp(now)
            changed = True
            break
        if changed:
            _write_ledger(path, records)


# --------------------------------------------------------------------------
# 审计留痕
# --------------------------------------------------------------------------


def audit(tenant_id: str, event: str, **fields: Any) -> None:
    """写一条审计流水（落在租户自己的目录里，跨租户互不可见）。"""
    from .tenancy import tenant_home

    try:
        folder = tenant_home(tenant_id) / "trace"
        folder.mkdir(parents=True, exist_ok=True)
        record = {"ts": _stamp(), "event": event, **fields}
        with (folder / "audit.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    except OSError:
        # 审计写失败不能阻断业务动作（与"写记忆失败不阻断"同一口径）
        return


def read_audit(tenant_id: str, limit: int = 200) -> list[dict[str, Any]]:
    """读审计流水（最近的在前）。"""
    from .tenancy import tenant_home

    path = tenant_home(tenant_id) / "trace" / "audit.jsonl"
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        return []
    if limit > 0:
        out = out[-limit:]
    return list(reversed(out))


# --------------------------------------------------------------------------
# 对外视图
# --------------------------------------------------------------------------


def view(record: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """对外视图：只有元信息与掩码，没有明文、没有哈希。"""
    return {
        "id": str(record.get("id", "")),
        "tenant": str(record.get("tenant", "")),
        "principal": str(record.get("principal", "")),
        "scopes": list(record.get("scopes") or []),
        "label": str(record.get("label", "")),
        "created_at": str(record.get("created_at", "")),
        "expires_at": str(record.get("expires_at", "")),
        "revoked_at": str(record.get("revoked_at", "")),
        "last_used_at": str(record.get("last_used_at", "")),
        "status": status_of(record, now),
        "masked": mask_token(f"{TOKEN_PREFIX}{record.get('id', '')}_"),
    }
