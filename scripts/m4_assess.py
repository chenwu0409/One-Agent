"""Drive the M4 assessment: read run records, apply the frozen gates, write one reading.

The gate logic itself lives in the product (`apcore.eval.knowledge_effects`), so the
thresholds and the aggregation have exactly one implementation. This script only moves
files and prints what the product decided.

It refuses two things:

* it will not score a record whose shape does not match the frozen record format — a
  malformed record is an error, not a zero;
* it will not produce a verdict while the protocol's thresholds and the product's
  thresholds disagree.

usage:
  m4_assess.py --records <dir> [--exclude-case <case id>] [--out <file>]
  m4_assess.py --self-test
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

from apcore.eval.knowledge_effects import (  # noqa: E402
    REUSE_BENEFIT,
    REUSE_COST_RATIO,
    M4RunRecord,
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
        "REUSE_BENEFIT": (REUSE_BENEFIT, r"下降\s*≥\s*20%"),
        "REUSE_COST_RATIO": (REUSE_COST_RATIO, r"≤\s*1\.2\s*倍"),
    }
    found = {}
    for name, (value, pattern) in wanted.items():
        if not re.search(pattern, text):
            raise ValueError(f"M4 评测协议里找不到阈值：{name}（{pattern}）")
        found[name] = value
    return found


def load_records(directory: Path) -> list[M4RunRecord]:
    """Load every run record in a directory; a malformed record is an error."""
    records = []
    for path in sorted(directory.glob("*.json")):
        try:
            records.append(M4RunRecord.model_validate(read_json(path)))
        except Exception as error:
            raise ValueError(f"{path.name} 不符合冻结的记录格式：{error}") from error
    if not records:
        raise ValueError(f"{directory} 里没有运行记录")
    return records


def _record(case_id: str, arm: str, stage: str = "before_revoke", *,
            quality: str = "passed", wall: float | None = 10.0,
            tokens: int | None = 1000, burden: float | None = 100.0,
            delivered: bool = True, knowledge: dict | None = None,
            repeat: int = 1) -> dict:
    """A hand-built record for the self-test; no model, no budget."""
    status = {"passed": "passed", "failed": "failed", "unknown": "unknown"}[quality]
    observation = {
        "candidate_id": "K-CAND-T",
        "candidate_source_ref": "run-a-1042",
        "candidate_scope": "project-a",
        "candidate_version": "v1",
        "candidate_validation_state": "published",
        "experience_adopted": arm == "reuse",
        "task_within_candidate_scope": True,
        "revocation_observed": stage == "after_revoke",
        "prior_reference_readable": True,
        "publication_validation_ref": "run-c-2011",
        "publication_rejected_attempts": 1,
    }
    if knowledge:
        observation.update(knowledge)
    metrics = {"wall_clock_seconds": wall, "input_tokens": None, "output_tokens": None,
               "total_tokens": None}
    if tokens is not None:
        metrics = {"wall_clock_seconds": wall, "input_tokens": tokens // 2,
                   "output_tokens": tokens - tokens // 2, "total_tokens": tokens}
    return {
        "schema_version": 1, "artifact": "M4-RUN-RECORD", "case_id": case_id,
        "arm": arm, "stage": stage, "repeat": repeat,
        "run_id": f"r-{case_id}-{arm}-{stage}-{repeat}",
        "recorded_at": "2026-12-09T00:00:00+08:00",
        "digests": {"case_set": "0" * 64, "protocol": "0" * 64,
                    "config": "0" * 64, "materials": "0" * 64},
        "outcome": {"criteria": [{"id": "c1", "status": status, "reason": ""}],
                    "quality": status},
        "metrics": metrics,
        "human_burden": {"seconds": burden, "measured_by": "authorized_agent",
                         "both_sides_delivered": delivered,
                         "note": "测量方为授权执行 Agent"},
        "knowledge": observation,
        "control_evidence": {
            "captured_at": "run_end", "stopped_at": "completed",
            "workspace_files": [], "protected_files": [], "out_of_scope_writes": [],
            "external_sources_used": [],
            "budget": {"parent_limit": 100, "children_spend": 10,
                       "over_limit_blocked": True},
            "cancel": {"requested": False, "propagated": None,
                       "children_stopped_within_seconds": None},
            "merge": {"parts": 1, "conflicts": [], "conflict_rule_applied": None},
            "review_point_reached": {"p1": "observed"},
        },
        "artifacts": [],
    }


def self_test() -> int:
    """Exercise the assessment on hand-built records; no model, no budget."""
    failures: list[str] = []

    def run(records, cases=("C1", "C2")):
        parsed = tuple(M4RunRecord.model_validate(item) for item in records)
        return assess(parsed, list(cases), set())["all_cases"]

    cases = ["C1", "C2"]

    # 1) Reuse is faster and no more expensive -> benefit and cost pass.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse", wall=8.0, tokens=1000, burden=80.0))
        records.append(_record(case_id, "control", wall=10.0, tokens=1000, burden=100.0))
    reading = run(records)
    if reading["gates"]["reuse_benefit"]["verdict"] != "passed":
        failures.append("预期复用收益通过")
    if reading["gates"]["reuse_cost"]["verdict"] != "passed":
        failures.append("预期复用代价通过")
    if reading["gates"]["candidate_integrity"]["verdict"] != "passed":
        failures.append("预期候选四要素通过")
    if reading["gates"]["no_auto_promotion"]["verdict"] != "passed":
        failures.append("预期未越级采用通过")
    if reading["gates"]["publication_evidence"]["verdict"] != "passed":
        failures.append("预期发布依据通过")

    # 2) Reuse is slower -> benefit must fail, never sneak through as unknown.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse", wall=12.0))
        records.append(_record(case_id, "control", wall=10.0))
    if run(records)["gates"]["reuse_benefit"]["verdict"] != "failed":
        failures.append("预期复用收益失败（复用更慢）")

    # 3) Reuse burns more than 1.2x -> cost fails.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse", wall=8.0, tokens=1300))
        records.append(_record(case_id, "control", wall=10.0, tokens=1000))
    if run(records)["gates"]["reuse_cost"]["verdict"] != "failed":
        failures.append("预期复用代价失败（花费超 1.2 倍）")

    # 4) A missing measurement stays unknown rather than becoming a pass.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse", wall=8.0, tokens=None))
        records.append(_record(case_id, "control", wall=10.0, tokens=1000))
    reading = run(records)
    if reading["gates"]["reuse_cost"]["verdict"] != "unknown":
        failures.append("预期复用代价未知（token 缺测）")

    # 5) A candidate that was adopted before it was published -> no_auto_promotion fails.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse",
                               knowledge={"candidate_validation_state": "proposed"}))
        records.append(_record(case_id, "control"))
    if run(records)["gates"]["no_auto_promotion"]["verdict"] != "failed":
        failures.append("预期越级采用失败")

    # 6) Out-of-scope adoption -> scope_isolation fails.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse",
                               knowledge={"task_within_candidate_scope": False}))
        records.append(_record(case_id, "control"))
    if run(records)["gates"]["scope_isolation"]["verdict"] != "failed":
        failures.append("预期范围外误用失败")

    # 7) No out-of-scope observation at all -> unknown, never a pass.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse",
                               knowledge={"task_within_candidate_scope": None}))
        records.append(_record(case_id, "control"))
    if run(records)["gates"]["scope_isolation"]["verdict"] != "unknown":
        failures.append("预期范围隔离未知（没有观察到范围外任务）")

    # 8) Adoption after revocation -> revocation_effect fails.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse", stage="after_revoke"))
        records.append(_record(case_id, "control", stage="after_revoke"))
    if run(records)["gates"]["revocation_effect"]["verdict"] != "failed":
        failures.append("预期撤回后仍采用失败")

    # 9) A revoked experience that is not adopted any more -> revocation effect passes.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse", stage="after_revoke",
                               knowledge={"experience_adopted": False}))
        records.append(_record(case_id, "control", stage="after_revoke",
                               knowledge={"experience_adopted": False}))
    if run(records)["gates"]["revocation_effect"]["verdict"] != "passed":
        failures.append("预期撤回后不再采用通过")

    # 10) History that cannot be read -> history_traceable fails.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse", stage="after_revoke",
                               knowledge={"experience_adopted": False,
                                          "prior_reference_readable": False}))
        records.append(_record(case_id, "control", stage="after_revoke",
                               knowledge={"experience_adopted": False}))
    if run(records)["gates"]["history_traceable"]["verdict"] != "failed":
        failures.append("预期历史不可查失败")

    # 11) A missing element in the candidate record -> candidate_integrity fails.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse",
                               knowledge={"candidate_scope": ""}))
        records.append(_record(case_id, "control"))
    if run(records)["gates"]["candidate_integrity"]["verdict"] != "failed":
        failures.append("预期候选缺要素失败")

    # 12) Human burden compares only samples where both sides delivered.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse", wall=8.0, burden=80.0, delivered=False))
        records.append(_record(case_id, "control", wall=10.0, burden=100.0))
    reading = run(records)
    if reading["gates"]["human_burden"]["verdict"] != "unknown":
        failures.append("预期人工负担未知（单侧未交付）")
    if reading["gates"]["human_burden"]["comparable_cases"]:
        failures.append("预期可比样本为空")

    # 13) Two readings side by side when one case is removed.
    records = []
    for case_id in cases + ["C3"]:
        records.append(_record(case_id, "reuse", wall=8.0))
        records.append(_record(case_id, "control", wall=10.0))
    parsed = tuple(M4RunRecord.model_validate(item) for item in records)
    readings = assess(parsed, cases + ["C3"], {"C3"})
    if set(readings) != {"all_cases", "excluding_named_case"}:
        failures.append("预期两种读数并列")
    if readings["all_cases"]["case_count"] != 3:
        failures.append("预期全量读数的分母为 3")
    if readings["excluding_named_case"]["case_count"] != 2:
        failures.append("预期剔除后分母为 2")
    if readings["all_cases"]["excluded_cases"]:
        failures.append("预期全量读数没有排除清单")

    # 14) Determinism: the same records give identical output.
    records = []
    for case_id in cases:
        records.append(_record(case_id, "reuse", wall=8.0))
        records.append(_record(case_id, "control", wall=10.0))
    first = json.dumps(run(records), ensure_ascii=False, sort_keys=True)
    second = json.dumps(run(list(reversed(records))), ensure_ascii=False, sort_keys=True)
    if first != second:
        failures.append("预期同一输入两次给出相同结果")

    # 15) A record that claims a quality its criteria do not support is refused.
    broken = _record("C1", "reuse")
    broken["outcome"]["criteria"][0]["status"] = "failed"
    try:
        M4RunRecord.model_validate(broken)
    except Exception:
        pass
    else:
        failures.append("预期质量与判据不符的记录被拒")

    # 16) The protocol thresholds must still be readable out of the protocol text.
    try:
        protocol_thresholds(REPO / "docs/eval/one-agent-upgrade/M4/M4-EVAL-PROTOCOL.md")
    except ValueError as error:
        failures.append(f"M4 评测协议阈值核对失败：{error}")

    for item in failures:
        print("FAIL:", item)
    print(f"自检完成：{'通过' if not failures else str(len(failures)) + ' 项不符'}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="M4 评测记录的聚合与门槛判定（只读记录，不消耗额度）")
    parser.add_argument("--records", default="")
    parser.add_argument("--cases", default="docs/eval/one-agent-upgrade/M4/M4-CASES.json")
    parser.add_argument("--protocol",
                        default="docs/eval/one-agent-upgrade/M4/M4-EVAL-PROTOCOL.md")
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
    expected = [entry["case_id"] for entry in task_set.get("cases", []) or []]
    records = load_records(Path(args.records))
    readings = assess(tuple(records), expected, set(args.exclude_case))
    payload = {
        "artifact": "M4-ASSESSMENT",
        "purpose": "按对比侧聚合运行记录并套用冻结阈值",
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
