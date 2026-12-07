import hashlib
import json
from pathlib import Path

root = Path(r"F:\projects\oneagent")
path = root / "docs/eval/one-agent-upgrade/M1/B05-FILES.json"
snap = json.loads(path.read_text(encoding="utf-8"))

added = [
    "scripts/check_b12_crossprocess_resumption.py",
    "tests/test_check_b12_crossprocess_resumption.py",
]
for name in added:
    snap["files"][name] = hashlib.sha256((root / name).read_bytes()).hexdigest()

snap["purpose"] = (
    "Frozen source identity for the BATCH12 cross-process resumption check: the BATCH12 "
    "Intake-only controls plus the offline resumption/planning-measurement checker; "
    "product contract unchanged, no provider request dispatched")

path.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("files:", len(snap["files"]))
for name in added:
    print(name, snap["files"][name])
