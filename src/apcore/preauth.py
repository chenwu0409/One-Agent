"""预授权台账：主人事先给的授权，结构化登记、可查可撤、可原子放行。

为什么要单独一层：**身份 ≠ 授权**。

"是谁在说话"只说明**谁**，不说明**准不准做**。主人可以事先划一块授权：
"这类事你可以自己去做，做到 X 为止"。这块授权必须**记下来**，否则事后没人说得清
"当时到底准没准"——事后追认与当时授权是两回事。

这一层是**领域无关**的：它只认四个通用字段，缺一项就不算授权（不给"默认授权"留后门）：

| 字段 | 是什么 | 例子 |
|---|---|---|
| **范围**（scope） | 这次授权管哪些动作 | 动作名是不透明字符串，由各领域自己定义；核心不认识这些名字 |
| **期限**（expires_at） | 到什么时候为止 | 到期即失效，**不自动续期** |
| **预算**（max_calls / max_cost_cny / max_tokens） | 最多做几次、最多花多少、最多多少 token | 至少要填一项上限 |
| **来源**（source） | 这份授权从哪来 | 主人原话、工单号、合同条款 |

**登记 ≠ 放行**：登记只是把授权记下来；真正放行的是**每次动作都校验**——
超范围、过期、超预算一律**本地就拒**（请求一个字节都不发出去），并如实呈报。
这一点与"决定只消费一次"、"失败不重试"是同一种纪律：靠代码执行，不靠提示词叮嘱。

## 三条硬纪律

**一、额度要"预留 → 结算"，不是"事后记账"。**
上一版是"外部调用成功之后才扣次数"，于是同一个额度能被并发用掉两次。
现在：动作**发出之前**先在台账里**预留**（原子），动作有结果之后**结算**。
预留、结算、撤销走**同一把跨进程锁**，所以

- 同一份"一次额度"，并发请求**只放行一次**；
- 台账写失败 → **不无记录放行**（写不下去就是不放行）。

**二、额度分三种计量，不混着算。**

| 计量 | 是什么 | 字段 |
|---|---|---|
| 调用次数 | 外部动作做了几次 | `max_calls` |
| 金额 | 这次动作**估算**花多少钱（元） | `max_cost_cny` |
| token | 这次动作大概用多少 token | `max_tokens` |

- **费用未知就是未知**，不按零元算（`cost_cny=None`）。
- 只有**金额上限**、而这次动作的费用又**说不准** → **不放行**：
  没有可靠预算依据的金额上限，等于没有上限。
- 只有金额上限但**另有次数上限** → 次数把风险兜住了，放行，但这次动作
  的费用在台账里记成**未知**（`cost_unknown_calls`），汇报时要如实说。

**三、结果未知不返还额度。**
动作发出去了、结果没回来（超时、断线、进程被杀）——这一次**已经用掉了**。
把额度退回去等于允许重发，而"结果未知"的动作可能已经在外面生效了。
所以：本地就拒（没发出去）→ 不占额度；已发出但失败/超时/结果未知/成功 → 占额度。

## 时间

期限统一按**带时区**比较：带时区的 ISO 时间按它自己的时区，没带时区的按**本机时区**，
只给日期的按那一天的最后一秒。时间比较不再出现"有时区 vs 无时区"的异常。
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

STATE_FILE = "preauth.json"
LOCK_SUFFIX = ".lock"

_LOCK = threading.RLock()

# 预留的状态
RESERVED = "reserved"  # 已预留（执行权已取得）
SETTLED = "settled"  # 已结算
RELEASED = "released"  # 已释放（动作根本没发出去）
UNKNOWN = "unknown"  # 结果未知：额度占用，不释放

# 结算时用的结果词
OUTCOME_SUCCEEDED = "succeeded"
OUTCOME_FAILED = "failed"
OUTCOME_TIMEOUT = "timeout"
OUTCOME_UNKNOWN = "unknown"
OUTCOME_REFUSED = "refused"  # 本地就拒，请求没发出去
OUTCOME_CANCELLED = "cancelled"

# 计量口径（各领域自己定义，核心只当字符串看）
METER_EXECUTION = "execution"  # 执行额度：跑一次外部动作
METER_MODEL_COST = "model_cost"  # 模型成本：这次动作的模型花费


class PreAuthError(ValueError):
    """预授权登记不合规，或放行时被拒。"""


# --------------------------------------------------------------------------
# 时间
# --------------------------------------------------------------------------


def local_tz() -> tzinfo:
    """本机时区（期限没带时区时按它解释）。"""
    return datetime.now().astimezone().tzinfo or timedelta(0)  # type: ignore[return-value]


def now() -> datetime:
    """当前时间（带时区）。"""
    return datetime.now(tz=local_tz())


def _parse_deadline(text: str) -> datetime | None:
    """读期限，返回**带时区**的时间。

    - `YYYY-MM-DD` → 那一天的最后一秒（本机时区）；
    - 完整 ISO（带时区）→ 按它自己的时区；
    - 完整 ISO（不带时区）→ 按本机时区。
    """
    raw = str(text or "").strip()
    if not raw:
        return None
    tz = local_tz()
    try:
        if len(raw) == 10:
            day = datetime.strptime(raw, "%Y-%m-%d").replace(
                hour=23, minute=59, second=59, microsecond=0
            )
            return day.replace(tzinfo=tz)
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=tz)
    return parsed


def _stamp() -> str:
    """台账里的时间戳（带时区，ISO）。"""
    return now().isoformat(timespec="seconds")


# --------------------------------------------------------------------------
# 数据
# --------------------------------------------------------------------------


@dataclass
class PreAuth:
    """一条预授权（记下来的授权，不是结论）。"""

    id: str
    scope: list[str] = field(default_factory=list)
    expires_at: str = ""
    max_calls: int = 0
    max_cost_cny: float = 0.0
    max_tokens: int = 0
    source: str = ""
    granted_by: str = ""
    note: str = ""
    created_at: str = ""
    revoked: bool = False
    revoked_at: str = ""
    revoked_reason: str = ""
    calls_used: int = 0
    calls_reserved: int = 0
    cost_used_cny: float = 0.0
    cost_reserved_cny: float = 0.0
    tokens_used: int = 0
    tokens_reserved: int = 0
    # 有几次动作的费用是**未知**的（没有按零元算）
    cost_unknown_calls: int = 0
    reservations: list[dict[str, Any]] = field(default_factory=list)

    # -- 派生状态 ---------------------------------------------------------

    @property
    def expired(self) -> bool:
        """到期了没有（到期那一刻就算到期）。"""
        deadline = _parse_deadline(self.expires_at)
        if deadline is None:
            return True  # 期限读不出来 = 不认（宁可严）
        return now() >= deadline

    @property
    def active(self) -> bool:
        """现在还有效吗（没被撤、没过期）。"""
        return not self.revoked and not self.expired

    @property
    def calls_left(self) -> int:
        """还能做几次（不限 = -1；已预留的也算占着）。"""
        if self.max_calls <= 0:
            return -1
        return max(0, self.max_calls - self.calls_used - self.calls_reserved)

    @property
    def cost_left_cny(self) -> float:
        """还能花多少（不限 = -1；已预留的也算占着）。"""
        if self.max_cost_cny <= 0:
            return -1.0
        return max(
            0.0,
            round(
                self.max_cost_cny
                - self.cost_used_cny
                - self.cost_reserved_cny,
                6,
            ),
        )

    @property
    def tokens_left(self) -> int:
        """还能用多少 token（不限 = -1）。"""
        if self.max_tokens <= 0:
            return -1
        return max(0, self.max_tokens - self.tokens_used - self.tokens_reserved)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "scope": list(self.scope),
            "expires_at": self.expires_at,
            "max_calls": self.max_calls,
            "max_cost_cny": self.max_cost_cny,
            "max_tokens": self.max_tokens,
            "source": self.source,
            "granted_by": self.granted_by,
            "note": self.note,
            "created_at": self.created_at,
            "revoked": self.revoked,
            "revoked_at": self.revoked_at,
            "revoked_reason": self.revoked_reason,
            "calls_used": self.calls_used,
            "calls_reserved": self.calls_reserved,
            "cost_used_cny": self.cost_used_cny,
            "cost_reserved_cny": self.cost_reserved_cny,
            "tokens_used": self.tokens_used,
            "tokens_reserved": self.tokens_reserved,
            "cost_unknown_calls": self.cost_unknown_calls,
            "calls_left": self.calls_left,
            "cost_left_cny": self.cost_left_cny,
            "tokens_left": self.tokens_left,
            "active": self.active,
            "expired": self.expired,
            "reservations": [dict(r) for r in self.reservations],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "PreAuth":
        allowed = {
            "id",
            "scope",
            "expires_at",
            "max_calls",
            "max_cost_cny",
            "max_tokens",
            "source",
            "granted_by",
            "note",
            "created_at",
            "revoked",
            "revoked_at",
            "revoked_reason",
            "calls_used",
            "calls_reserved",
            "cost_used_cny",
            "cost_reserved_cny",
            "tokens_used",
            "tokens_reserved",
            "cost_unknown_calls",
            "reservations",
        }
        data = {k: v for k, v in (raw or {}).items() if k in allowed}
        item = cls(**data)
        if isinstance(item.scope, str):
            item.scope = [item.scope]
        item.scope = [str(s) for s in item.scope]
        item.max_calls = int(item.max_calls or 0)
        item.max_cost_cny = float(item.max_cost_cny or 0.0)
        item.max_tokens = int(item.max_tokens or 0)
        item.calls_used = int(item.calls_used or 0)
        item.calls_reserved = int(item.calls_reserved or 0)
        item.cost_used_cny = float(item.cost_used_cny or 0.0)
        item.cost_reserved_cny = float(item.cost_reserved_cny or 0.0)
        item.tokens_used = int(item.tokens_used or 0)
        item.tokens_reserved = int(item.tokens_reserved or 0)
        item.cost_unknown_calls = int(item.cost_unknown_calls or 0)
        item.reservations = [dict(r) for r in (item.reservations or [])]
        return item


@dataclass
class Decision:
    """一次校验的结果。"""

    allowed: bool
    reason: str = ""
    preauth_id: str = ""
    action: str = ""
    # 这次动作的花费：None = **未知**（不按零算）
    cost_cny: float | None = None
    cost_known: bool = True
    meter: str = ""
    # 放行时拿到的预留号（只有 reserve 会给）
    reservation_id: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "preauth_id": self.preauth_id,
            "action": self.action,
            "cost_cny": self.cost_cny,
            "cost_known": self.cost_known,
            "meter": self.meter,
            "reservation_id": self.reservation_id,
        }


@dataclass
class Reservation:
    """一次预留：执行权已取得的凭据。"""

    id: str
    preauth_id: str
    action: str
    meter: str = ""
    calls: int = 1
    cost_cny: float | None = None
    tokens: int | None = None
    state: str = RESERVED
    created_at: str = ""
    settled_at: str = ""
    outcome: str = ""
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "preauth_id": self.preauth_id,
            "action": self.action,
            "meter": self.meter,
            "calls": self.calls,
            "cost_cny": self.cost_cny,
            "tokens": self.tokens,
            "state": self.state,
            "created_at": self.created_at,
            "settled_at": self.settled_at,
            "outcome": self.outcome,
            "note": self.note,
        }


# --------------------------------------------------------------------------
# 范围匹配
# --------------------------------------------------------------------------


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
# 台账落盘（跨进程）
# --------------------------------------------------------------------------


def ledger_path(tenant_id: str | None = None) -> Path:
    """台账位置（租户自己的目录里）。"""
    from .tenancy import tenant_home

    path = tenant_home(tenant_id) / "state" / STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


class _FileLock:
    """跨进程的文件锁。

    Windows 用 `msvcrt.locking`，POSIX 用 `fcntl.flock`。
    进程死了锁自动释放（不会像"建一个 .lock 文件"那样留下死锁）。
    """

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._fd: int | None = None

    def __enter__(self) -> "_FileLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fd = os.open(str(self.path), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if os.fstat(self._fd).st_size == 0:
                os.write(self._fd, b"\0")
            os.lseek(self._fd, 0, os.SEEK_SET)
            deadline = time.monotonic() + 30.0
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt

                        msvcrt.locking(self._fd, msvcrt.LK_NBLCK, 1)
                    else:  # pragma: no cover - 本机是 Windows
                        import fcntl

                        fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(0.02)
        except BaseException:
            self._close()
            raise
        return self

    def __exit__(self, *exc: Any) -> None:
        self._close()

    def _close(self) -> None:
        if self._fd is None:
            return
        try:
            os.lseek(self._fd, 0, os.SEEK_SET)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
            else:  # pragma: no cover - 本机是 Windows
                import fcntl

                fcntl.flock(self._fd, fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"version": 2, "entries": []}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 2, "entries": []}
    if not isinstance(raw, dict):
        return {"version": 2, "entries": []}
    raw.setdefault("version", 2)
    raw.setdefault("entries", [])
    return raw


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _lock_path(path: Path) -> Path:
    return path.with_name(path.name + LOCK_SUFFIX)


# --------------------------------------------------------------------------
# 登记 / 查询 / 撤销
# --------------------------------------------------------------------------


def register(
    *,
    scope: list[str] | str,
    expires_at: str,
    source: str,
    max_calls: int = 0,
    max_cost_cny: float = 0.0,
    max_tokens: int = 0,
    granted_by: str = "",
    note: str = "",
    tenant_id: str | None = None,
) -> PreAuth:
    """登记一条预授权。

    **四项缺一不可**：范围、期限、预算、来源。缺任何一项都拒——
    少记一项，事后就少一样能对账的东西。

    预算至少要有一项上限（次数 / 金额 / token）：不限预算的授权等于没有预算，
    不给这种授权留口子。
    """
    items = [scope] if isinstance(scope, str) else list(scope or [])
    items = [str(s).strip() for s in items if str(s).strip()]
    if not items:
        raise PreAuthError("缺范围：这次授权管哪些动作，得写清楚")
    if not str(expires_at or "").strip():
        raise PreAuthError("缺期限：授权到什么时候为止，得写清楚")
    if _parse_deadline(expires_at) is None:
        raise PreAuthError(f"期限看不懂：{expires_at}（用 YYYY-MM-DD 或带时区的完整时间）")
    if not str(source or "").strip():
        raise PreAuthError("缺来源：这份授权从哪来，得写清楚")
    calls = _as_int(max_calls, "次数")
    cost = _as_float(max_cost_cny, "金额")
    tokens = _as_int(max_tokens, "token")
    if calls <= 0 and cost <= 0 and tokens <= 0:
        raise PreAuthError("缺预算：最多做几次、最多花多少、最多多少 token，至少填一项")

    path = ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(path)):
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
            max_tokens=max(0, tokens),
            source=str(source).strip(),
            granted_by=str(granted_by or "").strip(),
            note=str(note or "").strip(),
            created_at=_stamp(),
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
    """撤销一条预授权。撤销立刻生效（对**新**动作）。

    规则说清楚：**执行权已经取得的动作不受撤销影响**——
    撤销拦的是"还没动手的"，已经动手的不会被自动回滚，也不假装回滚。
    谁先拿到锁谁先生效：撤销先落盘 → 之后的动作被拒；
    预留先落盘 → 那一次动作的执行权已经在它手里，撤销如实说明"拦不住它"。
    """
    path = ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(path)):
        data = _read(path)
        entries = data.setdefault("entries", [])
        for index, raw in enumerate(entries):
            if not isinstance(raw, dict):
                continue
            if str(raw.get("id", "")) != str(preauth_id or "").strip():
                continue
            item = PreAuth.from_dict(raw)
            item.revoked = True
            item.revoked_at = _stamp()
            item.revoked_reason = str(reason or "")
            entries[index] = item.as_dict()
            _write(path, data)
            return item
    raise PreAuthError(f"没有这条预授权：{preauth_id}")


def extend(
    preauth_id: str,
    expires_at: str,
    *,
    reason: str = "",
    granted_by: str = "",
    tenant_id: str | None = None,
) -> PreAuth:
    """给一条预授权**延期**（只延后，不提前，也不改范围与预算）。

    为什么要有这条路：授权到期后想继续用，正经做法是**改期**，
    而不是手改台账文件——手改就绕过了"谁给的、什么时候给的、为什么给"的留痕，
    也绕过了并发写保护。这里保留用量与额度（已经用掉的次数与 token 不清零），
    只把期限往后挪，并把理由与授权人写进备注。

    规则：
    - **只准往后**。新期限早于旧期限就拒（那是缩短，不是延期）。
    - **已撤销的不给延**（撤销的意思就是这件事到此为止）。
    - 期限看不懂就拒（不猜）。
    """
    target = str(preauth_id or "").strip()
    if not target:
        raise PreAuthError("没说要延哪一条预授权")
    new_deadline = _parse_deadline(expires_at)
    if new_deadline is None:
        raise PreAuthError(f"期限看不懂：{expires_at}（用 YYYY-MM-DD 或带时区的完整时间）")
    path = ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(path)):
        data = _read(path)
        entries = data.setdefault("entries", [])
        for index, raw in enumerate(entries):
            if not isinstance(raw, dict):
                continue
            if str(raw.get("id", "")) != target:
                continue
            item = PreAuth.from_dict(raw)
            if item.revoked:
                raise PreAuthError(f"这条预授权已撤销，不再延期：{target}")
            old_deadline = _parse_deadline(item.expires_at)
            if old_deadline is not None and new_deadline <= old_deadline:
                raise PreAuthError(
                    f"新期限不晚于旧期限（{item.expires_at}）：这是缩短，不是延期")
            item.expires_at = str(expires_at).strip()
            mark = "延期理由：" + str(reason or "").strip()
            if granted_by:
                mark += "（授权人：" + str(granted_by).strip() + "）"
            item.note = (item.note + "；" + mark) if item.note else mark
            entries[index] = item.as_dict()
            _write(path, data)
            return item
    raise PreAuthError(f"没有这条预授权：{target}")


# --------------------------------------------------------------------------
# 校验与预留
# --------------------------------------------------------------------------


def _as_int(value: Any, label: str) -> int:
    try:
        if isinstance(value, bool):
            raise ValueError
        return int(value)
    except (TypeError, ValueError):
        raise PreAuthError(f"预算的{label}写得看不懂：{value!r}") from None


def _as_float(value: Any, label: str) -> float:
    try:
        if isinstance(value, bool):
            raise ValueError
        number = float(value)
    except (TypeError, ValueError):
        raise PreAuthError(f"预算的{label}写得看不懂：{value!r}") from None
    if number != number or number in (float("inf"), float("-inf")):
        raise PreAuthError(f"预算的{label}不是一个有限的数：{value!r}")
    return number


def _evaluate(
    item: PreAuth,
    action: str,
    *,
    cost_cny: float | None,
    tokens: int | None,
    calls: int,
) -> Decision:
    """在**一份快照**上判断这个动作能不能放行（不落盘）。"""
    if item.revoked:
        return Decision(
            False,
            f"预授权 {item.id} 已被撤销"
            + (f"（{item.revoked_reason}）" if item.revoked_reason else ""),
            preauth_id=item.id,
            action=action,
            cost_cny=cost_cny,
            cost_known=cost_cny is not None,
        )
    if item.expired:
        return Decision(
            False,
            f"预授权 {item.id} 已于 {item.expires_at} 过期",
            preauth_id=item.id,
            action=action,
            cost_cny=cost_cny,
            cost_known=cost_cny is not None,
        )
    if not any(scope_matches(p, action) for p in item.scope):
        return Decision(
            False,
            f"这个动作不在预授权 {item.id} 的范围内"
            f"（授权范围：{'、'.join(item.scope)}）",
            preauth_id=item.id,
            action=action,
            cost_cny=cost_cny,
            cost_known=cost_cny is not None,
        )
    if item.max_calls > 0 and item.calls_used + item.calls_reserved + calls > item.max_calls:
        return Decision(
            False,
            f"预授权 {item.id} 的次数不够了（最多 {item.max_calls} 次，"
            f"已用 {item.calls_used} 次，已预留 {item.calls_reserved} 次，"
            f"这次还要 {calls} 次）",
            preauth_id=item.id,
            action=action,
            cost_cny=cost_cny,
            cost_known=cost_cny is not None,
        )
    if item.max_cost_cny > 0:
        if cost_cny is None:
            # 费用未知：不是零元。
            # 只有次数上限能兜住的时候才放行（次数把风险限住了），
            # 只有金额上限的时候——没有可靠预算依据，不放行。
            if item.max_calls <= 0:
                return Decision(
                    False,
                    f"预授权 {item.id} 只有金额上限（{item.max_cost_cny} 元），"
                    "而这次动作的费用说不准：没有可靠预算依据的金额上限等于没有上限，不放行",
                    preauth_id=item.id,
                    action=action,
                    cost_cny=None,
                    cost_known=False,
                )
        else:
            spent = item.cost_used_cny + item.cost_reserved_cny + max(0.0, cost_cny)
            if spent > item.max_cost_cny:
                return Decision(
                    False,
                    f"预授权 {item.id} 的预算不够了（最多 {item.max_cost_cny} 元，"
                    f"已用 {item.cost_used_cny} 元，已预留 {item.cost_reserved_cny} 元，"
                    f"这次还要 {cost_cny} 元）",
                    preauth_id=item.id,
                    action=action,
                    cost_cny=cost_cny,
                    cost_known=True,
                )
    if item.max_tokens > 0 and tokens is not None:
        if item.tokens_used + item.tokens_reserved + tokens > item.max_tokens:
            return Decision(
                False,
                f"预授权 {item.id} 的 token 不够了（最多 {item.max_tokens}，"
                f"已用 {item.tokens_used}，已预留 {item.tokens_reserved}，这次还要 {tokens}）",
                preauth_id=item.id,
                action=action,
                cost_cny=cost_cny,
                cost_known=cost_cny is not None,
            )
    return Decision(
        True,
        "在授权范围内",
        preauth_id=item.id,
        action=action,
        cost_cny=cost_cny,
        cost_known=cost_cny is not None,
    )


def check(
    action: str,
    *,
    preauth_id: str = "",
    cost_cny: float | None = None,
    tokens: int | None = None,
    calls: int = 1,
    tenant_id: str | None = None,
) -> Decision:
    """校验一个动作在不在授权范围内（**只查，不放行**）。

    - 给了 `preauth_id` → 就验这一条（超范围/过期/超预算都拒）；
    - 没给 → 找有没有**任一条**有效的授权覆盖这个动作。

    `cost_cny=None` 表示**费用未知**（不是零元）。
    拒绝的理由要说人话：主人要能一眼看出"哪一项不满足"。
    """
    act = str(action or "").strip()
    if not act:
        return Decision(False, "没有动作名可校验", action=act)

    if preauth_id:
        item = get(preauth_id, tenant_id=tenant_id)
        if item is None:
            return Decision(False, f"没有这条预授权：{preauth_id}", action=act)
        return _evaluate(
            item, act, cost_cny=cost_cny, tokens=tokens, calls=max(1, int(calls or 1))
        )

    for item in list_preauths(tenant_id=tenant_id):
        if not any(scope_matches(p, act) for p in item.scope):
            continue
        decision = _evaluate(
            item, act, cost_cny=cost_cny, tokens=tokens, calls=max(1, int(calls or 1))
        )
        if decision.allowed:
            return decision
    return Decision(False, "没有覆盖这个动作的有效预授权", action=act)


def _next_reservation_index(entries: list[Any]) -> int:
    """下一个预留号（**整本台账**范围内递增，不按授权分别算）。

    为什么不能按授权分别算：结算是拿"预留号"在整本台账里找那条预留，
    两份授权都从 `RS-0001` 起就会撞号——结算落到另一份授权头上，
    被结算的那份额度永远占着不放（表现为"额度凭空少了一次"）。
    """
    highest = 0
    for raw in entries:
        if not isinstance(raw, dict):
            continue
        for res in raw.get("reservations", []) or []:
            if not isinstance(res, dict):
                continue
            rid = str(res.get("id", ""))
            if not rid.startswith("RS-"):
                continue
            try:
                highest = max(highest, int(rid[3:]))
            except ValueError:
                continue
    return highest + 1


def reserve(
    action: str,
    *,
    preauth_id: str = "",
    cost_cny: float | None = None,
    tokens: int | None = None,
    calls: int = 1,
    meter: str = "",
    tenant_id: str | None = None,
) -> Reservation:
    """**预留**一次额度：执行权在这一刻取得。

    - 校验与落盘在**同一把跨进程锁**里做完 → 并发争用一次额度只放行一次；
    - 台账写不下去 → **不无记录放行**（抛错，请求不发出去）；
    - 返回的 `Reservation` 就是执行权凭据，事后拿它结算。

    没给 `preauth_id` → 走当场身份授权那道道，这里不预留（抛错提示）。
    """
    act = str(action or "").strip()
    if not act:
        raise PreAuthError("没有动作名可校验")
    target = str(preauth_id or "").strip()
    if not target:
        raise PreAuthError("没有预授权就没有额度可预留")

    count = max(1, int(calls or 1))
    if cost_cny is not None:
        cost_cny = _as_float(cost_cny, "金额")
    if tokens is not None:
        tokens = _as_int(tokens, "token")

    path = ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(path)):
        data = _read(path)
        entries = data.setdefault("entries", [])
        for index, raw in enumerate(entries):
            if not isinstance(raw, dict):
                continue
            if str(raw.get("id", "")) != target:
                continue
            item = PreAuth.from_dict(raw)
            decision = _evaluate(
                item, act, cost_cny=cost_cny, tokens=tokens, calls=count
            )
            if not decision.allowed:
                raise PreAuthError(decision.reason)
            # 预留号要**整本台账唯一**，不能只在"一份授权内部"唯一：
            # 结算时是拿着号在整本台账里找的，两份授权都从 `RS-0001` 起
            # 就会撞号——结算落到另一份授权头上，那一份的额度永远悬着。
            index_res = _next_reservation_index(entries)
            reservation = Reservation(
                id=f"RS-{index_res:04d}",
                preauth_id=item.id,
                action=act,
                meter=str(meter or ""),
                calls=count,
                cost_cny=cost_cny,
                tokens=tokens,
                state=RESERVED,
                created_at=_stamp(),
            )
            item.reservations.append(reservation.as_dict())
            item.calls_reserved += count
            if cost_cny is not None:
                item.cost_reserved_cny = round(
                    item.cost_reserved_cny + max(0.0, cost_cny), 6
                )
            if tokens is not None:
                item.tokens_reserved += int(tokens)
            entries[index] = item.as_dict()
            _write(path, data)
            return reservation
    raise PreAuthError(f"没有这条预授权：{target}")


def settle(
    reservation_id: str,
    *,
    outcome: str,
    actual_cost_cny: float | None = None,
    actual_tokens: int | None = None,
    note: str = "",
    tenant_id: str | None = None,
) -> Reservation | None:
    """结算一次预留。

    额度怎么占、怎么释放（**说清楚，不含糊**）：

    | 结果 | 含义 | 次数 | 金额 |
    |---|---|---|---|
    | `refused` / `cancelled` | **本地就拒，请求没发出去** | 不占 | 不占 |
    | `succeeded` | 成功 | 占 | 按实际结算 |
    | `failed` | 发出去了，外部明确失败 | 占 | 按实际结算 |
    | `timeout` / `unknown` | 发出去了，结果未知 | **占（不释放）** | 按已知结算，未知就记成未知 |

    **结果未知不返还额度**：动作可能已经在外面生效了，退回去等于允许重发。
    """
    if outcome not in (
        OUTCOME_SUCCEEDED,
        OUTCOME_FAILED,
        OUTCOME_TIMEOUT,
        OUTCOME_UNKNOWN,
        OUTCOME_REFUSED,
        OUTCOME_CANCELLED,
    ):
        raise PreAuthError(f"不认识的结果词：{outcome}")
    if actual_cost_cny is not None:
        actual_cost_cny = _as_float(actual_cost_cny, "金额")
    if actual_tokens is not None:
        actual_tokens = _as_int(actual_tokens, "token")

    path = ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(path)):
        data = _read(path)
        entries = data.setdefault("entries", [])
        # 找到过、但已经结算过的那一条（重复结算时原样返回它）
        already: Reservation | None = None
        for index, raw in enumerate(entries):
            if not isinstance(raw, dict):
                continue
            item = PreAuth.from_dict(raw)
            for res_index, res_raw in enumerate(item.reservations):
                if not isinstance(res_raw, dict):
                    continue
                if str(res_raw.get("id", "")) != str(reservation_id or "").strip():
                    continue
                # 预留号必须**属于**这份授权：老台账里两份授权可能撞号，
                # 撞号时只结算**号与授权对得上**的那一条，不去动别人的额度。
                owner = str(res_raw.get("preauth_id", "") or "").strip()
                if owner and owner != item.id:
                    continue
                reservation = Reservation(
                    id=str(res_raw.get("id", "")),
                    preauth_id=item.id,
                    action=str(res_raw.get("action", "")),
                    meter=str(res_raw.get("meter", "")),
                    calls=int(res_raw.get("calls", 1) or 1),
                    cost_cny=res_raw.get("cost_cny"),
                    tokens=res_raw.get("tokens"),
                    state=str(res_raw.get("state", RESERVED)),
                    created_at=str(res_raw.get("created_at", "")),
                )
                if reservation.state != RESERVED:
                    # 只能结算一次：重复结算不重复扣额度。
                    # 这里**不立刻返回**——老台账里可能有撞号，
                    # 得继续找有没有"号与授权对得上、且还占着"的那一条。
                    already = reservation
                    continue
                released = outcome in (OUTCOME_REFUSED, OUTCOME_CANCELLED)
                item.calls_reserved = max(0, item.calls_reserved - reservation.calls)
                if reservation.cost_cny is not None:
                    item.cost_reserved_cny = round(
                        max(0.0, item.cost_reserved_cny - float(reservation.cost_cny)), 6
                    )
                if reservation.tokens is not None:
                    item.tokens_reserved = max(
                        0, item.tokens_reserved - int(reservation.tokens)
                    )
                if released:
                    reservation.state = RELEASED
                else:
                    item.calls_used += reservation.calls
                    cost = actual_cost_cny
                    if cost is None:
                        cost = (
                            float(reservation.cost_cny)
                            if reservation.cost_cny is not None
                            else None
                        )
                    if cost is None:
                        item.cost_unknown_calls += reservation.calls
                    else:
                        item.cost_used_cny = round(item.cost_used_cny + max(0.0, cost), 6)
                    token = actual_tokens
                    if token is None and reservation.tokens is not None:
                        token = int(reservation.tokens)
                    if token is not None:
                        item.tokens_used += int(token)
                    reservation.state = (
                        UNKNOWN if outcome in (OUTCOME_TIMEOUT, OUTCOME_UNKNOWN) else SETTLED
                    )
                reservation.outcome = outcome
                reservation.settled_at = _stamp()
                reservation.note = str(note or "")
                item.reservations[res_index] = reservation.as_dict()
                entries[index] = item.as_dict()
                _write(path, data)
                return reservation
    # 没找到还占着的预留：如果找到过同号但已结算的那条，原样返回它
    #（重复结算不重复扣额度，但调用方要拿到"结算过了"这个事实）。
    return already


def release(
    reservation_id: str, *, note: str = "", tenant_id: str | None = None
) -> Reservation | None:
    """释放一次预留（动作根本没发出去）。"""
    return settle(
        reservation_id,
        outcome=OUTCOME_REFUSED,
        note=note or "本地就拒，请求没发出去",
        tenant_id=tenant_id,
    )


def record_use(
    preauth_id: str,
    *,
    cost_cny: float | None = None,
    calls: int = 1,
    tenant_id: str | None = None,
) -> PreAuth | None:
    """记一次"授权被用掉了"（次数与花费）。

    **老接口**：直接记账，**不校验范围**（它记的是"已经用掉了"，
    范围校验是放行那一道的事）。
    新代码请用 `reserve()` ＋ `settle()`——那样额度在动作**发出之前**就占住了，
    并发争用也只放行一次。
    """
    count = max(1, int(calls or 1))
    if cost_cny is not None:
        cost_cny = _as_float(cost_cny, "金额")
    path = ledger_path(tenant_id)
    with _LOCK, _FileLock(_lock_path(path)):
        data = _read(path)
        entries = data.setdefault("entries", [])
        for index, raw in enumerate(entries):
            if not isinstance(raw, dict):
                continue
            if str(raw.get("id", "")) != str(preauth_id or "").strip():
                continue
            item = PreAuth.from_dict(raw)
            item.calls_used += count
            if cost_cny is not None:
                item.cost_used_cny = round(item.cost_used_cny + max(0.0, cost_cny), 6)
            entries[index] = item.as_dict()
            _write(path, data)
            return item
    return None
