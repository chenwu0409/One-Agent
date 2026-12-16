"""受控选项目录回归集（契约 v48 第四十七节）。

这一组守住四件事：

1. **目录是产品自有的固定选项集**：委派工具的 `role` 参数是**枚举**，
   枚举内容与目录键集**完全一致**（不许两处各说各话）；
2. **由模型在目录里选**：模型看到的就是目录里那几个选项；
3. **审批按角色能力**：只读角色自动放行，会改文件的角色要人点头，
   目录里没有的角色直接拒并列出可选项；
4. **目录条目进能力目录**：角色作为 ``kind="agent"`` 的能力登记，
   可用性问的是产品自己的委派口径。
"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage

from apcore import sandbox
from apcore.capabilities import default_registry
from apcore.grants import DELEGATE, WRITE
from apcore.subagents.contract import ROLES
from apcore.subagents.roles import (
    ROLES as ROLE_SPECS,
    catalog_keys,
    catalog_options,
    catalog_text,
    get_role,
    role_request_model,
    role_writes,
)
from apcore.tools import delegate_task


def test_catalog_keys_match_the_contract_roster():
    """目录键集 == 契约里的角色全集（两处必须一致）。"""
    assert catalog_keys() == tuple(ROLE_SPECS.keys())
    assert set(catalog_keys()) == set(ROLES)


def test_catalog_options_describe_every_role():
    """每条目录项都要说清：键、名称、用途、会不会改文件。"""
    options = catalog_options()
    assert len(options) == len(catalog_keys())
    for option in options:
        assert option["key"] in catalog_keys()
        assert str(option["title"]).strip()
        assert str(option["summary"]).strip()
        assert isinstance(option["writes"], bool)
    # 给模型看的说明覆盖全部选项。
    text = catalog_text()
    for key in catalog_keys():
        assert key in text


def test_delegate_tool_exposes_the_catalog_as_an_enum():
    """委派工具的 role 参数是**枚举**，枚举内容就是目录键集。"""
    schema = delegate_task.args_schema.model_json_schema()
    role_schema = schema["properties"]["role"]
    assert role_schema.get("enum") == list(catalog_keys())
    assert schema["required"] == ["role", "objective"]


def test_role_request_model_pins_the_role():
    """角色类能力的入参把角色**固定**成那一个（不能在同一张单子里换角色）。"""
    model = role_request_model("analyst")
    assert model.model_fields["role"].default == "analyst"
    with pytest.raises(Exception):
        model(role="coder", objective="x")
    with pytest.raises(Exception):
        role_request_model("不存在")


def test_writes_follows_the_tool_table():
    """会不会改文件**由工具表推导**，不另设开关（两处永远一套说法）。"""
    for role in ROLE_SPECS.values():
        assert role.writes == ("write_file" in role.tools)
        assert role_writes(role.key) == role.writes
    # 目录里没有的角色按最严口径处理。
    assert role_writes("不存在") is True


def test_read_only_roles_are_allowed_and_writing_roles_need_a_nod():
    """审批按角色能力：只读自动放行；会改文件的要人点头。"""
    for key in catalog_keys():
        decision = sandbox.classify("delegate_task", {"role": key, "objective": "干活"})
        if role_writes(key):
            assert decision.action == sandbox.APPROVE, key
            assert decision.grant == DELEGATE, key
            assert "会改项目文件" in decision.reason, key
        else:
            assert decision.action == sandbox.ALLOW, key
            assert decision.grant == "", key
            assert "只读" in decision.reason, key


def test_unknown_role_is_denied_and_the_options_are_listed():
    """目录里没有的角色：直接拒，并把可选项列出来（不静默换成别的角色）。"""
    decision = sandbox.classify("delegate_task", {"role": "翻译官", "objective": "干活"})
    assert decision.action == sandbox.DENY
    for key in catalog_keys():
        assert key in decision.reason


def test_unknown_role_at_the_tool_boundary_returns_a_readable_refusal():
    """直接调工具时选了目录外的角色：回执说清拒绝原因并列可选项。"""
    payload = delegate_task.invoke({"role": "翻译官", "objective": "干活"})
    text = str(payload)
    assert "受控选项目录" in text
    for key in catalog_keys():
        assert key in text


def test_approval_grants_the_child_the_right_permissions():
    """人点头后，这次委派才把写入授权带进子任务（授权跟着子任务走）。"""
    from apcore.grants import grants_for_decision

    granted = grants_for_decision(DELEGATE)
    assert granted[WRITE] is True
    assert granted[DELEGATE] is True


def test_agent_roles_are_registered_in_the_capability_catalog():
    """角色作为 kind="agent" 的能力登记在目录里，一个角色一条。"""
    registry = default_registry(include_agents=True)
    for key in catalog_keys():
        identity = f"agent_{key}"
        assert f"{identity}@v1" in registry.keys()
        view = registry.get(identity, "v1").view()
        assert view.kind == "agent"
        assert view.side_effect == ("local_write" if role_writes(key) else "none")
        # 可用性问的是产品自己的委派口径：写角色要点头，只读角色自动放行。
        assert view.availability.status == "available"
        assert ("点头" in view.availability.reason) == role_writes(key)


def test_agent_roles_are_not_planner_steps_in_this_round():
    """计划编排器这一侧仍只给工具类能力（委派由主 Agent 走 delegate_task）。"""
    assert "agent_coder@v1" not in default_registry().keys()


def test_writing_role_delegation_waits_for_a_nod(tmp_path, monkeypatch):
    """会改文件的角色：这次委派**先等人点头**，人没点头就不派出去。"""
    from apcore import approvals
    from apcore.checkpoint.store import CheckpointStore
    from apcore.fake import ScriptedChatModel
    from apcore.graph import run_task
    from apcore.settings import get_settings

    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    monkeypatch.setattr("apcore.checkpoint.store.get_store", lambda *a, **k: store)
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    get_settings.cache_clear()
    try:
        script = [
            AIMessage(
                content="这活我派给编码子 Agent。",
                tool_calls=[
                    {
                        "name": "delegate_task",
                        "args": {"role": "coder", "objective": "补一个工具函数", "task_id": "T9"},
                        "id": "d1",
                    }
                ],
            ),
        ]
        model = ScriptedChatModel(model_key="fake", script=script)

        def factory(key: str, with_tools: bool):
            return model

        state = run_task(
            "请派子任务",
            thread_id="main-w",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
        )
        assert "__interrupt__" in state, "会改文件的委派应当挂起等人点头"
        pending = approvals.pending("main-w")
        assert pending, "这次委派应当进待批清单"
        item = pending[0].items[0]
        assert item.tool == "delegate_task"
        assert item.grant == DELEGATE
        # 卡片要说明白这次会改文件（主人得知道自己在点什么）。
        assert "会改项目文件" in item.summary
        # 人没点头，子任务就不该跑起来。
        threads = {t["thread_id"] for t in store.list_threads()}
        assert not any(t.startswith("sub-main-w") for t in threads), threads
    finally:
        approvals.clear()
        store.close()
        get_settings.cache_clear()


def test_child_writes_after_the_delegate_grant(tmp_path, monkeypatch):
    """人点头后带下去的授权，子任务里**真的能改文件**。"""
    from apcore.checkpoint.store import CheckpointStore
    from apcore.fake import ScriptedChatModel
    from apcore.runtime_ctx import register_workspace
    from apcore.settings import get_settings
    from apcore.subagents.delegate import delegate

    # 自带一套家目录与检查点：子线程是按名字落库的，别去动真身那一份。
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    get_settings.cache_clear()
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    monkeypatch.setattr("apcore.checkpoint.store.get_store", lambda *a, **k: store)

    workspace = tmp_path / "ws"
    workspace.mkdir()
    register_workspace("main-grant", str(workspace))
    script = [
        AIMessage(
            content="写一下。",
            tool_calls=[
                {"name": "write_file", "args": {"path": "note.txt", "content": "写好了"}, "id": "w1"}
            ],
        ),
        AIMessage(
            content='{"summary": "已写好", "evidence": ["note.txt"], "open_issues": [], "artifacts": ["note.txt"]}'
        ),
    ]
    model = ScriptedChatModel(model_key="fake", script=script)

    def factory(key: str, with_tools: bool):
        return model

    try:
        result = delegate(
            {"task_id": "T1", "role": "coder", "objective": "写个说明"},
            parent_thread="main-grant",
            model_factory=factory,
            grants={WRITE: True, DELEGATE: True},
            workspace=str(workspace),
        )
        assert result["status"] == "done", result
        assert (workspace / "note.txt").read_text(encoding="utf-8") == "写好了"
    finally:
        store.close()
        get_settings.cache_clear()
