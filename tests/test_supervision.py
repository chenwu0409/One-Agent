from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import subprocess
import sys

import pytest
from starlette.testclient import TestClient

from apcore import budget, contract, preauth, projects
from apcore.api import app
from apcore.execution.tools import execute_action
from apcore.sdk.client import ApcoreClient, LocalClient
from apcore.tasks.api_models import CreateTaskRequest, CreatePlanRequest, CreateRunRequest, SuperviseRunRequest
from apcore.tasks.models import ExecutionConfig, RevisionSpec, RunProblem, RunStatus
from apcore.tasks.planning import LiteralInput,PlanProposal,StepSpec,StepSelection
from apcore.tasks.store import TaskStore
from apcore.tasks.supervision import SupervisionPolicy, latest_observation, supervise_once
from apcore.tenancy import Identity, TenantError, tenant_scope


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AP_MAEF_OFFLINE", "1")
    root = tmp_path / "project"
    root.mkdir()
    with tenant_scope("default"):
        project = projects.create_project(name="supervision", root=str(root))
        grant = preauth.register(scope=["tool.read_file.*", "tool.write_file.*"],
            expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(), source="隔离自主监督演练", max_calls=20)
    client = LocalClient()
    task = client.create_task(CreateTaskRequest(client_request_id="task", title="监督",
        project_id=project.id, spec=RevisionSpec(request_text="写出报告并读取", objective="报告", criteria=("有实际内容",))))
    plan = client.create_task_plan(task.task_id, CreatePlanRequest(client_request_id="plan", expected_revision_id=task.current_revision_id,
        proposal=PlanProposal(rationale="串行本地文件", steps=(
            StepSpec(id="write", objective="写报告", capability="write_file", acceptance_ids=("criterion-1",),
                inputs={"path":LiteralInput(value="report.txt"), "content":LiteralInput(value="实际内容")},selection=StepSelection(chosen_because="产出就是这份文件，写文件最直接")),
            StepSpec(id="read", objective="读取", capability="read_file", depends_on=("write",), acceptance_ids=("criterion-1",),
                inputs={"path":LiteralInput(value="report.txt")},selection=StepSelection(chosen_because="材料是一份文件，读文件最直接")),))))
    run = client.queue_task_run(task.task_id, CreateRunRequest(client_request_id="run", revision_id=task.current_revision_id, plan_id=plan.plan_id))
    store = TaskStore()
    store.configure_run(run.run_id, ExecutionConfig(model_key="none", preauth_id=grant.id,
        workspace=str(root.resolve()), dry=False, tool_names=("read_file", "write_file")))
    return store, client, task, run, root, grant


def test_public_supervision_starts_only_configured_work_and_replays_without_effects(case):
    store, client, _, run, root, _ = case
    body = SuperviseRunRequest(client_request_id="tick")
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        observation = remote.supervise_task_run(run.run_id, body)
        assert observation.decision == "start"
        assert remote.supervise_task_run(run.run_id, body) == observation
        assert remote.get_task_run_supervision(run.run_id) == observation
    assert client.get_task_run(run.run_id).status == RunStatus.ENDED
    assert (root / "report.txt").read_text(encoding="utf-8") == "实际内容"
    assert len(store.run_actions(run.run_id)) == 2
    next_tick = client.supervise_task_run(run.run_id, SuperviseRunRequest(client_request_id="verify"))
    assert next_tick.decision == "verify" and next_tick.automatic_attempts == 1


def test_worker_process_automatically_resumes_a_crashed_public_run_once(case):
    store, client, _, run, root, grant = case
    script = '''
import os,sys
from apcore.sdk.client import LocalClient
from apcore.tasks.api_models import ExecuteRunRequest
from apcore.tasks import orchestrator
def interrupted(store,lease,attempt_id,status,**kwargs):
    if status=="succeeded":
        store.heartbeat(lease,0.001)
        os._exit(71)
    raise RuntimeError("unexpected test path")
orchestrator.finish_step=interrupted
LocalClient().execute_task_run(sys.argv[1],ExecuteRunRequest(preauth_id=sys.argv[2]))
'''
    crashed = subprocess.run([sys.executable,"-c",script,run.run_id,grant.id], env=os.environ.copy(), capture_output=True, timeout=45)
    assert crashed.returncode == 71, crashed.stderr.decode(errors="replace")
    first = store.run_actions(run.run_id)[0]
    assert first.state == "succeeded" and len(store.run_actions(run.run_id)) == 1
    worker = subprocess.run([sys.executable,"-m","apcore.tasks.worker","--once"], env=os.environ.copy(), capture_output=True, timeout=45)
    assert worker.returncode == 0, worker.stderr.decode(errors="replace")
    assert client.get_task_run(run.run_id).status == RunStatus.ENDED
    assert store.run_actions(run.run_id)[0].action_id == first.action_id
    assert len(store.run_actions(run.run_id)) == 2
    assert client.get_task_run_steps(run.run_id)[0].reused
    assert latest_observation(store,run.run_id).decision == "resume"
    with tenant_scope("default"):
        assert preauth.get(grant.id).calls_used == 2


