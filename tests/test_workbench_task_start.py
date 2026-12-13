"""工作台第二包：客户安全的"启动"与任务级的"人的结论"。

四个口径是所有者定的（2026-12-11），这一层把它们钉住：

1. 默认执行授权来自**租户配置里写明的默认授权**；没写就明确拒绝，不降级；
2. 客户点"开始推进"只是**提出请求**，事情等人放行；
3. 能放行、能给结论的是**带"人批准"权限的主体**，留档署名为该主体名；
4. **结论落档后仍需一次显式启动**（重做请求）＋一次放行。

不调用真实模型：租户默认授权里开着演练开关，放行后走的是离线演练计划。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from starlette.testclient import TestClient

from apcore import contract, preauth, tenancy
from apcore.api import app
from apcore.tenancy import DefaultAuthorization, Tenant, TokenSpec

CUSTOMER_ENV = "ONE_AGENT_START_TEST_CUSTOMER"
APPROVER_ENV = "ONE_AGENT_START_TEST_APPROVER"
CUSTOMER_TOKEN = "start-test-customer-token"
APPROVER_TOKEN = "start-test-approver-token"

CUSTOMER_SCOPES = (contract.SCOPE_READ, contract.SCOPE_RUN)
APPROVER_SCOPES = tuple(contract.SCOPES)


def _tenant(root, *, configured: bool = True) -> Tenant:
    authorization = DefaultAuthorization(preauth_id="PA-01", model_key="m27", dry=True)
    if not configured:
        authorization = DefaultAuthorization()
    return Tenant(
        id="surface", home=root / "tenant", scopes=APPROVER_SCOPES, auth_required=True,
        tokens=(TokenSpec(env=CUSTOMER_ENV, principal="customer", scopes=CUSTOMER_SCOPES),
                TokenSpec(env=APPROVER_ENV, principal="admin", scopes=APPROVER_SCOPES)),
        default_authorization=authorization)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Ap-Tenant": "surface"}


@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    """一个带默认授权的租户、一条有效预授权，以及客户与放行人两个身份。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "ap"))
    monkeypatch.setenv(CUSTOMER_ENV, CUSTOMER_TOKEN)
    monkeypatch.setenv(APPROVER_ENV, APPROVER_TOKEN)
    tenant = _tenant(tmp_path)
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"surface": tenant})
    grant = preauth.register(scope=["model.*"], expires_at="2099-01-01", source="测试租户默认授权",
                             max_calls=50, granted_by="owner", tenant_id="surface")
    assert grant.id == "PA-01"
    with TestClient(app) as http:
        yield http, tenant, tmp_path


def _create_task(http) -> str:
    response = http.post("/v3/tasks", headers=_headers(CUSTOMER_TOKEN), json={
        "client_request_id": "task-start-1", "title": "要推进的任务",
        "spec": {"request_text": "把季度核对做完", "objective": "完成季度核对",
                 "criteria": ("核对表已生成",)}})
    assert response.status_code in (200, 201), response.text
    return response.json()["task_id"]


def _planning_jobs(task_id: str) -> list[str]:
    from apcore.tasks import service as tasks
    identity = tenancy.Identity(tenant_id="surface", principal="customer",
                                scopes=frozenset(CUSTOMER_SCOPES))
    return [job.job_id for job in tasks.list_planning_jobs(task_id, identity)]


def test_customer_request_only_asks_and_nothing_runs(workspace):
    """客户提出请求＝提出请求：没有放行就没有规划作业。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    response = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                          headers=_headers(CUSTOMER_TOKEN),
                          json={"client_request_id": "start-1", "kind": "start"})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "waiting_release"
    assert body["waiting_for_release"] is True
    assert "等有权的人放行" in body["message"]
    assert _planning_jobs(task_id) == []


def test_customer_cannot_release_or_decide(workspace):
    """放行与给结论都只归"人批准"权限的主体：客户发出去也要被拒。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    request = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                        headers=_headers(CUSTOMER_TOKEN),
                        json={"client_request_id": "start-1", "kind": "start"}).json()
    release = http.post(f"/v3/workbench/start-requests/{request['request_id']}/release",
                        headers=_headers(CUSTOMER_TOKEN), json={"basis": "客户自己点"})
    assert release.status_code == 403, release.text
    decision = http.post(f"/v3/workbench/tasks/{task_id}/decisions",
                          headers=_headers(CUSTOMER_TOKEN),
                          json={"client_request_id": "d-1", "run_id": "r-1", "question": "口径？",
                                "conclusion": "按新价", "basis": "客户说的"})
    assert decision.status_code == 403, decision.text
    assert _planning_jobs(task_id) == []


