from datetime import datetime, timedelta, timezone

import pytest
from starlette.testclient import TestClient

from apcore import preauth, projects, contract
from apcore.api import app
from apcore.sdk.client import ApcoreClient, LocalClient
from apcore.tasks.api_models import CreateIntakeSessionRequest, CreateIntakeAttemptRequest, GapAnswer, ConfirmDraftRequest
from apcore.tasks import service
from apcore.tasks.store import TaskStore
from apcore.tenancy import Identity, TenantError
from apcore.service import ServiceError


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path/"home"))
    root = tmp_path/"project"
    root.mkdir()
    project = projects.create_project(name="test", root=str(root))
    grant = preauth.register(scope=["model.m27"], max_calls=5,
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(), source="offline interpretation approval")
    return project, grant


def test_http_and_two_sdk_roundtrip_original_request_clarification_and_confirmation(setup):
    project, grant = setup
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        session = remote.create_intake_session(CreateIntakeSessionRequest(client_request_id="session", request_text="原话保留",
                                                                        project_id=project.id))
        assert LocalClient().get_intake_session(session.session_id) == session
        first_request = CreateIntakeAttemptRequest(client_request_id="first", expected_version=1,
            preauth_id=grant.id, model_key="m27", dry=True)
        ticket = remote.create_intake_attempt(session.session_id, first_request)
        assert LocalClient().create_intake_attempt(session.session_id, first_request) == ticket
        assert preauth.get(grant.id).calls_used == 0
        assert http.post(f"/v3/intake-attempts/{ticket.attempt_id}/execute", json={"model_key":"bypass"}).status_code == 422
        first = remote.execute_intake_attempt(ticket.attempt_id)
        assert first.status == "recorded" and first.draft_id
        assert LocalClient().execute_intake_attempt(ticket.attempt_id) == first
        assert preauth.get(grant.id).calls_used == 1
        assert LocalClient().get_intake_draft(first.draft_id).result.status == "needs_decision"
        assert http.post(f"/v3/intake-drafts/{first.draft_id}/confirm", json={"client_request_id":"early","title":"draft","project_id":project.id}).status_code == 409
        current = remote.get_intake_session(session.session_id)
        second = remote.create_intake_attempt(session.session_id, CreateIntakeAttemptRequest(client_request_id="answer",
            expected_version=current.version, preauth_id=grant.id, model_key="m27", dry=True,
            answers=(GapAnswer(gap_index=0, answer="仅演练流程，真实要求另行确认"),)))
        result = remote.execute_intake_attempt(second.attempt_id)
        assert result.status == "recorded"
        assert remote.get_intake_attempt(second.attempt_id) == LocalClient().get_intake_attempt(second.attempt_id)
        assert len(remote.list_intake_attempts(session.session_id)) == 2
        assert remote.list_intake_attempts(session.session_id) == LocalClient().list_intake_attempts(session.session_id)
        task = remote.confirm_intake_draft(result.draft_id, ConfirmDraftRequest(client_request_id="confirm", title="演练委托", project_id=project.id))
        assert task.task_id == session.reserved_task_id and task.project_id == project.id
        revision = remote.get_task_revision(task.task_id, task.current_revision_id)
        assert revision.request_text == "原话保留" and "仅演练" in revision.source_refs[-1].excerpt
        assert not remote.list_task_runs(task.task_id).items
        assert preauth.get(grant.id).calls_used == 2
        assert LocalClient().get_intake_session(session.session_id).confirmed_task_id == task.task_id


def test_pending_cancel_is_persistent_without_model_call(setup):
    project, grant = setup
    client = LocalClient()
    session = client.create_intake_session(CreateIntakeSessionRequest(client_request_id="session", request_text="test"))
    ticket = client.create_intake_attempt(session.session_id, CreateIntakeAttemptRequest(client_request_id="first",
        expected_version=1, preauth_id=grant.id, model_key="m27", dry=True))
    stopped = client.stop_intake_attempt(ticket.attempt_id)
    assert stopped.status == "canceled"
    assert LocalClient().execute_intake_attempt(ticket.attempt_id) == stopped
    assert preauth.get(grant.id).calls_used == 0 and not TaskStore().list_tasks().items


def test_session_scope_tenant_and_input_identity_cannot_be_overridden(setup):
    project, grant = setup
    reader = Identity(tenant_id="default", principal="reader", scopes=frozenset({contract.SCOPE_READ}))
    other = Identity(tenant_id="other", principal="other", scopes=frozenset(contract.SCOPES))
    request = CreateIntakeSessionRequest(client_request_id="session", request_text="test")
    with pytest.raises(TenantError):
        service.create_intake_session(request, reader)
    session = LocalClient().create_intake_session(request)
    with pytest.raises(ServiceError) as error:
        service.get_intake_session(session.session_id, other)
    assert error.value.code == contract.ERROR_NOT_FOUND
    with TestClient(app) as http:
        bad = request.model_dump(mode="json")
        bad["reserved_task_id"] = "forged"
        assert http.post("/v3/intake-sessions", json=bad).status_code == 422
        bad_attempt = {"client_request_id":"attempt","expected_version":1,"preauth_id":grant.id,"actor":"admin"}
        assert http.post(f"/v3/intake-sessions/{session.session_id}/attempts", json=bad_attempt).status_code == 422


def test_session_listing_paginates_actual_server_records_after_restart(setup):
    client = LocalClient()
    sessions = [client.create_intake_session(CreateIntakeSessionRequest(client_request_id=f"session-{n}", request_text=f"request {n}"))
                for n in range(3)]
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        page = remote.list_intake_sessions(limit=2)
        assert len(page.items) == 2 and page.next_cursor
        last = LocalClient().list_intake_sessions(limit=2, after=page.next_cursor)
        assert len(last.items) == 1 and last.next_cursor is None
        assert {item.session_id for item in (*page.items,*last.items)} == {item.session_id for item in sessions}
        assert http.get("/v3/intake-sessions?limit=0").status_code == 422


def test_console_referenced_scripts_are_actually_served(setup):
    import re
    with TestClient(app) as http:
        page = http.get("/")
        assert page.status_code == 200
        sources = re.findall(r'<script src="([^"]+)"', page.text)
        assert "/static/intake-workbench.js" in sources
        for source in sources:
            response = http.get(source)
            assert response.status_code == 200, source
            assert "javascript" in response.headers["content-type"], source
        assert "const IntakeWorkbench" in http.get("/static/intake-workbench.js").text
