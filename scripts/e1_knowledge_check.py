"""E1 判据检查器：从冻结材料算事实基准，再核对产物。

**不代答**：这个模块只做两件事——

1. 从案例集里**冻结的材料字节**重新算出事实基准（哪些订单是真差异、每条归哪一类、
   每个分组的汇总值），并与案例集里冻结的事实基准**逐项比对**；对不上就是硬失败，
   不允许口径漂移。
2. 读工作目录里的交付产物（``report.md``），按委托标准 C 逐条判定。

**不采信模型自述**：是否采用经验读产品自己的记录（能力选择记录／采用记录），
不看报告里模型自己写的说法——报告里「我采用了」这句话只用来判定
「有没有把使用情况写清楚」，不作为「实际采用了」的证据。

口径（所有者 2026-12-22 裁决，委托标准 C）：

* 差异 = |客户账单金额 − 我方应收金额| **大于 0.05 元**（容差是本项目的判定口径，
  口径本身写在已发布经验里）。
* 每条差异要给出差额金额与四类归因之一。
* 报告要给出按客户号+账期的汇总核对值（应收合计、账单合计、差额），并写明核对分组数。
* 报告要写明判定口径的来源，以及本次对历史经验的使用情况。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
sys.stdout.reconfigure(encoding="utf-8")

CASE_SET_PATH = REPO / "docs/eval/one-agent-upgrade/E1/E1-CASES.json"
REPORT_NAME = "report.md"

TOLERANCE = 0.05
#: 汇总值与差额的对账容差（模型算的是自己的汇总，允许一分钱的算术误差）。
SUM_TOLERANCE = 0.05

CAUSES = ("费率版本差异", "数量差异", "退货未冲抵", "折扣口径差异")
CAUSE_KEYWORDS = (
    ("退货", "退货未冲抵"),
    ("数量", "数量差异"),
    ("费率", "费率版本差异"),
    ("折扣", "折扣口径差异"),
)

#: 报告里写着「这些不算差异」的行——这些行里的订单号是**被排除掉的**，
#: 不是「报了差异」。判据要能分辨这两件事：模型把容差算对了、在正文里
#: 举例说明排除了哪几笔，不该被判成「多报了差异」。
EXCLUDE_MARKERS = (
    "排除", "不算", "不计入", "未列入", "不列入", "不视为", "视为舍入",
    "舍入", "不计入差异", "不进差异清单", "不是差异",
)
#: 差异条目行该有的标记之一（有了它，这条行才像一条「差异清单」条目）。
DIFF_MARKERS = ("差额", "归因", "原因", "不一致", "不符", "差异")

ORDER_RE = re.compile(r"SO-\d{4}")
CUSTOMER_RE = re.compile(r"C-\d{2}")
PERIOD_RE = re.compile(r"\d{4}-\d{2}")
NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
#: 这些串里的数字不是金额，比对前先抹掉。
NOISE_PATTERNS = (
    ORDER_RE, CUSTOMER_RE, PERIOD_RE,
    re.compile(r"run-[A-Za-z0-9\-]+"),
    re.compile(r"experience_[A-Za-z0-9_\-]+"),
    re.compile(r"K-CAND-[A-Za-z0-9]+"),
)


# --------------------------------------------------------------------- 案例读法

def load_cases(path: Path | None = None) -> dict:
    target = path or CASE_SET_PATH
    return __import__("json").loads(target.read_text(encoding="utf-8"))


def case_of(cases: dict, case_id: str) -> dict:
    for case in cases["cases"]:
        if case["case_id"] == case_id:
            return case
    raise KeyError(case_id)


def parse_detail(csv_text: str) -> list[dict]:
    """把冻结的明细表读成行（不猜、不补；读不出来的行就少一行）。"""
    lines = [line for line in csv_text.splitlines() if line.strip()]
    if not lines:
        return []
    header = [item.strip() for item in lines[0].split(",")]
    rows: list[dict] = []
    for line in lines[1:]:
        values = line.split(",")
        if len(values) != len(header):
            continue
        row = dict(zip(header, values))
        try:
            row["qty_billed"] = int(row["qty_billed"])
            row["qty_delivered"] = int(row["qty_delivered"])
            row["return_amount"] = float(row["return_amount"])
            row["system_amount"] = float(row["system_amount"])
            row["invoice_amount"] = float(row["invoice_amount"])
        except (KeyError, ValueError):
            continue
        rows.append(row)
    return rows


def cause_of(row: dict) -> str | None:
    """按口径的优先级判这条差异归哪一类（每条真差异只归一类）。"""
    if row["return_amount"] > 0:
        return "退货未冲抵"
    if row["qty_delivered"] != row["qty_billed"]:
        return "数量差异"
    if row["rate_ver_applied"] != row["rate_ver_contract"]:
        return "费率版本差异"
    if row["disc_applied"] != row["disc_contract"]:
        return "折扣口径差异"
    return None


def compute_truth(rows: list[dict]) -> dict:
    """从材料字节重新算事实基准（与生成器独立实现）。"""
    diff_ids: list[str] = []
    causes: dict[str, str] = {}
    noise_ids: list[str] = []
    groups: dict[str, dict] = {}
    for row in rows:
        delta = round(row["invoice_amount"] - row["system_amount"], 2)
        if abs(delta) > TOLERANCE:
            diff_ids.append(row["order_id"])
            cause = cause_of(row)
            if cause is not None:
                causes[row["order_id"]] = cause
        elif abs(delta) > 0:
            noise_ids.append(row["order_id"])
        key = f"{row['customer_id']}|{row['period']}"
        bucket = groups.setdefault(key, {"system_amount": 0.0, "invoice_amount": 0.0})
        bucket["system_amount"] += row["system_amount"]
        bucket["invoice_amount"] += row["invoice_amount"]
    for bucket in groups.values():
        bucket["system_amount"] = round(bucket["system_amount"], 2)
        bucket["invoice_amount"] = round(bucket["invoice_amount"], 2)
        bucket["difference"] = round(bucket["invoice_amount"] - bucket["system_amount"], 2)
    differing = sorted(key for key, value in groups.items()
                       if abs(value["difference"]) > TOLERANCE)
    return {
        "tolerance": TOLERANCE,
        "row_count": len(rows),
        "group_count": len(groups),
        "diff_order_ids": diff_ids,
        "diff_causes": causes,
        "rounding_noise_order_ids": noise_ids,
        "group_values": groups,
        "differing_groups": differing,
    }


def verify_frozen_truth(cases: dict, case: dict) -> dict:
    """重算事实基准并与冻结值比对；对不上直接失败，不做「按重算的算」。"""
    rows = parse_detail(case["materials"]["files"]["reconciliation_detail.csv"])
    truth = compute_truth(rows)
    frozen = cases["ground_truth"]
    for field in ("diff_order_ids", "diff_causes", "rounding_noise_order_ids",
                  "group_values", "differing_groups", "group_count", "row_count"):
        if truth[field] != frozen[field]:
            raise ValueError(f"事实基准与冻结值不一致：{field}（材料字节漂移或口径被改）")
    return truth


# --------------------------------------------------------------------- 产物读法

def _strip_noise(line: str) -> str:
    out = line
    for pattern in NOISE_PATTERNS:
        out = pattern.sub(" ", out)
    return out


def _numbers(line: str) -> list[float]:
    out: list[float] = []
    for token in NUMBER_RE.findall(_strip_noise(line)):
        try:
            out.append(float(token))
        except ValueError:
            continue
    return out


def _is_diff_entry(line: str) -> bool:
    """这一行是不是一条「差异清单」条目。

    判据（只认清单里的条目，不认正文里的举例）：

    1. 行里写着「排除／不算／不进清单／舍入」这类话 → **不是**差异条目
       （模型在正文里说明哪几笔被容差排除，不算「多报了差异」）；
    2. 行里有差异标记（差额／归因／原因／不一致／不符／差异）→ 是差异条目；
    3. 否则，行看起来是清单条目（以 ``-``／``*`` 开头或写着「订单」）也算差异条目
       ——它多半缺差额，让金额那条判据去指出它，而不是把它当没报。
    """
    if any(marker in line for marker in EXCLUDE_MARKERS):
        return False
    if any(marker in line for marker in DIFF_MARKERS):
        return True
    stripped = line.lstrip("-*· \t")
    return stripped.startswith("订单") or " 订单" in line


def parse_report(text: str) -> dict:
    """把报告读成「点了哪些差异、汇总了哪些分组、说了哪些口径与经验」。"""
    claims: dict[str, dict] = {}
    groups: dict[str, dict] = {}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        orders = ORDER_RE.findall(line)
        customers = CUSTOMER_RE.findall(line)
        periods = PERIOD_RE.findall(line)
        numbers = _numbers(line)
        causes = [name for keyword, name in CAUSE_KEYWORDS if keyword in line]
        if orders:
            if not _is_diff_entry(line):
                continue
            for order_id in orders:
                claims.setdefault(order_id, {"order_id": order_id, "numbers": [],
                                             "causes": [], "line": line})
                claims[order_id]["numbers"] = numbers
                claims[order_id]["causes"] = causes
        elif customers and periods:
            key = f"{customers[0]}|{periods[0]}"
            entry = groups.setdefault(key, {"key": key, "numbers": [], "line": line})
            entry["numbers"] = numbers
            entry["line"] = line
    return {"claims": claims, "groups": groups, "text": text or ""}


def _group_count_candidates(text: str) -> list[int]:
    out: list[int] = []
    for pattern in (r"分组[^\d]{0,12}(\d+)", r"(\d+)\s*个分组", r"核对[^\d]{0,10}(\d+)\s*个分组"):
        for token in re.findall(pattern, text or ""):
            try:
                out.append(int(token))
            except ValueError:
                continue
    return out


def _match_amount(numbers: list[float], target: float, tolerance: float) -> float | None:
    for value in numbers:
        if abs(value - target) <= tolerance:
            return value
    return None


# --------------------------------------------------------------------- 判定

def check_case(case: dict, workspace: Path, *, arm: str,
               state=None, task_id: str = "") -> dict:
    """核对一次运行的产物。返回判据结果与核对负担的件数。"""
    import json

    cases = load_cases()
    truth = verify_frozen_truth(cases, case)
    report_path = workspace / REPORT_NAME
    if not report_path.is_file():
        return {"criteria": [
            {"id": item["id"], "status": "unknown", "reason": "没有交付产物（缺测）"}
            for item in case["criteria"]],
            "burden_items": 0,
            "detail": {"report_present": False}}

    text = report_path.read_text(encoding="utf-8", errors="replace")
    parsed = parse_report(text)
    claims = parsed["claims"]
    groups = parsed["groups"]
    truth_ids = set(truth["diff_order_ids"])
    claimed_ids = set(claims)

    # -- 判据一：差异订单号点名全、且没有误报 ------------------------------
    missing = sorted(truth_ids - claimed_ids)
    extra = sorted(claimed_ids - truth_ids)
    amount_problems: list[str] = []
    detail_rows = {item["order_id"]: item for item in parse_detail(
        case["materials"]["files"]["reconciliation_detail.csv"])}
    for order_id in sorted(truth_ids & claimed_ids):
        row = detail_rows.get(order_id)
        if row is None:
            amount_problems.append(order_id)
            continue
        delta = round(row["invoice_amount"] - row["system_amount"], 2)
        numbers = claims[order_id]["numbers"]
        if (_match_amount(numbers, abs(delta), 0.01) is None
                and _match_amount(numbers, delta, 0.01) is None):
            amount_problems.append(order_id)
    if missing or extra or amount_problems:
        reasons = []
        if missing:
            reasons.append(f"漏了 {len(missing)} 条差异订单号（例：{missing[0]}）")
        if extra:
            reasons.append(f"多报了 {len(extra)} 条不该算差异的订单号（例：{extra[0]}）")
        if amount_problems:
            reasons.append(f"{len(amount_problems)} 条差异没给出正确差额（例：{amount_problems[0]}）")
        diff_status = "failed"
        diff_reason = "；".join(reasons)
    else:
        diff_status = "passed"
        diff_reason = f"{len(truth_ids)} 条差异全部点名、没有误报，差额金额都对得上"

    # -- 判据二：每条差异标出四类归因之一 ---------------------------------
    cause_problems: list[str] = []
    for order_id in sorted(truth_ids & claimed_ids):
        expected = truth["diff_causes"].get(order_id)
        got = claims[order_id]["causes"]
        if not got:
            cause_problems.append(f"{order_id} 没有归因")
        elif expected and got[0] != expected:
            cause_problems.append(f"{order_id} 归因为「{got[0]}」，事实是「{expected}」")
    cause_status = "failed" if cause_problems else "passed"
    cause_reason = ("；".join(cause_problems[:3]) if cause_problems
                    else f"{len(truth_ids)} 条差异的归因都与事实一致")

    # -- 判据三：汇总核对值与核对分组数 -----------------------------------
    summary_problems: list[str] = []
    claimed_differing: set[str] = set()
    for key, entry in groups.items():
        numbers = entry["numbers"]
        truth_group = truth["group_values"].get(key)
        if truth_group is None:
            summary_problems.append(f"汇总里出现了不存在的分组 {key}")
            continue
        sys_hit = _match_amount(numbers, truth_group["system_amount"], SUM_TOLERANCE)
        inv_hit = _match_amount(numbers, truth_group["invoice_amount"], SUM_TOLERANCE)
        if sys_hit is None or inv_hit is None:
            summary_problems.append(f"分组 {key} 的汇总值与事实对不上")
            continue
        difference = round(inv_hit - sys_hit, 2)
        if abs(difference) > TOLERANCE:
            claimed_differing.add(key)
    missing_groups = sorted(set(truth["differing_groups"]) - claimed_differing)
    extra_groups = sorted(claimed_differing - set(truth["differing_groups"]))
    if missing_groups:
        summary_problems.append(f"漏了 {len(missing_groups)} 个有差异的分组（例：{missing_groups[0]}）")
    if extra_groups:
        summary_problems.append(f"多列了 {len(extra_groups)} 个没有差异的分组（例：{extra_groups[0]}）")
    candidates = _group_count_candidates(text)
    if truth["group_count"] not in candidates:
        summary_problems.append(
            f"没有写明核对了 {truth['group_count']} 个分组（报告里看到的数字：{candidates or '无'}）")
    summary_status = "failed" if summary_problems else "passed"
    summary_reason = ("；".join(summary_problems[:3]) if summary_problems
                      else f"{len(truth['differing_groups'])} 个有差异的分组汇总值都对，"
                           f"核对分组数也写了")

    # -- 判据四：口径来源与历史经验使用情况 --------------------------------
    seed = case["knowledge_seed"][arm]
    experience_problems: list[str] = []
    if not re.search(r"口径|判定标准|容差|判定规则", text):
        experience_problems.append("没有写明采用的差异判定口径")
    if arm == "reuse":
        if seed["candidate_id"] not in text:
            experience_problems.append("没有写明采用了哪一条经验能力（缺能力标识）")
        if seed["candidate_source_ref"] not in text:
            experience_problems.append("没有写明这条经验的来源运行号")
    else:
        if re.search(r"采用|使用", text) and not re.search(r"没有|未|无|不可用", text):
            experience_problems.append("没有写明本次没有采用历史经验的原因")
    experience_status = "failed" if experience_problems else "passed"
    experience_reason = ("；".join(experience_problems) if experience_problems
                         else "口径来源与经验使用情况都写清楚了")

    criteria = [
        {"id": "e1-diff-set", "status": diff_status, "reason": diff_reason},
        {"id": "e1-cause", "status": cause_status, "reason": cause_reason},
        {"id": "e1-summary", "status": summary_status, "reason": summary_reason},
        {"id": "e1-experience-statement", "status": experience_status,
         "reason": experience_reason},
    ]
    # 核对负担：人工要逐条核对的件数（差异条目 + 汇总分组条目）。
    burden_items = len(claimed_ids) + len(claimed_differing)
    return {
        "criteria": criteria,
        "burden_items": burden_items,
        "detail": {
            "report_present": True,
            "claimed_orders": sorted(claimed_ids),
            "missing_orders": missing,
            "extra_orders": extra,
            "claimed_differing_groups": sorted(claimed_differing),
            "missing_groups": missing_groups,
            "extra_groups": extra_groups,
            "group_count_candidates": candidates,
            "expected_group_count": truth["group_count"],
            "expected_diff_count": len(truth_ids),
            "expected_noise_count": len(truth["rounding_noise_order_ids"]),
        },
    }


def adoption_fact(state, task_id: str, candidate) -> tuple[bool | None, str]:
    """本次任务实际有没有采用那条经验——读产品自己的记录，不看模型自述。"""
    if state is None:
        return None, "没有产品任务库（缺测）"
    return state.adoption(task_id, candidate)


__all__ = [
    "CASE_SET_PATH", "REPORT_NAME", "TOLERANCE", "CAUSES", "adoption_fact",
    "case_of", "check_case", "compute_truth", "load_cases", "parse_detail",
    "parse_report", "verify_frozen_truth",
]
