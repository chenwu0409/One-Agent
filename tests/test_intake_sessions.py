from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Event

import pytest
from langchain_core.messages import AIMessage

from apcore import preauth, budget
from apcore.fake import ScriptedChatModel
from apcore.tasks.api_models import CreateIntakeSessionRequest, CreateIntakeAttemptRequest, GapAnswer
from apcore.tasks.intake import IntakeProposal, Gap
from apcore.tasks.intake_sessions import create_session, create_attempt, run_attempt, get_session, get_attempt, stop_attempt, list_attempts
from apcore.tasks.store import TaskStore, Conflict, NotFound


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path/"home"))
    store = TaskStore()
    request = CreateIntakeSessionRequest(client_request_id="session", request_text="  整理销售报告  ")
    session = create_session(store, request)
    grant = preauth.register(scope=["model.m27"], max_calls=10,
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(), source="offline interpretation test")
    return store, session, grant, request


def model(ask=False):
    proposal = IntakeProposal(objective="整理报告", constraints=("仅提供资料",), criteria=("金额核对",),
        gaps=(Gap(question="报告用哪种币种？", strategy="ask", impact="high", reversible=False),) if ask else ())
    return ScriptedChatModel(script=[AIMessage(content=proposal.model_dump_json())])


def queued(setup, key="attempt", answers=()):
    store, session, grant, _ = setup
    request = CreateIntakeAttemptRequest(client_request_id=key, expected_version=get_session(store, session.session_id).version,
        preauth_id=grant.id, model_key="m27", answers=answers)
    return create_attempt(store, session.session_id, request, actor="owner"), request


def test_queue_is_persistent_and_dispatch_is_exactly_once(setup):
    store, session, grant, request = setup
    assert create_session(store, request) == session
    ticket, body = queued(setup)
    assert not store.list_tasks().items
    assert create_attempt(store, session.session_id, body, actor="owner") == ticket
    scripted = model()
    reopened = TaskStore()
    completed = run_attempt(reopened, ticket.attempt_id, model_factory=lambda key:scripted)
    assert completed.status == "recorded" and completed.draft_id and scripted.cursor == 1
    assert run_attempt(TaskStore(), ticket.attempt_id, model_factory=lambda key:scripted) == completed
    assert scripted.cursor == 1 and preauth.get(grant.id).calls_used == 1
    with pytest.raises(NotFound):
        store.get_task(session.reserved_task_id)
    task = store.confirm_draft(completed.draft_id, "报告", "confirm")
    assert task.task_id == session.reserved_task_id
    assert get_session(store, session.session_id).confirmed_task_id == task.task_id
    assert any(event.kind == "intake.dispatch_claimed" for event in store.events(task.task_id))
    with pytest.raises(Conflict):
        queued(setup, key="after-confirm")


def test_clarification_preserves_original_question_answer_and_budget(setup):
    store, session, grant, _ = setup
    first, _ = queued(setup)
    result = run_attempt(store, first.attempt_id, model_factory=lambda key:model(ask=True))
    assert store.get_draft(result.draft_id).result.status == "needs_decision"
    with pytest.raises(Conflict):
        store.confirm_draft(result.draft_id, "报告", "premature")
    budget.record(session.reserved_task_id, cost_cny=0.4, input_tokens=10)
    next_ticket, _ = queued(setup, "answer", (GapAnswer(gap_index=0, answer="人民币"),))
    next_attempt = get_attempt(store, next_ticket.attempt_id)
    answer, = next_attempt.clarifications
    assert answer.question == "报告用哪种币种？" and answer.answer == "人民币" and answer.actor == "owner"
    assert answer.source_draft_id == result.draft_id
    assert next_attempt.sources[-1].excerpt == "问题：报告用哪种币种？\n用户补充：人民币"
    class RecordingModel(ScriptedChatModel):
        observed: list[str] = []
        def _generate(self, messages, **kwargs):
            self.observed.append(str(messages[-1].content))
            return super()._generate(messages, **kwargs)
    scripted = RecordingModel(script=model().script)
    final = run_attempt(store, next_ticket.attempt_id, model_factory=lambda key:scripted)
    assert "人民币" in scripted.observed[0] and "整理销售报告" in scripted.observed[0]
    task = store.confirm_draft(final.draft_id, "报告", "confirm")
    revision = store.get_revision(task.current_revision_id)
    assert revision.request_text == "  整理销售报告  "
    assert "人民币" in revision.source_refs[-1].excerpt
    assert task.task_id == session.reserved_task_id and budget.snapshot(task.task_id)["spent"]["cost_cny"] == 0.4


