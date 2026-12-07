"""Independent re-verification of the BATCH12 cross-process resumption check.

Writes no official evidence: it replays the child stage on a scratch copy of the
frozen runtime and compares the outcome with the recorded report. Real sockets
are blocked while the replay runs, so the replay also proves the measurement can
only travel through the mocked transport.
"""
import importlib.util
import json
import os
import shutil
import socket
import sys
from pathlib import Path


def blocked(*args, **kwargs):
    raise AssertionError("replay attempted a real network connection")


socket.socket.connect = blocked
socket.socket.connect_ex = blocked

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

spec = importlib.util.spec_from_file_location(
    "crossprocess", ROOT / "scripts/check_b12_crossprocess_resumption.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

base = ROOT / "docs/eval/one-agent-upgrade/M1"
report = json.loads((base / runner.REPORT_NAME).read_text(encoding="utf-8"))
prior = json.loads((base / "B05-LIVE-BATCH12.json").read_text(encoding="utf-8"))

scratch = ROOT / "work" / ("verify-crossprocess-" + os.environ.get("VERIFY_TAG", "r1"))
if scratch.exists():
    shutil.rmtree(scratch)
copy_root = scratch / "runtime"
shutil.copytree(Path(prior["runtime_root"]) / "runtime", copy_root)

expect = {"session_id": prior["ticket"]["session_id"], "attempt_id": prior["ticket"]["attempt_id"],
          "draft_id": prior["draft"]["draft_id"], "draft_digest": runner.canonical(prior["draft"])}

child = runner.run_child(str(copy_root), expect)
recorded = report["child"]

same = {key: child.get(key) == recorded.get(key) for key in
        ("checks", "session", "attempt", "draft_digest", "confirmation", "planning_measurement",
         "budget_before", "budget_after", "state_fingerprint")}

detail = {}
for key in ("confirmation", "planning_measurement"):
    diffs = {}
    for field, value in child.get(key, {}).items():
        other = recorded.get(key, {}).get(field)
        if value != other:
            diffs[field] = {"replay": value, "report": other}
    detail[key] = diffs

arithmetic = {
    "remaining_current_ceiling": 500000 - 75975,
    "remaining_batch12_ledger": 27346 - 3321,
    "reservation_total": child["planning_measurement"]["wire_bytes"] + 512 + 5000,
    "historical_base_tokens": prior["overall_total_tokens"] - 75975,
}

print(json.dumps({
    "replay_matches_report": same,
    "all_match": all(same.values()),
    "differences": detail,
    "provider_requests": child["provider_requests"],
    "actual_new_tokens": child["actual_new_tokens"],
    "arithmetic": arithmetic,
    "arithmetic_ok": (arithmetic["remaining_current_ceiling"] == report["remaining_tokens"]
                      and arithmetic["remaining_batch12_ledger"] == 24025
                      and arithmetic["reservation_total"] == child["planning_measurement"]["reservation_total"]
                      and arithmetic["historical_base_tokens"] == report["historical_base_tokens"]),
    "report_status": report["status"],
    "report_provider_requests": report["provider_requests"],
    "report_actual_new_tokens": report["actual_new_tokens"],
    "frozen_source_unchanged": report["frozen_source_unchanged"],
}, ensure_ascii=False, indent=2))
