"""E1 阶段二资产的回归：材料可复现、事实基准可复算、判据能分辨。

这些是**不耗额度**的检查：全在本地跑，不调用模型。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))

import e1_knowledge_check as checker  # noqa: E402
import e1_make_cases as maker  # noqa: E402
import e1_selftest as selftest  # noqa: E402

CASE_SET_PATH = REPO / "docs/eval/one-agent-upgrade/E1/E1-CASES.json"
PROTOCOL_PATH = REPO / "docs/eval/one-agent-upgrade/E1/E1-EVAL-PROTOCOL.md"
LEDGER_PATH = REPO / "docs/eval/one-agent-upgrade/E1/E1-LEDGER.json"


def _cases() -> dict:
    return checker.load_cases()


def _case() -> dict:
    return checker.case_of(_cases(), "E1-R01")


def test_case_set_is_reproducible():
    payload = maker.build()
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    assert CASE_SET_PATH.read_text(encoding="utf-8") == text


def test_materials_are_frozen_and_sized_as_agreed():
    case = _case()
    files = case["materials"]["files"]
    assert set(files) == {"reconciliation_brief.md", "reconciliation_detail.csv"}
    rows = files["reconciliation_detail.csv"].splitlines()
    assert len(rows) - 1 == 600          # 明细表约 600 行（所有者选定）
    assert rows[0].startswith("order_id,customer_id,period")
    for name, text in files.items():
        import hashlib

        assert case["material_digests"][name] == hashlib.sha256(
            text.encode("utf-8")).hexdigest()


def test_ground_truth_recomputes_from_frozen_bytes():
    cases = _cases()
    truth = checker.verify_frozen_truth(cases, _case())
    assert truth["row_count"] == 600
    assert truth["group_count"] == 60
    assert len(truth["diff_order_ids"]) == 30
    assert len(truth["rounding_noise_order_ids"]) == 40
    assert len(truth["differing_groups"]) == 12
    # 真差异与舍入噪声不得重叠
    assert not (set(truth["diff_order_ids"]) & set(truth["rounding_noise_order_ids"]))


def test_every_diff_row_has_exactly_one_cause():
    truth = checker.verify_frozen_truth(_cases(), _case())
    assert set(truth["diff_causes"]) == set(truth["diff_order_ids"])
    assert set(truth["diff_causes"].values()) <= set(checker.CAUSES)


def test_judge_separates_good_report_from_noisy_report(tmp_path):
    cases = _cases()
    case = checker.case_of(cases, "E1-R01")
    truth = checker.verify_frozen_truth(cases, case)

    good = tmp_path / "good"
    good.mkdir()
    (good / checker.REPORT_NAME).write_text(selftest._good_report(truth), encoding="utf-8")
    judged = checker.check_case(case, good, arm="reuse")
    assert {item["status"] for item in judged["criteria"]} == {"passed"}

    noisy = tmp_path / "noisy"
    noisy.mkdir()
    (noisy / checker.REPORT_NAME).write_text(selftest._noisy_report(truth), encoding="utf-8")
    judged_noisy = checker.check_case(case, noisy, arm="control")
    statuses = {item["id"]: item["status"] for item in judged_noisy["criteria"]}
    assert statuses["e1-diff-set"] == "failed"      # 把舍入差算成差异 → 误报
    assert judged_noisy["burden_items"] > judged["burden_items"]


def test_mentioning_excluded_orders_is_not_counted_as_a_claim(tmp_path):
    """正文里说明「这几笔被容差排除了」不算「多报了差异」。

    这条守住判据的分寸：模型按口径排掉舍入差、并在正文里举例说明，
    判据不能把它当成误报——否则合格报告会被判失败。
    """
    cases = _cases()
    case = checker.case_of(cases, "E1-R01")
    truth = checker.verify_frozen_truth(cases, case)

    workspace = tmp_path / "explained"
    workspace.mkdir()
    text = selftest._good_report(truth) + (
        "\n说明：按 0.05 元舍入容差，本次据此排除 40 笔只有分级舍入偏差的订单"
        f"（如 {truth['rounding_noise_order_ids'][0]} +0.02、"
        f"{truth['rounding_noise_order_ids'][1]} +0.04 等），它们不算差异。\n")
    (workspace / checker.REPORT_NAME).write_text(text, encoding="utf-8")
    judged = checker.check_case(case, workspace, arm="reuse")
    statuses = {item["status"] for item in judged["criteria"]}
    assert statuses == {"passed"}
    assert judged["burden_items"] == len(truth["diff_order_ids"]) + len(
        truth["differing_groups"])


def test_missing_report_is_unknown_not_failure(tmp_path):
    case = _case()
    judged = checker.check_case(case, tmp_path, arm="reuse")
    assert {item["status"] for item in judged["criteria"]} == {"unknown"}


def test_commission_standard_c_is_recorded():
    payload = _cases()
    standard = payload["commission_standard"]
    assert standard["id"] == "C"
    assert len(standard["requirements"]) == 4
    assert len(_case()["criteria"]) == 4


def test_protocol_thresholds_match_the_product_constants():
    from apcore.eval.knowledge_effects import REUSE_BENEFIT, REUSE_COST_RATIO

    text = PROTOCOL_PATH.read_text(encoding="utf-8")
    assert re.search(r"下降\s*≥\s*20%", text)
    assert re.search(r"≤\s*1\.2\s*倍", text)
    assert REUSE_BENEFIT == 0.20
    assert REUSE_COST_RATIO == 1.2


def test_ledger_ceiling_is_the_approved_amount():
    ledger = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    # 上限＝所有者批准的数字：2026-12-22 首批 500,000，2026-12-23 追加到 1,100,000。
    assert ledger["ceiling_total_tokens"] == 1100000
    entries = ledger["entries"]
    # 台账只追加：条目按 seq 连号，每条都记着两侧是谁、停在哪儿、花了多少。
    assert [item["seq"] for item in entries] == list(range(1, len(entries) + 1))
    assert all(item["arm"] in {"reuse", "control"} for item in entries)
    spent = sum(int(item.get("tokens") or 0) for item in entries)
    assert ledger["spent_tokens"] == spent
    assert ledger["available_tokens"] == 1100000 - spent
    assert spent <= 1100000
