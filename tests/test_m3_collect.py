import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def run_file():
    return {
        "case_id": "M2-CODE-02",
        "contrast": "A",
        "repeat": 1,
        "run_id": "r-1",
        "recorded_at": "2026-12-08T00:00:00+08:00",
        "digests": {"case_set": "0" * 64, "protocol": "0" * 64,
                    "config": "0" * 64, "materials": "0" * 64},
        "outcome": {"criteria": [{"id": "c1", "status": "passed", "reason": ""}],
                    "quality": "passed"},
        "metrics": {"wall_clock_seconds": 8.0, "input_tokens": 500,
                    "output_tokens": 500, "total_tokens": 1000},
        "human_burden": {"seconds": 80.0, "measured_by": "authorized_agent",
                         "both_sides_delivered": True, "note": ""},
        "capability_selection": [{"capability": "cap-a", "version": "1.0",
                                  "availability_check": "passed",
                                  "chosen_because": "only capability for this input",
                                  "rejected": [], "fallback": "", "fallback_used": False}],
        "stopped_at": "completed",
        "artifacts": [],
    }


def write_run(directory: Path, name: str, doc: dict) -> Path:
    path = directory / name
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return path


def test_control_evidence_is_fixed_at_run_end(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "m3_collect", ROOT / "scripts/m3_collect.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    path = write_run(tmp_path, "run.json", run_file())
    record = module.record_from_run(path)
    assert record.control_evidence.captured_at == "run_end"
    assert record.control_evidence.stopped_at == "completed"


def test_a_run_without_its_stage_is_refused(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "m3_collect", ROOT / "scripts/m3_collect.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    doc = {key: value for key, value in run_file().items() if key != "stopped_at"}
    path = write_run(tmp_path, "no-stage.json", doc)
    with pytest.raises(ValueError):
        module.record_from_run(path)


def test_the_collect_script_refuses_a_run_whose_quality_contradicts_its_criteria(tmp_path):
    doc = run_file()
    doc["outcome"]["criteria"][0]["status"] = "failed"
    write_run(tmp_path, "broken.json", doc)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/m3_collect.py"), "--runs", str(tmp_path)],
        capture_output=True, text=True, encoding="utf-8")
    assert result.returncode != 0


def test_the_collect_script_self_test_passes():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/m3_collect.py"), "--self-test"],
        capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0
    assert "自检完成：通过" in result.stdout
