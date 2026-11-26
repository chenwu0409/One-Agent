"""命令行口径回归集：待批清单、批决、恢复。

守住的：
1. `ap approvals` 列得出待批事项，`ap approve` 能批；
2. 批完 `ap resume` 真的会跑起来，而不是空转；
3. 人还没批就恢复 → 明确提示还在等，不静默当成拒绝。
"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage

from apcore import approvals
from apcore.cli import main
from apcore.fake import ScriptedChatModel
from apcore.graph import run_task


@pytest.fixture
def sandbox_home(tmp_path, monkeypatch):
    """把运行产物挪到临时目录，不碰真实项目状态。"""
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


def _write_script() -> list[AIMessage]:
    return [
        AIMessage(
            content="写个文件。",
            tool_calls=[
                {
                    "name": "write_file",
                    "args": {"path": ".agent/state/_t_cli.txt", "content": "ok"},
                    "id": "c1",
                }
            ],
        ),
        AIMessage(content="写完了。"),
    ]


def _make_pending(tmp_path, thread: str = "cli-1") -> str:
    """跑一次任务，让它挂在审批上，返回申请号。

    用默认 checkpointer（落在临时 AP_HOME 下），这样 CLI 的 resume
    找得到同一个 thread——命令行走的正是这条路径。
    """
    model = ScriptedChatModel(model_key="fake", script=_write_script())

    def factory(key: str, with_tools: bool):
        return model

    state = run_task(
        "写文件",
        thread_id=thread,
        model_factory=factory,
        snapshot=False,
    )
    assert "__interrupt__" in state
    return approvals.pending(thread)[0].id


def test_approvals_command_lists_pending(sandbox_home, capsys):
    """待批清单要列得出来，人才知道要批什么。"""
    appr_id = _make_pending(sandbox_home)
    code = main(["approvals", "--thread", "cli-1"])
    out = capsys.readouterr().out
    assert code == 0
    assert appr_id in out
    assert "写入文件" in out


def test_approve_command_records_decision(sandbox_home, capsys):
    """批决要写进待批清单，并且批完清单里就不再显示。"""
    appr_id = _make_pending(sandbox_home)
    assert main(["approve", appr_id, "--approve"]) == 0
    out = capsys.readouterr().out
    assert "批准" in out
    assert not approvals.pending("cli-1")
    # 结论已记录，可回查
    assert approvals.find(appr_id).items[0].decision == approvals.APPROVE


def test_reject_command_records_decision(sandbox_home, capsys):
    appr_id = _make_pending(sandbox_home)
    assert main(["approve", appr_id, "--reject"]) == 0
    assert approvals.find(appr_id).items[0].decision == approvals.REJECT


def test_approve_unknown_id_fails(sandbox_home, capsys):
    assert main(["approve", "ap-doesnotexist", "--approve"]) == 1
    assert "找不到" in capsys.readouterr().out


def test_resume_without_decision_reports_waiting(sandbox_home, capsys):
    """人还没批就恢复：明确提示还在等，不静默当成拒绝。"""
    _make_pending(sandbox_home)
    code = main(["resume", "cli-1", "--dry"])
    out = capsys.readouterr().out
    assert code == 2, out
    assert "还没批完" in out
    # 清单还在，人可以接着批
    assert approvals.pending("cli-1")


def test_resume_after_approval_continues(sandbox_home, capsys):
    """批完再恢复：任务能跑完。"""
    appr_id = _make_pending(sandbox_home)
    main(["approve", appr_id, "--approve"])
    capsys.readouterr()
    code = main(["resume", "cli-1", "--dry"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "续跑结论" in out
    assert (sandbox_home / ".agent" / "state" / "_t_cli.txt").exists()
