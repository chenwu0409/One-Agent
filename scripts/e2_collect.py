"""E2 记录收集：把运行文件固定成可判定的记录。

记录形状沿用既有的 ``M4RunRecord``（产品自己的判定层认这个形状，本轮**不改**它），
另外把本轮多出来的两读数带在同一条记录里：

* ``burden_items``：需人工逐条核对的件数（差异条目 + 汇总分组条目）。
  本轮的人工核对负担以**件数**为准，不用秒表——件数可复算，秒表不可复算。
* ``experience_reading``：产品自己能不能复用那条已发布经验——
  执行期模型有没有真的去读正文（``read_experience`` 工具调用次数）、
  产品有没有因此写采用记录。这一条是 E2 本轮特有的读数。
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

from m4_collect import record_from_run  # noqa: E402


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def collect(runs_dir: Path) -> list[dict]:
    """把运行目录里的运行文件收成记录（只收，不改）。"""
    out: list[dict] = []
    for path in sorted(runs_dir.glob("*.json")):
        doc = read_json(path)
        if "case_id" not in doc:
            continue
        record = record_from_run(path)
        payload = record.model_dump(mode="json")
        payload["burden_items"] = int(doc.get("burden_items") or 0)
        payload["judge_detail"] = doc.get("judge_detail", {})
        # 「两侧是否都交付」由批次在两侧都跑完后补进运行文件（人工负担只比这种样本）。
        payload["both_sides_delivered"] = bool(record.human_burden.both_sides_delivered)
        # 工作目录只留**最后一段**（本机绝对路径不进仓库，也不进记录）。
        payload["workspace"] = Path(doc.get("workspace", "")).name
        payload["source_file"] = path.name
        facts = doc.get("stage_facts", {})
        payload["experience_reading"] = {
            "execution_mode": facts.get("execution_mode", ""),
            "execution_mode_label": facts.get("execution_mode_label", ""),
            "executor": facts.get("executor", ""),
            "run_status": facts.get("run_status", ""),
            "action_count": facts.get("action_count", 0),
            "tool_calls": facts.get("tool_calls", {}),
            "experience_tool_calls": facts.get("experience_tool_calls", 0),
            "adopted": (doc.get("knowledge") or {}).get("experience_adopted"),
            "adoption_note": facts.get("adoption_note", ""),
            "no_bench_compensation": facts.get("no_bench_compensation", {}),
        }
        out.append(payload)
    if not out:
        raise ValueError(f"{runs_dir} 里没有运行记录")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="E2 记录收集")
    parser.add_argument("--runs", required=True, help="运行文件目录")
    parser.add_argument("--out", required=True, help="记录输出文件")
    args = parser.parse_args()

    records = collect(Path(args.runs))
    payload = {
        "schema_version": 1,
        "artifact": "E2-RECORDS",
        "purpose": "E2（用产品自己的路重测复用收益）的运行记录。记录形状沿用 M4RunRecord，"
                   "另带本轮的 burden_items（需人工逐条核对的件数）"
                   "与 experience_reading（产品自己能不能复用那条已发布经验）。",
        "record_shape_note": "沿用产品既有记录形状（src/apcore/eval/knowledge_effects.py），"
                             "本轮未改该模块。",
        "records": records,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    print(f"已写出 {out}（{len(records)} 条记录）")
    for item in records:
        reading = item.get("experience_reading", {})
        print(f"  {item['case_id']} {item['arm']} {item['stage']} "
              f"质量={item['outcome']['quality']} "
              f"核对件数={item['burden_items']} "
              f"用时={item['metrics'].get('wall_clock_seconds')}s "
              f"token={item['metrics'].get('total_tokens')} "
              f"读经验={reading.get('experience_tool_calls')}次 "
              f"采用={reading.get('adopted')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
