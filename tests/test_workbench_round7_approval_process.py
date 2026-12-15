"""第七轮实测反馈的落地回归（契约 v34 第三十四节）。

三条各有各的判据：

1. **「记住」要看得懂**（第 34.1 条）——待批视图带这一类的**中文名**、
   带**已记住免审类别的中文名**；「以后『写文件』都不用再问我」这一项
   **排在第一位**，措辞里带着类别名（不用猜"这一类"是哪一类）。
2. **过程明细两级展开**（第 34.2 条）——一次工具调用与它的结果**合成一条**；
   思考条目与工具条目**带用时**（量出来的数，不是估的）。
3. **缩略图能点开大图、能删**（第 34.3 条）——界面口径，
   由窗口级验收覆盖（`desktop/smoke_ui.cjs`）。

这一轮的第 1 条是**查实后改的**：主人点的「记住」落在「跑命令」那张卡上，
写文件是另一类（按类别各记各的），卡片上当时没写清楚——
查实过程见契约第 34.6 节。
"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from apcore import approvals, contract, service
from apcore.tenancy import Identity
from apcore.workbench import approval_habits, approval_options, process_view


@pytest.fixture(autouse=True)
def _clean_state(tmp_path, monkeypatch):
    """习惯与待批都记在本机数据目录：测试里指到临时目录，不碰真实数据。"""
    monkeypatch.setattr(approval_habits, "state_path", lambda: tmp_path / "approval-habits.json")
    monkeypatch.setattr(approvals, "state_path", lambda: tmp_path / "approvals.json")
    approval_habits.clear()
    approvals.clear()
    yield
    approval_habits.clear()
    approvals.clear()


def _identity() -> Identity:
    return Identity(tenant_id="round7", principal="admin", scopes=frozenset(contract.SCOPES))


# ---------------------------------------------------------------- 1. 记住要看得懂


def test_the_remember_option_comes_first_and_names_the_category():
    """「以后『写文件』都不用再问我」排在第一，措辞里带着类别名。"""
    options = approval_options.card_options(approval_options.CATEGORY_WRITE)
    assert options[0]["key"] == approval_options.ALLOW_REMEMBER
    assert options[0]["remember"] is True
    assert "写文件" in options[0]["label"], options[0]["label"]
    # 其它选项一个都不少（不预选、不藏项）。
    assert [item["key"] for item in options] == [
        approval_options.ALLOW_REMEMBER,
        approval_options.ALLOW_ONCE,
        approval_options.DENY,
    ]


def test_the_remember_option_stays_first_even_with_a_habit():
    """主人之前习惯点「允许这一次」，「以后不问」这一项**仍然排第一**。

    这正是所有者反馈的那一幕：写文件被问了两次，因为第一枚按钮不是它。
    """
    approval_habits.record(approval_options.CATEGORY_WRITE, approval_options.ALLOW_ONCE)
    options = approval_options.card_options(
        approval_options.CATEGORY_WRITE,
        approval_habits.preferred(approval_options.CATEGORY_WRITE),
    )
    assert options[0]["key"] == approval_options.ALLOW_REMEMBER
    assert options[1]["key"] == approval_options.ALLOW_ONCE
    assert options[1]["recommended"] is True


def test_the_approval_view_says_which_category_and_what_is_remembered():
    """待批视图带这一类的中文名，也带已记住免审类别的中文名。"""
    approval_habits.record(approval_options.CATEGORY_SHELL, approval_options.ALLOW_REMEMBER)
    approvals.create(
        "conv-round7",
        [approvals.ApprovalItem(
            call_id="w1", tool="write_file", args={"path": "a.txt", "content": "x"},
            summary="写文件 a.txt", reason="要写文件",
        )],
    )
    views = service.list_approvals("conv-round7", _identity())
    assert views, "这条待批应该在清单里"
    view = views[0]
    assert view.category == approval_options.CATEGORY_WRITE
    assert view.category_label == "写文件"
    # 已记住免审的类别：用中文名给主人看，不给内部代号。
    assert "跑命令" in view.standing_labels
    assert view.standing_labels == [approval_options.category_label(item) for item in view.standing]
    # 卡片上那一项排第一。
    assert view.options[0].key == approval_options.ALLOW_REMEMBER
    assert "写文件" in view.options[0].label


# ---------------------------------------------------------------- 2. 过程明细两级展开


RAW = [
    {"type": "human", "content": "跑个命令看看"},
    {"type": "ai", "content": "<think>先想想怎么跑</think>",
     "response_metadata": {"apcore_think_seconds": 1.25}},
    {"type": "ai", "content": "",
     "tool_calls": [{"id": "c1", "name": "run_shell", "args": {"command": "echo hi"}}]},
    {"type": "tool", "name": "run_shell", "tool_call_id": "c1", "content": "[exit=0]\nhi",
     "status": "success", "additional_kwargs": {"apcore_elapsed_seconds": 0.42}},
    {"type": "ai", "content": "跑完了。"},
]


def test_the_call_and_its_result_are_one_entry():
    """一次工具调用与它的结果合成一条（不再拆成"已发起／已完成"两行）。"""
    segments = process_view.segments(RAW)
    entries = [item for item in segments[2] if item["kind"] == "tool"]
    assert len(entries) == 1, entries
    entry = entries[0]
    assert entry["name"] == "run_shell"
    assert entry["detail"] == "echo hi", entry["detail"]  # 指令原文
    assert "hi" in entry["result"], entry["result"]  # 执行结果
    assert entry["status"] == "已完成"
    assert entry["elapsed_seconds"] == pytest.approx(0.42)


def test_the_entries_carry_the_measured_time():
    """思考条目与工具条目都带用时（量出来的）。"""
    segments = process_view.segments(RAW)
    thinking = [item for item in segments[1] if item["kind"] == "thinking"]
    assert thinking and thinking[0]["elapsed_seconds"] == pytest.approx(1.25)
    tool = [item for item in segments[2] if item["kind"] == "tool"][0]
    assert tool["elapsed_seconds"] == pytest.approx(0.42)


def test_the_call_without_a_result_still_shows_as_started():
    """结果还没回来：条目仍在，状态是「已发起」，没有用时就不显示用时。"""
    raw = [
        {"type": "ai", "content": "",
         "tool_calls": [{"id": "c1", "name": "run_shell", "args": {"command": "echo hi"}}]},
    ]
    entries = process_view.segments(raw)[0]
    assert entries[0]["status"] == "已发起"
    assert entries[0]["elapsed_seconds"] == 0.0


def test_the_graph_stamps_the_tool_time_on_the_result():
    """工具执行用时盖在工具结果上（随断点落盘，重启后还在）。"""
    from apcore.graph import _stamp_tool_elapsed

    message = _stamp_tool_elapsed(ToolMessage(content="hi", tool_call_id="c1", name="run_shell"), 0.5)
    assert message.additional_kwargs["apcore_elapsed_seconds"] == pytest.approx(0.5)


def test_the_graph_stamps_the_think_time_on_the_reply():
    """模型调用用时盖在回复上（与"这一轮总共等了多久"分开记）。"""
    from apcore.graph import _stamp_reply

    message = _stamp_reply(AIMessage(content="<think>想了</think>"), elapsed_seconds=9.0,
                            model_key="m27", think_seconds=1.5)
    assert message.response_metadata["apcore_think_seconds"] == pytest.approx(1.5)
    assert message.response_metadata["apcore_elapsed_seconds"] == pytest.approx(9.0)
