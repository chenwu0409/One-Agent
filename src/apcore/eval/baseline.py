"""回归基线：把评测结果钉住，改动前后比一比。

为什么要有基线：
评测报告只说"这一轮怎么样"，不说"比上一轮是好了还是坏了"。
压缩逻辑、样本、记忆层任何一处改动，都可能让某个指标悄悄掉下去——
而报告仍然显示"通过"。基线就是那根钉子：改动之后必须**不比基线差**。

口径与 D-01 一致：
- **红线是硬门槛**：红线存活率、样本通过情况不得比基线差，差了就判失败；
- **可见性只报告不设闸**：可见率下降只提示，让人知道压缩策略变狠了。

**基线只钉"进版本管理的样本"**（合成样本 + 人工入库样本）。
自动收录的样本（`eval/samples/auto/`）是运行产物——每台机器捞到的对话不一样，
把它们钉进基线会让"换个机器就报样本数少了"变成常态。
自动样本照样参与评测（跑出问题要看得见），只是不进这根钉子。

基线文件进版本管理（默认 `eval/baseline/compression.json`），
和代码一起改、一起看、一起回滚。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# 基线文件位置（相对项目根）
BASELINE_PATH = Path("eval") / "baseline" / "compression.json"

# 进基线的样本来源：合成样本 + 人工入库样本。
# "auto"（自动收录）是运行产物，不进基线。
PINNED_SOURCES = frozenset({"synthetic", "real"})


def baseline_path(path: Path | None = None) -> Path:
    """基线文件路径（默认在项目根的 eval/baseline/ 下）。"""
    if path is not None:
        return path
    from ..settings import get_settings

    return get_settings().project_root / BASELINE_PATH


def pinned_dict(report) -> dict[str, Any]:
    """取"进版本管理的那部分样本"的评测结果。

    自动收录的样本不进基线——它们是运行产物，每台机器捞到的对话不一样，
    钉进去会让"换个机器就报样本数少了"变成常态。
    """
    return report.subset(set(PINNED_SOURCES)).as_dict()


def save_baseline(report: dict[str, Any], path: Path | None = None) -> Path:
    """把这一轮评测结果写成基线。"""
    target = baseline_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "total_cases": report.get("total_cases", 0),
        "failed_cases": report.get("failed_cases", 0),
        "survived_ratio": report.get("survived_ratio", 1.0),
        "visible_ratio": report.get("visible_ratio", 1.0),
        "archive_ok": report.get("archive_ok", True),
        # 被排除的样本也记下来：基线样本数变少时，要能说清是"口径收紧"还是"样本丢了"
        "excluded": [
            {
                "case_id": e.get("case_id", ""),
                "source": e.get("source", ""),
                "reason": e.get("reason", ""),
            }
            for e in report.get("excluded", [])
        ],
        "cases": [
            {
                "case_id": c.get("case_id", ""),
                "passed": bool(c.get("passed", False)),
                "survived_ratio": c.get("survived_ratio", 1.0),
                "visible_ratio": c.get("visible_ratio", 1.0),
            }
            for c in report.get("cases", [])
        ],
    }
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return target


def load_baseline(path: Path | None = None) -> dict[str, Any]:
    """读基线文件（没有就当空——没有基线时不该让自检崩掉）。"""
    target = baseline_path(path)
    if not target.exists():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def compare(
    current: dict[str, Any], baseline: dict[str, Any]
) -> tuple[list[str], list[str]]:
    """比一比当前结果与基线。

    返回 (退化项, 提示项)：
    - 退化项：红线层面的倒退，非空就判失败；
    - 提示项：可见性之类的变化，只报告不判失败。
    """
    regressions: list[str] = []
    notes: list[str] = []

    if not baseline:
        return regressions, ["没有基线可比（先跑一次 --update-baseline 生成）"]

    # 样本数：变少说明有样本丢了，不该悄悄发生。
    # 但"人工降级"是有意为之的口径收紧，不算丢失——只要能对上是被降级的那几条。
    base_total = int(baseline.get("total_cases", 0) or 0)
    cur_total = int(current.get("total_cases", 0) or 0)
    cur_excluded = {
        str(e.get("case_id", "")) for e in current.get("excluded", []) if e.get("case_id")
    }
    base_case_ids = {str(c.get("case_id", "")) for c in baseline.get("cases", [])}
    if cur_total < base_total:
        cur_case_ids = {str(c.get("case_id", "")) for c in current.get("cases", [])}
        if not base_case_ids:
            # 基线里没有逐样本清单，无从判断是"降级"还是"丢失"——保守判退化
            regressions.append(f"样本数从 {base_total} 降到 {cur_total}（有样本丢了）")
        else:
            # 逐样本对照：基线里的样本既不在本轮结果里，也不在被降级名单里 → 真丢了
            lost = (base_case_ids - cur_case_ids) - cur_excluded
            if lost:
                regressions.append(
                    f"样本数从 {base_total} 降到 {cur_total}，其中 {len(lost)} 条既不在结果里"
                    f"也不在降级名单里（真的丢了）：{', '.join(sorted(lost))}"
                )
            else:
                notes.append(
                    f"样本数从 {base_total} 降到 {cur_total}："
                    f"{len(cur_excluded)} 条被人工降级（口径收紧，非丢失）"
                )

    # 未通过样本：只允许变少
    base_failed = int(baseline.get("failed_cases", 0) or 0)
    cur_failed = int(current.get("failed_cases", 0) or 0)
    if cur_failed > base_failed:
        regressions.append(
            f"未通过样本从 {base_failed} 个增加到 {cur_failed} 个"
        )

    # 红线存活率：硬门槛
    base_survived = float(baseline.get("survived_ratio", 1.0) or 0.0)
    cur_survived = float(current.get("survived_ratio", 1.0) or 0.0)
    if cur_survived < base_survived:
        regressions.append(
            f"红线存活率从 {base_survived:.0%} 降到 {cur_survived:.0%}"
        )

    # 逐样本：基线里通过的样本现在不能失败
    base_cases = {str(c.get("case_id")): c for c in baseline.get("cases", [])}
    for case in current.get("cases", []):
        cid = str(case.get("case_id", ""))
        old = base_cases.get(cid)
        if old is None:
            continue
        if old.get("passed") and not case.get("passed"):
            regressions.append(f"样本「{cid}」从通过变成未通过")

    # 可见性：只报告不设闸（与 D-01 一致）
    base_visible = float(baseline.get("visible_ratio", 1.0) or 0.0)
    cur_visible = float(current.get("visible_ratio", 1.0) or 0.0)
    if cur_visible < base_visible:
        notes.append(
            f"关键诉求可见率从 {base_visible:.0%} 降到 {cur_visible:.0%}"
            "（只报告，不判失败——说明压缩策略变狠了，是改策略的依据）"
        )
    elif cur_visible > base_visible:
        notes.append(f"关键诉求可见率从 {base_visible:.0%} 升到 {cur_visible:.0%}")

    return regressions, notes
