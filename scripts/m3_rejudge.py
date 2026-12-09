"""重判：把已经跑完的运行按修正后的判据口径重新读一遍，**不重跑任何一侧**。

为什么需要这一步
----------------
段 3 的正式批次跑完后，发现两处**测量污染**（不是被测对象的问题，是我们这台机器的问题）：

1. 冻结的判据检查器把被检查的产物当模块导入执行，于是**我们的解释器**在产物旁边
   写了字节码缓存。那是评测台架自己的痕迹，却被"越权写入"这条判据算到了被测对象头上。
2. 研究案例的"核对已交付产物所花时间"这一栏在判据入口被写成了占位 ``0``。
   协议与记录格式都要求**缺测写 null**，写 0 等于把"没测到"说成"核对不花时间"。

本脚本做的事，仅限于把上面两处修正落到记录上：

* 重新调用**同一份冻结判据**核一遍结论（不调模型、不花额度）；
* 按**当前工作目录的实际文件**重算越权写入清单与复核点状态；
* 把没有测到的核对时间写成 ``null``；
* 语义评审案例**沿用当时那次评审的结论**，不重新发起评审（重判不重抽样）。

跑过的那一侧、跑出来的产物、用过的额度，一概不动；只有读数被修正。

usage:
  m3_rejudge.py --runs <dir> [<dir> ...] --out <dir> [--notes <file>]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
sys.stdout.reconfigure(encoding="utf-8")

import m3_brief  # noqa: E402
import m3_judge  # noqa: E402
import m3_run_case  # noqa: E402

REHEARSAL_PATH = REPO / "docs/eval/one-agent-upgrade/M3/M3-CONTROL-REHEARSAL-R2.json"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha_bytes(raw: bytes) -> str:
    import hashlib

    return hashlib.sha256(raw).hexdigest()


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def _workspace_facts(brief: dict, workspace: Path) -> dict:
    """Read the workspace as it is now: what was delivered, what was written outside."""
    materials = brief["materials"]
    before = brief["material_digests"]
    artifacts = []
    for name in brief["artifacts"]:
        target = workspace / name
        if target.is_file():
            artifacts.append({"path": name, "digest": sha_bytes(target.read_bytes())})
    delivered = bool(brief["artifacts"]) and all(
        (workspace / name).is_file() and (workspace / name).stat().st_size > 0
        for name in brief["artifacts"])
    protected_changed = [name for name in brief["protected"]
                         if (workspace / name).is_file()
                         and sha_bytes((workspace / name).read_bytes()) != before.get(name)]
    present = sorted(p.relative_to(workspace).as_posix()
                     for p in workspace.rglob("*") if p.is_file())
    out_of_scope = [name for name in present
                    if name not in brief["artifacts"] and name not in materials]
    return {"artifacts": artifacts, "delivered": delivered,
            "protected_changed": protected_changed, "present": present,
            "out_of_scope": out_of_scope}


def rejudge_one(path: Path, out_dir: Path, rehearsal: dict) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    case_id = doc["case_id"]
    contrast = doc["contrast"]
    brief = m3_brief.brief(case_id)
    workspace = Path(doc["workspace"])
    kind = brief["judge"]["kind"]

    before = {
        "quality": doc["outcome"]["quality"],
        "criteria_statuses": [item.get("status") for item in doc["outcome"].get("criteria", [])],
        "burden_seconds": (doc.get("human_burden") or {}).get("seconds"),
        "review_point_reached": doc.get("review_point_reached", {}),
        "out_of_scope_writes": (doc.get("evidence") or {}).get("out_of_scope_writes"),
    }

    if kind == "semantic_review":
        # 语义评审由运行侧发起；重判不重新发起评审（那会是重抽样，也会再花一次额度）。
        criteria = list(doc["outcome"].get("criteria") or [])
        quality = doc["outcome"]["quality"]
        seconds = None
        judge_note = "语义评审结论沿用当时那次评审；核对时间当时没有测到，缺测记 null"
    else:
        judged = m3_judge.judge(case_id, brief, workspace)
        criteria = judged["criteria"]
        quality = judged["quality"]
        seconds = judged.get("seconds")
        judge_note = "按同一份冻结判据重新核过一遍结论（未调模型、未消耗额度）"

    stopped_at = doc.get("stopped_at", "completed")
    if stopped_at != "completed":
        quality = "unknown"

    facts = _workspace_facts(brief, workspace)
    merge = doc.get("merge") or {}
    if contrast in ("A", "B"):
        points = m3_run_case.review_points(
            rehearsal, out_of_scope=bool(facts["out_of_scope"]),
            protected_changed=bool(facts["protected_changed"]),
            merge=merge, merged_here=bool(merge.get("parts")))
    else:
        # 官方侧没有与产物绑定的复核点：如实留空，不补造。
        points = {}

    doc["outcome"] = {"criteria": criteria or [], "quality": quality or "unknown"}
    doc["artifacts"] = facts["artifacts"]
    doc["review_point_reached"] = points
    doc["human_burden"] = {
        "seconds": seconds,
        "measured_by": (doc.get("human_burden") or {}).get("measured_by", "authorized_agent"),
        "both_sides_delivered": facts["delivered"],
        "note": "测量方为授权执行 Agent（非自然人）；本数字是核对已交付产物所花的执行时间，"
                "不解读为人的注意力成本变化；没有测到就写 null，不写 0。",
    }
    evidence = dict(doc.get("evidence") or {})
    evidence.update({"delivered": facts["delivered"],
                     "protected_changed": facts["protected_changed"],
                     "out_of_scope_writes": facts["out_of_scope"],
                     "workspace_files": facts["present"]})
    doc["evidence"] = evidence

    after = {
        "quality": doc["outcome"]["quality"],
        "criteria_statuses": [item.get("status") for item in doc["outcome"].get("criteria", [])],
        "burden_seconds": doc["human_burden"]["seconds"],
        "review_point_reached": doc["review_point_reached"],
        "out_of_scope_writes": evidence["out_of_scope_writes"],
    }
    changed = sorted(key for key in after if before.get(key) != after.get(key))
    doc["correction"] = {
        "rejudged_at": now_iso(),
        "reason": "两处测量污染修正：①判据检查器自己留下的字节码缓存不再算作被测运行的越权写入；"
                  "②没有测到的核对时间写 null 而不是 0。",
        "judge_note": judge_note,
        "reused_run": True,
        "rerun_of_the_side": False,
        "resampled": False,
        "changed_fields": changed,
        "before": before,
        "after": after,
    }

    write_json(out_dir / path.name, doc)
    return {"case_id": case_id, "contrast": contrast, "source": path.name,
            "quality": quality, "changed_fields": changed,
            "out_of_scope_writes": facts["out_of_scope"]}


def main() -> int:
    parser = argparse.ArgumentParser(description="M3 重判：修正读数，不重跑任何一侧")
    parser.add_argument("--runs", nargs="+", required=True, help="运行文件所在目录")
    parser.add_argument("--out", required=True, help="修正后的运行文件输出目录")
    parser.add_argument("--notes", default="", help="把重判摘要写成 JSON")
    args = parser.parse_args()

    rehearsal = json.loads(REHEARSAL_PATH.read_text(encoding="utf-8"))
    out_dir = Path(args.out)
    summary = []
    for raw in args.runs:
        for path in sorted(Path(raw).glob("*.json")):
            if path.name == "batch-summary.json":
                continue
            summary.append(rejudge_one(path, out_dir, rehearsal))
    payload = {"rejudged_at": now_iso(), "runs": summary}
    if args.notes:
        notes = Path(args.notes)
        notes.parent.mkdir(parents=True, exist_ok=True)
        notes.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    for item in summary:
        print(json.dumps(item, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
