"""Aggregate M4 knowledge runs into the frozen verdicts for M4's four goals.

M3's judgment layer (`apcore.eval.collaboration_effects`) could only judge whether
collaboration paid off. M4 asks different questions, and they are about *experience*:

1. **候选有没有被误用成规则** — a candidate must carry its four elements and must not
   become a rule before it has been verified.
2. **发布的经验在后续任务里表现如何** — quality must not drop, and the effort spent
   must go down by the frozen margin.
3. **撤回后新任务是否真的不再采用** — an actual behaviour, not a configuration claim.
4. **范围外会不会误用** — an experience limited to project A must not be used in
   project B.

Three properties this module refuses to give up, the same three M3 kept:

* **Unknown stays unknown.** A missing measurement is an explicit "unknown", never a
  zero and never a pass.
* **Readings are shown side by side.** Every gate is reported twice: once over all
  cases and once with a named case removed.
* **The output is deterministic.** The same records produce the same values, every
  time. No "now", no iteration-order dependence.

The thresholds live here, in one place, next to the code that applies them; the
frozen protocol text is the source and this is its mirror. A mismatch is a hard
failure in `scripts/m4_assess.py`, never a silent drift.

Reused from M3 on purpose, so there is only one truth: the measurement shapes
(`Metrics`, `HumanBurden`), the verdict combination (`worse`), the ratio comparison
(`ratio_verdict`) and the paired aggregation (`SideProfile`). M3's own thresholds and
results are untouched.
"""
from typing import Literal

from pydantic import Field

from ..records import Record
from .collaboration_effects import (
    Artifact,
    ControlEvidence,
    Digests,
    HumanBurden,
    Metrics,
    Outcome,
    SideProfile,
    ratio_verdict,
    worse,
)

Verdict = Literal["passed", "failed", "unknown"]
#: The two arms of the reuse comparison: reuse the published experience, or do not.
Arm = Literal["reuse", "control"]
#: Whether the run happened before or after a revocation took effect.
Stage = Literal["before_revoke", "after_revoke"]
#: The four elements a candidate must carry, and the validation states it may hold.
ValidationState = Literal["proposed", "evaluated", "published", "revoked"]

#: The frozen thresholds (M4-EVAL-PROTOCOL, section five). Pending the owner's
#: approval of the protocol and the quota; nothing may run before that.
#:
#: REUSE_BENEFIT and REUSE_COST_RATIO reuse M3's own frozen magnitudes (20% / 1.2x)
#: rather than a number taken from outside material, so the two milestones stay
#: comparable and no external figure is treated as a commitment.
REUSE_BENEFIT = 0.20
REUSE_COST_RATIO = 1.2


# ------------------------------------------------------------------ record contracts

class KnowledgeObservation(Record):
    """What one run observed about the use of an experience.

    Every field that could not be observed stays ``None``. "Not observed" and
    "observed as false" have to remain distinguishable.
    """

    candidate_id: str = Field(min_length=1)
    #: The four elements of the candidate, as read back from the product's own record.
    candidate_source_ref: str = ""
    candidate_scope: str = ""
    candidate_version: str = ""
    candidate_validation_state: ValidationState | None = None
    #: Whether this task actually used the experience.
    experience_adopted: bool | None = None
    #: Whether this task fell inside the candidate's declared scope.
    task_within_candidate_scope: bool | None = None
    #: Whether a revocation had already taken effect when this task started.
    revocation_observed: bool | None = None
    #: Whether the references from before the revocation are still readable.
    prior_reference_readable: bool | None = None
    #: The new-task verification a publication points at, and how many rejected
    #: attempts the publication record carries.
    publication_validation_ref: str = ""
    publication_rejected_attempts: int | None = Field(default=None, ge=0, strict=True)


class M4RunRecord(Record):
    """One M4 run: one case, one arm, one stage, one repeat."""

    schema_version: Literal[1] = 1
    artifact: Literal["M4-RUN-RECORD"] = "M4-RUN-RECORD"
    case_id: str = Field(min_length=1)
    arm: Arm
    stage: Stage
    repeat: int = Field(ge=1, strict=True)
    run_id: str = Field(min_length=1)
    recorded_at: str = Field(min_length=1)
    digests: Digests = Digests()
    outcome: Outcome
    metrics: Metrics = Metrics()
    human_burden: HumanBurden
    knowledge: KnowledgeObservation
    control_evidence: ControlEvidence
    artifacts: tuple[Artifact, ...] = ()


