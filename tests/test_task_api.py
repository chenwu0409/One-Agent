import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.sdk.client import ApcoreClient, LocalClient
from apcore.tasks.api_models import CreateTaskRequest, ReviseTaskRequest
from apcore.tasks.models import RevisionSpec
from apcore.tasks import service
from apcore.tenancy import Identity, TenantError
from apcore.service import ServiceError


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))


def request(key="create-1", title="委托"):
    return CreateTaskRequest(client_request_id=key, title=title,
        spec=RevisionSpec(request_text="用户原话", objective="目标", criteria=("检查实际对象",)))


def test_local_create_replay_revision_and_restart():
    client = LocalClient()
    task = client.create_task(request())
    assert client.create_task(request()) == task
    edit = ReviseTaskRequest(client_request_id="edit-1", expected_revision_id=task.current_revision_id, spec=request().spec)
    revision = client.revise_task(task.task_id, edit)
    assert LocalClient().revise_task(task.task_id, edit) == revision
    assert LocalClient().get_task(task.task_id).version == 2
    with pytest.raises(ServiceError) as exc:
        client.create_task(request(title="不同内容"))
    assert getattr(exc.value, "code", None) == contract.ERROR_CONFLICT


def test_service_enforces_scopes_and_isolation():
    task = LocalClient().create_task(request())
    reader = Identity(tenant_id="default", principal="reader", scopes=frozenset({contract.SCOPE_READ}))
    with pytest.raises(TenantError):
        service.create_task(request(), reader)
    other = Identity(tenant_id="other", principal="reader", scopes=frozenset({contract.SCOPE_READ}))
    with pytest.raises(ServiceError) as exc:
        service.get_task(task.task_id, other)
    assert getattr(exc.value, "code", None) == contract.ERROR_NOT_FOUND


def test_http_and_sdk_share_schema_and_conflicts():
    with TestClient(app) as http:
        client = ApcoreClient(base_url="http://testserver", client=http)
        task = client.create_task(request())
        assert client.get_task(task.task_id) == task
        assert http.post("/v3/tasks", json=request(title="不同").model_dump(mode="json")).status_code == 409
        invalid = request("invalid").model_dump(mode="json")
        invalid["tenant_id"] = "spoofed"
        assert http.post("/v3/tasks", json=invalid).status_code == 422
        schema = http.get("/openapi.json").json()
        assert schema["paths"]["/v3/tasks"]["post"]["operationId"] == "createTask"


def test_cross_task_revision_and_stale_update_are_rejected():
    owner = Identity(tenant_id="default", principal="owner", scopes=frozenset(contract.SCOPES))
    first = service.create_task(request(), owner)
    second = service.create_task(request("second"), owner)
    with pytest.raises(ServiceError) as exc:
        service.get_revision(second.task_id, first.current_revision_id, owner)
    assert exc.value.code == contract.ERROR_NOT_FOUND
    edit = ReviseTaskRequest(client_request_id="one", expected_revision_id=first.current_revision_id, spec=request().spec)
    service.revise_task(first.task_id, edit, owner)
    with pytest.raises(ServiceError) as exc:
        service.revise_task(first.task_id, edit.model_copy(update={"client_request_id": "two"}), owner)
    assert exc.value.code == contract.ERROR_CONFLICT


def test_http_draft_confirmation_is_explicit_and_idempotent():
    from apcore.tasks.intake import IntakeResult, IntakeProposal
    from apcore.tasks.store import TaskStore
    from apcore.tenancy import tenant_scope

    with tenant_scope("default"):
        draft = TaskStore().save_draft(IntakeResult(request_text="原话", status="draft", detail="proposal",
            proposal=IntakeProposal(objective="目标", constraints=(), criteria=("验收",), gaps=())))
    with TestClient(app) as http:
        assert http.get(f"/v3/intake-drafts/{draft.draft_id}").status_code == 200
        path = f"/v3/intake-drafts/{draft.draft_id}/confirm"
        body = {"title":"任务", "client_request_id":"confirm-one"}
        first = http.post(path, json=body)
        second = http.post(path, json=body)
        assert first.status_code == second.status_code == 201
        assert first.json() == second.json()
        assert http.post(path, json={**body, "client_request_id":"another"}).status_code == 409


