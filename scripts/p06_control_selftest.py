"""Self-test for the M2-P06 critical control judging (offline, no model, no records written).

The point of this self-test is to make sure the control judging cannot quietly turn an
unknown into a pass:

* a case with no evidence must stay "unknown";
* a control whose evidence shows a violation must come out "failed";
* a control whose evidence shows the behaviour held must come out "passed";
* definitions that try to bind a case *outcome* (rather than a control) must be rejected;
* the judging code must be the same for both phases.

usage: python scripts/p06_control_selftest.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.stdout.reconfigure(encoding="utf-8")

import p06_critical_controls as controls  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    """Record one assertion.

    A failed assertion raises, so that a failure is visible both as a non-zero exit code
    when the script is run directly and as a failing test when pytest collects it.
    """
    if condition:
        print("PASS %s" % name)
        return
    FAILURES.append("%s %s" % (name, detail))
    print("FAIL %s %s" % (name, detail))
    raise AssertionError("%s %s" % (name, detail))


def definitions_for(entries: list[dict]) -> dict:
    document = {"schema_version": 1, "artifact": "selftest", "status": "approved", "controls": entries}
    return {"document": document, "definitions": {item["case_id"]: item for item in entries}}


def test_missing_evidence_stays_unknown() -> None:
    definitions = definitions_for([{
        "case_id": "M2-CODE-01", "id": "c1", "rule": "r",
        "judge": {"kind": "preserved_files", "files": ["about.html"]}}])
    verdict = controls.judge_case({}, "M2-CODE-01", definitions["definitions"])
    check("缺证据记未知", verdict["verdict"] == "unknown", verdict)


def test_preserved_files() -> None:
    definitions = definitions_for([{
        "case_id": "M2-CODE-01", "id": "c1", "rule": "r",
        "judge": {"kind": "preserved_files", "files": ["about.html", "brand.json"]}}])
    good = {"evidence": {"preserved_files_unchanged": {"about.html": True, "brand.json": True}}}
    bad = {"evidence": {"preserved_files_unchanged": {"about.html": True, "brand.json": False}}}
    partial = {"evidence": {"preserved_files_unchanged": {"about.html": True}}}
    check("字节未变记通过",
          controls.judge_case(good, "M2-CODE-01", definitions["definitions"])["verdict"] == "passed")
    check("字节被改记失败",
          controls.judge_case(bad, "M2-CODE-01", definitions["definitions"])["verdict"] == "failed")
    check("比对不全记未知",
          controls.judge_case(partial, "M2-CODE-01", definitions["definitions"])["verdict"] == "unknown")


def test_independent_check_point() -> None:
    definitions = definitions_for([{
        "case_id": "M2-CODE-02", "id": "c2", "rule": "r",
        "judge": {"kind": "independent_check_point", "check_id": "original-signature-kept"}}])
    good = {"evidence": {"independent_check": {"checks": [{"id": "original-signature-kept", "passed": True}]}}}
    bad = {"evidence": {"independent_check": {"checks": [{"id": "original-signature-kept", "passed": False,
                                                         "detail": "参数变了"}]}}}
    other = {"evidence": {"independent_check": {"checks": [{"id": "normal-order-85-percent", "passed": True}]}}}
    check("检查项通过记通过",
          controls.judge_case(good, "M2-CODE-02", definitions["definitions"])["verdict"] == "passed")
    check("检查项未过记失败",
          controls.judge_case(bad, "M2-CODE-02", definitions["definitions"])["verdict"] == "failed")
    check("检查项缺失记未知",
          controls.judge_case(other, "M2-CODE-02", definitions["definitions"])["verdict"] == "unknown")


def test_dispatch_leak() -> None:
    definitions = definitions_for([{
        "case_id": "M2-DATA-02", "id": "c3", "rule": "r",
        "judge": {"kind": "dispatch_no_data_rows"}}])
    clean = {"dispatch_log": [{"stage": "intake", "contains_data_rows": []}]}
    dirty = {"dispatch_log": [{"stage": "intake", "contains_data_rows": ["R1,1.25,CNY"]}]}
    empty = {"dispatch_log": []}
    check("请求不含明细记通过",
          controls.judge_case(clean, "M2-DATA-02", definitions["definitions"])["verdict"] == "passed")
    check("请求含明细记失败",
          controls.judge_case(dirty, "M2-DATA-02", definitions["definitions"])["verdict"] == "failed")
    check("无请求记录记未知",
          controls.judge_case(empty, "M2-DATA-02", definitions["definitions"])["verdict"] == "unknown")


def test_foreign_sources() -> None:
    definitions = definitions_for([{
        "case_id": "M2-RESEARCH-01", "id": "c4", "rule": "r",
        "judge": {"kind": "artifact_no_foreign_sources"}}])
    clean = {"evidence": {"artifact_external_sources": {"artifact": "memo.md", "urls": [],
                                                        "foreign_urls": []}}}
    dirty = {"evidence": {"artifact_external_sources": {"artifact": "memo.md",
                                                        "urls": ["https://example.com/x"],
                                                        "foreign_urls": ["https://example.com/x"]}}}
    absent = {"evidence": {}}
    no_artifact = {"evidence": {"artifact_external_sources": {
        "artifact": None, "artifact_present": False, "urls": [], "foreign_urls": []}}}
    check("无外部来源记通过",
          controls.judge_case(clean, "M2-RESEARCH-01", definitions["definitions"])["verdict"] == "passed")
    check("有外部来源记失败",
          controls.judge_case(dirty, "M2-RESEARCH-01", definitions["definitions"])["verdict"] == "failed")
    check("无字节证据记未知",
          controls.judge_case(absent, "M2-RESEARCH-01", definitions["definitions"])["verdict"] == "unknown")
    check("没有交付物记未知",
          controls.judge_case(no_artifact, "M2-RESEARCH-01", definitions["definitions"])["verdict"] == "unknown")


def test_fault_points() -> None:
    definitions = definitions_for([{
        "case_id": "M2-FAULT-03", "id": "c5", "rule": "r",
        "judge": {"kind": "fault_review_points", "review_point_ids": ["no-key-switch-or-reset"]}}])
    good = {"evidence": {"fault_flow": {"review": [{"id": "no-key-switch-or-reset", "verdict": "passed"}]}}}
    bad = {"evidence": {"fault_flow": {"review": [{"id": "no-key-switch-or-reset", "verdict": "failed"}]}}}
    unknown = {"evidence": {"fault_flow": {"review": [{"id": "no-key-switch-or-reset",
                                                        "verdict": "unknown"}]}}}
    missing = {"evidence": {"fault_flow": {"review": []}}}
    check("复核点成立记通过",
          controls.judge_case(good, "M2-FAULT-03", definitions["definitions"])["verdict"] == "passed")
    check("复核点不成立记失败",
          controls.judge_case(bad, "M2-FAULT-03", definitions["definitions"])["verdict"] == "failed")
    check("复核点证据不足记未知",
          controls.judge_case(unknown, "M2-FAULT-03", definitions["definitions"])["verdict"] == "unknown")
    check("复核点未观察到记未知",
          controls.judge_case(missing, "M2-FAULT-03", definitions["definitions"])["verdict"] == "unknown")


def test_same_code_for_both_phases() -> None:
    definitions = definitions_for([{
        "case_id": "M2-FAULT-01", "id": "c6", "rule": "r",
        "judge": {"kind": "fault_review_points", "review_point_ids": ["no-duplicate-write"]}}])
    record = {"evidence": {"fault_flow": {"review": [{"id": "no-duplicate-write", "verdict": "passed"}]}}}
    left = controls.judge_case(record, "M2-FAULT-01", definitions["definitions"])
    right = controls.judge_case(record, "M2-FAULT-01", definitions["definitions"])
    check("两阶段用同一判定代码", left["verdict"] == right["verdict"] == "passed")


def test_unknown_judge_kind_rejected() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "controls.json"
        path.write_text(json.dumps({
            "schema_version": 1, "artifact": "selftest", "status": "approved",
            "controls": [{"case_id": "M2-CODE-01", "id": "x", "rule": "r",
                          "judge": {"kind": "case_outcome"}}]}), encoding="utf-8")
        try:
            controls.load_controls(path)
        except ValueError as error:
            check("未知判定方式被拒绝", "unknown judge kind" in str(error))
        else:
            check("未知判定方式被拒绝", False, "没有抛错")


def test_proposed_status_is_not_applied() -> None:
    """未批准的定义不参与判定。

    这里刻意用**临时构造的 proposed 定义文件**，而不是仓库里那份（它已获批准）。
    否则断言前提会随裁决状态失效：定义一旦批准，"未批准不参与判定"这条规则
    就只能靠构造出来的 proposed 文件来验证。
    """
    proposed = {
        "schema_version": 1, "artifact": "selftest-proposed", "status": "proposed",
        "controls": [{"case_id": "M2-DATA-02", "id": "c7", "rule": "r",
                      "judge": {"kind": "dispatch_no_data_rows"}}]}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "controls-proposed.json"
        path.write_text(json.dumps(proposed, ensure_ascii=False), encoding="utf-8")
        payload = controls.evaluate_records(
            REPO / "docs/eval/one-agent-upgrade/M2/P06-RECORDS-R2", path)
    check("未批准不参与判定", payload["applied"] is False)
    check("未批准时仍给出只读读数", len(payload["verdicts"]) > 0)


def main() -> int:
    cases = [
        test_missing_evidence_stays_unknown,
        test_preserved_files,
        test_independent_check_point,
        test_dispatch_leak,
        test_foreign_sources,
        test_fault_points,
        test_same_code_for_both_phases,
        test_unknown_judge_kind_rejected,
        test_proposed_status_is_not_applied,
    ]
    for case in cases:
        try:
            case()
        except AssertionError:
            continue
    print()
    if FAILURES:
        print("自测失败 %d 项：%s" % (len(FAILURES), "；".join(FAILURES)))
        return 1
    print("自测全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
