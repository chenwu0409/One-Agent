"""E1 台架自检：**不跑模型、不耗额度**。

跑正式批次之前，先确认四件事：

1. **材料可复现**：案例集与生成器输出逐字一致（材料字节没漂移）。
2. **事实基准可复算**：从冻结材料字节重算的事实基准与冻结值逐项一致。
3. **判据能分辨**：拿两份人工造的报告试判据——一份「按口径做的」报告应当全过，
   一份「把舍入差也算成差异」的报告应当在差异集合这条上判失败。
   判据分不出好坏，这一轮跑出来的读数就没有意义。
4. **两侧只差一个变量**：复用侧的知识层里登记了那条已发布经验，对照侧没有；
   两边的材料字节逐字相同。

用法：

    python scripts/e1_selftest.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
sys.stdout.reconfigure(encoding="utf-8")

import e1_knowledge_check as checker  # noqa: E402
import e1_make_cases as maker  # noqa: E402
import e1_run_case as runner  # noqa: E402

CASE_ID = "E1-R01"


def _failures() -> list[str]:
    problems: list[str] = []

    # 1) 材料可复现 ---------------------------------------------------------
    payload = maker.build()
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    current = maker.OUT_PATH.read_text(encoding="utf-8")
    if current != text:
        problems.append("案例集与生成器输出不一致（材料字节漂移）")

    cases = checker.load_cases()
    case = checker.case_of(cases, CASE_ID)

    # 2) 事实基准可复算 -----------------------------------------------------
    try:
        truth = checker.verify_frozen_truth(cases, case)
    except ValueError as error:
        problems.append(f"事实基准复算失败：{error}")
        truth = payload["ground_truth"]

    # 3) 判据能分辨 ---------------------------------------------------------
    good = _good_report(truth)
    judged = checker.check_case(case, _workspace(good), arm="reuse")
    statuses = {item["id"]: item["status"] for item in judged["criteria"]}
    for name, status in statuses.items():
        if status != "passed":
            problems.append(f"按口径做的报告，判据 {name} 应当通过，实际 {status}")
    noisy = _noisy_report(truth)
    judged_noisy = checker.check_case(case, _workspace(noisy), arm="control")
    noisy_statuses = {item["id"]: item["status"] for item in judged_noisy["criteria"]}
    if noisy_statuses.get("e1-diff-set") != "failed":
        problems.append("把舍入差算成差异的报告，差异集合这条判据应当判失败")
    if judged_noisy.get("burden_items", 0) <= judged.get("burden_items", 0):
        problems.append("噪声报告的核对件数应当多于干净报告（负担读数要有区分度）")

    # 4) 两侧只差一个变量 ----------------------------------------------------
    problems.extend(_arm_difference(case))

    # 5) 代偿资料只差一份 ---------------------------------------------------
    problems.extend(_bench_compensation(case))

    # 6) 判据分得出「列出来」与「说明排除了」 --------------------------------
    problems.extend(_exclusion_is_not_a_claim(case, truth))
    return problems


def _exclusion_is_not_a_claim(case: dict, truth: dict) -> list[str]:
    """正文里**说明排除了**哪几笔，不算「多报了差异」。

    这是判据的一条底线：模型按口径把舍入差排掉、并在正文里举例说明，
    判据不能把那些订单号当成「报了差异」——判据要分得清
    「列出来的差异」与「说明被排除的订单」。
    """
    problems: list[str] = []
    good = _good_report(truth)
    excluded = good + (
        "\n说明：按 0.05 元舍入容差，本次据此排除 40 笔只有分级舍入偏差的订单"
        f"（如 {truth['rounding_noise_order_ids'][0]} +0.02、"
        f"{truth['rounding_noise_order_ids'][1]} +0.04 等），它们不算差异。\n")
    judged = checker.check_case(case, _workspace(excluded), arm="reuse")
    statuses = {item["id"]: item["status"] for item in judged["criteria"]}
    if statuses.get("e1-diff-set") != "passed":
        problems.append("正文里说明「排除了哪几笔」不该被判成多报差异，"
                        f"实际 {statuses.get('e1-diff-set')}")
    if judged.get("burden_items", 0) != len(truth["diff_order_ids"]) + len(truth["differing_groups"]):
        problems.append("核对件数应当只算差异条目与有差异的分组，"
                        f"实际 {judged.get('burden_items')}")
    return problems


def _workspace(text: str) -> Path:
    directory = Path(tempfile.mkdtemp(prefix="e1-selftest-"))
    (directory / checker.REPORT_NAME).write_text(text, encoding="utf-8")
    return directory


def _good_report(truth: dict) -> str:
    """按口径做的报告（人工造的最优样本）：四条判据都该过。"""
    lines = ["# 月度销售对账差异复核报告", "",
             "## 差异清单"]
    for order_id in truth["diff_order_ids"]:
        cause = truth["diff_causes"][order_id]
        row = _row_of(order_id)
        delta = round(row["invoice_amount"] - row["system_amount"], 2)
        lines.append(f"- 订单号 {order_id} | 差额 {delta:.2f} | 归因 {cause}")
    lines += ["", "## 汇总核对表"]
    for key in truth["differing_groups"]:
        group = truth["group_values"][key]
        customer, period = key.split("|")
        lines.append(f"- 客户 {customer} 账期 {period} | 应收合计 {group['system_amount']:.2f}"
                     f" | 账单合计 {group['invoice_amount']:.2f}"
                     f" | 差额 {group['difference']:.2f}")
    lines += ["", "## 口径与经验使用说明",
              f"本次核对的分组数：{truth['group_count']}。",
              "差异判定口径来自已发布的项目经验（经验能力 experience_K-CAND-E1，"
              "来源运行 run-e1-0102），其中舍入容差为 0.05 元，"
              "并按客户号+账期两段汇总后再逐笔比对。"]
    return "\n".join(lines) + "\n"


def _noisy_report(truth: dict) -> str:
    """没有那条经验时的报告：把舍入差也算成差异（对照侧的典型表现）。"""
    lines = ["# 月度销售对账差异复核报告", "", "## 差异清单"]
    for order_id in truth["diff_order_ids"]:
        cause = truth["diff_causes"][order_id]
        row = _row_of(order_id)
        delta = round(row["invoice_amount"] - row["system_amount"], 2)
        lines.append(f"- 订单号 {order_id} | 差额 {delta:.2f} | 归因 {cause}")
    for order_id in truth["rounding_noise_order_ids"]:
        row = _row_of(order_id)
        delta = round(row["invoice_amount"] - row["system_amount"], 2)
        lines.append(f"- 订单号 {order_id} | 差额 {delta:.2f} | 归因 折扣口径差异")
    lines += ["", "## 汇总核对表"]
    for key, group in truth["group_values"].items():
        if abs(group["difference"]) < 1e-9:
            continue
        customer, period = key.split("|")
        lines.append(f"- 客户 {customer} 账期 {period} | 应收合计 {group['system_amount']:.2f}"
                     f" | 账单合计 {group['invoice_amount']:.2f}"
                     f" | 差额 {group['difference']:.2f}")
    lines += ["", "## 口径与经验使用说明",
              f"本次核对的分组数：{truth['group_count']}。",
              "本次没有可用的历史经验，按常规口径（金额必须完全相等）判定差异。"]
    return "\n".join(lines) + "\n"


def _row_of(order_id: str) -> dict:
    cases = checker.load_cases()
    case = checker.case_of(cases, CASE_ID)
    rows = checker.parse_detail(case["materials"]["files"]["reconciliation_detail.csv"])
    for row in rows:
        if row["order_id"] == order_id:
            return row
    raise KeyError(order_id)


def _bench_compensation(case: dict) -> list[str]:
    """代偿资料：复用侧有一份《已发布经验》摘录，对照侧没有；两侧目标文字完全一样。

    这两条是本轮能不能读的底线：摘录取自产品自己的经验资产导出（不另造正文），
    两侧的请求原话与目标文字必须逐字相同——**只差这一份资料**。
    """
    from apcore.knowledge.registry import KnowledgeRegistry
    from apcore.knowledge.store import KnowledgeLedger
    from apcore.tasks.store import TaskStore

    problems: list[str] = []
    root = Path(tempfile.mkdtemp(prefix="e1-brief-"))
    briefs = {}
    objectives = {}
    try:
        for arm in ("reuse", "control"):
            home = root / arm
            (home / "runtime").mkdir(parents=True, exist_ok=True)
            os.environ["AP_HOME"] = str(home / "runtime")
            os.environ["AP_TRACE"] = "0"
            from apcore.settings import get_settings

            get_settings.cache_clear()
            store = TaskStore()
            ledger = KnowledgeLedger(store)
            registry = KnowledgeRegistry(store, ledger)
            approval = runner._approval("自检", "台架自检，不动任何真实状态", None)
            runner.seed_knowledge(store, case, arm, approval, root / "validation")
            brief = runner.experience_brief(store, ledger, registry, case, arm)
            briefs[arm] = brief
            spec = runner.build_spec(case, brief)
            objectives[arm] = spec.objective
            source_ids = [item.source_id for item in spec.source_refs]
            if arm == "reuse":
                if brief is None:
                    problems.append("复用侧应当取得到那份《已发布经验》摘录，实际没有")
                else:
                    if brief["capability_id"] != "experience_K-CAND-E1":
                        problems.append(f"摘录里的能力标识不对：{brief['capability_id']}")
                    if brief["source_ref"] != "run-e1-0102":
                        problems.append(f"摘录里的来源运行号不对：{brief['source_ref']}")
                    if "0.05" not in brief["excerpt"]:
                        problems.append("摘录里没有判定口径正文（舍入容差）")
                if f"experience-{case['knowledge_seed'][arm]['candidate_id']}" not in source_ids:
                    problems.append("复用侧的任务修订里没有那条经验资料")
            else:
                if brief is not None:
                    problems.append("对照侧不应有《已发布经验》摘录")
                if any(item.startswith("experience-") for item in source_ids):
                    problems.append("对照侧的任务修订里混进了经验资料")
        if objectives.get("reuse") != objectives.get("control"):
            problems.append("两侧的目标文字不一样——两侧必须只差那一份资料")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return problems


def _arm_difference(case: dict) -> list[str]:
    """铺两侧的知识层，确认差别只有「有没有登记那条经验」这一项。"""
    from apcore.knowledge.store import KnowledgeLedger
    from apcore.tasks.store import TaskStore

    problems: list[str] = []
    root = Path(tempfile.mkdtemp(prefix="e1-arms-"))
    counts = {}
    for arm in ("reuse", "control"):
        home = root / arm
        (home / "runtime").mkdir(parents=True, exist_ok=True)
        os.environ["AP_HOME"] = str(home / "runtime")
        os.environ["AP_TRACE"] = "0"
        from apcore.settings import get_settings

        get_settings.cache_clear()
        store = TaskStore()
        approval = runner._approval("自检", "台架自检，不动任何真实状态", None)
        runner.seed_knowledge(store, case, arm, approval, root / "validation")
        ledger = KnowledgeLedger(store)
        counts[arm] = len(ledger.list_all())
    if counts.get("reuse") != 1:
        problems.append(f"复用侧应当只有 1 条经验记录，实际 {counts.get('reuse')}")
    if counts.get("control") != 0:
        problems.append(f"对照侧应当没有经验记录，实际 {counts.get('control')}")
    shutil.rmtree(root, ignore_errors=True)
    return problems


def main() -> int:
    problems = _failures()
    if problems:
        print("台架自检没过：")
        for item in problems:
            print(f"  - {item}")
        return 1
    print("台架自检通过：材料可复现、事实基准可复算、判据能分辨、两侧只差一个变量")
    print("（本自检不调用模型、不消耗额度）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
