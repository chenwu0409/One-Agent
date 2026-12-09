"""M3 正式批次：本产品侧七例一次跑完（A 并行 / B 强制串行）。

这个脚本只做三件事：

1. 按冻结案例集逐例运行 ``scripts/m3_run_case.py`` 的逻辑（**每个案例用一个新的运行目录**——
   同一段运行目录登记过一次就不能再登记）；
2. 每例跑完立刻落一份运行文件（运行文件只追加，不覆盖）；
3. 跑完把七例的读数汇总成一份批次摘要（谁通过、谁未知、用了多少 token）。

纪律（来自冻结评测协议）：

- **案例、材料、判据、阈值一个都不改**：案例集直接读 ``M3-CASES.json``。
- **失败不重跑**：某例跑挂了或读出未知，就如实记成未知，不反复抽样求过。
- **每例每侧各自独立计量**：A、B 两侧各有自己的任务、工作目录与授权。

usage:
  m3_run_batch.py --run-home <dir> --out <dir> [--cases M3-PARA-01,M2-CODE-02]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
sys.stdout.reconfigure(encoding="utf-8")

import m3_run_case  # noqa: E402

CASE_SET_PATH = REPO / "docs/eval/one-agent-upgrade/M3/M3-CASES.json"
PROTOCOL_PATH = REPO / "docs/eval/one-agent-upgrade/M3/M3-EVAL-PROTOCOL.md"


def frozen_cases() -> list[str]:
    """The frozen case list, in the order the case set declares."""
    payload = json.loads(CASE_SET_PATH.read_text(encoding="utf-8"))
    return [item["case_id"] for item in payload["reused"]] + [item["case_id"] for item in payload["new"]]


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # write_bytes, not write_text: Windows 会把 "\n" 写成 "\r\n"，摘要必须可复现。
    path.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def run_batch(run_home: Path, out_dir: Path, cases: list[str]) -> dict:
    summary: list[dict] = []
    for case_id in cases:
        started = time.monotonic()
        entry = {"case_id": case_id, "ran_at": m3_run_case.now_iso()}
        try:
            records = m3_run_case.run_case(case_id, run_home / case_id, out_dir)
            entry["sides"] = [
                {"contrast": item["contrast"], "quality": item["outcome"]["quality"],
                 "total_tokens": item["metrics"]["total_tokens"],
                 "wall_clock_seconds": item["metrics"]["wall_clock_seconds"]}
                for item in records]
        except Exception as exc:  # noqa: BLE001 - 跑挂了就是跑挂了，如实记，不重跑
            entry["error"] = f"{type(exc).__name__}: {exc}"
            entry["sides"] = []
        entry["elapsed_seconds"] = round(time.monotonic() - started, 3)
        summary.append(entry)
        write_json(out_dir / "batch-summary.json", {"cases": summary})
        print(json.dumps(entry, ensure_ascii=False), flush=True)
    return {"cases": summary}


def main() -> int:
    parser = argparse.ArgumentParser(description="M3 正式批次：本产品侧七例（A 并行 / B 强制串行）")
    parser.add_argument("--run-home", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--cases", default="")
    args = parser.parse_args()

    cases = [item for item in args.cases.split(",") if item] or frozen_cases()
    run_batch(Path(args.run_home), Path(args.out), cases)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
