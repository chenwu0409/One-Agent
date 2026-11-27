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


@pytest.fixture(autouse=True)
def eval_env(tmp_path, monkeypatch):
    """临时目录隔离：这份测试会真的跑一轮评测，不能写进真实的 .agent/。

    评测周期跑完会把进度记到「当前租户的 state/eval_cycle.json」——
    不隔离的话，测试就会往主人真实的 `.agent/state/` 里写一份，
    那是运行产物，污染了还得手动删。
    """
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(tmp_path / "samples"))
    monkeypatch.setenv("AP_STATE_DB", str(tmp_path / "cp.db"))
    from apcore.settings import get_settings

    get_settings.cache_clear()

    from apcore.checkpoint import store as store_mod
    from apcore.checkpoint.store import get_store

    store = get_store()
    try:
        yield store
    finally:
        for key, st in list(store_mod._STORES.items()):
            if str(st.db_path).startswith(str(tmp_path)):
                try:
                    st.close()
                except Exception:  # noqa: BLE001
                    pass
                store_mod._STORES.pop(key, None)
        get_settings.cache_clear()


@pytest.fixture()
def client() -> TestClient:
    with TestClient(app) as tc:
        yield tc


def test_跑一轮只写进临时目录不碰真实的_dot_agent(eval_env, tmp_path) -> None:
    """跑一轮评测，进度必须落在临时目录里，不能写进主人真实的 .agent/。"""
    from apcore.eval import cycle as cycle_mod

    with TestClient(app) as tc:
        resp = tc.post("/v1/eval/cycle/run", json={"force": True})
        assert resp.status_code == 200, resp.text

    path = cycle_mod.state_path()
    assert str(tmp_path) in str(path), f"评测进度写到了临时目录外面：{path}"
    assert path.exists(), "跑完一轮却没记下进度"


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
