"""执行句柄与对账：轮次引用台账 + 超时后先查原轮次。

Coding 任务可能远超一次模型调用的等待时间，所以 Agent 侧要能回答三个问题：

1. **这一轮现在什么状态**——等一会儿再看，不要重新发起；
2. **超时了怎么办**——**先查原轮次**，不新建轮次重发；
3. **状态读不到怎么办**——如实说"未知，保留现场"，不判定成功也不判定失败。

台账里**只存引用**：轮次号、材料摘要、最后观察到的状态、证据位置。
**不存结论、不存报告正文**——工程事实与结论仍然只有 MAEF 一个来源，
Agent 侧只是"指路牌"：指着 MAEF 那边说"去看这一轮"。

落盘位置：`<租户目录>/state/maef/handles.json`（租户之间各记各的）。
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .client import EXIT_REFUSED, OUTCOME_REFUSED, MaefResult

# 最后观察到的状态
OBS_UNKNOWN = "unknown"  # 读不到：如实说未知，保留现场
OBS_RUNNING = "running"  # 还在跑
OBS_DONE = "done"  # 已出结论
OBS_REFUSED = "refused"  # 被拒 / 没跑完（合法结果）
OBS_FAILED = "failed"  # 出错

# 已知状态的集合
KNOWN_OBS = (OBS_RUNNING, OBS_DONE, OBS_REFUSED, OBS_FAILED)

# 轮次处在哪一步（**五种状态**，不许用换编号的方式掩盖）
#
# 这五种回答的是"这一轮走到哪儿了"，与"最后观察到的状态"是两回事：
# `state` 是**流程位置**，`last_status` 是**上一次看到的结果**。
#
# | 状态 | 意思 |
# |---|---|
# | `not_sent` | **未发出**：请求根本没发出去（本地就拒，或还没发） |
# | `accepted` | **已接收**：MAEF 收下了（材料冻结了 / 批准记录生成了） |
# | `running` | **执行中**：正在跑 |
# | `done` | **完成**：出了结论 |
# | `unknown` | **结果未知**：发出去了但结果没回来，保留现场等对账 |
#
# "不换编号掩盖状态"：同一轮次**永远用同一个轮次号**。
# 读不到结果时**不新建一轮**，而是把这一轮标成 `unknown`，等下一次对账。
STATE_NOT_SENT = "not_sent"
STATE_ACCEPTED = "accepted"
STATE_RUNNING = "running"
STATE_DONE = "done"
STATE_UNKNOWN = "unknown"

KNOWN_STATES = (STATE_NOT_SENT, STATE_ACCEPTED, STATE_RUNNING, STATE_DONE, STATE_UNKNOWN)


class HandleError(RuntimeError):
    """句柄台账本身的问题（写不下去、读不了）。"""


@dataclass
class RoundHandle:
    """一轮任务的**引用**（不是结论）。"""

    round_key: str  # 本地这一轮的键（材料内容摘要）
    run_id: str = ""  # MAEF 给的轮次号
    package_digest: str = ""  # 材料摘要（冻结材料的指纹）
    spec_digest: str = ""  # 口径摘要
    last_status: str = OBS_UNKNOWN  # 最后观察到的状态
    evidence_path: str = ""  # 证据位置（MAEF 那边给的指针）
    report_pointer: str = ""  # 报告全文指针
    last_observed_at: float = 0.0  # 最后一次观察的时间
    note: str = ""
    # --- 走到哪一步了（五种状态之一） ---
    state: str = STATE_NOT_SENT
    # --- 授权引用（这次动作凭哪份授权发的） ---
    preauth_id: str = ""
    authorization_kind: str = ""  # preauth / owner_approval / none
    authorization_source: str = ""  # 授权的来源（人能看懂）
    # --- 材料与轮次的位置 ---
    spec_path: str = ""  # 冻结后的轮次配置（MAEF 写的）
    draft_spec_path: str = ""  # 备料出来的草案轮次配置
    request_path: str = ""  # 我们的原话文件
    approval_path: str = ""  # 批准记录
    task_ref: str = ""  # 这一轮绑定的任务卡
    acceptance_ac_ids: list[str] = field(default_factory=list)  # 本轮验收条目
    materials_digest: str = ""  # 原话与补齐的摘要

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "RoundHandle":
        allowed = {
            "round_key",
            "run_id",
            "package_digest",
            "spec_digest",
            "last_status",
            "evidence_path",
            "report_pointer",
            "last_observed_at",
            "note",
            "state",
            "preauth_id",
            "authorization_kind",
            "authorization_source",
            "spec_path",
            "draft_spec_path",
            "request_path",
            "approval_path",
            "task_ref",
            "acceptance_ac_ids",
            "materials_digest",
        }
        data = {k: v for k, v in (raw or {}).items() if k in allowed}
        data["acceptance_ac_ids"] = [
            str(x) for x in (data.get("acceptance_ac_ids") or [])
        ]
        return cls(**data)


class HandleLedger:
    """轮次引用台账（只存引用与最后观察状态）。"""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._data: dict[str, Any] = {}

    @classmethod
    def for_tenant(cls, tenant_id: str | None = None) -> "HandleLedger":
        """某个租户的句柄台账（默认当前租户）。"""
        from ...tenancy import ensure_tenant_home, tenant_home

        ensure_tenant_home(tenant_id)
        home = tenant_home(tenant_id)
        return cls(path=home / "state" / "maef" / "handles.json")

    # -- 落盘 -------------------------------------------------------------

    def _load(self) -> dict[str, Any]:
        if self._data:
            return self._data
        if not self.path.exists():
            self._data = {"version": 1, "handles": {}}
            return self._data
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise HandleError(f"句柄台账读不了：{self.path}（{exc}）") from exc
        if not isinstance(raw, dict):
            raise HandleError(f"句柄台账结构不对：{self.path}")
        raw.setdefault("version", 1)
        raw.setdefault("handles", {})
        self._data = raw
        return self._data

    def _save(self) -> None:
        data = self._load()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            os.replace(tmp, self.path)
        except OSError as exc:
            raise HandleError(f"句柄台账写不下去：{self.path}（{exc}）") from exc

    # -- 读 ---------------------------------------------------------------

    def get(self, round_key: str) -> RoundHandle | None:
        """某个轮次的句柄（没有就是没有）。"""
        handles = self._load().get("handles") or {}
        raw = handles.get(str(round_key))
        if not raw:
            return None
        return RoundHandle.from_dict(raw)

    def find_by_run_id(self, run_id: str) -> RoundHandle | None:
        """按 MAEF 的轮次号找句柄。"""
        for raw in (self._load().get("handles") or {}).values():
            if str(raw.get("run_id", "")) == str(run_id):
                return RoundHandle.from_dict(raw)
        return None

    def list_handles(self) -> list[RoundHandle]:
        """全部句柄（按最后观察时间倒序）。"""
        handles = [
            RoundHandle.from_dict(raw)
            for raw in (self._load().get("handles") or {}).values()
        ]
        handles.sort(key=lambda h: h.last_observed_at, reverse=True)
        return handles

    # -- 写 ---------------------------------------------------------------

    def remember(self, handle: RoundHandle) -> RoundHandle:
        """记住一个轮次引用（覆盖同键的旧记录）。"""
        handles = self._load().setdefault("handles", {})
        handles[handle.round_key] = handle.as_dict()
        self._save()
        return handle

    def observe(
        self,
        round_key: str,
        *,
        status: str = "",
        state: str = "",
        run_id: str | None = None,
        evidence_path: str | None = None,
        report_pointer: str | None = None,
        package_digest: str | None = None,
        note: str | None = None,
        preauth_id: str | None = None,
        authorization_kind: str | None = None,
        authorization_source: str | None = None,
        spec_path: str | None = None,
        draft_spec_path: str | None = None,
        request_path: str | None = None,
        approval_path: str | None = None,
        task_ref: str | None = None,
        acceptance_ac_ids: list[str] | None = None,
        materials_digest: str | None = None,
    ) -> RoundHandle:
        """记一次观察（更新最后状态，不动别的字段）。"""
        handle = self.get(round_key) or RoundHandle(round_key=str(round_key))
        if status:
            handle.last_status = status
        if state:
            if state not in KNOWN_STATES:
                raise HandleError(f"不认识的状态：{state}")
            handle.state = state
        if run_id is not None:
            handle.run_id = str(run_id)
        if evidence_path is not None:
            handle.evidence_path = str(evidence_path)
        if report_pointer is not None:
            handle.report_pointer = str(report_pointer)
        if package_digest is not None:
            handle.package_digest = str(package_digest)
        if note is not None:
            handle.note = str(note)
        if preauth_id is not None:
            handle.preauth_id = str(preauth_id)
        if authorization_kind is not None:
            handle.authorization_kind = str(authorization_kind)
        if authorization_source is not None:
            handle.authorization_source = str(authorization_source)
        if spec_path is not None:
            handle.spec_path = str(spec_path)
        if draft_spec_path is not None:
            handle.draft_spec_path = str(draft_spec_path)
        if request_path is not None:
            handle.request_path = str(request_path)
        if approval_path is not None:
            handle.approval_path = str(approval_path)
        if task_ref is not None:
            handle.task_ref = str(task_ref)
        if acceptance_ac_ids is not None:
            handle.acceptance_ac_ids = [str(x) for x in acceptance_ac_ids]
        if materials_digest is not None:
            handle.materials_digest = str(materials_digest)
        handle.last_observed_at = time.time()
        return self.remember(handle)


# --------------------------------------------------------------------------
# 对账：超时 / 重启之后先查原轮次
# --------------------------------------------------------------------------


def _unknown(reason: str, **extra: Any) -> MaefResult:
    """状态未知：如实说未知，保留现场（不判定成功也不判定失败）。"""
    data: dict[str, Any] = {"ok": False, "unknown": True, "reason": reason}
    data.update(extra)
    return MaefResult(
        outcome=OUTCOME_REFUSED,
        exit_code=EXIT_REFUSED,
        data=data,
        called=False,
    )


class Reconciler:
    """对账：拿轮次引用去问 MAEF「这一轮现在什么状态」。

    三条纪律：
    - **先查原轮次**：超时/重启之后走原来那一轮，不新建轮次重发；
    - **读不到就是未知**：如实说未知，保留现场，等下一次对账；
    - **不改写结论**：Agent 只翻译 MAEF 给的状态，不自己判定成败。
    """

    def __init__(self, client: Any, handles: HandleLedger):
        self.client = client
        self.handles = handles

    def reconcile(self, round_key: str) -> MaefResult:
        """对账一个轮次：查 MAEF，把最后状态记回台账。"""
        handle = self.handles.get(round_key)
        if handle is None:
            return _unknown(
                f"本地没有这一轮的句柄（{round_key}）：不知道它跑到哪了，保留现场",
                round_key=str(round_key),
                known=False,
            )
        if not handle.run_id:
            return _unknown(
                f"这一轮还没有 MAEF 的轮次号（{round_key}）：保留现场，不新建轮次",
                round_key=str(round_key),
                known=False,
            )

        result = self.client.status(run_id=handle.run_id)
        if not result.ok:
            # 读不到 → 未知，保留现场；**不新建轮次**
            self.handles.observe(round_key, status=OBS_UNKNOWN, state=STATE_UNKNOWN)
            return _unknown(
                f"读不到这一轮的状态（{handle.run_id}）：{result.reason}。保留现场，不新建轮次",
                round_key=str(round_key),
                run_id=handle.run_id,
                known=False,
                maef_outcome=result.outcome,
            )

        observed = _status_from_payload(result.data)
        self.handles.observe(
            round_key,
            status=observed,
            state=_state_from_status(observed),
            evidence_path=str(result.data.get("evidence_path") or "") or None,
        )
        return MaefResult(
            outcome=result.outcome,
            exit_code=result.exit_code,
            data={
                **result.data,
                "reconciled": True,
                "round_key": str(round_key),
                "observed_status": observed,
            },
            called=True,
        )

    def resume_after_timeout(self, round_key: str) -> dict[str, Any]:
        """超时之后怎么办：**先查原轮次**，给出下一步该干什么。

        返回的是**指示**，不是调用：
        - 原轮次还在 → 去查它；
        - 原轮次读不到 → 保留现场，等人指示（**不新建轮次**）。
        """
        handle = self.handles.get(round_key)
        if handle is None:
            return {
                "action": "keep",
                "reason": f"本地没有这一轮的句柄（{round_key}）",
                "new_round": False,
            }
        if not handle.run_id:
            return {
                "action": "keep",
                "reason": "这一轮还没有 MAEF 的轮次号，保留现场，不新建轮次",
                "round_key": str(round_key),
                "new_round": False,
            }
        return {
            "action": "reconcile",
            "reason": "先查原轮次，不新建轮次重发",
            "round_key": str(round_key),
            "run_id": handle.run_id,
            "new_round": False,
        }


def _status_from_payload(data: dict[str, Any]) -> str:
    """把 MAEF 给的状态翻译成 Agent 侧的一个词（只翻译，不判定）。"""
    raw = str(data.get("status") or data.get("state") or "").strip().lower()
    if raw in ("done", "completed", "finished", "succeeded", "passed"):
        return OBS_DONE
    if raw in ("running", "in_progress", "started", "pending"):
        return OBS_RUNNING
    if raw in ("refused", "rejected", "denied", "not_finished", "failed"):
        return OBS_REFUSED
    if raw:
        return raw
    # MAEF 那边没给状态字段：看有没有结论字段
    if data.get("conclusion"):
        return OBS_DONE
    return OBS_UNKNOWN


def _state_from_status(observed: str) -> str:
    """把"观察到的状态"翻译成"走到哪一步了"（只翻译，不判定）。

    读不到 → `unknown`（结果未知，保留现场）。
    """
    if observed == OBS_DONE:
        return STATE_DONE
    if observed == OBS_RUNNING:
        return STATE_RUNNING
    if observed == OBS_REFUSED:
        # 被拒是**合法结果**：MAEF 收下了，只是这一轮没往下走
        return STATE_ACCEPTED
    if observed == OBS_FAILED:
        return STATE_UNKNOWN
    return STATE_UNKNOWN


def record_run_result(
    handles: HandleLedger,
    round_key: str,
    result: MaefResult,
) -> RoundHandle:
    """跑完一次之后把状态记回台账（只记引用与状态，不抄结论）。

    **口径**：发出去的（`called=True`）结果未知 → 标成 `unknown`，
    **不新建轮次**、不换编号。压根没发出去的 → `not_sent`。
    """
    status = OBS_UNKNOWN
    state = STATE_UNKNOWN
    if result.ok:
        status = OBS_DONE
        state = STATE_DONE
    elif result.outcome in ("not_finished", "refused"):
        status = OBS_REFUSED
        state = STATE_ACCEPTED
    elif result.outcome in ("error", "timeout"):
        status = OBS_FAILED
        state = STATE_UNKNOWN
    elif not result.called:
        status = OBS_REFUSED
        state = STATE_NOT_SENT
    return handles.observe(
        round_key,
        status=status,
        state=state,
        run_id=str(result.data.get("run_id") or "") or None,
        package_digest=str(result.data.get("package_digest") or "") or None,
    )
