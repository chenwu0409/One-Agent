import hashlib
import json
from pathlib import Path

root = Path(r"F:\projects\oneagent")
path = root / "docs/eval/one-agent-upgrade/M1/B05-FILES.json"
snap = json.loads(path.read_text(encoding="utf-8"))

added = [
    "scripts/evaluate_m1_planning_recovery.py",
    "tests/test_evaluate_m1_planning_recovery.py",
    "docs/eval/one-agent-upgrade/M1/B05-PLANNING-RECOVERY-PROTOCOL.md",
]
for name in added:
    snap["files"][name] = hashlib.sha256((root / name).read_bytes()).hexdigest()
snap["purpose"] = (
    "Frozen source identity for the BATCH12 cross-process resumption check and the "
    "planning-stage bounded recovery control; product contract unchanged, no provider "
    "request dispatched beyond the recorded BATCH12 intake call")
path.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("files:", len(snap["files"]))
