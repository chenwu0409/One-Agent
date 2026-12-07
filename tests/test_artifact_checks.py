from decimal import Decimal

import pytest

from apcore.verification.artifacts import CsvRows, CsvSum, TextContains, capture, check


def test_actual_csv_totals_detect_business_error(tmp_path):
    path = tmp_path / "sales.csv"
    path.write_text("id,amount\nA,10.00\nB,20.50\n", encoding="utf-8")
    artifact = capture(tmp_path, "sales.csv")
    assert check(tmp_path, artifact, CsvRows(id="rows", expected=2)).verdict == "passed"
    assert check(tmp_path, artifact, CsvSum(id="sum", column="amount", expected=Decimal("30.50"))).verdict == "passed"
    assert check(tmp_path, artifact, CsvSum(id="sum", column="amount", expected=Decimal("30.00"))).verdict == "failed"


def test_changed_or_missing_artifact_cannot_reuse_evidence(tmp_path):
    path = tmp_path / "report.txt"
    path.write_text("正确", encoding="utf-8")
    artifact = capture(tmp_path, "report.txt")
    criterion = TextContains(id="fact", text="正确")
    assert check(tmp_path, artifact, criterion).verdict == "passed"
    path.write_text("错误", encoding="utf-8")
    assert check(tmp_path, artifact, criterion).verdict == "stale"
    path.unlink()
    assert check(tmp_path, artifact, criterion).verdict == "unknown"


@pytest.mark.parametrize("content", ["amount\nNaN\n", "amount,amount\n1,2\n", "id,amount\nA\n", "amount\ninvalid\n", "amount\n1e999999999\n", "amount\n123456789012345678901234567890.12\n"])
def test_invalid_evidence_does_not_pass(tmp_path, content):
    (tmp_path / "bad.csv").write_text(content, encoding="utf-8")
    artifact = capture(tmp_path, "bad.csv")
    assert check(tmp_path, artifact, CsvSum(id="sum", column="amount", expected=0)).verdict == "unknown"


def test_artifact_cannot_reference_outside_workspace(tmp_path):
    with pytest.raises(ValueError):
        capture(tmp_path, "../outside.txt")
