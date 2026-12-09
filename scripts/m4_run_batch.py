"""M4 正式批次：把冻结的运行计划一次跑完，逐条留档。

这个脚本只做四件事：

1. 按冻结案例集里的 ``run_plan.planned_runs`` 逐条运行
   （每个（案例 × 侧）一个**独立的运行目录**——两侧的知识层与任务库物理隔离）；
2. 每跑完一条就落一份运行文件（只追加，不覆盖）；
3. 同一（案例 × 阶段）的两侧都跑完后，把"两侧是否都交付"这一事实补进两份运行文件
   （人工负担只比较两侧都交付的样本——这个事实要在两侧都跑完后才知道）；
4. 把每一次真实模型调用的花费逐条追加进额度台账（``M4-LEDGER.json``）。

纪律（来自冻结评测协议）：

- **案例、材料、判据、阈值一个都不改**：案例集直接读 ``M4-CASES.json``。
- **失败不重跑**：某条跑挂了或读出未知，就如实记成未知，不反复抽样求过。
- **发布与撤回都要人批准**：场景铺设里的发布与撤回用同一份人批准留档
  （批准人／批准时间／依据由人给出，脚本不自行批准）。

**用哪个服务商账号**（``--account-env``）：

批次里的每一条运行都由同一个服务商账号付账。选哪个账号不改变被测行为——
地址、模型、输出上限、温度、思考开关都是钉死的——但它**必须显式声明**，
因为它决定"这次评测的花费记在哪个账上"，也决定批次能不能跑完。

默认是 ``MINIMAX_API_KEY``（``.env`` 里的默认账号）。当默认账号的服务商额度
用尽时（服务商回 HTTP 429），改用 ``--account-env MINIMAX_API_KEY_GO``
换另一个账号继续跑；凭据只从环境变量取，**不落盘、不入库**，
每条运行记录里只留**变量名**（``account_env``），不留密钥本身。

usage:
  m4_run_batch.py --run-home <dir> --out <dir> [--approver <name>] [--approval-basis <text>]
                   [--account-env MINIMAX_API_KEY_GO]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
sys.stdout.reconfigure(encoding="utf-8")

from m4_run_case import preflight  # noqa: E402

CASE_SET_PATH = REPO / "docs/eval/one-agent-upgrade/M4/M4-CASES.json"
LEDGER_PATH = REPO / "docs/eval/one-agent-upgrade/M4/M4-LEDGER.json"
PYTHON = REPO / ".venv/Scripts/python.exe"
if not PYTHON.exists():  # pragma: no cover - 本机用仓库自己的虚拟环境
    PYTHON = Path(sys.executable)


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def planned_runs() -> list[dict]:
    payload = json.loads(CASE_SET_PATH.read_text(encoding="utf-8"))
    return list(payload["run_plan"]["planned_runs"])


def delivered(run_file: Path) -> bool:
    doc = json.loads(run_file.read_text(encoding="utf-8"))
    return bool(doc.get("stage_facts", {}).get("delivered"))


def fill_peer_delivery(out_dir: Path, case_id: str, stage: str) -> None:
    """两侧都跑完后，把"两侧是否都交付"补进两份运行文件。"""
    files = {arm: out_dir / f"{case_id}-{arm}-{stage}.json" for arm in ("reuse", "control")}
    if not all(path.is_file() for path in files.values()):
        return
    both = all(delivered(path) for path in files.values())
    for path in files.values():
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["human_burden"]["both_sides_delivered"] = both
        write_json(path, doc)


def append_ledger(entry: dict, ledger_path: Path = LEDGER_PATH) -> dict:
    """把一次真实调用的花费逐条追加进台账（只追加，不改写既有条目）。"""
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    entries = list(ledger.get("entries") or [])
    spent = sum(int(item.get("tokens") or 0) for item in entries)
    seq = len(entries) + 1
    record = {
        "seq": seq,
        "at": entry["at"],
        "case_id": entry["case_id"],
        "arm": entry.get("arm", ""),
        "phase": entry["phase"],
        "tokens": int(entry["tokens"]),
        "kind": entry["kind"],
        "record": entry.get("record", ""),
        "note": entry.get("note", ""),
        "cost_cny": entry.get("cost_cny"),
        "spent_total_after": spent + int(entry["tokens"]),
        # 余量 = 起点可用 − 本条累计。起点可用由"当前可用 + 已记支出"还原，
        # 避免把已扣过的部分再扣一次（否则余量会越记越小）。
        "remaining_after": int(ledger["available_tokens"]) - int(entry["tokens"]),
    }
    entries.append(record)
    ledger["entries"] = entries
    ledger["available_tokens"] = int(ledger["available_tokens"]) - int(entry["tokens"])
    ledger["revision"] = "0.5"
    ledger["revision_note"] = (
        "0.5（2026-12-09，M4 正式批次读数入账）：entries 逐条追加正式批次的真实花费；"
        "可用额度按逐条累加扣减；条目增记对比侧（arm），同一案例的两侧不再混作一条。"
        "0.4 为第一次批次尝试被取代后的标注；0.3 为正式批次首次追加；0.2 为所有者裁决后的候选版。")
    write_json(ledger_path, ledger)
    return record


def run_batch(run_home: Path, out_dir: Path, *, approver: str, basis: str,
              approval_at: str = "", account_env: str = "MINIMAX_API_KEY") -> dict:
    summary: list[dict] = []

    # 开跑前先探一次服务商。额度用尽的账号当场就报出来——
    # 否则后面每一条都会停在规划，留下一批"未知"读数，
    # 看起来像被测对象没做对，其实只是请求没发出去。
    probe = preflight(account_env)
    write_json(out_dir / "batch" / "preflight.json", probe)
    print(json.dumps({"preflight": probe}, ensure_ascii=False), flush=True)
    if not probe["ok"]:
        raise SystemExit(f"服务商账号 {account_env} 不可用，批次不启动：{probe.get('error','')}")

    for planned in planned_runs():
        case_id = planned["case_id"]
        arm = planned["arm"]
        stage = planned["stage"]
        started = time.monotonic()
        entry = {"case_id": case_id, "arm": arm, "stage": stage, "ran_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                 "account_env": account_env}
        command = [str(PYTHON), str(REPO / "scripts/m4_run_case.py"),
                   "--case", case_id, "--arm", arm, "--stage", stage,
                   "--run-home", str(run_home / f"{case_id}-{arm}"),
                   "--out", str(out_dir),
                   "--approver", approver, "--approval-basis", basis,
                   "--account-env", account_env]
        if approval_at:
            command += ["--approval-at", approval_at]
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(command, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", env=env)
        entry["exit_code"] = completed.returncode
        run_file = out_dir / f"{case_id}-{arm}-{stage}.json"
        doc = None
        if run_file.is_file():
            doc = json.loads(run_file.read_text(encoding="utf-8"))
            entry["stopped_at"] = doc["stopped_at"]
            entry["quality"] = doc["outcome"]["quality"]
            entry["total_tokens"] = doc["metrics"]["total_tokens"]
            entry["run_file"] = str(run_file)
        else:
            entry["error"] = (completed.stderr or completed.stdout or "").strip()[-800:]
        if completed.returncode != 0 and "error" not in entry:
            entry["error"] = (completed.stderr or completed.stdout or "").strip()[-800:]
        entry["elapsed_seconds"] = round(time.monotonic() - started, 3)
        summary.append(entry)
        write_json(out_dir / "batch" / "batch-summary.json", {"cases": summary})
        print(json.dumps(entry, ensure_ascii=False), flush=True)

        # 同一（案例 × 阶段）的两侧都跑完后补"两侧是否都交付"。
        peer = out_dir / f"{case_id}-{'control' if arm == 'reuse' else 'reuse'}-{stage}.json"
        if peer.is_file():
            fill_peer_delivery(out_dir, case_id, stage)

        tokens = entry.get("total_tokens")
        if isinstance(tokens, int):
            append_ledger({"at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                           "case_id": case_id, "phase": stage, "tokens": tokens,
                           "kind": "formal_run", "record": str(run_file),
                           "note": f"M4 正式批次：{case_id} {arm} {stage}"
                                   f"（含规划与执行的真实模型调用；服务商账号变量 "
                                   f"{account_env}）"})

        # 服务商额度用尽：这条不是"被测对象没做对"，是请求没发出去。
        # 当场停下整个批次，别再往下跑出一批假的"未知"读数。
        problem = str((doc or {}).get("stage_facts", {}).get("problem", ""))
        if "rate_limited" in problem or "429" in problem:
            entry["aborted_batch"] = True
            summary[-1] = entry
            write_json(out_dir / "batch" / "batch-summary.json", {"cases": summary})
            raise SystemExit(
                f"服务商账号 {account_env} 在 {case_id} {arm} {stage} 用尽额度"
                f"（{problem[:200]}）：批次在此停下，已完成的运行已留档。"
                f"换一个还有额度的账号重跑，或等额度恢复。")
    return {"cases": summary}


def main() -> int:
    parser = argparse.ArgumentParser(description="M4 正式批次：按冻结计划一次跑完")
    parser.add_argument("--run-home", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--approver", required=True, help="人批准留档：批准人")
    parser.add_argument("--approval-basis", required=True, help="人批准留档：依据")
    parser.add_argument("--approval-at", default="", help="人批准留档：批准时间（ISO8601）")
    parser.add_argument("--account-env", default="MINIMAX_API_KEY",
                        help="服务商账号的环境变量名（凭据只从环境变量取，不落盘）")
    args = parser.parse_args()

    run_batch(Path(args.run_home), Path(args.out), approver=args.approver,
              basis=args.approval_basis, approval_at=args.approval_at,
              account_env=args.account_env)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