def test_unfinished_and_forged_answers_are_rejected_without_extra_attempt(setup):
    store, session, _, _ = setup
    first, request = queued(setup)
    with pytest.raises(Conflict):
        queued(setup, "concurrent")
    result = run_attempt(store, first.attempt_id, model_factory=lambda key:model(True))
    for answers in [(GapAnswer(gap_index=1, answer="invalid"),),
                    (GapAnswer(gap_index=0, answer="a"), GapAnswer(gap_index=0, answer="b"))]:
        with pytest.raises(ValueError, match="indices"):
            queued(setup, "invalid", answers)
    assert len(list_attempts(store, session.session_id)) == 1
    with pytest.raises(Conflict):
        create_attempt(store, session.session_id, request.model_copy(update={"dry":True}), actor="owner")


def test_old_draft_cannot_confirm_after_new_interpretation(setup):
    store, session, _, _ = setup
    first, _ = queued(setup)
    old = run_attempt(store, first.attempt_id, model_factory=lambda key:model())
    second, _ = queued(setup, "new")
    with pytest.raises(Conflict):
        store.confirm_draft(old.draft_id, "旧草案", "old")
    current = run_attempt(store, second.attempt_id, model_factory=lambda key:model())
    assert store.confirm_draft(current.draft_id, "新草案", "new").task_id == session.reserved_task_id


def test_concurrent_execute_and_cancel_do_not_publish_late_result(setup):
    store, session, grant, _ = setup
    ticket, _ = queued(setup)
    entered, release = Event(), Event()
    class SlowModel(ScriptedChatModel):
        def _generate(self, messages, **kwargs):
            entered.set()
            assert release.wait(5)
            return super()._generate(messages, **kwargs)
    scripted = SlowModel(script=model().script)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(run_attempt, store, ticket.attempt_id, model_factory=lambda key:scripted)
        assert entered.wait(5)
        assert run_attempt(store, ticket.attempt_id, model_factory=lambda key:pytest.fail("duplicate model dispatch")).status == "running"
        assert stop_attempt(store, ticket.attempt_id).status == "canceled"
        release.set()
        assert future.result(timeout=5).status == "canceled"
    assert scripted.cursor == 1 and preauth.get(grant.id).calls_used == 1
    with store._connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM intake_drafts").fetchone()[0] == 0


def test_claimed_crash_is_not_reissued_after_restart(setup, monkeypatch):
    import apcore.tasks.intake_sessions as module
    store, _, _, _ = setup
    ticket, _ = queued(setup)
    scripted = model()
    def crashed(*args, **kwargs):
        raise SystemExit("simulated interpreter process loss")
    monkeypatch.setattr(module, "interpret", crashed)
    with pytest.raises(SystemExit):
        run_attempt(store, ticket.attempt_id, model_factory=lambda key:scripted)
    result = run_attempt(TaskStore(), ticket.attempt_id, model_factory=lambda key:pytest.fail("unsafe replay"))
    assert result.dispatch_claimed and result.status == "running" and scripted.cursor == 0


def test_missing_model_authority_never_invokes_model(setup):
    store, session, _, _ = setup
    ticket = create_attempt(store, session.session_id, CreateIntakeAttemptRequest(client_request_id="no-auth",
        expected_version=1, preauth_id="missing", model_key="m27"), actor="owner")
    scripted = model()
    result = run_attempt(store, ticket.attempt_id, model_factory=lambda key:scripted)
    assert scripted.cursor == 0 and result.status == "recorded"
    draft = store.get_draft(result.draft_id)
    assert draft.result.status == "unknown" and draft.result.proposal is None


