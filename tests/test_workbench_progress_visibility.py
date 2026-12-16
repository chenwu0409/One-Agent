"""待办清单、步骤级过程可见、子任务可见（契约 v42 第四十二节）。

这一组守住六件事：

1. **待办是 Agent 自己报的**——工具登记为自动放行，且在对话链路那套工具里；
2. **清单落在会话名下**——换个会话读不到别人的清单，同一条会话重读还是那一份；
3. **没有清单就是没有**——不摆一份编出来的；
4. **子任务只摆真派出去的**——状态照回执说，回执读不出来就只说"已派出"；
5. **步骤来自计划、状态来自执行痕迹**——没有计划就没有步骤；
6. **子 Agent 的角色工具轮次上限可配**（契约 v43 第四十三节）——
   出厂不设限，配置说了算，0 与负数都是不设限。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from apcore import contract, todos
from apcore.subagents import roles
from apcore.tenancy import Identity
from apcore.tools import TOOL_SET_PROJECT, TOOL_SET_READONLY_NETWORK
from apcore.workbench import subtask_view, task_steps, todo_view
from apcore.workbench import project_api


def _identity(scopes=contract.SCOPES) -> Identity:
    return Identity(tenant_id="surface", principal="admin", scopes=frozenset(scopes))


@pytest.fixture
def home(tmp_path, monkeypatch):
    """把待办清单落到临时目录（不碰主人自己的状态目录）。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    yield tmp_path / "home"
    get_settings.cache_clear()


# -- 待办清单 ---------------------------------------------------------------


def test_the_todo_tool_is_allowed_and_available_to_conversations():
    """待办工具：自动放行，且对话链路（没开项目文件）也带着它。"""
    from apcore.settings import load_sandbox_config
    from apcore.tools import TOOL_SETS, all_tools

    rules = load_sandbox_config().get("tools", {})
    assert rules["update_todos"]["action"] == "allow"
    names = {getattr(item, "name", "") for item in all_tools()}
    assert "update_todos" in names
    # 对话链路默认那套工具（只读联网）也得能报清单。
    assert any(getattr(item, "name", "") == "update_todos"
               for item in TOOL_SETS[TOOL_SET_READONLY_NETWORK])
    assert any(getattr(item, "name", "") == "update_todos"
               for item in TOOL_SETS[TOOL_SET_PROJECT])


def test_the_todo_list_is_written_under_its_conversation(home):
    """清单落在会话名下：写进去就读得出来，三种状态原样保留。"""
    todos.set_items("conv-1", [
        {"title": "先看现有实现", "status": "done"},
        {"title": "改那一段", "status": "doing"},
        {"title": "补一条回归", "status": "pending"},
    ])
    items = todos.items("conv-1")
    assert [item["title"] for item in items] == ["先看现有实现", "改那一段", "补一条回归"]
    assert [item["status_label"] for item in items] == ["已完成", "进行中", "待办"]
    # 别的会话读不到这份清单（各是一份）。
    assert todos.items("conv-2") == []


def test_the_todo_list_survives_a_reread(home):
    """同一条会话重读还是那一份（写进去就落盘了）。"""
    todos.set_items("conv-1", [{"title": "看代码", "status": "pending"}])
    first = todos.items("conv-1")
    second = todos.items("conv-1")
    assert first == second
    assert len(second) == 1


def test_a_todo_without_a_conversation_says_so(home):
    """写不动就如实说——不假装写成了。"""
    with pytest.raises(ValueError):
        todos.set_items("", [{"title": "看代码", "status": "pending"}])


def test_the_todo_endpoint_gives_the_list(home, monkeypatch):
    """会话待办接口把清单给出来。"""
    todos.set_items("conv-1", [{"title": "看代码", "status": "doing"}])
    monkeypatch.setattr(
        "apcore.workbench.project_api._visible_conversation",
        lambda conversation_id, identity: {
            "conversation_id": conversation_id, "project_id": "P-001",
            "title": "t", "created_at": "", "owner": "admin",
        },
    )
    snapshot = project_api.conversation_todos("conv-1", _identity())
    assert snapshot.conversation_id == "conv-1"
    assert [(item.title, item.status_label) for item in snapshot.items] == [("看代码", "进行中")]


