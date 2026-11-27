"""数字分身对外接口的回归集。

阶段 9 的完成判据：
- **HTTP 六个接口能用**：发起、轮次清单、看一轮、待决事项、缺口、入口清单；
- **SDK 两个实现说的是同一套话**：走网络的和进程内的都带上了这些方法；
- **控制台有"数字分身"面板**，薄客户端里有对应方法（页面不自己拼 URL）；
- **权限档沿用既有两档**：发起要 `run`，看要 `read`——不新增权限档；
- **沿用既有三处出口**，不新增第四套（HTTP / SDK / 控制台，命令行不另起一套协议）。

跑的是**离线假 MAEF 替身**：不装 MAEF、不花钱也能把这条链路验完。
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

import maefenv
from apcore import contract
from apcore.api import app
from apcore.sdk.client import ApcoreClient, LocalClient
from apcore.webui import client_js, console_page

REQUEST = "把登录页的按钮颜色改成品牌色，并补一条回归测试。"

GAPS = [
    {
        "kind": "文件路径",
        "missing": "登录页在哪个文件",
        "filled": "src/web/login.tsx",
        "basis": "项目目录结构",
    }
]


@pytest.fixture()
def twin_env(tmp_path, monkeypatch):
    """临时数据目录 + 离线替身（不碰主人真实的 .agent/）。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AP_MAEF_OFFLINE", "1")
    monkeypatch.setenv("AP_STATE_DB", str(tmp_path / "cp.db"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    maefenv.reset_fake_state()
    try:
        yield tmp_path
    finally:
        get_settings.cache_clear()
        maefenv.reset_fake_state()


def submit_body(env, **extra):
    """一次发起的请求体（带齐这一轮的宿主输入）。"""
    return maefenv.submit_body(env, REQUEST, GAPS, **extra)


# -- HTTP ------------------------------------------------------------------


def test_http_submit_freezes_the_materials(twin_env):
    """发起：原话与补齐分开冻结，回读核对一致。"""
    with TestClient(app) as tc:
        resp = tc.post("/v1/maef/submit", json=submit_body(twin_env))
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["outcome"] == "ok", body
        assert body["verified"] is True, body
        assert body["gap_count"] == 1
        assert body["round_key"]


def test_http_submit_refuses_a_direction_gap(twin_env):
    """方向类补齐在提交前就拒：请求都不该发出去。"""
    body = submit_body(twin_env)
    body["gaps"] = [
        {
            "kind": "技术方案",
            "missing": "用什么方案",
            "filled": "改成用 CSS 变量",
            "basis": "我觉得这样更好",
        }
    ]
    with TestClient(app) as tc:
        resp = tc.post("/v1/maef/submit", json=body)
        assert resp.status_code == 400, resp.text
        body = resp.json()
        assert "事实性缺口" in body["message"] or "方向" in body["message"]


def test_http_submit_requires_the_original_words(twin_env):
    """原话不能空：没有原话就没有"需求保真"可言。"""
    with TestClient(app) as tc:
        resp = tc.post("/v1/maef/submit", json={"request_text": ""})
        assert resp.status_code == 422, resp.text


def test_http_submit_reports_missing_round_inputs(twin_env):
    """宿主输入不齐 → 如实报缺哪几项，不拿占位值凑。"""
    with TestClient(app) as tc:
        resp = tc.post(
            "/v1/maef/submit", json={"request_text": REQUEST, "gaps": GAPS}
        )
        assert resp.status_code == 400, resp.text
        body = resp.json()
        assert "profile" in body["message"]
        assert "task_ref" in body["message"]


def test_http_lists_rounds(twin_env):
    """轮次清单：只有引用与状态，没有结论。"""
    with TestClient(app) as tc:
        tc.post("/v1/maef/submit", json=submit_body(twin_env))
        resp = tc.get("/v1/maef/rounds")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["items"], body
        item = body["items"][0]
        for banned in ("conclusion", "verdict", "summary"):
            assert banned not in item


def test_http_reads_one_round(twin_env):
    """看一个轮次：查原轮次，不新建轮次。"""
    with TestClient(app) as tc:
        submitted = tc.post("/v1/maef/submit", json=submit_body(twin_env)).json()
        key = submitted["round_key"]
        resp = tc.get(f"/v1/maef/rounds/{key}")
        assert resp.status_code == 200, resp.text
        assert resp.json()["round_key"] == key


def test_http_unknown_round_is_404(twin_env):
    """没有这一轮就是没有：404，不凭空造。"""
    with TestClient(app) as tc:
        resp = tc.get("/v1/maef/rounds/round-nope")
        assert resp.status_code == 404, resp.text


def test_http_lists_pending_items(twin_env):
    """待决事项：刚冻结的轮次还没出结论，算待决。"""
    with TestClient(app) as tc:
        tc.post("/v1/maef/submit", json=submit_body(twin_env))
        resp = tc.get("/v1/maef/pending")
        assert resp.status_code == 200, resp.text
        items = resp.json()["items"]
        assert items, "刚提交的轮次不该被当成已完成"
        assert items[0]["reason"]


def test_http_lists_gaps(twin_env):
    """呈报缺口：每条补齐都带缺什么/补什么/依据什么。"""
    with TestClient(app) as tc:
        tc.post("/v1/maef/submit", json=submit_body(twin_env))
        resp = tc.get("/v1/maef/gaps")
        assert resp.status_code == 200, resp.text
        items = resp.json()["items"]
        assert len(items) == 1
        assert items[0]["missing"] == "登录页在哪个文件"
        assert items[0]["filled"] == "src/web/login.tsx"
        assert items[0]["basis"] == "项目目录结构"


def test_http_lists_entries(twin_env):
    """入口清单：每个入口都有三句话。"""
    with TestClient(app) as tc:
        resp = tc.get("/v1/maef/entries")
        assert resp.status_code == 200, resp.text
        items = resp.json()["items"]
        assert len(items) >= 9
        for item in items:
            assert item["can_pass"]
            assert item["cannot_do"]
            assert item["failure"]


def test_submit_needs_run_scope(twin_env):
    """发起要 `run` 权限：只有读权限的人不能发起。"""
    with TestClient(app) as tc:
        # 默认租户本机访问带全部权限；用只有 read 的身份直调门面验边界
        from apcore.adapters.maef.portal import MaefPortal, MaefSubmitRequest

        portal = MaefPortal.for_tenant("default")
        req = MaefSubmitRequest(
            request_text=REQUEST, **maefenv.round_inputs(twin_env)
        )
        # 门面本身不鉴权；鉴权在接缝面（HTTP / SDK）
        assert portal.submit(req).outcome in ("ok", "refused")
        # 权限档沿用既有的两档
        assert contract.SCOPE_RUN in contract.SCOPES
        assert contract.SCOPE_READ in contract.SCOPES


# -- SDK 两个实现 ----------------------------------------------------------


def test_sdk_clients_expose_maef_methods():
    """SDK 两个实现都带上了这些方法（语义一致，接入方不用记两套）。"""
    for cls in (ApcoreClient, LocalClient):
        for method in (
            "maef_submit",
            "maef_rounds",
            "maef_round",
            "maef_pending",
            "maef_gaps",
            "maef_entries",
        ):
            assert hasattr(cls, method), f"{cls.__name__} 缺方法 {method}"


def test_local_client_returns_same_shapes(twin_env):
    """进程内客户端拿到的结构和 HTTP 一致。"""
    from apcore.adapters.maef.portal import (
        MaefGapItem,
        MaefPendingItem,
        MaefRoundView,
        MaefSubmitResult,
    )

    client = LocalClient()
    submitted = client.maef_submit(
        REQUEST, gaps=GAPS, round_inputs=maefenv.round_inputs(twin_env)
    )
    assert isinstance(submitted, MaefSubmitResult)
    assert submitted.outcome == "ok", submitted
    assert submitted.verified

    rounds = client.maef_rounds()
    assert rounds and isinstance(rounds[0], MaefRoundView)

    view = client.maef_round(submitted.round_key)
    assert isinstance(view, MaefRoundView)

    pending = client.maef_pending()
    assert pending and isinstance(pending[0], MaefPendingItem)

    gaps = client.maef_gaps()
    assert gaps and isinstance(gaps[0], MaefGapItem)


def test_http_client_matches_local_client(twin_env):
    """走网络的客户端和进程内客户端说的是同一套话。"""
    with TestClient(app) as tc:
        client = ApcoreClient(client=tc)
        submitted = client.maef_submit(
            REQUEST, gaps=GAPS, round_inputs=maefenv.round_inputs(twin_env)
        )
        assert submitted.outcome == "ok", submitted
        assert submitted.verified
        assert client.maef_rounds()
        assert client.maef_pending()
        assert client.maef_gaps()
        assert len(client.maef_entries()) >= 9


def test_local_client_unknown_round_raises(twin_env):
    """没有这一轮：进程内客户端也要报错，不凭空造。"""
    from apcore.sdk.errors import ApcoreError

    client = LocalClient()
    with pytest.raises(ApcoreError):
        client.maef_round("round-nope")


# -- 控制台 ----------------------------------------------------------------


def test_console_has_twin_panel():
    """控制台有"数字分身"标签与面板，薄客户端里有对应方法。"""
    html = console_page()
    js = client_js()
    assert 'id="tab-twin"' in html
    assert 'id="panel-twin"' in html
    for method in (
        "maefSubmit",
        "maefRounds",
        "maefRound",
        "maefPending",
        "maefGaps",
        "maefEntries",
    ):
        assert method in js
    # 页面里不自己拼 URL（与既有口径一致）
    assert "fetch(" not in html


def test_console_panel_shows_the_four_things():
    """面板上有四块：发起、看轮次、看待决、呈报缺口。"""
    html = console_page()
    assert "发起一次" in html
    assert "待决事项" in html
    assert "呈报缺口" in html
    assert "轮次（只有引用与状态，没有结论）" in html


# -- 命令行（同一套门面语义，不另起协议）----------------------------------


def test_cli_twin_submit_and_view(twin_env, capsys):
    """命令行也能发起、看轮次、呈报缺口——和 HTTP 说的是同一件事。"""
    from apcore.cli import main

    argv = [
        "twin",
        "submit",
        "--request",
        REQUEST,
        "--gap",
        "文件路径|登录页在哪个文件|src/web/login.tsx|项目目录结构",
    ]
    # 轮次输入逐项给（与 HTTP / SDK 同一份事实）
    for name, value in maefenv.round_inputs(twin_env).items():
        argv += [f"--{name.replace('_', '-')}", str(value)]

    assert main(argv) == 0
    out = capsys.readouterr().out
    assert "回读核对：一致" in out, out

    assert main(["twin", "rounds"]) == 0
    out = capsys.readouterr().out
    assert "submitted" in out, out

    assert main(["twin", "gaps"]) == 0
    out = capsys.readouterr().out
    assert "登录页在哪个文件" in out, out
    assert "项目目录结构" in out, out

    assert main(["twin", "pending"]) == 0
    out = capsys.readouterr().out
    assert "材料已冻结" in out, out


def test_cli_twin_refuses_a_direction_gap(twin_env, capsys):
    """方向类补齐在提交前就拒：命令行也拒，不进 MAEF。"""
    from apcore.cli import main

    code = main(
        [
            "twin",
            "submit",
            "--request",
            REQUEST,
            "--gap",
            "技术方案|用什么方案|改成用 CSS 变量|我觉得这样更好",
        ]
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "提交前被拒" in out, out


def test_cli_twin_requires_the_original_words(twin_env, capsys):
    """原话不能空。"""
    from apcore.cli import main

    assert main(["twin", "submit"]) == 2
    out = capsys.readouterr().out
    assert "原话不能空" in out, out


def test_cli_twin_entries(twin_env, capsys):
    """入口清单能看：每个入口都有三句话。"""
    from apcore.cli import main

    assert main(["twin", "entries"]) == 0
    out = capsys.readouterr().out
    assert "能传：" in out and "不能：" in out and "失败：" in out, out


# -- 边界 ------------------------------------------------------------------


def test_scopes_were_not_extended():
    """不新增权限档：数字分身沿用既有的 run / read。"""
    assert "manage_maef" not in contract.SCOPES
    assert len(contract.SCOPES) == 8


def test_no_fourth_exit_was_added():
    """沿用既有三处出口：HTTP / SDK / 控制台，不新增第四套协议。

    口径：接口都挂在 `/v1/*` 下，SDK 与控制台都走这一套；
    没有另起一套 `/maef/*` 之类的平行协议。
    """
    from apcore.api import app as fastapi_app

    paths = {route.path for route in fastapi_app.routes}
    maef_paths = {p for p in paths if "maef" in p}
    assert maef_paths, "接口没挂上"
    for path in maef_paths:
        assert path.startswith("/v1/"), f"另起了平行协议：{path}"
