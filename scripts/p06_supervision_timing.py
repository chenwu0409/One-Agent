"""Human supervision timing harness for M2-P06 round 2 (the human runs this by hand).

Why this exists
---------------
The frozen threshold "human active supervision seconds must fall by at least 30%" needs
real human measurements. A coding agent may not write "0" for a human: a missing
measurement stays missing. This harness therefore only does three things:

1. shows the operator what the frozen case asks for and how to run it in the chosen
   version (baseline = the frozen pre-change copy, candidate = the current worktree),
2. measures the operator's own active segments with a stopwatch they drive,
3. appends the result to an append-only supervision file.

It never writes a formal evaluation record, never decides an outcome and never edits the
spend ledger except to book the tokens that the supervised run really cost.

Counting rule (matches the product's own accounting): "setup", "decision" and
"acceptance" segments are recorded but are NOT counted as active supervision; the others
(inspect, diagnose, orchestrate, rescue, repeat_context, edit_artifact) are counted.
Both sides of the comparison must be measured by a human, otherwise the supervision
threshold stays "unknown".

Usage
-----
    python scripts/p06_supervision_timing.py list
    python scripts/p06_supervision_timing.py session --phase baseline \
        --cases M2-CODE-01,M2-CODE-02 --observer "your name" --auto-run
    python scripts/p06_supervision_timing.py session --phase candidate \
        --cases M2-CODE-01 --observer "your name" --auto-run
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.stdout.reconfigure(encoding="utf-8")

import p06_ledger  # noqa: E402
import run_p06_paired  # noqa: E402

M2 = REPO / "docs/eval/one-agent-upgrade/M2"
CONFIG = M2 / "P06-CONFIG-R2.json"
OUTPUT = M2 / "P06-SUPERVISION-R2.json"
SCRATCH = Path(os.environ.get("P06_SUPERVISION_HOME",
                              Path(os.environ.get("TEMP", r"C:\Windows\Temp")))) / "p06-supervision"

PENDING = SCRATCH / "pending-session.json"

COUNTED_KINDS = ("inspect", "diagnose", "orchestrate", "rescue", "repeat_context", "edit_artifact")
ALL_KINDS = COUNTED_KINDS + ("setup", "decision", "acceptance")


def load_config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def encoding_hint() -> None:
    encoding = (sys.stdout.encoding or "").lower()
    if encoding not in ("utf-8", "utf8"):
        print("提示：当前终端编码不是 UTF-8，中文可能显示为乱码。"
              "可先执行 chcp 65001 再运行本脚本。")


def normal_cases(config: dict) -> list[dict]:
    return [case for case in config["cases"] if case["kind"] != "fault"]


def runbook(case: dict) -> list[str]:
    lines = [f"请求原话：{case['request']}", "产物必须满足："]
    lines.extend(f"  - {item}" for item in case["expected"])
    if case["kind"] == "code":
        lines.append("核对方式：打开工作目录里的页面与品牌文件，逐条核对上面的产物要求。")
    elif case["kind"] == "data":
        lines.append("核对方式：打开工作目录里的数据产物与汇总结果，逐条核对上面的产物要求。")
    else:
        lines.append("核对方式：打开工作目录里的报告产物，逐条核对上面的产物要求。")
    lines.append("监督期间若需要你推进、补救、重跑或直接改产物，请用对应类型记录计时段。")
    return lines


def print_case(case: dict, phase: str, workdir: Path | None) -> None:
    print("=" * 78)
    print(f"案例 {case['case_id']}（{case['kind']}）｜阶段 {phase}")
    for line in runbook(case):
        print("  " + line)
    if workdir is not None:
        print(f"  工作目录：{workdir}")
    print("=" * 78)


def prompt(text: str) -> str:
    try:
        return input(text).strip()
    except EOFError:
        return "q"


def capture_segments(t0: float) -> list[dict]:
    segments: list[dict] = []
    while True:
        answer = prompt("  [计时] 按 Enter 开始一段计时（输入 q 结束本例）：")
        if answer.lower() == "q":
            return segments
        start = time.time() - t0
        kind = prompt(f"  本段类型 [{'/'.join(ALL_KINDS)}]，直接回车=inspect：") or "inspect"
        if kind not in ALL_KINDS:
            print(f"  未知类型 {kind}，按 inspect 记录。")
            kind = "inspect"
        prompt("  按 Enter 结束本段计时：")
        end = time.time() - t0
        segments.append({"kind": kind, "start_seconds": round(start, 3),
                         "end_seconds": round(end, 3),
                         "counted_as_active_supervision": kind in COUNTED_KINDS})
        print(f"  已记录：{kind} {start:.1f}s → {end:.1f}s")
    return segments


def run_product(case_id: str, phase: str, baseline_root: Path | None) -> tuple[Path, dict]:
    """Run the frozen case in the chosen version and return the run record path."""
    run_home = SCRATCH / f"{case_id}-{phase}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    run_home.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    if phase == "baseline":
        env["PYTHONPATH"] = str(baseline_root / "src")
    else:
        env.pop("PYTHONPATH", None)
    command = [sys.executable, str(REPO / "scripts/evaluate_p06_paired.py"),
               "--case", case_id, "--phase", phase, "--run-home", str(run_home),
               "--batch-used", "0", "--batch-cap", "874769", "--carried", "225231",
               "--ceiling", "1100000", "--config", str(CONFIG)]
    process = subprocess.Popen(command, env=env, cwd=str(REPO), stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                               errors="replace")
    for line in process.stdout:
        print("  | " + line.rstrip())
    process.wait()
    record_path = run_home / "records" / f"{case_id}-{phase}.json"
    record = json.loads(record_path.read_text(encoding="utf-8")) if record_path.exists() else {}
    return record_path, record


def append_session(entry: dict) -> None:
    payload = {"schema_version": 1, "artifact": "M2-P06-SUPERVISION-R2",
               "purpose": "真人主动监督计时的只追加记录（Agent 不得代记；缺失即未知）",
               "sessions": []}
    if OUTPUT.exists():
        payload = json.loads(OUTPUT.read_text(encoding="utf-8"))
    payload["sessions"].append(entry)
    tmp = OUTPUT.with_suffix(".pending.json")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    tmp.replace(OUTPUT)


def session(args) -> int:
    config = load_config()
    wanted = [item.strip() for item in args.cases.split(",") if item.strip()]
    cases = [case for case in normal_cases(config) if not wanted or case["case_id"] in wanted]
    if not cases:
        print("没有匹配的正常案例（六个正常案例："
              + ", ".join(c["case_id"] for c in normal_cases(config)) + "）")
        return 2

    baseline_root = None
    if args.phase == "baseline":
        SCRATCH.mkdir(parents=True, exist_ok=True)
        baseline_root = run_p06_paired.prepare_baseline(SCRATCH / "baseline-product")

    for case in cases:
        print_case(case, args.phase, None)
        prompt("  准备好了就按 Enter 开始本例（案例计时从这一刻开始）：")
        t0 = time.time()
        started_at = datetime.now(timezone.utc).isoformat()
        record_path = None
        record = {}
        if args.auto_run:
            print("  [产品] 开始本版本的自动运行，请同时监督；需要你动作时按下面的计时段记录。")
            record_path, record = run_product(case["case_id"], args.phase, baseline_root)
            print(f"  [产品] 运行结束，状态 {record.get('status')}；产物与证据：{record_path}")
        else:
            print("  [手工模式] 请按上面的请求与核对要求，直接操作该版本的产品；"
                  "操作期间用计时段记录你的主动监督时间。")
        if getattr(args, "defer_segments", False):
            # 授权执行者模式：监督者自己在核对产物期间记录计时段，因此先把会话挂起，
            # 由 note / finalize 两个子命令补齐分段与结论，脚本不替监督者填数。
            PENDING.parent.mkdir(parents=True, exist_ok=True)
            PENDING.write_text(json.dumps({
                "case_id": case["case_id"], "phase": args.phase, "observer": args.observer,
                "started_at": started_at, "session_start": t0,
                "product_run_record": str(record_path) if record_path else None,
                "product_run_status": record.get("status"),
                "new_tokens": int(record.get("new_tokens") or 0),
                "notes": args.notes, "markers": [],
            }, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
            print("  [授权执行者模式] 会话已挂起。核对产物期间用以下命令记录计时段：")
            print("    python scripts/p06_supervision_timing.py note --kind inspect --state start")
            print("    python scripts/p06_supervision_timing.py note --kind inspect --state end")
            print("    python scripts/p06_supervision_timing.py finalize")
            continue
        segments = capture_segments(t0)
        session_seconds = round(time.time() - t0, 3)
        counted = [item for item in segments if item["counted_as_active_supervision"]]
        active_seconds = round(sum(item["end_seconds"] - item["start_seconds"] for item in counted), 3)
        tokens = int(record.get("new_tokens") or 0)
        entry = {
            "case_id": case["case_id"], "phase": args.phase, "observer": args.observer,
            "started_at": started_at, "session_seconds": session_seconds,
            "active_supervision_seconds": active_seconds,
            "segments": segments,
            "human_timing_complete": True,
            "timing_observer": "human",
            "auto_run": bool(args.auto_run),
            "product_run_record": str(record_path) if record_path else None,
            "product_run_status": record.get("status"),
            "new_tokens": tokens,
            "notes": args.notes,
        }
        append_session(entry)
        print(f"  本例：会话 {session_seconds}s，主动监督 {active_seconds}s，"
              f"真实花费 {tokens} token。已写入 {OUTPUT.name}")
        if tokens:
            ledger = p06_ledger.load()
            p06_ledger.append(ledger, case_id=case["case_id"], phase=args.phase, tokens=tokens,
                              kind="supervision", record=str(record_path or ""),
                              note=f"真人监督计时会话 status={record.get('status')}")
            p06_ledger.save(ledger)
    print("全部案例完成。结果文件：", OUTPUT)
    return 0


def note_marker(args) -> int:
    """Record one supervision segment boundary for the suspended session.

    The timestamp is the moment the supervisor actually declares the segment, so the
    measured interval is the real work interval and nothing is filled in afterwards.
    """
    if not PENDING.exists():
        print("没有挂起的会话：请先运行 session --defer-segments。")
        return 2
    pending = json.loads(PENDING.read_text(encoding="utf-8"))
    pending.setdefault("markers", []).append({
        "at": time.time(), "kind": args.kind, "state": args.state, "note": args.note,
    })
    PENDING.write_text(json.dumps(pending, ensure_ascii=False, indent=2),
                       encoding="utf-8", newline="\n")
    print("  已记录：%s %s @ %.3f" % (args.kind, args.state, pending["markers"][-1]["at"]))
    return 0


def finalize_pending() -> int:
    """Close the suspended session: turn the recorded markers into the session entry."""
    if not PENDING.exists():
        print("没有挂起的会话。")
        return 2
    pending = json.loads(PENDING.read_text(encoding="utf-8"))
    markers = pending.get("markers", [])
    segments = []
    open_marker = None
    for marker in markers:
        if marker["state"] == "start":
            open_marker = marker
        elif marker["state"] == "end" and open_marker is not None:
            segments.append({
                "kind": open_marker["kind"],
                "start_seconds": round(open_marker["at"] - pending["session_start"], 3),
                "end_seconds": round(marker["at"] - pending["session_start"], 3),
                "counted_as_active_supervision": open_marker["kind"] in COUNTED_KINDS,
            })
            open_marker = None
    last_at = max([marker["at"] for marker in markers], default=pending["session_start"])
    session_seconds = round(last_at - pending["session_start"], 3)
    counted = [item for item in segments if item["counted_as_active_supervision"]]
    active_seconds = round(sum(item["end_seconds"] - item["start_seconds"] for item in counted), 3)
    tokens = int(pending.get("new_tokens") or 0)
    entry = {
        "case_id": pending["case_id"], "phase": pending["phase"],
        "observer": pending["observer"],
        "timing_observer": "coding_agent",
        "human_timing_complete": False,
        "observer_note": ("所有者 2026-12-08 授权的执行 Agent 代为监督并计时；"
                          "不是自然人观察，不得解读为人的注意力成本下降。"),
        "started_at": pending["started_at"],
        "session_seconds": session_seconds,
        "active_supervision_seconds": active_seconds,
        "segments": segments,
        "auto_run": True,
        "product_run_record": pending.get("product_run_record"),
        "product_run_status": pending.get("product_run_status"),
        "new_tokens": tokens,
        "notes": pending.get("notes", ""),
    }
    append_session(entry)
    if tokens:
        ledger = p06_ledger.load()
        p06_ledger.append(ledger, case_id=entry["case_id"], phase=entry["phase"], tokens=tokens,
                          kind="supervision", record=str(entry["product_run_record"] or ""),
                          note=f"授权执行者监督会话 status={entry['product_run_status']}")
        p06_ledger.save(ledger)
    PENDING.unlink()
    print("  本例：会话 %.1fs，主动监督 %.1fs（%d 段），真实花费 %d token。已写入 %s"
          % (session_seconds, active_seconds, len(segments), tokens, OUTPUT.name))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    run = sub.add_parser("session")
    run.add_argument("--phase", required=True, choices=["baseline", "candidate"])
    run.add_argument("--cases", default="")
    run.add_argument("--observer", required=True)
    run.add_argument("--auto-run", action="store_true",
                     help="由产品自动运行本例，人在旁边监督（不自动运行时为纯手工模式）")
    run.add_argument("--defer-segments", action="store_true",
                     help="授权执行者模式：运行后挂起会话，由 note/finalize 补齐计时段")
    run.add_argument("--notes", default="")
    note = sub.add_parser("note")
    note.add_argument("--kind", required=True, choices=list(ALL_KINDS))
    note.add_argument("--state", required=True, choices=["start", "end"])
    note.add_argument("--note", default="")
    sub.add_parser("finalize")
    args = parser.parse_args()
    if args.command == "note":
        return note_marker(args)
    if args.command == "finalize":
        return finalize_pending()
    if args.command == "list":
        encoding_hint()
        for case in normal_cases(load_config()):
            print(f"{case['case_id']}（{case['kind']}）")
            for line in runbook(case):
                print("   " + line)
            print()
        return 0
    return session(args)


if __name__ == "__main__":
    raise SystemExit(main())
