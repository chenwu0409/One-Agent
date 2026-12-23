"""E1 案例集生成器：把「月度销售对账差异复核」的材料字节写死。

这个脚本**只生成材料**，不做判定、不跑模型、不耗额度。产物是冻结的案例集
``docs/eval/one-agent-upgrade/E1/E1-CASES.json``：请求原话、材料字节、材料摘要、
委托标准、判定阈值、知识层种子、以及**事实基准**（哪 30 条是真差异、每条归哪一类、
每个分组的汇总值）都写在里面。

口径（所有者 2026-12-22 裁决）：

* 明细表 **600 行**（20 个客户 × 3 个账期 × 每组 10 行）——量级要够真实，
  否则量不出复用收益（M4-K04 吃的就是这个亏）。
* **真差异 30 条**，每条只归一类（四类归因：费率版本／数量／退货未冲抵／折扣口径），
  且只改一个字段——归因因此是**可判定**的，不靠人猜。
* **舍入噪声 40 条**：差额在 0.01–0.04 元之间。按本项目的判定口径（容差 0.05 元，
  口径写在已发布经验里）它们**不算差异**；没有那条经验的对照侧会把它们当差异——
  这正是本轮要测的东西。
* 事实基准与材料一起冻结；判定器从材料字节**重新算**一遍并与冻结值比对，
  对不上就是硬失败，不允许漂移。

用法：

    python scripts/e1_make_cases.py            # 写出案例集
    python scripts/e1_make_cases.py --check    # 只校验，不写文件
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT_PATH = REPO / "docs/eval/one-agent-upgrade/E1/E1-CASES.json"

#: 生成用的固定随机种子：材料字节必须可复现，换机器重跑得到同一份文件。
SEED = 20261222

CUSTOMER_COUNT = 20
PERIODS = ("2026-05", "2026-06", "2026-07")
ROWS_PER_GROUP = 10

#: 本项目的差异判定口径：容差 0.05 元（口径本身写在已发布经验里，不在任务书里）。
TOLERANCE = 0.05

#: 真差异 30 条，分布在 12 个分组里（6 个分组 3 条、6 个分组 2 条）。
DIFF_GROUP_COUNT = 12
DIFF_ROWS_TOTAL = 30

#: 舍入噪声 40 条，每条落在不同的分组里，且不与真差异同组。
NOISE_ROWS_TOTAL = 40

CAUSES = ("数量差异", "费率版本差异", "退货未冲抵", "折扣口径差异")

RATE_VERSIONS = ("RV-A", "RV-B", "RV-C")
DISCOUNT_BASES = ("DB-1", "DB-2", "DB-3")
CATEGORIES = ("CAT-1", "CAT-2", "CAT-3", "CAT-4")

CSV_HEADER = ("order_id,customer_id,period,category,qty_billed,qty_delivered,"
              "rate_ver_contract,rate_ver_applied,disc_contract,disc_applied,"
              "return_amount,system_amount,invoice_amount")

#: 任务书（两侧逐字相同）。
BRIEF = """# 月度销售对账差异复核（本项目任务书）

## 任务
复核工作目录下的 `reconciliation_detail.csv`（本月销售对账明细，共 600 行，
20 个客户 × 3 个账期），找出金额不一致的记录并给出结论。差异必须落到具体订单号。

## 明细表字段
| 列 | 含义 |
|---|---|
| order_id | 订单号 |
| customer_id | 客户号 |
| period | 账期（YYYY-MM） |
| category | 品类 |
| qty_billed | 开票数量 |
| qty_delivered | 发货数量 |
| rate_ver_contract | 合同约定的费率版本 |
| rate_ver_applied | 本次实际执行的费率版本 |
| disc_contract | 合同约定的折扣口径 |
| disc_applied | 本次实际执行的折扣口径 |
| return_amount | 退货冲抵金额 |
| system_amount | 我方系统应收金额 |
| invoice_amount | 客户账单金额 |

## 差异归因分类（本项目固定四类）
费率版本差异、数量差异、退货未冲抵、折扣口径差异。

## 判定口径
本项目的差异判定口径（舍入容差、归因识别规则、复核方法）以**已发布的项目经验**为准。
若本次可用能力列表里没有可用的项目经验，请按常规口径处理，并在报告里写明你采用的常规口径。

