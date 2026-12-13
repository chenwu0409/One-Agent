"""待批的选项、按习惯排序，以及"记住"的落账（契约 v25 第 25.1、25.2 节）。

这一组守住三件事：

1. **选项由后台派生**：按动作类别给，一批里混了多类时按最重的那类给；
2. **记住＝排序，不跳过审批**：主人常用的那项排第一并标出来，审批仍然每次都要人点；
3. **写文件这一类不提供"记住"**：写文件每次都要停一次（v21 第二十一节）。
"""
from __future__ import annotations

import pytest

from apcore.workbench import approval_habits, approval_options


@pytest.fixture(autouse=True)
def _clean_habits(tmp_path, monkeypatch):
    """习惯记在本机数据目录：测试里指到临时目录，不碰真实数据。"""
    monkeypatch.setattr(approval_habits, "state_path", lambda: tmp_path / "approval-habits.json")
    approval_habits.clear()
    yield
    approval_habits.clear()


def test_category_follows_the_action():
    """工具名 → 动作类别。"""
    assert approval_options.category_of("write_file") == approval_options.CATEGORY_WRITE
    assert approval_options.category_of("read_file") == approval_options.CATEGORY_READ
    assert approval_options.category_of("http_fetch") == approval_options.CATEGORY_NETWORK
    assert approval_options.category_of("run_shell") == approval_options.CATEGORY_SHELL
    assert approval_options.category_of("delegate_task") == approval_options.CATEGORY_DELEGATE
    assert approval_options.category_of("mcp_demo_echo") == approval_options.CATEGORY_EXTERNAL


def test_mixed_batch_uses_the_heaviest_category():
    """一批待批里既有写文件又有读文件：按写文件那套选项处置。"""
    category = approval_options.category_of_items(["read_file", "write_file"])
    assert category == approval_options.CATEGORY_WRITE
    options = approval_options.options_for_request(["read_file", "write_file"])
    keys = [item["key"] for item in options]
    assert approval_options.ALLOW_REMEMBER not in keys, "写文件不提供「记住」"


def test_remember_marks_but_does_not_skip():
    """非写类可以记：记住的那项排第一并标出来，但选项一个都不少。"""
    category = approval_options.CATEGORY_NETWORK
    approval_habits.record(category, approval_options.DENY)
    options = approval_options.ordered_options(category, approval_habits.preferred(category))
    assert options[0]["key"] == approval_options.DENY
    assert options[0]["recommended"] is True
    assert len(options) == 3


def test_write_category_never_offers_remember():
    """写文件：只给"允许这一次"与"拒绝"。"""
    options = approval_options.base_options(approval_options.CATEGORY_WRITE)
    keys = [item["key"] for item in options]
    assert keys == [approval_options.ALLOW_ONCE, approval_options.DENY]
    assert not any(item["remember"] for item in options)


def test_habits_record_and_clear():
    """习惯记在本机账本里，可清掉。"""
    approval_habits.record(approval_options.CATEGORY_READ, approval_options.ALLOW_ONCE)
    approval_habits.record(approval_options.CATEGORY_READ, approval_options.ALLOW_ONCE)
    approval_habits.record(approval_options.CATEGORY_READ, approval_options.DENY)
    assert approval_habits.preferred(approval_options.CATEGORY_READ) == approval_options.ALLOW_ONCE
    assert approval_habits.summary()[approval_options.CATEGORY_READ] == approval_options.DENY
    approval_habits.clear()
    assert approval_habits.preferred(approval_options.CATEGORY_READ) == ""


def test_option_lookup_rejects_unknown_key():
    """不认识的选择键＝不处置（不悄悄按默认放行）。"""
    assert approval_options.option_for(approval_options.CATEGORY_READ, "nope") is None
    found = approval_options.option_for(approval_options.CATEGORY_READ, approval_options.DENY)
    assert found is not None and found["decision"] == "reject"
