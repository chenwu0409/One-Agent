# -*- coding: utf-8 -*-
"""子 Agent 的「第几轮」（契约 v63 第六十二节）。

为什么要有它：所有者 2026-12-20 说——
「派出子Agent，会停留在用户输入框的上方，即便任务已经结束。
用户和 One Agent 某次会话结束，子Agent 也已完成任务，
就应该不继续停留在输入框上方。」

界面要判断"这一轮收工了没有"，就得知道**哪个子 Agent 属于这一轮**：
会话里每有一条用户消息算一轮，派出去的子 Agent 记在它被派出的那一轮上。

这一份回归盯住三件事：
1. 子 Agent 记着自己被派出的那一轮；
2. 会话现在处在第几轮（用户消息的条数）；
3. 没派过子 Agent 的会话，轮次照样数得出来（不报错）。
"""
from __future__ import annotations

from apcore.workbench import project_api, subtask_view


def _identity():
    from apcore.tenancy import Identity

    return Identity(principal="owner", tenant_id="t1", scopes=("read",))


def _receipt(status: str = "done", sub_thread: str = "sub-1") -> str:
    return (
        '{"task_id": "T1", "role": "coder", "status": "%s", '
        '"summary": "改完了", "sub_thread": "%s"}' % (status, sub_thread)
    )


def _raw_two_rounds() -> list[dict]:
    """两轮会话：第一轮派一个（已完成），第二轮派一个（还在跑）。"""
    return [
        {"type": "human", "content": "第一件事"},
        {"type": "ai", "content": "", "tool_calls": [
            {"id": "call-1", "name": "delegate_task",
             "args": {"role": "coder", "objective": "把第一段改掉", "task_id": "T1"}},
        ]},
        {"type": "tool", "tool_call_id": "call-1", "name": "delegate_task",
         "content": _receipt("done", "sub-1")},
        {"type": "ai", "content": "第一轮做完了"},
        {"type": "human", "content": "第二件事"},
        {"type": "ai", "content": "", "tool_calls": [
            {"id": "call-2", "name": "delegate_task",
             "args": {"role": "tester", "objective": "把第二段跑一遍", "task_id": "T2"}},
        ]},
        {"type": "tool", "tool_call_id": "call-2", "name": "delegate_task",
         "content": _receipt("running", "sub-2")},
    ]


def test_each_subtask_knows_which_round_it_belongs_to():
    """子 Agent 记着自己被派出的那一轮。"""
    items = subtask_view.collect(_raw_two_rounds())
    assert len(items) == 2
    assert items[0].round == 1
    assert items[1].round == 2


def test_the_conversation_knows_which_round_it_is_in():
    """会话现在处在第几轮＝用户消息的条数。"""
    assert subtask_view.current_round(_raw_two_rounds()) == 2
    assert subtask_view.current_round([]) == 0


def test_a_conversation_without_any_user_message_has_no_round():
    """没有用户消息就没有轮次（不硬凑一个 1）。"""
    raw = [{"type": "ai", "content": "我自己做了"}]
    assert subtask_view.current_round(raw) == 0
    assert subtask_view.collect(raw) == ()


def test_the_view_gives_the_items_and_the_current_round():
    """子任务清单这一份读出口把清单**和**当前轮次一起给出来。"""
    view = subtask_view.build("conv-1", _raw_two_rounds())
    assert view.conversation_id == "conv-1"
    assert view.current_round == 2
    assert [item.round for item in view.items] == [1, 2]


def test_each_subagent_has_its_own_identity():
    """子 Agent 的**唯一身份**：认它靠这个，不靠 task_id。

    所有者 2026-12-20 反馈过：点开一个子 Agent，看到的是另一个子 Agent 的内容
    （"广州马拉松"那次）。根因就是拿 task_id 认人——不同轮次可以都叫 "T1"。
    """
    items = subtask_view.collect(_raw_two_rounds())
    keys = [item.item_key for item in items]
    assert all(keys), "every sub agent carries an identity: " + repr(keys)
    assert len(set(keys)) == len(keys), "identities do not collide: " + repr(keys)
    # task_id 相同（都是 T1）时，唯一身份仍要分得开。
    same_task = [
        {"type": "human", "content": "第一件事"},
        {"type": "ai", "content": "", "tool_calls": [
            {"id": "call-1", "name": "delegate_task",
             "args": {"role": "coder", "objective": "改第一段", "task_id": "T1"}}]},
        {"type": "tool", "tool_call_id": "call-1", "name": "delegate_task",
         "content": _receipt("done", "sub-a")},
        {"type": "human", "content": "第二件事"},
        {"type": "ai", "content": "", "tool_calls": [
            {"id": "call-2", "name": "delegate_task",
             "args": {"role": "coder", "objective": "改第二段", "task_id": "T1"}}]},
    ]
    rows = subtask_view.collect(same_task)
    assert [item.task_id for item in rows] == ["T1", "T1"]
    assert rows[0].item_key != rows[1].item_key
    assert rows[0].item_key == "sub-a"
    # 还没回执的那个：没有子会话号，用那次委派的调用号——也是唯一的。
    assert rows[1].item_key.startswith("call:")


def test_the_endpoint_gives_the_current_round(monkeypatch):
    """接口这一层也带上当前轮次（界面的判断靠它）。"""
    monkeypatch.setattr(
        "apcore.workbench.project_api.service.thread_messages",
        lambda *args, **kwargs: _raw_two_rounds(),
    )
    monkeypatch.setattr(
        "apcore.workbench.project_api._visible_conversation",
        lambda conversation_id, identity: {
            "conversation_id": conversation_id, "project_id": "P-001",
            "title": "t", "created_at": "", "owner": "owner",
        },
    )
    snapshot = project_api.conversation_subtasks("conv-1", _identity())
    assert snapshot.current_round == 2
    assert len(snapshot.items) == 2
