"""E2 段 4：工作台开始请求上的「执行方式」选择（路线 A 的入口）。

这一组回归盯住四件事：

1. **默认行为不变**：不挑执行方式时，走的还是原来那条「按计划执行」；
2. **挑了就走那一档**：挑「执行期模型执行」再放行，产品走的是执行期模型那一档
   （执行期有一次模型调用），不是偷偷改回按计划执行；
3. **不静默降级**：这一档开不成（没有产物落点／没有工作目录）要说清原因，
   不悄悄改走另一档；
4. **界面与接口都用业务语言**：不出现执行器名字，任务详情里看得见这次用了哪一档。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from starlette.testclient import TestClient

from apcore import contract, preauth, tenancy
from apcore.api import app
from apcore.tenancy import DefaultAuthorization, Tenant, TokenSpec

CUSTOMER_ENV = "ONE_AGENT_E2_START_CUSTOMER"
APPROVER_ENV = "ONE_AGENT_E2_START_APPROVER"
CUSTOMER_TOKEN = "e2-start-customer-token"
APPROVER_TOKEN = "e2-start-approver-token"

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


def _create_task(http, *, project_id: str = "", artifact: str = "") -> str:
    body = {"client_request_id": "task-e2-1", "title": "要推进的任务",
            "spec": {"request_text": "把季度核对做完", "objective": "完成季度核对",
                     "criteria": ("核对表已生成",)}}
    if project_id:
        body["project_id"] = project_id
    if artifact:
        body["artifact_path"] = artifact
    response = http.post("/v3/tasks", headers=_headers(CUSTOMER_TOKEN), json=body)
    assert response.status_code in (200, 201), response.text
    return response.json()["task_id"]


def _project(http, root, name: str = "E2 项目") -> str:
    response = http.post("/v3/workbench/projects", headers=_headers(CUSTOMER_TOKEN),
                         json={"client_request_id": f"p-{name}", "name": name,
                               "root": str(root)})
    assert response.status_code in (200, 201), response.text
    return response.json()["project_id"]


def _request_start(http, task_id: str, *, mode: str = "", key: str = "start-1"):
    body = {"client_request_id": key, "kind": "start"}
    if mode:
        body["execution_mode"] = mode
    response = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                         headers=_headers(CUSTOMER_TOKEN), json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_the_default_execution_mode_stays_the_plan_route(workspace):
    """不挑就是「按计划执行」：默认行为与从前一模一样。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    body = _request_start(http, task_id)
    assert body["execution_mode"] == "plan"
    assert body["execution_mode_label"] == "按计划执行"
    listing = http.get(f"/v3/workbench/tasks/{task_id}/start-requests",
                       headers=_headers(CUSTOMER_TOKEN)).json()
    assert listing[0]["execution_mode"] == "plan"
    assert listing[0]["execution_mode_label"] == "按计划执行"


def test_the_agent_route_is_recorded_in_business_words(workspace):
    """挑「执行期模型执行」：请求里就记着这一档，界面说的也是业务话。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    body = _request_start(http, task_id, mode="agent")
    assert body["execution_mode"] == "agent"
    assert body["execution_mode_label"] == "执行期模型执行"
    # 界面与接口都不出现执行器名字
    assert "langchain" not in body["execution_mode_label"]
    assert "执行器" not in body["execution_mode_label"]


def test_an_unknown_execution_mode_is_refused(workspace):
    """只认得两种：写别的直接拒，不当成默认那一档。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    response = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                         headers=_headers(CUSTOMER_TOKEN),
                         json={"client_request_id": "start-1", "kind": "start",
                               "execution_mode": "whatever"})
    assert response.status_code == 422, response.text


def test_releasing_the_agent_route_runs_the_execution_time_model(workspace, tmp_path):
    """挑了那一档再放行：走的是执行期模型那一档（不是偷偷改回按计划执行）。"""
    http, _tenant_obj, root = workspace
    folder = tmp_path / "项目目录"
    folder.mkdir()
    project_id = _project(http, folder)
    task_id = _create_task(http, project_id=project_id, artifact="交付-核对表.md")
    request = _request_start(http, task_id, mode="agent")
    response = http.post(f"/v3/workbench/start-requests/{request['request_id']}/release",
                         headers=_headers(APPROVER_TOKEN), json={"basis": "客户要求执行期写"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["auto_push"] is True
    assert body["stage"]
    # 这一次真的建出了一条**执行期模型**的运行
    from apcore.tasks import service as tasks

    identity = tenancy.Identity(tenant_id="surface", principal="customer",
                                scopes=frozenset(CUSTOMER_SCOPES))
    page = tasks.list_runs(task_id, identity)
    executors = {str(item.executor_version) for item in page.items}
    assert "langchain-v1" in executors


def test_the_narrow_grant_covers_every_tool_the_execution_time_model_may_call():
    """窄授权必须盖住执行器给模型的**每一个**工具。

    少盖一个：模型调那个工具会被授权闸拦下，整次运行失败——
    客户看到的是「这一档跑不成」，而不是模型自己选不调。
    """
    from apcore.execution import langchain_agent
    from apcore.workbench.agent_execution import AGENT_TOOLS

    executor_tools = set(langchain_agent.FILE_TOOLS)
    assert executor_tools.issubset(set(AGENT_TOOLS))
    assert "read_experience" in AGENT_TOOLS
    assert "summarize_sales_csv" in AGENT_TOOLS


def test_the_agent_route_refuses_loudly_when_it_cannot_run(workspace):
    """这一档开不成要说清原因：不静默改走另一档。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    request = _request_start(http, task_id, mode="agent")
    response = http.post(f"/v3/workbench/start-requests/{request['request_id']}/release",
                         headers=_headers(APPROVER_TOKEN), json={"basis": "客户要求执行期写"})
    # 任务没有落到项目上 → 没有工作目录 → 明确说不成（而不是悄悄按计划执行）
    assert response.status_code == 409, response.text
    assert "工作目录" in response.json()["message"]
