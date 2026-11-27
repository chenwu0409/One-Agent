"""预授权在 MAEF 这一侧怎么落地：动作名 + 放行前的那道本地校验。

核心的预授权台账（`apcore.preauth`）是**领域无关**的：它只认"范围/期限/预算/来源"
四个字段，动作名对它来说是不透明字符串。

这一层把 MAEF 的动作翻译成核心能懂的动作名，并在**请求发出去之前**做校验：

| 动作名 | 对应 MAEF 入口 | 为什么要授权 |
|---|---|---|
| `maef.submit` | prepare（冻结材料） | 发起一次任务 |
| `maef.plan` | plan | 出计划 |
| `maef.run` | run | 跑一轮 |
| `maef.resume` | resume | 续跑 |
| `maef.report` | report / report-digest / evidence | 读结论 |
| `maef.build-context` | build-context | 取构建上下文 |
| `maef.build-handoff` | build-handoff | 取交接材料 |
| `maef.build-gate` | build-gate | 构建门禁 |

**超范围一律本地拒**：请求一个字节都不发出去，然后如实呈报理由。
这跟"决定只消费一次"、"失败不重试"是同一种纪律——靠代码执行，不靠提示词叮嘱。

预授权是**可选的一条道**：调用方明确说"我这次是凭这份预授权干的"（`preauth_id`），
就必须把范围、期限、预算都守住；不说就当走**当场身份授权**那条道（那一道另有闸门管）。
"""
from __future__ import annotations

from typing import Any

# 动作名（核心只当字符串看）
ACTION_SUBMIT = "maef.submit"
ACTION_PLAN = "maef.plan"
ACTION_RUN = "maef.run"
ACTION_RESUME = "maef.resume"
ACTION_REPORT = "maef.report"
ACTION_BUILD_CONTEXT = "maef.build-context"
ACTION_BUILD_HANDOFF = "maef.build-handoff"
ACTION_BUILD_GATE = "maef.build-gate"

# 动作名 → 一句话说明（给人看）
ACTIONS: dict[str, str] = {
    ACTION_SUBMIT: "发起一次任务（把原话与补齐交给 MAEF 冻结）",
    ACTION_PLAN: "出计划",
    ACTION_RUN: "跑一轮",
    ACTION_RESUME: "续跑一轮（走原轮次，不新建）",
    ACTION_REPORT: "读结论与证据",
    ACTION_BUILD_CONTEXT: "取构建上下文",
    ACTION_BUILD_HANDOFF: "取构建交接材料",
    ACTION_BUILD_GATE: "看构建门禁结论",
}


class GuardError(RuntimeError):
    """预授权不覆盖这个动作（本地就拒，请求不发）。"""


def action_for(entry_key: str) -> str:
    """入口 key → 动作名。认不出来的入口一律按 `maef.<key>` 处理。"""
    key = str(entry_key or "").strip()
    known = {
        "prepare": ACTION_SUBMIT,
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
    cost_cny: float = 0.0,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """问一句这个动作在不在授权范围内（只查，不放行）。"""
    from ... import preauth as preauth_mod

    return preauth_mod.check(
        action,
        preauth_id=preauth_id,
        cost_cny=cost_cny,
        tenant_id=tenant_id,
    ).as_dict()


def require(
    action: str,
    *,
    preauth_id: str = "",
    cost_cny: float = 0.0,
    tenant_id: str | None = None,
) -> str:
    """放行前的那道本地校验。

    给了 `preauth_id` → 必须这份授权**明确覆盖**这个动作，否则**本地拒**
    （`GuardError`），请求不发出去。
    没给 → 不在这里拦（走当场身份授权那道道）。

    通过时返回实际生效的预授权号；没给预授权则返回空串。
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


def record_use(
    preauth_id: str,
    *,
    cost_cny: float = 0.0,
    calls: int = 1,
    tenant_id: str | None = None,
) -> None:
    """记一次"授权被用掉了"（次数与花费）。"""
    if not preauth_id:
        return
    from ... import preauth as preauth_mod

    preauth_mod.record_use(
        preauth_id, cost_cny=cost_cny, calls=calls, tenant_id=tenant_id
    )
