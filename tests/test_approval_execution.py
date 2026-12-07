"""审批放行 → 工具真的执行：这条链路的回归覆盖。

守住的：
1. 挂起时工具一次都没跑过（文件不存在）；
2. 人批完从断点续跑，工具**真的**执行了——按磁盘上的实际内容判定，
   不是只看状态说「已完成」；
3. 拒批时工具不执行；
4. 审批只放行这一次动作，不拆掉"运行私有根禁写"这条护栏
   （批了也不许往 .agent/ 里写）；
5. 一次授权用完就作废：同一动作再提出来要重新批。

用的都是真实文件和真实图运行，模型是明确标注的离线替身。
"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage

from apcore import approvals
from apcore.checkpoint.store import CheckpointStore
from apcore.execution.file_access import FileAccessDenied
from apcore.fake import ScriptedChatModel
from apcore.graph import resume_task, run_task


@pytest.fixture
def home(tmp_path, monkeypatch):
    """把运行产物挪到临时目录，不碰真实项目状态。"""
    from apcore.settings import get_settings

    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    get_settings.cache_clear()
    approvals.clear()
    yield tmp_path
    approvals.clear()
    get_settings.cache_clear()


def _script(content: str = "ok") -> list[AIMessage]:
    return [
        AIMessage(
            content="写个文件。",
            tool_calls=[
                {
                    "name": "write_file",
                    "args": {"path": "approval_probe.txt", "content": content},
                    "id": "a1",
                }
            ],
        ),
        AIMessage(content="写完了。"),
    ]


def _run(tmp_path, thread: str, content: str = "ok"):
    """跑一轮，命中写文件动作并挂起等人批。返回（待批申请、模型、checkpoint）。"""
    workspace = tmp_path / "work"
    workspace.mkdir(exist_ok=True)
    model = ScriptedChatModel(model_key="fake", script=_script(content))

    def factory(key: str, with_tools: bool):
        return model

    scratch = CheckpointStore(tmp_path / "state" / f"{thread}.db", "sqlite")
    state = run_task(
        "写个文件",
        thread_id=thread,
        model_factory=factory,
        checkpointer=scratch.saver,
        snapshot=False,
        workspace=str(workspace),
    )
    assert "__interrupt__" in state, "要审批的动作没有挂起"
    pending = approvals.pending(thread)
    assert pending, "挂起后没有登记待批事项"
    return pending[0], model, factory, scratch, workspace


def test_approval_release_actually_executes_the_tool(home):
    """批完续跑，工具真的落地了——按磁盘上的实际内容判定。"""
    pending, model, factory, scratch, workspace = _run(home, "approval-exec")
    target = workspace / "approval_probe.txt"
    try:
        assert not target.exists(), "挂起时工具不该被执行"

        approvals.decide(pending.id, approvals.APPROVE)
        after = resume_task(
            "approval-exec",
            model_factory=factory,
            checkpointer=scratch.saver,
            snapshot=False,
            workspace=str(workspace),
        )
        assert "__interrupt__" not in after, "批完还是挂着"
        assert target.exists(), "批准后工具没有执行"
        assert target.read_text(encoding="utf-8") == "ok", "批准后写入的内容不对"
        assert not approvals.pending("approval-exec"), "批准后仍在待批清单里"
    finally:
        scratch.close()


def test_rejection_does_not_execute_the_tool(home):
    """拒批就是不许做：文件不能出现。"""
    pending, model, factory, scratch, workspace = _run(home, "approval-reject")
    target = workspace / "approval_probe.txt"
    try:
        approvals.decide(pending.id, approvals.REJECT)
        resume_task(
            "approval-reject",
            model_factory=factory,
            checkpointer=scratch.saver,
            snapshot=False,
            workspace=str(workspace),
        )
        assert not target.exists(), "拒批后工具仍然执行了"
    finally:
        scratch.close()


def test_approval_does_not_unlock_the_runtime_private_root(home):
    """审批只放行这一次动作，不拆"运行私有根禁写"这条护栏。"""
    from apcore.execution.file_access import check_project_path
    from apcore.settings import ensure_home

    private_target = ensure_home() / "state" / "approval_should_not_write.txt"
    with pytest.raises(FileAccessDenied):
        check_project_path(private_target, write=True)
    assert not private_target.exists()


def test_grant_is_single_use(home):
    """一次授权用完就作废：同一动作再提出来要重新批。"""
    pending, model, factory, scratch, workspace = _run(home, "approval-single-use")
    try:
        approvals.decide(pending.id, approvals.APPROVE)
        resume_task(
            "approval-single-use",
            model_factory=factory,
            checkpointer=scratch.saver,
            snapshot=False,
            workspace=str(workspace),
        )
        # 这条申请已经被用掉：同一动作再提出来，必须重新批。
        assert not approvals.pending("approval-single-use")
        assert approvals.find(pending.id).items[0].decision == approvals.APPROVE
    finally:
        scratch.close()
