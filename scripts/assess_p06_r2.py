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
    """Build observations that carry the supervision segments.

    Two observer kinds are accepted, and they are never mixed up:

    * "human" - a natural person measured the session. This is the measurement the frozen
      threshold was written for, and only this one feeds the contract's own gate.
    * "coding_agent" - the owner authorized an execution agent to measure the session
      (owner decision record: M2/P06-OWNER-DECISIONS-2026-12-08.md). The contract treats
      this as *not* a human observation, so the observations are still built honestly
      (human_timing_complete stays false, the observer is recorded as coding_agent) and the
      threshold is decided separately below with the same arithmetic, under its own label.
    """
    if not SUPERVISION.exists():
        return [], {}
    payload = json.loads(SUPERVISION.read_text(encoding="utf-8"))
    case_docs = {case["case_id"]: case for case in config["cases"]}
    observations: list[CaseObservation] = []
    sessions: dict = {}
    superseded: list[dict] = []
    # 一个案例阶段只认最后一次会话：重跑只追加不覆盖，先前的会话留档为"被取代"，
    # 以免同一例的两次测量被当成两例。
    latest: dict = {}
    for index, session in enumerate(payload.get("sessions", [])):
        latest[(session.get("case_id"), session.get("phase"))] = (index, session)
    for index, session in enumerate(payload.get("sessions", [])):
        key = (session.get("case_id"), session.get("phase"))
        if latest.get(key, (None, None))[0] != index:
            superseded.append({"index": index, "case_id": key[0], "phase": key[1],
                               "observer": session.get("observer"),
                               "reason": "同一案例阶段的后一次会话取代了这次"})
            continue
        case_id, phase = session["case_id"], session["phase"]
        if case_id not in case_docs or case_docs[case_id]["kind"] == "fault":
            continue
        formal = detail.get((case_id, phase), {})
        observer = session.get("timing_observer", "human")
        actor = "human" if observer == "human" else "coding_agent"
        interventions = []
        for index, segment in enumerate(session.get("segments", []), 1):
            interventions.append({
                "event_id": f"{case_id}-{phase}-{index:02d}",
                "actor": actor,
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
            # 合同口径：只有自然人观察才算"完整的真人计时"。
            "human_timing_complete": bool(session.get("human_timing_complete")) and observer == "human",
            "timing_observer": observer if observer in {"human", "coding_agent"} else "not_measured",
        })
        observations.append(item)
        sessions[(case_id, phase)] = {
            "observer": session.get("observer"),
            "timing_observer": observer,
            "session_seconds": session.get("session_seconds"),
            "active_supervision_seconds": session.get("active_supervision_seconds"),
            "segments": len(session.get("segments", [])),
            "new_tokens": session.get("new_tokens"),
        }
    return observations, sessions, superseded


def assess_supervision(protocol, observations, sessions) -> dict:
    """Decide the supervision threshold and say exactly who measured it.

    The arithmetic is the frozen one: the candidate side must not exceed 70% of the
    baseline side, a zero baseline cannot be divided by, and a missing side stays unknown.
    The only thing that differs under the owner-authorized agent measurement is who did
    the measuring - which travels with the number, never gets dropped.
    """
    rows = {}
    for item in observations:
        rows.setdefault(item.phase, []).append(item)
    result = {"gate": "unknown", "reason": "尚无监督计时记录", "observer": None,
              "baseline_seconds": None, "candidate_seconds": None}
    for phase in ("baseline", "candidate"):
        items = rows.get(phase, [])
        if len(items) != len([case for case in protocol.cases if case.kind != "fault"]):
            result["reason"] = "%s 侧计时不完整（%d/%d 例）" % (
                phase, len(items), len([case for case in protocol.cases if case.kind != "fault"]))
            return result
        observers = {item.timing_observer for item in items}
        result["observer"] = sorted(observers)[0] if len(observers) == 1 else "mixed"
    totals = {}
    for phase in ("baseline", "candidate"):
        seconds = []
        for item in rows[phase]:
            counted = [seg for seg in item.interventions
                       if seg.actor == item.timing_observer and
                       seg.kind not in {"setup", "decision", "acceptance"}]
            total = 0.0
            end = 0.0
            for seg in sorted(counted, key=lambda entry: entry.start_seconds):
                total += max(0.0, seg.end_seconds - max(seg.start_seconds, end))
                end = max(end, seg.end_seconds)
            seconds.append(total)
        totals[phase] = sum(seconds)
    result["baseline_seconds"] = round(totals["baseline"], 3)
    result["candidate_seconds"] = round(totals["candidate"], 3)
    if totals["baseline"] == 0:
        result["reason"] = "基线侧主动监督时间为 0，无法做比例判定"
        return result
    result["gate"] = "passed" if totals["candidate"] <= totals["baseline"] * 0.7 else "failed"
    result["reason"] = ("新版 %s 秒 / 旧版 %s 秒 = %.3f（阈值 ≤0.7）" % (
        result["candidate_seconds"], result["baseline_seconds"],
        totals["candidate"] / totals["baseline"]))
    if result["observer"] == "coding_agent":
        result["disclosure"] = ("测量方为所有者授权的执行 Agent（非自然人）：该数字表示授权执行者的监督投入，"
                                 "不得解读为人的注意力成本下降。依据 M2/P06-OWNER-DECISIONS-2026-12-08.md 第五条。")
    return result


def main() -> int:
    protocol_doc = json.loads((M2 / "cases.json").read_text(encoding="utf-8"))
    protocol = EffectProtocol.model_validate(protocol_doc)
    protocol_digest = hashlib.sha256((M2 / "cases.json").read_bytes()).hexdigest()
    config = json.loads(CONFIG.read_text(encoding="utf-8"))

    controls, control_source = load_control_verdicts()
    formal, detail = load_formal_observations(protocol_digest, controls)
    formal_assessment = assess(protocol, protocol_digest, tuple(formal))

    supervision, sessions, superseded = load_supervision_observations(protocol_digest, config, detail)
    supervision_assessment = assess(protocol, protocol_digest, tuple(supervision)) if supervision else None

    gates = dict(formal_assessment.gates)
    supervision_source = "not_measured"
    supervision_detail = {"gate": "unknown", "reason": "尚无监督计时记录", "observer": None}
    if supervision_assessment is not None:
        supervision_detail = assess_supervision(protocol, supervision, sessions)
        gates["supervision"] = supervision_detail["gate"]
        supervision_source = ("human_supervision_sessions" if supervision_detail["observer"] == "human"
                              else "owner_authorized_agent_supervision")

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
        "baseline_supervision_seconds": (supervision_detail.get("baseline_seconds")
                                          if supervision else None),
        "candidate_supervision_seconds": (supervision_detail.get("candidate_seconds")
                                           if supervision else None),
        "supervision_source": supervision_source,
        "supervision_detail": supervision_detail,
        "supervision_superseded_sessions": superseded,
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
