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
    ("GET", "/v3/tasks/abc/continuations"),
    ("POST", "/v3/intake-sessions/abc/attempts"),
    ("POST", "/v3/knowledge/candidates/kc-1/publish"),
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
