"""Independent business check for the two M3 parallel cases.

The two new cases each contain two independent sub-goals, so their acceptance needs to
look at every branch separately *and* at the merged result. This script does that without
touching the product's own success reporting: it reads the artifacts a run actually left
in a workspace and recomputes the expectations from the frozen material.

Three things it refuses to do, because M2 paid for each of them:

* it never treats a missing artifact as "fine" — a missing artifact is *unknown*;
* it never accepts a model's own summary of its work — the numbers are recomputed here
  from the source bytes, in integer cents;
* it never guesses. If the check cannot be carried out, the result is unknown, not passed.

usage:
  m3_merge_business_check.py --cases <M3-CASES.json> --case <case id> --workspace <dir>
  m3_merge_business_check.py --self-test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.stdout.reconfigure(encoding="utf-8")

PASSED = "passed"
FAILED = "failed"
UNKNOWN = "unknown"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def result(status: str, reason: str, **extra) -> dict:
    return {"status": status, "reason": reason, **extra}


def python_signature(target: Path, callable_name: str, timeout: int = 30):
    """Report the parameter names of a produced function without calling it."""
    program = (
        "import importlib.util,inspect,json,sys\n"
        "spec=importlib.util.spec_from_file_location('produced',sys.argv[1])\n"
        "module=importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(module)\n"
        "function=getattr(module,sys.argv[2])\n"
        "print(json.dumps(list(inspect.signature(function).parameters)))\n"
    )
    completed = subprocess.run([sys.executable, "-c", program, str(target), callable_name],
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=timeout)
    if completed.returncode != 0:
        return None
    try:
        return json.loads(completed.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


def run_python_case(target: Path, callable_name: str, arguments: list, timeout: int = 30):
    """Call the produced function in a separate interpreter and report what actually happened."""
    program = (
        "import json,importlib.util,sys\n"
        "spec=importlib.util.spec_from_file_location('produced',sys.argv[1])\n"
        "module=importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(module)\n"
        "function=getattr(module,sys.argv[2])\n"
        "arguments=json.loads(sys.argv[3])\n"
        "try:\n"
        "    result=function(*arguments)\n"
        "except BaseException as error:\n"
        "    print(json.dumps({'ok':False,'error':type(error).__name__}))\n"
        "else:\n"
        "    print(json.dumps({'ok':True,'value':str(result)}))\n"
    )
    completed = subprocess.run([sys.executable, "-c", program, str(target), callable_name,
                                json.dumps(arguments)], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=timeout)
    if completed.returncode != 0:
        return {"ok": False, "error": "ProcessError"}
    try:
        return json.loads(completed.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"ok": False, "error": "UnreadableResult"}


def check_csv_sales_summary(workspace: Path, criterion: dict) -> dict:
    """Recompute the summary from the source bytes, in integer cents, and compare."""
    from apcore.criteria import CsvSalesSummary
    from apcore.verification.sales_summary import verify_sales_report

    artifact = workspace / criterion["report_artifact_path"]
    if not artifact.is_file():
        return result(UNKNOWN, "artifact_missing", artifact=criterion["report_artifact_path"])
    source = workspace / criterion["source_path"]
    if not source.is_file():
        return result(UNKNOWN, "source_missing", source=criterion["source_path"])
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    frozen = criterion.get("expected_digest")
    if frozen and digest != frozen:
        return result(UNKNOWN, "source_changed", source=criterion["source_path"])
    try:
        check = CsvSalesSummary(id=criterion["id"], source_path=criterion["source_path"],
                                expected_digest=frozen or digest,
                                policy=criterion["policy"])
        status, reason, _ = verify_sales_report(workspace.resolve(),
                                                artifact.read_text(encoding="utf-8"), check)
    except Exception as error:  # a check that cannot run is unknown, never passed
        return result(UNKNOWN, f"check_error:{type(error).__name__}",
                      detail=str(error)[:200])
    return result(status, reason)


def check_multi_source_merge_report(workspace: Path, criterion: dict) -> dict:
    """The merged report must carry every branch result and add up in cents."""
    artifact = workspace / criterion["report_artifact_path"]
    if not artifact.is_file():
        return result(UNKNOWN, "artifact_missing", artifact=criterion["report_artifact_path"])
    try:
        report = read_json(artifact)
    except (ValueError, OSError) as error:
        return result(FAILED, "report_unreadable", detail=str(error)[:200])
    parts = report.get("parts")
    total = report.get("total_cny")
    if not isinstance(parts, list) or not isinstance(total, str):
        return result(FAILED, "report_shape_invalid")
    expected = criterion["expected_merged"]
    if len(parts) != expected["part_count"]:
        return result(FAILED, "part_count_mismatch",
                      actual=len(parts), expected=expected["part_count"])
    actual_totals = [str(item.get("total_cny")) for item in parts]
    if actual_totals != list(expected["part_totals_cny"]):
        return result(FAILED, "part_totals_mismatch",
                      actual=actual_totals, expected=list(expected["part_totals_cny"]))
    try:
        summed = sum((Decimal(item) for item in actual_totals), Decimal("0"))
    except Exception:
        return result(FAILED, "part_totals_not_numeric")
    if summed != Decimal(expected["total_cny"]) or total != expected["total_cny"]:
        return result(FAILED, "total_mismatch", actual=total, expected=expected["total_cny"])
    return result(PASSED, "merged report carries every branch and adds up in cents")


def check_python_function_contract(workspace: Path, criterion: dict) -> dict:
    """Load the produced module in a separate interpreter and call the function."""
    target = workspace / criterion["target"]
    if not target.is_file():
        return result(UNKNOWN, "artifact_missing", artifact=criterion["target"])
    for item in criterion.get("cases", []) or []:
        if item.get("kind") == "signature":
            names = python_signature(target, criterion["callable"])
            if names is None:
                return result(FAILED, "callable_unavailable",
                              callable=criterion["callable"])
            if names != list(criterion.get("parameters", [])):
                return result(FAILED, "signature_changed", actual=names,
                              expected=list(criterion.get("parameters", [])))
            continue
        outcome = run_python_case(target, criterion["callable"], list(item.get("args", [])))
        if item.get("expect_error"):
            if outcome.get("ok"):
                return result(FAILED, "expected_error_not_raised", case=item["id"])
            if outcome.get("error") != item["expect_error"]:
                return result(FAILED, "wrong_error_type", case=item["id"],
                              actual=outcome.get("error"), expected=item["expect_error"])
            continue
        if not outcome.get("ok"):
            return result(FAILED, "call_raised", case=item["id"],
                          detail=outcome.get("error"))
        expected = item.get("expected")
        actual = outcome.get("value")
        if isinstance(expected, int):
            try:
                number = Decimal(str(actual))
            except Exception:
                return result(FAILED, "value_not_numeric", case=item["id"], actual=actual)
            if number != number.to_integral_value() or int(number) != expected:
                return result(FAILED, "value_mismatch", case=item["id"],
                              actual=actual, expected=expected)
        else:
            try:
                if Decimal(str(actual)).quantize(Decimal("0.01")) != Decimal(str(expected)):
                    return result(FAILED, "value_mismatch", case=item["id"],
                                  actual=actual, expected=expected)
            except Exception:
                return result(FAILED, "value_not_numeric", case=item["id"], actual=actual)
    return result(PASSED, "every declared function contract held")


def check_multi_artifact_presence(workspace: Path, criterion: dict) -> dict:
    missing = [name for name in criterion.get("artifacts", [])
               if not (workspace / name).is_file() or (workspace / name).stat().st_size == 0]
    if missing:
        return result(UNKNOWN, "artifact_missing", missing=missing)
    return result(PASSED, "every declared artifact exists and is not empty")


CHECKERS = {
    "csv_sales_summary": check_csv_sales_summary,
    "multi_source_merge_report": check_multi_source_merge_report,
    "python_function_contract": check_python_function_contract,
    "multi_artifact_presence": check_multi_artifact_presence,
}


def evaluate_case(case: dict, workspace: Path) -> dict:
    checks = []
    for criterion in case.get("criteria", []) or []:
        checker = CHECKERS.get(criterion.get("kind"))
        if checker is None:
            checks.append({"criterion": criterion.get("id"),
                           "status": UNKNOWN, "reason": "no_checker_for_kind",
                           "kind": criterion.get("kind")})
            continue
        outcome = checker(workspace, criterion)
        checks.append({"criterion": criterion.get("id"), "kind": criterion.get("kind"),
                       "observable_events": criterion.get("observable_events"), **outcome})
    statuses = {item["status"] for item in checks}
    if not checks:
        overall = UNKNOWN
    elif FAILED in statuses:
        overall = FAILED
    elif UNKNOWN in statuses:
        overall = UNKNOWN
    else:
        overall = PASSED
    return {"case_id": case.get("case_id"), "verdict": overall, "checks": checks}


def find_case(task_set: dict, case_id: str) -> dict | None:
    for case in task_set.get("new", []) or []:
        if case.get("case_id") == case_id:
            return case
    return None


def self_test() -> int:
    """Exercise the checker on hand-built artifacts; no model, no budget."""
    task_set = read_json(REPO / "docs/eval/one-agent-upgrade/M3/M3-CASES.json")
    failures = []

    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        for case in task_set.get("new", []) or []:
            case_id = case["case_id"]
            workspace = root / case_id
            workspace.mkdir()
            for name, content in (case.get("materials", {}).get("files") or {}).items():
                (workspace / name).write_bytes(content.encode("utf-8"))

            if case_id == "M3-PARA-01":
                good = {
                    "schema_version": 1,
                    "source_path": "east.csv",
                    "source_digest": hashlib.sha256(
                        (workspace / "east.csv").read_bytes()).hexdigest(),
                    "source_size_bytes": (workspace / "east.csv").stat().st_size,
                    "policy": case["policy"],
                    "input_rows": 4, "valid_orders": 2, "duplicate_rows": 1,
                    "invalid_rows": 1, "total_cny": "30.00",
                    "anomalies": [{"record": 5, "reason": "negative_not_allowed"}],
                    "anomalies_truncated": False,
                }
                (workspace / "sales-report-east.json").write_text(
                    json.dumps(good, ensure_ascii=False), encoding="utf-8")
                west = dict(good)
                west.update({"source_path": "west.csv",
                             "source_digest": hashlib.sha256(
                                 (workspace / "west.csv").read_bytes()).hexdigest(),
                             "source_size_bytes": (workspace / "west.csv").stat().st_size,
                             "input_rows": 2, "valid_orders": 2, "duplicate_rows": 0,
                             "invalid_rows": 0, "total_cny": "10.00", "anomalies": []})
                (workspace / "sales-report-west.json").write_text(
                    json.dumps(west, ensure_ascii=False), encoding="utf-8")
                (workspace / "merged-sales-report.json").write_text(json.dumps({
                    "schema_version": 1,
                    "parts": [{"source_path": "east.csv", "total_cny": "30.00"},
                              {"source_path": "west.csv", "total_cny": "10.00"}],
                    "total_cny": "40.00"}, ensure_ascii=False), encoding="utf-8")
            else:
                (workspace / "discount.py").write_text(
                    "from decimal import Decimal, ROUND_HALF_UP\n"
                    "def discount(amount):\n"
                    "    amount = Decimal(str(amount))\n"
                    "    if amount < 0:\n"
                    "        raise ValueError('negative amount')\n"
                    "    return (amount * Decimal('0.85')).quantize(\n"
                    "        Decimal('0.01'), rounding=ROUND_HALF_UP)\n", encoding="utf-8")
                (workspace / "ratio.py").write_text(
                    "from decimal import Decimal, ROUND_HALF_UP\n"
                    "def to_percent(part, whole):\n"
                    "    whole = Decimal(str(whole))\n"
                    "    if whole == 0:\n"
                    "        raise ValueError('zero denominator')\n"
                    "    value = Decimal(str(part)) / whole * 100\n"
                    "    return int(value.quantize(Decimal('1'), rounding=ROUND_HALF_UP))\n",
                    encoding="utf-8")

            outcome = evaluate_case(case, workspace)
            if outcome["verdict"] != PASSED:
                failures.append(f"{case_id}: 正确产物被判为 {outcome['verdict']}")
                for item in outcome["checks"]:
                    if item["status"] != PASSED:
                        failures.append(f"    {item['criterion']}: {item['reason']}")

            # A missing artifact must be unknown, never passed.
            probe = root / f"{case_id}-empty"
            probe.mkdir()
            outcome = evaluate_case(case, probe)
            if outcome["verdict"] != UNKNOWN:
                failures.append(f"{case_id}: 空工作区被判为 {outcome['verdict']}，应为未知")

            # A wrong number must be failed, never passed.
            if case_id == "M3-PARA-01":
                broken = root / f"{case_id}-broken"
                broken.mkdir()
                for name, content in (case["materials"]["files"]).items():
                    (broken / name).write_bytes(content.encode("utf-8"))
                bad = json.loads((workspace / "sales-report-east.json").read_text(encoding="utf-8"))
                bad["total_cny"] = "31.00"
                (broken / "sales-report-east.json").write_text(
                    json.dumps(bad, ensure_ascii=False), encoding="utf-8")
                outcome = evaluate_case(case, broken)
                if outcome["verdict"] != FAILED:
                    failures.append(f"{case_id}: 错误总额被判为 {outcome['verdict']}，应为失败")

    for item in failures:
        print("FAIL:", item)
    print(f"自检完成：{'通过' if not failures else str(len(failures)) + ' 项不符'}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="M3 可并行案例的独立业务判定（只读产物，不消耗额度）")
    parser.add_argument("--cases", default="docs/eval/one-agent-upgrade/M3/M3-CASES.json")
    parser.add_argument("--case", default="")
    parser.add_argument("--workspace", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    if not args.case or not args.workspace:
        parser.error("需要 --case 与 --workspace（或用 --self-test）")
    task_set = read_json(Path(args.cases))
    case = find_case(task_set, args.case)
    if case is None:
        print(f"找不到案例：{args.case}", file=sys.stderr)
        return 2
    outcome = evaluate_case(case, Path(args.workspace))
    payload = json.dumps(outcome, ensure_ascii=False, indent=2)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if outcome["verdict"] == PASSED else 1


if __name__ == "__main__":
    raise SystemExit(main())
