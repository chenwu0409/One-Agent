"""E2 段 6（重测前查出的产品缺陷）：工具失败不再把整次运行判死。

E2 复用侧两次真跑，两次都被产品自己的判死逻辑挡下来：

* 第一次，执行期模型调 ``summarize_sales_csv`` 把 ``policy.currency_column``
  传成了 ``false``（正确写法是字符串或 ``null``）——**入参不合**；
* 第二次，模型把 ``currency_column`` 传成字符串 ``":null"``（**类型合法**，
  但 CSV 里根本没有这一列）——工具**本体**报错。

两次都是「一次笔误毁掉整次交付」。这一组回归盯住四件事：

1. **入参不合法＝这次调用没执行**：不派发这个工具、不留动作记录、
   不把整次运行判死；把不合的原因给模型，让它改参数重调
   （措辞用产品自己那一句「工具执行失败：…」）；
2. **只读工具本体报错＝已知失败**：确定什么都没发生，动作记成 ``failed``
   （不是「效果未知」），原因回给模型，让它改参数重调；
3. **改得过来**：模型改完参数，产品照常派发、照常出产物；
4. **改不过来就停**：反复改不对（超过上限）把这次运行停下，
   别拿额度硬扛一次改不过来的调用。
"""
from datetime import datetime, timedelta, timezone
import hashlib

import pytest
from langchain_core.messages import AIMessage

from apcore import preauth
from apcore.checkpoint.store import get_store
from apcore.execution.langchain_agent import run_langchain, AgentCallBlocked
from apcore.execution.tools import execute_action
from apcore.fake import ScriptedChatModel
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import TaskStore

POLICY = {"order_column": "id", "amount_column": "amount", "currency": "CNY",
          "currency_column": None, "duplicate_rule": "same_order_same_amount",
          "invalid_policy": "exclude_and_report", "allow_negative": False}


def approval(scopes, max_calls=20):
    return preauth.register(scope=scopes, max_calls=max_calls,
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
        source="offline temporary project explicitly approved")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path/"home"))
    workspace = tmp_path/"project"
    workspace.mkdir()
    (workspace/"sales.csv").write_bytes(b"id,amount\nA,10.00\nB,20.50\n")
    store = TaskStore()
    task = store.create_task("报告", RevisionSpec(request_text="复核明细并写report.md",
        objective="正确交付", constraints=("不得隐瞒不确定性",), criteria=("文件包含correct",)))
    return store, task, workspace


def digest(workspace):
    return hashlib.sha256((workspace/"sales.csv").read_bytes()).hexdigest()


def summarize_args(workspace, currency_column):
    return {"path": "sales.csv", "expected_digest": digest(workspace),
            "policy": {**POLICY, "currency_column": currency_column}}


def tool_call(call_id, name, args):
    return AIMessage(content="call", tool_calls=[{"name": name, "id": call_id, "args": args}])


def run_with(setup, model, scopes):
    store, task, workspace = setup
    grant = approval(scopes)
    run = store.create_run(task.task_id, task.current_revision_id, "langchain-v1")
    result = run_langchain(store, run.run_id, owner="test", lease_seconds=60,
        workspace=workspace, preauth_id=grant.id, model_key="m27",
        model_factory=lambda key, tools: model)
    return store, run, result


def error_messages(setup, run):
    """这次运行里给模型看过的失败提示（按顺序）。"""
    checkpoint = get_store().saver.get_tuple({"configurable": {"thread_id": run.checkpoint_key}})
    values = checkpoint.checkpoint.get("channel_values", {}).get("messages", [])
    return [item for item in values
            if getattr(item, "status", "") == "error" and getattr(item, "content", "")]


def test_invalid_arguments_are_reported_to_the_model_and_the_run_continues(setup):
    store, task, workspace = setup
    model = ScriptedChatModel(script=[
        tool_call("call-bad", "summarize_sales_csv", summarize_args(workspace, False)),
        tool_call("call-good", "summarize_sales_csv", summarize_args(workspace, None)),
        tool_call("call-write", "write_file", {"path": "report.md", "content": "correct"}),
        AIMessage(content="done"),
    ])
    store, run, result = run_with(setup, model,
        ["model.m27", "tool.summarize_sales_csv.*", "tool.write_file.*"])

    assert result.status == RunStatus.ENDED
    assert (workspace/"report.md").read_text(encoding="utf-8") == "correct"
    # 没派发的那一次不留动作记录；派发过的两次都成功，**没有「未知效果」**。
    actions = store.run_actions(run.run_id)
    assert [item.tool for item in actions] == ["summarize_sales_csv", "write_file"]
    assert [item.state for item in actions] == ["succeeded", "succeeded"]
    # 模型看到的那句失败提示：产品自己那一句，里面点名是哪个字段不合。
    errors = error_messages(setup, run)
    assert len(errors) == 1
    assert errors[0].content.startswith("工具执行失败：ValidationError")
    assert "currency_column" in errors[0].content


