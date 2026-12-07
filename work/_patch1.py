from pathlib import Path
p = Path("scripts/check_b12_crossprocess_resumption.py")
text = p.read_text(encoding="utf-8")
old = """def file_digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()"""
new = """def file_digest(path):
    target = Path(path)
    if not target.exists():
        return None
    return hashlib.sha256(target.read_bytes()).hexdigest()"""
assert old in text
p.write_text(text.replace(old, new), encoding="utf-8")
print("patched")