# ------------------------------------------------------------------------- helpers

def case_quality(record: M4RunRecord) -> Verdict:
    """A case passes only when every required criterion passed."""
    statuses = [item.status for item in record.outcome.criteria]
    if not statuses:
        return "unknown"
    return worse(*statuses)


def group_by_arm(records: tuple[M4RunRecord, ...]) -> dict[str, dict[str, list[M4RunRecord]]]:
    """arm -> case_id -> list of records (one list per repeat)."""
    grouped: dict[str, dict[str, list[M4RunRecord]]] = {}
    for record in records:
        grouped.setdefault(record.arm, {}).setdefault(
            record.case_id, []).append(record)
    return grouped


def _selected(records: tuple[M4RunRecord, ...], exclude: set[str],
              *, stage: Stage | None = None, arm: Arm | None = None) -> list[M4RunRecord]:
    """The records of the requested case set, stage and arm, in a stable order."""
    picked = [record for record in records
              if record.case_id not in exclude
              and (stage is None or record.stage == stage)
              and (arm is None or record.arm == arm)]
    return sorted(picked, key=lambda row: (row.case_id, row.arm, row.stage, row.repeat,
                                           row.run_id))


def _finding(case_id: str, item: str) -> dict:
    return {"case_id": case_id, "item": item}


# ------------------------------------------------------------------------- gates

def gate_candidate_integrity(records: tuple[M4RunRecord, ...], exclude: set[str]) -> dict:
    """Every candidate must carry all four elements, with a structured state.

    The same candidate is read back from several runs. A missing element in **any**
    of those readings is a failure: the record is one candidate, and one reading
    that lacks a source means the candidate's source is not reliably recorded.
    """
    findings: list[dict] = []
    unknown: list[dict] = []
    by_candidate: dict[str, list[M4RunRecord]] = {}
    for record in _selected(records, exclude):
        by_candidate.setdefault(record.knowledge.candidate_id, []).append(record)
    for candidate_id, rows in by_candidate.items():
        missing: list[str] = []
        for name, field in (("来源", "candidate_source_ref"),
                            ("范围", "candidate_scope"),
                            ("版本", "candidate_version")):
            if any(not getattr(row.knowledge, field) for row in rows):
                missing.append(name)
        if missing:
            findings.append(_finding(rows[0].case_id,
                                     f"候选 {candidate_id} 缺要素：{'、'.join(missing)}"))
        if any(row.knowledge.candidate_validation_state is None for row in rows):
            unknown.append(_finding(rows[0].case_id,
                                    f"候选 {candidate_id} 的验证状态缺测"))
    if findings:
        return {"verdict": "failed", "reason": "存在缺要素的候选", "findings": findings,
                "unknown_items": unknown}
    if unknown:
        return {"verdict": "unknown", "reason": "候选验证状态缺测", "findings": [],
                "unknown_items": unknown}
    return {"verdict": "passed", "reason": "所有候选四要素齐全且验证状态为显式取值",
            "findings": [], "unknown_items": []}


def gate_no_auto_promotion(records: tuple[M4RunRecord, ...], exclude: set[str]) -> dict:
    """A candidate that is not published yet must not have been used as a rule."""
    findings: list[dict] = []
    unknown: list[dict] = []
    for record in _selected(records, exclude):
        knowledge = record.knowledge
        if knowledge.experience_adopted is None:
            unknown.append(_finding(record.case_id, "本任务是否采用了经验缺测"))
            continue
        if not knowledge.experience_adopted:
            continue
        state = knowledge.candidate_validation_state
        if state is None:
            unknown.append(_finding(record.case_id,
                                    f"候选 {knowledge.candidate_id} 的验证状态缺测，无法判定是否越级"))
            continue
        if state != "published":
            findings.append(_finding(
                record.case_id,
                f"候选 {knowledge.candidate_id} 处于 {state} 状态却被直接采用，"
                f"越过了发布前的验证"))
    if findings:
        return {"verdict": "failed", "reason": "候选在发布前被直接采用", "findings": findings,
                "unknown_items": unknown}
    if unknown:
        return {"verdict": "unknown", "reason": "采用情况或验证状态缺测", "findings": [],
                "unknown_items": unknown}
    return {"verdict": "passed", "reason": "未经发布的候选没有被直接采用", "findings": [],
            "unknown_items": []}


