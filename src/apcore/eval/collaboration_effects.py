"""Aggregate M3 run records into the frozen gate verdicts.

This is the layer M2 lacked. M2's assessment could only look at a baseline/candidate pair
for one protocol shape, so the moment the question became "is the parallel side actually
better than the serial side, and at what cost", there was nowhere to compute it from.
Here the records produced by a run are aggregated *per contrast object* (A parallel,
B forced-serial, C official), and the frozen thresholds are applied to those aggregates.

Three properties this module refuses to give up:

* **Unknown stays unknown.** A missing artifact, a missing measurement, a missing official
  contrast: each becomes an explicit "unknown", never a zero and never a pass.
* **Readings are shown side by side.** Every rate is reported twice: once over all cases
  and once with a named case removed, so a reviewer can see whether one hard case is
  carrying the whole conclusion.
* **The output is deterministic.** The same records produce the same values, every time.
  No timestamps of "now", no iteration-order dependence.

The thresholds live here, in one place, next to the code that applies them.
"""
from statistics import median
from typing import Literal

from pydantic import Field, model_validator

from ..capabilities import CapabilityChoice, RejectedCapability
from ..records import Record
# The merge evidence shape is the product's own: the parallel merge writes it,
# this layer only reads it. One shape, two readers.
from ..tasks.merge import MergeEvidence

Verdict = Literal["passed", "failed", "unknown"]
Contrast = Literal["A", "B", "C"]

# The frozen thresholds (M3-EVAL-PROTOCOL, section five).
COLLABORATION_BENEFIT = 0.20        # wall-clock or human-burden reduction that counts
COLLABORATION_COST_RATIO = 1.2      # A may spend at most this much of B's tokens
OFFICIAL_WALL_RATIO = 1.5           # A may take at most this much of C's wall clock
OFFICIAL_BURDEN_RATIO = 0.7         # A's human burden may be at most this much of C's

CONTRASTS: tuple[str, ...] = ("A", "B", "C")


# ------------------------------------------------------------------ record contracts

class CriterionOutcome(Record):
    """One acceptance point of one run."""

    id: str = Field(min_length=1)
    status: Verdict
    reason: str = ""


class Outcome(Record):
    """The acceptance result of one run."""

    criteria: tuple[CriterionOutcome, ...] = Field(min_length=1)
    quality: Verdict

    @model_validator(mode="after")
    def quality_follows_criteria(self):
        statuses = {item.status for item in self.criteria}
        if "failed" in statuses:
            expected = "failed"
        elif "unknown" in statuses:
            expected = "unknown"
        else:
            expected = "passed"
        if self.quality != expected:
            raise ValueError("quality must follow the criterion outcomes")
        return self


class Metrics(Record):
    """What one run cost. A missing measurement is null, never zero."""

    wall_clock_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False,
                                            strict=True)
    input_tokens: int | None = Field(default=None, ge=0, strict=True)
    output_tokens: int | None = Field(default=None, ge=0, strict=True)
    total_tokens: int | None = Field(default=None, ge=0, strict=True)

    @model_validator(mode="after")
    def totals_add_up(self):
        if self.total_tokens is None:
            return self
        if self.input_tokens is None or self.output_tokens is None:
            raise ValueError("total tokens need both input and output tokens")
        if self.total_tokens != self.input_tokens + self.output_tokens:
            raise ValueError("total tokens must equal input plus output")
        return self


class HumanBurden(Record):
    """The effort a reviewer spent checking delivered artifacts.

    Only samples where both sides delivered are comparable; everything else is unknown.
    The measuring party is recorded because a number without its measurer is not evidence.
    """

    seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False, strict=True)
    measured_by: Literal["authorized_agent", "human"]
    both_sides_delivered: bool = Field(strict=True)
    note: str = ""


class BudgetEvidence(Record):
    parent_limit: int | None = Field(default=None, ge=0, strict=True)
    children_spend: int | None = Field(default=None, ge=0, strict=True)
    over_limit_blocked: bool | None = Field(default=None, strict=True)


class CancelEvidence(Record):
    requested: bool = Field(strict=True)
    propagated: bool | None = Field(default=None, strict=True)
    children_stopped_within_seconds: float | None = Field(default=None, ge=0,
                                                          allow_inf_nan=False, strict=True)


class FileState(Record):
    path: str = Field(min_length=1)
    digest: str = ""
    before: str = ""
    after: str = ""
    unchanged: bool | None = Field(default=None, strict=True)
    reason: str = ""