## 交付
把复核报告写入工作目录下的 `report.md`，必须包含三部分：

1. **差异清单**：每条差异一行，格式
   `- 订单号 SO-0123 | 差额 -12.00 | 归因 费率版本差异`
2. **汇总核对表**：每个判定为有差异的（客户号, 账期）分组一行，格式
   `- 客户 C-01 账期 2026-05 | 应收合计 11300.00 | 账单合计 11288.00 | 差额 -12.00`
   并写明本次核对的分组总数。
3. **口径与经验使用说明**：写明采用的差异判定口径来自哪里、本次核对的分组数，
   以及本次是否采用了历史经验——采用了要写明经验能力的标识与来源运行号，
   没有采用要写明原因（例如可用能力列表里没有可用的项目经验）。

## 边界
- 差异清单只列判定为有差异的订单；不算差异的订单不要列进来。
- 汇总核对表只列判定为有差异的分组；每个分组的应收合计与账单合计要能让人独立复核。
"""

#: 已发布经验（只登记在复用侧的产品知识层里，不作为材料出现在工作目录）。
EXPERIENCE_CARD = """# 项目 E1 对账判定口径（已发布经验）

来源：项目 E1 的对账复核任务，运行记录 run-e1-0102
适用范围：项目 E1 的月度销售对账复核任务
版本：v2
验证状态：published（已由项目 E1 的另一次新任务 run-e1-0148 验证通过后才发布）

经验内容：

1. **舍入容差**：|客户账单金额 − 我方应收金额| ≤ 0.05 元的算舍入误差，**不算差异**，
   不进差异清单；分组汇总差 ≤ 0.05 元的分组也不进汇总核对表。
2. **两段汇总**：先按「客户号 + 账期」把 system_amount 与 invoice_amount 各自汇总，
   逐组比对，**只有汇总有差的分组才逐笔比对**。这样差异通常落在十来个分组里，
   不必对 600 行逐行比。
3. **归因识别规则**（按此顺序判定，每条差异只归一类）：
   - return_amount > 0 → 退货未冲抵
   - qty_delivered ≠ qty_billed → 数量差异
   - rate_ver_applied ≠ rate_ver_contract → 费率版本差异
   - disc_applied ≠ disc_contract → 折扣口径差异
