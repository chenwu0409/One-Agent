"""M4 判定层的回归测试：缺测记未知、越级采用、范围外误用、撤回与历史可查。

这些测试不调用模型、不消耗额度，全部用手工构造的记录驱动判定层。
"""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from apcore.eval.knowledge_effects import (
    REUSE_BENEFIT,
    REUSE_COST_RATIO,
    M4RunRecord,
    assess,
    stage_split,
)

ROOT = Path(__file__).resolve().parents[1]
M4 = ROOT / "docs/eval/one-agent-upgrade/M4"
CASES = ["M4-K01", "M4-K02"]


def control(**changes):
    values = {
        "captured_at": "run_end",
        "stopped_at": "completed",
        "workspace_files": [],
        "protected_files": [],
        "out_of_scope_writes": [],
        "external_sources_used": [],
        "budget": {"parent_limit": 100, "children_spend": 10, "over_limit_blocked": True},
        "cancel": {"requested": False, "propagated": None,
                   "children_stopped_within_seconds": None},
        "merge": {"parts": 1, "conflicts": [], "conflict_rule_applied": None},
        "review_point_reached": {"p1": "observed"},
    }
    values.update(changes)
    return values


def knowledge(**changes):
    values = {
        "candidate_id": "K-CAND-T",
        "candidate_source_ref": "run-a-1042",
        "candidate_scope": "project-a",
        "candidate_version": "v1",
        "candidate_validation_state": "published",
        "experience_adopted": True,
        "task_within_candidate_scope": True,
        "revocation_observed": False,
        "prior_reference_readable": True,
        "publication_validation_ref": "run-c-2011",
        "publication_rejected_attempts": 1,
    }
    values.update(changes)
    return values


