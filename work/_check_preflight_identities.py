"""Confirm the frozen preflight still matches the current source identity set."""
import importlib.util
import json
from pathlib import Path

root = Path(r"F:\projects\oneagent")
spec = importlib.util.spec_from_file_location(
    "planning1", root / "scripts/evaluate_m1_planning_recovery.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

base = root / "docs/eval/one-agent-upgrade/M1"
preflight = json.loads((base / runner.PREFLIGHT_NAME).read_text(encoding="utf-8"))
current = runner.fingerprints(root, base)
print(json.dumps({"identities_match": preflight["source_identities"] == current,
    "files": len(current), "admitted": preflight["admitted"],
    "wire_bytes": preflight["first_measurement"]["wire_bytes"],
    "baseline_spent": preflight.get("baseline_spent")}, ensure_ascii=False, indent=2))
