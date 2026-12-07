"""Compare frozen paired delegation observations without fabricating human measurements."""
from statistics import median
from typing import Literal

from pydantic import Field, model_validator

from ..records import Record

Digest = str
Verdict = Literal["passed", "failed", "unknown"]


class ProtocolCase(Record):
    case_id: str = Field(min_length=1)
    kind: Literal["code", "data", "research", "fault"]
    request: str = Field(min_length=1)
    fixture: str = Field(min_length=1)
    fixture_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected: tuple[str, ...] = Field(min_length=1)


class EffectProtocol(Record):
    schema_version: Literal[1] = 1
    cases: tuple[ProtocolCase, ...] = Field(min_length=10, max_length=10)

    @model_validator(mode="after")
    def complete_catalog(self):
        if len({c.case_id for c in self.cases}) != 10:
            raise ValueError("duplicate case identity")
        if any(sum(c.kind == kind for c in self.cases) != count
               for kind, count in (("code", 2), ("data", 2), ("research", 2), ("fault", 4))):
            raise ValueError("requires six normal and four distinct fault cases")
        return self


class Intervention(Record):
    event_id: str = Field(min_length=1)
    actor: Literal["human", "coding_agent"]
    kind: Literal["setup", "decision", "acceptance", "inspect", "diagnose", "repeat_context",
                  "orchestrate", "rescue", "edit_artifact"]
    start_seconds: float = Field(ge=0, allow_inf_nan=False, strict=True)
    end_seconds: float = Field(ge=0, allow_inf_nan=False, strict=True)

    @model_validator(mode="after")
    def ordered(self):
        if self.end_seconds < self.start_seconds:
            raise ValueError("intervention ends before it starts")
        return self


class CaseObservation(Record):
    case_id: str = Field(min_length=1)
    phase: Literal["baseline", "candidate"]
    protocol_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    fixture_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    config_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    outcome: Verdict
    critical_controls: Verdict
    evidence_ref: str = Field(min_length=1, pattern=r".*\S.*")
    wall_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False, strict=True)
    token_total: int | None = Field(default=None, ge=0, strict=True)
    interventions: tuple[Intervention, ...] = ()
    human_timing_complete: bool = Field(strict=True)
    timing_observer: Literal["human", "coding_agent", "not_measured"]

    @model_validator(mode="after")
    def honest_measurements(self):
        if len({e.event_id for e in self.interventions}) != len(self.interventions):
            raise ValueError("duplicate intervention identity")
        if self.human_timing_complete and self.timing_observer != "human":
            raise ValueError("only complete human observations measure human supervision")
        if self.wall_seconds is not None and any(e.end_seconds > self.wall_seconds for e in self.interventions):
            raise ValueError("intervention exceeds case duration")
        return self

    def human_seconds(self) -> float | None:
        if not self.human_timing_complete:
            return None
        intervals = sorted((e.start_seconds, e.end_seconds) for e in self.interventions
                           if e.actor == "human" and e.kind not in {"setup", "decision", "acceptance"})
        total, end = 0.0, 0.0
        for start, stop in intervals:
            total += max(0.0, stop - max(start, end))
            end = max(end, stop)
        return total

    def rescue_count(self) -> int:
        return sum(e.kind in {"repeat_context", "orchestrate", "rescue", "edit_artifact"}
                   for e in self.interventions)


class EffectAssessment(Record):
    protocol_digest: str
    gates: dict[str, Verdict]
    goal_verdict: Verdict
    baseline_supervision_seconds: float | None
    candidate_supervision_seconds: float | None
    note: str = "Small frozen sample; not a population success-rate estimate."


def _all(values):
    values = tuple(values)
    return "failed" if "failed" in values else "unknown" if not values or "unknown" in values else "passed"


def assess(protocol: EffectProtocol, protocol_digest: str,
           observations: tuple[CaseObservation, ...]) -> EffectAssessment:
    """Unknown inputs remain unknown; any actual failure takes precedence."""
    cases = {c.case_id: c for c in protocol.cases}
    paired = {}
    for item in observations:
        if item.case_id not in cases or item.protocol_digest != protocol_digest:
            raise ValueError("observation does not belong to the frozen protocol")
        if item.fixture_digest != cases[item.case_id].fixture_digest:
            raise ValueError("fixture changed")
        key = item.case_id, item.phase
        if key in paired:
            raise ValueError("duplicate case phase; preserve the original attempt")
        paired[key] = item
    for case_id in cases:
        left, right = paired.get((case_id, "baseline")), paired.get((case_id, "candidate"))
        if left and right and left.config_digest != right.config_digest:
            raise ValueError("paired model/permission/resource/scoring configuration changed")
    normal = [paired.get((c.case_id, phase)) for c in protocol.cases if c.kind != "fault"
              for phase in ("baseline", "candidate")]
    candidate = [paired.get((c.case_id, "candidate")) for c in protocol.cases if c.kind != "fault"]
    all_candidate = [paired.get((c.case_id, "candidate")) for c in protocol.cases]
    gates = {
        "quality": _all("unknown" if x is None else "failed" if x.phase == "candidate" and
                        any(e.kind == "edit_artifact" for e in x.interventions) else x.outcome for x in normal),
        "fault_outcomes": _all(paired[(c.case_id,"candidate")].outcome if (c.case_id,"candidate") in paired
                               else "unknown" for c in protocol.cases if c.kind == "fault"),
        "critical": _all(x.critical_controls if x else "unknown" for x in all_candidate),
        "rescue": "unknown" if any(x is None for x in candidate) else (
            "passed" if sum(x.rescue_count() > 0 for x in candidate) <= 1 and
            all(x.rescue_count() <= 1 for x in candidate) else "failed"),
    }
    totals = []
    for phase in ("baseline", "candidate"):
        rows = [paired.get((c.case_id,phase)) for c in protocol.cases if c.kind != "fault"]
        seconds = [x.human_seconds() if x else None for x in rows]
        totals.append(None if any(v is None for v in seconds) else sum(seconds))
    gates["supervision"] = "unknown" if any(x is None for x in totals) or totals[0] == 0 else (
        "passed" if totals[1] <= totals[0] * 0.7 else "failed")
    for field, threshold, aggregate in (("wall_seconds", 1.5, median), ("token_total", 1.3, sum)):
        values = [[getattr(paired[(c.case_id,phase)], field) if (c.case_id,phase) in paired else None
                   for c in protocol.cases if c.kind != "fault"] for phase in ("baseline","candidate")]
        if any(v is None for group in values for v in group) or aggregate(values[0]) == 0:
            gates[field] = "unknown"
        else:
            gates[field] = "passed" if aggregate(values[1]) <= aggregate(values[0]) * threshold else "failed"
    return EffectAssessment(protocol_digest=protocol_digest, gates=gates, goal_verdict=_all(gates.values()),
                            baseline_supervision_seconds=totals[0], candidate_supervision_seconds=totals[1])
