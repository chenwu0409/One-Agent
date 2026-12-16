"""工作台三件事：聊天贴底、长回复完整送达、任务状态看得见（契约 v20 第二十节）。

所有者 2026-12-12 实测报了三件：

1. 「每次提交信息，都会刷新到第一行，需要拉到最后才能显示最新的信息。」
2. 「刚有一次Agent的回复还未显示全。」
3. 「我刚建立了一个任务，但不知道任务的状态，是否启动，是否结束等」

这一回归盯住的是三件事各自必须成立的地方：

- **聊天贴底**：整页重绘不丢滚动位置；用户自己往上翻时不抢他的位置。
- **长回复完整送达**：后台不再从中间切断正文；上游明说没写完时才标"没写完"。
- **任务状态**：对外视图给出"有没有启动、有没有结束"，且按已落库的事实算。

不调用真实模型；任务侧走离线演练计划。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from apcore import contract, preauth, tenancy
from apcore.api import app
from apcore.tenancy import DefaultAuthorization, Tenant, TokenSpec

ROOT = Path(__file__).resolve().parents[1]

CUSTOMER_ENV = "ONE_AGENT_TASK_STATE_CUSTOMER"
APPROVER_ENV = "ONE_AGENT_TASK_STATE_APPROVER"
CUSTOMER_TOKEN = "task-state-customer-token"
APPROVER_TOKEN = "task-state-approver-token"

CUSTOMER_SCOPES = (contract.SCOPE_READ, contract.SCOPE_RUN)
APPROVER_SCOPES = tuple(contract.SCOPES)


def _tenant(root) -> Tenant:
    return Tenant(
        id="surface", home=root / "tenant", scopes=APPROVER_SCOPES, auth_required=True,
        tokens=(TokenSpec(env=CUSTOMER_ENV, principal="customer", scopes=CUSTOMER_SCOPES),
                TokenSpec(env=APPROVER_ENV, principal="admin", scopes=APPROVER_SCOPES)),
        default_authorization=DefaultAuthorization(
            preauth_id="PA-01", model_key="m27", dry=True))


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Ap-Tenant": "surface"}


@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "ap"))
    monkeypatch.setenv(CUSTOMER_ENV, CUSTOMER_TOKEN)
    monkeypatch.setenv(APPROVER_ENV, APPROVER_TOKEN)
    tenant = _tenant(tmp_path)
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"surface": tenant})
    preauth.register(scope=["model.*"], expires_at="2099-01-01",
                     source="测试租户默认授权", max_calls=50, granted_by="owner",
                     tenant_id="surface")
    with TestClient(app) as http:
        yield http, tmp_path


def _create_task(http, *, request_id: str = "task-state-1") -> str:
    response = http.post("/v3/tasks", headers=_headers(CUSTOMER_TOKEN), json={
        "client_request_id": request_id, "title": "要推进的任务",
        "spec": {"request_text": "把季度核对做完", "objective": "完成季度核对",
                 "criteria": ("核对表已生成",)}})
    assert response.status_code in (200, 201), response.text
    return response.json()["task_id"]


def _client_task(http, task_id: str) -> dict:
    response = http.get(f"/v3/tasks/{task_id}?view=client", headers=_headers(CUSTOMER_TOKEN))
    assert response.status_code == 200, response.text
    return response.json()


# --------------------------------------------------------------------- 任务状态

def test_new_task_says_it_has_not_started(workspace):
    """刚建立的任务：界面要能说清"还没启动、也没结束"。"""
    http, _root = workspace
    task_id = _create_task(http)
    task = _client_task(http, task_id)
    assert task["status"] == "not_started"
    assert task["status_label"] == "已建立，尚未启动"
    assert task["started"] is False
    assert task["finished"] is False


def test_task_list_carries_the_status_too(workspace):
    """列表页也要有状态——所有者是在列表里"看不到任务的状态"。"""
    http, _root = workspace
    task_id = _create_task(http)
    response = http.get("/v3/tasks?view=client", headers=_headers(CUSTOMER_TOKEN))
    assert response.status_code == 200, response.text
    items = {item["task_id"]: item for item in response.json()["items"]}
    assert task_id in items
    assert items[task_id]["status"] == "not_started"
    assert items[task_id]["started"] is False
    assert items[task_id]["finished"] is False


def test_waiting_for_release_is_said_out(workspace):
    """提了推进请求还没放行：说"等待放行，尚未启动"，不说"进行中"。"""
    http, _root = workspace
    task_id = _create_task(http)
    response = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                         headers=_headers(CUSTOMER_TOKEN),
                         json={"client_request_id": "start-1", "kind": "start"})
    assert response.status_code == 201, response.text
    task = _client_task(http, task_id)
    assert task["status"] == "waiting_release"
    assert "等待放行" in task["status_label"]
    assert task["started"] is False
    assert task["finished"] is False


def test_released_task_is_no_longer_not_started(workspace):
    """放行之后：至少不能说"尚未启动"——它已经动起来了。"""
    http, _root = workspace
    task_id = _create_task(http)
    request = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                        headers=_headers(CUSTOMER_TOKEN),
                        json={"client_request_id": "start-2", "kind": "start"}).json()
    released = http.post(f"/v3/workbench/start-requests/{request['request_id']}/release",
                          headers=_headers(APPROVER_TOKEN), json={"basis": "范围已确认"})
    assert released.status_code == 200, released.text
    task = _client_task(http, task_id)
    assert task["status"] != "not_started"
    assert task["started"] is True
    assert task["finished"] is False


def test_status_is_derived_from_the_recorded_facts():
    """判定口径是纯事实推导：跑着的最要紧，其余看最近发生的那件事。"""
    from apcore.workbench.task_status import status_from_facts

    now = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)

    def _run(status: str, created_at: datetime):
        return SimpleNamespace(status=status, created_at=created_at)

    def _request(status: str, requested_at: datetime, released_at=None):
        return SimpleNamespace(status=status, requested_at=requested_at, released_at=released_at)

    # 什么都没有：已建立，尚未启动。
    empty = status_from_facts(task_created_at=now)
    assert (empty.status, empty.started, empty.finished) == ("not_started", False, False)

    # 正在跑：即使同时有人提了新的推进请求，也说"进行中"。
    running = status_from_facts(
        runs=[_run("running", now)],
        starts=[_request("waiting_release", now + timedelta(minutes=1))],
        task_created_at=now)
    assert running.status == "running"
    assert running.started is True
    assert running.finished is False

    # 跑完了：结束了。
    ended = status_from_facts(runs=[_run("ended", now)], task_created_at=now)
    assert ended.status == "ended"
    assert ended.started is True
    assert ended.finished is True

    # 出错与叫停也都是"有结论了"。
    assert status_from_facts(runs=[_run("failed", now)]).finished is True
    assert status_from_facts(runs=[_run("stopped", now)]).finished is True

    # 停在要人拍板的地方：还没结束。
    waiting = status_from_facts(runs=[_run("waiting_decision", now)])
    assert waiting.status == "waiting_decision"
    assert waiting.finished is False

    # 待放行的请求比更早的收尾更新：它说了算。
    latest = status_from_facts(
        runs=[_run("ended", now)],
        starts=[_request("waiting_release", now + timedelta(minutes=5))],
        task_created_at=now)
    assert latest.status == "waiting_release"
    assert latest.started is True
    assert latest.finished is False


# ------------------------------------------------------------------ 长回复送达

def test_long_message_is_not_cut_in_the_middle():
    """正文不再从中间切断——旧上限 4000 正是"回复显示不全"的根子。"""
    from apcore import webui

    body = "这是一段很长的回复。" * 600
    assert len(body) > 4000
    message = SimpleNamespace(type="ai", content=body, tool_calls=None, name=None)
    view = webui._message_view(message)
    assert view["content"] == body
    assert view["truncated"] is False


def test_upstream_truncation_is_reported_truthfully():
    """上游明说没写完时，如实标出来——不装作完整。"""
    from apcore import webui

    message = SimpleNamespace(type="ai", content="只写了一半", tool_calls=None, name=None,
                              response_metadata={"finish_reason": "length"})
    view = webui._message_view(message)
    assert view["content"] == "只写了一半"
    assert view["truncated"] is True


def test_conversation_messages_reach_the_screen_in_full(monkeypatch):
    """工作台会话消息：正文完整送到界面。"""
    from apcore import service
    from apcore.workbench import project_api

    body = "完整的一段回复。" * 800
    raw = [{"type": "human", "content": "问题", "truncated": False},
           {"type": "ai", "content": body, "truncated": False}]
    monkeypatch.setattr(service, "thread_messages", lambda *args, **kwargs: raw)
    monkeypatch.setattr(service, "get_run",
                        lambda *args, **kwargs: SimpleNamespace(status="ended"))
    identity = tenancy.Identity(tenant_id="surface", principal="customer",
                                scopes=frozenset(CUSTOMER_SCOPES))
    status, items, _live = project_api._conversation_items("conv-x", identity, customer=True)
    assert status == "ended"
    assert len(items) == 2
    assert items[1].content == body
    assert items[1].truncated is False


def test_words_spoken_while_calling_a_tool_are_not_dropped(monkeypatch):
    """模型"边说话边调工具"时那半句话要留住——丢掉就等于少显示了一段回复。"""
    from apcore import service
    from apcore.workbench import project_api

    raw = [{"type": "ai", "content": "我先查一下天气", "tool_calls": [{"name": "w", "args": {}}]},
           {"type": "ai", "content": "", "tool_calls": [{"name": "w", "args": {}}]}]
    monkeypatch.setattr(service, "thread_messages", lambda *args, **kwargs: raw)
    monkeypatch.setattr(service, "get_run",
                        lambda *args, **kwargs: SimpleNamespace(status="ended"))
    identity = tenancy.Identity(tenant_id="surface", principal="customer",
                                scopes=frozenset(CUSTOMER_SCOPES))
    _status, items, _live = project_api._conversation_items("conv-y", identity, customer=True)
    assert len(items) == 1
    assert items[0].content == "我先查一下天气"


# ------------------------------------------------------------------ 界面那一侧

def test_chat_keeps_the_scroll_position_across_a_redraw():
    """重绘不丢滚动位置：新容器进了文档之后才贴回去。"""
    text = (ROOT / "desktop" / "renderer" / "app.js").read_text(encoding="utf-8")
    assert "function captureChatScroll" in text
    assert "function applyChatScroll" in text
    # 重绘前先记位置，重绘后（进了文档）再贴回去。
    render = text[text.index("function render()"):]
    assert "captureChatScroll();" in render
    assert "requestAnimationFrame(applyChatScroll)" in render
    # 容器还没进文档时量不出高度：那时按上一次记下的位置判断。
    assert "box.isConnected" in text
    # 用户自己翻上去的时候不抢位置。
    assert "box.scrollHeight - box.scrollTop - box.clientHeight < 60" in text


def test_desktop_task_routes_use_the_client_view():
    """任务列表与详情取对外视图——状态字段在对外视图里。

    任务列表这条路由还带一个 `section`（契约 v46 第四十五节）：
    日常（默认）／归档／已删除三个分区各算各的。
    """
    text = (ROOT / "desktop" / "main.cjs").read_text(encoding="utf-8")
    assert "clientQuery('project_id', 'after', 'section')" in text
    assert "`/v3/tasks/${id('taskId')}?view=client`" in text


def test_task_page_shows_started_and_finished():
    """界面要直接说"是否启动、是否结束"，不让用户自己猜。"""
    text = (ROOT / "desktop" / "renderer" / "app.js").read_text(encoding="utf-8")
    assert "function taskStatusText" in text
    assert "是否启动" in text
    assert "是否结束" in text
    assert "taskStatusText(item)" in text
    assert "taskStatusText(detail.task)" in text


def test_client_view_schema_carries_the_status_fields():
    """对外视图的形状里有状态字段（OpenAPI 里能看到）。"""
    schema = app.openapi()["components"]["schemas"]["TaskClientView"]["properties"]
    for name in ("status", "status_label", "started", "finished", "updated_at"):
        assert name in schema, name
