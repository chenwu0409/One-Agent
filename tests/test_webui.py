"""控制台回归集：页面能出、状态能读、路由都在。"""
from __future__ import annotations

import sys

from apcore.checkpoint.store import CheckpointStore
from apcore.fake import fake_factory
from apcore.graph import build_graph
from apcore.webui import client_js, console_page, thread_view


def test_console_page_is_self_contained():
    """页面不引外部 CDN（内网/离线可用），请求统一走薄客户端。"""
    from apcore.webui import client_js

    html = console_page()
    assert "apcore 控制台" in html
    assert "http://" not in html.replace("http://127.0.0.1", "")
    # 页面里不再自己拼 URL：请求都交给 ap-client.js
    assert "/static/ap-client.js" in html
    assert "fetch(" not in html
    js = client_js()
    assert "fetch(" in js and "/v1/" in js


def test_thread_view_exposes_messages(tmp_path):
    """控制台读的是 checkpoint 里的真实状态，不是另存一份对话。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    try:
        app = build_graph(thread_id="ui-1", model_factory=fake_factory(), checkpointer=store.saver)
        app.invoke(
            {"messages": [{"role": "user", "content": "看一下 README"}], "task": "看一下 README"},
            config={"configurable": {"thread_id": "ui-1"}},
        )
        view = thread_view("ui-1", store)
        assert view["exists"] is True
        assert view["task"] == "看一下 README"
        assert len(view["messages"]) >= 3
        assert view["messages"][0]["type"] == "human"
        assert view["checkpoint_id"]
    finally:
        store.close()


def test_thread_view_of_unknown_thread():
    view = thread_view("does-not-exist")
    assert view["exists"] is False
    assert view["messages"] == []


def test_console_unwraps_the_event_envelope():
    """控制台要把事件信封拆开再渲染。

    服务端发的是 `{"type","ts","data"}`，界面拿到的必须是信封里那份内容——
    不拆的话对话区会一直显示"该对话还没有内容。"。
    """
    html = console_page()
    assert "function evPayload(" in html, "控制台没有拆事件信封的函数"
    assert "renderState(evPayload(ev))" in html, "状态事件没有拆信封就渲染"

    js = client_js()
    assert "unwrapEvent" in js, "薄客户端没有拆事件信封"


def test_api_exposes_console_routes():
    from apcore.api import app

    paths = {getattr(r, "path", "") for r in app.routes}
    for p in (
        "/",
        "/api/console/threads",
        "/api/console/state/{thread_id}",
        "/api/console/stream/{thread_id}",
        "/runs",
        "/threads/{thread_id}/replay",
        "/api/approvals",
        "/api/approvals/{approval_id}",
        "/runs/{thread_id}/resume",
    ):
        assert p in paths, f"缺少控制台路由: {p}"


# --------------------------------------------------------------------------
# 控制台四个治理面板（约束 / 令牌 / 审计 / 租户）
# --------------------------------------------------------------------------

# 面板名字 → 页面上的 tab 入口 id
PANELS = ("constraints", "tokens", "audit", "tenants")


def test_console_has_four_governance_panels():
    """四个面板的入口与容器都在页面上（不是只在文档里承诺过）。"""
    html = console_page()
    for panel in PANELS:
        assert f'id="tab-{panel}"' in html, f"缺 {panel} 面板的入口"
        assert f'id="panel-{panel}"' in html, f"缺 {panel} 面板的容器"


def test_console_client_has_panel_methods():
    """薄客户端里有四个面板要用的方法（页面不自己拼 URL）。"""
    js = client_js()
    for method in (
        "listConstraints", "revokeConstraint",
        "issueToken", "listTokens", "revokeToken",
        "listAudit", "auditSummary", "exportAudit", "scanSecrets",
        "listTenants", "createTenant", "disableTenant", "enableTenant",
    ):
        assert method + ":" in js or method + "(" in js, f"薄客户端缺方法 {method}"


def test_console_does_not_handcraft_urls():
    """页面里不自己发请求——统一走 ap-client.js（既有口径）。"""
    html = console_page()
    assert "fetch(" not in html


def test_console_js_syntax_is_valid():
    """控制台的两处脚本语法要过 node --check（没装 node 就跳过）。"""
    import shutil
    import subprocess
    import tempfile
    from pathlib import Path

    node = shutil.which("node")
    if not node:
        return
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from check_console_js import inline_script

    html = console_page()
    with tempfile.TemporaryDirectory(prefix="apcore-js-test-") as tmp:
        for name, code in (
            ("ap-client.js", client_js()),
            ("console-inline.js", inline_script(html)),
        ):
            target = Path(tmp) / name
            target.write_text(code, encoding="utf-8")
            proc = subprocess.run(
                [node, "--check", str(target)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            assert proc.returncode == 0, f"{name} 语法有问题：{proc.stderr}"


def test_console_panels_hit_real_endpoints(tmp_path, monkeypatch):
    """四个面板背后的接口真的能用（对着真实 HTTP 走一遍）。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    from starlette.testclient import TestClient

    from apcore.api import app

    with TestClient(app) as tc:
        # 约束面板
        assert tc.get("/v1/constraints").status_code == 200
        # 令牌面板：签发 → 明文只这一次 → 吊销
        issued = tc.post(
            "/v1/tokens", json={"principal": "ui", "scopes": ["read"], "label": "面板"}
        )
        assert issued.status_code == 200, issued.text
        secret = issued.json()["secret"]
        token_id = issued.json()["token"]["id"]
        assert secret
        listed = tc.get("/v1/tokens").json()["items"]
        assert all("secret" not in t for t in listed), "台账里漏出了明文令牌"
        assert tc.post(f"/v1/tokens/{token_id}/revoke").status_code == 200
        # 租户面板：新建 → 停用 → 启用
        assert tc.post(
            "/v1/tenants", json={"tenant_id": "ui-team", "name": "界面组", "scopes": ["run"]}
        ).status_code == 200
        assert tc.post("/v1/tenants/ui-team/disable").status_code == 200
        assert tc.post("/v1/tenants/ui-team/enable").status_code == 200
        # 审计面板：查 / 概览 / 导出 / 体检
        assert tc.get("/v1/audit").status_code == 200
        assert tc.get("/v1/audit/summary").status_code == 200
        assert tc.get("/v1/audit/export?fmt=csv").status_code == 200
        assert tc.post("/v1/audit/scan").status_code == 200

