"""工作台：客户选的模型要真的管任务执行（契约第十三节）。

所有者 2026-12-12 定的口径：模型选择**不只**管对话轮次，**也管任务怎么跑**——
规划用哪个模型、执行用哪个模型，由客户在**目录里已登记的模型**中选。

这一层把五条口径钉住：

1. 客户钉在任务上的模型，放行时就是它（规划作业用的就是它）；
2. 目录里没有的模型**明确拒绝**（建立任务与提出启动请求都一样）；
3. 授权不覆盖所选模型时**明确拒绝**——不静默换模型；
4. 不选模型时行为不变（仍按租户默认授权／服务端默认取）；
5. 启动请求上钉的模型**覆盖**任务上原来钉的。

不调用真实模型：租户默认授权里开着演练开关，放行后走的是离线演练计划。
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from apcore import contract, preauth, tenancy
from apcore.api import app
from apcore.tenancy import DefaultAuthorization, Tenant, TokenSpec

CUSTOMER_ENV = "ONE_AGENT_TASK_MODEL_CUSTOMER"
APPROVER_ENV = "ONE_AGENT_TASK_MODEL_APPROVER"
CUSTOMER_TOKEN = "task-model-customer-token"
APPROVER_TOKEN = "task-model-approver-token"

CUSTOMER_SCOPES = (contract.SCOPE_READ, contract.SCOPE_RUN)
APPROVER_SCOPES = tuple(contract.SCOPES)


def _tenant(root, *, model_key: str = "m27", preauth_id: str = "PA-01") -> Tenant:
    return Tenant(
        id="surface", home=root / "tenant", scopes=APPROVER_SCOPES, auth_required=True,
        tokens=(TokenSpec(env=CUSTOMER_ENV, principal="customer", scopes=CUSTOMER_SCOPES),
                TokenSpec(env=APPROVER_ENV, principal="admin", scopes=APPROVER_SCOPES)),
        default_authorization=DefaultAuthorization(
            preauth_id=preauth_id, model_key=model_key, dry=True))


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Ap-Tenant": "surface"}


@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    """一个带默认授权的租户、一条覆盖全部模型的预授权，以及客户与放行人两个身份。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "ap"))
    monkeypatch.setenv(CUSTOMER_ENV, CUSTOMER_TOKEN)
    monkeypatch.setenv(APPROVER_ENV, APPROVER_TOKEN)
    tenant = _tenant(tmp_path)
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"surface": tenant})
    grant = preauth.register(scope=["model.*"], expires_at="2099-01-01",
                             source="测试租户默认授权", max_calls=50, granted_by="owner",
                             tenant_id="surface")
    assert grant.id == "PA-01"
    with TestClient(app) as http:
        yield http, tenant, tmp_path


@pytest.fixture()
def narrow_workspace(tmp_path, monkeypatch):
    """授权**只覆盖 m27**：客户选了别的模型时，放行必须明确拒绝。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "ap"))
    monkeypatch.setenv(CUSTOMER_ENV, CUSTOMER_TOKEN)
    monkeypatch.setenv(APPROVER_ENV, APPROVER_TOKEN)
    tenant = _tenant(tmp_path)
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"surface": tenant})
    grant = preauth.register(scope=["model.m27"], expires_at="2099-01-01",
                             source="只覆盖一个模型", max_calls=50, granted_by="owner",
                             tenant_id="surface")
    assert grant.id == "PA-01"
    with TestClient(app) as http:
        yield http, tenant, tmp_path


def _create_task(http, *, model_key: str = "", request_id: str = "task-model-1") -> str:
    body = {"client_request_id": request_id, "title": "要推进的任务",
            "spec": {"request_text": "把季度核对做完", "objective": "完成季度核对",
                     "criteria": ("核对表已生成",)}}
    if model_key:
        body["model_key"] = model_key
    response = http.post("/v3/tasks", headers=_headers(CUSTOMER_TOKEN), json=body)
    assert response.status_code in (200, 201), response.text
    return response.json()["task_id"]


def _planning_jobs(task_id: str) -> list:
    from apcore.tasks import service as tasks

    identity = tenancy.Identity(tenant_id="surface", principal="customer",
                                scopes=frozenset(CUSTOMER_SCOPES))
    return list(tasks.list_planning_jobs(task_id, identity))


def _request_start(http, task_id: str, *, client_request_id: str = "start-1",
                   model_key: str = "") -> dict:
    body = {"client_request_id": client_request_id, "kind": "start"}
    if model_key:
        body["model_key"] = model_key
    response = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                         headers=_headers(CUSTOMER_TOKEN), json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _release(http, request_id: str, *, basis: str = "客户已确认范围"):
    return http.post(f"/v3/workbench/start-requests/{request_id}/release",
                     headers=_headers(APPROVER_TOKEN), json={"basis": basis})


def test_task_model_is_pinned_and_used_by_the_planning_job(workspace):
    """客户钉在任务上的模型：放行时就是它，规划作业用的也是它。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http, model_key="m3")
    # 客户看得见自己钉的是哪个模型（这是客户自己的选择，不是内部旋钮）。
    task = http.get(f"/v3/tasks/{task_id}", headers=_headers(CUSTOMER_TOKEN)).json()
    assert task["selected_model"] == "m3"

    request = _request_start(http, task_id)
    released = _release(http, request["request_id"])
    assert released.status_code == 200, released.text
    jobs = _planning_jobs(task_id)
    assert len(jobs) == 1
    assert jobs[0].model_key == "m3"