def test_no_todo_means_an_empty_list_not_an_error(home, monkeypatch):
    """Agent 没报清单 → 空清单，不报错，也不编。"""
    monkeypatch.setattr(
        "apcore.workbench.project_api._visible_conversation",
        lambda conversation_id, identity: {
            "conversation_id": conversation_id, "project_id": "P-001",
            "title": "t", "created_at": "", "owner": "admin",
        },
    )
    snapshot = project_api.conversation_todos("conv-empty", _identity())
    assert snapshot.items == ()


def test_another_owner_cannot_see_the_todo_list(home, monkeypatch):
    """不是你的会话，清单连门都进不去（可见性按归属判）。"""
    from apcore import service

    def _deny(conversation_id, identity):
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "这条会话不属于你")

    monkeypatch.setattr("apcore.workbench.project_api._visible_conversation", _deny)
    with pytest.raises(service.ServiceError):
        project_api.conversation_todos("conv-x", _identity())


def test_the_customer_can_read_these_two_readouts():
    """客户身份（工作台默认那把令牌）读得到清单、子任务与步骤。"""
    from apcore.workbench import access

    assert access.customer_route_allowed("GET", "/v3/workbench/conversations/conv-1/todos")
    assert access.customer_route_allowed("GET", "/v3/workbench/conversations/conv-1/subtasks")
    assert access.customer_route_allowed("GET", "/v3/workbench/tasks/T-1/steps")


# -- 子任务可见 -------------------------------------------------------------


def _delegate_raw(receipt: str | None = None) -> list[dict]:
    raw: list[dict] = [
        {"type": "ai", "content": "", "tool_calls": [
            {"id": "call-1", "name": "delegate_task",
             "args": {"role": "coder", "objective": "把那一段改掉", "task_id": "T1"}},
        ]},
    ]
    if receipt is not None:
        raw.append({"type": "tool", "tool_call_id": "call-1", "name": "delegate_task",
                    "content": receipt})
    return raw


def test_the_delegated_subtask_is_readable():
    """派出去的子任务：角色、目标、结论、状态都读得出。"""
    receipt = (
        '{"task_id": "T1", "role": "coder", "status": "done", '
        '"summary": "改完了，改了 out/结论.txt"}'
    )
    items = subtask_view.collect(_delegate_raw(receipt))
    assert len(items) == 1
    assert items[0].role_label == "编码 Agent"
    assert items[0].objective == "把那一段改掉"
    assert items[0].status_label == "已完成"
    assert "改完了" in items[0].summary


def test_a_blocked_subtask_says_it_is_blocked():
    """状态照回执说，不猜它做成了没有。"""
    receipt = '{"task_id": "T1", "role": "tester", "status": "blocked", "summary": "跑不起来"}'
    items = subtask_view.collect(_delegate_raw(receipt))
    assert items[0].status_label == "已卡住"


def test_a_subtask_without_a_receipt_is_still_running():
    """派出去还没回结果：说"进行中"，不硬凑结论。"""
    items = subtask_view.collect(_delegate_raw())
    assert items[0].status_label == "进行中"
    assert items[0].summary == ""


def test_an_unreadable_receipt_only_says_it_was_dispatched():
    """回执读不出来（被截断、被改写）→ 只说"已派出"，不编结论。"""
    items = subtask_view.collect(_delegate_raw("这不是 JSON"))
    assert items[0].status_label == "进行中"
    assert items[0].summary == ""


def test_no_delegation_gives_an_empty_list():
    """没派过子任务 → 空清单，不报错。"""
    assert subtask_view.collect([{"type": "ai", "content": "我直接做了"}]) == ()


def test_the_subtask_endpoint_gives_the_list(monkeypatch):
    """会话子任务接口把清单给出来。"""
    receipt = '{"task_id": "T1", "role": "coder", "status": "done", "summary": "好了"}'
    monkeypatch.setattr(
        "apcore.workbench.project_api.service.thread_messages",
        lambda *args, **kwargs: _delegate_raw(receipt),
    )
    monkeypatch.setattr(
        "apcore.workbench.project_api._visible_conversation",
        lambda conversation_id, identity: {
            "conversation_id": conversation_id, "project_id": "P-001",
            "title": "t", "created_at": "", "owner": "admin",
        },
    )
    snapshot = project_api.conversation_subtasks("conv-1", _identity())
    assert [(item.role_label, item.status_label) for item in snapshot.items] == [("编码 Agent", "已完成")]


