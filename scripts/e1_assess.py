"""E1 判定：把记录聚合成「复用更划算／仍然不划算」的读数。

判定层沿用产品自己的实现（``src/apcore/eval/knowledge_effects.py``）：
墙钟、花费、质量的门槛常量与聚合都在那里，本轮**一个常量都不改**。

本轮另外做三件事：

1. **人工核对负担按件数比**：本轮用「需人工逐条核对的件数」（差异条目 + 汇总分组条目）
   作为负担的可复算读数，不用秒表——件数的可复算性比秒表强。
2. **只跑一个方向**：案例集里只有一个案例，样本量 N=1，不做统计外推。
3. **结论只有两种，都要写清**：达门槛就是「复用更划算」，没达就是「仍然不划算」。
   两种结论都不许被包装成前者；两种都要留下「不得把复用设为默认」的适用边界。

另外，M4 那几条与撤回有关的门禁（撤回后是否停止采用、撤回前引用是否可查）在本轮
**不适用**——本轮没有撤回阶段，它们的读数是「未知」而不是「失败」，不得当成失败读。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
sys.stdout.reconfigure(encoding="utf-8")

from apcore.eval.knowledge_effects import (  # noqa: E402
    REUSE_BENEFIT, REUSE_COST_RATIO, M4RunRecord, assess,
)

#: M4 专用、本轮不适用的门禁（没有撤回阶段 → 读数是未知，不是失败）。
NOT_APPLICABLE_GATES = ("revocation_effect", "history_traceable")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _records(payload: dict) -> list[M4RunRecord]:
    out = []
    for item in payload["records"]:
        data = {key: value for key, value in item.items()
                if key not in ("burden_items", "judge_detail", "both_sides_delivered",
                               "workspace", "source_file", "bench_compensation",
                               "experience_brief")}
        out.append(M4RunRecord.model_validate(data))
    return out


def _side(payload: dict, arm: str) -> dict:
    for item in payload["records"]:
        if item["arm"] == arm:
            return item
    return {}


def e1_verdict(payload: dict, reading: dict) -> dict:
    """本轮的四道门：质量、用时、花费、人工核对负担。"""
    reuse = _side(payload, "reuse")
    control = _side(payload, "control")
    gates: dict[str, dict] = {}

    # 质量：复用侧必须合格（委托标准 C）。对照侧的质量只报，不作为复用侧的门槛。
    reuse_quality = reuse.get("outcome", {}).get("quality", "unknown")
    gates["e1_quality"] = {
        "verdict": "passed" if reuse_quality == "passed" else reuse_quality,
        "reason": (f"复用侧按委托标准 C 合格（对照侧：{control.get('outcome', {}).get('quality', 'unknown')}）"
                   if reuse_quality != "unknown" else "复用侧质量缺测"),
        "reuse_quality": reuse_quality,
        "control_quality": control.get("outcome", {}).get("quality", "unknown"),
    }

    # 用时：沿用冻结阈值（下降 ≥ 20%）。
    wall_detail = reading["gates"]["reuse_benefit"].get("wall_detail")
    if wall_detail is None:
        gates["e1_wall"] = {"verdict": "unknown", "reason": "用时读数缺测", "detail": None}
    else:
        reduction = wall_detail["reduction"]
        gates["e1_wall"] = {
            "verdict": "passed" if reduction >= REUSE_BENEFIT - 1e-12 else "failed",
            "reason": (f"复用侧用时比对照侧少 {reduction:.1%}（门槛 {REUSE_BENEFIT:.0%}）"
                       if reduction >= REUSE_BENEFIT - 1e-12 else
                       f"复用侧用时只比对照侧少 {reduction:.1%}，没到门槛 {REUSE_BENEFIT:.0%}"),
            "detail": wall_detail,
        }

    # 花费：沿用冻结阈值（≤ 1.2 倍）。
    cost = reading["gates"]["reuse_cost"]
    gates["e1_cost"] = {
        "verdict": cost["verdict"],
        "reason": cost["reason"],
        "detail": cost.get("detail"),
    }

    # 人工核对负担：按件数比，且只比两侧都交付的样本。
    reuse_delivered = bool(reuse.get("both_sides_delivered"))
    control_delivered = bool(control.get("both_sides_delivered"))
    reuse_items = reuse.get("burden_items")
    control_items = control.get("burden_items")
    if not reuse_delivered or not control_delivered or reuse_items is None or control_items is None:
        gates["e1_human_burden"] = {
            "verdict": "unknown",
            "reason": "没有两侧都交付的样本，负担不可比（记未知）",
            "detail": None,
        }
    else:
        reduction = (control_items - reuse_items) / control_items if control_items else 0.0
        gates["e1_human_burden"] = {
            "verdict": "passed" if reuse_items <= control_items else "failed",
            "reason": (f"复用侧要人工核对 {reuse_items} 件，对照侧 {control_items} 件"
                       f"（{reduction:.1%}）" if reuse_items <= control_items else
                       f"复用侧要人工核对 {reuse_items} 件，比对照侧的 {control_items} 件还多"),
            "detail": {"reuse": reuse_items, "control": control_items,
                       "reduction": round(reduction, 4),
                       "measurement_identity": "authorized_agent",
                       "measurement_note": "本轮负担按「需人工逐条核对的件数」计（可复算），"
                                           "不是秒表读数；不解读为人的注意力成本变化"},
        }

    verdicts = [item["verdict"] for item in gates.values()]
    if "failed" in verdicts:
        verdict = "failed"
        conclusion = "仍然不划算"
    elif all(item == "passed" for item in verdicts):
        verdict = "passed"
        conclusion = "复用更划算"
    else:
        verdict = "unknown"
        conclusion = "读数不足，不能下结论"
    return {
        "verdict": verdict,
        "conclusion": conclusion,
        "gates": gates,
        "applicable_boundary": ("无论结论是哪一种，「不得把复用设为默认动作、经验不得被发布成通用规则」"
                                "这条硬结论继续有效；本轮只解除「是否更划算」这一条。"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="E1 判定：复用收益读数")
    parser.add_argument("--records", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--exclude-case", default="", help="再做一份剔除该案例的读数")
    args = parser.parse_args()

    payload = read_json(Path(args.records))
    records = _records(payload)
    case_ids = sorted({item.case_id for item in records})
    reading = assess(tuple(records), case_ids, set())
    verdict = e1_verdict(payload, reading["all_cases"])

    out_payload = {
        "schema_version": 1,
        "artifact": "E1-ASSESSMENT",
        "purpose": "E1 阶段二的复用收益读数。门槛沿用产品既有判定层，"
                   "本轮不改任何常量。",
        "thresholds": {"reuse_benefit": REUSE_BENEFIT, "reuse_cost_ratio": REUSE_COST_RATIO},
        "sample": {"cases": case_ids, "repeats": 1,
                   "note": "N=1，不做统计外推；重复观察与正式读数分开写"},
        "frozen_reading": reading,
        "not_applicable_gates": {
            "gates": list(NOT_APPLICABLE_GATES),
            "reason": "本轮没有撤回阶段，这两条门禁读数为「未知」，不得当成失败读。",
        },
        "e1": verdict,
    }
    if args.exclude_case:
        excluded = assess(tuple(records), case_ids, {args.exclude_case})
        out_payload["reading_excluding_named_case"] = excluded
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes((json.dumps(out_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    print(f"已写出 {out}")
    print(f"结论：{verdict['conclusion']}（判定：{verdict['verdict']}）")
    for name, item in verdict["gates"].items():
        print(f"  {name}: {item['verdict']} —— {item['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
