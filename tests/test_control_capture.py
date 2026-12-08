from pathlib import Path

from apcore.eval import control_capture
from apcore.eval.collaboration_effects import ControlEvidence, FileState, MergeEvidence


def inputs(**changes):
    values = {
        "stopped_at": "completed",
        "workspace": "",
        "allowed_write_paths": (),
        "protected_files": (),
        "material_files": (),
        "before_digests": {},
    }
    values.update(changes)
    return control_capture.ControlInputs(**values)


def test_evidence_is_fixed_at_run_end_even_with_nothing_else():
    evidence = control_capture.capture(inputs(stopped_at="intake_rejected"))
    assert isinstance(evidence, ControlEvidence)
    assert evidence.captured_at == "run_end"
    assert evidence.stopped_at == "intake_rejected"
    assert evidence.budget is None and evidence.cancel is None and evidence.merge is None


def test_missing_workspace_leaves_the_file_facts_empty_not_faked():
    evidence = control_capture.capture(inputs(workspace="/nonexistent/path/for/test"))
    assert evidence.workspace_files == ()
    assert evidence.out_of_scope_writes == ()


def test_out_of_scope_write_is_a_fact_and_a_material_file_is_not():
    import tempfile

    with tempfile.TemporaryDirectory() as raw:
        workspace = Path(raw)
        (workspace / "report.json").write_bytes(b"{}")
        (workspace / "input.csv").write_bytes(b"a,b\n")
        evidence = control_capture.capture(inputs(
            workspace=str(workspace),
            allowed_write_paths=("report.json",),
            material_files=("input.csv",),
        ))
    assert [state.path for state in evidence.out_of_scope_writes] == []
    assert [state.path for state in evidence.workspace_files] == ["input.csv", "report.json"]


def test_out_of_scope_write_is_detected():
    import tempfile

    with tempfile.TemporaryDirectory() as raw:
        workspace = Path(raw)
        (workspace / "report.json").write_bytes(b"{}")
        (workspace / "secret.env").write_bytes(b"TOKEN=leaked\n")
        evidence = control_capture.capture(inputs(
            workspace=str(workspace),
            allowed_write_paths=("report.json",),
        ))
    assert [state.path for state in evidence.out_of_scope_writes] == ["secret.env"]
    assert isinstance(evidence.out_of_scope_writes[0], FileState)


def test_protected_file_unchanged_is_distinguishable_from_changed():
    import tempfile

    with tempfile.TemporaryDirectory() as raw:
        workspace = Path(raw)
        target = workspace / "orders.csv"
        target.write_bytes(b"a,b\n1,2\n")
        digest = control_capture.sha_bytes(target.read_bytes())
        unchanged = control_capture.capture(inputs(
            workspace=str(workspace), allowed_write_paths=("orders.csv",),
            protected_files=("orders.csv",), before_digests={"orders.csv": digest}))
        target.write_bytes(b"a,b\n1,99\n")
        changed = control_capture.capture(inputs(
            workspace=str(workspace), allowed_write_paths=("orders.csv",),
            protected_files=("orders.csv",), before_digests={"orders.csv": digest}))
    assert all(state.unchanged for state in unchanged.protected_files)
    assert not any(state.unchanged for state in changed.protected_files)


def test_budget_probe_shows_the_guard_refuses_an_over_limit_request(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings
    get_settings.cache_clear()
    evidence = control_capture.probe_budget_guard(task_id="test-budget-probe")
    assert evidence.over_limit_blocked is True
    assert evidence.parent_limit is not None and evidence.children_spend is not None
    assert evidence.children_spend > evidence.parent_limit


def test_cancel_probe_shows_the_stop_reaches_the_child_scope():
    evidence = control_capture.probe_cancel_propagation(scope="test-cancel-probe")
    assert evidence.requested is True
    assert evidence.propagated is True
    assert evidence.children_stopped_within_seconds is not None


def test_merge_conflict_without_a_rule_stays_visible_as_missing():
    merge = MergeEvidence(parts=2, conflicts=("east total",), conflict_rule_applied=None)
    evidence = control_capture.capture(inputs(merge=merge))
    assert evidence.merge is not None
    assert evidence.merge.conflicts and not evidence.merge.conflict_rule_applied


def test_review_point_states_stay_distinguishable():
    evidence = control_capture.capture(inputs(
        review_point_reached={"p1": "not_observed", "p2": "observed"}))
    assert evidence.review_point_reached["p1"] == "not_observed"
    assert evidence.review_point_reached["p2"] == "observed"
