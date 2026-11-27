"""评测周期对外接口的回归。

要证明四件业务事：
1. **看得到现状**：HTTP 能问"该跑一轮了吗"，里面说清了凭什么；
2. **跑得动**：到点（或强制）能跑一轮，跑完有报告、也记下了进度；
3. **没到点不假装跑**：跳过就明说跳过；
4. **权限档沿用既有两档**：看的人看得到现状，但跑不了评测。
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from apcore import service
from apcore.api import app
from apcore.sdk.client import ApcoreClient, LocalClient
from apcore.tenancy import Identity


@pytest.fixture()
def client() -> TestClient:
    with TestClient(app) as tc:
        yield tc


def test_能问出该跑不该跑(client: TestClient) -> None:
    resp = client.get("/v1/eval/cycle")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "due" in body
    assert body["reasons"], "没给理由"
    assert body["trigger_new_samples"] > 0
    assert body["interval_days"] > 0


def test_没到点跑就明说跳过(client: TestClient) -> None:
    resp = client.post("/v1/eval/cycle/run", json={"force": False})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    if body.get("skipped"):
        assert body.get("ran") is False
        assert body.get("report") is None
    else:
        # 到点了就跑，跑完要有报告
        assert body.get("ran") is True
        assert body.get("report") is not None


def test_强制跑一轮能拿到报告(client: TestClient) -> None:
    resp = client.post("/v1/eval/cycle/run", json={"force": True})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ran"] is True
    assert body["report"] is not None
    assert body["report"]["total_cases"] >= 1
    assert body["last_run_at"], "跑完没记下进度"


def test_只读的人看得到现状但跑不了(client: TestClient) -> None:
    read_only = Identity(
        tenant_id="default",
        principal="reader",
        scopes=frozenset({"read"}),
    )
    status = service.eval_cycle_status(read_only)
    assert status.reasons

    with pytest.raises(Exception) as excinfo:
        service.eval_cycle_run(read_only)
    assert "manage_ops" in str(excinfo.value)


def test_sdk两个实现都有这两个方法() -> None:
    for cls in (ApcoreClient, LocalClient):
        assert hasattr(cls, "eval_cycle_status")
        assert hasattr(cls, "eval_cycle_run")


def test_进程内sdk能问出周期现状() -> None:
    local = LocalClient()
    status = local.eval_cycle_status()
    assert status.trigger_new_samples > 0
    assert status.reasons


def test_控制台有周期区块和薄客户端方法() -> None:
    from apcore.webui import client_js, console_page

    html = console_page()
    js = client_js()
    assert 'id="eval-cycle"' in html
    assert "loadEvalCycle" in html
    assert "evalCycleStatus" in js
    assert "evalCycleRun" in js