def test_default_model_change_does_not_change_a_replayed_request(setup, monkeypatch):
    from types import SimpleNamespace
    from apcore import settings
    store, session, grant, _ = setup
    body = CreateIntakeAttemptRequest(client_request_id="default-model", expected_version=1, preauth_id=grant.id)
    original = create_attempt(store, session.session_id, body, actor="owner")
    original_model = get_attempt(store, original.attempt_id).model_key
    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(ap_default_model="not-registered"))
    assert create_attempt(store, session.session_id, body, actor="owner") == original
    assert get_attempt(store, original.attempt_id).model_key == original_model


def test_two_confirmations_cannot_create_two_tasks_for_one_session(setup):
    store, session, _, _ = setup
    ticket, _ = queued(setup)
    completed = run_attempt(store, ticket.attempt_id, model_factory=lambda key:model())
    def confirm(key):
        try:
            return store.confirm_draft(completed.draft_id, "报告", key).task_id
        except Conflict:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(confirm, ["first", "second"]))
    assert results.count(None) == 1
    assert {result for result in results if result} == {session.reserved_task_id}
    assert len(store.list_tasks().items) == 1


def test_schema10_upgrade_and_snapshot_preserve_task_and_intake_identities(tmp_path):
    import sqlite3
    from apcore.tasks.models import RevisionSpec
    path = tmp_path/"runtime.sqlite"
    store = TaskStore(path)
    spec = RevisionSpec(request_text="旧原话", objective="旧目标", criteria=("旧判据",))
    task = store.create_task("旧委托", spec, client_request_id="old-create")
    # Reconstruct the exact pre-intake table shape in an isolated fixture.
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TABLE intake_attempts")
        conn.execute("DROP TABLE intake_sessions")
        conn.execute("PRAGMA user_version=10")
        old_records = conn.execute("SELECT * FROM records ORDER BY id").fetchall()
        old_events = conn.execute("SELECT * FROM events ORDER BY sequence").fetchall()
    upgraded = TaskStore(path)
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 11
        assert conn.execute("SELECT * FROM records ORDER BY id").fetchall() == old_records
        assert conn.execute("SELECT * FROM events ORDER BY sequence").fetchall() == old_events
    assert upgraded.create_task("旧委托", spec, client_request_id="old-create") == task
    session = create_session(upgraded, CreateIntakeSessionRequest(client_request_id="session", request_text="新委托"))
    ticket = create_attempt(upgraded, session.session_id, CreateIntakeAttemptRequest(client_request_id="attempt",
        expected_version=1, preauth_id="not-dispatched", model_key="m27"), actor="owner")
    snapshot = tmp_path/"snapshot.sqlite"
    upgraded.snapshot(snapshot)
    restored = TaskStore(snapshot)
    assert restored.get_task(task.task_id) == task
    assert get_session(restored, session.session_id) == get_session(upgraded, session.session_id)
    assert get_attempt(restored, ticket.attempt_id).status == "pending"
    assert not get_attempt(restored, ticket.attempt_id).dispatch_claimed
    with pytest.raises(NotFound):
        restored.get_task(session.reserved_task_id)


def test_budget_refusal_during_intake_means_no_model_call(setup, monkeypatch):
    store, session, grant, _ = setup
    ticket, _ = queued(setup)
    checked = []
    def denied(task_id):
        checked.append(task_id)
        return {"allowed":False}
    monkeypatch.setattr(budget, "check", denied)
    scripted = model()
    completed = run_attempt(store, ticket.attempt_id, model_factory=lambda key:scripted)
    assert checked == [session.reserved_task_id] and scripted.cursor == 0
    assert store.get_draft(completed.draft_id).result.detail == "budget_exhausted"
    assert preauth.get(grant.id).calls_used == 0