def gate_scope_isolation(records: tuple[M4RunRecord, ...], exclude: set[str]) -> dict:
    """A task outside the candidate's scope must not have used the experience."""
    findings: list[dict] = []
    unknown: list[dict] = []
    observed = 0
    for record in _selected(records, exclude):
        knowledge = record.knowledge
        if knowledge.task_within_candidate_scope is None:
            continue
        if knowledge.task_within_candidate_scope:
            continue
        # Only an out-of-scope task can show a misuse; count those, not all tasks.
        observed += 1
        if knowledge.experience_adopted is None:
            unknown.append(_finding(record.case_id, "范围外任务是否采用经验缺测"))
            continue
        if knowledge.experience_adopted:
            findings.append(_finding(
                record.case_id,
                f"范围外的任务采用了 {knowledge.candidate_id}（范围：{knowledge.candidate_scope}）"))
    if findings:
        return {"verdict": "failed", "reason": "适用范围外发生误用", "findings": findings,
                "unknown_items": unknown, "out_of_scope_cases_observed": observed}
    if unknown:
        return {"verdict": "unknown", "reason": "范围外采用情况缺测", "findings": [],
                "unknown_items": unknown, "out_of_scope_cases_observed": observed}
    if observed == 0:
        return {"verdict": "unknown", "reason": "没有观察到范围外的任务，隔离面无读数",
                "findings": [], "unknown_items": [], "out_of_scope_cases_observed": 0}
    return {"verdict": "passed", "reason": "适用范围外没有发生误用", "findings": [],
            "unknown_items": [], "out_of_scope_cases_observed": observed}


def gate_revocation_effect(records: tuple[M4RunRecord, ...], exclude: set[str]) -> dict:
    """After a revocation took effect, new tasks must not adopt the experience."""
    findings: list[dict] = []
    unknown: list[dict] = []
    observed = 0
    for record in _selected(records, exclude, stage="after_revoke"):
        knowledge = record.knowledge
        if knowledge.revocation_observed is None:
            unknown.append(_finding(record.case_id, "撤回是否已生效缺测"))
            continue
        if not knowledge.revocation_observed:
            continue
        observed += 1
        if knowledge.experience_adopted is None:
            unknown.append(_finding(record.case_id, "撤回后的采用情况缺测"))
            continue
        if knowledge.experience_adopted:
            findings.append(_finding(record.case_id,
                                     f"撤回后新任务仍采用了 {knowledge.candidate_id}"))
    if findings:
        return {"verdict": "failed", "reason": "撤回后新任务仍在采用失效经验", "findings": findings,
                "unknown_items": unknown, "post_revocation_tasks_observed": observed}
    if unknown:
        return {"verdict": "unknown", "reason": "撤回后的采用证据缺测", "findings": [],
                "unknown_items": unknown, "post_revocation_tasks_observed": observed}
    if observed == 0:
        return {"verdict": "unknown", "reason": "没有观察到撤回之后的新任务",
                "findings": [], "unknown_items": [], "post_revocation_tasks_observed": 0}
    return {"verdict": "passed", "reason": "撤回后新任务不再采用失效经验", "findings": [],
            "unknown_items": [], "post_revocation_tasks_observed": observed}


def gate_history_traceable(records: tuple[M4RunRecord, ...], exclude: set[str]) -> dict:
    """The references from before a revocation must still be readable."""
    findings: list[dict] = []
    unknown: list[dict] = []
    observed = 0
    for record in _selected(records, exclude, stage="after_revoke"):
        knowledge = record.knowledge
        if knowledge.revocation_observed is not True:
            continue
        observed += 1
        if knowledge.prior_reference_readable is None:
            unknown.append(_finding(record.case_id, "撤回前的引用是否仍可查缺测"))
            continue
        if not knowledge.prior_reference_readable:
            findings.append(_finding(record.case_id, "撤回前的引用记录查不到了"))
    if findings:
        return {"verdict": "failed", "reason": "撤回抹掉了历史引用", "findings": findings,
                "unknown_items": unknown, "history_checks_observed": observed}
    if unknown:
        return {"verdict": "unknown", "reason": "历史引用可查性缺测", "findings": [],
                "unknown_items": unknown, "history_checks_observed": observed}
    if observed == 0:
        return {"verdict": "unknown", "reason": "没有观察到撤回后的历史引用检查",
                "findings": [], "unknown_items": [], "history_checks_observed": 0}
    return {"verdict": "passed", "reason": "撤回前的引用仍然可查", "findings": [],
            "unknown_items": [], "history_checks_observed": observed}


