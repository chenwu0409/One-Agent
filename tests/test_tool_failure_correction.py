"""默认那条路径（plan-v1）与老图路径（legacy-v1）：工具失败不再把整次运行判死。

E2 复用侧两次真跑，两次都被产品自己的判死逻辑挡下来：模型把
``policy.currency_column`` 传成了 CSV 里根本没有的列名。官方候选执行器
先修好了（见 ``test_e2_tool_argument_feedback.py``），默认这条路径原来
一个字没改——同一处笔误照样毁掉整次交付。

这一组回归盯住六件事：

1. **只读能力失败＝已知失败**：确定什么都没发生，动作记成 ``failed``
   （不是「效果未知」），**不把整次运行判死**；
2. **失败原因回给模型**：模型看得见差的是哪一列，它改参数重调；
3. **改得回来**：模型改完参数，产品照常派发、照常出产物；
4. **锁死的值模型改不动**：上一步产出的值是产品给的事实，改了也不认；
5. **改不过来就停**：反复改不对（超过上限）把这次运行停下，问题码是
   ``tool_failed``——**不是**「效果未知要人核对」；
6. **写类工具一个口径都不放松**：效果可能已经发生的，仍旧走
   「效果未知 → 恢复核对」。
"""
from datetime import datetime, timedelta, timezone
import hashlib

import pytest
from langchain_core.messages import AIMessage

from apcore import preauth
from apcore.capabilities import default_registry
from apcore.execution.legacy import run_legacy
from apcore.fake import ScriptedChatModel
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.orchestrator import execute_plan
from apcore.tasks.planning import LiteralInput, PlanProposal, StepOutputInput, StepSpec
from apcore.tasks.store import TaskStore

POLICY = {"order_column": "id", "amount_column": "amount", "currency": "CNY",
          "currency_column": None, "duplicate_rule": "same_order_same_amount",
          "invalid_policy": "exclude_and_report", "allow_negative": False}


