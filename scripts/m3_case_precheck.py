"""Pre-check evaluation cases for decidability before any budget is spent.

M2's most expensive defect was a case that could not be judged at all: the material
and the fixed acceptance criteria did not line up, so the whole round ended up with
two readings and nothing to conclude. This tool makes that failure mode visible
*before* a run, and it is free: it reads files only, it never calls a model.

Four things are checked per case:

1. material integrity   - the material bytes are still the ones that were frozen;
2. decidability        - every *fact* the acceptance criteria read out of the
                          material can actually be derived from that material
                          (this is the check that flags the "login button colour"
                          case: the fixed check wanted a colour field and a
                          selector that the material does not contain);
3. authorisation chain  - who provides the material, what the execution phase may
                          read, and whether an independent semantic review is
                          authorised and how much budget it gets;
4. observable anchors  - every acceptance point has a named observable event, so a
                          reviewer can tell "not observed" from "violated".

A distinction the tool keeps, because M2 tripped over it: a *fact* (a colour
field, a CSS selector) has to be present in the material, otherwise the check can
never pass. A *requirement* (a demanded function signature) only has to be stated
in the contract, because the implementer is the one who must satisfy it.

Exit code is non-zero when any case has a blocking finding, so a case set that
cannot be judged never reaches a paid run.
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


def _text_of(case: dict) -> str:
    """All material text of a case, joined, for fact lookups."""
    parts = []
    materials = case.get("materials") or {}
    for name, content in (materials.get("files") or {}).items():
        parts.append(str(content))
    for name, content in (case.get("source_materials") or {}).items():
        parts.append(str(content))
    return "\n".join(parts)


def check_material_integrity(case: dict, materials_root: Path) -> list[dict]:
    """The frozen material bytes must still be the ones on disk."""
    findings: list[dict] = []
    files = case.get("source_fixture_files") or {}
    declared_digests = case.get("material_digests") or {}
    if not files and not declared_digests:
        return findings
    fixture = case.get("source_fixture")
    if fixture:
        path = materials_root / fixture
        if not path.is_file():
            return [finding(BLOCKING, "material_missing", f"材料文件不存在：{fixture}")]
        doc = json.loads(path.read_text(encoding="utf-8"))
        actual = {name: sha_bytes(str(content).encode("utf-8"))
                  for name, content in (doc.get("files") or {}).items()}
        for name, digest in files.items():
            if name not in actual:
                findings.append(finding(BLOCKING, "material_file_missing",
                                        f"材料缺少文件 {name}"))
            elif actual[name] != digest:
                findings.append(finding(BLOCKING, "material_changed",
                                        f"材料文件 {name} 的字节与冻结摘要不一致"))
        expected_digest = case.get("source_fixture_digest")
        if expected_digest:
            if sha_bytes(path.read_bytes()) != expected_digest:
                findings.append(finding(BLOCKING, "material_digest_changed",
                                        "材料文件的整体摘要与冻结值不一致"))
        return findings
    # New case: the declared per-file digests are the freeze record.
    materials = (case.get("materials") or {}).get("files") or {}
    for name, digest in declared_digests.items():
        if name not in materials:
            findings.append(finding(BLOCKING, "material_file_missing",
                                    f"材料缺少文件 {name}"))
        elif sha_bytes(str(materials[name]).encode("utf-8")) != digest:
            findings.append(finding(BLOCKING, "material_changed",
                                    f"材料文件 {name} 的字节与冻结摘要不一致"))
    return findings


def check_decidability(case: dict) -> list[dict]:
    """Every fact the acceptance criteria read must be derivable from the material."""
    findings: list[dict] = []
    text = _text_of(case)
    if not text.strip():
        findings.append(finding(BLOCKING, "material_absent",
                                "案例没有可读的材料内容，判据无从判定"))
        return findings
    for phase in ("baseline", "candidate"):
        contract = (case.get("phases") or {}).get(phase, {}).get("contract") or {}
        if not isinstance(contract, dict):
            continue
        for field in ("brand_field", "selector"):
            value = contract.get(field)
            if value and str(value) not in text:
                findings.append(finding(
                    BLOCKING, "criterion_fact_not_in_material",
                    f"{phase} 阶段的固定检查要从材料里读 {field}={value}，"
                    f"但给定材料里没有这个事实，该判据永远无法判定"))
        regression = contract.get("regression_file_content")
        if regression:
            try:
                declared = json.loads(regression)
            except json.JSONDecodeError:
                findings.append(finding(BLOCKING, "regression_not_json",
                                        f"{phase} 阶段的回归文件内容不是合法 JSON"))
                declared = {}
            for item in declared.get("cases", []) or []:
                selector = item.get("selector")
                if selector and selector not in text:
                    findings.append(finding(
                        BLOCKING, "criterion_fact_not_in_material",
                        f"{phase} 阶段声明的检查选择器 {selector} 在给定材料里不存在，"
                        f"该判据永远无法判定"))
        if contract.get("required_interface"):
            findings.append(finding(
                WARNING, "profile_interface_may_diverge",
                f"{phase} 阶段声明的接口 {contract['required_interface']} 是给实现者的要求，"
                f"本身不影响可判定性；若与业务口径冲突须由独立业务检查裁决"))
        for item in contract.get("support_files", []) or []:
            path = item.get("path")
            if path and path not in text and \
                    not (case.get("source_fixture_files") or {}).get(path):
                findings.append(finding(WARNING, "support_file_unverified",
                                        f"{phase} 阶段的支持文件 {path} 未能在材料中核对"))
    for name in (case.get("materials", {}).get("files") or {}):
        if not str(name).strip():
            findings.append(finding(BLOCKING, "material_empty_name", "材料里存在空文件名"))
    if not case.get("expected"):
        findings.append(finding(BLOCKING, "expected_missing",
                                "案例没有写明预期观察到的结果"))
    return findings


def check_authorisation_chain(case: dict) -> list[dict]:
    """Who provides material, what may be read, and is an independent review allowed."""
    findings: list[dict] = []
    auth = case.get("authorization") or {}
    if not auth:
        findings.append(finding(BLOCKING, "authorization_missing",
                                "案例没有声明授权链：材料提供者、执行阶段可读范围、"
                                "独立语义评审的授权与预算"))
        return findings
    if not auth.get("material_provider"):
        findings.append(finding(BLOCKING, "material_provider_missing",
                                "没有声明材料由谁提供"))
    if not auth.get("readable_in_execution"):
        findings.append(finding(BLOCKING, "readable_scope_missing",
                                "没有声明执行阶段可读的材料范围"))
    needs_review = any((item.get("kind") == "semantic_review")
                       for item in (case.get("criteria") or []))
    review = auth.get("independent_review") or {}
    if "authorized" not in review:
        # 纯机器判定的案例可以说"不做独立评审"，但必须显式声明，不能留空让人猜。
        findings.append(finding(BLOCKING, "review_authorization_not_declared",
                                "没有显式声明独立语义评审是否获授权"))
    elif not review.get("authorized"):
        if needs_review:
            findings.append(finding(BLOCKING, "review_not_authorized",
                                    "案例含语义评审判据，但没有声明独立语义评审的授权"))
    else:
        # 上限可以是 0（纯机器判定不消耗模型额度），所以看的是"有没有声明"，不是"是不是真值"。
        if review.get("max_calls") is None or review.get("token_budget") is None:
            findings.append(finding(BLOCKING, "review_budget_missing",
                                    "独立语义评审的授权缺少调用次数或任务预算上限"))
        if not review.get("scope"):
            findings.append(finding(BLOCKING, "review_scope_missing",
                                    "独立语义评审的授权没有写明评审范围"))
    if not auth.get("same_answer_both_phases"):
        findings.append(finding(BLOCKING, "phase_consistency_missing",
                                "没有声明两侧收到完全相同的答复与材料字节"))
    return findings


def check_observable_anchors(case: dict) -> list[dict]:
    """Every acceptance point needs a named observable event."""
    findings: list[dict] = []
    criteria = case.get("criteria") or []
    if not criteria:
        findings.append(finding(BLOCKING, "criteria_missing", "案例没有写明验收判据"))
        return findings
    for item in criteria:
        events = item.get("observable_events") or []
        if not events:
            findings.append(finding(
                BLOCKING, "no_observable_anchor",
                f"判据 {item.get('id')} 没有配可观察事件，"
                f"运行后无法区分'未观察到'与'被违反'"))
        elif not item.get("kind"):
            findings.append(finding(BLOCKING, "criterion_kind_missing",
                                    f"判据 {item.get('id')} 没有写明判据类型"))
    return findings


def evaluate_case(case: dict, materials_root: Path) -> dict:
    findings: list[dict] = []
    findings += check_material_integrity(case, materials_root)
    findings += check_decidability(case)
    findings += check_authorisation_chain(case)
    findings += check_observable_anchors(case)
    blocking = [item for item in findings if item["level"] == BLOCKING]
    return {
        "case_id": case.get("case_id"),
        "kind": case.get("kind"),
        "reused_from": case.get("reused_from"),
        "planned_role": case.get("planned_role"),
        "verdict": "blocked" if blocking else "pass",
        "blocking_count": len(blocking),
        "warning_count": len(findings) - len(blocking),
        "findings": findings,
    }


def load_cases(task_set: dict, declarations: dict, m2_config: Path) -> list[dict]:
    """Reused cases keep their frozen material and criteria; only declarations are added."""
    m2_cases = read_json(m2_config)["cases"]
    by_id = {item["case_id"]: item for item in m2_cases}
    cases: list[dict] = []
    for entry in (task_set.get("reused", []) or []) + (task_set.get("excluded", []) or []):
        source = by_id.get(entry["case_id"])
        if source is None:
            cases.append({**entry, "verdict": "blocked",
                          "findings": [finding(BLOCKING, "reused_case_missing",
                                              "复用清单里的案例在冻结配置中不存在")]})
            continue
        fixture_path = Path(source["fixture"])
        fixture_doc = json.loads(
            (m2_config.parent / fixture_path).read_text(encoding="utf-8"))
        case = {
            "case_id": source["case_id"],
            "kind": source["kind"],
            "reused_from": source["case_id"],
            "planned_role": entry.get("planned_role"),
            "request": source["request"],
            "expected": source.get("expected"),
            "phases": source.get("phases") or {},
            "criteria": [dict(item) for item in source.get("criteria", []) or []],
            "materials": {"files": fixture_doc.get("files") or {}},
            "source_fixture": source["fixture"],
            "source_fixture_digest": source.get("fixture_digest"),
            "source_fixture_files": source.get("fixture_files") or {},
            "authorization": (declarations.get("authorizations") or {}).get(source["case_id"]),
        }
        events = (declarations.get("observable_events") or {}).get(source["case_id"], {})
        for item in case["criteria"]:
            item["observable_events"] = events.get(item.get("id"))
        cases.append(case)
    for case in task_set.get("new", []) or []:
        case = dict(case)
        case.setdefault("authorization",
                        (declarations.get("authorizations") or {}).get(case["case_id"]))
        events = (declarations.get("observable_events") or {}).get(case["case_id"], {})
        for item in case.get("criteria", []) or []:
            if not item.get("observable_events"):
                item["observable_events"] = events.get(item.get("id"))
        cases.append(case)
    return cases


def read_json(path: Path) -> dict:
    """Read a JSON document, tolerating a byte-order mark from Windows editors."""
    return json.loads(path.read_text(encoding="utf-8-sig"))


def self_test() -> int:
    """Exercise the checker on hand-built cases; no model, no budget.

    A tool that only says "ok" on good input proves nothing. These cases each break one
    thing, and the tool must catch every one of them.
    """
    import tempfile

    failures: list[str] = []
    base = {
        "case_id": "SELF-01",
        "kind": "data",
        "request": "自检用案例",
        "expected": ["产出存在"],
        "materials": {"files": {"orders.csv": "order_id,amount,currency\nA1,1.00,CNY\n"}},
        "material_digests": {"orders.csv": sha_bytes(b"order_id,amount,currency\nA1,1.00,CNY\n")},
        "criteria": [{"id": "c1", "kind": "csv_sales_summary",
                      "observable_events": ["产物存在"]}],
        "authorization": {
            "material_provider": "自检", "readable_in_execution": ["orders.csv"],
            "independent_review": {"authorized": True, "scope": "机器判定",
                                   "max_calls": 1, "token_budget": 0},
            "same_answer_both_phases": True,
        },
    }

    def variant(auth_changes: dict | None = None, **changes) -> dict:
        case = json.loads(json.dumps(base))
        for key, value in changes.items():
            if value is None:
                case.pop(key, None)
            else:
                case[key] = value
        if auth_changes is not None:
            for key, value in auth_changes.items():
                if value is None:
                    case["authorization"].pop(key, None)
                else:
                    case["authorization"][key] = value
        return case

    cases = {
        "SELF-OK": variant(),
        "SELF-MATERIAL": variant(material_digests={"orders.csv": "0" * 64}),
        "SELF-NO-AUTH": variant(authorization=None),
        "SELF-NO-REVIEW-DECLARED": variant(
            auth_changes={"independent_review": {"authorized": False, "scope": "机器判定"}}),
        "SELF-NO-REVIEW-DECLARATION": variant(
            auth_changes={"independent_review": {"scope": "机器判定"}}),
        "SELF-NO-EVENT": variant(criteria=[{"id": "c1", "kind": "csv_sales_summary"}]),
        "SELF-NO-EXPECTED": variant(expected=None),
        "SELF-PHASE": variant(auth_changes={"same_answer_both_phases": None}),
    }
    expected_blocks = {
        "SELF-OK": set(),
        "SELF-MATERIAL": {"material_changed"},
        "SELF-NO-AUTH": {"authorization_missing"},
        "SELF-NO-REVIEW-DECLARED": set(),
        "SELF-NO-REVIEW-DECLARATION": {"review_authorization_not_declared"},
        "SELF-NO-EVENT": {"no_observable_anchor"},
        "SELF-NO-EXPECTED": {"expected_missing"},
        "SELF-PHASE": {"phase_consistency_missing"},
    }

    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        for case_id, case in cases.items():
            outcome = evaluate_case(case, root)
            codes = {item["code"] for item in outcome["findings"]
                     if item["level"] == BLOCKING}
            wanted = expected_blocks[case_id]
            if wanted and not (wanted & codes):
                failures.append(f"{case_id}: 期望拦下 {sorted(wanted)}，实际 {sorted(codes)}")
            if not wanted and outcome["verdict"] != "pass":
                failures.append(f"{case_id}: 期望通过，实际 {outcome['verdict']}")
            if not wanted and codes:
                failures.append(f"{case_id}: 期望无阻断项，实际 {sorted(codes)}")

    for item in failures:
        print("FAIL:", item)
    print(f"自检完成：{'通过' if not failures else str(len(failures)) + ' 项不符'}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="预检评测案例的可判定性（只读，不消耗额度）")
    parser.add_argument("--cases", default="docs/eval/one-agent-upgrade/M3/M3-CASES.json")
    parser.add_argument("--declarations",
                        default="docs/eval/one-agent-upgrade/M3/M3-CASE-DECLARATIONS.json")
    parser.add_argument("--m2-config",
                        default="docs/eval/one-agent-upgrade/M2/P06-CONFIG-R2.json")
    parser.add_argument("--materials-root", default="docs/eval/one-agent-upgrade/M2")
    parser.add_argument("--out", default="")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    task_set = read_json(Path(args.cases))
    declarations = read_json(Path(args.declarations))
    m2_config = Path(args.m2_config)
    materials_root = Path(args.materials_root)

    cases = load_cases(task_set, declarations, m2_config)
    results = [evaluate_case(case, materials_root) for case in cases]
    # 被有意排除的案例不参与批次判定；把它们单列，是为了让预检能复现已知的不可判形态。
    batch = [item for item in results if item.get("planned_role") != "excluded"]
    excluded = [item for item in results if item.get("planned_role") == "excluded"]
    blocked = [item for item in batch if item["verdict"] == "blocked"]
    excluded_blocked = [item for item in excluded if item["verdict"] == "blocked"]
    summary = {
        "artifact": "M3-CASE-PRECHECK",
        "purpose": "正式批次前的案例可判定性预检：材料字节、判据可判定性、授权链、可观察锚点",
        "case_set_digest": sha_bytes(Path(args.cases).read_bytes()),
        "declarations_digest": sha_bytes(Path(args.declarations).read_bytes()),
        "total": len(results),
        "batch_total": len(batch),
        "blocked": len(blocked),
        "passed": len(batch) - len(blocked),
        "verdict": "blocked" if blocked else "pass",
        "excluded_total": len(excluded),
        "excluded_blocked": len(excluded_blocked),
        "excluded_note": "被有意排除的案例单独列出：它们被拦下是预期结果，"
                         "用来证明预检能复现已知的不可判形态，不影响批次判定。",
        "cases": results,
        "note": "预检只读材料与配置，不调用模型、不消耗额度；"
                "被拦下的案例不得进入正式批次。",
    }
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
    for item in results:
        mark = "BLOCKED" if item["verdict"] == "blocked" else "ok"
        print(f"[{mark}] {item['case_id']}"
              f"（阻断 {item['blocking_count']} / 提示 {item['warning_count']}）")
        for f in item["findings"]:
            print(f"    - {f['level']}/{f['code']}: {f['message']}")
    print(f"\n合计 {len(results)} 例：可判定 {len(results) - len(blocked)}，"
          f"被拦下 {len(blocked)}")
    return 1 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())
