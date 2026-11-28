"""控制台"不会骗人"的回归。

背景（真实发生过的事）：主人发了一条消息，服务端收到了也回复了，
但主人看到的页面是空的。原因是浏览器里跑的是**旧版页面脚本**——
浏览器缓存了旧页面，旧脚本不认识后来改过的事件格式，
于是对话区一直显示"该对话还没有内容。"

所以这里守住三件事：

1. **页面不许被缓存**（首页与薄客户端都要带"不缓存"头）；
2. **页面自带版本号**，和服务端报的对不上就自动重载一次；
3. **同一批消息只渲染一次**（渲染是整体覆盖，不是往里追加）。

第 4 条：跑完之后要以磁盘上的真实状态再渲染一遍，
免得最后一帧没送到，主人就看不到回复。
"""
from __future__ import annotations

import re

import pytest
from starlette.testclient import TestClient

from apcore.api import app
from apcore.webui import client_js, console_page, console_version


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """隔离实例：状态库落在临时目录，不碰主人真实的 .agent/。"""
    from apcore.settings import get_settings

    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    get_settings.cache_clear()
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


# --------------------------------------------------------------------------
# 1. 页面不许被缓存
# --------------------------------------------------------------------------


def test_home_page_is_not_cacheable(client):
    """首页要带"不缓存"头。

    没有这一条，主人开着几天不刷新的页面，跑的还是旧脚本——
    表现就是"我发了消息，界面一点反应都没有"。
    """
    resp = client.get("/")
    assert resp.status_code == 200
    cc = resp.headers.get("cache-control", "")
    assert "no-store" in cc, f"首页还在被缓存：{cc}"
    assert resp.headers.get("pragma", "").lower() == "no-cache"


def test_client_js_is_not_cacheable(client):
    """薄客户端同样不许缓存（页面与脚本要配套换）。"""
    resp = client.get("/static/ap-client.js")
    assert resp.status_code == 200
    cc = resp.headers.get("cache-control", "")
    assert "no-store" in cc, f"薄客户端还在被缓存：{cc}"


# --------------------------------------------------------------------------
# 2. 页面版本自检
# --------------------------------------------------------------------------


def test_meta_reports_the_console_version(client):
    """服务端要报出"控制台页面这一版"的指纹，页面拿它做比对。"""
    resp = client.get("/v1/meta")
    assert resp.status_code == 200
    reported = resp.json().get("console_version")
    assert reported, "元信息里没有控制台版本号"
    assert reported == console_version()


def test_page_carries_the_same_version_as_the_server(client):
    """页面里嵌的版本号，必须和服务端报的一致。"""
    html = client.get("/").text
    m = re.search(r"PAGE_VERSION = '([^']+)'", html)
    assert m, "页面里没有版本号"
    assert m.group(1) == client.get("/v1/meta").json()["console_version"]


def test_page_checks_its_own_version_and_reloads():
    """页面要比对版本，不一致就自动重载一次（防来回刷）。"""
    html = console_page()
    assert "function checkPageVersion()" in html
    assert "sessionStorage" in html, "重载没有防循环保护"
    assert "location.reload()" in html


# --------------------------------------------------------------------------
# 3. 渲染只渲染一次
# --------------------------------------------------------------------------


def _render_state_source() -> str:
    """取页面里 renderState 的源码。"""
    html = console_page()
    m = re.search(r"function renderState\(v\) \{.*?\n\}", html, re.S)
    assert m, "页面里没有 renderState"
    return m.group(0)


def test_render_state_replaces_instead_of_appending():
    """渲染是整体覆盖对话区，不是一段段往里追加。

    追加的话，同一批消息每收到一帧就多渲染一遍——
    主人的对话区会看到重复内容。
    """
    src = _render_state_source()
    assert "box.innerHTML = html" in src
    for bad in ("insertAdjacentHTML", "appendChild", "innerHTML +="):
        assert bad not in src, f"renderState 用了 {bad}，同一批消息会重复渲染"


def test_render_state_keeps_existing_content_when_empty():
    """对话区已经有内容时，不要被"还没有内容"冲掉。"""
    src = _render_state_source()
    assert "if (!box.innerHTML.trim())" in src


def test_run_done_refreshes_from_the_stored_state():
    """跑完之后要按磁盘上的真实状态再渲染一遍。"""
    html = console_page()
    assert "async function refreshThreadView(" in html
    assert "refreshThreadView(current)" in html, "收尾没有按真实状态重渲染"


def test_thin_client_can_read_thread_state():
    """重渲染要用薄客户端读状态，页面不自己拼 URL。"""
    js = client_js()
    assert "threadState" in js
