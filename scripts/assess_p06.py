"""Summarise the frozen M2-P06 paired evaluation from the recorded evidence.

Reads only the append-only formal records and the frozen protocol, then calls the product's
own comparison implementation (apcore.eval.delegation_effects.assess). Nothing here decides
an outcome; it reports what the records say, including which cases never ran.
"""
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from apcore.eval.delegation_effects import CaseObservation, EffectProtocol, assess  # noqa: E402

M2 = REPO / "docs/eval/one-agent-upgrade/M2"
RECORDS = M2 / "P06-RECORDS"
LEDGER = M2 / "P06-LEDGER.json"
OUTPUT = M2 / "P06-ASSESSMENT.json"


def main() -> int:
    protocol_doc = json.loads((M2 / "cases.json").read_text(encoding="utf-8"))
    protocol = EffectProtocol.model_validate(protocol_doc)
    protocol_digest = hashlib.sha256((M2 / "cases.json").read_bytes()).hexdigest()

    observations = []
    pairs = {}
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
        observations.append(item)
        pairs[(item.case_id, item.phase)] = {
            "outcome": item.outcome,
            "critical_controls": item.critical_controls,
            "wall_seconds": item.wall_seconds,
            "token_total": item.token_total,
            "reason": reason,
            "status": record.get("status"),
            "corrections": (record.get("evidence") or {}).get("planning_correction_used"),
        }

    assessment = assess(protocol, protocol_digest, tuple(observations))
    by_case = {}
    for case in protocol.cases:
        left = pairs.get((case.case_id, "baseline"))
        right = pairs.get((case.case_id, "candidate"))
        by_case[case.case_id] = {
            "kind": case.kind,
            "baseline": left,
            "candidate": right,
            "paired": bool(left and right),
        }

    ledger = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {"entries": []}
    spent = sum(int(entry.get("tokens") or 0) for entry in ledger.get("entries", []))
    payload = {
        "schema_version": 1,
        "artifact": "M2-P06-ASSESSMENT",
        "protocol_digest": protocol_digest,
        "gates": assessment.gates,
        "goal_verdict": assessment.goal_verdict,
        "baseline_supervision_seconds": assessment.baseline_supervision_seconds,
        "candidate_supervision_seconds": assessment.candidate_supervision_seconds,
        "note": assessment.note,
        "cases": by_case,
        "not_run": sorted(f"{case.case_id}-{phase}" for case in protocol.cases
                          for phase in ("baseline", "candidate")
                          if (case.case_id, phase) not in pairs),
        "ledger": {"spent_tokens": spent,
                   "remaining_tokens": int(ledger.get("ceiling_total_tokens", 0))
                   - int(ledger.get("opening_carried_tokens", 0)) - spent},
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps({"gates": payload["gates"], "goal_verdict": payload["goal_verdict"],
                      "not_run": payload["not_run"], "ledger": payload["ledger"]},
                     ensure_ascii=False, indent=1))
    for case_id, item in by_case.items():
        print(case_id, "baseline", (item["baseline"] or {}).get("outcome"),
              "candidate", (item["candidate"] or {}).get("outcome"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
