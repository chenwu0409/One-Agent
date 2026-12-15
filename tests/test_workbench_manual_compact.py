"""手动压缩与「压过了」看得见（契约 v44 第四十四节）。

这一组守住六件事：

1. **主人喊一声就压一次**——不等水位线，用的是同一套压缩器；
2. **压了是有损的，但原文仍在**——会话里的消息一条不少（只换下一轮送模型的上下文）；
3. **压不动就如实说**（太短／压了会丢东西）——不假装压过；
4. **忙的时候不压**（这一轮还在跑，或正挂着等人批）；
5. **防重复触发**——压过之后没有新内容就不再压；
6. **归属判**——别人压不了你的会话。
"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from apcore import compaction, contract, service
from apcore.tenancy import Identity
from apcore.workbench import access, compact_view, project_api


def _identity(scopes=contract.SCOPES, principal: str = "admin") -> Identity:
    return Identity(tenant_id="surface", principal=principal, scopes=frozenset(scopes))


@pytest.fixture
def home(tmp_path, monkeypatch):
    """把状态目录、归档都落到临时目录（不碰主人自己的数据）。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    yield tmp_path / "home"
    get_settings.cache_clear()


def _messages(count: int = 30) -> list:
    """一段够长的对话（早于保留区的会被摘掉）。"""
    out = []
    for index in range(count):
        out.append(HumanMessage(content=f"第 {index} 轮：请看 src/apcore/graph.py:{index + 10} 这一段。"))
        out.append(AIMessage(content=f"第 {index} 轮回复：这一段在 {index + 10} 行，做的是同一件事。"))
    return out


def _seed(thread_id: str, messages: list, **extra) -> None:
    """把一段对话写进这条会话的状态（`done=True`：一段已经聊完的会话）。"""
    from apcore.graph import build_graph

    app = build_graph(thread_id=thread_id, tools_enabled=False)
    app.update_state(
        {"configurable": {"thread_id": thread_id}},
        {"messages": messages, "task": "测试会话", "done": True, **extra},
        as_node="compress",
    )


def _state(thread_id: str) -> dict:
    return compaction._state_values(thread_id)


# -- 手动压一次 --------------------------------------------------------------


def test_manual_compaction_replaces_the_old_part_with_a_digest(home):
    """压一次：早期消息被摘要卡换掉，但**消息一条没少**（原文仍在）。"""
    _seed("conv-1", _messages(30))
    outcome = compaction.compact_thread("conv-1")

    assert outcome.ok, outcome.detail
    assert outcome.gain > 0
    values = _state("conv-1")
    # 摘要卡与切点写进去了。
    assert "## 阶段摘要卡" in str(values.get("digest", ""))
    assert int(values.get("mask_before", 0) or 0) > 0
    # 原文还在：状态里的消息一条不少。
    assert len(values.get("messages", [])) == 60


def test_the_next_payload_only_carries_the_digest_and_the_tail(home):
    """压完，下一轮送给模型的是「摘要卡＋尾部」，不是整段历史。"""
    from apcore.memory.assemble import build_payload

    _seed("conv-1", _messages(30))
    compaction.compact_thread("conv-1")
    values = _state("conv-1")
    payload, report = build_payload(
        values["messages"],
        digest=str(values.get("digest", "")),
        mask_before=int(values.get("mask_before", 0) or 0),
    )
    # 早期消息没进载荷（dropped 计数对得上）。
    assert report.dropped_messages == int(values.get("mask_before", 0) or 0)
    assert len(payload) < len(values["messages"])


def test_the_compact_status_is_readable(home):
    """压过之后看得见：压过没有、时间、级别、省了多少、是不是手动。"""
    _seed("conv-1", _messages(30))
    assert compaction.current_status("conv-1")["compacted"] is False

    compaction.compact_thread("conv-1")
    status = compaction.current_status("conv-1")
    assert status["compacted"] is True
    assert status["manual"] is True
    assert status["gain"] > 0
    assert status["at"]
    assert status["level"]


def test_a_fresh_conversation_has_not_been_compacted(home):
    """没压过就是没压过——不编一个状态出来。"""
    _seed("conv-1", _messages(4))
    status = compaction.current_status("conv-1")
    assert status["compacted"] is False
    assert status["gain"] == 0


def test_too_short_to_compact_says_so_and_changes_nothing(home):
    """这段太短 → 如实说压不动，状态**一点不变**。"""
    _seed("conv-short", [HumanMessage(content="你好"), AIMessage(content="你好")])
    outcome = compaction.compact_thread("conv-short")

    assert outcome.ok is False
    assert outcome.reason == compaction.REASON_SHORT
    assert outcome.detail
    values = _state("conv-short")
    assert not values.get("digest")
    assert not values.get("mask_before")
    assert compaction.current_status("conv-short")["compacted"] is False


