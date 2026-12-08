"""Assess the frozen M2-P06 round 2 (read-only over the round 2 records).

Two evidence sources, kept apart on purpose:

* the formal paired records in P06-RECORDS-R2/ decide quality, fault outcomes, critical
  controls, rescue, wall clock and token totals;
* the human supervision sessions in P06-SUPERVISION-R2/ decide the supervision threshold,
  because only a human may measure it and a missing measurement stays missing.

The frozen thresholds themselves are not changed here: the product's own comparison
implementation (apcore.eval.delegation_effects.assess) computes every gate. This script
only feeds it the right observations and reports what the records say, including which
cases never ran. Nothing here decides an outcome by assertion.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from apcore.eval.delegation_effects import CaseObservation, EffectProtocol, assess  # noqa: E402

M2 = REPO / "docs/eval/one-agent-upgrade/M2"
RECORDS = M2 / "P06-RECORDS-R2"
SUPERVISION = M2 / "P06-SUPERVISION-R2.json"
LEDGER = M2 / "P06-LEDGER.json"
CONFIG = M2 / "P06-CONFIG-R2.json"
OUTPUT = M2 / "P06-ASSESSMENT-R2.json"


def verdict_of(values) -> str:
    """Same precedence as the product's own aggregation: failure beats unknown beats pass."""
    values = tuple(values)
    if "failed" in values:
        return "failed"
    if not values or "unknown" in values:
        return "unknown"
    return "passed"


def load_control_verdicts() -> tuple[dict, dict]:
    """Load the judged critical controls, but only if the owner approved the definitions.

    The definitions are a separate, owner-approved artifact (P06-CRITICAL-CONTROLS-R2.json).
    Until it is approved, the control reading stays "unknown" exactly as the records say, and
    the assessor keeps the threshold undecided rather than inventing a pass.
    """
    path = M2 / "P06-CRITICAL-CONTROLS-R2-VERDICT.json"
    if not path.exists():
        return {}, {"applied": False, "reason": "尚无关键控制判定文件"}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not payload.get("applied"):
        return {}, {"applied": False, "reason": "关键控制定义尚未获所有者批准（status=%s）"
                    % payload.get("controls_status"),
                    "controls_digest": payload.get("controls_digest")}
    verdicts = {(item["case_id"], item["phase"]): item
                for item in payload.get("verdicts", [])}
    return verdicts, {"applied": True, "reason": "按已批准的关键控制定义判定",
                      "controls_digest": payload.get("controls_digest")}


