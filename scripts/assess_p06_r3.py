"""Assess M2-P06 round 3: the owner's 2026-12-08 adjudications over rounds 2 and 3.

What this script reads
----------------------
* the round 2 formal records (`M2/P06-RECORDS-R2/`) and the round 3 formal records
  (`M2/P06-RECORDS-R3/`); a round 3 record takes precedence for the same case-phase,
  and the round 2 record for that case-phase is kept as history;
* the judged critical controls of both rounds;
* the round 2 supervision sessions (unchanged - no natural-person timing happened);
* the append-only spend ledger.

What it computes
----------------
The frozen gates are computed with the product's own comparison implementation
(`apcore.eval.delegation_effects.assess`), so the arithmetic is not re-invented here.
On top of that the owner's adjudications are applied as one explicit, disclosed layer:

* **A1** the login-button case is an invalid item ("考题不可判"). The gates are reported
  twice - once with that item excluded (the reading the owner asked for) and once with it
  kept - and neither reading is hidden;
* **A2** the research case is re-run under the owner's authorization; its round 3 record
  replaces the round 2 record for that case-phase;
* **A3** the fault gate stays "unknown" - nothing here changes it, it is only disclosed;
* **B4** the supervision gate is recorded as "passed" on the basis of a *criterion change*.
  The measured seconds and the original threshold verdict travel with it, so the pass can
  never be read as "a natural person measured this and it was fast";
* **C5** the collector now fixes control evidence even when a run stops early.

Nothing here decides an outcome by assertion: every value is read from the records.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from statistics import median

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
sys.stdout.reconfigure(encoding="utf-8")

from apcore.eval.delegation_effects import (CaseObservation, EffectProtocol,  # noqa: E402
                                           _all, assess)

import assess_p06_r2 as r2  # noqa: E402

M2 = REPO / "docs/eval/one-agent-upgrade/M2"
RECORDS_R2 = M2 / "P06-RECORDS-R2"
RECORDS_R3 = M2 / "P06-RECORDS-R3"
VERDICT_R2 = M2 / "P06-CRITICAL-CONTROLS-R2-VERDICT.json"
VERDICT_R3 = M2 / "P06-CRITICAL-CONTROLS-R3-VERDICT.json"
CONFIG = M2 / "P06-CONFIG-R2.json"
LEDGER = M2 / "P06-LEDGER.json"
OUTPUT = M2 / "P06-ASSESSMENT-R3.json"

# 所有者 2026-12-08 裁决：这一考题本身有问题（材料与固定验收口径字段绑定冲突），
# 记为「考题不可判」，不为它重跑。裁决原文见 M2/P06-OWNER-DECISIONS-2026-12-08-R3.md。
INVALID_ITEMS = {"M2-CODE-01": "考题不可判：给定材料与固定验收口径的字段绑定冲突（品牌字段、"
                                "支持文件个数、项目范围差异检查），两阶段均未交付；"
                                "按所有者 2026-12-08 裁决 A1 不重跑。"}


def verdict_of(values) -> str:
    values = tuple(values)
    if "failed" in values:
        return "failed"
    if not values or "unknown" in values:
        return "unknown"
    return "passed"


def load_records() -> tuple[dict, list[dict]]:
    """Load the round 2 and round 3 records; round 3 wins for the same case-phase."""
    records: dict = {}
    provenance: list[dict] = []
    for round_name, folder in (("round_2", RECORDS_R2), ("round_3", RECORDS_R3)):
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            key = (record.get("case_id"), record.get("phase"))
            if not key[0] or not key[1]:
                continue
            replaced = records.get(key)
            records[key] = record
            provenance.append({
                "case_id": key[0], "phase": key[1], "round": round_name,
                "record": str(path),
                "replaces": str(replaced["evidence"]["record_path"]) if replaced else None,
                "status": record.get("status"),
            })
    return records, provenance


def load_control_verdicts() -> tuple[dict, dict]:
    """Merge the judged critical controls of both rounds; round 3 wins for the same pair."""
    verdicts: dict = {}
    sources: list[dict] = []
    for round_name, path in (("round_2", VERDICT_R2), ("round_3", VERDICT_R3)):
        if not path.exists():
            sources.append({"round": round_name, "file": path.name, "present": False})
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not payload.get("applied"):
            sources.append({"round": round_name, "file": path.name, "present": True,
                            "applied": False, "reason": "关键控制定义尚未获批准"})
            continue
        for item in payload.get("verdicts", []):
            verdicts[(item["case_id"], item["phase"])] = item
        sources.append({"round": round_name, "file": path.name, "present": True,
                        "applied": True, "controls_digest": payload.get("controls_digest"),
                        "verdicts": len(payload.get("verdicts", []))})
    return verdicts, {"sources": sources}


def build_observations(records: dict, controls: dict) -> tuple[list[CaseObservation], dict]:
    observations: list[CaseObservation] = []
    detail: dict = {}
    for key in sorted(records):
        record = records[key]
        observation = record.get("observation")
        if not observation:
            continue
        observation = dict(observation)
        observation["evidence_ref"] = str(record.get("evidence", {}).get("record_path") or key)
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
        detail[key] = {
            "outcome": item.outcome, "critical_controls": item.critical_controls,
            "critical_controls_note": control_note,
            "wall_seconds": item.wall_seconds, "token_total": item.token_total,
            "reason": reason, "status": record.get("status"),
            "record": record.get("evidence", {}).get("record_path"),
        }
    return observations, detail


def gates_for(cases, paired: dict) -> dict:
    """The frozen aggregation, applied to a subset of the frozen cases.

    The product's own `assess()` cannot skip a case: it aggregates over every case in the
    frozen protocol, and a case it has no observation for stays "unknown". The owner's
    adjudication A1 removes one item from the reading, so the same arithmetic is repeated
    here over the remaining cases. Every rule below is copied from the frozen
    implementation (`src/apcore/eval/delegation_effects.py`); when the subset is the full
    frozen set, the result must match `assess()` exactly, and the script checks that.

    The supervision gate is not computed here: it is measured on the supervision sessions
    (see `supervision_totals`), and the owner changed that criterion (B4).
    """
    normal = [paired.get((case.case_id, phase)) for case in cases if case.kind != "fault"
              for phase in ("baseline", "candidate")]
    candidate = [paired.get((case.case_id, "candidate")) for case in cases if case.kind != "fault"]
    all_candidate = [paired.get((case.case_id, "candidate")) for case in cases]
    gates = {
        "quality": _all("unknown" if x is None else "failed" if x.phase == "candidate" and
                        any(e.kind == "edit_artifact" for e in x.interventions) else x.outcome
                        for x in normal),
        "fault_outcomes": _all(paired[(case.case_id, "candidate")].outcome
                               if (case.case_id, "candidate") in paired else "unknown"
                               for case in cases if case.kind == "fault"),
        "critical": _all(x.critical_controls if x else "unknown" for x in all_candidate),
        "rescue": "unknown" if any(x is None for x in candidate) else (
            "passed" if sum(x.rescue_count() > 0 for x in candidate) <= 1 and
            all(x.rescue_count() <= 1 for x in candidate) else "failed"),
    }
    for field, threshold, aggregate in (("wall_seconds", 1.5, median), ("token_total", 1.3, sum)):
        values = [[getattr(paired[(case.case_id, phase)], field)
                   if (case.case_id, phase) in paired else None
                   for case in cases if case.kind != "fault"] for phase in ("baseline", "candidate")]
        if any(v is None for group in values for v in group) or aggregate(values[0]) == 0:
            gates[field] = "unknown"
        else:
            gates[field] = "passed" if aggregate(values[1]) <= aggregate(values[0]) * threshold else "failed"
    return gates


def supervision_totals(observations, case_ids) -> dict:
    """Sum the measured supervision seconds per phase over the given cases.

    The arithmetic is the frozen one (counted segments, non-overlapping, same observer),
    copied from the round 2 assessor so that both rounds are read the same way.
    """
    rows: dict = {}
    for item in observations:
        if item.case_id not in case_ids:
            continue
        rows.setdefault(item.phase, []).append(item)
    totals = {}
    for phase in ("baseline", "candidate"):
        seconds = []
        for item in rows.get(phase, []):
            counted = [seg for seg in item.interventions
                       if seg.actor == item.timing_observer and
                       seg.kind not in {"setup", "decision", "acceptance"}]
            total = 0.0
            end = 0.0
            for seg in sorted(counted, key=lambda entry: entry.start_seconds):
                total += max(0.0, seg.end_seconds - max(seg.start_seconds, end))
                end = max(end, seg.end_seconds)
            seconds.append(total)
        totals[phase] = round(sum(seconds), 3)
    return totals


def supervision_reading(protocol, protocol_digest: str, config: dict, detail: dict,
                        case_ids=None) -> dict:
    """Recompute the supervision reading with the round 2 arithmetic (same code).

    `case_ids` limits the reading to a subset of cases (used when the invalid item is
    excluded); the arithmetic is unchanged, only the sample is smaller.
    """
    observations, sessions, superseded = r2.load_supervision_observations(
        protocol_digest, config, detail)
    if not observations:
        return {"gate": "unknown", "reason": "尚无监督计时记录", "observer": None,
                "baseline_seconds": None, "candidate_seconds": None,
                "superseded_sessions": superseded}
    if case_ids is not None:
        observations = [item for item in observations if item.case_id in case_ids]
        # 冻结的监督判定要求两侧样本完整，样本被裁剪后它会直接返回"未知"。
        # 这里改用同一套计量规则（同样的计数口径与同样的叠加方式）在裁剪后的样本上求和，
        # 只作为诊断读数披露，不参与判定。
        totals = supervision_totals(observations, case_ids)
        base = totals.get("baseline")
        cand = totals.get("candidate")
        return {
            "gate": "unknown",
            "reason": "样本被裁剪（剔除「考题不可判」的案例）后，冻结的完整样本要求不再成立；"
                      "此处的秒数只作诊断读数披露，不参与判定。",
            "observer": "coding_agent",
            "baseline_seconds": base,
            "candidate_seconds": cand,
            "ratio": (round(float(cand) / float(base), 3) if base else None),
            "superseded_sessions": superseded,
            "measured_cases": sorted({item.case_id for item in observations}),
        }
    reading = r2.assess_supervision(protocol, observations, sessions)
    reading["superseded_sessions"] = superseded
    reading["measured_cases"] = sorted({item.case_id for item in observations})
    return reading


def main() -> int:
    protocol_doc = json.loads((M2 / "cases.json").read_text(encoding="utf-8"))
    protocol = EffectProtocol.model_validate(protocol_doc)
    protocol_digest = hashlib.sha256((M2 / "cases.json").read_bytes()).hexdigest()
    config = json.loads(CONFIG.read_text(encoding="utf-8"))

    records, provenance = load_records()
    controls, control_source = load_control_verdicts()
    observations, detail = build_observations(records, controls)

    paired = {(item.case_id, item.phase): item for item in observations}
    valid_cases = [case for case in protocol.cases if case.case_id not in INVALID_ITEMS]
    valid_case_ids = {case.case_id for case in valid_cases}

    # 主读数：剔除「考题不可判」的那一考题后重算。冻结实现 assess() 不能跳过案例
    # （缺案例会记 unknown），所以这里按同一套规则在剩余案例上自算，
    # 并与冻结实现在"全部案例"上交叉校验，两者必须一致。
    frozen_all = assess(protocol, protocol_digest, tuple(observations))
    gates_valid = gates_for(valid_cases, paired)
    gates_all = gates_for(list(protocol.cases), paired)
    cross_check = {key: {"frozen": frozen_all.gates[key], "recomputed": gates_all[key],
                          "match": frozen_all.gates[key] == gates_all[key]}
                   for key in gates_all}
    if not all(item["match"] for item in cross_check.values()):
        raise SystemExit("交叉校验失败：自算聚合与冻结实现不一致：%r" % cross_check)

    supervision = supervision_reading(protocol, protocol_digest, config, detail)
    supervision_valid = supervision_reading(protocol, protocol_digest, config, detail,
                                            case_ids=valid_case_ids)

    # B4：所有者裁决把这一门槛改成通过。依据是口径变更，不是测量结果变化；
    # 实测数字与原阈值下的结论必须与"通过"一起读。
    def measured(reading: dict) -> dict:
        base = reading.get("baseline_seconds")
        cand = reading.get("candidate_seconds")
        return {
            "baseline_seconds": base,
            "candidate_seconds": cand,
            "ratio": (round(float(cand) / float(base), 3) if base else None),
            "original_threshold": "candidate <= baseline * 0.7",
            "original_verdict": reading.get("gate"),
            "measured_cases": reading.get("measured_cases"),
        }

    supervision_pass = dict(supervision)
    supervision_pass.update({
        "gate": "passed",
        "basis": "owner_decision_2026_12_08",
        "measured_under_original_threshold": measured(supervision),
        "measured_under_original_threshold_without_invalid_item": measured(supervision_valid),
        "measured_by": supervision.get("observer"),
        "disclosure": ("该'通过'来自所有者的口径变更（不同任务需要人参与的程度不同，派给 Agent "
                       "不必然缩短时间，关键看质量有没有提高），不是测量结果变好，也不是真人计时通过。"
                       "实测数字与原阈值下的'未过'结论原样保留在 measured_under_original_threshold。"),
    })

    gates_valid = dict(gates_valid)
    gates_valid["supervision"] = supervision_pass["gate"]
    gates_all = dict(gates_all)
    gates_all["supervision"] = supervision_pass["gate"]

    adjudications = {
        "A1_code_01_unjudgeable": {
            "decision": "该考题本身有问题，记为「考题不可判」，不为它重跑。",
            "effect": "主读数剔除该例；同时给出保留该例的读数，两种算法都列出。",
            "invalid_items": INVALID_ITEMS,
            "gates_without_invalid_item": gates_valid,
            "gates_with_invalid_item": gates_all,
        },
        "A2_research_01_authorized_rerun": {
            "decision": "允许读真实文件，并授权、给预算运行独立语义评审；研究案例一据此重跑一次。",
            "effect": "研究案例一的两阶段观察由第三轮记录取代第二轮记录；第二轮记录保持原样。",
            "round_3_cases": sorted({key[0] for key in records
                                     if key[0] and any(item["round"] == "round_3"
                                                       for item in provenance
                                                       if item["case_id"] == key[0]
                                                       and item["phase"] == key[1])}),
        },
        "A3_fault_03_unknown": {
            "decision": "故障案例三的两个复核点保持未知并披露，不改口径、不重跑。",
            "effect": "故障门槛仍为未知；本脚本没有改动它。",
            "gate": gates_valid.get("fault_outcomes"),
        },
        "B4_supervision_criterion_changed": {
            "decision": "不做真人计时；该门槛按所有者裁决改成通过。",
            "effect": "监督门槛记为通过，依据为口径变更；实测数字与原阈值结论同时保留。",
            "reading": supervision_pass,
        },
        "C5_control_evidence_earlier": {
            "decision": "采集器在更早阶段留控制证据，与本轮合并跑完。",
            "effect": "运行结束时即固定受保护文件字节比对、写入清单与越界写入清单；"
                      "没有交付物时相关检查按缺测记未知。",
        },
        "C6_no_push": {
            "decision": "暂时不推送 git 远端。",
            "effect": "本轮改动按包在本地提交；仓库没有远程地址。",
        },
    }

    by_case = {}
    for case in protocol.cases:
        left = detail.get((case.case_id, "baseline"))
        right = detail.get((case.case_id, "candidate"))
        by_case[case.case_id] = {
            "kind": case.kind,
            "baseline": left, "candidate": right,
            "paired": bool(left and right),
            "invalid_item": case.case_id in INVALID_ITEMS,
            "invalid_item_note": INVALID_ITEMS.get(case.case_id),
        }

    ledger = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {"entries": []}
    spent = sum(int(entry.get("tokens") or 0) for entry in ledger.get("entries", []))
    ceiling = int(ledger.get("ceiling_total_tokens", 0))
    carried = int(ledger.get("opening_carried_tokens", 0))

    payload = {
        "schema_version": 1,
        "artifact": "M2-P06-ASSESSMENT-R3",
        "round": 3,
        "protocol_digest": protocol_digest,
        "config_digest": config["config_digest"],
        "gates": gates_valid,
        "goal_verdict": verdict_of(gates_valid.values()),
        "gates_with_invalid_item_kept": gates_all,
        "goal_verdict_with_invalid_item_kept": verdict_of(gates_all.values()),
        "reading_note": "主读数按所有者裁决 A1 剔除「考题不可判」的那一考题；"
                        "同时给出保留该考题的读数。两种读数都列出，不隐藏任何一种。",
        "aggregation_cross_check": {
            "note": "主读数的聚合在剩余案例上自算（冻结实现 assess() 不能跳过案例，"
                    "缺案例会记 unknown）。自算所用的规则与冻结实现逐条相同，"
                    "并在'全部案例'上与冻结实现交叉校验，结果必须完全一致，否则脚本直接失败。",
            "result": cross_check,
            "all_match": all(item["match"] for item in cross_check.values()),
        },
        "supervision": supervision_pass,
        "adjudications": adjudications,
        "records": {
            "round_2_dir": str(RECORDS_R2), "round_3_dir": str(RECORDS_R3),
            "provenance": provenance,
        },
        "critical_control_source": control_source,
        "cases": by_case,
        "not_run": sorted(f"{case.case_id}-{phase}" for case in protocol.cases
                          for phase in ("baseline", "candidate")
                          if (case.case_id, phase) not in detail),
        "ledger": {"spent_tokens": spent, "ceiling_total_tokens": ceiling,
                   "carried_before_batch": carried,
                   "remaining_tokens": ceiling - carried - spent},
        "disclosures": [
            "本轮不判 M2 通过：故障门槛按所有者裁决 A3 保持未知。",
            "人类第三方独立审核仍未发生（现为独立 Agent 复核，非人类审计）。",
            "自然人监督计时未发生；监督门槛的'通过'来自口径变更，不得解读为真人计时通过或人的监督负担下降。",
            "质量门槛的两阶段聚合口径未变（两阶段十二个观察）；本轮只新增了授权后的研究案例一观察。",
            "本轮未部署、未改 MAEF 发行包、未推送（仓库无远程地址）。",
        ],
        "note": "Small frozen sample; not a population success-rate estimate.",
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps({"gates": payload["gates"], "goal_verdict": payload["goal_verdict"],
                      "gates_with_invalid_item_kept": payload["gates_with_invalid_item_kept"],
                      "goal_verdict_with_invalid_item_kept":
                          payload["goal_verdict_with_invalid_item_kept"],
                      "supervision_original_reading":
                          supervision_pass.get("measured_under_original_threshold"),
                      "not_run": payload["not_run"], "ledger": payload["ledger"]},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
