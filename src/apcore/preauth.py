"""预授权台账：主人事先给的授权，结构化登记、可查可撤。

为什么要单独一层：**身份 ≠ 授权**。

"是谁在说话"只说明**谁**，不说明**准不准做**。主人可以事先划一块授权：
"这类事你可以自己去做，做到 X 为止"。这块授权必须**记下来**，否则事后没人说得清
"当时到底准没准"——事后追认与当时授权是两回事。

这一层是**领域无关**的：它只认四个通用字段，缺一项就不算授权（不给"默认授权"留后门）：

| 字段 | 是什么 | 例子 |
|---|---|---|
| **范围**（scope） | 这次授权管哪些动作 | 动作名是不透明字符串，由各领域自己定义；核心不认识这些名字 |
| **期限**（expires_at） | 到什么时候为止 | 到期即失效，**不自动续期** |
| **预算**（max_calls / max_cost_cny） | 最多做几次、最多花多少 | 至少要填一项 |
| **来源**（source） | 这份授权从哪来 | 主人原话、工单号、合同条款 |

**登记 ≠ 放行**：登记只是把授权记下来；真正放行的是**每次动作都校验**——
超范围、过期、超预算一律**本地就拒**（请求一个字节都不发出去），并如实呈报。
这一点与"决定只消费一次"、"失败不重试"是同一种纪律：靠代码执行，不靠提示词叮嘱。

台账落租户自己的 `state/preauth.json`：跨进程、跨重启都在；撤销立刻生效。
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

STATE_FILE = "preauth.json"

_LOCK = threading.RLock()


class PreAuthError(ValueError):
    """预授权登记不合规（缺范围/期限/预算/来源）。"""


# --------------------------------------------------------------------------


@dataclass
class PreAuth:
    """一条预授权（记下来的授权，不是结论）。"""

    id: str
    scope: list[str] = field(default_factory=list)
    expires_at: str = ""
    max_calls: int = 0
    max_cost_cny: float = 0.0
    source: str = ""
    granted_by: str = ""
    note: str = ""
    created_at: str = ""
    revoked: bool = False
    revoked_at: str = ""
    revoked_reason: str = ""
    calls_used: int = 0
    cost_used_cny: float = 0.0

    # -- 派生状态 ---------------------------------------------------------

    @property
    def expired(self) -> bool:
        """到期了没有。"""
        deadline = _parse_deadline(self.expires_at)
        if deadline is None:
            return True  # 期限读不出来 = 不认（宁可严）
        return datetime.now() > deadline

    @property
    def active(self) -> bool:
        """现在还有效吗（没被撤、没过期）。"""
        return not self.revoked and not self.expired

    @property
    def calls_left(self) -> int:
        """还能做几次（不限 = -1）。"""
        if self.max_calls <= 0:
            return -1
        return max(0, self.max_calls - self.calls_used)

    @property
    def cost_left_cny(self) -> float:
        """还能花多少（不限 = -1）。"""
        if self.max_cost_cny <= 0:
            return -1.0
        return max(0.0, round(self.max_cost_cny - self.cost_used_cny, 6))

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "scope": list(self.scope),
            "expires_at": self.expires_at,
            "max_calls": self.max_calls,
            "max_cost_cny": self.max_cost_cny,
            "source": self.source,
            "granted_by": self.granted_by,
            "note": self.note,
            "created_at": self.created_at,
            "revoked": self.revoked,
            "revoked_at": self.revoked_at,
            "revoked_reason": self.revoked_reason,
            "calls_used": self.calls_used,
            "cost_used_cny": self.cost_used_cny,
            "active": self.active,
            "expired": self.expired,
            "calls_left": self.calls_left,
            "cost_left_cny": self.cost_left_cny,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "PreAuth":
        allowed = {
            "id",
            "scope",
            "expires_at",
            "max_calls",
            "max_cost_cny",
            "source",
            "granted_by",
            "note",
            "created_at",
            "revoked",
            "revoked_at",
            "revoked_reason",
            "calls_used",
            "cost_used_cny",
        }
        data = {k: v for k, v in (raw or {}).items() if k in allowed}
        item = cls(**data)
        if isinstance(item.scope, str):
            item.scope = [item.scope]
        item.scope = [str(s) for s in item.scope]
        item.max_calls = int(item.max_calls or 0)
        item.max_cost_cny = float(item.max_cost_cny or 0.0)
        item.calls_used = int(item.calls_used or 0)
        item.cost_used_cny = float(item.cost_used_cny or 0.0)
        return item


@dataclass
class Decision:
    """一次校验的结果。"""

    allowed: bool
    reason: str = ""
    preauth_id: str = ""
    action: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "preauth_id": self.preauth_id,
            "action": self.action,
        }


def _parse_deadline(text: str) -> datetime | None:
    """读期限。支持 `YYYY-MM-DD` 与完整 ISO 时间。"""
    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        if len(raw) == 10:
            return datetime.strptime(raw, "%Y-%m-%d").replace(
                hour=23, minute=59, second=59
            )
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def scope_matches(pattern: str, action: str) -> bool:
    """范围匹配。

    - `*` 管全部；
    - 形如 `x.*` 的，管 `x.` 开头的（`x` 是各领域自己的动作前缀）；
    - 其它按**全等**（不做前缀猜测，避免"看起来像"就放行）。
    """
    p = str(pattern or "").strip()
    a = str(action or "").strip()
    if not p or not a:
        return False
    if p == "*":
        return True
    if p.endswith(".*"):
        return a.startswith(p[:-1])
    return p == a


# --------------------------------------------------------------------------


def ledger_path(tenant_id: str | None = None) -> Path:
    """台账位置（租户自己的目录里）。"""
    from .tenancy import tenant_home

    path = tenant_home(tenant_id) / "state" / STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"version": 1, "entries": []}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "entries": []}
    if not isinstance(raw, dict):
        return {"version": 1, "entries": []}
    raw.setdefault("version", 1)
    raw.setdefault("entries", [])
    return raw


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------------------------


def register(
    *,
    scope: list[str] | str,
    expires_at: str,
    source: str,
    max_calls: int = 0,
    max_cost_cny: float = 0.0,
    granted_by: str = "",
    note: str = "",
    tenant_id: str | None = None,
) -> PreAuth:
    """登记一条预授权。

    **四项缺一不可**：范围、期限、预算、来源。缺任何一项都拒——
    少记一项，事后就少一样能对账的东西。

    预算至少要有一项上限（次数或金额）：不限预算的授权等于没有预算，
    不给这种授权留口子。
    """
    items = [scope] if isinstance(scope, str) else list(scope or [])
    items = [str(s).strip() for s in items if str(s).strip()]
    if not items:
        raise PreAuthError("缺范围：这次授权管哪些动作，得写清楚")
    if not str(expires_at or "").strip():
        raise PreAuthError("缺期限：授权到什么时候为止，得写清楚")
    if _parse_deadline(expires_at) is None:
        raise PreAuthError(f"期限看不懂：{expires_at}（用 YYYY-MM-DD 或完整时间）")
    if not str(source or "").strip():
        raise PreAuthError("缺来源：这份授权从哪来，得写清楚")
    try:
        calls = int(max_calls or 0)
    except (TypeError, ValueError):
        calls = 0
    try:
        cost = float(max_cost_cny or 0.0)
    except (TypeError, ValueError):
        cost = 0.0
    if calls <= 0 and cost <= 0:
        raise PreAuthError("缺预算：最多做几次、最多花多少，至少填一项")

    path = ledger_path(tenant_id)
    with _LOCK:
        data = _read(path)
        entries = data.setdefault("entries", [])
        used = {
            str(e.get("id", ""))
            for e in entries
            if isinstance(e, dict) and str(e.get("id", "")).startswith("PA-")
        }
        index = 1
        while f"PA-{index:02d}" in used:
            index += 1
        item = PreAuth(
            id=f"PA-{index:02d}",
            scope=items,
            expires_at=str(expires_at).strip(),
            max_calls=max(0, calls),
            max_cost_cny=max(0.0, cost),
            source=str(source).strip(),
            granted_by=str(granted_by or "").strip(),
            note=str(note or "").strip(),
            created_at=datetime.now().isoformat(timespec="seconds"),
        )
        entries.append(item.as_dict())
        _write(path, data)
        return item


def list_preauths(
    *, include_revoked: bool = False, tenant_id: str | None = None
) -> list[PreAuth]:
    """全部预授权（默认只给还有效的）。"""
    path = ledger_path(tenant_id)
    with _LOCK:
        data = _read(path)
    items = [
        PreAuth.from_dict(e)
        for e in data.get("entries", [])
        if isinstance(e, dict)
    ]
    if not include_revoked:
        items = [i for i in items if i.active]
    items.sort(key=lambda i: i.id)
    return items


def get(preauth_id: str, *, tenant_id: str | None = None) -> PreAuth | None:
    """找一条预授权（没有就是没有）。"""
    target = str(preauth_id or "").strip()
    for item in list_preauths(include_revoked=True, tenant_id=tenant_id):
        if item.id == target:
            return item
    return None


def revoke(
    preauth_id: str, *, reason: str = "", tenant_id: str | None = None
) -> PreAuth:
    """撤销一条预授权。撤销立刻生效。"""
    path = ledger_path(tenant_id)
    with _LOCK:
        data = _read(path)
        entries = data.setdefault("entries", [])
        for index, raw in enumerate(entries):
            if not isinstance(raw, dict):
                continue
            if str(raw.get("id", "")) != str(preauth_id or "").strip():
                continue
            item = PreAuth.from_dict(raw)
            item.revoked = True
            item.revoked_at = datetime.now().isoformat(timespec="seconds")
            item.revoked_reason = str(reason or "")
            entries[index] = item.as_dict()
            _write(path, data)
            return item
    raise PreAuthError(f"没有这条预授权：{preauth_id}")


def check(
    action: str,
    *,
    preauth_id: str = "",
    cost_cny: float = 0.0,
    tenant_id: str | None = None,
) -> Decision:
    """校验一个动作在不在授权范围内。

    - 给了 `preauth_id` → 就验这一条（超范围/过期/超预算都拒）；
    - 没给 → 找有没有**任一条**有效的授权覆盖这个动作。

    拒绝的理由要说人话：主人要能一眼看出"哪一项不满足"。
    """
    act = str(action or "").strip()
    if not act:
        return Decision(False, "没有动作名可校验", action=act)

    if preauth_id:
        item = get(preauth_id, tenant_id=tenant_id)
        if item is None:
            return Decision(False, f"没有这条预授权：{preauth_id}", action=act)
        if item.revoked:
            return Decision(
                False,
                f"预授权 {item.id} 已被撤销"
                + (f"（{item.revoked_reason}）" if item.revoked_reason else ""),
                preauth_id=item.id,
                action=act,
            )
        if item.expired:
            return Decision(
                False,
                f"预授权 {item.id} 已于 {item.expires_at} 过期",
                preauth_id=item.id,
                action=act,
            )
        if not any(scope_matches(p, act) for p in item.scope):
            return Decision(
                False,
                f"这个动作不在预授权 {item.id} 的范围内"
                f"（授权范围：{'、'.join(item.scope)}）",
                preauth_id=item.id,
                action=act,
            )
        if item.max_calls > 0 and item.calls_used >= item.max_calls:
            return Decision(
                False,
                f"预授权 {item.id} 的次数用完了（最多 {item.max_calls} 次，已用 "
                f"{item.calls_used} 次）",
                preauth_id=item.id,
                action=act,
            )
        if item.max_cost_cny > 0:
            spent = item.cost_used_cny + max(0.0, float(cost_cny or 0.0))
            if spent > item.max_cost_cny:
                return Decision(
                    False,
                    f"预授权 {item.id} 的预算不够了（最多 {item.max_cost_cny} 元，"
                    f"已用 {item.cost_used_cny} 元，这次还要 {cost_cny} 元）",
                    preauth_id=item.id,
                    action=act,
                )
        return Decision(True, "在授权范围内", preauth_id=item.id, action=act)

    for item in list_preauths(tenant_id=tenant_id):
        if not any(scope_matches(p, act) for p in item.scope):
            continue
        decision = check(act, preauth_id=item.id, cost_cny=cost_cny, tenant_id=tenant_id)
        if decision.allowed:
            return decision
    return Decision(False, "没有覆盖这个动作的有效预授权", action=act)


def record_use(
    preauth_id: str,
    *,
    cost_cny: float = 0.0,
    calls: int = 1,
    tenant_id: str | None = None,
) -> PreAuth | None:
    """记一次"授权被用掉了"（次数与花费）。"""
    path = ledger_path(tenant_id)
    with _LOCK:
        data = _read(path)
        entries = data.setdefault("entries", [])
        for index, raw in enumerate(entries):
            if not isinstance(raw, dict):
                continue
            if str(raw.get("id", "")) != str(preauth_id or "").strip():
                continue
            item = PreAuth.from_dict(raw)
            item.calls_used += max(0, int(calls or 0))
            item.cost_used_cny = round(
                item.cost_used_cny + max(0.0, float(cost_cny or 0.0)), 6
            )
            entries[index] = item.as_dict()
            _write(path, data)
            return item
    return None