def test_release_by_approver_creates_the_plan_and_files_the_record(workspace):
    """放行后才产生规划作业，放行留档记着谁、何时、依据。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    request = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                        headers=_headers(CUSTOMER_TOKEN),
                        json={"client_request_id": "start-1", "kind": "start"}).json()
    response = http.post(f"/v3/workbench/start-requests/{request['request_id']}/release",
                         headers=_headers(APPROVER_TOKEN), json={"basis": "客户已确认范围"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["released_by"] == "admin"
    assert body["basis"] == "客户已确认范围"
    assert body["released_at"]
    assert body["planning_job_id"]
    assert body["job_status"] == "proposed"
    assert body["plan_id"]
    assert len(_planning_jobs(task_id)) == 1
    listing = http.get(f"/v3/workbench/tasks/{task_id}/start-requests",
                        headers=_headers(CUSTOMER_TOKEN)).json()
    assert listing[0]["status"] == "released"
    assert listing[0]["released_at"]
    # 客户视图不含放行依据（内部过程不外泄）。
    assert "basis" not in listing[0]


def test_release_record_stays_visible_after_reopening_the_task(workspace):
    """放行留档**持久可见**（契约 v24 第 24.5 节）。

    所有者实测发现：「放行留档」只在放行那一瞬间看得见，关掉页面再打开整块消失——
    当时为什么没往下跑也就查不到了。这里盯住：重新打开任务详情，留档还在。
    """
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    request = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                        headers=_headers(CUSTOMER_TOKEN),
                        json={"client_request_id": "start-1", "kind": "start"}).json()
    response = http.post(f"/v3/workbench/start-requests/{request['request_id']}/release",
                         headers=_headers(APPROVER_TOKEN), json={"basis": "客户已确认范围"})
    assert response.status_code == 200, response.text
    body = response.json()
    # 重新打开任务详情：留档仍然在（谁放行的、何时、依据、自动推进结果）。
    listing = http.get(f"/v3/workbench/tasks/{task_id}/start-requests",
                        headers=_headers(APPROVER_TOKEN)).json()
    assert len(listing) == 1
    record = listing[0]
    assert record["released_by"] == body["released_by"]
    assert record["released_at"]
    assert record["release_basis"] == "客户已确认范围"
    assert record["auto_push"] == body["auto_push"]
    assert record["job_status"] == body["job_status"]
    # 依据是放行人的内部过程：没有"人批准"权限的客户看不到这一段。
    customer_view = http.get(f"/v3/workbench/tasks/{task_id}/start-requests",
                             headers=_headers(CUSTOMER_TOKEN)).json()
    assert customer_view[0]["release_basis"] == ""


def test_start_request_is_idempotent_per_task_version(workspace):
    """同一任务的同一版本重复请求，不会排队出第二个作业。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    first = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                      headers=_headers(CUSTOMER_TOKEN),
                      json={"client_request_id": "start-1", "kind": "start"}).json()
    again = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                      headers=_headers(CUSTOMER_TOKEN),
                      json={"client_request_id": "start-1", "kind": "start"}).json()
    other = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                      headers=_headers(CUSTOMER_TOKEN),
                      json={"client_request_id": "start-2", "kind": "start"}).json()
    assert first["request_id"] == again["request_id"] == other["request_id"]
    listing = http.get(f"/v3/workbench/tasks/{task_id}/start-requests",
                       headers=_headers(CUSTOMER_TOKEN)).json()
    assert len(listing) == 1


