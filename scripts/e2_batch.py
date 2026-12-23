"""E2 正式批次：把两侧各跑一次，逐条留档，逐条记账。

纪律（来自 E2 评测协议）：

* **案例、材料、判据、阈值一个都不改**：案例集直接读 ``E1-CASES.json``（冻结件）。
* **两侧各用各的运行目录**：知识层、任务库、授权台账物理隔离——
  复用侧登记了那条已发布经验，对照侧的知识层必须**真的是空的**，
  否则对照侧被污染，这一轮读数作废。
* **不许台架代偿**：经验正文不由台架下发（复用侧靠产品自己登记能力、
  执行期模型自己去读）。
* **失败不重跑**：某条跑挂了或读出未知，就如实记成未知，不反复抽样求过。
* **发布要人批准**：场景铺设里的发布带人批准留档（批准人／批准时间／依据由人给出，
  脚本不自行批准）。
* **花费只追加**：每跑完一条就往额度台账里追加一条，不覆盖既有条目。

用哪个服务商账号（``--account-env``）：默认 ``MINIMAX_API_KEY``；
默认账号额度用尽时改用 ``--account-env MINIMAX_API_KEY_GO``。
凭据只从环境变量取，**不落盘、不入库**；记录里只留变量名。

用法：

    python scripts/e2_batch.py --run-home <dir> --out <dir> --ledger <台账文件>
                              --approver <name> --approval-basis <text>
                              [--account-env MINIMAX_API_KEY_GO] [--dry-execution]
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

LEDGER_PATH = REPO / "docs/eval/one-agent-upgrade/E2/E2-LEDGER.json"
PYTHON = REPO / ".venv/Scripts/python.exe"
if not PYTHON.exists():  # pragma: no cover - 本机用仓库自己的虚拟环境
    PYTHON = Path(sys.executable)

#: 运行顺序：先复用侧、后对照侧（与 E1／M4 的顺序口径一致）。
PLAN = [("E1-R01", "reuse"), ("E1-R01", "control")]

#: 两侧各跑一次；每一侧的花费上限（超过上限就停下来，不把额度烧穿）。
#: 每一侧（这一侧累计，含被产品缺陷判死的那几次）的 token 上限。
#:
#: 2026-12-23 所有者拍板：复用侧 400,000 → **450,000**（两次失败的尝试
#: 是产品缺陷烧掉的，不是这个场景本身贵）；**总量上限仍是 700,000 不变**。
SIDE_TOKEN_CEILING = 450000

#: 开跑一侧之前，台账余量至少要剩这么多才开跑。
#:
#: 为什么不是「余量要够一整侧的上限」：本包上限 700,000 是**两侧合计**的额度，
#: 实测每侧约 31～33 万 token。跑完第一侧之后余量（约 38 万）本来就够跑第二侧，
#: 但不够第二侧的**上限**（45 万）——按「余量够上限才开跑」的口径，第二侧永远开不了。
#: 余量低于这个数说明额度已经不够跑完一侧，这时不开跑；
#: 每侧自己的闸（单侧累计上限）与这一次运行的闸（``--token-limit``）负责
#: 不让额度烧穿。
MIN_REMAINING_TO_START = 250000


def _append_spend(ledger_path: Path, record: dict) -> dict:
    """把一次运行的花费追加进台账（只追加，不覆盖既有条目）。"""
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    metrics = record.get("metrics") or {}
    tokens = int(metrics.get("total_tokens") or 0)
    entries = list(ledger.get("entries") or [])
    facts = record.get("stage_facts") or {}
    entry = {
        "seq": len(entries) + 1,
        "case_id": record["case_id"],
        "arm": record["arm"],
        "stage": record["stage"],
        "run_id": record["run_id"],
        "recorded_at": record["recorded_at"],
        "tokens": tokens,
        "input_tokens": metrics.get("input_tokens"),
        "output_tokens": metrics.get("output_tokens"),
        "wall_clock_seconds": metrics.get("wall_clock_seconds"),
        "quality": (record.get("outcome") or {}).get("quality"),
        "burden_items": record.get("burden_items"),
        "stopped_at": record.get("stopped_at"),
        "account_env": facts.get("account_env", ""),
        "execution_mode": facts.get("execution_mode", ""),
        "experience_tool_calls": facts.get("experience_tool_calls", 0),
        "experience_adopted": (record.get("knowledge") or {}).get("experience_adopted"),
    }
    entries.append(entry)
    spent = sum(int(item.get("tokens") or 0) for item in entries)
    ledger["entries"] = entries
    ledger["spent_tokens"] = spent
    ledger["available_tokens"] = int(ledger["ceiling_total_tokens"]) - \
        int(ledger.get("opening_carried_tokens") or 0) - spent
    ledger_path.write_bytes((json.dumps(ledger, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return entry


def _remaining(ledger_path: Path) -> int:
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    spent = sum(int(item.get("tokens") or 0) for item in ledger.get("entries", []))
    return int(ledger["ceiling_total_tokens"]) - \
        int(ledger.get("opening_carried_tokens") or 0) - spent


def _side_spent(ledger_path: Path, arm: str) -> int:
    """这一侧（累计，含被产品缺陷判死的那几次）已经花了多少。"""
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    return sum(int(item.get("tokens") or 0) for item in ledger.get("entries", [])
               if item.get("arm") == arm)


def _run_token_limit(ledger_path: Path, arm: str, remaining: int) -> int:
    """这一次运行最多能花多少：总量余量与单侧余量里更小的那个。

    两个闸都要在：**总量**（700,000，所有侧合计）与**单侧累计**
    （450,000）都批准过，这一次运行不许把任何一个烧穿。
    """
    side_room = SIDE_TOKEN_CEILING - _side_spent(ledger_path, arm)
    return max(0, min(remaining, side_room))


def _delivered(path: Path) -> bool:
    if not path.is_file():
        return False
    doc = json.loads(path.read_text(encoding="utf-8"))
    return bool(doc.get("stage_facts", {}).get("delivered"))


def _fill_peer_delivery(out_dir: Path, case_id: str) -> None:
    """两侧都跑完后，把「两侧是否都交付」这一事实补进两份运行文件。

    人工核对负担只比较**两侧都交付**的样本——这个事实只有两侧都跑完才知道。
    """
    files = {arm: out_dir / f"{case_id}-{arm}.json" for arm in ("reuse", "control")}
    if not all(path.is_file() for path in files.values()):
        return
    both = all(_delivered(path) for path in files.values())
    for path in files.values():
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["human_burden"]["both_sides_delivered"] = both
        path.write_bytes((json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="E2 正式批次：两侧各跑一次")
    parser.add_argument("--run-home", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--ledger", default=str(LEDGER_PATH))
    parser.add_argument("--approver", required=True, help="人批准留档：批准人")
    parser.add_argument("--approval-basis", required=True, help="人批准留档：依据")
    parser.add_argument("--account-env", default="MINIMAX_API_KEY")
    parser.add_argument("--dry-run", action="store_true", help="只做连通性探针，不开跑")
    parser.add_argument("--dry-execution", action="store_true",
                        help="用假模型走一遍两侧（查台架接得对不对，不调真模型、不耗额度）")
    parser.add_argument("--arms", default="reuse,control",
                        help="本次跑哪几侧（默认两侧都跑；分两次跑时用，顺序仍是先复用后对照）")
    parser.add_argument("--attempt", type=int, default=1,
                        help="这一批是第几次尝试（默认 1）。正式样本仍是 N=1；"
                             "重跑只因为上一轮查出了产品缺陷，两次都记账、都留痕。")
    args = parser.parse_args()
    arms = [item.strip() for item in str(args.arms).split(",") if item.strip()]
    plan = [(case_id, arm) for case_id, arm in PLAN if arm in arms]
    if not plan:
        print(f"没有要跑的一侧：{args.arms}", file=sys.stderr)
        return 2

    if args.dry_run:
        probe = preflight(args.account_env)
        print(json.dumps({"preflight": probe}, ensure_ascii=False))
        if not probe.get("ok"):
            print("服务商探针没过，不开跑", file=sys.stderr)
            return 2
        print("探针通过（干跑模式，未开跑）")
        return 0

    if not args.dry_execution:
        probe = preflight(args.account_env)
        print(json.dumps({"preflight": probe}, ensure_ascii=False))
        if not probe.get("ok"):
            print("服务商探针没过，不开跑", file=sys.stderr)
            return 2
    else:
        print(json.dumps({"dry_execution": True, "preflight": "skipped"},
                         ensure_ascii=False))

    ledger_path = Path(args.ledger)
    remaining = _remaining(ledger_path)
    if remaining <= 0:
        print(f"台账额度已用尽（余量 {remaining}），不再开跑", file=sys.stderr)
        return 2

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    run_home = Path(args.run_home)
    summary: list[dict] = []

    for case_id, arm in plan:
        # 每侧开跑前先看余量：不够跑完一侧就不开跑，
        # 不拿「跑挂了但额度已经花掉」的读数充数。
        remaining = _remaining(ledger_path)
        if remaining < MIN_REMAINING_TO_START:
            print(f"余量 {remaining} token 不足跑完一侧（至少 {MIN_REMAINING_TO_START}），"
                  f"批次在此停下", file=sys.stderr)
            break
        command = [str(PYTHON), str(REPO / "scripts/e2_run_case.py"),
                   "--case", case_id, "--arm", arm,
                   "--run-home", str(run_home / f"{case_id}-{arm}"),
                   "--out", str(out_dir),
                   "--approver", args.approver, "--approval-basis", args.approval_basis,
                   "--account-env", args.account_env,
                   "--token-limit", str(_run_token_limit(ledger_path, arm, remaining)),
                   "--attempt", str(max(1, int(args.attempt or 1)))]
        if args.dry_execution:
            command.append("--dry-execution")
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        started = time.monotonic()
        completed = subprocess.run(command, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", env=env)
        run_file = out_dir / f"{case_id}-{arm}.json"
        record = None
        if run_file.is_file():
            record = json.loads(run_file.read_text(encoding="utf-8"))
            entry = _append_spend(ledger_path, record)
        else:
            # 没有留下运行文件＝这一侧没跑起来（凭据、探针或进程本身的问题）。
            # 如实记一条：花费按 0 记，**不猜**。
            entry = _append_spend(ledger_path, {
                "case_id": case_id,
                "arm": arm,
                "stage": "before_revoke",
                "run_id": f"E2-{case_id}-{arm}-r1",
                "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                "metrics": {},
                "outcome": {"quality": "unknown"},
                "burden_items": 0,
                "stopped_at": "error",
                "stage_facts": {"account_env": args.account_env},
            })
        item = {
            "case_id": case_id,
            "arm": arm,
            "exit_code": completed.returncode,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "ledger_entry": entry,
        }
        if record is not None:
            item.update({
                "run_id": record["run_id"],
                "quality": record["outcome"]["quality"],
                "metrics": record["metrics"],
                "burden_items": record["burden_items"],
                "stopped_at": record["stopped_at"],
                "run_file": str(run_file),
            })
        if completed.returncode != 0:
            item["error"] = (completed.stderr or completed.stdout or "").strip()[-800:]
        summary.append(item)
        print(json.dumps(item, ensure_ascii=False), flush=True)

        _fill_peer_delivery(out_dir, case_id)

        # 服务商额度用尽：这条不是「被测对象没做对」，是请求没发出去。
        problem = str((record or {}).get("stage_facts", {}).get("problem", ""))
        if "rate_limited" in problem or "429" in problem:
            print("服务商额度用尽，批次在此停下，已完成的运行已留档。", file=sys.stderr)
            break

    (out_dir / "batch-summary.json").write_bytes(
        (json.dumps({"cases": summary}, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