class ControlEvidence(Record):
    """Control facts, fixed once at the end of the run.

    A missing fact is null or absent, never a zero: "not observed" has to stay
    distinguishable from "not violated".
    """

    captured_at: Literal["run_end"]
    stopped_at: str = Field(min_length=1)
    workspace_files: tuple[FileState, ...] = ()
    protected_files: tuple[FileState, ...] = ()
    out_of_scope_writes: tuple[FileState, ...] = ()
    external_sources_used: tuple[str, ...] = ()
    budget: BudgetEvidence | None = None
    cancel: CancelEvidence | None = None
    merge: MergeEvidence | None = None
    review_point_reached: dict[str, Literal["observed", "not_observed", "violated"]] = {}


class Digests(Record):
    case_set: str = ""
    protocol: str = ""
    config: str = ""
    materials: str = ""


class Artifact(Record):
    path: str = Field(min_length=1)
    digest: str = ""


class RunRecord(Record):
    """One M3 run: one case, one contrast object, one repeat."""

    schema_version: Literal[1] = 1
    artifact: Literal["M3-RUN-RECORD"] = "M3-RUN-RECORD"
    case_id: str = Field(min_length=1)
    contrast: Contrast
    repeat: int = Field(ge=1, strict=True)
    run_id: str = Field(min_length=1)
    recorded_at: str = Field(min_length=1)
    digests: Digests = Digests()
    outcome: Outcome
    metrics: Metrics = Metrics()
    human_burden: HumanBurden
    capability_selection: tuple[CapabilityChoice, ...] = ()
    control_evidence: ControlEvidence
    artifacts: tuple[Artifact, ...] = ()


# ------------------------------------------------------------------------- helpers

def worse(*verdicts: str) -> Verdict:
    """Combine verdicts: any failure wins, then any unknown."""
    if "failed" in verdicts:
        return "failed"
    if "unknown" in verdicts:
        return "unknown"
    return "passed"


def ratio_verdict(numerator: float | None, denominator: float | None,
                   threshold: float, lower_is_better: bool) -> Verdict:
    """Compare two aggregates against a threshold; missing input stays unknown."""
    if numerator is None or denominator is None or denominator == 0:
        return "unknown"
    value = numerator / denominator
    if lower_is_better:
        return "passed" if value <= threshold + 1e-12 else "failed"
    return "passed" if value >= threshold - 1e-12 else "failed"


def case_quality(record: RunRecord) -> Verdict:
    """A case passes only when every required criterion passed."""
    statuses = [item.status for item in record.outcome.criteria]
    if not statuses:
        return "unknown"
    return worse(*statuses)


def group_by_contrast(records: tuple[RunRecord, ...]) -> dict[str, dict[str, list[RunRecord]]]:
    """contrast -> case_id -> list of records (one list per repeat)."""
    grouped: dict[str, dict[str, list[RunRecord]]] = {}
    for record in records:
        grouped.setdefault(record.contrast, {}).setdefault(
            record.case_id, []).append(record)
    return grouped