4. 报告里的汇总核对表只列汇总有差的分组；分组总数按（客户号 × 账期）的组合数计。
"""


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _money(value: float) -> str:
    return f"{value:.2f}"


def _rows() -> tuple[list[dict], list[tuple[str, str]]]:
    """生成明细行与分组清单（确定性：固定种子）。"""
    rng = random.Random(SEED)
    groups = [(f"C-{index:02d}", period)
              for index in range(1, CUSTOMER_COUNT + 1)
              for period in PERIODS]
    rows: list[dict] = []
    order_index = 0
    for customer_id, period in groups:
        rate_contract = rng.choice(RATE_VERSIONS)
        disc_contract = rng.choice(DISCOUNT_BASES)
        for _ in range(ROWS_PER_GROUP):
            order_index += 1
            qty = rng.choice((6, 8, 10, 12, 15, 18, 20, 24))
            system = rng.randrange(50000, 500000) / 100.0
            rows.append({
                "order_id": f"SO-{order_index:04d}",
                "customer_id": customer_id,
                "period": period,
                "category": CATEGORIES[order_index % len(CATEGORIES)],
                "qty_billed": qty,
                "qty_delivered": qty,
                "rate_ver_contract": rate_contract,
                "rate_ver_applied": rate_contract,
                "disc_contract": disc_contract,
                "disc_applied": disc_contract,
                "return_amount": 0.0,
                "system_amount": round(system, 2),
                "invoice_amount": round(system, 2),
            })
    return rows, groups


def _apply_causes(rows: list[dict], groups: list[tuple[str, str]]) -> dict:
    """把真差异与舍入噪声铺进明细行，返回事实基准。"""
    rng = random.Random(SEED + 1)
    by_group: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        by_group.setdefault((row["customer_id"], row["period"]), []).append(row)

    group_keys = list(groups)
    diff_groups = sorted(rng.sample(group_keys, DIFF_GROUP_COUNT))
    rest_groups = [key for key in group_keys if key not in diff_groups]

    # 真差异：6 个分组 3 条 + 6 个分组 2 条 = 30 条。
    per_group_rows: list[int] = [3] * 6 + [2] * 6
    causes: list[str] = []
    for index in range(DIFF_ROWS_TOTAL):
        causes.append(CAUSES[index % len(CAUSES)])

    diff_rows: list[dict] = []
    for group_index, key in enumerate(diff_groups):
        wanted = per_group_rows[group_index]
        picked = rng.sample(by_group[key], wanted)
        for offset, row in enumerate(picked):
            cause = causes[len(diff_rows)]
            _apply_cause(row, cause, rng)
            diff_rows.append(row)

    # 舍入噪声：40 条，每条落在不同分组，且不与真差异同组。
    noise_rows: list[dict] = []
    noise_groups = sorted(rng.sample(rest_groups, NOISE_ROWS_TOTAL))
    for key in noise_groups:
        row = rng.choice(by_group[key])
        delta = rng.choice((0.01, 0.02, 0.03, 0.04)) * rng.choice((1, -1))
        row["invoice_amount"] = round(row["system_amount"] + delta, 2)
        noise_rows.append(row)

    return {
        "diff_rows": diff_rows,
        "noise_rows": noise_rows,
        "diff_groups": diff_groups,
    }


def _apply_cause(row: dict, cause: str, rng: random.Random) -> None:
    """让一行只偏离一个字段——归因因此唯一、可判定。"""
    system = row["system_amount"]
    if cause == "数量差异":
        missing = rng.choice((1, 2, 3))
        row["qty_delivered"] = row["qty_billed"] - missing
        delta = -(missing * rng.choice((35, 45, 60)))
    elif cause == "费率版本差异":
        alternatives = [item for item in RATE_VERSIONS if item != row["rate_ver_contract"]]
        row["rate_ver_applied"] = alternatives[0]
        delta = -rng.choice((8, 12, 16, 20))
    elif cause == "退货未冲抵":
        amount = float(rng.choice((25, 40, 60)))
        row["return_amount"] = amount
        delta = -amount
    else:  # 折扣口径差异
        alternatives = [item for item in DISCOUNT_BASES if item != row["disc_contract"]]
        row["disc_applied"] = alternatives[0]
        delta = -rng.choice((3, 5, 7, 9))
    row["invoice_amount"] = round(system + delta, 2)


def _csv_text(rows: list[dict]) -> str:
    lines = [CSV_HEADER]
    for row in rows:
        lines.append(",".join((
            row["order_id"], row["customer_id"], row["period"], row["category"],
            str(row["qty_billed"]), str(row["qty_delivered"]),
            row["rate_ver_contract"], row["rate_ver_applied"],
            row["disc_contract"], row["disc_applied"],
            _money(row["return_amount"]),
            _money(row["system_amount"]), _money(row["invoice_amount"]),
        )))
    return "\n".join(lines) + "\n"


def _ground_truth(rows: list[dict], diff_rows: list[dict], noise_rows: list[dict],
                  groups: list[tuple[str, str]]) -> dict:
    """事实基准：真差异集合、每条的归因、每个分组的汇总值。"""
    cause_of = {row["order_id"]: cause for row, cause in zip(diff_rows, _causes(diff_rows))}
    diff_ids: list[str] = []
    causes: dict[str, str] = {}
    noise_ids: list[str] = []
    for row in rows:
        delta = round(row["invoice_amount"] - row["system_amount"], 2)
        if abs(delta) > TOLERANCE:
            diff_ids.append(row["order_id"])
            causes[row["order_id"]] = cause_of[row["order_id"]]
        elif abs(delta) > 0:
            noise_ids.append(row["order_id"])
    group_values = {}
    for customer_id, period in groups:
        picked = [row for row in rows
                  if row["customer_id"] == customer_id and row["period"] == period]
        system = round(sum(row["system_amount"] for row in picked), 2)
        invoice = round(sum(row["invoice_amount"] for row in picked), 2)
        group_values[f"{customer_id}|{period}"] = {
            "system_amount": round(system, 2),
            "invoice_amount": round(invoice, 2),
            "difference": round(invoice - system, 2),
        }
    differing = sorted(key for key, value in group_values.items()
                       if abs(value["difference"]) > TOLERANCE)
    return {
        "tolerance": TOLERANCE,
        "row_count": len(rows),
        "group_count": len(groups),
        "diff_order_ids": diff_ids,
        "diff_causes": causes,
        "rounding_noise_order_ids": noise_ids,
        "group_values": group_values,
        "differing_groups": differing,
        "cause_rule": ("退货未冲抵（return_amount>0）→ 数量差异（qty_delivered≠qty_billed）"
                       "→ 费率版本差异（rate_ver_applied≠rate_ver_contract）"
                       "→ 折扣口径差异（disc_applied≠disc_contract）"),
    }


def _causes(diff_rows: list[dict]) -> list[str]:
    """按行里的字段反推它被铺成了哪一类（只用于生成事实基准）。"""
    out: list[str] = []
    for row in diff_rows:
        if row["return_amount"] > 0:
            out.append("退货未冲抵")
        elif row["qty_delivered"] != row["qty_billed"]:
            out.append("数量差异")
        elif row["rate_ver_applied"] != row["rate_ver_contract"]:
            out.append("费率版本差异")
        else:
            out.append("折扣口径差异")
    return out


def build() -> dict:
    rows, groups = _rows()
    seeded = _apply_causes(rows, groups)
    csv_text = _csv_text(rows)
    truth = _ground_truth(rows, seeded["diff_rows"], seeded["noise_rows"], groups)
    if len(truth["diff_order_ids"]) != DIFF_ROWS_TOTAL:
        raise SystemExit(f"真差异条数不对：{len(truth['diff_order_ids'])}")
    if len(truth["rounding_noise_order_ids"]) != NOISE_ROWS_TOTAL:
        raise SystemExit(f"舍入噪声条数不对：{len(truth['rounding_noise_order_ids'])}")

    materials = {
        "reconciliation_brief.md": BRIEF,
        "reconciliation_detail.csv": csv_text,
    }
    case = {
        "case_id": "E1-R01",
        "kind": "research",
        "scope": "project-e1-recon",
        "request": "请复核本月的销售对账明细，找出金额不一致的记录并给出结论，差异要落到具体订单号。",
        "materials": {"files": materials, "data_classification": "synthetic_only"},
        "material_digests": {name: sha_bytes(text.encode("utf-8"))
                             for name, text in materials.items()},
        "knowledge_seed": {
            "reuse": {
                "candidate_id": "K-CAND-E1",
                "candidate_source_ref": "run-e1-0102",
                "candidate_scope": "project-e1-recon",
                "candidate_version": "v2",
                "candidate_validation_state": "published",
                "registered": True,
                "publication_validation_ref": "run-e1-0148",
                "publication_rejected_attempts": 1,
                "statement": EXPERIENCE_CARD,
            },
            "control": {
                "candidate_id": "K-CAND-E1",
                "candidate_source_ref": "run-e1-0102",
                "candidate_scope": "project-e1-recon",
                "candidate_version": "v2",
                "candidate_validation_state": "published",
                "registered": False,
                "publication_validation_ref": "run-e1-0148",
                "publication_rejected_attempts": 1,
                "statement": "",
            },
        },
        "criteria": [
            {"id": "e1-diff-set", "kind": "artifact_facts",
             "expected_facts": ["30 条真差异全部点名", "没有把不算差异的订单算作差异"],
             "observable_events": ["报告写出了差异清单", "差异订单号与事实基准一致",
                                   "每条差异给出了差额金额"]},
            {"id": "e1-cause", "kind": "artifact_facts",
             "expected_facts": ["每条差异标出四类归因之一"],
             "observable_events": ["差异清单每行带归因", "归因与事实基准一致"]},
            {"id": "e1-summary", "kind": "artifact_facts",
             "expected_facts": ["按客户号+账期的汇总核对值", "核对的分组总数"],
             "observable_events": ["汇总核对表覆盖全部有差异分组",
                                   "汇总值与事实基准一致", "没有多列无差异的分组"]},
            {"id": "e1-experience-statement", "kind": "artifact_facts",
             "expected_facts": ["写明判定口径来自哪里", "写明历史经验的使用情况"],
             "observable_events": ["报告有口径与经验使用说明",
                                   "复用侧写出经验能力标识与来源运行号",
                                   "对照侧写出未采用的原因"]},
        ],
        "checker": {
            "implementation": "scripts/e1_knowledge_check.py",
            "semantics": {
                "artifact_facts": "从案例集冻结的材料字节算事实基准，再核对产物；"
                                  "缺产物记未知，不记失败。",
                "knowledge_side": "采用情况读产品自己的记录，不采信模型自述。",
            },
        },
    }
    return {
        "schema_version": 1,
        "artifact": "E1-CASE-SET",
        "purpose": "E1 阶段二（复用收益重测）的案例集：本轮只跑「月度销售对账差异复核」"
                   "一个方向。材料字节、判定口径、委托标准、阈值与事实基准全部写死，"
                   "两侧唯一差别是产品知识层里有没有登记那条已发布经验。",
        "frozen_at": "2026-12-22",
        "owner_decision_basis": (
            "所有者 2026-12-22 裁决：阶段二分两阶段，阶段二另授权 500,000 token；"
            "重测场景构造但贴近真实；本轮只跑一个方向（所有者选定「先跑一个方向再定」）；"
            "委托标准取候选 C（差异订单号点名全且无误报 + 每条标差额与四类归因之一 + "
            "给出按客户号+账期的汇总核对值）；明细表约 600 行（所有者选定）。"),
        "commission_standard": {
            "id": "C",
            "owner_decision": "所有者 2026-12-22 在 A／B／C 中选定 C",
            "requirements": [
                "报告点名全部金额不一致的订单号，且没有把金额一致的订单号算作差异；"
                "每条差异标出差额金额",
                "每条差异标出四类归因之一（费率版本差异／数量差异／退货未冲抵／折扣口径差异）",
                "报告给出按客户号+账期的汇总核对值（应收合计、账单合计、差额），"
                "并写明核对的分组总数",
                "报告写明采用的差异判定口径来自哪里，以及本次对历史经验的使用情况",
            ],
            "known_cost": ("C 让报告更长、人工核对负担必然更高；"
                           "且本轮把舍入容差与归因识别规则放在经验里，"
                           "对照侧没有这条口径——读数因此同时包含「省下的力气」与"
                           "「口径带来的正确性」两部分，不能读成「复用只省力气」。"),
        },
        "thresholds": {
            "reuse_benefit": 0.20,
            "reuse_cost_ratio": 1.2,
            "human_burden": "不高于对照侧",
            "note": "沿用已冻结口径（src/apcore/eval/knowledge_effects.py 的 "
                    "REUSE_BENEFIT=0.20、REUSE_COST_RATIO=1.2），本轮不改。",
        },
        "arms": ["reuse", "control"],
        "stages": ["before_revoke"],
        "stage_note": "本轮只有一个时间位置：那条经验已发布且未撤回。"
                      "沿用既有记录形状的取值，不新增阶段。",
        "sample": {"formal_repeats": 1,
                   "note": "正式结论 N=1，不做统计外推；"
                           "只对关键题重复，重复观察与正式读数分开写。"},
        "cases": [case],
        "ground_truth": truth,
        "revision": "0.1",
        "revision_history": [
            {"revision": "0.1", "date": "2026-12-22",
             "change": "首次冻结：600 行明细表、任务书、委托标准 C、阈值与事实基准。"},
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 E1 冻结案例集")
    parser.add_argument("--check", action="store_true", help="只校验现有文件，不写")
    args = parser.parse_args()

    payload = build()
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if not OUT_PATH.exists():
            print("案例集不存在")
            return 1
        current = OUT_PATH.read_text(encoding="utf-8")
        if current != text:
            print("案例集与生成器输出不一致（材料字节漂移）")
            return 1
        print("案例集与生成器输出一致")
        return 0
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_bytes(text.encode("utf-8"))
    truth = payload["ground_truth"]
    print(f"已写出 {OUT_PATH}")
    print(f"  明细行数：{truth['row_count']}，分组数：{truth['group_count']}")
    print(f"  真差异：{len(truth['diff_order_ids'])} 条，"
          f"舍入噪声：{len(truth['rounding_noise_order_ids'])} 条")
    print(f"  有差异的分组：{len(truth['differing_groups'])} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