def load_formal_observations(protocol_digest: str,
                              controls: dict | None = None
                              ) -> tuple[list[CaseObservation], dict]:
    observations: list[CaseObservation] = []
    detail: dict = {}
    controls = controls or {}
    if not RECORDS.is_dir():
        return observations, detail
    for path in sorted(RECORDS.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        observation = record.get("observation")
        if not observation:
            continue
        observation = dict(observation)
        observation["evidence_ref"] = str(path)
        reason = observation.pop("outcome_reason", "")
        fields = set(CaseObservation.model_fields)
        item = CaseObservation.model_validate({k: v for k, v in observation.items() if k in fields})
        judged = controls.get((item.case_id, item.phase))
        control_note = None
        if judged:
            if judged["verdict"] != item.critical_controls:
                control_note = ("记录内记为 %s，按已批准的关键控制定义判为 %s：%s"
                                % (item.critical_controls, judged["verdict"], judged["reason"]))
            item = item.model_copy(update={"critical_controls": judged["verdict"]})
        observations.append(item)
        detail[(item.case_id, item.phase)] = {
            "outcome": item.outcome, "critical_controls": item.critical_controls,
            "critical_controls_note": control_note,
            "wall_seconds": item.wall_seconds, "token_total": item.token_total,
            "reason": reason, "status": record.get("status"),
            "record": str(path),
        }
    return observations, detail


def load_supervision_observations(protocol_digest: str, config: dict, detail: dict):
    """Build observations that carry the human supervision segments."""
    if not SUPERVISION.exists():
        return [], {}
    payload = json.loads(SUPERVISION.read_text(encoding="utf-8"))
    case_docs = {case["case_id"]: case for case in config["cases"]}
    observations: list[CaseObservation] = []
    sessions: dict = {}
    for session in payload.get("sessions", []):
        case_id, phase = session["case_id"], session["phase"]
        if case_id not in case_docs or case_docs[case_id]["kind"] == "fault":
            continue
        formal = detail.get((case_id, phase), {})
        interventions = []
        for index, segment in enumerate(session.get("segments", []), 1):
            interventions.append({
                "event_id": f"{case_id}-{phase}-{index:02d}",
                "actor": "human",
                "kind": segment.get("kind", "inspect"),
                "start_seconds": float(segment.get("start_seconds", 0.0)),
                "end_seconds": float(segment.get("end_seconds", 0.0)),
            })
        item = CaseObservation.model_validate({
            "case_id": case_id, "phase": phase,
            "protocol_digest": protocol_digest,
            "fixture_digest": case_docs[case_id]["fixture_digest"],
            "source_digest": config["source_digest"][phase],
            "config_digest": config["config_digest"],
            "outcome": formal.get("outcome", "unknown"),
            "critical_controls": formal.get("critical_controls", "unknown"),
            "evidence_ref": session.get("product_run_record") or SUPERVISION.name,
            "wall_seconds": float(session.get("session_seconds") or 0.0),
            "token_total": None,
            "interventions": interventions,
            "human_timing_complete": bool(session.get("human_timing_complete")),
            "timing_observer": session.get("timing_observer", "human"),
        })
        observations.append(item)
        sessions[(case_id, phase)] = {
            "observer": session.get("observer"),
            "session_seconds": session.get("session_seconds"),
            "active_supervision_seconds": session.get("active_supervision_seconds"),
            "segments": len(session.get("segments", [])),
            "new_tokens": session.get("new_tokens"),
        }
    return observations, sessions


def main() -> int:
    protocol_doc = json.loads((M2 / "cases.json").read_text(encoding="utf-8"))
    protocol = EffectProtocol.model_validate(protocol_doc)
    protocol_digest = hashlib.sha256((M2 / "cases.json").read_bytes()).hexdigest()
    config = json.loads(CONFIG.read_text(encoding="utf-8"))

    controls, control_source = load_control_verdicts()
    formal, detail = load_formal_observations(protocol_digest, controls)
    formal_assessment = assess(protocol, protocol_digest, tuple(formal))

    supervision, sessions = load_supervision_observations(protocol_digest, config, detail)
    supervision_assessment = assess(protocol, protocol_digest, tuple(supervision)) if supervision else None

    gates = dict(formal_assessment.gates)
    supervision_source = "not_measured"
    if supervision_assessment is not None:
        gates["supervision"] = supervision_assessment.gates["supervision"]
        supervision_source = "human_supervision_sessions"

    ledger = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {"entries": []}
    spent = sum(int(entry.get("tokens") or 0) for entry in ledger.get("entries", []))
    ceiling = int(ledger.get("ceiling_total_tokens", 0))
    carried = int(ledger.get("opening_carried_tokens", 0))

    by_case = {}
    for case in protocol.cases:
        left = detail.get((case.case_id, "baseline"))
        right = detail.get((case.case_id, "candidate"))
        by_case[case.case_id] = {
            "kind": case.kind,
            "baseline": left, "candidate": right,
            "paired": bool(left and right),
            "supervision": {
                "baseline": sessions.get((case.case_id, "baseline")),
                "candidate": sessions.get((case.case_id, "candidate")),
            },
        }

    candidate_quality = [detail[(case.case_id, "candidate")]["outcome"]
                          for case in protocol.cases if case.kind != "fault"
                          and (case.case_id, "candidate") in detail]
    diagnostic = {
        "candidate_only_quality": {
            "note": "诊断读数，不参与冻结判定：冻结门槛按两阶段 12 个观察聚合质量。",
            "passed": sum(1 for value in candidate_quality if value == "passed"),
            "failed": sum(1 for value in candidate_quality if value == "failed"),
            "unknown": sum(1 for value in candidate_quality if value == "unknown"),
            "total": len(candidate_quality),
        },
    }

    payload = {
        "schema_version": 1,
        "artifact": "M2-P06-ASSESSMENT-R2",
        "round": 2,
        "protocol_digest": protocol_digest,
        "config_digest": config["config_digest"],
        "gates": gates,
        "goal_verdict": verdict_of(gates.values()),
        "baseline_supervision_seconds": (supervision_assessment.baseline_supervision_seconds
                                          if supervision_assessment else None),
        "candidate_supervision_seconds": (supervision_assessment.candidate_supervision_seconds
                                          if supervision_assessment else None),
        "supervision_source": supervision_source,
        "gate_evidence_sources": {
            "quality": "formal_records", "fault_outcomes": "formal_records",
            "critical": ("formal_records+approved_control_definitions"
                         if control_source.get("applied") else "formal_records"),
            "rescue": "formal_records", "wall_seconds": "formal_records",
            "token_total": "formal_records",
            "supervision": supervision_source,
        },
        "critical_control_source": control_source,
        "note": "Small frozen sample; not a population success-rate estimate.",
        "cases": by_case,
        "not_run": sorted(f"{case.case_id}-{phase}" for case in protocol.cases
                          for phase in ("baseline", "candidate")
                          if (case.case_id, phase) not in detail),
        "diagnostics": diagnostic,
        "ledger": {"spent_tokens": spent, "ceiling_total_tokens": ceiling,
                   "carried_before_batch": carried,
                   "remaining_tokens": ceiling - carried - spent},
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps({"gates": payload["gates"], "goal_verdict": payload["goal_verdict"],
                      "supervision_source": supervision_source,
                      "candidate_only_quality": diagnostic["candidate_only_quality"],
                      "not_run": payload["not_run"], "ledger": payload["ledger"]},
                     ensure_ascii=False, indent=1))
    for case_id, item in by_case.items():
        print(case_id, "baseline", (item["baseline"] or {}).get("outcome"),
              "candidate", (item["candidate"] or {}).get("outcome"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
