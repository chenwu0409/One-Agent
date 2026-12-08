import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/m3_control_rehearsal.py"
#: The rehearsal has been run more than once. R1 was the first round, taken when
#: the parallel merge did not exist yet; R2 is the round after the merge rules
#: landed. The newest artifact is the one a fresh run must reproduce.
ARTIFACTS = sorted((ROOT / "docs/eval/one-agent-upgrade/M3").glob("M3-CONTROL-REHEARSAL-R*.json"))
ARTIFACT = ARTIFACTS[-1]


def run(out: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--out", str(out)],
        capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr


def test_the_rehearsal_artifact_is_byte_identical_across_runs(tmp_path):
    """A rehearsal artifact whose digest changes every run cannot be checked."""
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    run(first)
    run(second)
    assert hashlib.sha256(first.read_bytes()).hexdigest() == \
        hashlib.sha256(second.read_bytes()).hexdigest()


def test_the_committed_artifact_matches_a_fresh_run(tmp_path):
    fresh = tmp_path / "fresh.json"
    run(fresh)
    assert fresh.read_bytes() == ARTIFACT.read_bytes()


def test_the_rehearsal_spends_no_quota_and_calls_no_model():
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--out", ""],
        capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0
    assert '"quota_used": 0' in result.stdout
    assert '"model_calls": 0' in result.stdout


def test_the_merge_point_is_rehearsed_against_the_product_rule():
    """The merge review point must be reached by the product's own rule.

    Before the merge rules existed this point could not be walked, so it was
    honestly reported as unreachable and its gate stayed "unknown". Now that
    the product implements the rule, the rehearsal has to actually observe it —
    and it still must not report a point it did not reach.
    """
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--out", ""],
        capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0
    assert "merge_conflict_rule" in result.stdout
    assert '"not_observed": []' in result.stdout, result.stdout
    assert '"violated": []' in result.stdout, result.stdout
