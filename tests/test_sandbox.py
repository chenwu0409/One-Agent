"""安全沙箱 + 人工审批回归集。

守住三条口径：
1. 只读免审、改动必审、高危直拒；
2. 审批发生在动手之前——人没答，工具一次都没跑过；
3. 授权只在其作用域内有效，用一次就作废；高危命令不受授权影响。
"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from apcore import approvals, sandbox
from apcore.checkpoint.store import CheckpointStore
from apcore.fake import ScriptedChatModel
from apcore.graph import resume_task, run_task
from apcore.grants import DELEGATE, WRITE, grants_for_decision
from apcore.subagents.graph import run_subagent
from apcore.tool_gate import plan as gate_plan


@pytest.fixture
def sandbox_home(tmp_path, monkeypatch):
    """把运行产物（待批清单、记忆、产物登记）挪到临时目录，不碰真实项目状态。

    工具的写入根目录也一起挪走：`_root()` 决定"项目目录"在哪，
    指向临时目录就不会往真实仓库里写测试文件。
    """
    from apcore.memory import layers
    from apcore.settings import get_settings

    home = tmp_path / "home"
    monkeypatch.setenv("AP_HOME", str(home))
    get_settings.cache_clear()
    layers.bootstrap()
    monkeypatch.setattr("apcore.tools._root", lambda: tmp_path)
    approvals.clear()
    yield tmp_path
    approvals.clear()
    get_settings.cache_clear()


def _shared_factory(script):
    model = ScriptedChatModel(model_key="fake", script=script)

    def factory(key: str, with_tools: bool):
        return model

    return factory, model


def _write_script(name: str = "_t_sandbox.txt", call_id: str = "w1") -> list[AIMessage]:
    return [
        AIMessage(
            content="写个文件。",
            tool_calls=[
                {
                    "name": "write_file",
                    "args": {"path": f".agent/state/{name}", "content": "ok"},
                    "id": call_id,
                }
            ],
        ),
        AIMessage(content="写完了。"),
    ]


# ---------------------------------------------------------------- 判定口径


def test_readonly_command_is_allowed():
    d = sandbox.classify("run_shell", {"command": "git status"})
    assert d.action == sandbox.ALLOW


def test_readonly_command_chain_is_allowed():
    """复合命令里每一段都只读才放行。"""
    d = sandbox.classify("run_shell", {"command": "git status && git diff"})
    assert d.action == sandbox.ALLOW


def test_mutating_command_needs_approval():
    d = sandbox.classify("run_shell", {"command": "pip install requests"})
    assert d.action == sandbox.APPROVE
    assert d.grant == WRITE


def test_chained_mutating_command_needs_approval():
    """只读后面跟着改动，整条都要批。"""
    d = sandbox.classify("run_shell", {"command": "git status && rm file.txt"})
    assert d.action == sandbox.APPROVE


def test_dangerous_command_is_denied():
    d = sandbox.classify("run_shell", {"command": "rm -rf build"})
    assert d.action == sandbox.DENY


def test_dangerous_command_is_denied_even_with_grant():
    """高危命令直接拒绝，授权救不了它。"""
    d = sandbox.classify("run_shell", {"command": "rm -rf build"}, grants={WRITE: True})
    assert d.action == sandbox.DENY


def test_write_file_needs_approval():
    d = sandbox.classify("write_file", {"path": "a.txt", "content": "x"})
    assert d.action == sandbox.APPROVE


def test_read_file_is_allowed():
    d = sandbox.classify("read_file", {"path": "README.md"})
    assert d.action == sandbox.ALLOW


def test_unregistered_tool_is_treated_as_strictest():
    """没登记的工具按最严处理——这是将来 MCP 工具进来的那道门。"""
    d = sandbox.classify("mcp_some_tool", {})
    assert d.action == sandbox.APPROVE


def test_grant_allows_mutation():
    d = sandbox.classify("write_file", {"path": "a.txt"}, grants={WRITE: True})
    assert d.action == sandbox.ALLOW


def test_grant_name_must_match():
    """授权名对不上就不能放行。"""
    d = sandbox.classify("write_file", {"path": "a.txt"}, grants={"other": True})
    assert d.action == sandbox.APPROVE


def test_delegate_grant_covers_write():
    """批了委派：子任务内的项目内改动也一并放行。"""
    g = grants_for_decision(DELEGATE)
    assert g[DELEGATE] and g[WRITE]


def test_write_grant_does_not_cover_delegate():
    """批了写文件不等于批了委派子任务。"""
    g = grants_for_decision(WRITE)
    assert g[WRITE] and DELEGATE not in g


# ---------------------------------------------------------------- 待批清单


def test_approval_record_is_stable(sandbox_home):
    """同一批内容重复登记不会堆出多条（节点重跑时会重复登记）。"""
    item = approvals.ApprovalItem(
        call_id="c1", tool="write_file", args={"path": "a.txt"}, summary="写 a.txt", reason="要批"
    )
    first = approvals.create("t1", [item])
    second = approvals.create("t1", [item])
    assert first.id == second.id
    assert len(approvals.pending("t1")) == 1


def test_consumed_decision_cannot_be_reused(sandbox_home):
    """批过的授权用一次就作废：同一个动作再提出来要重新批。"""
    item = approvals.ApprovalItem(
        call_id="c1", tool="write_file", args={"path": "a.txt"}, summary="写 a.txt", reason="要批"
    )
    req = approvals.create("t1", [item])
    approvals.decide(req.id, approvals.APPROVE)
    approvals.mark_consumed(req.id)
    again = approvals.create("t1", [item])
    assert again.id != req.id, "用掉的结论被复用了一次"
    assert len(approvals.pending("t1")) == 1


# ---------------------------------------------------------------- 闸门与执行


def test_gate_plan_splits_calls():
    calls = [
        {"name": "read_file", "args": {"path": "README.md"}, "id": "a"},
        {"name": "write_file", "args": {"path": "x.txt"}, "id": "b"},
        {"name": "run_shell", "args": {"command": "rm -rf x"}, "id": "c"},
    ]
    p = gate_plan(calls)
    assert [i.call_id for i in p.allowed] == ["a"]
    assert [i.call_id for i in p.needs_approval] == ["b"]
    assert [i.call_id for i in p.denied] == ["c"]
    assert p.has_approval


# ---------------------------------------------------------------- 挂起与恢复


def test_mutating_call_suspends_before_running(sandbox_home, tmp_path):
    """要审批的动作必须先挂起：人没答，工具一次都没跑过。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    factory, _ = _shared_factory(_write_script())
    try:
        state = run_task(
            "写文件",
            thread_id="sb-1",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
        )
        assert "__interrupt__" in state, "没有挂起"
        pending = approvals.pending("sb-1")
        assert pending, "挂起时没有登记待批事项"
        assert pending[0].items[0].tool == "write_file"
        # 工具还没跑：项目里不该出现写入结果
        assert not (tmp_path / ".agent" / "state" / "_t_sandbox.txt").exists()
    finally:
        store.close()