def test_no_progress_limit_survives_restarts_and_policy_expansion(case, monkeypatch):
    from apcore.tasks import orchestrator
    store, _, _, run, root, _ = case
    calls = []

    def unavailable(*args, **kwargs):
        calls.append(1)
        raise RuntimeError("temporary execution failure without new evidence")

    monkeypatch.setattr(orchestrator, "continue_plan", unavailable)
    policy = SupervisionPolicy(max_automatic_attempts=4,max_same_signal_attempts=2)
    assert supervise_once(store,run.run_id,owner="one",policy=policy).decision == "start"
    assert supervise_once(TaskStore(),run.run_id,owner="two").decision == "resume"
    limit = supervise_once(TaskStore(),run.run_id,owner="three",policy=SupervisionPolicy(max_automatic_attempts=10,max_same_signal_attempts=10))
    assert limit.decision == "needs_decision" and limit.reason_code == "no_progress_limit"
    assert limit.automatic_attempts == 2 and limit.same_signal_attempts == 2
    assert limit.policy == policy and calls == [1,1]
    assert not (root / "report.txt").exists()


def test_actual_new_receipt_resets_same_signal_count(case, monkeypatch):
    from apcore.tasks import orchestrator
    store, _, _, run, _, _ = case
    original = orchestrator.finish_step

    def interrupted(store,lease,attempt_id,status,**kwargs):
        if status == "succeeded":
            raise RuntimeError("injected after real action receipt")
        return original(store,lease,attempt_id,status,**kwargs)

    monkeypatch.setattr(orchestrator,"finish_step",interrupted)
    first = supervise_once(store,run.run_id,owner="first",policy=SupervisionPolicy(max_same_signal_attempts=1))
    assert store.get_run(run.run_id).status == RunStatus.RECOVERING
    monkeypatch.setattr(orchestrator,"finish_step",original)
    second = supervise_once(store,run.run_id,owner="second")
    assert second.decision == "resume" and second.same_signal_attempts == 1
    assert second.signal_digest != first.signal_digest
    assert store.get_run(run.run_id).status == RunStatus.ENDED
    assert len(store.run_actions(run.run_id)) == 2


def test_live_lease_wait_does_not_consume_attempts_or_repeat_logs(case):
    store, _, _, run, _, _ = case
    store.claim_run(run.run_id,"active",60)
    first = supervise_once(store,run.run_id,owner="watcher")
    for _ in range(5):
        assert supervise_once(TaskStore(),run.run_id,owner="watcher") == first
    assert first.decision == "wait" and first.automatic_attempts == first.same_signal_attempts == 0


def test_unknown_actual_effect_requires_reconciliation_instead_of_retry(case):
    store, _, _, run, root, grant = case
    lease = store.claim_run(run.run_id,"active",60)

    class Writer:
        def invoke(self,args):
            (root / "report.txt").write_text("实际内容",encoding="utf-8")
            raise OSError("injected after actual effect")

    action = execute_action(store,lease,"plan:"+run.plan_id+":write","write_file",
        {"path":"report.txt","content":"实际内容"},tools={"write_file":Writer()},preauth_id=grant.id)
    assert action.state == "unknown"
    store.block_run(lease,RunStatus.RECOVERING,RunProblem(code="step_execution_error"))
    observation = supervise_once(store,run.run_id,owner="watcher")
    assert observation.decision == "reconcile" and observation.automatic_attempts == 0
    assert len(store.run_actions(run.run_id)) == 1


def test_concurrent_supervisors_dispatch_only_one_run(case):
    store, _, _, run, _, _ = case

    def tick(owner):
        with tenant_scope("default"):
            return supervise_once(TaskStore(),run.run_id,owner=owner)

    with ThreadPoolExecutor(max_workers=2) as pool:
        observations = list(pool.map(tick,("worker-a","worker-b")))
    assert len([o for o in observations if o.decision == "start"]) == 1
    assert store.get_run(run.run_id).status == RunStatus.ENDED
    assert len(store.run_actions(run.run_id)) == 2


def test_control_failure_does_not_claim_or_invoke(case, monkeypatch):
    store, _, _, run, root, _ = case

    def unavailable(*args,**kwargs):
        raise OSError("budget unavailable")

    monkeypatch.setattr(budget,"check",unavailable)
    with pytest.raises(OSError):
        supervise_once(store,run.run_id,owner="watcher")
    assert store.get_run(run.run_id).status == RunStatus.QUEUED
    assert not (root / "report.txt").exists()


def test_supervision_requires_run_scope(case):
    from apcore.tasks import service
    _, _, _, run, _, _ = case
    reader = Identity(tenant_id="default",principal="reader",scopes=frozenset({contract.SCOPE_READ}))
    with pytest.raises(TenantError):
        service.supervise_run(run.run_id,SuperviseRunRequest(client_request_id="unauthorized"),reader)