def test_start_request_model_overrides_the_task_pin(workspace):
    """同一件事重新提一次可以换模型：以这次启动请求上钉的为准。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http, model_key="m27")
    request = _request_start(http, task_id, model_key="m3")
    assert request["selected_model"] == "m3"
    released = _release(http, request["request_id"])
    assert released.status_code == 200, released.text
    jobs = _planning_jobs(task_id)
    assert jobs and jobs[0].model_key == "m3"


def test_model_outside_the_catalog_is_refused(workspace):
    """目录里没有的模型：明确拒绝，不静默换成默认模型。"""
    http, _tenant_obj, _root = workspace
    response = http.post("/v3/tasks", headers=_headers(CUSTOMER_TOKEN), json={
        "client_request_id": "task-bad-model", "title": "要推进的任务",
        "model_key": "not-a-registered-model",
        "spec": {"request_text": "把季度核对做完", "objective": "完成季度核对",
                 "criteria": ("核对表已生成",)}})
    assert response.status_code == 400, response.text
    assert "模型目录" in response.json()["message"]

    task_id = _create_task(http, request_id="task-ok")
    bad = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                    headers=_headers(CUSTOMER_TOKEN),
                    json={"client_request_id": "start-bad", "kind": "start",
                          "model_key": "not-a-registered-model"})
    assert bad.status_code == 400, bad.text
    assert "模型目录" in bad.json()["message"]


def test_release_is_refused_when_the_grant_does_not_cover_the_chosen_model(narrow_workspace):
    """授权不覆盖所选模型：明确拒绝，不静默换模型。"""
    http, _tenant_obj, _root = narrow_workspace
    task_id = _create_task(http, model_key="m3")
    request = _request_start(http, task_id)
    released = _release(http, request["request_id"])
    assert released.status_code == 403, released.text
    assert "不覆盖" in released.json()["message"]
    # 没有放行就没有规划作业——拒绝不留下半截事实。
    assert _planning_jobs(task_id) == []


def test_without_a_choice_the_behaviour_is_unchanged(workspace):
    """不选模型：仍按租户默认授权里的模型走，既有行为不变。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    task = http.get(f"/v3/tasks/{task_id}", headers=_headers(CUSTOMER_TOKEN)).json()
    assert task["selected_model"] == ""

    request = _request_start(http, task_id)
    released = _release(http, request["request_id"])
    assert released.status_code == 200, released.text
    jobs = _planning_jobs(task_id)
    assert jobs and jobs[0].model_key == "m27"


def test_execution_uses_the_pinned_model(workspace):
    """执行阶段的模型来源：调用方没指定就用任务上钉的那个。"""
    from apcore.tasks import service as tasks

    class _Task:
        model_key = "m3"

    assert tasks.resolve_run_model(_Task(), "", "m27") == "m3"
    assert tasks.resolve_run_model(_Task(), "m27", "m27") == "m27"

    class _Unpinned:
        model_key = ""

    assert tasks.resolve_run_model(_Unpinned(), "", "m27") == "m27"


def test_the_customer_cannot_grant_themselves_a_model_by_writing_the_ledger(workspace):
    """授权标识仍然不暴露给客户端：启动请求里给不了授权标识。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http, model_key="m3")
    response = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                         headers=_headers(CUSTOMER_TOKEN),
                         json={"client_request_id": "start-with-grant", "kind": "start",
                               "model_key": "m3", "preauth_id": "PA-99"})
    assert response.status_code in (400, 422), response.text
