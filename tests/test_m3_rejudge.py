"""M3 段 3 收口：重判、工作区清理与逐条落盘的回归。

这三样东西守住的是同一件事：**修正读数，不重跑、不重抽样，也不把台架自己的痕迹
算到被测对象头上**。

1. **重判不重跑**：重判只重读一遍跑完的产物，不调模型、不耗额度、不重新发起语义评审。
2. **只清自己的痕迹**：字节码缓存只删与本机解释器同标签的，别人写的保留并披露。
3. **缺测写 null**：没测到的核对时间写 null，不写 0。
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_script(name: str):
    sys_path = str(ROOT / "scripts")
    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_hygiene_script_only_removes_our_own_bytecode(tmp_path):
    """同标签的清掉，别人的（例如官方侧用系统 Python 写的）保留。"""
    script = load_script("m3_workspace_hygiene")

    ours = tmp_path / "case-A" / "__pycache__" / f"discount.{script.LOCAL_TAG}.pyc"
    theirs = tmp_path / "case-A" / "__pycache__" / "discount.cpython-999.pyc"
    for path in (ours, theirs):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"cache")

    entries = script.scan(tmp_path, remove=True)

    assert not ours.exists(), "本机解释器写的缓存应当被清掉"
    assert theirs.exists(), "不是本机解释器写的缓存不该被动"
    actions = {item["path"]: item["action"] for item in entries}
    assert actions[f"case-A/__pycache__/discount.{script.LOCAL_TAG}.pyc"] == "removed"
    assert actions["case-A/__pycache__/discount.cpython-999.pyc"] == "kept"


def test_the_hygiene_script_leaves_everything_else_alone(tmp_path):
    """除了字节码缓存，别的文件一个都不动——材料与产物不是台架的痕迹。"""
    script = load_script("m3_workspace_hygiene")

    keep = tmp_path / "case-A" / "sales-report.json"
    keep.parent.mkdir(parents=True, exist_ok=True)
    keep.write_bytes(b"{}")
    script.scan(tmp_path, remove=True)

    assert keep.exists()
    assert keep.read_bytes() == b"{}"


def test_the_hygiene_script_dry_run_changes_nothing(tmp_path):
    """只看不动的时候，一个文件都不许少。"""
    script = load_script("m3_workspace_hygiene")

    cache = tmp_path / "case-A" / "__pycache__" / f"discount.{script.LOCAL_TAG}.pyc"
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(b"cache")

    entries = script.scan(tmp_path, remove=False)

    assert cache.exists()
    # dry-run 的动作栏说的是"会清掉"，不是"已经清掉"——不能把两者混为一谈。
    assert [item["action"] for item in entries] == ["would_remove"]


def test_the_collector_can_write_one_file_per_record(tmp_path):
    """逐条落盘：每条记录一个文件，文件名说清是哪个案例的哪个对比对象。"""
    script = load_script("m3_collect")

    good = {
        "case_id": "M2-CODE-02", "contrast": "A", "repeat": 1,
        "run_id": "r-1", "recorded_at": "2026-12-08T00:00:00+08:00",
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
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / "run.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")

    out_dir = tmp_path / "records"
    sys.argv = ["m3_collect", "--runs", str(runs), "--out-dir", str(out_dir)]
    assert script.main() == 0

    written = sorted(path.name for path in out_dir.glob("*.json"))
    assert written == ["M2-CODE-02-A.json"]
    doc = json.loads((out_dir / "M2-CODE-02-A.json").read_text(encoding="utf-8"))
    assert doc["case_id"] == "M2-CODE-02"
    assert doc["contrast"] == "A"


def test_the_record_file_name_says_which_repeat_it_is():
    """重复次数不为 1 时文件名要带上轮次，避免同名互相覆盖。"""
    script = load_script("m3_collect")

    class _Record:
        case_id = "M2-CODE-02"
        contrast = "A"
        repeat = 1

    assert script.record_file_name(_Record()) == "M2-CODE-02-A.json"

    class _Second(_Record):
        repeat = 2

    assert script.record_file_name(_Second()) == "M2-CODE-02-A-r2.json"


def test_the_rejudge_script_never_reruns_a_side(tmp_path, monkeypatch):
    """重判只重读跑完的产物：不调模型、不耗额度、不重新发起语义评审。"""
    script = load_script("m3_rejudge")

    called = {"judge": 0}

    def fake_judge(case_id, brief, workspace):
        called["judge"] += 1
        return {"criteria": [{"id": "c1", "status": "passed", "reason": ""}],
                "quality": "passed", "seconds": 1.5}

    def fake_run(*args, **kwargs):
        raise AssertionError("重判不许重跑任何一侧")

    monkeypatch.setattr(script.m3_judge, "judge", fake_judge)
    monkeypatch.setattr(script.m3_run_case, "run_case", fake_run)

    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "discount.py").write_text("x = 1\n", encoding="utf-8")

    doc = {
        "case_id": "M2-CODE-02", "contrast": "A", "repeat": 1, "run_id": "r-1",
        "recorded_at": "2026-12-08T00:00:00+08:00",
        "digests": {"case_set": "0" * 64, "protocol": "0" * 64,
                    "config": "0" * 64, "materials": "0" * 64},
        "outcome": {"criteria": [], "quality": "passed"},
        "metrics": {"wall_clock_seconds": 1.0, "input_tokens": 1,
                    "output_tokens": 1, "total_tokens": 2},
        "human_burden": {"seconds": 0.0, "measured_by": "authorized_agent",
                         "both_sides_delivered": True, "note": ""},
        "capability_selection": [], "stopped_at": "completed", "artifacts": [],
        "workspace": str(workspace),
    }
    source = tmp_path / "M2-CODE-02-A.json"
    source.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    out_dir = tmp_path / "fixed"
    rehearsal = {"review_points": []}
    summary = script.rejudge_one(source, out_dir, rehearsal)

    assert called["judge"] == 1, "重判只重读一遍跑完的产物"
    assert summary["quality"] == "passed"
    fixed = json.loads((out_dir / "M2-CODE-02-A.json").read_text(encoding="utf-8"))
    assert fixed["correction"]["reused_run"] is True
    assert fixed["correction"]["rerun_of_the_side"] is False
    assert fixed["correction"]["resampled"] is False


def test_the_rejudge_script_writes_null_for_a_measurement_it_never_took(tmp_path, monkeypatch):
    """没测到的核对时间写 null，不写 0——0 是"核对不花时间"，那是另一回事。"""
    script = load_script("m3_rejudge")

    def fake_judge(case_id, brief, workspace):
        return {"criteria": [{"id": "c1", "status": "passed", "reason": ""}],
                "quality": "passed", "seconds": None}

    monkeypatch.setattr(script.m3_judge, "judge", fake_judge)
    monkeypatch.setattr(script.m3_run_case, "review_points", lambda *a, **k: {})

    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "discount.py").write_text("x = 1\n", encoding="utf-8")

    doc = {
        "case_id": "M2-CODE-02", "contrast": "A", "repeat": 1, "run_id": "r-1",
        "recorded_at": "2026-12-08T00:00:00+08:00",
        "digests": {"case_set": "0" * 64, "protocol": "0" * 64,
                    "config": "0" * 64, "materials": "0" * 64},
        "outcome": {"criteria": [], "quality": "passed"},
        "metrics": {"wall_clock_seconds": 1.0, "input_tokens": 1,
                    "output_tokens": 1, "total_tokens": 2},
        "human_burden": {"seconds": 0, "measured_by": "authorized_agent",
                         "both_sides_delivered": True, "note": ""},
        "capability_selection": [], "stopped_at": "completed", "artifacts": [],
        "workspace": str(workspace),
    }
    source = tmp_path / "M2-CODE-02-A.json"
    source.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    out_dir = tmp_path / "fixed"
    script.rejudge_one(source, out_dir, {"review_points": []})

    fixed = json.loads((out_dir / "M2-CODE-02-A.json").read_text(encoding="utf-8"))
    assert fixed["human_burden"]["seconds"] is None
    assert "null" in fixed["human_burden"]["note"]
