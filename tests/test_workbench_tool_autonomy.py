"""对话链路的工具自主权：用户只授权，不负责提供接口。

所有者口径（2026-12-12）：天气这类事应该发给模型自己去查，
而不是让用户先指定"用哪个接口、哪个方法、哪个 MCP"。
用户大部分时候并不知道该调用哪些工具——能自己搞定的，就该自己搞定。

这几条测试盯住三件事：
1. 对话链路默认就绑着只读联网的工具（不用用户先开）。
2. "用户只授权、不提供接口"这条硬约束每轮都在系统层载荷里。
3. 运行凭据能还原同一套工具（同一轮次不换条件）。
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

    monkeypatch.setenv("AP_WORKBENCH_TOOL_A", "token-a")
    monkeypatch.setenv("AP_WORKBENCH_TOOL_C", "token-c")
    scopes = (contract.SCOPE_READ, contract.SCOPE_RUN)
    tenant = Tenant(
        id="tool-test", home=tmp_path / "tenant", scopes=scopes,
        tokens=(
            TokenSpec(env="AP_WORKBENCH_TOOL_A", principal="alice", scopes=scopes),
            # 带"人批准"权限的身份：看得见待批清单，也能下结论。
            TokenSpec(env="AP_WORKBENCH_TOOL_C", principal="carol",
                      scopes=(*scopes, contract.SCOPE_APPROVE)),
        ),
        auth_required=True,
    )
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"tool-test": tenant})
    client = TestClient(app)

    def call(actor, method, path, **kwargs):
        return client.request(
            method, path, headers={"Authorization": f"Bearer token-{actor}",
                                   "X-Ap-Tenant": "tool-test"}, **kwargs,
        )

    return call


def test_conversation_binds_readonly_network_tools_without_being_asked(clients, monkeypatch):
    """对话链路默认就有只读联网能力：用户不必先指定接口或 MCP。"""
    from apcore import service

    project_id = clients("a", "POST", "/v3/workbench/projects",
                         json={"client_request_id": "p1", "name": "日常"}).json()["project_id"]
    conversation_id = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                              json={"client_request_id": "c1", "title": "天气"}).json()["conversation_id"]
    sent = []
    monkeypatch.setattr(service, "submit_run",
                        lambda request, identity: sent.append((request, identity)))
    response = clients("a", "POST",
                       f"/v3/workbench/conversations/{conversation_id}/messages",
                       json={"client_request_id": "m1", "content": "广州今天天气怎么样？"})
    assert response.status_code == 202
    assert len(sent) == 1
    request = sent[0][0]
    assert request.tools is True
    assert request.tool_set == "readonly_network"


def test_readonly_network_tool_set_only_covers_readonly_network_tools():
    """只读联网这一套里没有写文件、也没有跑命令——自主不等于放开手脚。

    委派入口（`delegate_task`）**在**这一套里：所有者 2026-12-17 晚定的是
    「要不要派由 Agent 自己按触发条件判断」——没有这个选项，那条口径在对话轮里
    根本执行不了（2026-12-17 下午「广州马拉松怎么穿搭」那一轮就是这么空转的）。
    派出去的角色仍从受控选项目录里选，只读角色自动放行、会改文件的角色要人点头。
    """
    from apcore import tools

    names = {tool.name for tool in tools.tool_set(tools.TOOL_SET_READONLY_NETWORK)}
    # read_fetched 是"读回自己刚落的盘"：只读，且只许读 archive 目录里的落盘文件。
    # 没有它，模型拿到长页面就永远拿不到正文（实测：一条消息空转到二十来万 token）。
    # update_todos 是"报自己的待办清单"（契约 v42 第四十二节）：
    # 只写本会话自己的清单，不读文件、不碰项目、不跑命令——所以它进得了这套。
    # delegate_task 是"派子 Agent"的入口：本身不改任何状态，写不写文件由派出去的角色说了算。
    assert names == {
        "http_fetch", "web_search", "weather_forecast", "read_fetched", "update_todos",
        "delegate_task",
    }
    assert "write_file" not in names
    assert "run_shell" not in names
    # 名字不认识就当空：不认识的工具集不能悄悄变成"全套工具"。
    assert tools.tool_set("no-such-set") == []


def test_readonly_network_tools_do_not_need_approval():
    """只读联网工具免审：不然每查一次天气都要人批一次，就没自主可言。"""
    from apcore import sandbox

    for name in ("http_fetch", "web_search", "weather_forecast", "read_fetched"):
        assert sandbox.classify(name).action == sandbox.ALLOW
    # 改动类的仍然是"改动必审"。
    assert sandbox.classify("write_file").action == sandbox.APPROVE


def test_product_constraint_tells_the_model_not_to_ask_for_interfaces():
    """硬约束每轮都在系统层载荷里：不许回头找用户要接口。"""
    from apcore.memory.assemble import build_payload

    body, _ = build_payload([], goal="查一下广州今天的天气")
    text = "\n".join(str(message.content) for message in body)
    assert "不要向用户索要网址、接口地址、方法名或 MCP 服务" in text
    assert "用户只负责授权与拍板" in text
    # 没有目标的那一轮也得带着（不能靠"这轮刚好提到"）。
    body, _ = build_payload([])
    text = "\n".join(str(message.content) for message in body)
    assert "不要向用户索要网址、接口地址、方法名或 MCP 服务" in text


def test_run_credentials_restore_the_same_tool_set():
    """同一轮次不换条件：续跑要能还原出同一套工具。"""
    from apcore import runcfg

    creds = runcfg.build(tools=True, tool_set="readonly_network")
    assert creds[runcfg.FIELD_TOOL_SET] == "readonly_network"
    resolved = runcfg.reconcile(creds, tools=None, model=None, profile=None, scenario=None)
    assert resolved[runcfg.FIELD_TOOL_SET] == "readonly_network"
    # 想在这一轮里换工具集 → 拒绝，让人开新一轮。
    with pytest.raises(runcfg.ResumeCredentialsConflict):
        runcfg.reconcile(creds, tools=None, model=None, profile=None, scenario=None,
                         tool_set="project")


def test_graph_binds_the_named_tool_set(clients, monkeypatch):
    """图里绑的确实是那一套工具（不是又落回零工具）。"""
    from apcore import graph

    captured = {}
    original = graph.build_graph

    def spy(**kwargs):
        captured.update(kwargs)
        return original(**kwargs)

    monkeypatch.setattr(graph, "build_graph", spy)
    from apcore import service

    from apcore.service import RunRequest  # noqa: F401  (直接引用契约类)

    request = RunRequest(task="查天气", thread_id="conv-tools", tools=True,
                         tool_set="readonly_network", dry=True)
    service._invoke("conv-tools", request, "tool-test")
    assert captured.get("tool_set") == "readonly_network"
    assert captured.get("tools_enabled") is True


def test_customer_sees_pending_approvals_and_only_approver_can_decide(clients, monkeypatch):
    """可批入口：看得见（客户侧界面要用），批得了要有人批准权限。"""
    from apcore import approvals

    record = approvals.PendingApproval(
        id="ap-test-1", thread_id="conv-1",
        items=[approvals.ApprovalItem(call_id="c1", tool="write_file",
                                      args={"path": "a.txt"},
                                      summary="写入文件 a.txt",
                                      reason="会改动项目文件")],
    )
    monkeypatch.setattr(approvals, "pending",
                        lambda thread_id=None: [record] if thread_id in (None, "conv-1") else [])
    monkeypatch.setattr(approvals, "find",
                        lambda approval_id: record if approval_id == record.id else None)
    monkeypatch.setattr(approvals, "decide",
                        lambda approval_id, decision, only=None: record)

    listed = clients("a", "GET", "/v1/approvals")
    assert listed.status_code == 200
    assert listed.json()["items"][0]["id"] == "ap-test-1"
    # 客户能看见待批清单，但下结论要"人批准"权限——看得见与批得了是两件事。
    refused = clients("a", "POST", "/v1/approvals/ap-test-1", json={"decision": "approve"})
    assert refused.status_code == 403
    approved = clients("c", "POST", "/v1/approvals/ap-test-1", json={"decision": "approve"})
    assert approved.status_code == 200
