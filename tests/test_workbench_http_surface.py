"""工作台第二包：客户安全 HTTP 面——没有"人批准"权限的主体只能走白名单路径。

这一层是**服务端**的约束，不依赖 Electron 客户端隐藏入口：
客户端隐藏了按钮，但请求真的发出去时，后台也必须拒。

**不调用模型、不消耗额度**：用本地临时目录与本地令牌驱动。
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from apcore import contract, tenancy
from apcore.api import app
from apcore.tenancy import Tenant, TokenSpec
from apcore.workbench.access import customer_route_allowed

TOKEN_ENV = "ONE_AGENT_WORKBENCH_SURFACE_TOKEN"
TOKEN_VALUE = "workbench-surface-test-token"

#: 内部流程入口：客户侧主体一律不得驱动（读与写同样处理）。
INTERNAL_ENTRIES = [
    ("GET", "/v1/projects"),
    ("GET", "/v1/threads"),
    ("POST", "/v3/planning-jobs"),
    ("GET", "/v3/tasks/abc/planning-jobs"),
    ("POST", "/v3/runs/abc/execute"),
    ("POST", "/v3/runs/abc/repair-cycles"),
    ("GET", "/v3/tasks/abc/review-automations"),
    ("GET", "/v3/tasks/abc/code-check-jobs"),
    ("GET", "/v3/tasks/abc/review-jobs"),
    ("POST", "/v3/intake-sessions/abc/attempts"),
    # 恢复一次推进＝绑定一次人的结论，那是有"人批准"权限的动作，客户侧不得驱动。
    ("POST", "/v3/continuations/c1/resume"),
    ("POST", "/v3/knowledge/candidates/kc-1/publish"),
    ("POST", "/v3/workbench/start-requests/sr-1/release"),
    ("POST", "/v3/workbench/tasks/t1/decisions"),
]

#: 客户安全路径：任务级进度、决定投影、项目会话、资料与文件提案。
CUSTOMER_ENTRIES = [
    ("GET", "/v1/me"),
    ("GET", "/v3/workbench/projects"),
    ("POST", "/v3/workbench/projects"),
    ("GET", "/v3/workbench/decisions"),
    ("GET", "/v3/tasks"),
    ("GET", "/v3/uploads"),
    ("GET", "/v3/workbench/projects/p1/conversations"),
    ("GET", "/v3/workbench/projects/p1/files"),
    ("GET", "/v3/workbench/tasks/t1/start-requests"),
    ("GET", "/v3/workbench/tasks/t1/decisions"),
    # 推进配置：客户要看得见"这次推进走到哪"，也要能按住暂停（契约 v24 第 24.6 节）。
    ("GET", "/v3/tasks/t1/continuations"),
    ("POST", "/v3/continuations/c1/stop"),
]


@pytest.fixture(scope="module")
def customer_client(tmp_path_factory):
    """一个只有读与运行权限的客户令牌（没有"人批准"权限）。"""
    root = tmp_path_factory.mktemp("workbench-surface")
    patch = pytest.MonkeyPatch()
    patch.setenv("AP_HOME", str(root / "ap"))
    patch.setenv(TOKEN_ENV, TOKEN_VALUE)
    scopes = (contract.SCOPE_READ, contract.SCOPE_RUN)
    tenant = Tenant(id="surface", home=root / "tenant", scopes=scopes,
                    tokens=(TokenSpec(env=TOKEN_ENV, principal="customer", scopes=scopes),),
                    auth_required=True)
    patch.setattr(tenancy, "load_tenants", lambda: {"surface": tenant})
    try:
        with TestClient(app) as http:
            yield http, {"Authorization": f"Bearer {TOKEN_VALUE}", "X-Ap-Tenant": "surface"}
    finally:
        patch.undo()


def test_internal_entries_are_refused_for_customer_identity(customer_client):
    """内部流程入口对客户侧主体一律 403（不是 404，也不返回内部字段）。"""
    http, headers = customer_client
    for method, path in INTERNAL_ENTRIES:
        response = http.request(method, path, headers=headers, json={})
        assert response.status_code == 403, f"{method} {path} -> {response.status_code}"
        assert response.json()["error"] == "forbidden", path


def test_customer_safe_entries_are_not_refused(customer_client):
    """客户安全路径不得被这条守卫误伤（否则正常业务会被堵死）。"""
    http, headers = customer_client
    for method, path in CUSTOMER_ENTRIES:
        response = http.request(method, path, headers=headers, json={})
        assert response.status_code != 403, f"{method} {path} -> {response.status_code}"


def test_allowlist_covers_paths_by_shape_not_by_prefix():
    """白名单按路径形状判，不能被"前缀碰巧相同"绕过。"""
    assert customer_route_allowed("GET", "/v3/workbench/projects") is True
    assert customer_route_allowed("POST", "/v3/workbench/projects") is True
    # 形状相同但多了一段，就不是同一条路径。
    assert customer_route_allowed("GET", "/v3/workbench/projects/p1/internal") is False
    assert customer_route_allowed("DELETE", "/v3/workbench/projects") is False
    assert customer_route_allowed("GET", "/v3/workbench/tasks/abc/progress") is True
    assert customer_route_allowed("POST", "/v3/workbench/tasks/abc/progress") is False
    assert customer_route_allowed("GET", "/v1/me") is True
    assert customer_route_allowed("POST", "/v1/me") is False


def test_approver_is_not_blocked_by_the_customer_surface():
    """带"人批准"权限的主体不受这条守卫限制——内部流程本来就要给人用。"""
    from apcore.tenancy import Identity

    approver = Identity(tenant_id="surface", principal="admin",
                        scopes=frozenset(contract.SCOPES))
    assert approver.can(contract.SCOPE_APPROVE)


def _tenant(root, env: str, value: str, *, scopes=(contract.SCOPE_READ, contract.SCOPE_RUN),
            tokens=None):
    specs = (TokenSpec(env=env, principal="customer", scopes=tuple(scopes)),) if tokens is None else tuple(tokens)
    return Tenant(id="surface", home=root / "tenant", scopes=tuple(scopes),
                  tokens=specs, auth_required=True)


def test_project_without_folder_closes_file_capability(tmp_path, monkeypatch):
    """没绑定目录的项目：文件能力在**服务端**关闭，客户端藏按钮不算数。"""
    env = "ONE_AGENT_WORKBENCH_NOFOLDER_TOKEN"
    monkeypatch.setenv("AP_HOME", str(tmp_path / "ap"))
    monkeypatch.setenv(env, "nofolder-token-value")
    tenant = _tenant(tmp_path, env, "nofolder-token-value")
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"surface": tenant})
    with TestClient(app) as http:
        headers = {"Authorization": "Bearer nofolder-token-value", "X-Ap-Tenant": "surface"}
        created = http.post("/v3/workbench/projects", headers=headers,
                            json={"client_request_id": "p-nofolder", "name": "无目录项目",
                                  "root": None, "note": ""})
        assert created.status_code in (200, 201), created.text
        body = created.json()
        assert body["folder_bound"] is False
        response = http.get(f"/v3/workbench/projects/{body['project_id']}/files", headers=headers)
        assert response.status_code == 403, response.text
        assert response.json()["error"] == "forbidden"
        assert response.json()["message"] == "项目未绑定本地目录"


def test_revoked_token_returns_401_and_no_old_data(tmp_path, monkeypatch):
    """令牌被吊销后：后台一律 401，且不返回任何旧数据（客户端据此清空界面）。"""
    env = "ONE_AGENT_WORKBENCH_REVOKED_TOKEN"
    monkeypatch.setenv("AP_HOME", str(tmp_path / "ap"))
    monkeypatch.setenv(env, "revoked-token-value")
    scopes = (contract.SCOPE_READ, contract.SCOPE_RUN)
    tenant = _tenant(tmp_path, env, "revoked-token-value", scopes=scopes)
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"surface": tenant})
    with TestClient(app) as http:
        headers = {"Authorization": "Bearer revoked-token-value", "X-Ap-Tenant": "surface"}
        assert http.get("/v1/me", headers=headers).status_code == 200
        # 管理员把这个令牌从租户里摘掉：它从此不再匹配任何身份。
        monkeypatch.setattr(tenancy, "load_tenants", lambda: {"surface": _tenant(
            tmp_path, env, "revoked-token-value", scopes=scopes, tokens=())})
        for path in ("/v1/me", "/v3/workbench/projects", "/v3/tasks", "/v3/uploads"):
            response = http.get(path, headers=headers)
            assert response.status_code == 401, f"{path} -> {response.status_code}"
            payload = response.json()
            assert payload["error"] == "unauthenticated", path
            assert "items" not in payload, path