def test_approved_call_runs_on_resume(sandbox_home, tmp_path):
    """批了才动手：恢复后工具真的执行了。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    factory, _ = _shared_factory(_write_script())
    try:
        run_task(
            "写文件",
            thread_id="sb-2",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
        )
        req = approvals.pending("sb-2")[0]
        approvals.decide(req.id, approvals.APPROVE)
        state = resume_task(
            "sb-2",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
        )
        assert "__interrupt__" not in state, "批完还是挂着"
        tool_msgs = [m for m in state["messages"] if isinstance(m, ToolMessage)]
        assert tool_msgs, "没有工具结果"
        assert "已写入" in tool_msgs[0].content
        assert (tmp_path / ".agent" / "state" / "_t_sandbox.txt").exists()
    finally:
        store.close()


def test_rejected_call_does_not_run(sandbox_home, tmp_path):
    """拒绝：工具不执行，但模型要收到说明（它才知道该换什么做法）。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    factory, _ = _shared_factory(_write_script())
    try:
        run_task(
            "写文件",
            thread_id="sb-3",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
        )
        req = approvals.pending("sb-3")[0]
        approvals.decide(req.id, approvals.REJECT)
        state = resume_task(
            "sb-3",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
        )
        tool_msgs = [m for m in state["messages"] if isinstance(m, ToolMessage)]
        assert tool_msgs, "没有工具结果"
        assert "未执行" in tool_msgs[0].content
        assert "人工未批准" in tool_msgs[0].content
        assert not (tmp_path / ".agent" / "state" / "_t_sandbox.txt").exists()
    finally:
        store.close()


