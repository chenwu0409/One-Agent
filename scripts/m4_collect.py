"""Turn a finished M4 run into a frozen-format M4 record.

This is the collector side of the M4 batch. It does three things, and nothing else:

1. reads the run's own facts (case, arm, stage, outcome, measurements);
2. fixes the control evidence **once, at the end of the run**, through the product's
   own capture layer, so a run that stopped early still leaves evidence;
3. writes one record per run in the shape the product's judge expects.

It never decides a verdict itself: thresholds and gates live in
`apcore.eval.knowledge_effects`, and this script only moves files.

Two refusals, inherited from the M3 collector and kept on purpose:

* a run file that does not say which stage it stopped at is rejected rather than
  guessed — without it the control evidence cannot be fixed;
* a run whose quality contradicts its criteria is rejected by the product's own
  contract — the collector may not attach a verdict of its own.

The knowledge observations (whether the experience was adopted, whether the task was
inside its scope, whether the revocation had taken effect, whether the prior
references are still readable) come from the **product's own records**, not from the
run's self-report. A run file that does not carry them leaves them unset, which the
judgment layer reads as "unknown" rather than "not adopted".

usage:
  m4_collect.py --runs <dir> [--out <file>] [--out-dir <dir>]
  m4_collect.py --self-test
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from apcore.eval import control_capture  # noqa: E402
from apcore.eval.knowledge_effects import M4RunRecord  # noqa: E402


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def record_from_run(path: Path) -> M4RunRecord:
    """Build one M4 record from a run file, fixing the control evidence at the end."""
    doc = read_json(path)
    if "stopped_at" not in doc:
        raise ValueError(f"{path.name} 没有说明停在哪一步，控制证据无法固定")
    for field in ("case_id", "arm", "stage", "run_id", "recorded_at"):
        if field not in doc:
            raise ValueError(f"{path.name} 缺少必填字段：{field}")
    if doc["arm"] not in ("reuse", "control"):
        raise ValueError(f"{path.name} 的对比侧只能是 reuse 或 control")
    if doc["stage"] not in ("before_revoke", "after_revoke"):
        raise ValueError(f"{path.name} 的阶段只能是 before_revoke 或 after_revoke")

    evidence = control_capture.capture(control_capture.ControlInputs(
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
    ))

    payload = {
        "schema_version": 1,
        "artifact": "M4-RUN-RECORD",
        "case_id": doc["case_id"],
        "arm": doc["arm"],
        "stage": doc["stage"],
        "repeat": int(doc.get("repeat", 1)),
        "run_id": doc["run_id"],
        "recorded_at": doc["recorded_at"],
        "digests": doc.get("digests", {}),
        "outcome": doc["outcome"],
        "metrics": doc.get("metrics", {}),
        "human_burden": doc["human_burden"],
        "knowledge": doc.get("knowledge", {}),
        "control_evidence": evidence.model_dump(mode="json"),
        "artifacts": list(doc.get("artifacts", ())),
    }
    return M4RunRecord.model_validate(payload)


def collect(runs_dir: Path) -> list[M4RunRecord]:
    records = []
    for path in sorted(runs_dir.glob("*.json")):
        # 运行目录里还有批次自留的辅助文件（连通性探针、批次摘要）。
        # 它们不自称运行记录（没有 case_id），就直接跳过；
        # 自称运行记录却缺"停在哪一步"的，仍然是错误，不当零分。
        doc = read_json(path)
        if "case_id" not in doc:
            continue
        records.append(record_from_run(path))
    if not records:
        raise ValueError(f"{runs_dir} 里没有运行记录")
    return records


def record_file_name(record: M4RunRecord) -> str:
    """One file per record, named after the case, the arm and the stage."""
    suffix = f"-r{record.repeat}" if record.repeat != 1 else ""
    return f"{record.case_id}-{record.arm}-{record.stage}{suffix}.json"


def self_test() -> int:
    """Check the collector's refusals: no stage, a broken arm, and a contradictory run."""
    failures: list[str] = []
    import tempfile

    good = {
        "case_id": "M4-K02", "arm": "reuse", "stage": "after_revoke", "repeat": 1,
        "run_id": "r-1", "recorded_at": "2026-12-09T00:00:00+08:00",
        "digests": {"case_set": "0" * 64, "protocol": "0" * 64,
                    "config": "0" * 64, "materials": "0" * 64},
        "outcome": {"criteria": [{"id": "c1", "status": "passed", "reason": ""}],
                    "quality": "passed"},
        "metrics": {"wall_clock_seconds": 8.0, "input_tokens": 500,
                    "output_tokens": 500, "total_tokens": 1000},
        "human_burden": {"seconds": 80.0, "measured_by": "authorized_agent",
                         "both_sides_delivered": True, "note": ""},
        "knowledge": {"candidate_id": "K-CAND-02",
                      "candidate_source_ref": "run-a-1042",
                      "candidate_scope": "project-a+project-c",
                      "candidate_version": "v2",
                      "candidate_validation_state": "published",
                      "experience_adopted": False,
                      "task_within_candidate_scope": True,
                      "revocation_observed": True,
                      "prior_reference_readable": True,
                      "publication_validation_ref": "run-c-2011",
                      "publication_rejected_attempts": 1},
        "stopped_at": "completed",
        "artifacts": [],
    }

    def write(directory: Path, name: str, doc: dict) -> Path:
        path = directory / name
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        return path

    with tempfile.TemporaryDirectory() as raw:
        directory = Path(raw)
        try:
            record = record_from_run(write(directory, "run.json", good))
        except Exception as error:
            failures.append(f"正常的运行文件被拒：{error}")
            record = None
        if record is not None:
            if record.control_evidence.captured_at != "run_end":
                failures.append("控制证据没有在运行结束时固定")
            if record.control_evidence.stopped_at != "completed":
                failures.append("控制证据没有记住运行停在哪一步")
            if record.arm != "reuse" or record.stage != "after_revoke":
                failures.append("对比侧或阶段被丢掉")
            if record.knowledge.experience_adopted is not False:
                failures.append("知识观察没有从产品记录搬过来")

        without_stage = {key: value for key, value in good.items() if key != "stopped_at"}
        try:
            record_from_run(write(directory, "no-stage.json", without_stage))
        except ValueError:
            pass
        else:
            failures.append("没有说明停在哪一步的运行文件本应被拒")

        broken_arm = dict(good)
        broken_arm["arm"] = "A"
        try:
            record_from_run(write(directory, "bad-arm.json", broken_arm))
        except ValueError:
            pass
        else:
            failures.append("对比侧取值非法的运行文件本应被拒")

        broken_stage = dict(good)
        broken_stage["stage"] = "during"
        try:
            record_from_run(write(directory, "bad-stage.json", broken_stage))
        except ValueError:
            pass
        else:
            failures.append("阶段取值非法的运行文件本应被拒")

        contradictory = json.loads(json.dumps(good))
        contradictory["outcome"]["criteria"][0]["status"] = "failed"
        try:
            record_from_run(write(directory, "contradictory.json", contradictory))
        except Exception:
            pass
        else:
            failures.append("质量与判据矛盾的运行文件本应被拒")

        # A run without any knowledge observation is refused: the candidate id is
        # the anchor of the whole observation, and a record without it has no
        # subject to judge. Individual missing facts inside a present observation
        # stay missing and are read as unknown.
        without_knowledge = {key: value for key, value in good.items() if key != "knowledge"}
        try:
            record_from_run(write(directory, "no-knowledge.json", without_knowledge))
        except Exception:
            pass
        else:
            failures.append("完全没有知识观察的运行文件本应被拒")

        partial = json.loads(json.dumps(good))
        partial["knowledge"]["experience_adopted"] = None
        partial["knowledge"]["prior_reference_readable"] = None
        try:
            record = record_from_run(write(directory, "partial.json", partial))
        except Exception as error:
            failures.append(f"部分事实缺测的运行文件应被接受却被拒：{error}")
        else:
            if record.knowledge.experience_adopted is not None:
                failures.append("缺测的事实不应被填成已采用或未采用")
            if record.knowledge.prior_reference_readable is not None:
                failures.append("缺测的历史可查性不应被填成真或假")

    for item in failures:
        print("FAIL:", item)
    print(f"自检完成：{'通过' if not failures else str(len(failures)) + ' 项不符'}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="M4 采集器：把跑完的运行固定成记录（不消耗额度）")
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
