from datetime import datetime, timedelta, timezone

import pytest

from apcore import preauth
from apcore.capabilities import default_registry
from apcore.execution.tools import ExecutionBlocked
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.orchestrator import execute_plan
from apcore.tasks.planning import Condition, LiteralInput, PlanProposal, StepSpec
from apcore.tasks.store import Conflict, TaskStore
from apcore.verification.artifacts import TextContains
from apcore.verification.delivery import DeliverySpec, create_delivery


def setup_plan(tmp_path, monkeypatch, *, condition=None, two_steps=True):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    workspace = tmp_path / "project"
    workspace.mkdir()
    store = TaskStore()
    task = store.create_task("交付", RevisionSpec(request_text="创建报告并读取", objective="交付报告",
                            criteria=("报告含结论",)))
    writer = StepSpec(id="write", objective="写报告", capability="write_file", acceptance_ids=("criterion-1",),
        inputs={"path": LiteralInput(value="report.txt"), "content": LiteralInput(value="结论：可行")},
        condition=condition)
    reader = StepSpec(id="read", objective="读取实际文件", capability="read_file", depends_on=("write",),
        acceptance_ids=("criterion-1",), inputs={"path": LiteralInput(value="report.txt")})
    plan = store.create_plan(task.task_id, task.current_revision_id,
        PlanProposal(rationale="先写再读", steps=(writer, reader) if two_steps else (writer,)), default_registry().keys())
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    return store, task, run, workspace


def grant(*scopes, calls=10):
    return preauth.register(scope=list(scopes), expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
                            source="测试批准临时项目操作", max_calls=calls)


def test_actual_serial_plan_is_delivered_with_independent_check(tmp_path, monkeypatch):
    store, task, run, workspace = setup_plan(tmp_path, monkeypatch)
    approval = grant("tool.write_file.*", "tool.read_file.*")
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=approval.id)
    assert result.status == RunStatus.ENDED
    assert result.plan_id == run.plan_id
    assert (workspace / "report.txt").read_text(encoding="utf-8") == "结论：可行"
    events = store.events(task.task_id)
    assert [e.kind for e in events if e.kind.startswith("action.")] == [
        "action.intent", "action.dispatched", "action.succeeded",
        "action.intent", "action.dispatched", "action.succeeded"]
    delivery = create_delivery(store, run.run_id, workspace, (
        DeliverySpec(path="report.txt", criteria=(TextContains(id="criterion-1", text="结论：可行"),)),))
    assert delivery.checks[0].verdict == "passed"
    with pytest.raises(Conflict):
        execute_plan(store, run.run_id, owner="worker", lease_seconds=60, workspace=workspace, preauth_id=approval.id)


def test_missing_authority_blocks_actual_write(tmp_path, monkeypatch):
    store, _, run, workspace = setup_plan(tmp_path, monkeypatch)
    approval = grant("tool.read_file.*")
    with pytest.raises(ExecutionBlocked):
        execute_plan(store, run.run_id, owner="worker", lease_seconds=60, workspace=workspace, preauth_id=approval.id)
    assert not (workspace / "report.txt").exists()
    assert store.get_run(run.run_id).status == RunStatus.WAITING_DECISION


def test_unknown_condition_is_not_invented_or_silently_completed(tmp_path, monkeypatch):
    store, _, run, workspace = setup_plan(tmp_path, monkeypatch, condition=Condition(fact="approval", equals=True))
    approval = grant("tool.write_file.*", "tool.read_file.*")
    with pytest.raises(ExecutionBlocked):
        execute_plan(store, run.run_id, owner="worker", lease_seconds=60, workspace=workspace, preauth_id=approval.id)
    assert not (workspace / "report.txt").exists()
    assert store.get_run(run.run_id).status == RunStatus.RECOVERING


def test_context_workspace_is_restored_and_nested(tmp_path):
    from apcore.runtime_ctx import current_execution_workspace, execution_workspace
    assert current_execution_workspace() == ""
    with execution_workspace(tmp_path):
        assert current_execution_workspace() == str(tmp_path)
        with execution_workspace(tmp_path / "other"):
            assert current_execution_workspace().endswith("other")
        assert current_execution_workspace() == str(tmp_path)
    assert current_execution_workspace() == ""


def test_stop_after_first_receipt_prevents_next_dispatch(tmp_path, monkeypatch):
    from apcore.tasks import orchestrator
    store, task, run, workspace = setup_plan(tmp_path, monkeypatch)
    approval = grant("tool.write_file.*", "tool.read_file.*")
    actual = orchestrator.execute_action

    def stop_after_receipt(*args, **kwargs):
        action = actual(*args, **kwargs)
        store.stop_run(run.run_id)
        return action

    monkeypatch.setattr(orchestrator, "execute_action", stop_after_receipt)
    with pytest.raises(Conflict):
        execute_plan(store, run.run_id, owner="worker", lease_seconds=60, workspace=workspace, preauth_id=approval.id)
    assert store.get_run(run.run_id).status == RunStatus.STOPPED
    assert len([e for e in store.events(task.task_id) if e.kind == "action.dispatched"]) == 1


@pytest.mark.parametrize("equals,expected_dispatches", [(True, 2), (False, 1)])
def test_condition_consumes_actual_prior_success(tmp_path, monkeypatch, equals, expected_dispatches):
    store, task, old_run, workspace = setup_plan(tmp_path, monkeypatch)
    store.stop_run(old_run.run_id)
    old_plan = store.get_plan(old_run.plan_id)
    steps = (old_plan.steps[0], old_plan.steps[1].model_copy(update={
        "condition": Condition(fact="write.succeeded", equals=equals)}))
    plan = store.create_plan(task.task_id, task.current_revision_id,
        PlanProposal(rationale="按真实完成事实选择", steps=steps), default_registry().keys())
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    approval = grant("tool.write_file.*", "tool.read_file.*")
    assert execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
        workspace=workspace, preauth_id=approval.id).status == RunStatus.ENDED
    assert len([e for e in store.events(task.task_id) if e.kind == "action.dispatched"]) == expected_dispatches
