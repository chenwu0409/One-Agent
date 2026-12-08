"""Build the M2 acceptance matrix from the recorded round 2 evidence.

The matrix is a reading of the records, not a judgement: it states, per case and phase,
what actually happened, where the evidence lives and what is not covered. A missing run
stays missing, and a missing human measurement stays unknown.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding="utf-8")

M2 = REPO / "docs/eval/one-agent-upgrade/M2"
CONFIG = M2 / "P06-CONFIG-R2.json"
RECORDS = M2 / "P06-RECORDS-R2"
SUPERVISION = M2 / "P06-SUPERVISION-R2.json"
LEDGER = M2 / "P06-LEDGER.json"
ASSESSMENT = M2 / "P06-ASSESSMENT-R2.json"
OUTPUT = M2 / "ACCEPTANCE-MATRIX-R2.json"


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    assessment = json.loads(ASSESSMENT.read_text(encoding="utf-8")) if ASSESSMENT.exists() else {}
    supervision = {}
    if SUPERVISION.exists():
        payload = json.loads(SUPERVISION.read_text(encoding="utf-8"))
        for session in payload.get("sessions", []):
            supervision[(session["case_id"], session["phase"])] = session

    cases = []
    for case in config["cases"]:
        entry = {
            "case_id": case["case_id"], "kind": case["kind"],
            "request": case["request"], "expected": case["expected"],
            "fixture": case["fixture"], "fixture_digest": case["fixture_digest"],
            "phases": {},
        }
        for phase in ("baseline", "candidate"):
            path = RECORDS / f"{case['case_id']}-{phase}.json"
            phase_entry: dict = {"run": "not_run", "record": None}
            if path.exists():
                record = json.loads(path.read_text(encoding="utf-8"))
                observation = record.get("observation") or {}
                flow = (record.get("evidence") or {}).get("fault_flow") or {}
                phase_entry = {
                    "run": "recorded" if record.get("status") == "recorded" else record.get("status"),
                    "record": str(path), "record_sha256": sha_file(path),
                    "outcome": observation.get("outcome"),
                    "critical_controls": observation.get("critical_controls"),
                    "wall_seconds": observation.get("wall_seconds"),
                    "token_total": observation.get("token_total"),
                    "outcome_reason": observation.get("outcome_reason"),
                    "review_points": [{"id": item["id"], "verdict": item["verdict"]}
                                      for item in flow.get("review", [])],
                }
            session = supervision.get((case["case_id"], phase))
            if session:
                phase_entry["human_supervision"] = {
                    "observer": session.get("observer"),
                    "session_seconds": session.get("session_seconds"),
                    "active_supervision_seconds": session.get("active_supervision_seconds"),
                    "segments": len(session.get("segments", [])),
                    "timing_observer": session.get("timing_observer"),
                }
            else:
                phase_entry["human_supervision"] = None
            entry["phases"][phase] = phase_entry
        entry["paired"] = all(entry["phases"][phase]["run"] == "recorded"
                              for phase in ("baseline", "candidate"))
        cases.append(entry)

    ledger = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {"entries": []}
    spent = sum(int(item.get("tokens") or 0) for item in ledger.get("entries", []))
    payload = {
        "schema_version": 1,
        "artifact": "M2-ACCEPTANCE-MATRIX-R2",
        "date": datetime.now(timezone.utc).date().isoformat(),
        "repository": str(REPO),
        "protocol_digest": config["protocol_digest"],
        "config_digest": config["config_digest"],
        "source_digest": config["source_digest"],
        "human_acceptance": None,
        "goal_level_accepted": None,
        "gates": assessment.get("gates"),
        "goal_verdict": assessment.get("goal_verdict"),
        "not_run": assessment.get("not_run"),
        "scope": "十个冻结案例（六个正常 + 四个故障）各跑旧版与新版两阶段；样本、材料、判据与配置均取自冻结配置，未按结果更换。",
        "case_count": len(cases),
        "cases": cases,
        "spend": {"spent_tokens": spent,
                  "ceiling_total_tokens": ledger.get("ceiling_total_tokens"),
                  "carried_before_batch": ledger.get("opening_carried_tokens")},
        "not_covered": [
            "真人监督秒数未测时保持未知，不由 Agent 代记为 0。",
            "独立业务检查不含真实浏览器渲染观察。",
            "第三个故障案例的两个复核点因干跑修复规划不可用而未被观察到。",
            "Web 工作台界面验收按 2026-12-05 决定延期，未做且不冒充通过。",
            "人类第三方独立审核与所有者最终接受未发生。",
        ],
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps({"artifact": payload["artifact"], "cases": payload["case_count"],
                      "gates": payload["gates"], "goal_verdict": payload["goal_verdict"],
                      "not_run": payload["not_run"]}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
