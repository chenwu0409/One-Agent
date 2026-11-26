"""控制台回归集：页面能出、状态能读、路由都在。"""
from __future__ import annotations

from apcore.checkpoint.store import CheckpointStore
from apcore.fake import fake_factory
from apcore.graph import build_graph
from apcore.webui import console_page, thread_view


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
