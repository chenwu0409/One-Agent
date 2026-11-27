r"""预授权在 MAEF 这一侧怎么落地：动作名 + 放行前的那道本地校验。

核心的预授权台账（`apcore.preauth`）是**领域无关**的：它只认"范围/期限/预算/来源"
四个字段，动作名对它来说是不透明字符串。

这一层把 MAEF 的动作翻译成核心能懂的动作名，并在**请求发出去之前**做校验：

| 动作名 | 对应 MAEF 入口 | 为什么要授权 |
|---|---|---|
| `maef.package` | package（备料） | 按常设授权档生成这一轮的草案 |
| `maef.submit` | prepare（冻结材料） | 发起一次任务 |
| `maef.approval` | approval（批准记录） | 把主人的话绑进这一轮 |
| `maef.plan` | plan | 出计划 |
| `maef.run` | run | 跑一轮 |
| `maef.resume` | resume | 续跑 |
| `maef.report` | report / report-digest / evidence | 读结论 |
| `maef.build-context` | build-context | 取构建上下文 |
| `maef.build-handoff` | build-handoff | 取交接材料 |
| `maef.build-gate` | build-gate | 构建门禁 |

**超范围一律本地拒**：请求一个字节都不发出去，然后如实呈报理由。
这跟"决定只消费一次"、"失败不重试"是同一种纪律——靠代码执行，不靠提示词叮嘱。

## 两条授权通道

| 通道 | 凭据 | 怎么认 |
|---|---|---|
| **预授权** | `preauth_id` | 范围/期限/预算/来源四项俱全，登记时就有，**每次动作都重新校验** |
| **当场批准** | `owner_approval`（原话 / 来源 / 范围 / 决定时间） | 当场给的一次性授权，范围必须**覆盖这个动作** |

**没给预授权 ≠ 当场批准**。没有 `preauth_id` 也没有当场批准记录时，
这一层**不凭空造一个授权**：它把这次动作标成"没有预授权凭据"，
由上层那道**身份闸门**（权限档）决定放不放——两层是分开说的，不混成一句。

额度是**预留 → 结算**，不是事后记账：

- 动作**发出之前**先预留（原子，跨进程锁）→ 并发争用一次额度**只放行一次**；
- 动作有结果之后结算：本地就拒 → 释放；发出去了（成功/失败/超时/结果未知）→ 占用；
- **结果未知不返还额度**（动作可能已经在外面生效了，退回去等于允许重发）；
- **费用未知就是未知**（`cost_cny=None`），不按零元算：
  只有金额上限而费用说不准 → 不放行；另有次数上限 → 放行但记成"这次费用未知"。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# 动作名（核心只当字符串看）
ACTION_PACKAGE = "maef.package"
ACTION_SUBMIT = "maef.submit"
ACTION_APPROVAL = "maef.approval"
ACTION_PLAN = "maef.plan"
ACTION_RUN = "maef.run"
ACTION_RESUME = "maef.resume"
ACTION_REPORT = "maef.report"
ACTION_BUILD_CONTEXT = "maef.build-context"
ACTION_BUILD_HANDOFF = "maef.build-handoff"
ACTION_BUILD_GATE = "maef.build-gate"

# 动作名 → 一句话说明（给人看）
ACTIONS: dict[str, str] = {
    ACTION_PACKAGE: "备料（按常设授权档生成这一轮的草案）",
    ACTION_SUBMIT: "发起一次任务（把原话与补齐交给 MAEF 冻结）",
    ACTION_APPROVAL: "生成批准记录（绑定主人的原话）",
    ACTION_PLAN: "出计划",
    ACTION_RUN: "跑一轮",
    ACTION_RESUME: "续跑一轮（走原轮次，不新建）",
    ACTION_REPORT: "读结论与证据",
    ACTION_BUILD_CONTEXT: "取构建上下文",
    ACTION_BUILD_HANDOFF: "取交接材料",
    ACTION_BUILD_GATE: "看构建门禁结论",
}

# 授权通道
AUTH_PREAUTH = "preauth"  # 凭事先登记的预授权
AUTH_OWNER = "owner_approval"  # 凭当场批准（原话 + 来源 + 范围）
AUTH_NONE = "none"  # 没有预授权凭据（由上层身份闸门管）

# 结算用的结果词（与核心台账同一套）
OUTCOME_SUCCEEDED = "succeeded"
OUTCOME_FAILED = "failed"
OUTCOME_TIMEOUT = "timeout"
OUTCOME_UNKNOWN = "unknown"
OUTCOME_REFUSED = "refused"
OUTCOME_CANCELLED = "cancelled"


class GuardError(RuntimeError):
    """预授权不覆盖这个动作（本地就拒，请求不发）。"""


@dataclass
class OwnerApproval:
    """当场批准：主人这一次的授权凭据。

    四个字段缺一不可——少了任何一项，事后就少一样能对账的东西：

    - `words`：主人的原话（逐字，不改写）；
    - `source`：这次批准从哪来（谁说的、什么时候说的、什么渠道）；
    - `scope`：这次批准管哪些动作（动作名，格式同预授权的范围）；
    - `decided_at`：决定的时间（带时区的 ISO 时间）。

    `scope` 必须**覆盖**要做的那个动作，否则不算这次批准。
    """

    words: str
    source: str
    scope: list[str] = field(default_factory=list)
    decided_at: str = ""

    def validate(self, action: str) -> list[str]:
        problems: list[str] = []
        if not str(self.words or "").strip():
            problems.append("当场批准要带上主人的原话")
        if not str(self.source or "").strip():
            problems.append("当场批准要写来源（谁说的、什么时候说的）")
        if not self.scope:
            problems.append("当场批准要写范围（这次批准管哪些动作）")
        if not str(self.decided_at or "").strip():
            problems.append("当场批准要写决定时间")
        if self.scope and action and not any(
            _scope_matches(pattern, action) for pattern in self.scope
        ):
            problems.append(
                f"当场批准的范围不覆盖这个动作（{action}）："
                f"批准的范围是 {'、'.join(self.scope)}"
            )
        return problems


@dataclass
class Authorization:
    """一次动作的授权凭据。"""

    kind: str = AUTH_NONE
    action: str = ""
    preauth_id: str = ""
    reservation_id: str = ""
    scope_source: str = ""
    decided_at: str = ""
    words: str = ""
    problems: list[str] = field(default_factory=list)
    # 本次动作的费用：None = **未知**（不按零算）
    cost_cny: float | None = None
    cost_known: bool = True

    @property
    def allowed(self) -> bool:
        return not self.problems

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "action": self.action,
            "preauth_id": self.preauth_id,
            "reservation_id": self.reservation_id,
            "scope_source": self.scope_source,
            "decided_at": self.decided_at,
            "words": self.words,
            "problems": list(self.problems),
            "cost_cny": self.cost_cny,
            "cost_known": self.cost_known,
            "allowed": self.allowed,
        }


def _scope_matches(pattern: str, action: str) -> bool:
    """范围匹配（与核心台账同一口径）。"""
    from ... import preauth as preauth_mod

    return preauth_mod.scope_matches(pattern, action)


def action_for(entry_key: str) -> str:
    """入口 key → 动作名。认不出来的入口一律按 `maef.<key>` 处理。"""
    key = str(entry_key or "").strip()
    known = {
        "package": ACTION_PACKAGE,
        "prepare": ACTION_SUBMIT,
        "approval": ACTION_APPROVAL,
        "plan": ACTION_PLAN,
        "run": ACTION_RUN,
        "resume": ACTION_RESUME,
        "report": ACTION_REPORT,
        "report_digest": ACTION_REPORT,
        "evidence": ACTION_REPORT,
        "status": ACTION_REPORT,
        "build_context": ACTION_BUILD_CONTEXT,
        "build_handoff": ACTION_BUILD_HANDOFF,
        "build_gate": ACTION_BUILD_GATE,
    }
    return known.get(key, f"maef.{key}" if key else "")


def check(
    action: str,
    *,
    preauth_id: str = "",
    cost_cny: float | None = None,
    tokens: int | None = None,
    calls: int = 1,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """问一句这个动作在不在授权范围内（只查，不放行，不占额度）。"""
    from ... import preauth as preauth_mod

    return preauth_mod.check(
        action,
        preauth_id=preauth_id,
        cost_cny=cost_cny,
        tokens=tokens,
        calls=calls,
        tenant_id=tenant_id,
    ).as_dict()


def require(
    action: str,
    *,
    preauth_id: str = "",
    cost_cny: float | None = None,
    tenant_id: str | None = None,
) -> str:
    """放行前的那道本地校验（**只查，不占额度**）。

    给了 `preauth_id` → 必须这份授权**明确覆盖**这个动作，否则**本地拒**
    （`GuardError`），请求不发出去。
    没给 → 返回空串（没有预授权凭据；上层身份闸门管）。

    要**占额度**的动作走 `authorize()`（预留）＋ `settle()`（结算）。
    """
    if not preauth_id:
        return ""
    decision = check(
        action,
        preauth_id=preauth_id,
        cost_cny=cost_cny,
        tenant_id=tenant_id,
    )
    if not decision.get("allowed"):
        raise GuardError(str(decision.get("reason") or "这个动作不在预授权范围内"))
    return str(decision.get("preauth_id") or preauth_id)


def authorize(
    action: str,
    *,
    preauth_id: str = "",
    owner_approval: OwnerApproval | None = None,
    cost_cny: float | None = None,
    tokens: int | None = None,
    calls: int = 1,
    meter: str = "",
    tenant_id: str | None = None,
) -> Authorization:
    """**取得这次动作的执行权**（动作发出去之前的最后一道闸）。

    - 给了 `preauth_id` → 在台账里**原子预留**一次额度：
      范围/期限/预算任一不满足 → 本地拒（`GuardError`），请求不发出去；
      并发争用一次额度 → **只放行一次**；
      台账写不下去 → **不无记录放行**（抛错，请求不发出去）。
    - 给了当场批准 → 范围必须覆盖这个动作，否则本地拒。
    - 两者都没有 → 返回 `kind="none"`：**不凭空造授权**，由上层身份闸门管。

    预留到的凭据（`reservation_id`）要留着，事后拿它 `settle()` 结算。
    """
    act = str(action or "").strip()
    if not act:
        raise GuardError("没有动作名可校验")

    if preauth_id:
        from ... import preauth as preauth_mod

        try:
            reservation = preauth_mod.reserve(
                act,
                preauth_id=preauth_id,
                cost_cny=cost_cny,
                tokens=tokens,
                calls=calls,
                meter=meter,
                tenant_id=tenant_id,
            )
        except preauth_mod.PreAuthError as exc:
            raise GuardError(str(exc)) from exc
        return Authorization(
            kind=AUTH_PREAUTH,
            action=act,
            preauth_id=preauth_id,
            reservation_id=reservation.id,
            scope_source=f"预授权 {preauth_id}",
            decided_at=reservation.created_at,
            cost_cny=cost_cny,
            cost_known=cost_cny is not None,
        )

    if owner_approval is not None:
        problems = owner_approval.validate(act)
        if problems:
            raise GuardError("；".join(problems))
        return Authorization(
            kind=AUTH_OWNER,
            action=act,
            scope_source=str(owner_approval.source),
            decided_at=str(owner_approval.decided_at),
            words=str(owner_approval.words),
            cost_cny=cost_cny,
            cost_known=cost_cny is not None,
        )

    return Authorization(
        kind=AUTH_NONE,
        action=act,
        scope_source="（没有预授权凭据；本次由上层身份闸门放行）",
        cost_cny=cost_cny,
        cost_known=cost_cny is not None,
    )


def settle(
    authorization: Authorization | None,
    outcome: str,
    *,
    actual_cost_cny: float | None = None,
    actual_tokens: int | None = None,
    note: str = "",
    tenant_id: str | None = None,
) -> str:
    """结算一次预留（动作有结果之后调用）。

    - `refused` / `cancelled`：**本地就拒，请求没发出去** → 释放额度；
    - `succeeded` / `failed` / `timeout` / `unknown`：发出去了 → **占用额度**
      （**结果未知不返还**：动作可能已经在外面生效了）。

    返回一句人话，写进汇报里。
    """
    if authorization is None or not authorization.reservation_id:
        return ""
    from ... import preauth as preauth_mod

    try:
        preauth_mod.settle(
            authorization.reservation_id,
            outcome=outcome,
            actual_cost_cny=actual_cost_cny,
            actual_tokens=actual_tokens,
            note=note,
            tenant_id=tenant_id,
        )
    except preauth_mod.PreAuthError as exc:
        return f"额度结算失败：{exc}"
    if outcome in (OUTCOME_REFUSED, OUTCOME_CANCELLED):
        return "本地就拒，请求没发出去：额度已释放"
    if outcome in (OUTCOME_TIMEOUT, OUTCOME_UNKNOWN):
        return "结果未知：额度照占（不返还），保留现场等对账"
    return "额度已结算"


def record_use(
    preauth_id: str,
    *,
    cost_cny: float | None = None,
    calls: int = 1,
    tenant_id: str | None = None,
) -> None:
    """记一次"授权被用掉了"（次数与花费）。

    **老接口**：等价于"预留并立刻按成功结算"。
    新代码请用 `authorize()` ＋ `settle()`——那样额度在动作**发出之前**就占住了。
    """
    if not preauth_id:
        return
    from ... import preauth as preauth_mod

    preauth_mod.record_use(
        preauth_id, cost_cny=cost_cny, calls=calls, tenant_id=tenant_id
    )