def test_queued_run_and_stop_are_persistent_through_http_and_sdk():
    from apcore.tasks.api_models import CreateRunRequest
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        task = remote.create_task(request())
        body = CreateRunRequest(client_request_id="run-one", revision_id=task.current_revision_id)
        run = remote.queue_task_run(task.task_id, body)
        assert run.status.value == "queued"
        assert remote.queue_task_run(task.task_id, body) == run
        assert LocalClient().get_task_run(run.run_id) == run
        stopped = remote.stop_task_run(run.run_id)
        assert stopped.status.value == "stopped"
        assert LocalClient().get_task_run(run.run_id) == stopped
        assert remote.stop_task_run(run.run_id) == stopped


def test_delivery_uses_bound_project_and_persistent_acceptance(tmp_path):
    from apcore import projects
    from apcore.tasks.api_models import AcceptDeliveryRequest, CreateRunRequest
    from apcore.tasks.models import RunStatus
    from apcore.tasks.store import TaskStore
    from apcore.tenancy import tenant_scope
    from apcore.verification.artifacts import CsvSum
    from apcore.verification.delivery import CreateDeliveryRequest, DeliverySpec

    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "sales.csv").write_text("amount\n10\n20.5\n", encoding="utf-8")
    with tenant_scope("default"):
        project = projects.create_project(name="temporary", root=str(project_root))
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        task = remote.create_task(request().model_copy(update={"project_id":project.id}))
        run = remote.queue_task_run(task.task_id, CreateRunRequest(client_request_id="run", revision_id=task.current_revision_id))
        with tenant_scope("default"):
            store = TaskStore()
            lease = store.claim_run(run.run_id, "test", 60)
            store.finish_run(lease, RunStatus.ENDED)
        body = CreateDeliveryRequest(client_request_id="delivery", specs=(DeliverySpec(path="sales.csv",
            criteria=(CsvSum(id="criterion-1", column="amount", expected="30.5"),)),))
        delivery = remote.create_task_delivery(run.run_id, body)
        assert remote.create_task_delivery(run.run_id, body) == delivery
        assert remote.list_task_deliveries(run.run_id) == (delivery,)
        assert remote.get_delivery_acceptance(delivery.delivery_id) is None
        assert LocalClient().get_task_delivery(delivery.delivery_id) == delivery
        accepted = remote.accept_task_delivery(delivery.delivery_id, AcceptDeliveryRequest(expected_manifest=delivery.manifest_digest))
        assert accepted.decision == "accepted"
        assert LocalClient().get_delivery_acceptance(delivery.delivery_id) == accepted
        (project_root / "sales.csv").write_text("amount\n999\n", encoding="utf-8")
        response = http.post(f"/v3/deliveries/{delivery.delivery_id}/accept", json={"expected_manifest":delivery.manifest_digest})
        assert response.status_code == 409
        invalid = body.model_dump(mode="json")
        invalid["client_request_id"] = "escaped"
        invalid["specs"][0]["path"] = "../outside.csv"
        assert http.post(f"/v3/runs/{run.run_id}/deliveries", json=invalid).status_code == 409


def test_public_legacy_execution_uses_registered_project_and_explicit_preauth(tmp_path):
    from datetime import datetime, timedelta, timezone
    from apcore import projects, preauth
    from apcore.tasks.api_models import CreateRunRequest, ExecuteRunRequest
    from apcore.tenancy import tenant_scope
    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "README.md").write_text("离线项目说明", encoding="utf-8")
    with tenant_scope("default"):
        project = projects.create_project(name="offline", root=str(project_root))
        grant = preauth.register(scope=["model.m27", "tool.read_file.*"],
            expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            source="测试批准离线读取", max_calls=10)
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        task = remote.create_task(request().model_copy(update={"project_id":project.id}))
        run = remote.queue_task_run(task.task_id, CreateRunRequest(client_request_id="execute-one", revision_id=task.current_revision_id))
        result = remote.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=grant.id, model_key="m27", dry=True))
        assert result.status.value == "ended"
        assert LocalClient().get_task_run(run.run_id) == result
        legacy_threads = http.get("/api/console/threads").json()["threads"]
        assert all(item["thread_id"] != result.checkpoint_key for item in legacy_threads)
        assert http.post("/v1/runs", json={"task":"bypass", "thread_id":result.checkpoint_key, "dry":True}).status_code == 409
        assert http.post(f"/v1/runs/{result.checkpoint_key}/resume").status_code == 409
        assert http.post(f"/v3/runs/{run.run_id}/execute", json={"preauth_id":grant.id, "dry":True}).status_code == 409


