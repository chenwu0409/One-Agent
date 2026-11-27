"""Agent 侧的引用台账 + 纪律护栏：决定一次性消费、失败不重试。

这一层解决的是**Agent 自己**的两件事，与 MAEF 侧的判定无关：

1. **决定一次性消费**：一个决定引用只能被消费一次。
   第二次提同一个决定 → **本地就拒，请求一个字节都不发出去**。
   键跟着决定的**内容**走（跟 MAEF 同一口径：锁跟内容走，不跟文件名走），
   所以改过内容的决定算新决定，同名不同内容不会互相顶掉。
2. **失败不重试**：一轮任务只允许发一次尝试。
   失败（没跑完 / 被拒 / 超时）也是**发过了**——如实呈报，**不重发、不新建轮次**。

**这里不记结论，也不记审批**：台账里只有"我发过什么"（引用与摘要），
工程事实与结论仍然只有 MAEF 一个来源。
所以这不是第二套账本，而是**防重复发送的护栏**。

落盘位置：`<租户目录>/state/maef/ledger.json`（租户之间各记各的）。
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .client import (
    EXIT_REFUSED,
    OUTCOME_REFUSED,
    MaefResult,
)

# 台账的版本（结构变了就换版本号，别硬读旧结构）
LEDGER_VERSION = 1

# 台账里的两类记录
KIND_DECISION = "decision"  # 决定被消费过
KIND_ATTEMPT = "attempt"  # 这一轮发过一次尝试（无论结果）

# 试过一次就不许再试的入口（"轮次不可重发"）
ATTEMPT_ENTRIES = ("run", "resume")


class LedgerError(RuntimeError):
    """台账本身的问题（写不下去、读不了）。"""


def content_key(ref: str | Path) -> str:
    """一个引用的**内容键**：跟着内容走，不跟文件名走。

    - 给的是已存在的文件 → 按文件内容算；
    - 给的是别的东西（决定编号、引用串）→ 按这个字符串本身算。
    """
    text = str(ref or "").strip()
    if not text:
        return "sha256:" + hashlib.sha256(b"").hexdigest()
    try:
        path = Path(text)
        if path.is_file():
            data = path.read_bytes()
            return "sha256:" + hashlib.sha256(data).hexdigest()
    except OSError:
        pass  # 当成普通字符串
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class Ledger:
    """Agent 侧的引用台账（只记"发过什么"）。"""

    path: Path
    _data: dict[str, Any] = field(default_factory=dict)

    # -- 落盘 -------------------------------------------------------------

    @classmethod
    def for_tenant(cls, tenant_id: str | None = None) -> "Ledger":
        """某个租户的台账（默认当前租户）。"""
        from ...tenancy import ensure_tenant_home, tenant_home

        ensure_tenant_home(tenant_id)
        home = tenant_home(tenant_id)
        return cls(path=home / "state" / "maef" / "ledger.json")

    def _load(self) -> dict[str, Any]:
        if self._data:
            return self._data
        if not self.path.exists():
            self._data = {"version": LEDGER_VERSION, "records": []}
            return self._data
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise LedgerError(f"台账读不了：{self.path}（{exc}）") from exc
        if not isinstance(raw, dict):
            raise LedgerError(f"台账结构不对：{self.path}")
        raw.setdefault("version", LEDGER_VERSION)
        raw.setdefault("records", [])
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
            raise LedgerError(f"台账写不下去：{self.path}（{exc}）") from exc

    # -- 读 ---------------------------------------------------------------

    def records(self, kind: str = "") -> list[dict[str, Any]]:
        """全部记录（可按类别筛）。"""
        items = list(self._load().get("records") or [])
        if kind:
            items = [r for r in items if r.get("kind") == kind]
        return items

    def decision_consumed(self, decision_ref: str | Path) -> bool:
        """这个决定是不是已经消费过了。"""
        key = content_key(decision_ref)
        return any(
            r.get("kind") == KIND_DECISION and r.get("key") == key
            for r in self.records(KIND_DECISION)
        )

    def attempt_used(self, round_key: str | Path, entry: str = "run") -> bool:
        """这一轮是不是已经发过一次**这个入口**的尝试了。

        按入口分开记：`run` 发过了不许再 `run`；
        `resume` 是同一次尝试的继续（MAEF 那边不消耗第二次尝试），
        所以 `run` 发过不拦 `resume`，但 `resume` 自己发过就不许再发。
        """
        key = content_key(round_key)
        return any(
            r.get("kind") == KIND_ATTEMPT
            and r.get("key") == key
            and r.get("entry", "run") == entry
            for r in self.records(KIND_ATTEMPT)
        )

    # -- 写 ---------------------------------------------------------------

    def consume_decision(
        self,
        decision_ref: str | Path,
        *,
        round_key: str | Path = "",
        note: str = "",
    ) -> dict[str, Any]:
        """消费一个决定。

        - 已经消费过 → 返回 `{"outcome": "refused", ...}`，**不写新记录**；
        - 没消费过 → 记一条，返回 `{"outcome": "ok", ...}`。
        """
        key = content_key(decision_ref)
        if self.decision_consumed(decision_ref):
            return {
                "outcome": "refused",
                "reason": "这个决定已经消费过了，不再提第二次",
                "key": key,
                "consumed": True,
            }
        record = {
            "kind": KIND_DECISION,
            "key": key,
            "ref": str(decision_ref),
            "round": str(round_key or ""),
            "note": str(note or ""),
        }
        self._load().setdefault("records", []).append(record)
        self._save()
        return {"outcome": "ok", "key": key, "consumed": True, "record": record}

    def note_attempt(
        self,
        round_key: str | Path,
        *,
        entry: str = "run",
        outcome: str = "",
        detail: str = "",
    ) -> dict[str, Any]:
        """记一笔"这一轮发过一次尝试"。

        **失败也要记**：失败是"发过了"，记下来才不会有人再发一次。
        """
        key = content_key(round_key)
        record = {
            "kind": KIND_ATTEMPT,
            "key": key,
            "round": str(round_key),
            "entry": str(entry or "run"),
            "outcome": str(outcome or ""),
            "detail": str(detail or ""),
        }
        self._load().setdefault("records", []).append(record)
        self._save()
        return {"outcome": "ok", "record": record}

    def snapshot(self) -> dict[str, Any]:
        """给界面看的现状（不是结论，只是"发过什么"）。"""
        decisions = self.records(KIND_DECISION)
        attempts = self.records(KIND_ATTEMPT)
        return {
            "path": str(self.path),
            "decisions_consumed": len(decisions),
            "attempts": len(attempts),
            "rounds_attempted": sorted({r.get("key", "") for r in attempts}),
            "records": decisions + attempts,
        }


# --------------------------------------------------------------------------
# 纪律护栏：把台账接到 MAEF 入口上
# --------------------------------------------------------------------------


def _refuse(reason: str, **extra: Any) -> MaefResult:
    """本地拒：请求根本没发出去（`called=False`，不算一次尝试）。"""
    data: dict[str, Any] = {"ok": False, "refused": True, "reason": reason}
    data.update(extra)
    return MaefResult(
        outcome=OUTCOME_REFUSED,
        exit_code=EXIT_REFUSED,
        data=data,
        called=False,
    )


class DisciplineGuard:
    """给 MAEF 客户端套一层纪律：决定只消费一次、失败不重试。

    用法：`guard = DisciplineGuard(client, Ledger.for_tenant())`，
    然后调 `guard.run(...)` / `guard.build_control_resume(...)`。

    护栏**只做本地拦截与记账**：它不判定成败、不改结论、不翻译 MAEF 的意思。
    """

    def __init__(self, client: Any, ledger: Ledger):
        self.client = client
        self.ledger = ledger

    # -- 决定一次性消费 ---------------------------------------------------

    def build_control_resume(
        self,
        *,
        spec_file: Path | str,
        decision: str,
        approval: Path | str | None = None,
        approvals_dir: Path | str | None = None,
    ) -> MaefResult:
        """带决定继续原轮次——**同一个决定只能消费一次**。

        已经消费过的决定：本地就拒，请求不发出去。
        """
        if self.ledger.decision_consumed(decision):
            return _refuse(
                "这个决定已经消费过了，不再提第二次",
                decision=str(decision),
                already_consumed=True,
            )
        result = self.client.build_control_resume(
            spec_file=spec_file,
            decision=decision,
            approval=approval,
            approvals_dir=approvals_dir,
        )
        if result.called:
            # 只在真的发出去了才记消费；本地拦下的不算消费
            warning = _safe(
                self.ledger.consume_decision, decision, round_key=str(spec_file)
            )
            if warning:
                result.data.setdefault("ledger_warning", warning)
        return result

    # -- 失败不重试 -------------------------------------------------------

    def run(
        self,
        *,
        spec_file: Path | str,
        approval_file: Path | str,
        round_key: str | Path | None = None,
    ) -> MaefResult:
        """跑一次尝试——**一轮只发一次**。

        已经发过（无论上次是成功、失败还是被拒）→ 本地就拒，不再发第二次。
        """
        key = round_key if round_key is not None else spec_file
        if self.ledger.attempt_used(key):
            return _refuse(
                "这一轮已经发过一次尝试了，不重发（失败也是合法结果，如实呈报）",
                round=str(key),
                already_attempted=True,
            )
        result = self.client.run(spec_file=spec_file, approval_file=approval_file)
        if result.called:
            warning = _safe(
                self.ledger.note_attempt,
                key,
                entry="run",
                outcome=result.outcome,
                detail=result.reason,
            )
            if warning:
                result.data.setdefault("ledger_warning", warning)
        return result

    def resume(
        self,
        *,
        spec_file: Path | str,
        approval_file: Path | str,
        note: str,
        budget_grant: Path | str | None = None,
        release: str | None = None,
        round_key: str | Path | None = None,
    ) -> MaefResult:
        """续跑原轮次——**不新建轮次，也不发第二次尝试**。

        已经发过尝试的一轮：本地就拒。续跑不是第二次尝试，是同一次尝试的继续，
        所以这里只拦"这一轮已经发过 `run`"的情况。
        """
        key = round_key if round_key is not None else spec_file
        if self.ledger.attempt_used(key, "resume"):
            return _refuse(
                "这一轮已经续跑过一次了，不重发（如实呈报，等主人指示）",
                round=str(key),
                already_attempted=True,
            )
        result = self.client.resume(
            spec_file=spec_file,
            approval_file=approval_file,
            note=note,
            budget_grant=budget_grant,
            release=release,
        )
        if result.called:
            warning = _safe(
                self.ledger.note_attempt,
                key,
                entry="resume",
                outcome=result.outcome,
                detail=result.reason,
            )
            if warning:
                result.data.setdefault("ledger_warning", warning)
        return result


def _safe(func: Any, *args: Any, **kwargs: Any) -> str:
    """台账写不下去时不崩：返回一句警告。

    台账是**护栏**，不是业务：台账写坏了要把结果如实呈报，
    不能因为记不上就把这次调用也一起吃掉。
    """
    try:
        func(*args, **kwargs)
    except LedgerError as exc:
        return str(exc)
    except Exception as exc:  # noqa: BLE001 任何写盘异常都不该拖垮调用
        return f"台账写入失败：{type(exc).__name__}: {exc}"
    return ""
