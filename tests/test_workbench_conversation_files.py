"""会话里的文件树（契约 v40 第四十节）。

这一组守住四件事：

1. **三处来源合并**——主人上传的附件、Agent 读过的文件、Agent 写过的文件，
   聚成**一条会话维度**的清单；
2. **只给项目内相对路径**——跨项目的文件一律不露；
3. **"读过"属于过程明细**——客户身份拿不到，带"人批准"权限的主体才有；
4. **文件被删了也要留着**——它仍然被这次会话碰过（标"已删除"）。
"""
from __future__ import annotations

import pytest

from apcore import contract
from apcore.tenancy import Identity
from apcore.workbench import conversation_files, project_api

RAW = [
    {"type": "human", "content": "帮我看看这份说明", "attachments": ["附件/说明.pdf"]},
    {"type": "ai", "content": "", "tool_calls": [
        {"name": "read_file", "args": {"path": "docs/需求.md"}},
        {"name": "write_file", "args": {"path": "out/结论.txt"}},
    ]},
]


def _identity(scopes=contract.SCOPES) -> Identity:
    return Identity(tenant_id="surface", principal="admin", scopes=frozenset(scopes))


def test_the_three_sources_are_merged():
    """上传的、读过的、写过的，聚在同一条清单里。"""
    items = conversation_files.collect(
        RAW, project_root=None, identity=_identity(), show_process=True,
    )
    roles = {item.relative_path: item.roles for item in items}
    assert roles["附件/说明.pdf"] == ("上传",)
    assert roles["docs/需求.md"] == ("读过",)
    assert roles["out/结论.txt"] == ("写过",)


def test_reading_is_process_detail_customer_cannot_see():
    """"读过"是过程明细（契约 v25 第 25.3 条）：客户身份拿不到。"""
    items = conversation_files.collect(
        RAW, project_root=None, identity=_identity(), show_process=False,
    )
    paths = [item.relative_path for item in items]
    assert "docs/需求.md" not in paths
    # 上传与产出是交付物本身，客户看得到。
    assert "附件/说明.pdf" in paths
    assert "out/结论.txt" in paths


def test_the_same_file_touched_twice_appears_once():
    """同一个文件既上传又被读过，只出现一条（角色合并）。"""
    raw = [
        {"type": "human", "content": "看这个", "attachments": ["out/结论.txt"]},
        {"type": "ai", "content": "", "tool_calls": [
            {"name": "read_file", "args": {"path": "out/结论.txt"}},
        ]},
    ]
    items = conversation_files.collect(
        raw, project_root=None, identity=_identity(), show_process=True,
    )
    assert len(items) == 1
    assert items[0].roles == ("上传", "读过")


def test_paths_outside_the_project_never_show_up():
    """跨项目的文件不许露（绝对路径落在项目外的一律丢掉）。"""
    raw = [{"type": "ai", "content": "", "tool_calls": [
        {"name": "read_file", "args": {"path": "F:/别的项目/机密.txt"}},
        {"name": "read_file", "args": {"path": "../外面/文件.txt"}},
    ]}]
    items = conversation_files.collect(
        raw, project_root=None, identity=_identity(), show_process=True,
    )
    assert items == ()


def test_commands_are_not_guessed_at():
    """跑命令动了哪些文件**不猜**——只认参数里明确带 `path` 的文件动作。"""
    raw = [{"type": "ai", "content": "", "tool_calls": [
        {"name": "run_shell", "args": {"command": "cp a.txt b.txt"}},
    ]}]
    items = conversation_files.collect(
        raw, project_root=None, identity=_identity(), show_process=True,
    )
    assert items == ()


def test_a_deleted_file_is_still_listed(tmp_path):
    """文件被删了也要留着——它仍然被这次会话碰过（标"已删除"）。"""
    raw = [{"type": "ai", "content": "", "tool_calls": [
        {"name": "write_file", "args": {"path": "out/结论.txt"}},
    ]}]
    items = conversation_files.collect(
        raw, project_root=str(tmp_path), identity=_identity(), show_process=True,
    )
    assert len(items) == 1
    assert items[0].relative_path == "out/结论.txt"
    # 文件已经不在了：如实标"已删除"，不装作还在。
    assert items[0].exists is False


def test_an_absolute_path_inside_the_project_becomes_relative(tmp_path):
    """项目内的绝对路径换算成相对路径（界面上拿它去开预览）。"""
    target = tmp_path / "out" / "结论.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("结果", encoding="utf-8")
    raw = [{"type": "ai", "content": "", "tool_calls": [
        {"name": "write_file", "args": {"path": str(target)}},
    ]}]
    items = conversation_files.collect(
        raw, project_root=str(tmp_path), identity=_identity(), show_process=True,
    )
    assert len(items) == 1
    assert items[0].relative_path == "out/结论.txt"
    assert items[0].exists is True


def test_the_conversation_endpoint_gives_the_list(monkeypatch):
    """会话文件接口把清单给出来。"""
    monkeypatch.setattr(
        "apcore.workbench.project_api.service.thread_messages",
        lambda *args, **kwargs: list(RAW),
    )
    monkeypatch.setattr(
        "apcore.workbench.project_api.projects.get_project",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "apcore.workbench.project_api._visible_conversation",
        lambda conversation_id, identity: {
            "conversation_id": conversation_id, "project_id": "P-001",
            "title": "t", "created_at": "", "owner": "admin",
        },
    )
    snapshot = project_api.conversation_files("conv-1", _identity())
    assert snapshot.conversation_id == "conv-1"
    assert snapshot.project_id == "P-001"
    paths = [item.relative_path for item in snapshot.items]
    assert "附件/说明.pdf" in paths
    assert "docs/需求.md" in paths


def test_another_owner_cannot_see_the_list(monkeypatch):
    """不是你的会话，清单连门都进不去（可见性按归属判）。"""
    from apcore import service

    def _deny(conversation_id, identity):
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "这条会话不属于你")

    monkeypatch.setattr(
        "apcore.workbench.project_api._visible_conversation", _deny,
    )
    with pytest.raises(service.ServiceError):
        project_api.conversation_files("conv-x", _identity())
