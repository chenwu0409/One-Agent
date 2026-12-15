"""对话口径：聊天不是任务。

实测出来的毛病（2026-12-12）：工作台里发一句"hello"，
Agent 答的是一整份项目状态汇报（还带着 P0/P1/P2/P3 和一串验收数字），
结尾还写了个【待批】——界面因此凭空弹出一张"等你拍板"的卡片。

根因不是模型不听话，是**口径错了**：
- 每轮都把用户这句话当成"派下来的任务"，套上"目标达成＋验证证据才算做完"，
  于是模型觉得必须交一份带验收数字的作业；
- 任务账本每轮都灌进去，模型把它当开场白复述；
- 【待批】只被解释成"我要人拍板"，没被限制成"确实需要人拍板时才写"。

这几条测试盯住修好的口径：
1. 对话轮用对话口径（不套任务完成口径）；
2. 账本在对话轮里只是背景，不许主动复述；
3. 【待批】有纪律：寒暄、闲聊、回答提问、汇报进展都不写；
4. 对话口径进运行凭据，续跑还原同一套口径；
5. 工作台发消息走的就是对话口径。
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

    monkeypatch.setenv("AP_WORKBENCH_CHAT_A", "token-a")
    scopes = (contract.SCOPE_READ, contract.SCOPE_RUN)
    tenant = Tenant(
        id="chat-test", home=tmp_path / "tenant", scopes=scopes,
        tokens=(TokenSpec(env="AP_WORKBENCH_CHAT_A", principal="alice", scopes=scopes),),
        auth_required=True,
    )
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"chat-test": tenant})
    client = TestClient(app)

    def call(actor, method, path, **kwargs):
        return client.request(
            method, path,
            headers={"Authorization": f"Bearer token-{actor}", "X-Ap-Tenant": "chat-test"},
            **kwargs,
        )

    return call


def _payload_text(body) -> str:
    return "\n".join(str(message.content) for message in body)


def test_conversation_turn_does_not_use_task_completion_criteria():
    """对话轮不套"目标达成＋验证证据才算做完"那套。"""
    from apcore.memory.assemble import build_payload

    body, _ = build_payload([], goal="hello", conversation=True)
    text = _payload_text(body)
    assert "对方这一轮说的话（对话，不是派下来的任务）" in text
    assert "完成口径" not in text
    assert "目标达成、并且有验证证据" not in text


def test_task_turn_keeps_completion_criteria():
    """任务轮的口径不能被对话轮改掉。"""
    from apcore.memory.assemble import build_payload

    body, _ = build_payload([], goal="把 P0 补齐")
    text = _payload_text(body)
    assert "完成口径" in text
    assert "对方这一轮说的话" not in text


def test_conversation_turn_frames_the_ledger_as_background(monkeypatch):
    """账本在对话轮里只是背景：不许拿它当开场白复述。"""
    from apcore.memory import layers
    from apcore.memory.assemble import build_payload

    monkeypatch.setattr(layers, "task_card", lambda: "已完成 P0/P1/P2/P3，pytest 全绿")
    body, _ = build_payload([], goal="hello", conversation=True)
    text = _payload_text(body)
    assert "背景" in text
    assert "对方没问进度或状态时，不要复述它、不要罗列计划" in text


def test_pending_marker_has_a_discipline_rule_in_every_turn():
    """【待批】只在真需要人拍板时写：这条每轮都带着，两种口径都带。"""
    from apcore.memory.assemble import build_payload

    for conversation in (False, True):
        body, _ = build_payload([], goal="hello", conversation=conversation)
        text = _payload_text(body)
        assert "寒暄、闲聊、回答提问、汇报进展都不写" in text


def test_conversation_framing_is_kept_in_run_credentials():
    """同一轮次不换口径：续跑要能还原出"这是对话"。"""
    from apcore import runcfg

    creds = runcfg.build(tools=True, tool_set="readonly_network", conversation=True)
    assert creds[runcfg.FIELD_CONVERSATION] is True
    resolved = runcfg.reconcile(creds, tools=None, model=None, profile=None,
                                scenario=None, tool_set=None)
    assert resolved[runcfg.FIELD_CONVERSATION] is True
    # 想把这一轮从对话改成任务 → 拒绝，让人开新一轮。
    with pytest.raises(runcfg.ResumeCredentialsConflict):
        runcfg.reconcile(creds, tools=None, model=None, profile=None, scenario=None,
                         tool_set=None, conversation=False)


def test_graph_is_built_with_the_conversation_framing(monkeypatch):
    """图里确实带着对话口径（不然上面那些提示词都白写了）。"""
    from apcore import graph

    captured = {}
    original = graph.make_nodes

    def spy(*args, **kwargs):
        captured.update(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(graph, "make_nodes", spy)
    graph.build_graph(thread_id="conv-chat", conversation=True)
    assert captured.get("conversation") is True


def test_workbench_message_is_submitted_as_a_conversation(clients, monkeypatch):
    """工作台发消息走的就是对话口径。"""
    from apcore import service

    project_id = clients("a", "POST", "/v3/workbench/projects",
                         json={"client_request_id": "p1", "name": "日常"}).json()["project_id"]
    conversation_id = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                              json={"client_request_id": "c1", "title": "闲聊"}).json()["conversation_id"]
    sent = []
    monkeypatch.setattr(service, "submit_run",
                        lambda request, identity: sent.append((request, identity)))
    response = clients("a", "POST",
                       f"/v3/workbench/conversations/{conversation_id}/messages",
                       json={"client_request_id": "m1", "content": "hello"})
    assert response.status_code == 202
    assert len(sent) == 1
    assert sent[0][0].conversation is True


def test_conversation_turn_cap_defaults_to_unlimited():
    """默认**不设限**（所有者 2026-12-15 定的口径，契约 v38 第三十八节）。

    对话轮与任务轮默认都不设上限——要不要设、设多少由所有者说。
    """
    from apcore.settings import conversation_turn_round_cap, turn_round_cap

    assert conversation_turn_round_cap() is None
    assert turn_round_cap() is None


def test_conversation_turn_is_never_wider_than_the_task_turn(monkeypatch):
    """两边都设了数值时，对话轮取小的那个（聊天是"回一句话"，不是"做成一件事"）。"""
    from apcore import settings

    monkeypatch.setattr(
        settings,
        "limits",
        lambda: {
            "max_conversation_tool_rounds": 16,
            "max_tool_rounds_per_turn": 100,
        },
    )
    assert settings.conversation_turn_round_cap() == 16


def test_a_zero_limit_means_unlimited(monkeypatch):
    """0 或负数 = 不设限。"""
    from apcore import settings

    monkeypatch.setattr(
        settings,
        "limits",
        lambda: {
            "max_conversation_tool_rounds": 0,
            "max_tool_rounds_per_turn": -1,
        },
    )
    assert settings.conversation_turn_round_cap() is None
    assert settings.turn_round_cap() is None


def test_conversation_turn_tells_the_model_to_stop_when_it_cannot_find():
    """查不到就如实说并停下：不要换网址一遍遍重试。"""
    from apcore.memory.assemble import build_payload

    body, _ = build_payload([], goal="广州马拉松的路线图", conversation=True)
    text = _payload_text(body)
    assert "查不到就如实说查不到" in text
    assert "不要换个网址" in text
    assert "read_fetched" in text


def test_conversation_cap_is_applied_in_the_graph(monkeypatch):
    """图里对话轮真的按对话口径取闸门（不然上面那些只是提示词）。"""
    from apcore import graph

    captured = {}
    original = graph.make_nodes

    def spy(*args, **kwargs):
        captured.update(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(graph, "make_nodes", spy)
    graph.build_graph(thread_id="conv-cap", conversation=True)
    assert captured.get("conversation") is True
    # 闸门在 make_nodes 里按对话口径取值：默认不设限；
    # 两边都设了数值时，对话轮的闸门取小的那个。
    from apcore import settings

    assert settings.conversation_turn_round_cap() is None
    monkeypatch.setattr(
        settings,
        "limits",
        lambda: {
            "max_conversation_tool_rounds": 16,
            "max_tool_rounds_per_turn": 100,
        },
    )
    assert settings.conversation_turn_round_cap() == 16
