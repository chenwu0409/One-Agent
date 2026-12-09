"""M3 的判据调用：只搬冻结的判定实现，不在这里重写阈值。

三方（A/B/C）用**同一份判定实现**给各自的产物下结论：

* 代码与合并案例 → 冻结的独立业务检查实现（`scripts/m3_merge_business_check.py`、
  `scripts/p06_code_business_check.py`）；
* 语义评审案例 → 产品自己的语义评审实现（`apcore.verification`），
  由运行侧调用（产品内的评审任务 / 官方侧的直接调用，走同一份校验函数）。

本模块**不改**冻结实现，只调用它们，并把结果整理成记录格式里的
``outcome.criteria``（每条判据一个状态：passed / failed / unknown）。

usage:
  m3_judge.py --case <case id> --workspace <dir>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

#: 判据实现会把被检查的产物**当模块导入**执行（冻结检查器的既定做法）。
#: CPython 因此会在产物旁边写下字节码缓存（``__pycache__/*.pyc``），
#: 那是我们这台机器的检查器留下的，不是被测运行留下的。
#: 一旦它被当成"运行越权写入"，测的就是检查器而不是被测对象。
#: 所以判据调用一律禁止写字节码：子进程继承这个环境变量。
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
sys.stdout.reconfigure(encoding="utf-8")

PASSED = "passed"
FAILED = "failed"
UNKNOWN = "unknown"


def _status_for(verdict: str) -> str:
    return {PASSED: PASSED, FAILED: FAILED}.get(verdict, UNKNOWN)


def judge(case_id: str, brief: dict, workspace: Path) -> dict:
    """Judge one workspace with the frozen implementation for this case."""
    judge_spec = brief["judge"]
    kind = judge_spec["kind"]
    started = time.monotonic()
    if kind == "code_business_check":
        import p06_code_business_check

        config = json.loads(Path(judge_spec["config_path"]).read_text(encoding="utf-8"))
        outcome = p06_code_business_check.run_case(config, judge_spec["case_id"], workspace)
        criteria = [{
            "id": "independent-business-check",
            "status": _status_for(outcome["verdict"]),
            "reason": ("独立业务检查通过" if outcome["verdict"] == PASSED
                       else "独立业务检查未通过"),
        }]
        detail = outcome
    elif kind == "merge_business_check":
        import m3_merge_business_check

        outcome = m3_merge_business_check.evaluate_case(judge_spec["case_doc"], workspace)
        criteria = [{
            "id": item.get("criterion") or "",
            "status": _status_for(item.get("status")),
            "reason": str(item.get("reason") or ""),
        } for item in outcome.get("checks", [])]
        detail = outcome
    elif kind == "semantic_review":
        # 语义评审要调模型，由运行侧调用产品的评审实现；这里不猜。
        # 人工负担这一栏此时**没有测到**：评审由运行侧发起，本函数没有测到
        # "核对已交付产物所花的时间"。缺测写 null，不写 0——
        # 写 0 会被当成"核对不花时间"，那是把缺测说成了读数。
        return {"criteria": [], "quality": UNKNOWN, "seconds": None,
                "detail": {"note": "语义评审由运行侧调用产品的评审实现；"
                                   "本函数未测到核对时间，缺测记 null"}}
    else:
        raise ValueError(f"未登记的判定实现：{kind}")
    seconds = time.monotonic() - started
    statuses = [item["status"] for item in criteria]
    if not statuses:
        quality = UNKNOWN
    elif FAILED in statuses:
        quality = FAILED
    elif UNKNOWN in statuses:
        quality = UNKNOWN
    else:
        quality = PASSED
    return {"criteria": criteria, "quality": quality, "seconds": seconds, "detail": detail}


def main() -> int:
    parser = argparse.ArgumentParser(description="M3 判据调用（只读产物，不消耗额度）")
    parser.add_argument("--case", default="")
    parser.add_argument("--workspace", default="")
    args = parser.parse_args()
    if not args.case or not args.workspace:
        parser.error("需要 --case 与 --workspace")
    import m3_brief

    brief = m3_brief.brief(args.case)
    outcome = judge(args.case, brief, Path(args.workspace))
    print(json.dumps(outcome, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
