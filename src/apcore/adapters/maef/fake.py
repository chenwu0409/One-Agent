"""离线假 MAEF 替身：没有 MAEF、没配凭证时也能把全链路跑通。

它不是"模拟 MAEF 的聪明"，而是**模拟 MAEF 的纪律**——
因为适配层真正要守住的是纪律，不是聪明：

- **prepare 冻结原话与口径**（两个文件分别冻结，之后仍可分辨）；
- **plan 无副作用**；
- **同一轮次只有一次尝试**（再跑一次被拒）；
- **resume 不消耗第二次尝试**（但必须带主人的话，不带就拒）；
- **决定一次性消费**（同一决定第二次被拒）；
- **报告只读**（读报告不重新计数、不重新判定）；
- **读不到报告 ≠ 通过**（门禁读不到就拒）。

它与真身**共用同一份入口契约**（`entries.py`）：同样的参数检查、同样的命令名。
所以适配层的代码路径两边都能验证——替身不会比真身宽松。

这样一来，适配层的代码路径（拼命令、解析、分类、失败语义）离线就能验，
不用真装 MAEF、不用真花钱。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from . import entries as entry_specs
from .client import (
    EXIT_INVALID,
    EXIT_NOT_FINISHED,
    EXIT_OK,
    EXIT_REFUSED,
    MaefResult,
)


class FakeMaef:
    """进程内的假 MAEF。

    它的接口与 `MaefClient` 一致（同名方法、同样的 `MaefResult`），
    所以上层代码不需要知道自己接的是真身还是替身。
    """

    def __init__(self, *, fail_next: str = "", refuse_next: str = ""):
        # 用来演练异常路径：下一次某个入口按指定方式失败
        self._fail_next = fail_next
        self._refuse_next = refuse_next
        # 轮次状态：spec 摘要 → 轮次记录
        self._rounds: dict[str, dict[str, Any]] = {}
        # 已消费的决定
        self._consumed_decisions: set[str] = set()
        # 冻结的材料：摘要 → {request, spec}
        self._frozen: dict[str, dict[str, str]] = {}
        self.calls: list[dict[str, Any]] = []

    # -- 内部 -------------------------------------------------------------

    def _digest(self, text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    def _decision_key(self, decision: str) -> str:
        """决定的内容键：文件给内容、别的东西给字符串本身。"""
        from .ledger import content_key

        return content_key(decision)

    def _outcome_override(self, key: str) -> str:
        if self._fail_next == key:
            return "fail"
        if self._refuse_next == key:
            return "refuse"
        return ""

    def _result(
        self,
        key: str,
        data: dict[str, Any],
        *,
        exit_code: int = EXIT_OK,
        outcome: str = "ok",
    ) -> MaefResult:
        return MaefResult(outcome=outcome, exit_code=exit_code, data=data)

    def _guard(self, key: str, values: dict[str, Any]) -> MaefResult | None:
        """按契约检查一次调用；不合规就不往下走（与真身同一口径）。"""
        problems = entry_specs.check(key, values)
        if problems:
            return MaefResult(
                outcome="invalid",
                exit_code=EXIT_INVALID,
                data={
                    "ok": False,
                    "reason": "这个请求不合规，没有发出去：" + "；".join(problems),
                    "problems": problems,
                    "entry": key,
                },
                called=False,
            )
        self.calls.append({"entry": key, "values": dict(values)})
        return None

    def _round_for(self, spec_file: Path | str) -> dict[str, Any] | None:
        path = Path(spec_file)
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        return self._rounds.get(self._digest(text))

    # -- 轮次的四个入口 ---------------------------------------------------

    def prepare(
        self,
        *,
        spec_file: Path | str,
        request_file: Path | str,
        role_models: Path | str | None = None,
        provider: str | None = None,
        model: str | None = None,
        choice_source: str | None = None,
        remember_model: bool = False,
    ) -> MaefResult:
        """冻结材料：原话与口径分别冻结，之后仍可分辨。"""
        guard = self._guard(
            "prepare",
            {
                "spec": spec_file,
                "request": request_file,
                "role_models": role_models,
                "provider": provider,
                "model": model,
                "choice_source": choice_source,
                "remember_model": remember_model,
            },
        )
        if guard is not None:
            return guard
        override = self._outcome_override("prepare")
        if override == "fail":
            return self._result(
                "prepare",
                {"ok": False, "reason": "冻结材料没跑完（演练用）"},
                exit_code=EXIT_NOT_FINISHED,
                outcome="not_finished",
            )
        if override == "refuse":
            return self._result(
                "prepare",
                {"ok": False, "refused": True, "reason": "材料被拒绝（演练用）"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        req = Path(request_file)
        spec = Path(spec_file)
        if not req.exists():
            return self._result(
                "prepare",
                {"ok": False, "reason": f"原话文件不存在：{req}"},
                exit_code=EXIT_INVALID,
                outcome="invalid",
            )
        if not spec.exists():
            return self._result(
                "prepare",
                {"ok": False, "reason": f"口径文件不存在：{spec}"},
                exit_code=EXIT_INVALID,
                outcome="invalid",
            )
        request_text = req.read_text(encoding="utf-8")
        spec_text = spec.read_text(encoding="utf-8")
        key = self._digest(request_text + "\x00" + spec_text)
        self._frozen[key] = {"request": request_text, "spec": spec_text}
        return self._result(
            "prepare",
            {
                "ok": True,
                "package_digest": key,
                "request_digest": self._digest(request_text),
                "spec_digest": self._digest(spec_text),
                "materials": {"request": str(req), "spec": str(spec)},
            },
        )

    def plan(
        self, *, spec_file: Path | str, approval_file: Path | str
    ) -> MaefResult:
        """检查该轮次：无副作用。"""
        guard = self._guard(
            "plan", {"spec": spec_file, "approval": approval_file}
        )
        if guard is not None:
            return guard
        appr = Path(approval_file)
        if not appr.exists():
            return self._result(
                "plan",
                {"ok": False, "reason": f"审批文件不存在：{appr}"},
                exit_code=EXIT_INVALID,
                outcome="invalid",
            )
        record = self._round_for(spec_file)
        return self._result(
            "plan",
            {
                "ok": True,
                "run_id": (record or {}).get("run_id", ""),
                "package_digest": (record or {}).get("package_digest", ""),
                "problems": [],
                "missing_materials": [],
                "attempt_ledger": {"used": 0, "reserved": 0},
                "attempt_reserved": False,
                "evidence_dir": "",
                "steps": ["冻结材料", "等待主人批准", "执行一次尝试", "出报告"],
            },
        )

    def run(
        self, *, spec_file: Path | str, approval_file: Path | str
    ) -> MaefResult:
        """跑一次尝试。同一轮次只有一次尝试——第二次被拒。"""
        guard = self._guard(
            "run", {"spec": spec_file, "approval": approval_file}
        )
        if guard is not None:
            return guard
        override = self._outcome_override("run")
        if override == "fail":
            return self._result(
                "run",
                {"ok": False, "reason": "这一轮没跑完（演练用）"},
                exit_code=EXIT_NOT_FINISHED,
                outcome="not_finished",
            )
        if override == "refuse":
            return self._result(
                "run",
                {"ok": False, "refused": True, "reason": "被拒绝（演练用）"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        spec = Path(spec_file)
        text = spec.read_text(encoding="utf-8") if spec.exists() else ""
        key = self._digest(text)
        record = self._rounds.get(key)
        if record and record.get("attempt_used"):
            return self._result(
                "run",
                {
                    "ok": False,
                    "refused": True,
                    "reason": "这一轮次的尝试已经用掉了，不能再跑一次",
                },
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        run_id = (record or {}).get("run_id") or f"run-{key[:8]}"
        self._rounds[key] = {
            "run_id": run_id,
            "package_digest": key,
            "attempt_used": True,
            "resumes": 0,
            "decision": "",
        }
        return self._result(
            "run",
            {
                "ok": True,
                "mode": "run",
                "run_id": run_id,
                "package_digest": key,
                "steps": ["执行一次尝试"],
                "failures": [],
                "violations": [],
            },
        )

    def resume(
        self,
        *,
        spec_file: Path | str,
        approval_file: Path | str,
        note: str,
        budget_grant: Path | str | None = None,
        release: str | None = None,
    ) -> MaefResult:
        """接着原轮次跑：不消耗第二次尝试，但必须带主人的话。"""
        guard = self._guard(
            "resume",
            {
                "spec": spec_file,
                "approval": approval_file,
                "note": note,
                "budget_grant": budget_grant,
                "release": release,
            },
        )
        if guard is not None:
            return guard
        if not str(note or "").strip():
            return self._result(
                "resume",
                {"ok": False, "refused": True, "reason": "必须带主人的话才能续跑"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        spec = Path(spec_file)
        text = spec.read_text(encoding="utf-8") if spec.exists() else ""
        key = self._digest(text)
        record = self._rounds.get(key)
        if record is None:
            return self._result(
                "resume",
                {"ok": False, "refused": True, "reason": "找不到这一轮次"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        record["resumes"] = int(record.get("resumes", 0)) + 1
        return self._result(
            "resume",
            {
                "ok": True,
                "mode": "resume",
                "run_id": record["run_id"],
                "package_digest": key,
                "note": str(note),
                "budget_grant": str(budget_grant or ""),
                "release": str(release or ""),
            },
        )

    # -- 读类入口 ---------------------------------------------------------

    def report(
        self, *, spec_file: Path | str, run_id: str | None = None
    ) -> MaefResult:
        """读这一轮的结果（只读）。"""
        guard = self._guard("report", {"spec": spec_file, "run_id": run_id})
        if guard is not None:
            return guard
        record = self._round_for(spec_file)
        if record is None:
            return self._result(
                "report",
                {"ok": False, "reason": "这一轮还没有跑过"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        return self._result(
            "report",
            {
                "ok": True,
                "run_id": record["run_id"],
                "summary": "离线替身跑完的一轮",
                "conclusion": "通过",
                "attempt_used": True,
                "resumes": record.get("resumes", 0),
            },
        )

    def report_digest(
        self,
        *,
        spec_file: Path | str,
        run_id: str | None = None,
        out_dir: Path | str | None = None,
        summary_cap: int | None = None,
    ) -> MaefResult:
        """报告摘要：结论 + 全文指针。"""
        guard = self._guard(
            "report_digest",
            {
                "spec": spec_file,
                "run_id": run_id,
                "out_dir": out_dir,
                "summary_cap": summary_cap,
            },
        )
        if guard is not None:
            return guard
        record = self._round_for(spec_file)
        if record is None:
            return self._result(
                "report-digest",
                {"ok": False, "reason": "这一轮还没有跑过"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        return self._result(
            "report-digest",
            {
                "ok": True,
                "run_id": record["run_id"],
                "digests": [
                    {
                        "run_id": record["run_id"],
                        "summary": "离线替身跑完的一轮",
                        "full_text_pointer": f"ledger://{record['run_id']}/report",
                    }
                ],
            },
        )

    def evidence(self, *, spec_file: Path | str) -> MaefResult:
        """证据：角色声称的 vs 运行时记录的。"""
        guard = self._guard("evidence", {"spec": spec_file})
        if guard is not None:
            return guard
        record = self._round_for(spec_file)
        return self._result(
            "evidence",
            {
                "ok": True,
                "run_id": (record or {}).get("run_id", ""),
                "claimed": [],
                "recorded": [],
            },
        )

    def status(self, *, run_id: str, run_dir: Path | str | None = None) -> MaefResult:
        """这一轮现在什么状态。"""
        guard = self._guard("status", {"run_id": run_id, "run_dir": run_dir})
        if guard is not None:
            return guard
        for record in self._rounds.values():
            if record["run_id"] == run_id:
                return self._result(
                    "status",
                    {
                        "ok": True,
                        "run_id": run_id,
                        "status": "done" if record.get("attempt_used") else "running",
                        "attempt_used": record.get("attempt_used", False),
                        "resumes": record.get("resumes", 0),
                        "evidence_path": f"ledger://{run_id}/evidence",
                    },
                )
        return self._result(
            "status",
            {"ok": False, "reason": f"找不到轮次：{run_id}"},
            exit_code=EXIT_REFUSED,
            outcome="refused",
        )

    def budget_status(
        self, *, run_id: str, run_dir: Path | str | None = None
    ) -> MaefResult:
        """这一轮的预算。"""
        guard = self._guard(
            "budget_status", {"run_id": run_id, "run_dir": run_dir}
        )
        if guard is not None:
            return guard
        return self._result(
            "budget-status",
            {"ok": True, "run_id": run_id, "cost": 0, "calls": 0},
        )

    # -- 工程事实与接续 ---------------------------------------------------

    def build_context(
        self,
        *,
        project: Path | str,
        task: str | None = None,
        ac: str | None = None,
        session: str | None = None,
    ) -> MaefResult:
        """按任务取工程事实。"""
        guard = self._guard(
            "build_context",
            {"project": project, "task": task, "ac": ac, "session": session},
        )
        if guard is not None:
            return guard
        if not task and not ac:
            return self._result(
                "build-context",
                {"ok": False, "reason": "要指定任务（--task）或验收条目（--ac）"},
                exit_code=EXIT_INVALID,
                outcome="invalid",
            )
        return self._result(
            "build-context",
            {
                "ok": True,
                "task": task or "",
                "ac": ac or "",
                "facts": [
                    {
                        "kind": "task_card",
                        "summary": "离线替身提供的任务卡",
                        "source": "fake-maef",
                        "version": "1",
                    }
                ],
            },
        )

    def build_handoff(
        self,
        *,
        project: Path | str,
        task: str | None = None,
        spec: Path | str | None = None,
        out_file: Path | str | None = None,
        session: str | None = None,
    ) -> MaefResult:
        """接续信息。"""
        guard = self._guard(
            "build_handoff",
            {
                "project": project,
                "task": task,
                "spec": spec,
                "out": out_file,
                "session": session,
            },
        )
        if guard is not None:
            return guard
        return self._result(
            "build-handoff",
            {
                "ok": True,
                "task": task or "",
                "handoff": "离线替身提供的接续包",
                "facts": [],
            },
        )

    def build_gate(
        self, *, project: Path | str, run_id: str | None = None, full: bool = False
    ) -> MaefResult:
        """门禁：读不到报告 ≠ 通过。"""
        guard = self._guard(
            "build_gate", {"project": project, "run_id": run_id, "full": full}
        )
        if guard is not None:
            return guard
        if not run_id:
            return self._result(
                "build-gate",
                {"ok": False, "reason": "没有轮次编号，读不到报告"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        found = None
        for record in self._rounds.values():
            if record["run_id"] == run_id:
                found = record
                break
        if found is None:
            return self._result(
                "build-gate",
                {"ok": False, "reason": f"读不到轮次 {run_id} 的报告"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        return self._result(
            "build-gate",
            {
                "ok": True,
                "run_id": run_id,
                "conclusion": "通过",
                "failed_gates": [],
                "integrity": "完整",
                "evidence_path": f"ledger://{run_id}/evidence",
            },
        )

    # -- 控制面 -----------------------------------------------------------

    def build_control_report(
        self, *, spec_file: Path | str, previous_fingerprint: str | None = None
    ) -> MaefResult:
        """控制面只读报告。"""
        guard = self._guard(
            "build_control_report",
            {"spec": spec_file, "previous_fingerprint": previous_fingerprint},
        )
        if guard is not None:
            return guard
        record = self._round_for(spec_file)
        return self._result(
            "build-control:report",
            {
                "ok": True,
                "run_id": (record or {}).get("run_id", ""),
                "target_bound": True,
                "consumed_decisions": sorted(self._consumed_decisions),
            },
        )

    def build_control_resume(
        self,
        *,
        spec_file: Path | str,
        decision: str,
        approval: Path | str | None = None,
        approvals_dir: Path | str | None = None,
    ) -> MaefResult:
        """带决定继续原轮次：决定**只能消费一次**。"""
        guard = self._guard(
            "build_control_resume",
            {
                "spec": spec_file,
                "decision": decision,
                "approval": approval,
                "approvals_dir": approvals_dir,
            },
        )
        if guard is not None:
            return guard
        # 锁跟着决定的**内容**走，不跟文件名走（与 MAEF 同一口径）：
        # 改过内容的决定算新决定，同名不同内容不会互相顶掉。
        key = self._decision_key(str(decision))
        if key in self._consumed_decisions:
            return self._result(
                "build-control:resume",
                {
                    "ok": False,
                    "refused": True,
                    "reason": "这个决定已经被消费过了",
                },
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        self._consumed_decisions.add(key)
        record = self._round_for(spec_file)
        return self._result(
            "build-control:resume",
            {
                "ok": True,
                "run_id": (record or {}).get("run_id", ""),
                "decision": str(decision),
                "consumed": True,
            },
        )

    def build_control_decision_draft(
        self, *, spec_file: Path | str, out_file: Path | str
    ) -> MaefResult:
        """决定草案：绝不覆盖已存在的文件。"""
        guard = self._guard(
            "build_control_decision_draft",
            {"spec": spec_file, "out": out_file},
        )
        if guard is not None:
            return guard
        out = Path(out_file)
        if out.exists():
            return self._result(
                "build-control:decision-draft",
                {"ok": False, "reason": f"文件已存在，不覆盖：{out}"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(
                {"decision": "", "note": "离线替身生成的草案", "spec": str(spec_file)},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return self._result(
            "build-control:decision-draft", {"ok": True, "out": str(out)}
        )

    # -- 调试用 -----------------------------------------------------------

    def frozen_materials(self) -> dict[str, dict[str, str]]:
        """冻结下来的材料（自检与回归用）：原话与口径仍是两份。"""
        return dict(self._frozen)
