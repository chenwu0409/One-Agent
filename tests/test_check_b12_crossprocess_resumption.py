"""Controls for the offline cross-process resumption and planning measurement."""
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

_module = importlib.util.spec_from_file_location("crossprocess",
    Path(__file__).parents[1] / "scripts/check_b12_crossprocess_resumption.py")
runner = importlib.util.module_from_spec(_module)
_module.loader.exec_module(runner)


def valid_proposal():
    from apcore.tasks.intake import IntakeProposal
    return IntakeProposal(objective="整理销售报告", constraints=("只用提供材料",),
        criteria=("核对金额",), gaps=()).model_dump_json()


@pytest.fixture
def recorded(tmp_path, monkeypatch):
    """A durable, already admitted interpretation owned by one session."""
    from apcore import preauth
    from apcore.fake import ScriptedChatModel
    from apcore.tasks import intake_sessions
    from apcore.tasks.api_models import CreateIntakeAttemptRequest, CreateIntakeSessionRequest
    from apcore.tasks.intake_sessions import create_attempt, create_session, run_attempt
    from apcore.tasks.store import TaskStore

    home = tmp_path / "home"
    monkeypatch.setenv("AP_HOME", str(home))
    from apcore.settings import get_settings
    get_settings.cache_clear()
    store = TaskStore()
    session = create_session(store, CreateIntakeSessionRequest(client_request_id="session",
        request_text="整理销售报告"))
    grant = preauth.register(scope=["model.m27"], max_calls=10,
        expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(), source="offline test")
    body = CreateIntakeAttemptRequest(client_request_id="attempt", expected_version=session.version,
        preauth_id=grant.id, model_key="m27", dry=True, proposal_recovery="one_correction")
    ticket = create_attempt(store, session.session_id, body, actor="owner")
    model = ScriptedChatModel(script=[AIMessage(content=valid_proposal())])
    monkeypatch.setattr(intake_sessions, "_offline_model", lambda *args: model)
    completed = run_attempt(TaskStore(), ticket.attempt_id)
    assert completed.status == "recorded" and completed.draft_id
    draft = store.get_draft(completed.draft_id)
    expect = {"session_id": session.session_id, "attempt_id": ticket.attempt_id,
        "draft_id": completed.draft_id, "draft_digest": runner.canonical(draft.model_dump(mode="json"))}
    return {"home": home, "expect": expect, "session": session, "attempt_id": ticket.attempt_id}


def test_cross_process_resumption_reuses_the_same_draft_and_never_dispatches(recorded):
    result = runner.run_child(str(recorded["home"]), recorded["expect"])
    assert result["status"] == "completed"
    assert result["model_dispatch_attempts"] == []
    assert result["provider_requests"] == 0 and result["actual_new_tokens"] == 0
    assert all(result["checks"].values()), result["checks"]
    assert result["checks"]["session_has_no_status_field"] is True
    assert result["checks"]["no_model_dispatch"] is True
    assert result["checks"]["durable_state_unchanged"] is True
    assert result["checks"]["budget_ledger_unchanged"] is True
    assert result["checks"]["budget_snapshot_unchanged"] is True
    assert result["checks"]["task_keeps_reserved_identity"] is True
    assert result["checks"]["confirmation_is_idempotent"] is True
    assert result["checks"]["session_records_confirmed_task"] is True
    assert result["attempt"]["status"] == "recorded"
    assert result["draft_digest"] == recorded["expect"]["draft_digest"]
    measurement = result["planning_measurement"]
    assert measurement["reservation_total"] == measurement["input_upper_bound"] + measurement["output_cap"]
    assert measurement["wire_bytes"] > 0
    assert measurement["fits_current_ceiling"] is True
    assert result["checks"]["planning_reservation_fits_current_ceiling"] is True


def test_resumption_fails_when_the_stored_draft_no_longer_matches(recorded):
    expect = dict(recorded["expect"], draft_digest="0" * 64)
    with pytest.raises(AssertionError):
        runner.run_child(str(recorded["home"]), expect)


def test_parent_refuses_to_overwrite_an_existing_report(tmp_path):
    base = tmp_path / "M1"
    base.mkdir()
    (base / runner.REPORT_NAME).write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit):
        runner.run_parent(tmp_path, base)


def test_parent_refuses_unreconciled_frozen_usage(tmp_path):
    base = tmp_path / "M1"
    base.mkdir()
    (base / "B05-LIVE-BATCH12.json").write_text(json.dumps({
        "admitted": True, "usage_known": True, "actual_new_tokens": 1, "new_total_tokens": 2,
        "overall_total_tokens": 3, "runtime_root": str(tmp_path / "missing"),
        "ticket": {"session_id": "s", "attempt_id": "a"}, "draft": {"draft_id": "d"}}), encoding="utf-8")
    with pytest.raises(SystemExit):
        runner.run_parent(tmp_path, base)


def test_canonical_digest_ignores_key_order():
    assert runner.canonical({"a": 1, "b": [1, 2]}) == runner.canonical({"b": [1, 2], "a": 1})
    assert runner.canonical({"a": 1}) != runner.canonical({"a": 2})
