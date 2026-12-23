"""E1 重新判定：把一次留档按**当前的判据**再判一次，并把读数补齐。

**什么时候用**：判据本身改了（判据是台架的一部分），或者上一次留档因为台架缺陷
没记上用时与花费。重新判定**不重新跑模型**——产物还在，就用它重判。

**它改什么**（全部写进运行记录里的 ``stage_facts.rejudge``，不留暗账）：

1. ``outcome.criteria`` / ``outcome.quality``：按现在的判据重判；
2. ``burden_items``：按现在的判据重算；
3. ``judge_detail``：重判的细节；
4. ``metrics``：用时与花费——**只从产品自己的记录里读**
   （用量台账 ``task_budget.json``、运行事件表），读不到就记缺测，不猜。

**它不改什么**：材料、事实基准、产物、已发布经验、阈值——一律不动。

用法：

    python scripts/e1_rejudge.py --run <运行文件> --run-home <这一侧的运行目录>
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
sys.stdout.reconfigure(encoding="utf-8")

import e1_knowledge_check as checker  # noqa: E402


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _tokens_from_product_ledger(run_home: Path, task_id: str) -> dict | None:
    """从产品自己的用量台账读花费（读不到就记缺测）。"""
    os.environ["AP_HOME"] = str(run_home / "runtime")
    os.environ["AP_TRACE"] = "0"
    try:
        from apcore import budget

        spent = budget.snapshot(task_id)["spent"]
    except Exception:  # noqa: BLE001 - 读不到就记缺测，不猜
        return None
    return {
        "input_tokens": int(spent.get("input_tokens") or 0),
        "output_tokens": int(spent.get("output_tokens") or 0),
        "total_tokens": int(spent.get("total_tokens") or 0),
    }


def _wall_from_product_events(run_home: Path, task_id: str) -> float | None:
    """从产品自己的运行事件表读这次运行用了多久（第一个事件到最后一个事件）。"""
    db = run_home / "runtime" / "state" / "task_runtime.sqlite"
    if not db.is_file():
        return None
    try:
        conn = sqlite3.connect(db)
        rows = conn.execute(
            "select created_at from events where task_id = ? order by sequence",
            (task_id,)).fetchall()
        conn.close()
    except Exception:  # noqa: BLE001 - 读不到就记缺测，不猜
        return None
    if len(rows) < 2:
        return None
    def _parse(text: str) -> datetime:
        return datetime.fromisoformat(str(text))
    try:
        start = _parse(rows[0][0])
        end = _parse(rows[-1][0])
    except ValueError:
        return None
    return round((end - start).total_seconds(), 3)


def rejudge(run_path: Path, run_home: Path) -> dict:
    doc = _read_json(run_path)
    case_id = doc["case_id"]
    arm = doc["arm"]
    task_id = str(doc.get("stage_facts", {}).get("task_id", ""))
    workspace = Path(str(doc.get("workspace", "")))
    if not workspace.is_absolute():
        workspace = run_home / "workspaces" / f"{case_id}-{arm}"
    if not workspace.is_dir():
        raise SystemExit(f"找不到这一次的工作目录：{workspace}")

    cases = checker.load_cases()
    case = checker.case_of(cases, case_id)
    judged = checker.check_case(case, workspace, arm=arm)

    from apcore.eval.collaboration_effects import worse

    criteria = [{"id": item["id"], "status": item["status"],
                 "reason": item.get("reason", "")} for item in judged["criteria"]]
    quality = worse(*[item["status"] for item in criteria]) if criteria else "unknown"

    tokens = _tokens_from_product_ledger(run_home, task_id) if task_id else None
    wall = _wall_from_product_events(run_home, task_id) if task_id else None

    before = {
        "quality": doc.get("outcome", {}).get("quality"),
        "burden_items": doc.get("burden_items"),
        "metrics": doc.get("metrics"),
    }
    doc["outcome"] = {"criteria": criteria, "quality": quality}
    doc["burden_items"] = int(judged.get("burden_items") or 0)
    doc["judge_detail"] = judged.get("detail", {})
    metrics = dict(doc.get("metrics") or {})
    if tokens:
        metrics.update(tokens)
    if wall is not None:
        metrics["wall_clock_seconds"] = wall
    metrics["wall_clock_source"] = (
        "产品运行事件表（第一个事件到最后一个事件）"
        if wall is not None else metrics.get("wall_clock_source", ""))
    metrics["tokens_source"] = (
        "产品用量台账" if tokens else metrics.get("tokens_source", ""))
    doc["metrics"] = metrics
    doc.setdefault("stage_facts", {})["rejudge"] = {
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "why": ("判据读法修正：正文里说明「排除了哪几笔」不再被算成「多报了差异」；"
                "另外把上次因为台架缺陷没记上的用时与花费，按产品自己的记录补齐。"
                "**没有重新跑模型**——产物是原来那一份。"),
        "before": before,
        "after": {"quality": quality, "burden_items": doc["burden_items"],
                  "metrics": metrics},
    }
    run_path.write_bytes((json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return {"run_file": str(run_path), "before": before,
            "after": {"quality": quality, "burden_items": doc["burden_items"],
                      "metrics": metrics}}


def main() -> int:
    parser = argparse.ArgumentParser(description="E1 重新判定一次留档")
    parser.add_argument("--run", required=True, help="运行文件")
    parser.add_argument("--run-home", required=True, help="这一侧的运行目录")
    args = parser.parse_args()
    result = rejudge(Path(args.run), Path(args.run_home))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