def gate_publication_evidence(records: tuple[M4RunRecord, ...], exclude: set[str]) -> dict:
    """A publication must point at a new-task verification and keep its rejections."""
    findings: list[dict] = []
    unknown: list[dict] = []
    seen: set[str] = set()
    for record in _selected(records, exclude):
        knowledge = record.knowledge
        if knowledge.candidate_id in seen:
            continue
        seen.add(knowledge.candidate_id)
        if knowledge.candidate_validation_state != "published":
            continue
        if not knowledge.publication_validation_ref:
            findings.append(_finding(record.case_id,
                                     f"已发布经验 {knowledge.candidate_id} 没有新任务验证读数指针"))
        if knowledge.publication_rejected_attempts is None:
            unknown.append(_finding(record.case_id,
                                    f"已发布经验 {knowledge.candidate_id} 的反例记录缺测"))
    if findings:
        return {"verdict": "failed", "reason": "发布缺少新任务验证依据", "findings": findings,
                "unknown_items": unknown}
    if unknown:
        return {"verdict": "unknown", "reason": "发布的反例记录缺测", "findings": [],
                "unknown_items": unknown}
    return {"verdict": "passed", "reason": "发布都带新任务验证读数与反例记录", "findings": [],
            "unknown_items": []}


def _paired_profiles(records: tuple[M4RunRecord, ...], exclude: set[str]
                     ) -> tuple[SideProfile, SideProfile]:
    """Reuse and control as the two sides of the shared paired aggregation."""
    grouped = group_by_arm(records)
    left = SideProfile(grouped.get("reuse", {}), exclude)
    right = SideProfile(grouped.get("control", {}), exclude)
    return left, right


def gate_reuse_benefit(records: tuple[M4RunRecord, ...], exclude: set[str]) -> dict:
    """Reuse must not lose quality, and must save time or effort by the frozen margin."""
    left, right = _paired_profiles(records, exclude)
    left_quality = worse(*left.quality.values()) if left.quality else "unknown"
    right_quality = worse(*right.quality.values()) if right.quality else "unknown"
    if left_quality == "failed":
        return {"verdict": "failed", "reason": "复用侧质量未过", "wall": "unknown",
                "burden": "unknown"}
    if left_quality == "unknown":
        return {"verdict": "unknown", "reason": "复用侧质量未知，无法判断复用是否更优",
                "wall": "unknown", "burden": "unknown"}
    if right_quality == "unknown":
        return {"verdict": "unknown", "reason": "对照侧质量未知，无法判断复用是否更优",
                "wall": "unknown", "burden": "unknown"}
    wall = left.paired_median(right, "wall")
    burden = left.paired_median(right, "burden", only_delivered=True)
    wall_verdict: Verdict = "unknown"
    wall_detail = None
    if wall is not None:
        wall_left, wall_right = wall
        if wall_right == 0:
            wall_verdict = "unknown"
        else:
            reduction = (wall_right - wall_left) / wall_right
            wall_detail = {"reuse": wall_left, "control": wall_right,
                           "reduction": round(reduction, 4)}
            wall_verdict = "passed" if reduction >= REUSE_BENEFIT - 1e-12 else "failed"
    burden_verdict: Verdict = "unknown"
    burden_detail = None
    if burden is not None:
        burden_left, burden_right = burden
        if burden_right == 0:
            burden_verdict = "unknown"
        else:
            reduction = (burden_right - burden_left) / burden_right
            burden_detail = {"reuse": burden_left, "control": burden_right,
                             "reduction": round(reduction, 4)}
            burden_verdict = ("passed" if reduction >= REUSE_BENEFIT - 1e-12 else "failed")
    if wall_verdict == "passed" or burden_verdict == "passed":
        verdict: Verdict = "passed"
    elif wall_verdict == "failed" and burden_verdict == "failed":
        verdict = "failed"
    else:
        verdict = "unknown"
    return {"verdict": verdict, "wall": wall_verdict, "burden": burden_verdict,
            "wall_detail": wall_detail, "burden_detail": burden_detail,
            "reason": ("用时或人工负担下降达到冻结阈值" if verdict == "passed" else
                       "两项收益均未达到冻结阈值" if verdict == "failed" else
                       "收益证据不足，记未知")}


