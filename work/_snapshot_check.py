import hashlib, json
from pathlib import Path
root = Path(r"F:\projects\oneagent")
snap = json.loads((root/"docs/eval/one-agent-upgrade/M1/B05-FILES.json").read_text(encoding="utf-8"))
stale, missing = [], []
for name, digest in snap["files"].items():
    p = root/name
    if not p.exists():
        missing.append(name); continue
    actual = hashlib.sha256(p.read_bytes()).hexdigest()
    if actual != digest:
        stale.append((name, digest, actual))
print(json.dumps({"total": len(snap["files"]), "stale": [s[0] for s in stale], "missing": missing}, ensure_ascii=False, indent=2))
for name, _, _ in stale:
    print("STALE", name)