def _approval(scopes, max_calls=20):
    return preauth.register(scope=scopes, max_calls=max_calls,
        expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        source="默认路径缺陷修复定向回归：临时项目明确批准")


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _setup(tmp_path, monkeypatch):
    """一间只有一份销售明细的工作目录（没有 currency 列）。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "sales.csv").write_text("id,amount\nA,10.00\nB,20.50\n", encoding="utf-8")
    store = TaskStore()
    return store, workspace


def _plan_step(step_id="summary", *, workspace, currency_column="currency", expected=None,
               depends_on=()):
    inputs = {"path": LiteralInput(value="sales.csv"),
              "policy": LiteralInput(value={**POLICY, "currency_column": currency_column})}
    if expected is None:
        inputs["expected_digest"] = LiteralInput(value=_digest(workspace / "sales.csv"))
    else:
        inputs["expected_digest"] = expected
    return StepSpec(id=step_id, objective="按口径汇总销售明细",
                    capability="summarize_sales_csv", acceptance_ids=("criterion-1",),
                    inputs=inputs, depends_on=depends_on)


def _plan(store, task, steps):
    return store.create_plan(task.task_id, task.current_revision_id,
        PlanProposal(rationale="先汇总明细", steps=steps), default_registry().keys())


def _task(store):
    return store.create_task("交付", RevisionSpec(request_text="复核明细",
        objective="正确交付", criteria=("总额正确",)))


def _fake_correction(monkeypatch, handler):
    """把「问模型改参数」这一步换成脚本（不花钱、不联网）。"""
    import apcore.tasks.plan_correction as plan_correction

    calls = []

    def fake(**kwargs):
        calls.append(kwargs)
        return handler(kwargs, len(calls))

    monkeypatch.setattr(plan_correction, "correct_arguments", fake)
    return calls


# ---------------------------------------------------------------- plan-v1


def test_a_read_capability_failure_is_corrected_by_the_model_and_the_run_ends(
        tmp_path, monkeypatch):
    """只读能力失败＝已知失败：原因给模型，模型改参数重调，这次运行照样交付。"""
    store, workspace = _setup(tmp_path, monkeypatch)
    task = _task(store)
    plan = _plan(store, task, (_plan_step(workspace=workspace),))
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    calls = _fake_correction(monkeypatch,
        lambda kwargs, n: {"policy": {**POLICY, "currency_column": None}})
    grant = _approval(["tool.summarize_sales_csv.*"])

    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=grant.id, model_key="m27")

    assert result.status == RunStatus.ENDED
    assert len(calls) == 1
    # 失败原因要**可操作**：模型得知道差的是哪一列、实际有哪些列。
    assert "currency" in calls[0]["reason"]
    assert calls[0]["error_type"] == "ValueError"
    actions = store.run_actions(run.run_id)
    # 第一次失败记成「已知失败」，纠正之后成功——**没有「效果未知」**。
    assert [item.state for item in actions] == ["failed", "succeeded"]


def test_the_corrected_call_uses_a_new_operation_key_and_the_old_failure_is_kept(
        tmp_path, monkeypatch):
    store, workspace = _setup(tmp_path, monkeypatch)
    task = _task(store)
    plan = _plan(store, task, (_plan_step(workspace=workspace),))
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    _fake_correction(monkeypatch,
        lambda kwargs, n: {"policy": {**POLICY, "currency_column": None}})
    grant = _approval(["tool.summarize_sales_csv.*"])

    execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                 workspace=workspace, preauth_id=grant.id, model_key="m27")

    actions = store.run_actions(run.run_id)
    assert len({item.operation_key for item in actions}) == 2
    # 纠正现场落库：恢复时接着改，不从头再来。
    correction = store.step_correction(run.run_id, "summary")
    assert correction is not None
    assert correction.corrections == 1
    assert correction.args["policy"]["currency_column"] is None


def test_a_locked_step_output_value_is_not_changeable_by_the_model(tmp_path, monkeypatch):
    """上一步产出的值是产品锁死的事实：模型改了也不认。"""
    store, workspace = _setup(tmp_path, monkeypatch)
    digest = _digest(workspace / "sales.csv")
    task = _task(store)
    first = _plan_step("read", workspace=workspace, currency_column=None)
    first.inputs["expected_digest"] = LiteralInput(value=digest)
    second = _plan_step("summary", workspace=workspace, currency_column="currency",
                        expected=StepOutputInput(step_id="read", pointer=("digest",)),
                        depends_on=("read",))
    plan = _plan(store, task, (first, second))
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    # 模型想改「锁死」的那一项（摘要），也顺手改掉出错的那一项。
    _fake_correction(monkeypatch, lambda kwargs, n: {
        "expected_digest": "1" * 64,
        "policy": {**POLICY, "currency_column": None}})
    grant = _approval(["tool.summarize_sales_csv.*"])

    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=grant.id, model_key="m27")

    # 摘要没被改（改了就该报「版本变了」），改掉的只是出错的那一项。
    assert result.status == RunStatus.ENDED
    correction = store.step_correction(run.run_id, "summary")
    assert correction.args["expected_digest"] == digest


def test_repeated_failures_stop_the_run_instead_of_burning_budget(tmp_path, monkeypatch):
    """改不过来就停：问题码是 ``tool_failed``，不是「效果未知要人核对」。"""
    store, workspace = _setup(tmp_path, monkeypatch)
    task = _task(store)
    plan = _plan(store, task, (_plan_step(workspace=workspace),))
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    calls = _fake_correction(monkeypatch, lambda kwargs, n: {
        "policy": {**POLICY, "currency_column": "currency"}})
    grant = _approval(["tool.summarize_sales_csv.*"])

    with pytest.raises(Exception):
        execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                     workspace=workspace, preauth_id=grant.id, model_key="m27")

    current = store.get_run(run.run_id)
    assert current.status == RunStatus.RECOVERING
    assert current.problem.code == "tool_failed"
    # 三回改参数的机会用完：四次失败、三次纠正。
    assert len(calls) == 3
    assert len(store.run_actions(run.run_id)) == 4


def test_a_write_capability_failure_still_requires_reconciliation(tmp_path, monkeypatch):
    """写类能力出错：效果可能已经发生，仍旧走「效果未知 → 要人核对」。"""
    store, workspace = _setup(tmp_path, monkeypatch)
    (workspace / "report.md").mkdir()  # 往一个目录上写 → 写不进去
    task = _task(store)
    step = StepSpec(id="write", objective="写出报告", capability="write_file",
                    acceptance_ids=("criterion-1",),
                    inputs={"path": LiteralInput(value="report.md"),
                            "content": LiteralInput(value="正确")})
    plan = _plan(store, task, (step,))
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    grant = _approval(["tool.write_file.*"])

    with pytest.raises(Exception):
        execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                     workspace=workspace, preauth_id=grant.id, model_key="m27")

    current = store.get_run(run.run_id)
    assert current.problem.code == "action_reconciliation_required"
    assert [item.state for item in store.run_actions(run.run_id)] == ["unknown"]


def test_a_resume_after_a_known_failure_does_not_ask_for_reconciliation(
        tmp_path, monkeypatch):
    """恢复时不再撞上「要人核对」：接着按纠正上限往下走。"""
    store, workspace = _setup(tmp_path, monkeypatch)
    task = _task(store)
    plan = _plan(store, task, (_plan_step(workspace=workspace),))
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    _fake_correction(monkeypatch, lambda kwargs, n: {
        "policy": {**POLICY, "currency_column": "currency"}})
    grant = _approval(["tool.summarize_sales_csv.*"])
    with pytest.raises(Exception):
        execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                     workspace=workspace, preauth_id=grant.id, model_key="m27")

    current = store.get_run(run.run_id)
    ticket, lease = store.claim_recovery(run.run_id, current.version, "resume-1",
                                          grant.id, "worker", 60)
    from apcore.tasks.orchestrator import continue_plan

    with pytest.raises(Exception) as error:
        continue_plan(store, lease, lease_seconds=60, preauth_id=ticket.preauth_id)
    # 不是「要人核对」，是纠正机会用完了。
    assert getattr(error.value, "code", None) == "tool_failed"


# ------------------------------------------------------------- legacy-v1


def test_a_read_tool_failure_is_reported_to_the_model_and_it_can_retry(
        tmp_path, monkeypatch):
    """老图路径（执行期有模型在环）：只读工具本体报错回给模型，模型改参数重调。

    用的就是 E2 真跑里那一次笔误：``currency_column`` 传了 CSV 里没有的列。
    """
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "sales.csv").write_text("id,amount\nA,10.00\nB,20.50\n", encoding="utf-8")
    digest = _digest(workspace / "sales.csv")
    store = TaskStore()
    task = store.create_task("汇总明细", RevisionSpec(request_text="汇总 sales.csv",
        objective="交付", criteria=("总额正确",)))
    run = store.create_run(task.task_id, task.current_revision_id, "legacy-v1")
    grant = _approval(["model.m27", "tool.summarize_sales_csv.*"])
    model = ScriptedChatModel(script=[
        AIMessage(content="汇总明细", tool_calls=[{"name": "summarize_sales_csv",
            "args": {"path": "sales.csv", "expected_digest": digest,
                     "policy": {**POLICY, "currency_column": "currency"}}, "id": "sum-bad"}]),
        AIMessage(content="换个口径再汇总", tool_calls=[{"name": "summarize_sales_csv",
            "args": {"path": "sales.csv", "expected_digest": digest,
                     "policy": {**POLICY, "currency_column": None}}, "id": "sum-good"}]),
        AIMessage(content="已汇总"),
    ])

    result = run_legacy(store, run.run_id, owner="worker", lease_seconds=60,
                        workspace=workspace, preauth_id=grant.id, model_key="m27",
                        model_factory=lambda key, tools: model)

    assert result.status == RunStatus.ENDED
    actions = store.run_actions(run.run_id)
    # 第一次失败记成「已知失败」，第二次成功——没有「未知效果」要人核对。
    assert [item.state for item in actions] == ["failed", "succeeded"]


def test_invalid_arguments_are_not_dispatched_in_the_legacy_path(tmp_path, monkeypatch):
    """入参不合＝这次调用没执行：不留动作记录，也不把整次运行判死。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "notes.md").write_text("正确内容", encoding="utf-8")
    store = TaskStore()
    task = store.create_task("读文件", RevisionSpec(request_text="读出notes.md",
        objective="交付", criteria=("文件内容正确",)))
    run = store.create_run(task.task_id, task.current_revision_id, "legacy-v1")
    grant = _approval(["model.m27", "tool.read_file.*"])
    model = ScriptedChatModel(script=[
        AIMessage(content="读文件", tool_calls=[{"name": "read_file",
            "args": {"path": 7}, "id": "read-bad"}]),
        AIMessage(content="读文件", tool_calls=[{"name": "read_file",
            "args": {"path": "notes.md"}, "id": "read-good"}]),
        AIMessage(content="已读出"),
    ])

    result = run_legacy(store, run.run_id, owner="worker", lease_seconds=60,
                        workspace=workspace, preauth_id=grant.id, model_key="m27",
                        model_factory=lambda key, tools: model)

    assert result.status == RunStatus.ENDED
    actions = store.run_actions(run.run_id)
    # 没派发的那一次不留动作记录。
    assert [item.tool for item in actions] == ["read_file"]
    assert actions[0].state == "succeeded"