# -- 步骤级过程可见 ---------------------------------------------------------


def test_the_steps_come_from_the_plan_and_the_trace(monkeypatch):
    """步骤来自计划、状态来自执行痕迹。"""
    plan = SimpleNamespace(steps=(
        SimpleNamespace(id="s1", objective="复核账目"),
        SimpleNamespace(id="s2", objective="写结论"),
    ))
    monkeypatch.setattr(task_steps.tasks, "list_plans", lambda task_id, identity: (plan,))
    monkeypatch.setattr(
        task_steps.tasks, "list_runs",
        lambda task_id, identity: SimpleNamespace(items=(SimpleNamespace(run_id="r1"),)),
    )
    monkeypatch.setattr(
        task_steps.tasks, "latest_steps",
        lambda run_id, identity: (SimpleNamespace(step_id="s1", status="succeeded"),),
    )
    steps = task_steps.build("T-1", _identity())
    assert [item.title for item in steps.items] == ["复核账目", "写结论"]
    assert steps.items[0].status_label == "已完成"
    assert steps.items[1].status_label == "还没开始"


def test_no_plan_means_no_steps(monkeypatch):
    """还没有计划 → 没有步骤，不摆一份编出来的清单。"""
    monkeypatch.setattr(task_steps.tasks, "list_plans", lambda task_id, identity: ())
    steps = task_steps.build("T-2", _identity())
    assert steps.items == ()


# -- 子 Agent 的角色工具轮次上限可配（契约 v43 第四十三节）------------------


def test_the_role_cap_is_not_set_by_default(monkeypatch):
    """出厂不设限（配置里是 0）。"""
    from apcore import settings

    monkeypatch.setattr(settings, "limits", lambda: {"subagent_tool_rounds": {
        "coder": 0, "reviewer": 0, "tester": 0}})
    assert settings.subagent_tool_rounds("coder") is None
    assert roles.tool_round_cap(roles.get_role("coder")) is None


def test_the_role_cap_is_read_from_the_config(monkeypatch):
    """配置说了算：正数就是那个上限。"""
    from apcore import settings

    monkeypatch.setattr(settings, "limits", lambda: {"subagent_tool_rounds": {"coder": 3}})
    assert settings.subagent_tool_rounds("coder") == 3
    assert roles.tool_round_cap(roles.get_role("coder")) == 3
    # 别的角色没配 → 仍是不设限。
    assert roles.tool_round_cap(roles.get_role("reviewer")) is None


def test_zero_or_negative_means_no_limit(monkeypatch):
    """0 与负数都是不设限（口径与其它上限字段一致）。"""
    from apcore import settings

    monkeypatch.setattr(settings, "limits", lambda: {"subagent_tool_rounds": {
        "coder": 0, "reviewer": -1}})
    assert settings.subagent_tool_rounds("coder") is None
    assert settings.subagent_tool_rounds("reviewer") is None


def test_a_missing_section_means_no_limit(monkeypatch):
    """没配这一段 → 按不设限处理（不会因为漏配就关闸门）。"""
    from apcore import settings

    monkeypatch.setattr(settings, "limits", lambda: {})
    assert settings.subagent_tool_rounds("coder") is None
    assert roles.tool_round_cap(roles.get_role("coder")) is None


def test_the_shipped_config_gives_every_role_a_bound():
    """出厂配置：三个角色都有**有界**的工具轮次上限（契约 v47 第四十六节）。

    原决定→新决定：以前出厂一律 0＝不设限（等于没有成本闸门），
    现在按角色给一个够用又不放肆的上限；要放开就把对应角色改成 0。
    """
    from apcore import settings

    limits = settings.limits()
    section = limits.get("subagent_tool_rounds")
    assert isinstance(section, dict)
    assert set(section) >= {"coder", "reviewer", "tester"}
    assert all(int(value) > 0 for value in section.values()), "出厂上限要是有界"