def test_a_red_line_blocks_the_compaction(home, monkeypatch):
    """压了会丢东西（质量红线）→ 如实说没压，状态**一点不变**。"""
    from apcore.memory import compress as comp

    real = comp.compress

    def tampered(messages, **kwargs):
        result = real(messages, **kwargs)
        # 把摘要卡里的证据指针改掉——这正是红线里最危险的一条。
        result.digest = result.digest.replace(
            "src/apcore/graph.py:10", "src/apcore/graph.py:99"
        )
        return result

    monkeypatch.setattr("apcore.memory.compress.compress", tampered)
    _seed("conv-1", _messages(30))
    outcome = compaction.compact_thread("conv-1")

    assert outcome.ok is False
    assert outcome.reason == compaction.REASON_QUALITY
    assert outcome.detail
    values = _state("conv-1")
    assert not values.get("digest")
    assert compaction.current_status("conv-1")["compacted"] is False


def test_compressing_twice_without_new_content_is_refused(home):
    """防重复触发：压过之后没有新内容 → 不再压一次（如实说）。"""
    _seed("conv-1", _messages(30))
    first = compaction.compact_thread("conv-1")
    assert first.ok

    second = compaction.compact_thread("conv-1")
    assert second.ok is False
    assert second.reason == compaction.REASON_ALREADY
    assert "已经压过" in second.detail


def test_new_content_allows_another_compaction(home):
    """有了新内容就能再压一次（不是永久锁死）。"""
    _seed("conv-1", _messages(30))
    assert compaction.compact_thread("conv-1").ok

    values = _state("conv-1")
    messages = list(values["messages"]) + [
        HumanMessage(content="再补一轮：请看 src/apcore/graph.py:900。"),
        AIMessage(content="好，这一轮我照着改。"),
    ]
    _seed("conv-1", messages)
    again = compaction.compact_thread("conv-1")
    assert again.ok, again.detail


# -- 忙的时候不压 ------------------------------------------------------------


def test_a_running_conversation_is_not_compacted(home, monkeypatch):
    """这一轮还在跑 → 不压，如实说。"""
    _seed("conv-1", _messages(30))
    monkeypatch.setattr(service, "_conversation_busy", lambda thread_id: True)
    result = service.compact_conversation("conv-1", _identity())

    assert result["ok"] is False
    assert result["reason"] == "busy"
    assert result["detail"]
    # 状态没被动过。
    assert compaction.current_status("conv-1")["compacted"] is False


def test_a_conversation_waiting_for_approval_is_not_compacted(home, monkeypatch):
    """正挂着你批的那一步 → 不压。"""
    _seed("conv-1", _messages(30))
    monkeypatch.setattr(service, "_conversation_busy", lambda thread_id: True)
    result = service.compact_conversation("conv-1", _identity())

    assert result["ok"] is False
    assert result["reason"] == "busy"


# -- 归属判与出口 ------------------------------------------------------------


def test_another_owner_cannot_compact_someone_elses_conversation(home, monkeypatch):
    """不是你的会话，压不了（也不该能读它的压缩状态）。"""
    monkeypatch.setattr(
        "apcore.workbench.project_api._visible_conversation",
        lambda conversation_id, identity: {
            "conversation_id": conversation_id, "project_id": "P-001",
            "title": "t", "created_at": "", "owner": "someone-else",
        },
    )
    with pytest.raises(service.ServiceError) as excinfo:
        project_api.compact_conversation("conv-1", _identity(principal="admin"))
    assert excinfo.value.code == contract.ERROR_FORBIDDEN


def test_the_customer_route_is_allowed():
    """客户身份也要能压自己的会话（工作台界面就是客户侧）。"""
    assert access.customer_route_allowed(
        "GET", "/v3/workbench/conversations/conv-1/compact"
    )
    assert access.customer_route_allowed(
        "POST", "/v3/workbench/conversations/conv-1/compact"
    )
    # 别的路径不放行。
    assert not access.customer_route_allowed(
        "POST", "/v3/workbench/conversations/conv-1/rollback"
    )


def test_the_read_endpoint_gives_the_status(home, monkeypatch):
    """读出口给出压缩状态（没压过就是没压过）。"""
    monkeypatch.setattr(
        "apcore.workbench.project_api._visible_conversation",
        lambda conversation_id, identity: {
            "conversation_id": conversation_id, "project_id": "P-001",
            "title": "t", "created_at": "", "owner": "admin",
        },
    )
    snapshot = project_api.conversation_compact_status("conv-1", _identity())
    assert snapshot.conversation_id == "conv-1"
    assert snapshot.compacted is False


def test_the_receipt_carries_the_human_readable_line(home, monkeypatch):
    """回执里那句话说给人听——界面直接摆，不自己翻译。"""
    monkeypatch.setattr(
        "apcore.workbench.project_api._visible_conversation",
        lambda conversation_id, identity: {
            "conversation_id": conversation_id, "project_id": "P-001",
            "title": "t", "created_at": "", "owner": "admin",
        },
    )
    _seed("conv-1", _messages(30))
    receipt = project_api.compact_conversation("conv-1", _identity())

    assert isinstance(receipt, compact_view.CompactReceipt)
    assert receipt.ok is True
    assert receipt.detail
    assert receipt.status.compacted is True
    assert receipt.gain > 0
