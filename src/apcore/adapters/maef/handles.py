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
        }
        return cls(**{k: v for k, v in (raw or {}).items() if k in allowed})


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
        run_id: str | None = None,
        evidence_path: str | None = None,
        report_pointer: str | None = None,
        package_digest: str | None = None,
        note: str | None = None,
    ) -> RoundHandle:
        """记一次观察（更新最后状态，不动别的字段）。"""
        handle = self.get(round_key) or RoundHandle(round_key=str(round_key))
        if status:
            handle.last_status = status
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
            self.handles.observe(round_key, status=OBS_UNKNOWN)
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


def record_run_result(
    handles: HandleLedger,
    round_key: str,
    result: MaefResult,
) -> RoundHandle:
    """跑完一次之后把状态记回台账（只记引用与状态，不抄结论）。"""
    status = OBS_UNKNOWN
    if result.ok:
        status = OBS_DONE
    elif result.outcome in ("not_finished", "refused"):
        status = OBS_REFUSED
    elif result.outcome in ("error", "timeout"):
        status = OBS_FAILED
    return handles.observe(
        round_key,
        status=status,
        run_id=str(result.data.get("run_id") or "") or None,
        package_digest=str(result.data.get("package_digest") or "") or None,
    )
