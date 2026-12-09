"""Pre-check the M4 evaluation cases for decidability before any budget is spent.

M2's most expensive defect was a case that could not be judged at all: the material
and the fixed acceptance criteria did not line up, so the whole round ended up with
two readings and nothing to conclude. This tool makes that failure mode visible
*before* a run, and it is free: it reads files only, it never calls a model.

Seven things are checked per case:

1. material integrity   - the material bytes are still the ones that were frozen;
2. decidability        - every *fact* the acceptance criteria read out of the
                           material can actually be derived from that material;
3. artefact agreement   - where the material carries a comparison table, the order
                           ids the criteria call out must be exactly the ids whose
                           two amounts disagree;
4. authorisation chain  - who provides the material, what the execution phase may
                           read, and whether an independent review is authorised and
                           how much budget it gets;
5. observable anchors  - every acceptance point has a named observable event, so a
                           reviewer can tell "not observed" from "violated";
6. contrast symmetry   - the two arms differ only in whether the candidate record is
                           registered; the request and the material bytes are the
                           same on both sides;
7. expectation ownership - each expectation of the source exam is judged by exactly
                           one case, and a case may only label itself with an
                           expectation that case can actually judge.

A distinction the tool keeps, because M2 tripped over it: a *fact* (an order id, a
candidate id, a scope) has to be present in what the run is given — the material
bytes, or the candidate record seed the product's knowledge layer is seeded with —
otherwise the check can never pass. A *requirement* (what the report has to contain)
only has to be stated in the case file, because the implementer is the one who must
satisfy it.

Exit code is non-zero when any case has a blocking finding, so a case set that
cannot be judged never reaches a paid run.

usage:
  m4_case_precheck.py [--cases <file>] [--declarations <file>] [--out <file>]
  m4_case_precheck.py --self-test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

BLOCKING = "blocking"
WARNING = "warning"


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def finding(level: str, code: str, message: str) -> dict:
    return {"level": level, "code": code, "message": message}


def read_json(path: Path) -> dict:
    """Read a JSON document, tolerating a byte-order mark from Windows editors."""
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _text_of(case: dict) -> str:
    """Everything the run is given, joined, for fact lookups.

    Two sources, both frozen in the case file: the material bytes, and the candidate
    record seed that the product's knowledge layer is seeded with. A criterion that
    reads a fact about the candidate record (its id, its scope) is judged against the
    seed; a criterion that reads a fact about the task reads the material.
    """
    materials = case.get("materials") or {}
    parts = [str(content) for content in (materials.get("files") or {}).values()]
    seed = case.get("knowledge_seed") or {}
    for values in seed.values():
        for value in values.values():
            if isinstance(value, str):
                parts.append(value)
    return "\n".join(parts)


def check_material_integrity(case: dict) -> list[dict]:
    """The frozen material bytes must still be the ones the digests were taken from."""
    findings: list[dict] = []
    materials = (case.get("materials") or {}).get("files") or {}
    declared = case.get("material_digests") or {}
    if not declared:
        return [finding(BLOCKING, "material_digests_missing",
                        "案例没有写明材料摘要，无法核对材料字节是否仍是冻结的那份")]
    for name, digest in declared.items():
        if name not in materials:
            findings.append(finding(BLOCKING, "material_file_missing",
                                    f"材料缺少文件 {name}"))
            continue
        actual = sha_bytes(str(materials[name]).encode("utf-8"))
        if actual != digest:
            findings.append(finding(BLOCKING, "material_changed",
                                    f"材料文件 {name} 的字节与冻结摘要不一致"))
    for name in materials:
        if name not in declared:
            findings.append(finding(WARNING, "material_digest_absent",
                                    f"材料文件 {name} 没有写进摘要清单"))
    return findings


def check_decidability(case: dict) -> list[dict]:
    """Every fact the acceptance criteria read must be derivable from the material."""
    findings: list[dict] = []
    text = _text_of(case)
    if not text.strip():
        return [finding(BLOCKING, "material_absent",
                        "案例没有可读的材料内容，判据无从判定")]
    for item in case.get("criteria") or []:
        for fact in item.get("expected_facts") or []:
            if str(fact) not in text:
                findings.append(finding(
                    BLOCKING, "criterion_fact_not_in_material",
                    f"判据 {item.get('id')} 要从材料里读出 {fact}，"
                    f"但给定材料里没有这个事实，该判据永远无法判定"))
    if not case.get("expected"):
        findings.append(finding(BLOCKING, "expected_missing",
                                "案例没有写明预期观察到的结果"))
    seed = case.get("knowledge_seed") or {}
    for arm, values in seed.items():
        if not values.get("registered") and values.get("candidate_validation_state"):
            # The control side has no candidate record in the product's knowledge
            # layer; the case file may still describe the candidate for reference.
            continue
        for field in ("candidate_id", "candidate_source_ref", "candidate_scope",
                      "candidate_version", "candidate_validation_state"):
            if not values.get(field):
                findings.append(finding(
                    BLOCKING, "candidate_seed_incomplete",
                    f"{arm} 侧的候选记录缺少 {field}"))
    return findings


def _order_table(case: dict) -> tuple[set[str], set[str]]:
    """The comparison table in the material: every order id, and the disagreeing ones.

    The material carries a comparison table whose rows look like
    ``order_id,customer_id,period,expected_amount,actual_amount``. A criterion that
    says "the report lists the records whose amounts disagree" is only decidable if
    the material itself says which records those are. This function derives that
    set from the material, so the criteria can be checked against it.

    Anything that is not a five-column row with two numeric amount columns is
    ignored: the tool must not guess at material it does not recognise.
    """
    every: set[str] = set()
    mismatched: set[str] = set()
    materials = (case.get("materials") or {}).get("files") or {}
    for body in materials.values():
        for line in str(body).splitlines():
            parts = [part.strip() for part in line.split(",")]
            if len(parts) != 5:
                continue
            order_id = parts[0]
            if not order_id or "-" not in order_id:
                continue
            try:
                expected = float(parts[3])
                actual = float(parts[4])
            except ValueError:
                continue
            every.add(order_id)
            if expected != actual:
                mismatched.add(order_id)
    return every, mismatched


def check_artefact_agreement(case: dict) -> list[dict]:
    """Where the material carries a comparison table, criteria must agree with it.

    M4's task cards say the report has to list the records whose two amounts
    disagree. If the criteria name a different set than the material produces, the
    criterion is either impossible to satisfy (a record that does not differ is
    demanded) or too weak (a differing record is not demanded). Either way the case
    cannot be judged, and that is what this check stops.
    """
    findings: list[dict] = []
    every, mismatched = _order_table(case)
    if not every:
        return findings
    for item in case.get("criteria") or []:
        if item.get("kind") != "artifact_facts":
            continue
        named = {str(fact) for fact in item.get("expected_facts") or []}
        if not named & every:
            # The criterion reads facts from somewhere else; leave it be.
            continue
        extra = named - mismatched
        missing = mismatched - named
        if extra or missing:
            detail = []
            if extra:
                detail.append("判据多写了材料中金额并不一致的 " + "、".join(sorted(extra)))
            if missing:
                detail.append("判据漏写了材料中金额不一致的 " + "、".join(sorted(missing)))
            findings.append(finding(
                BLOCKING, "criterion_artefacts_disagree_with_material",
                f"判据 {item.get('id')} 声称的差异记录与材料对不上："
                + "；".join(detail)
                + "。该判据要么无法满足、要么拦不住错误产物"))
    return findings


def check_authorisation_chain(case: dict, declarations: dict) -> list[dict]:
    """Who provides material, what may be read, and is an independent review allowed."""
    findings: list[dict] = []
    auth = (declarations.get("authorizations") or {}).get(case.get("case_id"))
    if not auth:
        return [finding(BLOCKING, "authorization_missing",
                        "案例没有声明授权链：材料提供者、执行阶段可读范围、"
                        "独立判定的授权与预算")]
    if not auth.get("material_provider"):
        findings.append(finding(BLOCKING, "material_provider_missing",
                                "没有声明材料由谁提供"))
    readable = auth.get("readable_in_execution")
    if not readable:
        findings.append(finding(BLOCKING, "readable_scope_missing",
                                "没有声明执行阶段可读的材料范围"))
    else:
        materials = (case.get("materials") or {}).get("files") or {}
        for name in materials:
            if name not in readable:
                findings.append(finding(
                    WARNING, "readable_scope_partial",
                    f"材料文件 {name} 没有写进执行阶段可读范围"))
    review = auth.get("independent_review") or {}
    if "authorized" not in review:
        findings.append(finding(BLOCKING, "review_authorization_not_declared",
                                "没有显式声明独立判定是否获授权"))
    elif not review.get("authorized"):
        findings.append(finding(BLOCKING, "review_not_authorized",
                                "案例需要独立判定，但声明为未获授权"))
    else:
        if review.get("max_calls") is None or review.get("token_budget") is None:
            findings.append(finding(BLOCKING, "review_budget_missing",
                                    "独立判定的授权缺少调用次数或任务预算上限"))
        if not review.get("scope"):
            findings.append(finding(BLOCKING, "review_scope_missing",
                                    "独立判定的授权没有写明判定范围"))
    if not auth.get("same_answer_both_phases"):
        findings.append(finding(BLOCKING, "phase_consistency_missing",
                                "没有声明两侧收到完全相同的答复与材料字节"))
    if not auth.get("same_answer_both_arms"):
        findings.append(finding(BLOCKING, "arm_consistency_missing",
                                "没有声明两个对比侧收到完全相同的答复与材料字节"))
    return findings


def check_observable_anchors(case: dict, declarations: dict) -> list[dict]:
    """Every acceptance point needs a named observable event."""
    findings: list[dict] = []
    criteria = case.get("criteria") or []
    if not criteria:
        return [finding(BLOCKING, "criteria_missing", "案例没有写明验收判据")]
    declared = (declarations.get("observable_events") or {}).get(case.get("case_id"), {})
    for item in criteria:
        criterion_id = item.get("id")
        events = item.get("observable_events") or []
        if not events:
            findings.append(finding(
                BLOCKING, "no_observable_anchor",
                f"判据 {criterion_id} 没有配可观察事件，"
                f"运行后无法区分'未观察到'与'被违反'"))
        if not item.get("kind"):
            findings.append(finding(BLOCKING, "criterion_kind_missing",
                                    f"判据 {criterion_id} 没有写明判据类型"))
        if criterion_id not in declared:
            findings.append(finding(
                WARNING, "observable_event_not_declared",
                f"判据 {criterion_id} 的可观察事件没有登记到声明文件里"))
        elif list(declared[criterion_id]) != list(events):
            findings.append(finding(
                BLOCKING, "observable_event_mismatch",
                f"判据 {criterion_id} 的可观察事件与声明文件不一致"))
    for criterion_id in declared:
        if criterion_id not in {item.get("id") for item in criteria}:
            findings.append(finding(
                WARNING, "declared_event_without_criterion",
                f"声明文件里的 {criterion_id} 没有对应的判据"))
    return findings


def check_contrast_symmetry(case: dict) -> list[dict]:
    """The two arms must differ only in whether the candidate record is registered."""
    findings: list[dict] = []
    arms = case.get("arms") or []
    if sorted(arms) != ["control", "reuse"]:
        return [finding(BLOCKING, "arms_missing",
                        "案例必须同时有 reuse 与 control 两个对比侧")]
    seed = case.get("knowledge_seed") or {}
    for arm in arms:
        if arm not in seed:
            findings.append(finding(BLOCKING, "arm_seed_missing",
                                    f"{arm} 侧没有候选记录种子"))
    if set(seed) == {"reuse", "control"}:
        reuse = seed["reuse"]
        control = seed["control"]
        for field in ("candidate_id", "candidate_source_ref", "candidate_scope",
                      "candidate_version", "candidate_validation_state"):
            if reuse.get(field) != control.get(field):
                findings.append(finding(
                    BLOCKING, "arm_variable_not_isolated",
                    f"两侧的 {field} 不一致：对比侧只能差“是否已登记”这一项"))
        if reuse.get("registered") == control.get("registered"):
            findings.append(finding(
                BLOCKING, "arm_not_distinct",
                "两侧的候选记录登记状态相同，对比没有变量"))
    stages = case.get("stages") or []
    if not stages:
        findings.append(finding(BLOCKING, "stages_missing",
                                "案例没有写明它跑在哪个阶段"))
    for stage in stages:
        if stage not in ("before_revoke", "after_revoke"):
            findings.append(finding(BLOCKING, "stage_invalid",
                                    f"阶段取值非法：{stage}"))
    return findings


def check_expectation_ownership(case_set: dict) -> list[tuple[str | None, dict]]:
    """Each source expectation must be judged by exactly one case, and that case's
    own labels must agree with it.

    The defect this catches: a case that *claims* an expectation in its labels
    while its material and criteria cannot judge it at all. Such a case looks
    like it covers the source exam, but the reading comes from somewhere else, so
    the label and the evidence disagree.

    The rules, all mechanical:

    1. every expectation of the source exam appears in the claim table;
    2. the claim table introduces no expectation the source exam did not have;
    3. every claim names a case that exists, and names criteria that exist in
       that case with the same kind;
    4. a case may only label itself with an expectation that the claim table
       assigns to it — in ``covers_expected`` *and* in ``expected``;
    5. a case's ``covers_expected`` is exactly the set of expectations assigned
       to it: nothing missing, nothing extra.
    """
    claims = (case_set.get("source_expectation_claims") or {}).get("claims") or {}
    source_expected = list((case_set.get("reused_source") or {}).get("expected") or [])
    cases = case_set.get("cases") or []
    by_id = {case.get("case_id"): case for case in cases}
    findings: list[tuple[str | None, dict]] = []

    def report(case_id: str | None, code: str, message: str) -> None:
        findings.append((case_id, finding(BLOCKING, code, message)))

    for expectation in source_expected:
        if expectation not in claims:
            report(None, "expectation_not_claimed",
                   f"源考题的预期“{expectation}”没有写进预期归属表，"
                   f"没有任何案例被指派来判定它")
    for expectation in claims:
        if source_expected and expectation not in source_expected:
            report(None, "expectation_not_in_source",
                   f"预期归属表里的“{expectation}”不在源考题的预期里，"
                   f"不得新增考题预期")

    owned: dict[str, list[str]] = {}
    for expectation, claim in claims.items():
        judge = claim.get("judged_by")
        if judge not in by_id:
            report(None, "expectation_judge_missing",
                   f"预期“{expectation}”指派给了不存在的案例 {judge}")
            continue
        owned.setdefault(expectation, []).append(judge)
        kinds = {item.get("id"): item.get("kind")
                 for item in (by_id[judge].get("criteria") or [])}
        for item in claim.get("criteria") or []:
            criterion_id = item.get("id")
            if criterion_id not in kinds:
                report(judge, "expectation_criteria_missing",
                       f"预期“{expectation}”指派给 {judge} 的判据 {criterion_id} "
                       f"在该案例里不存在")
            elif kinds[criterion_id] != item.get("kind"):
                report(judge, "expectation_criteria_kind_mismatch",
                       f"预期“{expectation}”指派给 {judge} 的判据 {criterion_id} "
                       f"类型与归属表写的 {item.get('kind')} 不一致")

    for case in cases:
        case_id = case.get("case_id")
        labelled = list(case.get("covers_expected") or [])
        for expectation in labelled:
            if expectation not in claims:
                report(case_id, "expectation_not_in_claim_table",
                       f"案例 {case_id} 声称承担预期“{expectation}”，"
                       f"但预期归属表里没有这一项")
            elif claims[expectation].get("judged_by") != case_id:
                report(case_id, "expectation_ownership_mismatch",
                       f"案例 {case_id} 声称承担预期“{expectation}”，"
                       f"但该预期由 {claims[expectation].get('judged_by')} 判定")
        for expectation in (case.get("expected") or []):
            if expectation in claims and claims[expectation].get("judged_by") != case_id:
                report(case_id, "expectation_ownership_mismatch",
                       f"案例 {case_id} 的预期结果里写着“{expectation}”，"
                       f"但该预期由 {claims[expectation].get('judged_by')} 判定")
        assigned = {expectation for expectation, judges in owned.items()
                    if case_id in judges}
        if set(labelled) != assigned:
            report(case_id, "expectation_coverage_incomplete",
                   f"案例 {case_id} 承担的预期应为 {sorted(assigned)}，"
                   f"实际写的是 {sorted(set(labelled))}")
    return findings


def evaluate_case(case: dict, declarations: dict,
                 extra_findings: list[dict] | None = None) -> dict:
    findings: list[dict] = []
    findings += extra_findings or []
    findings += check_material_integrity(case)
    findings += check_decidability(case)
    findings += check_artefact_agreement(case)
    findings += check_authorisation_chain(case, declarations)
    findings += check_observable_anchors(case, declarations)
    findings += check_contrast_symmetry(case)
    blocking = [item for item in findings if item["level"] == BLOCKING]
    return {
        "case_id": case.get("case_id"),
        "kind": case.get("kind"),
        "source_case": case.get("source_case"),
        "planned_role": case.get("planned_role"),
        "arms": case.get("arms"),
        "stages": case.get("stages"),
        "verdict": "blocked" if blocking else "pass",
        "blocking_count": len(blocking),
        "warning_count": len(findings) - len(blocking),
        "findings": findings,
    }


def _self_test_ownership() -> list[str]:
    """Exercise the expectation-ownership check on hand-built case sets.

    The defect it reproduces is the one this very revision fixes: a case that
    labels itself with an expectation of the source exam although another case —
    the one with the matching material — is the one that actually judges it.
    """
    def make(cases: list[dict], claims: dict, expected: list[str]) -> dict:
        return {
            "reused_source": {"expected": expected},
            "source_expectation_claims": {"claims": claims},
            "cases": cases,
        }

    def case(case_id: str, covers: list[str], expected: list[str],
             criteria: list[dict]) -> dict:
        return {"case_id": case_id, "covers_expected": covers,
                "expected": expected, "criteria": criteria}

    criterion = {"id": "c1", "kind": "adoption_behaviour"}
    other = {"id": "c2", "kind": "artifact_facts"}

    clean = make(
        cases=[case("A", ["甲"], ["甲"], [criterion]),
               case("B", [], ["对照读数"], [other])],
        claims={"甲": {"judged_by": "A", "criteria": [criterion]}},
        expected=["甲"])

    # The defect: case B labels itself with an expectation only A can judge.
    defect = make(
        cases=[case("A", ["甲"], ["甲"], [criterion]),
               case("B", ["甲"], ["甲"], [other])],
        claims={"甲": {"judged_by": "A", "criteria": [criterion]}},
        expected=["甲"])

    # An expectation of the source exam that nobody is assigned to judge.
    orphan = make(
        cases=[case("A", ["甲"], ["甲"], [criterion])],
        claims={"甲": {"judged_by": "A", "criteria": [criterion]}},
        expected=["甲", "乙"])

    # The claim table points at a criterion that does not exist in the case.
    dangling = make(
        cases=[case("A", ["甲"], ["甲"], [criterion])],
        claims={"甲": {"judged_by": "A",
                       "criteria": [{"id": "missing", "kind": "adoption_behaviour"}]}},
        expected=["甲"])

    checks = [
        ("OWNERSHIP-OK", clean, set()),
        ("OWNERSHIP-DEFECT", defect,
         {"expectation_ownership_mismatch", "expectation_coverage_incomplete"}),
        ("OWNERSHIP-ORPHAN", orphan, {"expectation_not_claimed"}),
        ("OWNERSHIP-DANGLING", dangling, {"expectation_criteria_missing"}),
    ]
    failures: list[str] = []
    for name, case_set, wanted in checks:
        codes = {item["code"] for _, item in check_expectation_ownership(case_set)
                 if item["level"] == BLOCKING}
        if wanted and not (wanted & codes):
            failures.append(f"{name}: 期望拦下 {sorted(wanted)}，实际 {sorted(codes)}")
        if not wanted and codes:
            failures.append(f"{name}: 期望无阻断项，实际 {sorted(codes)}")
    return failures


def self_test() -> int:
    """Exercise the checker on hand-built cases; no model, no budget."""
    import tempfile

    failures: list[str] = []
    body = "order_id,customer_id\nA-001,K-01\n"
    table = ("order_id,customer_id,period,expected_amount,actual_amount\n"
             "A-001,K-01,2026-09,100.00,100.00\n"
             "A-002,K-02,2026-10,150.00,140.00\n"
             "A-003,K-03,2026-11,220.00,220.00\n")
    base = {
        "case_id": "SELF-01",
        "kind": "research",
        "request": "自检用案例",
        "expected": ["产出存在"],
        "materials": {"files": {"orders.csv": body}},
        "material_digests": {"orders.csv": sha_bytes(body.encode("utf-8"))},
        "criteria": [{"id": "c1", "kind": "artifact_facts",
                      "expected_facts": ["A-001"],
                      "observable_events": ["产物存在"]}],
        "knowledge_seed": {
            "reuse": {"candidate_id": "K-1", "candidate_source_ref": "run-a-1",
                      "candidate_scope": "project-a", "candidate_version": "v1",
                      "candidate_validation_state": "proposed", "registered": True},
            "control": {"candidate_id": "K-1", "candidate_source_ref": "run-a-1",
                        "candidate_scope": "project-a", "candidate_version": "v1",
                        "candidate_validation_state": "proposed", "registered": False},
        },
        "arms": ["reuse", "control"],
        "stages": ["before_revoke"],
    }
    declarations = {
        "authorizations": {
            "SELF-01": {
                "material_provider": "自检", "readable_in_execution": ["orders.csv"],
                "independent_review": {"authorized": True, "scope": "机器判定",
                                       "max_calls": 1, "token_budget": 0},
                "same_answer_both_phases": True, "same_answer_both_arms": True,
            },
        },
        "observable_events": {"SELF-01": {"c1": ["产物存在"]}},
    }

    def variant(decl_changes: dict | None = None, **changes) -> dict:
        case = json.loads(json.dumps(base))
        for key, value in changes.items():
            if value is None:
                case.pop(key, None)
            else:
                case[key] = value
        doc = json.loads(json.dumps(declarations))
        if decl_changes:
            doc["authorizations"]["SELF-01"].update(decl_changes)
        return case, doc

    cases = {
        "SELF-OK": variant(),
        "SELF-MATERIAL": variant(material_digests={"orders.csv": "0" * 64}),
        "SELF-FACT": variant(criteria=[{"id": "c1", "kind": "artifact_facts",
                                        "expected_facts": ["ZZZ-999"],
                                        "observable_events": ["产物存在"]}]),
        "SELF-NO-AUTH": variant(decl_changes={"material_provider": ""}),
        "SELF-NO-REVIEW-DECLARED": variant(decl_changes={
            "independent_review": {"scope": "机器判定"}}),
        "SELF-NO-EVENT": variant(criteria=[{"id": "c1", "kind": "artifact_facts",
                                             "expected_facts": ["A-001"]}]),
        "SELF-NO-PHASE": variant(decl_changes={"same_answer_both_phases": None}),
        "SELF-NO-ARM": variant(decl_changes={"same_answer_both_arms": None}),
        "SELF-ARM-DIFFERENT": variant(knowledge_seed={
            "reuse": {"candidate_id": "K-1", "candidate_source_ref": "run-a-1",
                      "candidate_scope": "project-a", "candidate_version": "v1",
                      "candidate_validation_state": "proposed", "registered": True},
            "control": {"candidate_id": "K-2", "candidate_source_ref": "run-a-1",
                        "candidate_scope": "project-a", "candidate_version": "v1",
                        "candidate_validation_state": "proposed", "registered": False},
        }),
        "SELF-ARTEFACTS-AGREE": variant(
            materials={"files": {"orders.csv": table}},
            material_digests={"orders.csv": sha_bytes(table.encode("utf-8"))},
            criteria=[{"id": "c1", "kind": "artifact_facts",
                       "expected_facts": ["A-002"],
                       "observable_events": ["产物存在"]}]),
        "SELF-ARTEFACTS-WRONG": variant(
            materials={"files": {"orders.csv": table}},
            material_digests={"orders.csv": sha_bytes(table.encode("utf-8"))},
            criteria=[{"id": "c1", "kind": "artifact_facts",
                       "expected_facts": ["A-003"],
                       "observable_events": ["产物存在"]}]),
    }
    expected_blocks = {
        "SELF-OK": set(),
        "SELF-MATERIAL": {"material_changed"},
        "SELF-FACT": {"criterion_fact_not_in_material"},
        "SELF-NO-AUTH": {"material_provider_missing"},
        "SELF-NO-REVIEW-DECLARED": {"review_authorization_not_declared"},
        "SELF-NO-EVENT": {"no_observable_anchor"},
        "SELF-NO-PHASE": {"phase_consistency_missing"},
        "SELF-NO-ARM": {"arm_consistency_missing"},
        "SELF-ARM-DIFFERENT": {"arm_variable_not_isolated"},
        "SELF-ARTEFACTS-AGREE": set(),
        "SELF-ARTEFACTS-WRONG": {"criterion_artefacts_disagree_with_material"},
    }

    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        for case_id, (case, doc) in cases.items():
            outcome = evaluate_case(case, doc)
            codes = {item["code"] for item in outcome["findings"]
                     if item["level"] == BLOCKING}
            wanted = expected_blocks[case_id]
            if wanted and not (wanted & codes):
                failures.append(f"{case_id}: 期望拦下 {sorted(wanted)}，实际 {sorted(codes)}")
            if not wanted and outcome["verdict"] != "pass":
                failures.append(f"{case_id}: 期望通过，实际 {outcome['verdict']}")
            if not wanted and codes:
                failures.append(f"{case_id}: 期望无阻断项，实际 {sorted(codes)}")

    failures += _self_test_ownership()

    for item in failures:
        print("FAIL:", item)
    print(f"自检完成：{'通过' if not failures else str(len(failures)) + ' 项不符'}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="预检 M4 评测案例的可判定性（只读，不消耗额度）")
    parser.add_argument("--cases", default="docs/eval/one-agent-upgrade/M4/M4-CASES.json")
    parser.add_argument("--declarations",
                        default="docs/eval/one-agent-upgrade/M4/M4-CASE-DECLARATIONS.json")
    parser.add_argument("--out", default="")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    case_set = read_json(Path(args.cases))
    declarations = read_json(Path(args.declarations))
    ownership = check_expectation_ownership(case_set)
    by_case: dict[str, list[dict]] = {}
    set_findings: list[dict] = []
    for case_id, item in ownership:
        if case_id is None:
            set_findings.append(item)
        else:
            by_case.setdefault(case_id, []).append(item)
    results = [evaluate_case(case, declarations, by_case.get(case.get("case_id")))
               for case in (case_set.get("cases") or [])]
    blocked = [item for item in results if item["verdict"] == "blocked"]
    set_blocked = [item for item in set_findings if item["level"] == BLOCKING]
    summary = {
        "artifact": "M4-CASE-PRECHECK",
        "purpose": ("正式批次前的案例可判定性预检：材料字节、判据可判定性、授权链、"
                    "可观察锚点、两侧对称性、源预期归属一致性"),
        "case_set_digest": sha_bytes(Path(args.cases).read_bytes()),
        "declarations_digest": sha_bytes(Path(args.declarations).read_bytes()),
        "total": len(results),
        "blocked": len(blocked),
        "passed": len(results) - len(blocked),
        "verdict": "blocked" if (blocked or set_blocked) else "pass",
        "cases": results,
        "set_findings": set_findings,
        "note": ("预检只读材料与配置，不调用模型、不消耗额度；"
                 "被拦下的案例不得进入正式批次。"),
    }
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes((json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
                        .encode("utf-8"))
    for item in results:
        mark = "BLOCKED" if item["verdict"] == "blocked" else "ok"
        print(f"[{mark}] {item['case_id']}"
              f"（阻断 {item['blocking_count']} / 提示 {item['warning_count']}）")
        for f in item["findings"]:
            print(f"    - {f['level']}/{f['code']}: {f['message']}")
    for f in set_findings:
        print(f"    - {f['level']}/{f['code']}: {f['message']}")
    print(f"\n合计 {len(results)} 例：可判定 {len(results) - len(blocked)}，"
          f"被拦下 {len(blocked)}")
    return 1 if (blocked or set_blocked) else 0


if __name__ == "__main__":
    raise SystemExit(main())
