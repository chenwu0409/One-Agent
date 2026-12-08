from datetime import datetime, timedelta, timezone
import os
import subprocess
import sys

import pytest
from starlette.testclient import TestClient

from apcore import preauth, projects
from apcore.api import app
from apcore.sdk.client import ApcoreClient, LocalClient
from apcore.service import ServiceError
from apcore.tasks.api_models import CreateTaskRequest, CreatePlanRequest, CreateRunRequest, ExecuteRunRequest, ResumeRunRequest
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.planning import LiteralInput,PlanProposal,StepSpec,StepSelection
from apcore.tasks.store import Conflict, TaskStore
from apcore.tenancy import tenant_scope


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AP_MAEF_OFFLINE", "1")
    root = tmp_path / "project"
    root.mkdir()
    with tenant_scope("default"):
        project = projects.create_project(name="recovery", root=str(root))
    client = LocalClient()
    task = client.create_task(CreateTaskRequest(client_request_id="task", title="报告", project_id=project.id,
        spec=RevisionSpec(request_text="写报告后读取", objective="交付报告", criteria=("包含实际内容",))))
    plan = client.create_task_plan(task.task_id, CreatePlanRequest(client_request_id="plan", expected_revision_id=task.current_revision_id,
        proposal=PlanProposal(rationale="文件串行路径", steps=(
            StepSpec(id="write", objective="写报告", capability="write_file", acceptance_ids=("criterion-1",),
                inputs={"path":LiteralInput(value="report.txt"), "content":LiteralInput(value="实际内容")},selection=StepSelection(chosen_because="产出就是这份文件，写文件最直接")),
            StepSpec(id="read", objective="读取", capability="read_file", depends_on=("write",), acceptance_ids=("criterion-1",),
                inputs={"path":LiteralInput(value="report.txt")},selection=StepSelection(chosen_because="材料是一份文件，读文件最直接")),))))
    run = client.queue_task_run(task.task_id, CreateRunRequest(client_request_id="run", revision_id=task.current_revision_id, plan_id=plan.plan_id))
    return client, task, run, root


def grant(*scopes):
    with tenant_scope("default"):
        return preauth.register(scope=list(scopes), expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
                                source="临时目录离线恢复测试", max_calls=10)


def request(client, run_id, grant_id=None, key="resume"):
    return ResumeRunRequest(client_request_id=key, expected_version=client.get_task_run(run_id).version, preauth_id=grant_id)


def actions(run_id):
    with tenant_scope("default"):
        return TaskStore().run_actions(run_id)


def test_process_crash_after_tool_receipt_resumes_via_public_http_without_rewriting(setup):
    client, task, run, root = setup
    authorization = grant("tool.write_file.*", "tool.read_file.*")
    script = '''
import os, sys
from apcore.sdk.client import LocalClient
from apcore.tasks.api_models import ExecuteRunRequest
from apcore.tasks import orchestrator
def crash_after_receipt(store, lease, attempt_id, status, **kwargs):
    if status == "succeeded":
        store.heartbeat(lease, 0.001)
        os._exit(71)
    raise RuntimeError("unexpected test path")
orchestrator.finish_step = crash_after_receipt
LocalClient().execute_task_run(sys.argv[1], ExecuteRunRequest(preauth_id=sys.argv[2]))
'''
    completed = subprocess.run([sys.executable, "-c", script, run.run_id, authorization.id],
                               env=os.environ.copy(), capture_output=True, timeout=45)
    assert completed.returncode == 71, completed.stderr.decode(errors="replace")
    assert (root / "report.txt").read_text(encoding="utf-8") == "实际内容"
    assert client.get_task_run(run.run_id).status == RunStatus.RUNNING
    assert client.get_task_run_steps(run.run_id)[0].status == "running"
    before = actions(run.run_id)
    assert len(before) == 1 and before[0].state == "succeeded"
    body = request(client, run.run_id)
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        ticket = remote.resume_task_run(run.run_id, body)
        assert remote.resume_task_run(run.run_id, body) == ticket
        assert remote.get_task_run(run.run_id).status == RunStatus.ENDED
        steps = remote.get_task_run_steps(run.run_id)
    assert [s.status for s in steps] == ["succeeded", "succeeded"]
    assert steps[0].reused and not steps[1].reused
    assert len(actions(run.run_id)) == 2
    assert actions(run.run_id)[0].action_id == before[0].action_id
    with tenant_scope("default"):
        assert preauth.get(authorization.id).calls_used == 2


