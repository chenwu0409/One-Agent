"""Check current development document registry without importing the product."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


REQUIRED = {
    "DEV-ROOT", "TARGET-MAP", "IMPLEMENTATION", "DOMAIN-TERMS",
    "CONTRACT-RULES", "ACCEPTANCE", "TECH-CONSTRAINTS", "EXEC-ORDER",
}
ROW = re.compile(r"^\| ([A-Z][A-Z-]+) \| (\d+\.\d+) \| (.*?) \|", re.M)
HEADER = re.compile(r"文档 ID：([A-Z-]+)｜(?:规约版本|修订)：(\d+\.\d+)｜")
LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def check(root: Path) -> list[str]:
    """Return localized static diagnostics; an empty list is not semantic approval."""
    root = root.resolve()
    errors: list[str] = []
    entry = root / "DEVELOPMENT.md"
    if not entry.is_file():
        return ["DEVELOPMENT.md: missing entry"]
    body = entry.read_text(encoding="utf-8-sig")
    rows = ROW.findall(body)
    seen: set[str] = set()
    documents = {entry, root / "AGENTS.md"}
    for doc_id, revision, cell in rows:
        if doc_id in seen:
            errors.append(f"{doc_id}: duplicate current entry")
        seen.add(doc_id)
        target = LINK.search(cell)
        path = entry if doc_id == "DEV-ROOT" else root / (target.group(1) if target else "")
        path = path.resolve()
        if not path.is_relative_to(root) or not path.is_file():
            errors.append(f"{doc_id}: missing or outside repository: {cell}")
            continue
        documents.add(path)
        text = path.read_text(encoding="utf-8-sig")
        header = HEADER.search(text)
        if not header or header.groups() != (doc_id, revision):
            errors.append(f"{doc_id}: header does not match revision {revision}")
        if re.search(r"(?im)^.*(?:状态|status)\s*[:：]\s*superseded", text):
            errors.append(f"{doc_id}: current entry points to superseded document")
    for doc_id in sorted(REQUIRED - seen):
        errors.append(f"{doc_id}: missing current entry")
    for path in sorted(documents):
        if not path.is_file():
            errors.append(f"{path.name}: missing document")
            continue
        for link in LINK.findall(path.read_text(encoding="utf-8-sig")):
            url = urlsplit(link)
            if url.scheme or url.netloc or not url.path.endswith(".md"):
                continue
            target = (path.parent / unquote(url.path)).resolve()
            if not target.is_relative_to(root) or not target.is_file():
                errors.append(f"{path.relative_to(root)}: broken local link {link}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    errors = check(args.root)
    print("\n".join(errors) if errors else "Development document registry: PASS")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
