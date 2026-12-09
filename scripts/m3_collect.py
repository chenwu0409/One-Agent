"""Turn a finished run into a frozen-format M3 record, then judge the batch.

This is the collector side of the M3 batch. It does three things, and nothing else:

1. reads the run's own facts (case, contrast object, outcomes, measurements);
2. fixes the control evidence **once, at the end of the run**, through the product's
   own capture layer, so a run that stopped early still leaves evidence;
3. writes one record per run and asks the product's judge for the batch reading.

It never decides a verdict itself: thresholds and gates live in
`apcore.eval.collaboration_effects`, and this script only moves files.

usage:
  m3_collect.py --runs <dir> [--out <file>]
  m3_collect.py --self-test
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from apcore.capabilities import CapabilityChoice  # noqa: E402
from apcore.eval import control_capture  # noqa: E402
from apcore.eval.collaboration_effects import RunRecord  # noqa: E402


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def record_from_run(path: Path) -> RunRecord:
    """Build one record from a run file, fixing the control evidence at the end.

    The run file says what happened; the control evidence is collected here. A run
    file that does not say which stage it stopped at is rejected rather than guessed.
    """
    doc = read_json(path)
    if "stopped_at" not in doc:
        raise ValueError(f"{path.name} 没有说明停在哪一步，控制证据无法固定")
    facts = control_capture.RunFacts(
        case_id=doc["case_id"],
        contrast=doc["contrast"],
        repeat=int(doc.get("repeat", 1)),
        run_id=doc["run_id"],
        recorded_at=doc["recorded_at"],
        digests=doc.get("digests", {}),
        outcome=doc["outcome"],
        metrics=doc.get("metrics", {}),
        human_burden=doc["human_burden"],
        capability_selection=tuple(CapabilityChoice.model_validate(item)
                                   for item in doc.get("capability_selection", ())),
        artifacts=tuple(doc.get("artifacts", ())),
    )
    inputs = control_capture.ControlInputs(
        stopped_at=doc["stopped_at"],
        workspace=doc.get("workspace", ""),
        allowed_write_paths=tuple(doc.get("allowed_write_paths", ())),
        protected_files=tuple(doc.get("protected_files", ())),
        material_files=tuple(doc.get("material_files", ())),
        before_digests=doc.get("before_digests", {}),
        budget=doc.get("budget"),
        cancel=doc.get("cancel"),
        merge=doc.get("merge"),
        review_point_reached=doc.get("review_point_reached", {}),
        external_sources_used=tuple(doc.get("external_sources_used", ())),
    )
    return control_capture.build_run_record(facts, inputs)


def collect(runs_dir: Path) -> list[RunRecord]:
    records = []
    for path in sorted(runs_dir.glob("*.json")):
        records.append(record_from_run(path))
    if not records:
        raise ValueError(f"{runs_dir} 里没有运行记录")
    return records


def record_file_name(record: RunRecord) -> str:
    """One file per record, named after the case and the contrast object."""
    suffix = f"-r{record.repeat}" if record.repeat != 1 else ""
    return f"{record.case_id}-{record.contrast}{suffix}.json"


def self_test() -> int:
    """Check the collector's two refusals: no stage, and a malformed run."""
    failures: list[str] = []
    import tempfile

    good = {
        "case_id": "M2-CODE-02", "contrast": "A", "repeat": 1,
        "run_id": "r-1", "recorded_at": "2026-12-08T00:00:00+08:00",
        "digests": {"case_set": "0" * 64, "protocol": "0" * 64,
                    "config": "0" * 64, "materials": "0" * 64},
        "outcome": {"criteria": [{"id": "c1", "status": "passed", "reason": ""}],
                    "quality": "passed"},
        "metrics": {"wall_clock_seconds": 8.0, "input_tokens": 500,
                    "output_tokens": 500, "total_tokens": 1000},
        "human_burden": {"seconds": 80.0, "measured_by": "authorized_agent",
                         "both_sides_delivered": True, "note": ""},
        "capability_selection": [{"capability": "cap-a", "version": "1.0",
                                  "availability_check": "passed",
                                  "chosen_because": "只有它支持该输入",
                                  "rejected": [], "fallback": "", "fallback_used": False}],
        "stopped_at": "completed",
        "artifacts": [],
    }
    with tempfile.TemporaryDirectory() as raw:
        directory = Path(raw)
        (directory / "run.json").write_text(json.dumps(good), encoding="utf-8")
        try:
            record = record_from_run(directory / "run.json")
        except Exception as error:
            failures.append(f"正常的运行文件被拒：{error}")
            record = None
        if record is not None:
            if record.control_evidence.captured_at != "run_end":
                failures.append("控制证据没有在运行结束时固定")
            if record.control_evidence.stopped_at != "completed":
                failures.append("控制证据没有记住运行停在哪一步")
        # A run file without the stage it stopped at must be refused.
        without_stage = {key: value for key, value in good.items() if key != "stopped_at"}
        (directory / "no-stage.json").write_text(json.dumps(without_stage), encoding="utf-8")
        try:
            record_from_run(directory / "no-stage.json")
        except ValueError:
            pass
        else:
            failures.append("没有说明停在哪一步的运行文件本应被拒")
        # A run whose quality contradicts its criteria must be refused.
        broken = json.loads(json.dumps(good))
        broken["outcome"]["criteria"][0]["status"] = "failed"
        (directory / "broken.json").write_text(json.dumps(broken), encoding="utf-8")
        try:
            record_from_run(directory / "broken.json")
        except Exception:
            pass
        else:
            failures.append("质量与判据矛盾的运行文件本应被拒")

    for item in failures:
        print("FAIL:", item)
    print(f"自检完成：{'通过' if not failures else str(len(failures)) + ' 项不符'}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="M3 采集器：把跑完的运行固定成记录（不消耗额度）")
    parser.add_argument("--runs", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--out-dir", default="",
                        help="把每条记录写成单独一个文件（聚合脚本按目录读）")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return self_test()
    if not args.runs:
        parser.error("需要 --runs（或用 --self-test）")
    records = collect(Path(args.runs))
    payload = [record.model_dump(mode="json") for record in records]
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        # write_bytes, not write_text: on Windows write_text rewrites "\n" as
        # "\r\n", and the artifact's digest has to be reproducible on any machine.
        out.write_bytes(text.encode("utf-8"))
    if args.out_dir:
        directory = Path(args.out_dir)
        directory.mkdir(parents=True, exist_ok=True)
        for record in records:
            body = json.dumps(record.model_dump(mode="json"), ensure_ascii=False,
                              indent=2, sort_keys=True) + "\n"
            (directory / record_file_name(record)).write_bytes(body.encode("utf-8"))
    print(f"已固定 {len(records)} 条运行记录", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
