from datetime import datetime, timedelta, timezone

import pytest
from starlette.testclient import TestClient

from apcore import projects, preauth
from apcore.api import app
from apcore.sdk.client import ApcoreClient, LocalClient
from apcore.tasks.api_models import ConfirmDraftRequest, CreateRunRequest, ExecuteRunRequest
from apcore.tasks.intake import IntakeResult, IntakeProposal
from apcore.tasks.store import TaskStore


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path/"home"))
    root = tmp_path/"project"
    root.mkdir()
    (root/"README.md").write_text("offline project", encoding="utf-8")
    project = projects.create_project(name="test", root=str(root))
    draft = TaskStore().save_draft(IntakeResult(request_text="读取项目说明", status="draft", detail="proposal",
        proposal=IntakeProposal(objective="理解项目", constraints=(), criteria=("读取实际文件",), gaps=())))
    return draft, project


def test_confirmed_project_task_can_then_explicitly_execute_through_both_sdks(setup):
    draft, project = setup
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        request = ConfirmDraftRequest(client_request_id="confirm", title="说明", project_id=project.id)
        task = remote.confirm_intake_draft(draft.draft_id, request)
        assert task.project_id == project.id
        assert LocalClient().confirm_intake_draft(draft.draft_id, request) == task
        assert not LocalClient().list_task_runs(task.task_id).items
        run = remote.queue_task_run(task.task_id, CreateRunRequest(client_request_id="run", revision_id=task.current_revision_id,
                                                                  executor_version="langchain-v1"))
        grant = preauth.register(scope=["model.m27","tool.read_file.*"], max_calls=3,
            expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(), source="offline project approval")
        result = remote.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=grant.id, model_key="m27", dry=True))
        assert result.status.value == "ended"
        assert len(TaskStore().run_actions(run.run_id)) == 1
        assert LocalClient().get_task(task.task_id).project_id == project.id


def test_missing_or_other_tenant_project_does_not_confirm(setup, tmp_path):
    draft, project = setup
    # An actual foreign ledger entry is not a default-tenant project.
    projects.create_project(name="foreign", root=project.root, project_id="foreign-only", tenant_id="other")
    with TestClient(app) as http:
        path = f"/v3/intake-drafts/{draft.draft_id}/confirm"
        for project_id in ("missing", "foreign-only"):
            assert http.post(path, json={"client_request_id":"confirm", "title":"说明", "project_id":project_id}).status_code == 404
        assert not LocalClient().list_tasks().items


def test_confirmed_retry_survives_project_unregistration_but_execution_is_blocked(setup):
    draft, project = setup
    with TestClient(app) as http:
        path = f"/v3/intake-drafts/{draft.draft_id}/confirm"
        body = {"client_request_id":"confirm", "title":"说明", "project_id":project.id}
        response = http.post(path, json=body)
        assert response.status_code == 201
        task = response.json()
        projects.delete_project(project.id)
        assert http.post(path, json=body).json() == task
        assert http.post(path, json={**body,"project_id":"changed"}).status_code == 409
        run = LocalClient().queue_task_run(task["task_id"], CreateRunRequest(client_request_id="run",
            revision_id=task["current_revision_id"]))
        assert http.post(f"/v3/runs/{run.run_id}/execute", json={"preauth_id":"unused","dry":True}).status_code == 409
        assert not TaskStore().run_actions(run.run_id)


def test_old_unbound_request_and_explicit_null_keep_original_idempotency(setup):
    draft, project = setup
    with TestClient(app) as http:
        path = f"/v3/intake-drafts/{draft.draft_id}/confirm"
        body = {"client_request_id":"confirm", "title":"说明"}
        original = http.post(path, json=body)
        assert original.status_code == 201 and original.json()["project_id"] is None
        assert http.post(path, json={**body,"project_id":None}).json() == original.json()
        assert http.post(path, json={**body,"project_id":project.id}).status_code == 409
        assert len(LocalClient().list_tasks().items) == 1