def test_only_recording_an_intent_is_not_actual_progress(case, monkeypatch):
    from apcore.tasks import orchestrator
    store, _, _, run, _, _ = case

    def no_effect(store,lease,**kwargs):
        store.prepare_action(lease,"plan:"+run.plan_id+":write","write_file",{"path":"report.txt","content":"实际内容"})
        raise RuntimeError("stopped before dispatch")

    monkeypatch.setattr(orchestrator,"continue_plan",no_effect)
    first = supervise_once(store,run.run_id,owner="one",policy=SupervisionPolicy(max_same_signal_attempts=1))
    second = supervise_once(store,run.run_id,owner="two")
    assert second.signal_digest == first.signal_digest
    assert second.reason_code == "no_progress_limit" and second.automatic_attempts == 1
    assert store.run_actions(run.run_id)[0].state == "intent"


def test_total_attempt_cap_is_independent_of_same_signal_cap(case, monkeypatch):
    from apcore.tasks import orchestrator
    store, _, _, run, _, _ = case

    def unavailable(*args,**kwargs):
        raise RuntimeError("injected")

    monkeypatch.setattr(orchestrator,"continue_plan",unavailable)
    supervise_once(store,run.run_id,owner="first",policy=SupervisionPolicy(max_automatic_attempts=1,max_same_signal_attempts=10))
    limit = supervise_once(TaskStore(),run.run_id,owner="second")
    assert limit.reason_code == "automatic_attempt_limit" and limit.automatic_attempts == 1


def test_worker_notices_changed_task_revision_even_if_run_version_unchanged(case):
    from apcore.tasks.worker import run_supervision_cycle
    store, _, task, run, root, grant = case
    with tenant_scope("default"):
        preauth.revoke(grant.id,reason="test revocation")
    first = supervise_once(store,run.run_id,owner="watcher")
    assert first.decision == "needs_decision"
    version = store.get_run(run.run_id).version
    revision = store.revise(task.task_id,task.current_revision_id,
        RevisionSpec(request_text="新要求",objective="新目标",criteria=("新判据",)))
    assert store.get_run(run.run_id).version == version
    cycle = run_supervision_cycle(store,owner="worker")
    assert cycle.inspected == 1
    record = latest_observation(store,run.run_id)
    assert record.decision == "replan" and record.observed_revision_id == revision.revision_id
    assert not (root / "report.txt").exists()


def test_waiting_run_does_not_starve_an_independent_configured_run(case):
    from apcore.capabilities import default_registry
    from apcore.tasks.worker import run_supervision_cycle
    store, _, task, run, root, grant = case
    store.claim_run(run.run_id,"active",60)
    supervise_once(store,run.run_id,owner="watcher")
    second_task = store.create_task("另一委托",RevisionSpec(request_text="另一报告",objective="另一文件",criteria=("有实际内容",)),project_id=task.project_id)
    original = store.get_plan(run.plan_id)
    steps = tuple(step.model_copy(update={"inputs":{**step.inputs,"path":LiteralInput(value="independent.txt")}}) for step in original.steps)
    plan = store.create_plan(second_task.task_id,second_task.current_revision_id,
        PlanProposal(rationale="独立路径",steps=steps),default_registry().keys())
    second = store.create_run(second_task.task_id,second_task.current_revision_id,"plan-v1",plan_id=plan.plan_id)
    store.configure_run(second.run_id,store.get_run(run.run_id).execution_config)
    result = run_supervision_cycle(store,owner="worker",limit=1)
    assert result.automatic_attempts == 1 and not result.errors
    assert store.get_run(second.run_id).status == RunStatus.ENDED
    assert (root / "independent.txt").exists()
    assert store.get_run(run.run_id).status == RunStatus.RUNNING


def test_automatic_resume_uses_latest_explicit_recovery_grant(case, monkeypatch):
    from apcore.tasks import orchestrator
    store, _, _, run, root, original_grant = case
    original_finish = orchestrator.finish_step

    class Crash(BaseException):
        pass

    def interrupted(store,lease,attempt_id,status,**kwargs):
        if status == "succeeded":
            raise Crash()
        return original_finish(store,lease,attempt_id,status,**kwargs)

    monkeypatch.setattr(orchestrator,"finish_step",interrupted)
    with pytest.raises(Crash):
        orchestrator.execute_plan(store,run.run_id,owner="original",lease_seconds=60,
            workspace=root,preauth_id=original_grant.id)
    monkeypatch.setattr(orchestrator,"finish_step",original_finish)
    with tenant_scope("default"):
        preauth.revoke(original_grant.id,reason="explicit replacement")
        replacement = preauth.register(scope=["tool.read_file.*"],
            expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),source="明确补充剩余读取授权",max_calls=1)
    store._clock = lambda: datetime.now(timezone.utc)+timedelta(seconds=120)
    store.claim_recovery(run.run_id,store.get_run(run.run_id).version,"explicit-new-grant",replacement.id,"approved",0.001)
    store._clock = lambda: datetime.now(timezone.utc)+timedelta(seconds=121)
    observation = supervise_once(store,run.run_id,owner="automatic")
    assert observation.decision == "resume"
    assert store.get_run(run.run_id).status == RunStatus.ENDED
    assert len(store.run_actions(run.run_id)) == 2
    with tenant_scope("default"):
        assert preauth.get(original_grant.id).calls_used == 1
        assert preauth.get(replacement.id).calls_used == 1