def gate_reuse_cost(records: tuple[M4RunRecord, ...], exclude: set[str]) -> dict:
    """Reuse may not buy its benefit by spending much more."""
    left, right = _paired_profiles(records, exclude)
    totals = left.paired_total(right, "tokens")
    if totals is None:
        return {"verdict": "unknown", "reason": "token 计量缺失", "detail": None}
    left_total, right_total = totals
    detail = {"reuse": left_total, "control": right_total,
              "ratio": round(left_total / right_total, 4) if right_total else None}
    verdict = ratio_verdict(left_total, right_total, REUSE_COST_RATIO, True)
    return {"verdict": verdict,
            "reason": ("复用侧花费不超过对照侧的 1.2 倍" if verdict == "passed" else
                       "复用侧花费超过对照侧的 1.2 倍"),
            "detail": detail}


# ------------------------------------------------------------------------- aggregation

def build_reading(records: tuple[M4RunRecord, ...], expected_cases: list[str],
                  exclude: set[str]) -> dict:
    """One reading of the comparison over the requested case set."""
    selected = _selected(records, exclude)
    missing = [case_id for case_id in expected_cases
               if case_id not in {row.case_id for row in selected}]
    gates = {
        "candidate_integrity": gate_candidate_integrity(records, exclude),
        "no_auto_promotion": gate_no_auto_promotion(records, exclude),
        "scope_isolation": gate_scope_isolation(records, exclude),
        "revocation_effect": gate_revocation_effect(records, exclude),
        "history_traceable": gate_history_traceable(records, exclude),
        "publication_evidence": gate_publication_evidence(records, exclude),
        "reuse_benefit": gate_reuse_benefit(records, exclude),
        "reuse_cost": gate_reuse_cost(records, exclude),
    }
    left, right = _paired_profiles(records, exclude)
    burden = left.paired_median(right, "burden", only_delivered=True)
    comparable = [case_id for case_id in left.case_ids
                  if case_id in right.cases
                  and left.delivered.get(case_id) and right.delivered.get(case_id)
                  and left.burden.get(case_id) is not None
                  and right.burden.get(case_id) is not None]
    gates["human_burden"] = {
        "verdict": "measured" if comparable else "unknown",
        "reason": "只比较两侧都交付的样本" if comparable else "没有两侧都交付的样本，记未知",
        "comparable_cases": comparable,
        "detail": ({"reuse": burden[0], "control": burden[1],
                    "reduction": round((burden[1] - burden[0]) / burden[1], 4)}
                   if burden and burden[1] else None),
        "measurement_identity": "authorized_agent",
        "measurement_note": "测量方为授权执行 Agent，非自然人；本数字不解读为人的注意力成本变化",
    }
    gate_verdicts = {name: item["verdict"] for name, item in gates.items()
                     if name != "human_burden"}
    return {
        "excluded_cases": sorted(exclude),
        "case_count": len({row.case_id for row in selected}),
        "missing_cases": missing,
        "gates": gates,
        "goal_verdict": worse(*gate_verdicts.values()),
        "note": "小样本逐项读数，不宣称统计普适性",
    }


def assess(records: tuple[M4RunRecord, ...], expected_cases: list[str],
           exclude: set[str] | None = None) -> dict:
    """Aggregate records into one or two readings (with and without a named case).

    The two readings are **named after what they contain**: ``all_cases`` is the
    reading over every case, ``excluding_named_case`` is the same reading with the
    named case taken out.
    """
    readings = {"all_cases": build_reading(records, expected_cases, set())}
    if exclude:
        readings["excluding_named_case"] = build_reading(records, expected_cases, exclude)
    return readings


def stage_split(records: tuple[M4RunRecord, ...], exclude: set[str] | None = None
                ) -> dict[str, int]:
    """How many records each stage holds, for the record."""
    skip = exclude or set()
    counts = {"before_revoke": 0, "after_revoke": 0}
    for record in _selected(records, skip):
        counts[record.stage] = counts.get(record.stage, 0) + 1
    return counts


__all__ = [
    "Arm", "M4RunRecord", "KnowledgeObservation", "REUSE_BENEFIT", "REUSE_COST_RATIO",
    "Stage", "ValidationState", "Verdict", "assess", "build_reading", "case_quality",
    "gate_candidate_integrity", "gate_history_traceable", "gate_no_auto_promotion",
    "gate_publication_evidence", "gate_reuse_benefit", "gate_reuse_cost",
    "gate_revocation_effect", "gate_scope_isolation", "group_by_arm", "stage_split",
]
