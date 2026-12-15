"""改文件前给 diff 预览（契约 v41 第四十一节）。

这一组守住六件事：

1. **改一个已存在的文件** → 差异里看得见删掉的旧行与加上来的新行；
2. **建一个新文件** → 标「新建」，差异从空文件算起；
3. **项目外的路径** → **不给差异**（不露别的目录里的内容）；
4. **不是写文件动作**（读文件、跑命令……）→ **不给差异**（不猜）；
5. **二进制或过大的文件** → 不给逐行差异，但**说清为什么**；
6. **待批清单每次读都重算一遍** → 盘上的文件变了，差异跟着变；
7. **远端来的身份看不到差异正文** → 本地目录只经同机服务给。
"""
from __future__ import annotations

import pytest

from apcore import approvals, contract, runtime_ctx, service
from apcore.tenancy import Identity
from apcore.workbench import approval_diff


@pytest.fixture(autouse=True)
def _clean_state(tmp_path, monkeypatch):
    """待批记在本机数据目录：测试里指到临时目录，不碰真实数据。"""
    monkeypatch.setattr(approvals, "state_path", lambda: tmp_path / "approvals.json")
    approvals.clear()
    yield
    approvals.clear()
    runtime_ctx.clear_model_factories()


def _identity() -> Identity:
    """同机身份（本地目录只经同机服务给）。"""
    return Identity(
        tenant_id="round41", principal="admin", scopes=frozenset(contract.SCOPES), local=True
    )


def _remote_identity() -> Identity:
    """远端来的身份（同机那条纪律的另一头）。"""
    return Identity(
        tenant_id="round41", principal="customer", scopes=frozenset(contract.SCOPES), local=False
    )


# ---------------------------------------------------------------- 差异本身


def test_modifying_a_file_shows_the_old_and_the_new_lines(tmp_path):
    """改一个已存在的文件：差异里看得见删掉的旧行与加上来的新行。"""
    target = tmp_path / "报告.md"
    target.write_text("# 报告\n\n旧的一行。\n", encoding="utf-8")

    change = approval_diff.preview(
        "write_file", {"path": "报告.md", "content": "# 报告\n\n新的一行。\n"}, tmp_path
    )

    assert change is not None
    assert change.path == "报告.md"
    assert change.kind == approval_diff.KIND_MODIFIED
    assert "-旧的一行。" in change.diff
    assert "+新的一行。" in change.diff
    assert change.added == 1
    assert change.removed == 1


def test_a_new_file_is_marked_as_new(tmp_path):
    """文件还不存在：标「新建」，差异从空文件算起。"""
    change = approval_diff.preview(
        "write_file", {"path": "子目录/新文件.md", "content": "第一行\n"}, tmp_path
    )

    assert change is not None
    assert change.kind == approval_diff.KIND_NEW
    assert change.path == "子目录/新文件.md"
    assert "+第一行" in change.diff
    assert change.added == 1
    assert change.removed == 0


def test_paths_outside_the_project_get_no_diff(tmp_path):
    """项目外的路径一律不给差异（不露别的目录里的内容）。"""
    outside = tmp_path.parent / "别人的目录.txt"
    outside.write_text("不该被看见\n", encoding="utf-8")
    project = tmp_path / "项目"
    project.mkdir()

    change = approval_diff.preview(
        "write_file", {"path": str(outside), "content": "写点什么\n"}, project
    )

    assert change is None


def test_other_actions_get_no_diff(tmp_path):
    """不是写文件动作：不给差异（跑命令动了什么文件不猜）。"""
    assert approval_diff.preview("read_file", {"path": "a.md"}, tmp_path) is None
    assert approval_diff.preview(
        "run_shell", {"command": "echo hi > a.md"}, tmp_path
    ) is None
    # 参数不全（没有内容）也给不出差异。
    assert approval_diff.preview("write_file", {"path": "a.md"}, tmp_path) is None