def test_missing_permission_resumes_same_intent_after_explicit_new_grant(setup):
    client, _, run, root = setup
    insufficient = grant("tool.read_file.*")
    with pytest.raises(ServiceError):
        client.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=insufficient.id))
    assert not (root / "report.txt").exists()
    original = actions(run.run_id)[0]
    assert original.state == "intent" and original.reservation_ref is None
    assert client.get_task_run(run.run_id).problem.code == "authorization_required"
    allowed = grant("tool.write_file.*", "tool.read_file.*")
    body = request(client, run.run_id, allowed.id)
    ticket = client.resume_task_run(run.run_id, body)
    assert client.resume_task_run(run.run_id, body) == ticket
    assert client.get_task_run(run.run_id).status == RunStatus.ENDED
    assert actions(run.run_id)[0].action_id == original.action_id
    assert actions(run.run_id)[0].token > original.token


@pytest.mark.parametrize("change,code", [("artifact", "artifact_changed"), ("receipt", "receipt_changed")])
def test_changed_evidence_blocks_reuse_before_any_further_dispatch(setup, change, code):
    client, _, run, root = setup
    write_only = grant("tool.write_file.*")
    with pytest.raises(ServiceError):
        client.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=write_only.id))
    first = actions(run.run_id)[0]
    if change == "artifact":
        (root / "report.txt").write_text("其他内容", encoding="utf-8")
    else:
        from pathlib import Path
        Path(first.receipt_ref).write_text('{}', encoding="utf-8")
    allowed = grant("tool.write_file.*", "tool.read_file.*")
    client.resume_task_run(run.run_id, request(client, run.run_id, allowed.id))
    assert client.get_task_run(run.run_id).status == RunStatus.RECOVERING
    assert client.get_task_run(run.run_id).problem.code == code
    assert [a.state for a in actions(run.run_id)] == ["succeeded", "intent"]


def test_unknown_effect_is_not_replayed_by_resume(setup, monkeypatch):
    client, _, run, root = setup
    from apcore.tasks import orchestrator

    def observation_failed(*args, **kwargs):
        raise OSError("injected after actual file write")

    monkeypatch.setattr(orchestrator, "capture", observation_failed)
    allowed = grant("tool.write_file.*", "tool.read_file.*")
    with pytest.raises(ServiceError):
        client.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=allowed.id))
    assert (root / "report.txt").exists()
    assert actions(run.run_id)[0].state == "unknown"
    with pytest.raises(ServiceError) as error:
        client.resume_task_run(run.run_id, request(client, run.run_id))
    assert getattr(error.value, "code", None) == "conflict"
    assert len(actions(run.run_id)) == 1


def test_concurrent_recovery_has_one_lease_and_replay_does_not_claim_again(setup):
    from concurrent.futures import ThreadPoolExecutor
    from apcore.tasks.models import RunLease
    client, _, run, _ = setup
    insufficient = grant("tool.read_file.*")
    with pytest.raises(ServiceError):
        client.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=insufficient.id))
    current = client.get_task_run(run.run_id)
    original = actions(run.run_id)[0]
    allowed = grant("tool.write_file.*", "tool.read_file.*")

    def claim(key):
        try:
            with tenant_scope("default"):
                return TaskStore().claim_recovery(run.run_id, current.version, key, allowed.id, key, 60)
        except Conflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim, ("worker-a", "worker-b")))
    winners = [result for result in results if result is not None]
    assert len(winners) == 1
    ticket, lease = winners[0]
    with tenant_scope("default"):
        store = TaskStore()
        assert store.claim_recovery(run.run_id, current.version, lease.owner, allowed.id, lease.owner, 60) == (ticket, None)
        with pytest.raises(Conflict):
            store.heartbeat(RunLease(run_id=run.run_id, owner=original.owner, token=original.token,
                                     expires_at=datetime.now(timezone.utc)+timedelta(minutes=1)), 60)
    assert ticket.lease_token > original.token