def test_repeated_invalid_arguments_stop_the_run_instead_of_burning_budget(setup):
    store, task, workspace = setup
    model = ScriptedChatModel(script=[
        tool_call("call-bad-1", "summarize_sales_csv", summarize_args(workspace, False)),
        tool_call("call-bad-2", "summarize_sales_csv", summarize_args(workspace, False)),
        tool_call("call-bad-3", "summarize_sales_csv", summarize_args(workspace, False)),
        tool_call("call-bad-4", "summarize_sales_csv", summarize_args(workspace, False)),
    ])
    with pytest.raises(AgentCallBlocked):
        store, run, result = run_with(setup, model,
            ["model.m27", "tool.summarize_sales_csv.*", "tool.write_file.*"])
    current = store.get_run(store.list_runs(task.task_id).items[0].run_id)
    assert current.status == RunStatus.RECOVERING
    assert current.problem.code == "tool_arguments_invalid_repeatedly"
    # 一次都没派发：没有动作记录，也就没有「未知效果」要人核对。
    assert not store.run_actions(current.run_id)
    assert len(error_messages(setup, current)) == 3


def test_valid_arguments_are_dispatched_exactly_as_before(setup):
    store, task, workspace = setup
    model = ScriptedChatModel(script=[
        tool_call("call-good", "summarize_sales_csv", summarize_args(workspace, None)),
        AIMessage(content="done"),
    ])
    store, run, result = run_with(setup, model, ["model.m27", "tool.summarize_sales_csv.*"])
    assert result.status == RunStatus.ENDED
    actions = store.run_actions(run.run_id)
    assert len(actions) == 1 and actions[0].state == "succeeded"
    assert not error_messages(setup, run)


def test_tool_body_failure_is_a_known_failure_and_the_model_can_correct_it(setup):
    """只读工具本体报错＝「已知失败」：没有副作用，原因回给模型，模型改得回来。"""
    store, task, workspace = setup
    model = ScriptedChatModel(script=[
        # 类型合法，但 CSV 里没有 currency 这一列 → 工具本体报错
        tool_call("call-bad", "summarize_sales_csv", summarize_args(workspace, "currency")),
        tool_call("call-good", "summarize_sales_csv", summarize_args(workspace, None)),
        tool_call("call-write", "write_file", {"path": "report.md", "content": "correct"}),
        AIMessage(content="done"),
    ])
    store, run, result = run_with(setup, model,
        ["model.m27", "tool.summarize_sales_csv.*", "tool.write_file.*"])

    assert result.status == RunStatus.ENDED
    assert (workspace/"report.md").read_text(encoding="utf-8") == "correct"
    actions = store.run_actions(run.run_id)
    # 失败的那一次记成「已知失败」，**不是**「效果未知」——没有副作用要人核对。
    assert [item.state for item in actions] == ["failed", "succeeded", "succeeded"]
    errors = error_messages(setup, run)
    assert len(errors) == 1
    assert errors[0].content.startswith("工具执行失败：ValueError")
    # 失败原因要可操作：模型得知道差的是哪一列。
    assert "currency" in errors[0].content


def test_repeated_tool_failures_stop_the_run_instead_of_burning_budget(setup):
    store, task, workspace = setup
    model = ScriptedChatModel(script=[
        tool_call("call-bad-1", "summarize_sales_csv", summarize_args(workspace, "currency")),
        tool_call("call-bad-2", "summarize_sales_csv", summarize_args(workspace, "currency")),
        tool_call("call-bad-3", "summarize_sales_csv", summarize_args(workspace, "currency")),
        tool_call("call-bad-4", "summarize_sales_csv", summarize_args(workspace, "currency")),
    ])
    with pytest.raises(AgentCallBlocked):
        store, run, result = run_with(setup, model,
            ["model.m27", "tool.summarize_sales_csv.*", "tool.write_file.*"])
    current = store.get_run(store.list_runs(task.task_id).items[0].run_id)
    assert current.status == RunStatus.RECOVERING
    assert current.problem.code == "tool_failed_repeatedly"
    assert len(error_messages(setup, current)) == 3


def test_write_capable_tool_failure_still_requires_reconciliation(setup):
    """写类工具出错：效果可能已经发生，仍旧走「效果未知 → 恢复核对」。"""
    store, task, workspace = setup
    (workspace/"report.md").mkdir()  # 往一个目录上写 → 写不进去
    model = ScriptedChatModel(script=[
        tool_call("call-write", "write_file", {"path": "report.md", "content": "correct"}),
        AIMessage(content="done"),
    ])
    with pytest.raises(AgentCallBlocked):
        store, run, result = run_with(setup, model, ["model.m27", "tool.write_file.*"])
    current = store.get_run(store.list_runs(task.task_id).items[0].run_id)
    assert current.status == RunStatus.RECOVERING
    assert current.problem.code == "tool_result_requires_reconciliation"
    actions = store.run_actions(current.run_id)
    assert [item.state for item in actions] == ["unknown"]


def test_default_path_keeps_unknown_effect_for_read_failures(setup):
    """默认路径一个字没改：不传「只读工具」这份额外口径，读工具报错仍是未知效果。"""
    store, task, workspace = setup
    grant = approval(["tool.read_file.*"])
    run = store.create_run(task.task_id, task.current_revision_id, "langchain-v1")
    lease = store.claim_run(run.run_id, "test", 60)

    class Broken:
        def invoke(self, args):
            raise ValueError("boom")

    action = execute_action(store, lease, "tool:probe", "read_file", {"path": "sales.csv"},
                            tools={"read_file": Broken()}, preauth_id=grant.id)
    assert action.state == "unknown"