def test_public_plan_execution_keeps_plan_binding_and_real_project_output(tmp_path):
    from datetime import datetime, timedelta, timezone
    from apcore import projects, preauth
    from apcore.tasks.api_models import CreatePlanRequest, CreateRunRequest, ExecuteRunRequest
    from apcore.tasks.planning import LiteralInput, PlanProposal, StepSelection, StepSpec
    from apcore.tenancy import tenant_scope
    root = tmp_path / "project"
    root.mkdir()
    with tenant_scope("default"):
        project = projects.create_project(name="plan", root=str(root))
        grant = preauth.register(scope=["tool.write_file.*"],
            expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(), source="临时文件测试", max_calls=1)
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        task = remote.create_task(request().model_copy(update={"project_id": project.id}))
        plan = remote.create_task_plan(task.task_id, CreatePlanRequest(client_request_id="p",
            expected_revision_id=task.current_revision_id, proposal=PlanProposal(rationale="直接写入", steps=(
                StepSpec(id="write", objective="写报告", capability="write_file", acceptance_ids=("criterion-1",),
                         inputs={"path":LiteralInput(value="report.txt"), "content":LiteralInput(value="交付")},
                         selection=StepSelection(chosen_because="产出就是这份报告，写文件是最直接的一步")),))))
        run = remote.queue_task_run(task.task_id, CreateRunRequest(client_request_id="r",
            revision_id=task.current_revision_id, plan_id=plan.plan_id))
        assert run.executor_version == "plan-v1" and run.plan_id == plan.plan_id
        result = remote.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=grant.id))
        assert result.status.value == "ended"
        assert (root / "report.txt").read_text(encoding="utf-8") == "交付"
        assert LocalClient().get_task_run(run.run_id).plan_id == plan.plan_id


def test_task_list_page_and_workbench_assets():
    with TestClient(app) as http:
        task = LocalClient().create_task(request())
        result = http.get("/v3/tasks?limit=1").json()
        assert result["items"][0]["task_id"] == task.task_id
        assert http.get("/v3/tasks?limit=101").status_code == 422
        assert http.get(f"/v3/tasks/{task.task_id}/runs").json()["items"] == []
        assert http.get("/static/task-workbench.js").status_code == 200
        assert 'id="panel-tasks"' in http.get("/").text


def test_plan_api_uses_registered_capability_versions():
    with TestClient(app) as http:
        task = LocalClient().create_task(request())
        capabilities = http.get("/v3/capabilities").json()
        # 能力目录里除了工具能力，还有受控选项目录里的角色（契约 v48 第四十七节）：
        # 主人一眼看得见有哪些子 Agent 可以派——登记不等于给了权限。
        assert {item["id"] for item in capabilities} == {
            "read_file", "write_file", "read_file_chunk", "summarize_sales_csv",
            "merge_branch_outputs", "model_generate_document",
            "agent_coder", "agent_reviewer", "agent_tester", "agent_researcher",
            "agent_analyst", "agent_writer"}
        body = {"client_request_id":"plan-one", "expected_revision_id":task.current_revision_id,
            "proposal":{"rationale":"读取已有材料", "steps":[{"id":"read", "objective":"读材料",
                "capability":"read_file", "acceptance_ids":["criterion-1"],
                "selection":{"chosen_because":"材料就是一份文件，读文件最直接"}}]}}
        path = f"/v3/tasks/{task.task_id}/plans"
        response = http.post(path, json=body)
        assert response.status_code == 201, response.text
        assert http.post(path, json=body).json() == response.json()
        assert http.get(path).json() == [response.json()]
        assert http.get("/v3/plans/" + response.json()["plan_id"]).json() == response.json()
        body["client_request_id"] = "unknown"
        body["proposal"]["steps"][0]["capability_version"] = "v999"
        assert http.post(path, json=body).status_code == 422
