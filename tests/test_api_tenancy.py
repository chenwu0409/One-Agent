"""HTTP 层的租户隔离回归集。

守住的正是最容易漏掉的那一层：**每个请求都要跑在它自己的租户作用域里**。
请求进来先切作用域、再干活——状态、审批、凭证、用量都落到这个租户自己的目录；
切错了就会出现"B 能看到 A 的对话"这种串味，而且从界面上完全看不出来。

实测口径：两个租户、真实令牌、真实请求。
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.tenancy import Tenant, TokenSpec


@pytest.fixture()
def two_tenants(tmp_path, monkeypatch):
    """两个租户，各有自己的数据目录与令牌。"""
    from apcore import tenancy

    monkeypatch.setenv("AP_TEST_TOKEN_A", "token-a")
    monkeypatch.setenv("AP_TEST_TOKEN_B", "token-b")

    def _tenants():
        return {
            "t-a": Tenant(
                id="t-a",
                name="A 组",
                home=tmp_path / "a",
                scopes=contract.SCOPES,
                tokens=(TokenSpec(env="AP_TEST_TOKEN_A", principal="svc-a"),),
                auth_required=True,
            ),
            "t-b": Tenant(
                id="t-b",
                name="B 组",
                home=tmp_path / "b",
                scopes=contract.SCOPES,
                tokens=(TokenSpec(env="AP_TEST_TOKEN_B", principal="svc-b"),),
                auth_required=True,
            ),
        }

    monkeypatch.setattr(tenancy, "load_tenants", _tenants)
    return _tenants()


def _headers(tenant: str, token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Ap-Tenant": tenant}


def test_requests_run_in_their_own_tenant_scope(two_tenants):
    """A 建的对话，B 在 HTTP 层看不见（跨租户按 404 处理）。"""
    with TestClient(app) as tc:
        r = tc.post(
            "/v1/runs",
            json={"task": "A 的任务", "dry": True},
            headers=_headers("t-a", "token-a"),
        )
        assert r.status_code == 200, r.text
        run_id = r.json()["run_id"]

        # 任务在后台跑，等它落进状态库再查（不然查的是还没写下来的那一瞬）
        import time

        a_threads: list[dict] = []
        for _ in range(100):
            a_threads = tc.get("/v1/threads", headers=_headers("t-a", "token-a")).json()["items"]
            if any(t["thread_id"] == run_id for t in a_threads):
                break
            time.sleep(0.05)
        b_threads = tc.get("/v1/threads", headers=_headers("t-b", "token-b")).json()["items"]
        assert any(t["thread_id"] == run_id for t in a_threads)
        assert all(t["thread_id"] != run_id for t in b_threads)

        # 跨租户直接去读 → 404（不区分"不存在"和"不归你"）
        cross = tc.get(f"/v1/threads/{run_id}", headers=_headers("t-b", "token-b"))
        assert cross.status_code == 404
        assert cross.json()["error"] == contract.ERROR_NOT_FOUND


def test_token_cannot_be_used_for_another_tenant(two_tenants):
    """令牌不能跨租户使用。"""
    with TestClient(app) as tc:
        r = tc.get("/v1/threads", headers=_headers("t-b", "token-a"))
        assert r.status_code == 403
        assert r.json()["error"] == contract.ERROR_FORBIDDEN


def test_bad_token_is_rejected(two_tenants):
    """令牌不对 → 401，按契约错误体返回。"""
    with TestClient(app) as tc:
        r = tc.get("/v1/threads", headers=_headers("t-a", "wrong"))
        assert r.status_code == 401
        body = r.json()
        assert body["error"] == contract.ERROR_UNAUTHENTICATED
        assert body["contract_version"] == contract.CONTRACT_VERSION


def test_usage_is_reported_per_tenant(two_tenants):
    """用量分账：两个租户各记各的账。"""
    with TestClient(app) as tc:
        a_usage = tc.get("/v1/usage", headers=_headers("t-a", "token-a")).json()
        b_usage = tc.get("/v1/usage", headers=_headers("t-b", "token-b")).json()
        assert a_usage["tenant"] == "t-a"
        assert b_usage["tenant"] == "t-b"


def test_credential_does_not_leak_across_tenants(two_tenants):
    """A 填的接入信息，B 读不到。"""
    with TestClient(app) as tc:
        tc.post(
            "/v1/credentials",
            json={"provider": "custom", "api_key": "sk-aaaa-bbbb"},
            headers=_headers("t-a", "token-a"),
        )
        a_state = tc.get("/v1/models", headers=_headers("t-a", "token-a")).json()
        b_state = tc.get("/v1/models", headers=_headers("t-b", "token-b")).json()

    def _key_of(catalog: dict) -> str:
        for p in catalog.get("providers", []):
            if p.get("key") == "custom":
                return p.get("credential", {}).get("masked_key", "")
        return ""

    assert _key_of(a_state)
    assert not _key_of(b_state)
