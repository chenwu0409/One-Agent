from datetime import datetime, timedelta, timezone

import pytest
from starlette.testclient import TestClient

from apcore import preauth, projects
from apcore.api import app
from apcore.sdk.client import ApcoreClient, LocalClient
from apcore.tasks.api_models import CreateTaskRequest, CreateRunRequest, ExecuteRunRequest
from apcore.tasks.models import RevisionSpec
from apcore.tasks.store import TaskStore
from apcore.tenancy import tenant_scope


@pytest.fixture
def task(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path/"home"))
    root = tmp_path/"project"
    root.mkdir()
    (root/"README.md").write_text("offline project", encoding="utf-8")
    with tenant_scope("default"):
        project = projects.create_project(name="test", root=str(root))
    return LocalClient().create_task(CreateTaskRequest(client_request_id="task", title="test", project_id=project.id,
        spec=RevisionSpec(request_text="read README", objective="understand project", criteria=("read actual file",))))


def test_default_and_explicit_same_version_replay_but_switch_conflicts(task):
    with TestClient(app) as http:
        path = f"/v3/tasks/{task.task_id}/runs"
        body = {"client_request_id":"run", "revision_id":task.current_revision_id}
        original = http.post(path, json=body)
        assert original.status_code == 202 and original.json()["executor_version"] == "legacy-v1"
        assert http.post(path, json={**body,"executor_version":"legacy-v1"}).json() == original.json()
        assert http.post(path, json={**body,"executor_version":None}).json() == original.json()
        assert http.post(path, json={**body,"executor_version":"langchain-v1"}).status_code == 409


def test_invalid_versions_and_plan_binding_never_queue(task):
    with TestClient(app) as http:
        path = f"/v3/tasks/{task.task_id}/runs"
        body = {"client_request_id":"run", "revision_id":task.current_revision_id}
        assert http.post(path, json={**body,"executor_version":"untrusted"}).status_code == 422
        assert http.post(path, json={**body,"executor_version":"plan-v1"}).status_code == 409
        assert http.post(path, json={**body,"executor_version":"langchain-v1","plan_id":"missing"}).status_code == 409
        assert not LocalClient().list_task_runs(task.task_id).items


def test_explicit_public_official_execution_persists_and_cannot_use_legacy_resume(task):
    grant = preauth.register(scope=["model.m27","tool.read_file.*"], max_calls=3,
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(), source="offline test approval")
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        run = remote.queue_task_run(task.task_id, CreateRunRequest(client_request_id="official", revision_id=task.current_revision_id,
                                                                  executor_version="langchain-v1"))
        assert run.executor_version == "langchain-v1" and run.execution_config is None
        result = remote.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=grant.id, model_key="m27", dry=True))
        assert result.status.value == "ended"
        assert LocalClient().get_task_run(run.run_id) == result
        assert len(TaskStore().run_actions(run.run_id)) == 1
        assert preauth.get(grant.id).calls_used == 3
        assert http.post(f"/v3/runs/{run.run_id}/execute", json={"preauth_id":grant.id,"dry":True}).status_code == 409
        assert http.post("/v1/runs", json={"task":"bypass","thread_id":result.checkpoint_key,"dry":True}).status_code == 409
        assert http.post(f"/v1/runs/{result.checkpoint_key}/resume").status_code == 409
        assert http.post(f"/v3/runs/{run.run_id}/resume", json={"client_request_id":"resume","expected_version":result.version}).status_code == 409
        assert preauth.get(grant.id).calls_used == 3
