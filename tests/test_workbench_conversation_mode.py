"""工作模式（Build／Plan）与随消息带附件（契约 v25 第 25.4 节）。

这一组守住三件事：

1. **Plan 模式给的是只读工具集**：模型调不着写文件、跑命令、委派；
2. **附件只能是项目目录里的相对路径**：绝对路径与 `..` 一律拒；
3. **Plan 模式的系统口径写进载荷**：模型知道这一轮只出方案。
"""
from __future__ import annotations

import pytest

from apcore import contract
from apcore.memory import assemble
from apcore.tools import TOOL_SETS, TOOL_SET_PLAN
from apcore.workbench import project_api


def test_plan_tool_set_is_read_only():
    """Plan 模式：能读能查，不能写、不能跑命令、不能委派。"""
    names = {getattr(tool, "name", "") for tool in TOOL_SETS[TOOL_SET_PLAN]}
    assert "read_file" in names
    assert "web_search" in names
    assert "write_file" not in names
    assert "run_shell" not in names
    assert "delegate_task" not in names


def test_mode_maps_to_tool_set():
    """模式 → 工具集：plan 给只读那套；build 按原来的口径。"""
    assert project_api._tool_set_for("plan", False) == TOOL_SET_PLAN
    assert project_api._tool_set_for("plan", True) == TOOL_SET_PLAN, "plan 不给项目全套"
    assert project_api._tool_set_for("build", False) != TOOL_SET_PLAN
    assert project_api._tool_set_for("build", True) != TOOL_SET_PLAN


def test_attachments_must_be_relative_paths_inside_the_project():
    """附件只认项目目录里的相对路径。"""
    assert project_api._attachment_paths(["docs/说明.md"]) == ["docs/说明.md"]
    assert project_api._attachment_paths(["docs\\说明.md"]) == ["docs/说明.md"]
    for bad in ("C:/Windows/system32", "../别的目录", "docs/../../别的目录"):
        with pytest.raises(Exception):
            project_api._attachment_paths([bad])


def test_task_text_keeps_the_owners_words_and_lists_attachments():
    """原话逐字不动；附件清单只加在"这一轮要做什么"那一侧。"""
    text = project_api._task_text("把这份讲义改短一些", ["讲义.md"])
    assert text.startswith("把这份讲义改短一些")
    assert "讲义.md" in text
    assert project_api._task_text("只说一句", []) == "只说一句"


def test_plan_mode_adds_the_plan_instructions_to_the_payload():
    """Plan 模式的系统口径写进载荷：只出方案，不动手。"""
    payload, _report = assemble.build_payload(
        [], goal="帮我看看这个项目怎么改", conversation=True, plan_mode=True)
    joined = "\n".join(str(getattr(m, "content", "")) for m in payload)
    assert "Plan 模式" in joined
    assert "只出方案，不动手" in joined

    plain, _ = assemble.build_payload([], goal="帮我看看这个项目怎么改", conversation=True)
    plain_text = "\n".join(str(getattr(m, "content", "")) for m in plain)
    assert "Plan 模式" not in plain_text


def test_run_request_carries_the_mode_through_to_the_graph():
    """运行请求里带着工具集名：plan 这一轮在凭据里也留得下。"""
    request = contract.RunRequest(task="只出方案", tool_set=TOOL_SET_PLAN, conversation=True)
    assert request.tool_set == TOOL_SET_PLAN
