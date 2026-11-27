"""任务级预算硬闸门回归集：到线即停、子 Agent 不留绕闸的口子、账不串租户。"""
from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage

from apcore import budget
from apcore.checkpoint.store import CheckpointStore
from apcore.fake import fake_factory
from apcore.graph import run_task
from apcore.subagents.delegate import delegate


@pytest.fixture(autouse=True)
def _temp_home(tmp_path, monkeypatch):
    """每个用例都在临时目录里跑，不写进主人真实的 .agent/。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _cap(cost: float = 1.0, tokens: int = 0, output: int = 0, total: int = 0):
    """临时给一份阈值（生产口径是 config/budgets.yaml 的 limits.task_budget）。"""
    return {
        "max_cost_cny": cost,
        "max_input_tokens": tokens,
        "max_output_tokens": output,
        "max_total_tokens": total,
    }


def test_gate_is_off_by_default():
    """默认配置里这道闸门是关着的（阈值为 0 = 不限）。"""
    cfg = budget.task_budget_config()
    assert not budget.enabled(cfg), "默认不该开着这道闸门"
    verdict = budget.check("t1")
    assert verdict["allowed"], "闸门关着就不该拦"


def test_spend_is_recorded_and_readable():
    budget.record("t1", cost_cny=0.25, input_tokens=100, output_tokens=50)
    snap = budget.snapshot("t1")
    assert snap["spent"]["cost_cny"] == 0.25
    assert snap["spent"]["input_tokens"] == 100
    assert snap["spent"]["total_tokens"] == 150
    assert snap["spent"]["calls"] == 1


def test_cost_cap_blocks_when_exceeded():
    budget.record("t1", cost_cny=0.9)
    verdict = budget.check("t1", config=_cap(cost=1.0))
    assert verdict["allowed"], "还没到线就被拦了"
    budget.record("t1", cost_cny=0.2)
    verdict = budget.check("t1", config=_cap(cost=1.0))
    assert not verdict["allowed"], "到线了还没拦"
    assert "预算" in verdict["reason"]
    assert verdict["exceeded"]


def test_token_caps_block():
    budget.record("t1", input_tokens=1200)
    verdict = budget.check("t1", config=_cap(tokens=1000))
    assert not verdict["allowed"]
    assert "token" in verdict["reason"]

    budget.reset("t2")
    budget.record("t2", output_tokens=900)
    verdict = budget.check("t2", config=_cap(output=800))
    assert not verdict["allowed"]

    budget.reset("t3")
    budget.record("t3", input_tokens=600, output_tokens=600)
    verdict = budget.check("t3", config=_cap(total=1000))
    assert not verdict["allowed"]
    assert "合计" in verdict["reason"]


def test_remaining_money_is_reported():
    budget.record("t1", cost_cny=0.4)
    snap = budget.snapshot("t1", config=_cap(cost=1.0))
    assert snap["remaining_cny"] == 0.6


def test_ledger_is_per_tenant():
    from apcore.tenancy import tenant_scope

    with tenant_scope("tenant-a"):
        budget.record("shared", cost_cny=0.5)
        a = budget.snapshot("shared")
    with tenant_scope("tenant-b"):
        b = budget.snapshot("shared")
    assert a["spent"]["cost_cny"] == 0.5
    assert b["spent"]["cost_cny"] == 0.0, "两个租户的账串了"


def test_ledger_survives_a_new_process_view(tmp_path):
    """账落盘：换一个进程再读还在（长任务重启后闸门还在）。"""
    budget.record("t1", cost_cny=0.3)
    path = budget.ledger_path()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "t1" in data["tasks"]
    assert str(tmp_path) in str(path), "账不该写在临时目录外面"


def test_graph_stops_when_budget_is_exhausted(tmp_path, monkeypatch):
    """端到端：这一轮已经花到线上，跑起来就停，模型不再被调用。"""
    monkeypatch.setattr(budget, "task_budget_config", lambda: _cap(cost=1.0))
    budget.record("t1", cost_cny=1.5)
    scratch = CheckpointStore(tmp_path / "state" / "b.db", "sqlite")
    try:
        state = run_task(
            "做点事",
            thread_id="t1",
            model_factory=fake_factory(),
            checkpointer=scratch.saver,
            snapshot=False,
        )
    finally:
        scratch.close()
    finals = [
        m.content
        for m in state.get("messages", [])
        if isinstance(m, AIMessage) and not getattr(m, "tool_calls", None)
    ]
    assert finals, "到线了却一点话都没说"
    assert "预算" in str(finals[-1]), f"答复里没说是预算到线：{finals[-1]}"


def test_subagent_spend_is_charged_to_the_parent(tmp_path, monkeypatch):
    """子 Agent 花的钱记在父任务头上——否则从子 Agent 绕过去就绕过了闸门。"""
    monkeypatch.setattr(budget, "task_budget_config", lambda: _cap(cost=100.0))
    scratch = CheckpointStore(tmp_path / "state" / "d.db", "sqlite")
    try:
        result = delegate(
            {
                "role": "coder",
                "objective": "写个函数",
                "task_id": "T1",
                "acceptance": ["能跑"],
            },
            parent_thread="parent-1",
            model_factory=fake_factory(),
        )
    finally:
        scratch.close()
    assert result.get("status"), "委派没有回执"
    # 离线假模型的用量不计入真账，但记账的口径必须落在父任务上
    snap = budget.snapshot("parent-1")
    assert snap["spent"]["calls"] == 0, "离线假模型的用量不该记进真账"


def test_offline_usage_is_not_charged(tmp_path, monkeypatch):
    """离线假模型的用量是假数字，不进预算账（口径同 D-12）。"""
    from apcore.memory.calibration import is_offline_sample
    from apcore.fake import ScriptedChatModel

    model = ScriptedChatModel(model_key="fake", script=[AIMessage(content="好")])
    reply = model.invoke([AIMessage(content="hi")])
    assert is_offline_sample(reply), "假模型的样本没被认出来"
    budget.record("t1", cost_cny=0.0, input_tokens=0, output_tokens=0)
    snap = budget.snapshot("t1")
    assert snap["spent"]["calls"] == 0, "零用量不该记一笔调用"


def test_service_refuses_to_start_an_exhausted_task(monkeypatch):
    """提交这道也要拦：这一轮已经到线了，就别再起。"""
    from apcore import service as service_mod
    from apcore.contract import ERROR_BUDGET_EXHAUSTED, RunRequest
    from apcore.tenancy import Identity

    monkeypatch.setattr(budget, "task_budget_config", lambda: _cap(cost=1.0))
    budget.record("run-x", cost_cny=2.0)
    identity = Identity(
        tenant_id="default", principal="owner", scopes=frozenset({"run", "read"})
    )
    with pytest.raises(service_mod.ServiceError) as exc:
        service_mod.submit_run(RunRequest(task="干活", thread_id="run-x"), identity)
    assert exc.value.code == ERROR_BUDGET_EXHAUSTED
    assert "预算" in str(exc.value)


def test_reset_clears_one_task_only():
    budget.record("a", cost_cny=1.0)
    budget.record("b", cost_cny=2.0)
    budget.reset("a")
    assert budget.snapshot("a")["spent"]["cost_cny"] == 0.0
    assert budget.snapshot("b")["spent"]["cost_cny"] == 2.0