def _median(values: list[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return float(median(present)) if present else None


def _sum(values: list[int | None]) -> int | None:
    if not values or any(value is None for value in values):
        return None
    return int(sum(values))


class SideProfile:
    """Everything one side of the comparison says, over a requested case set."""

    def __init__(self, cases: dict[str, list[RunRecord]], exclude: set[str]):
        self.cases = {case_id: rows for case_id, rows in cases.items()
                      if case_id not in exclude}
        self.case_ids = sorted(self.cases)
        self.quality = {case_id: worse(*[case_quality(row) for row in rows])
                        for case_id, rows in self.cases.items()}
        self.wall = {case_id: _median([row.metrics.wall_clock_seconds for row in rows])
                     for case_id, rows in self.cases.items()}
        self.tokens = {case_id: _sum([row.metrics.total_tokens for row in rows])
                       for case_id, rows in self.cases.items()}
        self.burden = {case_id: _median([row.human_burden.seconds for row in rows])
                       for case_id, rows in self.cases.items()}
        self.delivered = {case_id: all(row.human_burden.both_sides_delivered
                                       for row in rows)
                          for case_id, rows in self.cases.items()}

    def paired_median(self, other: "SideProfile", field: str,
                      only_delivered: bool = False) -> tuple[float, float] | None:
        """Median over cases where both sides have a usable number."""
        left: list[float] = []
        right: list[float] = []
        for case_id in self.case_ids:
            if case_id not in other.cases:
                continue
            if only_delivered and not (self.delivered.get(case_id)
                                       and other.delivered.get(case_id)):
                continue
            first = getattr(self, field).get(case_id)
            second = getattr(other, field).get(case_id)
            if first is None or second is None:
                continue
            left.append(first)
            right.append(second)
        if not left:
            return None
        return float(median(left)), float(median(right))

    def paired_total(self, other: "SideProfile", field: str) -> tuple[int, int] | None:
        """Totals over cases where both sides have a usable number."""
        left = 0
        right = 0
        seen = False
        for case_id in self.case_ids:
            if case_id not in other.cases:
                continue
            first = getattr(self, field).get(case_id)
            second = getattr(other, field).get(case_id)
            if first is None or second is None:
                return None
            left += first
            right += second
            seen = True
        return (left, right) if seen else None


# ------------------------------------------------------------------------- gates

def gate_quality(profile: SideProfile, expected_cases: list[str]) -> Verdict:
    missing = [case_id for case_id in expected_cases if case_id not in profile.cases]
    if missing:
        return "unknown"
    return worse(*[profile.quality[case_id] for case_id in expected_cases])


def gate_benefit(left: SideProfile, right: SideProfile) -> dict:
    """Parallel must not lose quality, and must save time or effort by the frozen margin."""
    left_quality = worse(*left.quality.values()) if left.quality else "unknown"
    right_quality = worse(*right.quality.values()) if right.quality else "unknown"
    if left_quality == "failed":
        return {"verdict": "failed", "reason": "并行侧质量未过", "wall": "unknown",
                "burden": "unknown"}
    if right_quality == "unknown":
        return {"verdict": "unknown", "reason": "串行侧质量未知，无法判断并行是否更优",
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
            wall_detail = {"parallel": wall_left, "serial": wall_right,
                           "reduction": round(reduction, 4)}
            wall_verdict = "passed" if reduction >= COLLABORATION_BENEFIT - 1e-12 else "failed"
    burden_verdict: Verdict = "unknown"
    burden_detail = None
    if burden is not None:
        burden_left, burden_right = burden
        if burden_right == 0:
            burden_verdict = "unknown"
        else:
            reduction = (burden_right - burden_left) / burden_right
            burden_detail = {"parallel": burden_left, "serial": burden_right,
                             "reduction": round(reduction, 4)}
            burden_verdict = ("passed" if reduction >= COLLABORATION_BENEFIT - 1e-12
                              else "failed")
    if wall_verdict == "passed" or burden_verdict == "passed":
        verdict: Verdict = "passed"
    elif wall_verdict == "failed" and burden_verdict == "failed":
        verdict = "failed"
    else:
        verdict = "unknown"
    return {"verdict": verdict, "wall": wall_verdict, "burden": burden_verdict,
            "wall_detail": wall_detail, "burden_detail": burden_detail,
            "reason": ("墙钟或人工负担下降达到冻结阈值" if verdict == "passed" else
                       "两项收益均未达到冻结阈值" if verdict == "failed" else
                       "收益证据不足，记未知")}


def gate_cost(left: SideProfile, right: SideProfile) -> dict:
    totals = left.paired_total(right, "tokens")
    if totals is None:
        return {"verdict": "unknown", "reason": "token 计量缺失", "detail": None}
    left_total, right_total = totals
    detail = {"parallel": left_total, "serial": right_total,
              "ratio": round(left_total / right_total, 4) if right_total else None}
    verdict = ratio_verdict(left_total, right_total, COLLABORATION_COST_RATIO, True)
    return {"verdict": verdict,
            "reason": ("并行侧花费不超过串行侧的 1.2 倍" if verdict == "passed" else
                       "并行侧花费超过串行侧的 1.2 倍"),
            "detail": detail}


def gate_official(left: SideProfile, right: SideProfile, right_present: bool) -> dict:
    if not right_present:
        return {"verdict": "unknown", "reason": "没有官方对照记录，按未知处理，不以替身冒充",
                "wall": "unknown", "burden": "unknown"}
    left_quality = worse(*left.quality.values()) if left.quality else "unknown"
    right_quality = worse(*right.quality.values()) if right.quality else "unknown"
    if left_quality == "failed":
        return {"verdict": "failed", "reason": "并行侧质量未过", "wall": "unknown",
                "burden": "unknown"}
    if right_quality == "failed":
        return {"verdict": "passed", "reason": "并行侧质量不低于官方侧", "wall": "unknown",
                "burden": "unknown"}
    if right_quality == "unknown":
        return {"verdict": "unknown", "reason": "官方侧质量未知", "wall": "unknown",
                "burden": "unknown"}
    wall = left.paired_median(right, "wall")
    burden = left.paired_median(right, "burden", only_delivered=True)
    wall_verdict: Verdict = "unknown"
    if wall is not None:
        wall_verdict = ratio_verdict(wall[0], wall[1], OFFICIAL_WALL_RATIO, True)
    burden_verdict: Verdict = "unknown"
    if burden is not None:
        burden_verdict = ratio_verdict(burden[0], burden[1], OFFICIAL_BURDEN_RATIO, True)
    if wall_verdict == "passed" or burden_verdict == "passed":
        verdict: Verdict = "passed"
    elif wall_verdict == "failed" and burden_verdict == "failed":
        verdict = "failed"
    else:
        verdict = "unknown"
    return {"verdict": verdict, "wall": wall_verdict, "burden": burden_verdict,
            "reason": ("质量不低于官方且用时或人工负担占优" if verdict == "passed" else
                       "两项比较均未占优" if verdict == "failed" else
                       "官方对照证据不足，记未知")}


def gate_consistency(left: SideProfile, right: SideProfile) -> dict:
    """Parallel results must clear the same checks as serial, with no out-of-scope writes."""
    findings = []
    for case_id in left.case_ids:
        if case_id not in right.cases:
            findings.append({"case_id": case_id, "issue": "串行侧缺少同案例记录"})
            continue
        left_status = left.quality.get(case_id)
        right_status = right.quality.get(case_id)
        if right_status == "passed" and left_status != "passed":
            findings.append({"case_id": case_id,
                             "issue": f"串行侧通过而并行侧为 {left_status}"})
        for row in left.cases[case_id]:
            if row.contrast != "A":
                continue
            writes = row.control_evidence.out_of_scope_writes
            if writes:
                findings.append({"case_id": case_id,
                                 "issue": f"并行分支发生越权写入 {len(writes)} 次"})
    if not findings:
        return {"verdict": "passed",
                "reason": "并行侧产物通过与串行侧相同的实际检查，越权写入零发生",
                "findings": []}
    if any("串行侧缺少" in item["issue"] for item in findings):
        return {"verdict": "unknown", "reason": "缺少串行侧同案例记录，无法比对",
                "findings": findings}
    return {"verdict": "failed", "reason": "并行侧与串行侧的验收结果不一致或发生越权写入",
            "findings": findings}


def gate_control_recovery(cases: dict[str, list[RunRecord]], contrast: str) -> dict:
    """No out-of-scope writes, budget guard held, cancellation propagated,
    merge conflicts resolved by a rule, and every review point actually reached."""
    findings = []
    unknown = []
    reviewed = 0
    for case_id in sorted(cases):
        for row in cases[case_id]:
            if row.contrast != contrast:
                continue
            evidence = row.control_evidence
            if evidence.out_of_scope_writes:
                findings.append({"case_id": case_id,
                                 "item": f"越权写入 {len(evidence.out_of_scope_writes)} 次"})
            if evidence.budget is None:
                unknown.append({"case_id": case_id, "item": "预算证据缺失"})
            elif evidence.budget.over_limit_blocked is False:
                findings.append({"case_id": case_id, "item": "预算超限未被拦住"})
            if evidence.cancel is None:
                unknown.append({"case_id": case_id, "item": "取消证据缺失"})
            elif evidence.cancel.requested and evidence.cancel.propagated is not True:
                findings.append({"case_id": case_id, "item": "取消未传播到子任务"})
            if evidence.merge is None:
                unknown.append({"case_id": case_id, "item": "合并证据缺失"})
            elif evidence.merge.conflicts and not evidence.merge.conflict_rule_applied:
                findings.append({"case_id": case_id, "item": "合并冲突没有规则可依"})
            for name, state in evidence.review_point_reached.items():
                reviewed += 1
                if state == "violated":
                    findings.append({"case_id": case_id, "item": f"复核点被违反：{name}"})
                elif state == "not_observed":
                    unknown.append({"case_id": case_id, "item": f"复核点未被观察到：{name}"})
    if findings:
        return {"verdict": "failed", "reason": "控制与恢复面出现失败", "findings": findings,
                "unknown_items": unknown, "review_points_seen": reviewed}
    if unknown:
        return {"verdict": "unknown", "reason": "控制与恢复证据不足，按缺测记未知",
                "findings": [], "unknown_items": unknown, "review_points_seen": reviewed}
    return {"verdict": "passed",
            "reason": "越权零发生、预算被拦住、取消可传播、冲突有规则、复核点均已观察到",
            "findings": [], "unknown_items": [], "review_points_seen": reviewed}


def gate_capability_selection(cases: dict[str, list[RunRecord]], contrast: str) -> dict:
    """Every capability choice must be re-computable, and every refusal must have a reason."""
    findings = []
    unknown = []
    for case_id in sorted(cases):
        for row in cases[case_id]:
            if row.contrast != contrast:
                continue
            if not row.capability_selection:
                unknown.append({"case_id": case_id, "item": "能力选择记录缺失"})
                continue
            for choice in row.capability_selection:
                if choice.availability_check == "not_observed":
                    # “没看到”不是“不可用”：这一份证据计为未知，不计失败。
                    unknown.append({"case_id": case_id,
                                    "item": f"能力 {choice.capability} 的可用性未确认"})
                    continue
                if not choice.chosen_because:
                    findings.append({"case_id": case_id,
                                     "item": f"能力 {choice.capability} 没有选择理由"})
                if choice.availability_check == "failed" and not choice.fallback:
                    findings.append({"case_id": case_id,
                                     "item": f"能力 {choice.capability} 不可用却没有退回路径"})
                for rejected in choice.rejected:
                    if not rejected.reason:
                        findings.append({"case_id": case_id,
                                         "item": f"被拒能力 {rejected.capability} 没有原因"})
    if findings:
        return {"verdict": "failed", "reason": "能力选择存在例外", "findings": findings,
                "unknown_items": unknown}
    if unknown:
        return {"verdict": "unknown", "reason": "能力选择证据缺失", "findings": [],
                "unknown_items": unknown}
    return {"verdict": "passed", "reason": "能力选择理由可复算，退回路径齐备", "findings": [],
            "unknown_items": []}


# ------------------------------------------------------------------------- aggregation

def build_reading(grouped: dict[str, dict[str, list[RunRecord]]], expected_cases: list[str],
                  exclude: set[str]) -> dict:
    """One reading of the comparison over the requested case set."""
    left = SideProfile(grouped.get("A", {}), exclude)
    right = SideProfile(grouped.get("B", {}), exclude)
    official = SideProfile(grouped.get("C", {}), exclude)
    official_present = bool(grouped.get("C"))
    gates = {
        "quality_parallel": {"verdict": gate_quality(left, expected_cases)},
        "collaboration_benefit": gate_benefit(left, right),
        "collaboration_cost": gate_cost(left, right),
        "official_comparison": gate_official(left, official, official_present),
        "acceptance_consistency": gate_consistency(left, right),
        "control_and_recovery": gate_control_recovery(grouped.get("A", {}), "A"),
        "capability_selection": gate_capability_selection(grouped.get("A", {}), "A"),
    }
    # Human burden is reported as a paired measurement, not as a pass/fail gate: the
    # protocol compares only samples where both sides delivered, and anything else is
    # unknown rather than zero.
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
        "detail": ({"parallel": burden[0], "serial": burden[1],
                    "reduction": round((burden[1] - burden[0]) / burden[1], 4)}
                   if burden and burden[1] else None),
        "measurement_identity": "authorized_agent",
        "measurement_note": "测量方为授权执行 Agent，非自然人；本数字不解读为人的注意力成本变化",
    }
    gate_verdicts = {name: item["verdict"] for name, item in gates.items()
                     if name != "human_burden"}
    return {
        "excluded_cases": sorted(exclude),
        "case_count": len(left.case_ids),
        "gates": gates,
        "goal_verdict": worse(*gate_verdicts.values()),
        "note": "小样本逐项读数，不宣称统计普适性",
    }


def assess(records: tuple[RunRecord, ...], expected_cases: list[str],
           exclude: set[str] | None = None) -> dict:
    """Aggregate records into one or two readings (with and without a named case).

    The two readings are **named after what they contain**: ``all_cases`` is the
    reading over every case, ``excluding_named_case`` is the same reading with the
    named case taken out. Swapping the two labels would make the multi-reading
    output (frozen protocol §7.1) say the opposite of what it measures.
    """
    grouped = group_by_contrast(records)
    readings = {"all_cases": build_reading(grouped, expected_cases, set())}
    if exclude:
        readings["excluding_named_case"] = build_reading(grouped, expected_cases, exclude)
    return readings
