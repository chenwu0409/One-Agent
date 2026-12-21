# -*- coding: utf-8 -*-
"""子 Agent 失联的兜底（契约 v66 第六十五节）。

为什么要有它：所有者 2026-12-20 说：

> 那个进行中的子Agent 一直卡住：文档撰写 Agent：把已经核实好的 FDE
> （前沿部署工程师）调研结论写成一份可交付给团队的战略参考文档，并落盘为
> Markdown 文件。那么应该有一个兜底的方案，不能一直让他进行中。

**根因**（读实现查实的）：委派的后台执行**在服务进程内**
（`subagents/registry.py` 自己写着"服务重启后它不会自动继续"）。
服务一重启，那些占位回执（`status: running`）就永远留在会话里——
界面于是让主人对着一块"进行中"干等。

这一份回归盯住三件事：
1. **查得到活着的凭据** → 照旧说「进行中」；
2. **登记表说它跑完了** → 用它的**真实回执**，不拿占位回执糊弄；
3. **查不到下落** → 兜底：不再说「进行中」，改说「**没有回音**」。
"""
from __future__ import annotations

from apcore.workbench import project_api, subtask_view


def _identity():
    from apcore.tenancy import Identity

    return Identity(principal="owner", tenant_id="t1", scopes=("read",))


def _raw_placeholder() -> list[dict]:
    """一条会话：派了一个子 Agent，回执还是占位（`status: running`）。"""
    return [
        {"type": "human", "content": "把调研结论写成文档"},
        {"type": "ai", "content": "", "tool_calls": [
            {"id": "call-1", "name": "delegate_task",
             "args": {"role": "writer", "objective": "写成战略参考文档", "task_id": "T1"}},
        ]},
        {"type": "tool", "tool_call_id": "call-1", "name": "delegate_task",
         "content": '{"sub_thread": "sub-1", "status": "running", '
                    '"summary": "已派出，后台运行中"}'},
    ]


def test_a_running_subagent_with_a_live_receipt_stays_running():
    """登记表说它还在跑 → 照旧说「进行中」。"""
    def alive(call_id: str, sub_thread: str) -> dict:
        return {"state": "running", "receipt": "", "sub_thread": sub_thread}

    items = subtask_view.collect(_raw_placeholder(), alive=alive)
    assert len(items) == 1
    assert items[0].status == "running"
    assert items[0].status_label == "进行中"


def test_a_finished_subagent_shows_its_real_receipt():
    """登记表说它跑完了 → 用真实回执，不拿占位回执糊弄。"""
    def alive(call_id: str, sub_thread: str) -> dict:
        return {
            "state": "finished",
            "receipt": '{"status": "done", "summary": "文档写好了", "sub_thread": "sub-1"}',
            "sub_thread": sub_thread,
        }

    items = subtask_view.collect(_raw_placeholder(), alive=alive)
    assert items[0].status == "done"
    assert items[0].status_label == "已完成"
    assert items[0].summary == "文档写好了"


def test_a_subagent_with_no_trace_is_not_running_anymore():
    """查不到下落 → 兜底：不再说「进行中」，改说「没有回音」。"""
    def alive(call_id: str, sub_thread: str) -> dict:
        return {"state": "unknown", "receipt": "", "sub_thread": sub_thread}

    items = subtask_view.collect(_raw_placeholder(), alive=alive)
    assert items[0].status == "abandoned"
    assert items[0].status_label == "没有回音"
    # 说清楚发生了什么，不装它还在跑。
    assert "没有回音" in items[0].summary


def test_without_the_aliveness_check_the_old_reading_stays():
    """不给出下落时（老调用方），行为照旧：按回执说话。"""
    items = subtask_view.collect(_raw_placeholder())
    assert items[0].status == "running"


def test_the_endpoint_asks_the_registry_for_the_truth(monkeypatch):
    """接口这一层接上了"查下落"，失联的子 Agent 不再显示进行中。"""
    monkeypatch.setattr(
        "apcore.workbench.project_api.service.thread_messages",
        lambda *args, **kwargs: _raw_placeholder(),
    )
    monkeypatch.setattr(
        "apcore.workbench.project_api._visible_conversation",
        lambda conversation_id, identity: {
            "conversation_id": conversation_id, "project_id": "P-001",
            "title": "t", "created_at": "", "owner": "owner",
        },
    )
    from apcore.subagents import registry

    registry.reset()
    snapshot = project_api.conversation_subtasks("conv-1", _identity())
    assert len(snapshot.items) == 1
    # 登记表里没有这次委派（等于服务重启过）→ 兜底。
    assert snapshot.items[0].status == "abandoned"
    assert snapshot.items[0].status_label == "没有回音"