def test_missing_default_authorization_is_refused_without_fallback(tmp_path, monkeypatch):
    """租户没写默认授权：明确拒绝，不降级、不临时挑一条既有授权。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "ap"))
    monkeypatch.setenv(CUSTOMER_ENV, CUSTOMER_TOKEN)
    monkeypatch.setenv(APPROVER_ENV, APPROVER_TOKEN)
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"surface": _tenant(tmp_path, configured=False)})
    with TestClient(app) as http:
        task_id = _create_task(http)
        response = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                              headers=_headers(CUSTOMER_TOKEN),
                              json={"client_request_id": "start-1", "kind": "start"})
        assert response.status_code == 403, response.text
        assert "尚未配置可用授权" in response.json()["message"]
        assert _planning_jobs(task_id) == []


def _waiting_run(http, task_id: str) -> str:
    """造一条真的在等人工决定的运行（走后台写入路径，不直接改表）。"""
    from apcore.tasks import service as tasks
    from apcore.tasks.api_models import CreateRunRequest
    from apcore.tasks.models import RunProblem, RunStatus
    identity = tenancy.Identity(tenant_id="surface", principal="customer",
                                scopes=frozenset(CUSTOMER_SCOPES))
    with tasks._store(identity, contract.SCOPE_RUN) as store:
        revision = store.get_task(task_id).current_revision_id
        run = store.create_run(task_id, revision, "legacy-v1", client_request_id="run-wait-1")
        lease = store.claim_run(run.run_id, "test-fixture", 120)
        store.block_run(lease, RunStatus.WAITING_DECISION, RunProblem(code="business_decision_required"))
    return run.run_id


def test_human_decision_is_filed_and_still_needs_an_explicit_start(workspace):
    """结论落档后仍需一次显式启动：重做请求＋再放行，缺一不可。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    run_id = _waiting_run(http, task_id)
    recorded = http.post(f"/v3/workbench/tasks/{task_id}/decisions",
                         headers=_headers(APPROVER_TOKEN),
                         json={"client_request_id": "d-1", "run_id": run_id,
                               "question": "按哪个价目核对？", "conclusion": "按新价目核对",
                               "basis": "客户书面确认"})
    assert recorded.status_code == 201, recorded.text
    decision = recorded.json()
    assert decision["decided_by"] == "admin"
    assert decision["conclusion"] == "按新价目核对"
    # 结论落档本身不产生任何作业：旧运行也不会被恢复。
    assert _planning_jobs(task_id) == []
    customer_view = http.get(f"/v3/workbench/tasks/{task_id}/decisions",
                             headers=_headers(CUSTOMER_TOKEN)).json()
    assert customer_view[0]["decision_id"] == decision["decision_id"]
    assert customer_view[0]["conclusion"] == ""
    assert customer_view[0]["basis"] == ""

    redo = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                     headers=_headers(CUSTOMER_TOKEN),
                     json={"client_request_id": "redo-1", "kind": "redo",
                           "decision_id": decision["decision_id"]})
    assert redo.status_code == 201, redo.text
    assert redo.json()["status"] == "waiting_release"
    assert _planning_jobs(task_id) == []

    released = http.post(f"/v3/workbench/start-requests/{redo.json()['request_id']}/release",
                         headers=_headers(APPROVER_TOKEN), json={"basis": "按结论重做"})
    assert released.status_code == 200, released.text
    assert len(_planning_jobs(task_id)) == 1
    # 放行产生的是**新版本**：结论进了新要求与新目标，旧运行没有被恢复。
    task = http.get(f"/v3/tasks/{task_id}", headers=_headers(CUSTOMER_TOKEN)).json()
    assert task["version"] == 2
    progress = http.get(f"/v3/workbench/tasks/{task_id}/progress",
                        headers=_headers(CUSTOMER_TOKEN)).json()
    assert "按新价目核对" in progress["request_text"]
    assert "按新价目核对" in progress["objective"]


def test_redo_without_a_human_decision_is_refused(workspace):
    """客户不能自己"重做"：重做必须指明所依据的人的结论。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    response = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                          headers=_headers(CUSTOMER_TOKEN),
                          json={"client_request_id": "redo-1", "kind": "redo"})
    assert response.status_code == 400, response.text


def test_customer_start_request_body_cannot_pick_internal_knobs(workspace):
    """客户端不得选模型、授权、预算档、工具名或演练开关：这些字段根本不收。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    response = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                          headers=_headers(CUSTOMER_TOKEN),
                          json={"client_request_id": "start-1", "kind": "start",
                                "model_key": "m27", "preauth_id": "PA-99", "dry": False})
    assert response.status_code == 422, response.text