def test_missing_settlement_is_a_reconciliation_problem_not_new_authority(setup, monkeypatch):
    client, _, run, root = setup
    allowed = grant("tool.write_file.*", "tool.read_file.*")

    def failed_settlement(*args, **kwargs):
        raise preauth.PreAuthError("injected settlement error")

    monkeypatch.setattr(preauth, "settle", failed_settlement)
    with pytest.raises(ServiceError):
        client.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=allowed.id))
    assert (root / "report.txt").exists()
    assert actions(run.run_id)[0].state == "succeeded"
    assert client.get_task_run(run.run_id).status == RunStatus.RECOVERING
    assert client.get_task_run(run.run_id).problem.code == "reservation_reconciliation_required"
    client.resume_task_run(run.run_id, request(client, run.run_id))
    assert client.get_task_run(run.run_id).problem.code == "reservation_reconciliation_required"
    assert len(actions(run.run_id)) == 1


def test_recovery_validates_last_version_when_multiple_steps_write_same_file(setup):
    client, task, queued, root = setup
    client.stop_task_run(queued.run_id)
    original = client.get_task_plan(queued.plan_id)
    second = original.steps[0].model_copy(update={"id":"write-second", "depends_on":("write",),
        "inputs":{"path":LiteralInput(value="report.txt"), "content":LiteralInput(value="第二版实际内容")}})
    reader = original.steps[1].model_copy(update={"depends_on":("write-second",)})
    plan = client.create_task_plan(task.task_id, CreatePlanRequest(client_request_id="overwritten",
        expected_revision_id=task.current_revision_id,
        proposal=PlanProposal(rationale="先后写两个版本，再读取", steps=(original.steps[0], second, reader))))
    run = client.queue_task_run(task.task_id, CreateRunRequest(client_request_id="second-run",
        revision_id=task.current_revision_id, plan_id=plan.plan_id))
    writes = grant("tool.write_file.*")
    with pytest.raises(ServiceError):
        client.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=writes.id))
    assert (root / "report.txt").read_text(encoding="utf-8") == "第二版实际内容"
    reads = grant("tool.read_file.*")
    client.resume_task_run(run.run_id, request(client, run.run_id, reads.id))
    assert client.get_task_run(run.run_id).status == RunStatus.ENDED
    assert len(actions(run.run_id)) == 3
    assert [step.reused for step in client.get_task_run_steps(run.run_id)] == [True, True, False]


def test_recovery_scope_and_tenant_are_checked(setup):
    from apcore import contract
    from apcore.tasks import service
    from apcore.tenancy import Identity, TenantError
    client, _, run, _ = setup
    reader = Identity(tenant_id="default", principal="reader", scopes=frozenset({contract.SCOPE_READ}))
    with pytest.raises(TenantError):
        service.resume_run(run.run_id, request(client, run.run_id), reader)
    other = Identity(tenant_id="other", principal="reader", scopes=frozenset({contract.SCOPE_READ}))
    with pytest.raises(ServiceError) as error:
        service.latest_steps(run.run_id, other)
    assert error.value.code == contract.ERROR_NOT_FOUND


def test_recovery_replay_returns_ticket_before_rechecking_mutable_environment(setup, monkeypatch):
    from apcore.tasks import service
    client, _, run, _ = setup
    insufficient = grant("tool.read_file.*")
    with pytest.raises(ServiceError):
        client.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=insufficient.id))
    allowed = grant("tool.write_file.*", "tool.read_file.*")
    body = request(client, run.run_id, allowed.id)
    ticket = client.resume_task_run(run.run_id, body)

    def environment_changed(*args, **kwargs):
        pytest.fail("idempotent response must not repeat environment admission")

    monkeypatch.setattr(service, "_workspace", environment_changed)
    assert client.resume_task_run(run.run_id, body) == ticket