def test_binary_and_huge_files_say_why_there_is_no_line_diff(tmp_path):
    """二进制或过大的文件：不给逐行差异，但说清为什么。"""
    binary = tmp_path / "图.png"
    binary.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x01\x02")
    change = approval_diff.preview(
        "write_file", {"path": "图.png", "content": "改一下\n"}, tmp_path
    )
    assert change is not None
    assert change.diff == ""
    assert "二进制" in change.note, change.note

    huge = tmp_path / "大文件.txt"
    huge.write_text("行\n" * 300000, encoding="utf-8")
    change = approval_diff.preview(
        "write_file", {"path": "大文件.txt", "content": "改一下\n"}, tmp_path
    )
    assert change is not None
    assert change.diff == ""
    assert "较大" in change.note, change.note


def test_identical_content_is_marked_as_no_change(tmp_path):
    """内容与现有文件一致：标「无变化」，不给差异正文。"""
    target = tmp_path / "一样.md"
    target.write_text("一模一样\n", encoding="utf-8")

    change = approval_diff.preview(
        "write_file", {"path": "一样.md", "content": "一模一样\n"}, tmp_path
    )

    assert change is not None
    assert change.kind == approval_diff.KIND_SAME
    assert change.added == 0
    assert change.removed == 0


# ---------------------------------------------------------------- 待批清单带出差异


def test_the_approval_list_carries_the_diff(tmp_path):
    """待批清单里的写文件那一项，带着差异（界面据此摆出来）。"""
    (tmp_path / "报告.md").write_text("旧内容\n", encoding="utf-8")
    runtime_ctx.register_workspace("conv-diff", str(tmp_path))
    approvals.create(
        "conv-diff",
        [approvals.ApprovalItem(
            call_id="call-1", tool="write_file",
            args={"path": "报告.md", "content": "新内容\n"},
            summary="写入文件：报告.md", reason="要改文件，先问一声")],
    )

    views = service.list_approvals("conv-diff", _identity())

    assert len(views) == 1
    change = views[0].items[0].file_change
    assert change is not None
    assert change.path == "报告.md"
    assert change.kind == approval_diff.KIND_MODIFIED
    assert "-旧内容" in change.diff
    assert "+新内容" in change.diff


def test_the_diff_is_recomputed_on_every_read(tmp_path):
    """盘上的文件变了，差异跟着变（不拿过期快照糊弄人）。"""
    target = tmp_path / "报告.md"
    target.write_text("第一版\n", encoding="utf-8")
    runtime_ctx.register_workspace("conv-diff", str(tmp_path))
    approvals.create(
        "conv-diff",
        [approvals.ApprovalItem(
            call_id="call-1", tool="write_file",
            args={"path": "报告.md", "content": "新内容\n"},
            summary="写入文件：报告.md", reason="要改文件，先问一声")],
    )

    first = service.list_approvals("conv-diff", _identity())[0].items[0].file_change
    target.write_text("第二版\n", encoding="utf-8")
    second = service.list_approvals("conv-diff", _identity())[0].items[0].file_change

    assert first is not None and second is not None
    assert "-第一版" in first.diff
    assert "-第二版" in second.diff
    assert "-第一版" not in second.diff


def test_actions_that_cannot_be_diffed_carry_no_diff(tmp_path):
    """读文件那一类动作：待批清单照旧，只是没有差异这一块。"""
    runtime_ctx.register_workspace("conv-diff", str(tmp_path))
    approvals.create(
        "conv-diff",
        [approvals.ApprovalItem(
            call_id="call-1", tool="read_file", args={"path": "报告.md"},
            summary="读取文件：报告.md", reason="只读，不改任何东西")],
    )

    views = service.list_approvals("conv-diff", _identity())

    assert len(views) == 1
    assert views[0].items[0].file_change is None


def test_remote_identities_get_no_diff(tmp_path):
    """远端来的身份看不到差异正文（本地目录只经同机服务给）。"""
    (tmp_path / "报告.md").write_text("旧内容\n", encoding="utf-8")
    runtime_ctx.register_workspace("conv-diff", str(tmp_path))
    approvals.create(
        "conv-diff",
        [approvals.ApprovalItem(
            call_id="call-1", tool="write_file",
            args={"path": "报告.md", "content": "新内容\n"},
            summary="写入文件：报告.md", reason="要改文件，先问一声")],
    )

    views = service.list_approvals("conv-diff", _remote_identity())

    assert len(views) == 1
    assert views[0].items[0].file_change is None