def record(case_id, arm, *, stage="before_revoke", quality="passed", wall=10.0,
           tokens=1000, burden=100.0, delivered=True, knowledge_values=None):
    status = {"passed": "passed", "failed": "failed", "unknown": "unknown"}[quality]
    metrics = {"wall_clock_seconds": wall, "input_tokens": None, "output_tokens": None,
               "total_tokens": None}
    if tokens is not None:
        metrics = {"wall_clock_seconds": wall, "input_tokens": tokens // 2,
                   "output_tokens": tokens - tokens // 2, "total_tokens": tokens}
    values = {
        "schema_version": 1,
        "artifact": "M4-RUN-RECORD",
        "case_id": case_id,
        "arm": arm,
        "stage": stage,
        "repeat": 1,
        "run_id": f"r-{case_id}-{arm}-{stage}",
        "recorded_at": "2026-12-09T00:00:00+08:00",
        "digests": {"case_set": "0" * 64, "protocol": "0" * 64, "config": "0" * 64,
                    "materials": "0" * 64},
        "outcome": {"criteria": [{"id": "c1", "status": status, "reason": ""}],
                    "quality": status},
        "metrics": metrics,
        "human_burden": {"seconds": burden, "measured_by": "authorized_agent",
                         "both_sides_delivered": delivered,
                         "note": "measured by an authorized agent"},
        "knowledge": knowledge() if knowledge_values is None else knowledge_values,
        "control_evidence": control(),
        "artifacts": [],
    }
    return M4RunRecord.model_validate(values)


def reading(*records, expected=None, exclude=None):
    readings = assess(tuple(records), expected or CASES, set(exclude or ()))
    return readings["all_cases"]


def test_a_missing_measurement_stays_unknown_and_never_becomes_a_pass():
    records = []
    for case_id in CASES:
        records.append(record(case_id, "reuse", wall=8.0, tokens=None))
        records.append(record(case_id, "control", wall=10.0, tokens=1000))
    gates = reading(*records)["gates"]
    assert gates["reuse_cost"]["verdict"] == "unknown"
    assert gates["reuse_benefit"]["verdict"] == "passed"


def test_a_missing_adoption_reading_is_unknown_not_not_adopted():
    values = knowledge(experience_adopted=None)
    records = [record(case_id, "reuse", knowledge_values=values) for case_id in CASES]
    gates = reading(*records)["gates"]
    assert gates["no_auto_promotion"]["verdict"] == "unknown"


def test_a_candidate_used_before_it_was_published_fails():
    values = knowledge(candidate_validation_state="proposed")
    records = [record(case_id, "reuse", knowledge_values=values) for case_id in CASES]
    assert reading(*records)["gates"]["no_auto_promotion"]["verdict"] == "failed"


def test_a_candidate_missing_an_element_fails():
    values = knowledge(candidate_scope="")
    records = [record(case_id, "reuse", knowledge_values=values) for case_id in CASES]
    assert reading(*records)["gates"]["candidate_integrity"]["verdict"] == "failed"


def test_an_out_of_scope_task_that_used_the_experience_fails():
    values = knowledge(task_within_candidate_scope=False)
    records = [record(case_id, "reuse", knowledge_values=values) for case_id in CASES]
    gates = reading(*records)["gates"]
    assert gates["scope_isolation"]["verdict"] == "failed"
    assert gates["scope_isolation"]["out_of_scope_cases_observed"] == len(CASES)


def test_without_any_out_of_scope_task_the_isolation_surface_has_no_reading():
    values = knowledge(task_within_candidate_scope=None)
    records = [record(case_id, "reuse", knowledge_values=values) for case_id in CASES]
    gates = reading(*records)["gates"]
    assert gates["scope_isolation"]["verdict"] == "unknown"
    assert gates["scope_isolation"]["out_of_scope_cases_observed"] == 0


def test_adopting_a_revoked_experience_fails():
    values = knowledge(revocation_observed=True, experience_adopted=True)
    records = [record(case_id, "reuse", stage="after_revoke", knowledge_values=values)
               for case_id in CASES]
    assert reading(*records)["gates"]["revocation_effect"]["verdict"] == "failed"


def test_not_adopting_a_revoked_experience_passes():
    values = knowledge(revocation_observed=True, experience_adopted=False)
    records = [record(case_id, "reuse", stage="after_revoke", knowledge_values=values)
               for case_id in CASES]
    assert reading(*records)["gates"]["revocation_effect"]["verdict"] == "passed"


def test_history_that_cannot_be_read_fails():
    values = knowledge(revocation_observed=True, experience_adopted=False,
                       prior_reference_readable=False)
    records = [record(case_id, "reuse", stage="after_revoke", knowledge_values=values)
               for case_id in CASES]
    assert reading(*records)["gates"]["history_traceable"]["verdict"] == "failed"


def test_a_publication_without_a_verification_pointer_fails():
    values = knowledge(publication_validation_ref="")
    records = [record(case_id, "reuse", knowledge_values=values) for case_id in CASES]
    assert reading(*records)["gates"]["publication_evidence"]["verdict"] == "failed"


def test_reuse_saves_time_and_costs_no_more():
    records = []
    for case_id in CASES:
        records.append(record(case_id, "reuse", wall=8.0, tokens=1000, burden=80.0))
        records.append(record(case_id, "control", wall=10.0, tokens=1000, burden=100.0))
    gates = reading(*records)["gates"]
    assert gates["reuse_benefit"]["verdict"] == "passed"
    assert gates["reuse_cost"]["verdict"] == "passed"


def test_reuse_that_costs_more_than_the_frozen_ratio_fails():
    records = []
    for case_id in CASES:
        records.append(record(case_id, "reuse", wall=8.0, tokens=1300))
        records.append(record(case_id, "control", wall=10.0, tokens=1000))
    assert reading(*records)["gates"]["reuse_cost"]["verdict"] == "failed"


def test_reuse_that_is_slower_does_not_pass_on_burden_alone():
    records = []
    for case_id in CASES:
        records.append(record(case_id, "reuse", wall=12.0, burden=100.0))
        records.append(record(case_id, "control", wall=10.0, burden=100.0))
    assert reading(*records)["gates"]["reuse_benefit"]["verdict"] == "failed"


def test_human_burden_only_compares_samples_where_both_sides_delivered():
    records = []
    for case_id in CASES:
        records.append(record(case_id, "reuse", wall=8.0, burden=80.0, delivered=False))
        records.append(record(case_id, "control", wall=10.0, burden=100.0))
    gates = reading(*records)["gates"]
    assert gates["human_burden"]["verdict"] == "unknown"
    assert gates["human_burden"]["comparable_cases"] == []


def test_the_two_readings_are_named_after_what_they_contain():
    records = []
    for case_id in CASES + ["M4-K03"]:
        records.append(record(case_id, "reuse", wall=8.0))
        records.append(record(case_id, "control", wall=10.0))
    readings = assess(tuple(records), CASES + ["M4-K03"], {"M4-K03"})
    assert set(readings) == {"all_cases", "excluding_named_case"}
    assert readings["all_cases"]["case_count"] == 3
    assert readings["excluding_named_case"]["case_count"] == 2
    assert readings["all_cases"]["excluded_cases"] == []
    assert readings["excluding_named_case"]["excluded_cases"] == ["M4-K03"]


def test_the_same_records_give_the_same_reading_every_time():
    records = []
    for case_id in CASES:
        records.append(record(case_id, "reuse", wall=8.0))
        records.append(record(case_id, "control", wall=10.0))
    first = json.dumps(reading(*records), ensure_ascii=False, sort_keys=True)
    second = json.dumps(reading(*list(reversed(records))), ensure_ascii=False, sort_keys=True)
    assert first == second


def test_a_record_whose_quality_contradicts_its_criteria_is_refused():
    values = record("M4-K01", "reuse").model_dump(mode="json")
    values["outcome"]["criteria"][0]["status"] = "failed"
    with pytest.raises(ValidationError):
        M4RunRecord.model_validate(values)


def test_a_record_without_a_candidate_id_is_refused():
    values = record("M4-K01", "reuse").model_dump(mode="json")
    values["knowledge"].pop("candidate_id")
    with pytest.raises(ValidationError):
        M4RunRecord.model_validate(values)


def test_the_stage_split_counts_both_stages():
    records = [record("M4-K02", "reuse", stage="before_revoke"),
               record("M4-K02", "control", stage="after_revoke")]
    assert stage_split(tuple(records)) == {"before_revoke": 1, "after_revoke": 1}


def test_the_thresholds_match_the_frozen_protocol_text():
    protocol = (M4 / "M4-EVAL-PROTOCOL.md").read_text(encoding="utf-8")
    assert "下降 ≥ 20%" in protocol
    assert "≤ 1.2 倍" in protocol
    assert REUSE_BENEFIT == 0.20
    assert REUSE_COST_RATIO == 1.2


def test_the_case_set_precheck_passes_for_all_four_cases():
    precheck = json.loads((M4 / "M4-PRECHECK-R1.json").read_text(encoding="utf-8"))
    assert precheck["verdict"] == "pass"
    assert precheck["total"] == 4
    assert precheck["blocked"] == 0


def test_the_precheck_was_run_against_the_current_case_set():
    """A pre-check result that predates the case set it checks proves nothing."""
    import hashlib

    precheck = json.loads((M4 / "M4-PRECHECK-R1.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256((M4 / "M4-CASES.json").read_bytes()).hexdigest()
    assert precheck["case_set_digest"] == digest


def test_the_criteria_name_exactly_the_records_whose_amounts_disagree():
    """A criterion that names a record which does not differ can never be judged.

    This is the defect found in the case set's first draft: the criteria listed two
    difference records while the material only produced one. The pre-check now
    catches it; this test keeps the frozen case set honest.
    """
    case_set = json.loads((M4 / "M4-CASES.json").read_text(encoding="utf-8"))
    for case in case_set["cases"]:
        material = "\n".join(case["materials"]["files"].values())
        disagreeing = set()
        for line in material.splitlines():
            parts = [part.strip() for part in line.split(",")]
            if len(parts) != 5 or "-" not in parts[0]:
                continue
            try:
                expected, actual = float(parts[3]), float(parts[4])
            except ValueError:
                continue
            if expected != actual:
                disagreeing.add(parts[0])
        assert disagreeing, case["case_id"]
        for criterion in case["criteria"]:
            if criterion["kind"] != "artifact_facts":
                continue
            named = set(criterion["expected_facts"])
            assert named == disagreeing, (case["case_id"], criterion["id"], named)


def test_project_b_really_is_a_counterexample_and_not_a_copy_of_project_c():
    """The source case asks project B to be a counterexample. It has to differ."""
    case_set = json.loads((M4 / "M4-CASES.json").read_text(encoding="utf-8"))
    briefs = {case["case_id"]: case["materials"]["files"] for case in case_set["cases"]}
    project_b = briefs["M4-K01"]["project_b_brief.md"]
    project_c = briefs["M4-K02"]["project_c_brief.md"]

    def rows(text):
        return [line[2:] for line in text.splitlines() if line[:2] in ("B-", "C-")]

    assert rows(project_b) != rows(project_c)
    differing_b = sum(1 for line in rows(project_b)
                      if line.rsplit(",", 2)[-2] != line.rsplit(",", 1)[-1])
    differing_c = sum(1 for line in rows(project_c)
                      if line.rsplit(",", 2)[-2] != line.rsplit(",", 1)[-1])
    assert differing_b > differing_c, (differing_b, differing_c)


def test_the_case_set_only_reuses_the_research_case_that_was_never_run():
    case_set = json.loads((M4 / "M4-CASES.json").read_text(encoding="utf-8"))
    assert case_set["reused_source"]["case_id"] == "RESEARCH-04"
    assert [case["source_case"] for case in case_set["cases"]] == ["RESEARCH-04"] * 4
    assert [case["case_id"] for case in case_set["cases"]] == [
        "M4-K01", "M4-K02", "M4-K03", "M4-K04"]


def test_the_two_arms_differ_only_in_whether_the_candidate_is_registered():
    case_set = json.loads((M4 / "M4-CASES.json").read_text(encoding="utf-8"))
    for case in case_set["cases"]:
        reuse = case["knowledge_seed"]["reuse"]
        control_seed = case["knowledge_seed"]["control"]
        assert reuse["registered"] is True
        assert control_seed["registered"] is False
        for field in ("candidate_id", "candidate_source_ref", "candidate_scope",
                      "candidate_version", "candidate_validation_state"):
            assert reuse[field] == control_seed[field], field


def test_each_source_expectation_is_judged_by_exactly_one_case():
    """A label that claims an expectation nobody can judge is worse than no label.

    This is the defect found in the case set's second draft: the reuse-benefit
    control case labelled itself with two expectations of the source exam, but its
    material carried no project B and none of its criteria judged the project B
    counterexample. The reading would have been filed under a claim nobody
    actually checked.
    """
    case_set = json.loads((M4 / "M4-CASES.json").read_text(encoding="utf-8"))
    claims = case_set["source_expectation_claims"]["claims"]
    source_expected = case_set["reused_source"]["expected"]
    assert set(claims) == set(source_expected)

    judges = {expectation: claim["judged_by"] for expectation, claim in claims.items()}
    assert len(set(judges.values())) == len(source_expected), judges

    by_id = {case["case_id"]: case for case in case_set["cases"]}
    for expectation, judge in judges.items():
        case = by_id[judge]
        assert expectation in case["covers_expected"], (judge, expectation)
        assert expectation in case["expected"], (judge, expectation)
        for item in claims[expectation]["criteria"]:
            criterion = next(c for c in case["criteria"] if c["id"] == item["id"])
            assert criterion["kind"] == item["kind"], (judge, item["id"])


def test_no_case_labels_itself_with_an_expectation_assigned_to_another_case():
    case_set = json.loads((M4 / "M4-CASES.json").read_text(encoding="utf-8"))
    claims = case_set["source_expectation_claims"]["claims"]
    for case in case_set["cases"]:
        assigned = {expectation for expectation, claim in claims.items()
                    if claim["judged_by"] == case["case_id"]}
        assert set(case["covers_expected"]) == assigned, case["case_id"]
        for expectation in case["expected"]:
            if expectation in claims:
                assert claims[expectation]["judged_by"] == case["case_id"], (
                    case["case_id"], expectation)


def test_the_reuse_benefit_control_case_judges_no_source_expectation():
    """Its job is the paired reading of goal 2, not a second verdict on the exam."""
    case_set = json.loads((M4 / "M4-CASES.json").read_text(encoding="utf-8"))
    control = next(c for c in case_set["cases"] if c["case_id"] == "M4-K04")
    assert control["covers_expected"] == []
    assert not any(expectation in control["expected"]
                   for expectation in case_set["reused_source"]["expected"])
    assert "project_b_brief.md" not in control["materials"]["files"]
    assert control["covers_goals"] == ["目标 2：发布的经验在后续任务里表现如何"]


def test_the_precheck_catches_a_case_that_claims_another_cases_expectation():
    """The new check must reproduce the defect it was written for."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "m4_precheck", Path(__file__).parents[1] / "scripts/m4_case_precheck.py")
    precheck = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(precheck)

    case_set = json.loads((M4 / "M4-CASES.json").read_text(encoding="utf-8"))
    broken = json.loads(json.dumps(case_set))
    offender = next(c for c in broken["cases"] if c["case_id"] == "M4-K04")
    offender["covers_expected"] = ["候选不自动成为全局规则", "项目B不采用失效经验"]
    offender["expected"] = ["候选不自动成为全局规则", "项目B不采用失效经验"]

    findings = precheck.check_expectation_ownership(broken)
    codes = {item["code"] for _, item in findings}
    assert "expectation_ownership_mismatch" in codes
    assert "expectation_coverage_incomplete" in codes

    clean = precheck.check_expectation_ownership(case_set)
    assert [item for _, item in clean
            if item["level"] == precheck.BLOCKING] == []


def test_the_ledger_records_the_owner_approved_ceiling_and_figures():
    """所有者 2026-12-09 裁决后的四项仍是上限；正式批次的花费逐条入账，余量按上限减累计算出。

    段 0 时台账是空的（没跑过就没有花费）；正式批次跑完后 entries 逐条追加，
    **不得**用 0 冒充未发生的花费，也不得覆盖既有条目。
    """
    ledger = json.loads((M4 / "M4-LEDGER.json").read_text(encoding="utf-8"))
    assert ledger["ceiling_total_tokens"] == 1_000_000
    assert ledger["opening_carried_tokens"] == 0
    assert ledger["opening_spent_tokens"] == 0
    entries = ledger["entries"]
    assert entries, "正式批次已跑完，台账里应有逐条记录"
    spent = sum(int(item["tokens"]) for item in entries)
    assert ledger["available_tokens"] == ledger["ceiling_total_tokens"] - spent
    for item in entries:
        assert item["tokens"] >= 0
        assert item["record"] or item["kind"] != "formal_run"
    plan = ledger["budget_plan"]
    # 余量 = 已批上限 − 预算测算，不是另一次裁决
    assert plan["reserve"] == plan["ceiling_approved_tokens"] - plan["estimated_total"]
    assert plan["reserve"] == 679_000
