"""Negative checks for stale or unreachable development instructions."""
import importlib.util
import json
from pathlib import Path
import shutil

import pytest


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("doc_checker", ROOT / "scripts/check_development_docs.py")
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def test_repository_registry():
    assert checker.check(ROOT) == []


@pytest.fixture
def replica(tmp_path):
    for name in ("DEVELOPMENT.md", "AGENTS.md", "GLOSSARY.md"):
        shutil.copyfile(ROOT / name, tmp_path / name)
    shutil.copytree(ROOT / "docs", tmp_path / "docs")
    return tmp_path


def test_stale_header_is_rejected(replica):
    path = replica / "GLOSSARY.md"
    path.write_text(path.read_text(encoding="utf-8").replace("修订：1.1", "修订：99.0"), encoding="utf-8")
    assert any("DOMAIN-TERMS: header" in e for e in checker.check(replica))


def test_missing_link_is_rejected(replica):
    path = replica / "AGENTS.md"
    with path.open("a", encoding="utf-8") as stream:
        stream.write("\n[broken](missing.md)\n")
    assert any("broken local link" in e for e in checker.check(replica))


def test_duplicate_registry_id_is_rejected(replica):
    path = replica / "DEVELOPMENT.md"
    with path.open("a", encoding="utf-8") as stream:
        stream.write("\n| DOMAIN-TERMS | 1.1 | [terms](GLOSSARY.md) | current |\n")
    assert any("duplicate current entry" in e for e in checker.check(replica))


@pytest.mark.parametrize("doc_id", ["DOMAIN-TERMS", "EXEC-ORDER"])
def test_missing_required_entry_is_rejected(replica, doc_id):
    path = replica / "DEVELOPMENT.md"
    body = path.read_text(encoding="utf-8")
    path.write_text("\n".join(line for line in body.splitlines() if not line.startswith(f"| {doc_id} |")), encoding="utf-8")
    assert f"{doc_id}: missing current entry" in checker.check(replica)


def test_superseded_current_document_is_rejected(replica):
    with (replica / "GLOSSARY.md").open("a", encoding="utf-8") as stream:
        stream.write("\nstatus: superseded\n")
    assert any("superseded document" in e for e in checker.check(replica))


def test_registry_path_cannot_escape_repository(replica):
    path = replica / "DEVELOPMENT.md"
    body = path.read_text(encoding="utf-8").replace(
        "[GLOSSARY](GLOSSARY.md)", "[GLOSSARY](../GLOSSARY.md)"
    )
    path.write_text(body, encoding="utf-8")
    assert any("outside repository" in e for e in checker.check(replica))


def test_task_benchmark_protocol_has_all_goal_and_category_cases():
    catalog = json.loads((ROOT / "docs/eval/one-agent-upgrade/I00/cases.json").read_text(encoding="utf-8"))
    assert catalog["schema_version"] == 1
    cases = catalog["cases"]
    assert len({case["id"] for case in cases}) == len(cases) == 12
    assert {goal for case in cases for goal in case["goals"]} == {f"G{n:02}" for n in range(1, 9)}
    for kind in ("code", "data", "research"):
        for mode in ("normal", "adversarial"):
            assert sum(c["kind"] == kind and c["mode"] == mode for c in cases) == 2
    for case in cases:
        assert case["request"] and case["fixture"] and case["expected"]
