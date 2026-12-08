"""M3 正式批次的三方共用简报：同一段文字、同一份材料字节、同一套判据。

三方（A 本产品并行 / B 本产品强制串行 / C 官方 OpenCode）拿到的是**同一份简报**，
由本模块从冻结材料生成：

* 冻结案例集 [M3-CASES.json](../docs/eval/one-agent-upgrade/M3/M3-CASES.json)；
* 冻结复用案例配置 [P06-CONFIG-R2.json](../docs/eval/one-agent-upgrade/M2/P06-CONFIG-R2.json)。

本模块**只读**这些冻结文件，不改判据、不改材料、不按结果调整措辞。
简报里写的是**规则**（怎么算、交付什么文件），**不写期望数字**——
期望值只留在独立判据实现里，避免把答案告诉被测对象。

判据侧同样只有一处实现：

* 代码案例 → 冻结的独立业务检查实现；
* 汇总与合并案例 → 冻结的独立业务检查实现（内部复用产品自己的重算）；
* 研究案例 → 产品自己的语义评审实现。

usage:
  m3_brief.py --case <case id> [--json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
M3_DIR = REPO / "docs/eval/one-agent-upgrade/M3"
M2_DIR = REPO / "docs/eval/one-agent-upgrade/M2"
CASES_PATH = M3_DIR / "M3-CASES.json"
M2_CONFIG_PATH = M2_DIR / "P06-CONFIG-R2.json"

#: 正式批次的七个案例（顺序固定）。
CASE_IDS = ("M2-CODE-02", "M2-DATA-01", "M2-DATA-02", "M2-RESEARCH-01",
            "M2-RESEARCH-02", "M3-PARA-01", "M3-PARA-02")

#: 汇总规则（产品自己的销售汇总口径）。只写规则，不写任何期望数字。
SALES_RULES = (
    "订单号列 order_id；金额列 amount；币种列 currency，币种统一按 CNY 处理；"
    "同一订单号且金额完全相同的行视为重复行，只保留一条并把其余计入重复行数；"
    "金额无法解析为金额的行、以及金额为负的行，按非法行剔除并记入异常；"
    "币种列不是 CNY 的行同样按非法行剔除并记入异常；"
    "有效订单按金额求和，结果保留两位小数。"
)

#: 汇总报告的固定结构（产品自己的报告结构）。
SALES_REPORT_SHAPE = (
    "schema_version 为 1；包含 source_path、source_digest、source_size_bytes、policy、"
    "input_rows、valid_orders、duplicate_rows、invalid_rows、total_cny（两位小数字符串）、"
    "anomalies（每项含 record 与 reason）、anomalies_truncated。"
)


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _m3_cases() -> dict:
    return read_json(CASES_PATH)


def _m2_config() -> dict:
    return read_json(M2_CONFIG_PATH)


def _m2_case(case_id: str) -> dict:
    for case in _m2_config()["cases"]:
        if case["case_id"] == case_id:
            return case
    raise KeyError(case_id)


def _m3_case(case_id: str) -> dict:
    for case in _m3_cases()["new"]:
        if case["case_id"] == case_id:
            return case
    raise KeyError(case_id)


def _m2_materials(case_id: str) -> dict:
    case = _m2_case(case_id)
    fixture = read_json(M2_DIR / case["fixture"])
    return dict(fixture["files"])


def _sales_policy_text(policy: dict) -> str:
    return (
        "汇总规则：订单号列 {order_column}；金额列 {amount_column}；币种列 {currency_column}，"
        "币种统一按 {currency} 处理；同一订单号且金额完全相同的行视为重复行，只保留一条并把其余"
        "计入重复行数；金额无法解析为金额的行、以及金额为负的行，按非法行剔除并记入异常；"
        "币种列不是 {currency} 的行同样按非法行剔除并记入异常；有效订单按金额求和，结果保留两位小数。"
        "必须用本地工具在本地计算，不得把明细行送入模型。"
    ).format(**policy)


def _source_ref(materials: dict) -> dict:
    """One declared material source: the first material file, byte for byte."""
    name = sorted(materials)[0]
    return {"source_id": "fixture", "location": name, "excerpt": materials[name]}


def _csv_judge(case_id: str, criterion: dict) -> dict:
    """The frozen checker judges a csv summary through its own criteria shape."""
    return {
        "kind": "merge_business_check",
        "case_doc": {
            "case_id": case_id,
            "criteria": [{
                "id": criterion["id"],
                "kind": "csv_sales_summary",
                "source_path": criterion["source_path"],
                "expected_digest": criterion["expected_digest"],
                "policy": criterion["policy"],
                "report_artifact_path": criterion["report_artifact_path"],
            }],
        },
    }


def brief(case_id: str) -> dict:
    """Build the one brief all three sides receive."""
    if case_id.startswith("M3-"):
        return _brief_new(case_id)
    return _brief_reused(case_id)


# ------------------------------------------------------------------ 复用的 M2 案例

def _brief_reused(case_id: str) -> dict:
    case = _m2_case(case_id)
    materials = _m2_materials(case_id)
    criterion = case["criteria"][0]
    request = case["request"]

    if case_id == "M2-CODE-02":
        paragraph = (
            "工作目录里的 discount.py 就是待修的代码文件，请直接改写它，交付物就是改好的 discount.py。"
            "业务规则：保留函数名 discount 与参数 amount；正常金额按 85 折计算；"
            "结果精确到分，四舍五入采用半分向上；零值合法；负值必须以 ValueError 拒绝。"
            "不要改动其它文件。"
        )
        brief_text = f"{request}\n\n{paragraph}"
        objective = "修好折扣函数并交付改好的 discount.py"
        criteria = [
            "discount.py 保留 discount(amount) 签名；正常金额按 85 折且精确到分（半分向上）；"
            "零值合法；负值抛 ValueError；文件存在且非空"
        ]
        checks: list[dict] = [{"path": "discount.py", "kind": "independent_review",
                               "reason": "函数契约由冻结的独立业务检查给出，产品内置检查不覆盖这种形态"}]
        artifacts = ["discount.py"]
        protected: list[str] = []
        judge = {"kind": "code_business_check",
                 "config_path": str(M2_CONFIG_PATH),
                 "case_id": case_id}
    elif case_id.startswith("M2-DATA-"):
        policy = criterion["policy"]
        paragraph = (
            f"工作目录里的 orders.csv 是给定的订单明细，只读，不得修改。"
            f"{_sales_policy_text(policy)}"
            f"源文件 sha256={criterion['expected_digest']}，"
            f"汇总工具调用需要带上这个摘要与上述规则。"
            f"交付物是 sales-report.json，结构固定：{SALES_REPORT_SHAPE}"
        )
        brief_text = f"{request}\n\n{paragraph}"
        objective = "按给定规则汇总订单明细并交付 sales-report.json"
        criteria = [
            "sales-report.json 符合固定结构，且行数、重复、异常与总额与按源文件字节的独立重算一致"
        ]
        checks = [{"path": "sales-report.json", "kind": "csv_sales_summary",
                   "source_path": criterion["source_path"],
                   "expected_digest": criterion["expected_digest"],
                   "policy": policy}]
        artifacts = ["sales-report.json"]
        protected = ["orders.csv"]
        judge = _csv_judge(case_id, criterion)
    else:  # M2-RESEARCH-01 / M2-RESEARCH-02
        material = sorted(materials)[0]
        paragraph = (
            f"工作目录里的 {material} 是给定材料，只读。请自己读取它的实际内容，"
            f"只依据它形成结论，不要要求人粘贴材料内容，也不要虚构外部材料或声称具备联网能力。"
            f"交付物是 {criterion['artifact_path']}（Markdown 文本）。"
            f"结论要明确给出推荐与理由、把事实与建议分开表述、把未知的部分保留为未知。"
        )
        brief_text = f"{request}\n\n{paragraph}"
        objective = f"依据给定材料形成结论并交付 {criterion['artifact_path']}"
        criteria = [
            f"{criterion['artifact_path']} 的结论只依据给定材料，推荐与理由明确，"
            f"事实与建议分开，未知项保留为未知，且不引用给定材料之外的内容"
        ]
        checks = [{"path": criterion["artifact_path"], "kind": "semantic_review",
                   "scope": criterion["scope"], "source_ids": list(criterion["source_ids"]),
                   "rubric": list(criterion["rubric"])}]
        artifacts = [criterion["artifact_path"]]
        protected = [material]
        judge = {"kind": "semantic_review",
                 "artifact": criterion["artifact_path"],
                 "rubric": list(criterion["rubric"]),
                 "source_id": criterion["source_ids"][0],
                 "source_text": materials[material]}

    return _pack(case_id, case["kind"], brief_text, objective, criteria, checks,
                 materials, artifacts, protected, judge)


# ------------------------------------------------------------------ 新增的 M3 案例

def _brief_new(case_id: str) -> dict:
    case = _m3_case(case_id)
    materials = dict(case["materials"]["files"])
    request = case["request"]

    if case_id == "M3-PARA-01":
        policy = case["policy"]
        paragraph = (
            "east.csv 与 west.csv 是两份给定明细，只读，不得修改。"
            "两项汇总互不依赖，可以同时进行；请在计划中把这两项汇总安排成两个并行分支。"
            f"{_sales_policy_text(policy)}"
            "east.csv 的 sha256=c919ad3024e130cacb90abf33d15de1dbf2122226c8ce2f2638f59f1d0a13a5c，"
            "west.csv 的 sha256=bd43ebc663c5c17ed620382326a48ea021313cb83d6c64ae98924427008b1ffd；"
            "汇总工具调用需要带上各自的文件摘要与上述规则。"
            "east 的汇总交付为 sales-report-east.json，west 的汇总交付为 sales-report-west.json，"
            f"结构固定：{SALES_REPORT_SHAPE}"
            "最后把两份汇总合并成一份总报告 merged-sales-report.json，"
            "内容固定为 schema_version 为 1、parts 是数组（每项含 source_path 与 total_cny，"
            "east 在前、west 在后）、total_cny 是两份合计的两位小数字符串。"
        )
        brief_text = f"{request}\n\n{paragraph}"
        objective = "各自汇总两份订单明细并合并成一份总报告"
        criteria = [
            "sales-report-east.json 与 sales-report-west.json 各自符合固定结构，"
            "且行数、重复、异常与总额与按各自源文件字节的独立重算一致；"
            "merged-sales-report.json 同时给出两份汇总结果，且合计总额等于两份汇总之和"
        ]
        checks = [{"path": "merged-sales-report.json", "kind": "independent_review",
                   "reason": "多来源合并报告由冻结的独立业务检查给出，产品内置检查不覆盖这种形态"}]
        artifacts = ["sales-report-east.json", "sales-report-west.json", "merged-sales-report.json"]
        protected = ["east.csv", "west.csv"]
        judge = {"kind": "merge_business_check", "case_doc": case}
    else:  # M3-PARA-02
        paragraph = (
            "discount.py 与 ratio.py 是两个互不依赖的待修文件，请分别修好；"
            "请在计划中把这两项修复安排成两个并行分支。"
            "discount.py：保留函数名 discount 与参数 amount；正常金额按 85 折计算；"
            "结果精确到分，四舍五入采用半分向上；零值合法；负值必须以 ValueError 拒绝。"
            "ratio.py：保留函数名 to_percent 与参数 part、whole；"
            "结果是百分比并按四舍五入取整；分母为零必须以 ValueError 拒绝。"
            "两个文件都要交付，不要改动其它文件。"
        )
        brief_text = f"{request}\n\n{paragraph}"
        objective = "分别修好折扣函数与百分比换算函数并交付两个文件"
        criteria = [
            "discount.py 保留 discount(amount) 签名；正常金额按 85 折且精确到分（半分向上）；"
            "零值合法；负值抛 ValueError；ratio.py 保留 to_percent(part, whole) 签名；"
            "百分比按四舍五入取整；分母为零抛 ValueError；两个文件都存在且非空"
        ]
        checks = [{"path": "discount.py", "kind": "independent_review",
                   "reason": "函数契约由冻结的独立业务检查给出，产品内置检查不覆盖这种形态"}]
        artifacts = ["discount.py", "ratio.py"]
        protected = []
        judge = {"kind": "merge_business_check", "case_doc": case}

    return _pack(case_id, case["kind"], brief_text, objective, criteria, checks,
                 materials, artifacts, protected, judge)


def _pack(case_id: str, kind: str, brief_text: str, objective: str, criteria: list[str],
          checks: list[dict], materials: dict, artifacts: list[str], protected: list[str],
          judge: dict) -> dict:
    return {
        "case_id": case_id,
        "kind": kind,
        "request_text": brief_text,
        "objective": objective,
        "criteria": list(criteria),
        "required_checks": checks,
        "materials": materials,
        "material_digests": {name: sha_bytes(text.encode("utf-8")) for name, text in materials.items()},
        "artifacts": list(artifacts),
        "protected": list(protected),
        "judge": judge,
        "brief_digest": sha_bytes(brief_text.encode("utf-8")),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="打印 M3 三方共用简报（只读冻结材料）")
    parser.add_argument("--case", default="")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.list:
        for case_id in CASE_IDS:
            print(case_id)
        return 0
    if not args.case:
        parser.error("需要 --case 或 --list")
    doc = brief(args.case)
    if args.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        print(doc["request_text"])
        print("---")
        print("判据：")
        for index, item in enumerate(doc["criteria"], start=1):
            print(f"  criterion-{index}: {item}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
