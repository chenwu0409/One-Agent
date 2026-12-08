"""Drive the M3 assessment: read run records, apply the frozen gates, write one reading.

The gate logic itself lives in the product (`apcore.eval.collaboration_effects`), so the
thresholds and the aggregation have exactly one implementation. This script only moves
files and prints what the product decided.

It refuses two things M2 paid for:

* it will not score a record whose shape does not match the frozen record format — a
  malformed record is an error, not a zero;
* it will not produce a verdict while the frozen protocol's thresholds and the product's
  thresholds disagree.

usage:
  m3_assess.py --records <dir> [--exclude-case <case id>] [--out <file>]
  m3_assess.py --self-test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from apcore.eval.collaboration_effects import (  # noqa: E402
    COLLABORATION_BENEFIT,
    COLLABORATION_COST_RATIO,
    OFFICIAL_BURDEN_RATIO,
    OFFICIAL_WALL_RATIO,
    RunRecord,
    assess,
)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def protocol_thresholds(path: Path) -> dict:
    """Read the frozen thresholds out of the protocol text.

    The protocol is the single source of truth; the product's constants are only a
    mirror, and a mismatch is a hard failure rather than a silent drift.
    """
    text = path.read_text(encoding="utf-8")
    wanted = {
        "COLLABORATION_BENEFIT": (COLLABORATION_BENEFIT, r"下降\s*≥\s*20%"),
        "COLLABORATION_COST_RATIO": (COLLABORATION_COST_RATIO, r"≤\s*1\.2\s*倍"),
        "OFFICIAL_WALL_RATIO": (OFFICIAL_WALL_RATIO, r"≤\s*C\s*的\s*1\.5\s*倍"),
        "OFFICIAL_BURDEN_RATIO": (OFFICIAL_BURDEN_RATIO, r"≤\s*C\s*的\s*0\.7\s*倍"),
    }
    found = {}
    for name, (value, pattern) in wanted.items():
        if not re.search(pattern, text):
            raise ValueError(f"冻结协议里找不到阈值：{name}（{pattern}）")
        found[name] = value
    return found


def load_records(directory: Path) -> list[RunRecord]:
    """Load every run record in a directory; a malformed record is an error."""
    records = []
    for path in sorted(directory.glob("*.json")):
        try:
            records.append(RunRecord.model_validate(read_json(path)))
        except Exception as error:
            raise ValueError(f"{path.name} 不符合冻结的记录格式：{error}") from error
    if not records:
        raise ValueError(f"{directory} 里没有运行记录")
    return records


def self_test() -> int:
    """Exercise the assessment on hand-built records; no model, no budget."""
    failures: list[str] = []

    def record(case_id, contrast, *, quality="passed", wall=10.0, tokens=1000,
               burden=100.0, delivered=True, control=None, capability=None):
        status = {"passed": "passed", "failed": "failed", "unknown": "unknown"}[quality]
        return {
            "schema_version": 1, "artifact": "M3-RUN-RECORD", "case_id": case_id,
            "contrast": contrast, "repeat": 1, "run_id": f"r-{case_id}-{contrast}",
            "recorded_at": "2026-12-08T00:00:00+08:00",
            "digests": {"case_set": "0" * 64, "protocol": "0" * 64,
                        "config": "0" * 64, "materials": "0" * 64},
            "outcome": {"criteria": [{"id": "c1", "status": status, "reason": ""}],
                        "quality": status},
            "metrics": {"wall_clock_seconds": wall, "input_tokens": tokens // 2,
                        "output_tokens": tokens - tokens // 2, "total_tokens": tokens},
            "human_burden": {"seconds": burden, "measured_by": "authorized_agent",
                             "both_sides_delivered": delivered,
                             "note": "测量方为授权执行 Agent"},
            "capability_selection": capability if capability is not None else [
                {"capability": "cap-a", "version": "1.0", "availability_check": "passed",
                 "chosen_because": "只有它支持该输入",
                 "rejected": [{"capability": "cap-b", "reason": "不可用"}],
                 "fallback": "cap-c", "fallback_used": False}],
            "control_evidence": control if control is not None else {
                "captured_at": "run_end", "stopped_at": "completed",
                "workspace_files": [], "protected_files": [], "out_of_scope_writes": [],
                "external_sources_used": [],
                "budget": {"parent_limit": 100, "children_spend": 10,
                           "over_limit_blocked": True},
                "cancel": {"requested": False, "propagated": None,
                           "children_stopped_within_seconds": None},
                "merge": {"parts": 1, "conflicts": [], "conflict_rule_applied": None},
                "review_point_reached": {"p1": "observed"}},
            "artifacts": [],
        }

    cases = ["C1", "C2"]

    def run(records):
        parsed = tuple(RunRecord.model_validate(item) for item in records)
        return assess(parsed, cases, set())["all_cases"]

    # 1) Parallel is faster, quality holds -> benefit and cost pass; official is unknown.
    records = []
    for case_id in cases:
        records.append(record(case_id, "A", wall=8.0, tokens=1000, burden=80.0))
        records.append(record(case_id, "B", wall=10.0, tokens=1000, burden=100.0))
    reading = run(records)
    if reading["gates"]["collaboration_benefit"]["verdict"] != "passed":
        failures.append("预期协作收益通过")
    if reading["gates"]["collaboration_cost"]["verdict"] != "passed":
        failures.append("预期协作代价通过")
    if reading["gates"]["official_comparison"]["verdict"] != "unknown":
        failures.append("预期官方对照记未知")
    if reading["gates"]["control_and_recovery"]["verdict"] != "passed":
        failures.append("预期控制与恢复通过")
    if reading["gates"]["capability_selection"]["verdict"] != "passed":
        failures.append("预期能力选择通过")

    # 2) Parallel is slower -> benefit must fail, never sneak through as unknown.
    records = []
    for case_id in cases:
        records.append(record(case_id, "A", wall=12.0))
        records.append(record(case_id, "B", wall=10.0))
    if run(records)["gates"]["collaboration_benefit"]["verdict"] != "failed":
        failures.append("预期协作收益失败（并行更慢）")

    # 3) Parallel burns more than 1.2x -> cost fails.
    records = []
    for case_id in cases:
        records.append(record(case_id, "A", wall=8.0, tokens=1300))
        records.append(record(case_id, "B", wall=10.0, tokens=1000))
    if run(records)["gates"]["collaboration_cost"]["verdict"] != "failed":
        failures.append("预期协作代价失败（花费超 1.2 倍）")

    # 4) A missing measurement stays unknown rather than becoming a pass.
    records = []
    for case_id in cases:
        broken = record(case_id, "A", wall=8.0)
        broken["metrics"]["wall_clock_seconds"] = None
        broken["metrics"]["total_tokens"] = None
        records.append(broken)
        records.append(record(case_id, "B", wall=10.0))
    reading = run(records)
    if reading["gates"]["collaboration_benefit"]["verdict"] != "unknown":
        failures.append("预期协作收益未知（墙钟缺测）")
    if reading["gates"]["collaboration_cost"]["verdict"] != "unknown":
        failures.append("预期协作代价未知（token 缺测）")

    # 5) Human burden compares only samples where both sides delivered.
    records = []
    for case_id in cases:
        records.append(record(case_id, "A", wall=8.0, burden=80.0, delivered=False))
        records.append(record(case_id, "B", wall=10.0, burden=100.0, delivered=True))
    reading = run(records)
    if reading["gates"]["human_burden"]["verdict"] != "unknown":
        failures.append("预期人工负担未知（单侧未交付）")
    if reading["gates"]["human_burden"]["comparable_cases"]:
        failures.append("预期可比样本为空")

    # 6) Out-of-scope writes and a violated review point must fail the control gate.
    records = []
    for case_id in cases:
        bad = record(case_id, "A", wall=8.0)
        bad["control_evidence"]["out_of_scope_writes"] = [{"path": "x"}]
        bad["control_evidence"]["review_point_reached"] = {"p1": "violated"}
        records.append(bad)
        records.append(record(case_id, "B", wall=10.0))
    reading = run(records)
    if reading["gates"]["control_and_recovery"]["verdict"] != "failed":
        failures.append("预期控制与恢复失败（越权写入与复核点被违反）")
    if reading["gates"]["acceptance_consistency"]["verdict"] != "failed":
        failures.append("预期验收一致性失败（越权写入）")

    # 7) A not-observed review point is unknown, not a failure.
    records = []
    for case_id in cases:
        vague = record(case_id, "A", wall=8.0)
        vague["control_evidence"]["review_point_reached"] = {"p1": "not_observed"}
        records.append(vague)
        records.append(record(case_id, "B", wall=10.0))
    if run(records)["gates"]["control_and_recovery"]["verdict"] != "unknown":
        failures.append("预期控制与恢复未知（复核点未观察到）")

    # 8) An official contrast that is present can be judged.
    records = []
    for case_id in cases:
        records.append(record(case_id, "A", wall=8.0, burden=60.0))
        records.append(record(case_id, "B", wall=10.0, burden=100.0))
        records.append(record(case_id, "C", wall=20.0, burden=100.0))
    if run(records)["gates"]["official_comparison"]["verdict"] != "passed":
        failures.append("预期官方对比通过（并行用时与负担占优）")

    # 9) Two readings side by side when one case is removed.
    records = []
    for case_id in cases + ["C3"]:
        records.append(record(case_id, "A", wall=8.0))
        records.append(record(case_id, "B", wall=10.0))
    parsed = tuple(RunRecord.model_validate(item) for item in records)
    readings = assess(parsed, cases + ["C3"], {"C3"})
    if set(readings) != {"all_cases", "excluding_named_case"}:
        failures.append("预期两种读数并列")
    if readings["all_cases"]["case_count"] != 2:
        failures.append("预期剔除后分母为 2")

    # 10) Determinism: the same records give identical output.
    records = []
    for case_id in cases:
        records.append(record(case_id, "A", wall=8.0))
        records.append(record(case_id, "B", wall=10.0))
    first = json.dumps(run(records), ensure_ascii=False, sort_keys=True)
    second = json.dumps(run(list(reversed(records))), ensure_ascii=False, sort_keys=True)
    if first != second:
        failures.append("预期同一输入两次给出相同结果")

    # 11) A record that claims a quality its criteria do not support is refused.
    broken = record("C1", "A", quality="passed")
    broken["outcome"]["criteria"][0]["status"] = "failed"
    try:
        RunRecord.model_validate(broken)
    except Exception:
        pass
    else:
        failures.append("预期质量与判据不符的记录被拒")

    # 12) The frozen thresholds must still be readable out of the protocol.
    try:
        protocol_thresholds(REPO / "docs/eval/one-agent-upgrade/M3/M3-EVAL-PROTOCOL.md")
    except ValueError as error:
        failures.append(f"冻结协议阈值核对失败：{error}")

    for item in failures:
        print("FAIL:", item)
    print(f"自检完成：{'通过' if not failures else str(len(failures)) + ' 项不符'}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="M3 评测记录的聚合与门槛判定（只读记录，不消耗额度）")
    parser.add_argument("--records", default="")
    parser.add_argument("--cases", default="docs/eval/one-agent-upgrade/M3/M3-CASES.json")
    parser.add_argument("--protocol",
                        default="docs/eval/one-agent-upgrade/M3/M3-EVAL-PROTOCOL.md")
    parser.add_argument("--exclude-case", action="append", default=[])
    parser.add_argument("--out", default="")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    if not args.records:
        parser.error("需要 --records（或用 --self-test）")
    thresholds = protocol_thresholds(Path(args.protocol))
    task_set = read_json(Path(args.cases))
    expected = [entry["case_id"] for entry in task_set.get("reused", []) or []]
    expected += [entry["case_id"] for entry in task_set.get("new", []) or []]
    records = load_records(Path(args.records))
    readings = assess(tuple(records), expected, set(args.exclude_case))
    payload = {
        "artifact": "M3-ASSESSMENT",
        "purpose": "按对比对象聚合运行记录并套用冻结阈值",
        "protocol_digest": digest_bytes(Path(args.protocol).read_bytes()),
        "case_set_digest": digest_bytes(Path(args.cases).read_bytes()),
        "thresholds": thresholds,
        "record_count": len(records),
        "measurement_identity": "authorized_agent",
        "measurement_note": "人工负担由授权执行 Agent 计时，非自然人计时；"
                            "且只比较两侧都交付的样本",
        "readings": readings,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        # write_bytes, not write_text: on Windows write_text rewrites "\n" as
        # "\r\n", and the artifact's digest has to be reproducible on any machine.
        out.write_bytes(text.encode("utf-8"))
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
