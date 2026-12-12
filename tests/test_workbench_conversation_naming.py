"""会话命名口径的回归（契约第十一节）。

五件事必须同时成立：

1. **不命名也能建会话**——标题为空＝"还没起名"，不是用户给过名字；
2. **第一条问题发出后自动命名**——用第一条问题正文截取（前 20 字，换行折成空格，超出加"…"）；
3. **用户改名后不被自动命名覆盖**——标题一旦非空就不再被改写；
4. **他人不能改名**——只允许会话所有者本人改，他人 403；
5. **长问题按 20 字截断加省略号**。
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.tenancy import Tenant, TokenSpec


@pytest.fixture()
def clients(tmp_path, monkeypatch):
    from apcore import tenancy

    monkeypatch.setenv("AP_WORKBENCH_TEST_N_A", "token-a")
    monkeypatch.setenv("AP_WORKBENCH_TEST_N_B", "token-b")
    scopes = (contract.SCOPE_READ, contract.SCOPE_RUN)
    tenant = Tenant(
        id="naming-test", home=tmp_path / "tenant", scopes=scopes,
        tokens=(
            TokenSpec(env="AP_WORKBENCH_TEST_N_A", principal="alice", scopes=scopes),
            TokenSpec(env="AP_WORKBENCH_TEST_N_B", principal="bob", scopes=scopes),
        ),
        auth_required=True,
    )
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"naming-test": tenant})
    client = TestClient(app)

    def call(actor, method, path, **kwargs):
        return client.request(
            method, path, headers={"Authorization": f"Bearer token-{actor}",
                                   "X-Ap-Tenant": "naming-test"}, **kwargs,
        )

    return call


@pytest.fixture()
def project_id(clients):
    response = clients("a", "POST", "/v3/workbench/projects",
                       json={"client_request_id": "np", "name": "命名项目"})
    assert response.status_code == 201, response.text
    return response.json()["project_id"]


def test_conversation_can_be_created_without_a_name(clients, project_id):
    """不命名也能建：标题为空，界面显示占位名"新会话"。"""
    response = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                       json={"client_request_id": "c-empty"})
    assert response.status_code == 201, response.text
    assert response.json()["title"] == ""
    listed = clients("a", "GET", f"/v3/workbench/projects/{project_id}/conversations").json()["items"]
    assert [item["title"] for item in listed] == [""]


def test_first_message_names_the_conversation_from_its_text(clients, project_id, monkeypatch):
    """第一条问题发出后，系统用这条问题的正文给会话取名。"""
    from apcore import service

    monkeypatch.setattr(service, "submit_run", lambda request, identity: None)
    conversation_id = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                              json={"client_request_id": "c-auto"}).json()["conversation_id"]
    sent = clients("a", "POST", f"/v3/workbench/conversations/{conversation_id}/messages",
                   json={"client_request_id": "m1", "content": "帮我整理客户访谈纪要",
                         "use_project_files": False})
    assert sent.status_code == 202, sent.text
    assert clients("a", "GET", f"/v3/workbench/conversations/{conversation_id}").json()["title"] == \
        "帮我整理客户访谈纪要"


def test_auto_name_uses_the_first_message_only_and_never_overwrites_a_user_name(
        clients, project_id, monkeypatch):
    """自动命名只发生一次；用户改过的名字不会被后续消息改回去。"""
    from apcore import service

    monkeypatch.setattr(service, "submit_run", lambda request, identity: None)
    conversation_id = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                              json={"client_request_id": "c-keep"}).json()["conversation_id"]
    clients("a", "POST", f"/v3/workbench/conversations/{conversation_id}/messages",
            json={"client_request_id": "m1", "content": "第一条问题", "use_project_files": False})
    assert clients("a", "GET", f"/v3/workbench/conversations/{conversation_id}").json()["title"] == "第一条问题"
    # 第二条消息不改写已有的名字。
    clients("a", "POST", f"/v3/workbench/conversations/{conversation_id}/messages",
            json={"client_request_id": "m2", "content": "换个说法的问题", "use_project_files": False})
    assert clients("a", "GET", f"/v3/workbench/conversations/{conversation_id}").json()["title"] == "第一条问题"
    # 用户自己改名后，后续消息同样不改写。
    renamed = clients("a", "POST", f"/v3/workbench/conversations/{conversation_id}/rename",
                      json={"title": "我自己起的名字"})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["title"] == "我自己起的名字"
    clients("a", "POST", f"/v3/workbench/conversations/{conversation_id}/messages",
            json={"client_request_id": "m3", "content": "再问一句", "use_project_files": False})
    assert clients("a", "GET", f"/v3/workbench/conversations/{conversation_id}").json()["title"] == "我自己起的名字"


def test_only_the_owner_can_rename(clients, project_id):
    """只有会话所有者本人能改名；别人 403。"""
    conversation_id = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                              json={"client_request_id": "c-owner"}).json()["conversation_id"]
    assert clients("b", "POST", f"/v3/workbench/conversations/{conversation_id}/rename",
                   json={"title": "别人乱改"}).status_code == 403
    assert clients("a", "GET", f"/v3/workbench/conversations/{conversation_id}").json()["title"] == ""


def test_long_question_is_truncated_with_an_ellipsis(clients, project_id, monkeypatch):
    """长问题按 20 字截取，超出加省略号；换行折成空格。"""
    from apcore import service

    monkeypatch.setattr(service, "submit_run", lambda request, identity: None)
    conversation_id = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                              json={"client_request_id": "c-long"}).json()["conversation_id"]
    question = "这是一段很长的问题需要按规则截取并且在末尾加上省略号才对"
    clients("a", "POST", f"/v3/workbench/conversations/{conversation_id}/messages",
            json={"client_request_id": "m1", "content": question, "use_project_files": False})
    title = clients("a", "GET", f"/v3/workbench/conversations/{conversation_id}").json()["title"]
    assert title == question[:20] + "…"
    assert len(title) == 21

    # 换行折成空格：多行问题取名后是一行。
    other = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                    json={"client_request_id": "c-lines"}).json()["conversation_id"]
    clients("a", "POST", f"/v3/workbench/conversations/{other}/messages",
            json={"client_request_id": "m-lines", "content": "第一行\n第二行", "use_project_files": False})
    assert clients("a", "GET", f"/v3/workbench/conversations/{other}").json()["title"] == "第一行 第二行"


def test_rename_only_changes_the_title(clients, project_id):
    """改名只动标题：归属、可见性、消息一律不动。"""
    conversation_id = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                              json={"client_request_id": "c-only"}).json()["conversation_id"]
    before = clients("a", "GET", f"/v3/workbench/conversations/{conversation_id}").json()
    clients("a", "POST", f"/v3/workbench/conversations/{conversation_id}/rename",
            json={"title": "新的名字"})
    after = clients("a", "GET", f"/v3/workbench/conversations/{conversation_id}").json()
    assert after["title"] == "新的名字"
    assert after["conversation_id"] == before["conversation_id"]
    assert after["project_id"] == before["project_id"]
    assert after["created_at"] == before["created_at"]
    # 归属没变：别人照样看不见、改不了。
    assert clients("b", "GET", f"/v3/workbench/conversations/{conversation_id}").status_code == 403
    assert clients("b", "POST", f"/v3/workbench/conversations/{conversation_id}/rename",
                   json={"title": "别人改"}).status_code == 403