def test_resume_without_decision_keeps_waiting(sandbox_home, tmp_path):
    """人还没批就恢复：继续挂着等答复，不能默认当成拒绝。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    factory, _ = _shared_factory(_write_script())
    try:
        run_task(
            "写文件",
            thread_id="sb-4",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
        )
        with pytest.raises(approvals.PendingApprovalError):
            resume_task(
                "sb-4",
                model_factory=factory,
                checkpointer=store.saver,
                snapshot=False,
            )
    finally:
        store.close()


def test_denied_command_never_runs(sandbox_home, tmp_path):
    """高危命令：直接拒绝，不挂起，也不执行。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    script = [
        AIMessage(
            content="删掉。",
            tool_calls=[
                {"name": "run_shell", "args": {"command": "rm -rf build"}, "id": "d1"}
            ],
        ),
        AIMessage(content="不删。"),
    ]
    factory, _ = _shared_factory(script)
    try:
        state = run_task(
            "删目录",
            thread_id="sb-5",
            model_factory=factory,
            checkpointer=store.saver,
            snapshot=False,
        )
        assert "__interrupt__" not in state, "高危命令不该进审批流程"
        tool_msgs = [m for m in state["messages"] if isinstance(m, ToolMessage)]
        assert tool_msgs and "未执行" in tool_msgs[0].content
        assert not approvals.pending("sb-5"), "高危命令不该出现在待批清单"
    finally:
        store.close()


# ---------------------------------------------------------------- 子 Agent


def test_subagent_without_grant_cannot_write(sandbox_home, tmp_path):
    """子 Agent 拿不到人：没有父级授权就写不了，退回并说明原因。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    script = [
        AIMessage(
            content="写文件。",
            tool_calls=[
                {
                    "name": "write_file",
                    "args": {"path": ".agent/state/_t_sub.txt", "content": "x"},
                    "id": "s1",
                }
            ],
        ),
        AIMessage(
            content='{"summary": "被拦了", "evidence": [], "open_issues": ["需人工批准"], "artifacts": []}'
        ),
    ]
    factory, _ = _shared_factory(script)
    try:
        result = run_subagent(
            {"task_id": "T1", "role": "coder", "objective": "写个文件"},
            thread_id="sub-nog",
            model_factory=factory,
            checkpointer=store.saver,
        )
        assert result["status"] in ("done", "blocked")
        assert not (tmp_path / ".agent" / "state" / "_t_sub.txt").exists()
    finally:
        store.close()


def test_subagent_with_grant_can_write(sandbox_home, tmp_path):
    """父级批了委派：子任务内的项目内改动直接放行。"""
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    script = [
        AIMessage(
            content="写文件。",
            tool_calls=[
                {
                    "name": "write_file",
                    "args": {"path": ".agent/state/_t_sub2.txt", "content": "x"},
                    "id": "s2",
                }
            ],
        ),
        AIMessage(
            content='{"summary": "写完了", "evidence": [".agent/state/_t_sub2.txt"], "open_issues": [], "artifacts": []}'
        ),
    ]
    factory, _ = _shared_factory(script)
    try:
        result = run_subagent(
            {"task_id": "T1", "role": "coder", "objective": "写个文件"},
            thread_id="sub-grant",
            model_factory=factory,
            checkpointer=store.saver,
            grants={WRITE: True},
        )
        assert result["status"] == "done", result
        assert (tmp_path / ".agent" / "state" / "_t_sub2.txt").exists()
    finally:
        store.close()
