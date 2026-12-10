from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import subprocess
import sys

import pytest
from starlette.testclient import TestClient

from apcore import cancel, contract, preauth, projects
from apcore.api import app
from apcore.criteria import ArtifactRequirement, CsvRows, CsvSum, IndependentReview
from apcore.sdk.client import ApcoreClient, LocalClient
from apcore.tasks.api_models import CreateTaskRequest, CreatePlanRequest, CreateRunRequest, ExecuteRunRequest, SuperviseRunRequest
from apcore.tasks.models import ExecutionConfig, RevisionSpec, RunStatus
from apcore.tasks.planning import LiteralInput,PlanProposal,StepSpec,StepSelection
from apcore.tasks.store import Conflict, NotFound, TaskStore
from apcore.tasks.supervision import latest_observation, supervise_once
from apcore.tasks.worker import run_supervision_cycle
from apcore.tenancy import Identity, TenantError, tenant_scope
from apcore.verification.automatic import get_automatic_verification, verify_predefined_delivery
from apcore.verification.delivery import get_delivery, list_deliveries, accept_delivery


@pytest.fixture
def factory(tmp_path, monkeypatch):
    # A private runtime nested under the registered project also exercises forbidden targets.
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setenv("AP_HOME", str(root / "private"))
    monkeypatch.setenv("AP_MAEF_OFFLINE", "1")
    project = projects.create_project(name="自动核验隔离演练", root=str(root))
    grant = preauth.register(scope=["tool.write_file.*"], max_calls=20,
        expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(), source="合成CSV核验")

    def create(*, content="amount\n10.00\n20.50\n", checks=None, execute=True):
        methods = (ArtifactRequirement(path="sales.csv", criterion=CsvSum(id="criterion-1", column="amount", expected="30.50")),
                   ArtifactRequirement(path="sales.csv", criterion=CsvRows(id="criterion-2", expected=2))) if checks is None else checks
        criteria = tuple("检查要求" + str(n + 1) for n in range(len(methods))) or ("明确交付要求",)
        client = LocalClient()
        task = client.create_task(CreateTaskRequest(client_request_id=os.urandom(8).hex(), title="核对销售",
            project_id=project.id, spec=RevisionSpec(request_text="交付销售文件并核验", objective="正确销售文件",
            criteria=criteria, required_checks=methods)))
        plan = client.create_task_plan(task.task_id, CreatePlanRequest(client_request_id="plan", expected_revision_id=task.current_revision_id,
            proposal=PlanProposal(rationale="实际文件后独立核验", steps=(StepSpec(id="write", objective="写CSV", capability="write_file",
                acceptance_ids=tuple("criterion-"+str(n+1) for n in range(len(criteria))),
                inputs={"path":LiteralInput(value="sales.csv"), "content":LiteralInput(value=content)},selection=StepSelection(chosen_because="产出就是这份文件，写文件最直接")),))))
        run = client.queue_task_run(task.task_id, CreateRunRequest(client_request_id="run", revision_id=task.current_revision_id, plan_id=plan.plan_id))
        store = TaskStore()
        store.configure_run(run.run_id, ExecutionConfig(model_key="none", preauth_id=grant.id,
            workspace=str(root.resolve()), dry=False, tool_names=("write_file",)))
        if execute:
            client.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=grant.id))
            assert store.get_run(run.run_id).status == RunStatus.ENDED
        return store, client, task, run, root, grant

    return create


def test_public_query_is_read_only_and_fresh_supervision_records_real_checks(factory):
    store, local, task, run, root, grant = factory(execute=False)
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        assert remote.get_automatic_verification(run.run_id) is None
        body = SuperviseRunRequest(client_request_id="start")
        started = remote.supervise_task_run(run.run_id, body)
        assert started.decision == "start" and (root / "sales.csv").is_file()
        assert remote.supervise_task_run(run.run_id, body) == started
        assert remote.get_automatic_verification(run.run_id) is None
        observed = remote.supervise_task_run(run.run_id, SuperviseRunRequest(client_request_id="verify"))
        result = remote.get_automatic_verification(run.run_id)
        assert observed.decision == "verify" and observed.reason_code == "predefined_checks_recorded"
        assert observed.automatic_attempts == 1
        assert result.verdict == "passed" and result == local.get_automatic_verification(run.run_id)
        delivery = remote.get_task_delivery(result.delivery_id)
        assert delivery.check_basis == "revision_bound" and [c.verdict for c in delivery.checks] == ["passed", "passed"]
        assert remote.get_delivery_acceptance(delivery.delivery_id) is None
        assert http.get("/v3/runs/absent/automatic-verification").status_code == 404
        schema = http.get("/openapi.json").json()
        assert schema["paths"]["/v3/runs/{run_id}/automatic-verification"]["get"]["operationId"] == "getAutomaticVerification"
    assert len(store.run_actions(run.run_id)) == 1 and preauth.get(grant.id).calls_used == 1
    assert get_delivery(store, result.delivery_id).task_id == task.task_id
    from apcore.tasks import service
    # 同租户内默认"仅创建者可见"，带人批准权限的才看得见全部
    # （工作台与多身份包·第一包引入的归属口径）。所以这里的读身份带 approve。
    assert service.get_automatic_verification(
        run.run_id, Identity("default", "reader", (contract.SCOPE_READ, contract.SCOPE_APPROVE))) == result
    with pytest.raises(TenantError):
        service.get_automatic_verification(run.run_id, Identity("default", "none", ()))
    with tenant_scope("another-tenant"):
        with pytest.raises(NotFound):
            get_automatic_verification(TaskStore(), run.run_id)


@pytest.mark.parametrize("content,expected,decision", [
    ("amount\n10.00\n22.50\n", "failed", "replan"),
    ("other\n10.00\n20.50\n", "unknown", "needs_decision"),
])
def test_actual_wrong_or_uncheckable_data_never_passes(factory, content, expected, decision):
    store, _, _, run, root, grant = factory(content=content)
    observation = supervise_once(store, run.run_id, owner="supervisor")
    result = get_automatic_verification(store, run.run_id)
    assert result.verdict == expected and observation.decision == decision
    delivery = get_delivery(store, result.delivery_id)
    with pytest.raises(Conflict):
        accept_delivery(store, delivery.delivery_id, delivery.manifest_digest, root, "owner")
    assert preauth.get(grant.id).calls_used == 1


def test_missing_independent_review_is_not_replaced_by_executor_success(factory):
    method = ArtifactRequirement(path="sales.csv", criterion=IndependentReview(id="criterion-1", reason="业务结论独立评审"))
    store, _, _, run, _, _ = factory(content="# all tests passed", checks=(method,))
    assert supervise_once(store, run.run_id, owner="watcher").decision == "needs_decision"
    assert get_automatic_verification(store, run.run_id).verdict == "unknown"


def test_concurrent_checks_and_reconstructed_store_have_one_delivery_and_event(factory):
    store, _, _, run, root, grant = factory()
    def verify(_):
        with tenant_scope("default"):
            return verify_predefined_delivery(TaskStore(), run.run_id)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(verify, range(3)))
    assert results[0] == results[1] == results[2]
    assert len(list_deliveries(store, run.run_id)) == 1
    with store._connection() as conn:
        assert conn.execute("SELECT count(*) FROM events WHERE kind LIKE 'verification.automatic.%'").fetchone()[0] == 1
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 11
    assert preauth.get(grant.id).calls_used == 1
    delivery = get_delivery(store, results[0].delivery_id)
    (root / "sales.csv").write_text("changed", encoding="utf-8")
    current = verify_predefined_delivery(TaskStore(), run.run_id)
    assert current.verdict == "failed" and current.delivery_id != results[0].delivery_id
    assert get_delivery(store,delivery.delivery_id) == delivery  # Historical facts remain immutable.
    with pytest.raises(Conflict, match="changed"):
        accept_delivery(store, delivery.delivery_id, delivery.manifest_digest, root, "owner")


def test_restart_after_delivery_commit_reuses_delivery_without_business_replay(factory, monkeypatch):
    from apcore.verification import automatic
    store, _, _, run, _, grant = factory()
    original = automatic.create_delivery
    def interrupted(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("injected process loss after committed delivery")
    monkeypatch.setattr(automatic, "create_delivery", interrupted)
    with pytest.raises(RuntimeError):
        verify_predefined_delivery(store, run.run_id)
    assert get_automatic_verification(store, run.run_id) is None
    delivery_id = list_deliveries(store, run.run_id)[0].delivery_id
    monkeypatch.setattr(automatic, "create_delivery", original)
    result = verify_predefined_delivery(TaskStore(), run.run_id)
    assert result.delivery_id == delivery_id and len(list_deliveries(store, run.run_id)) == 1
    assert preauth.get(grant.id).calls_used == 1


@pytest.mark.parametrize("corruption,reason", [
    ("unknown", "action_reconciliation_required"),
    ("receipt", "receipt_changed"),
    ("missing", "receipt_unavailable"),
    ("identity", "receipt_invalid"),
    ("reservation", "reservation_reconciliation_required"),
])
def test_uncertain_actions_cannot_be_hidden_by_correct_artifact(factory, corruption, reason):
    store, _, _, run, _, _ = factory()
    action = store.run_actions(run.run_id)[0]
    from pathlib import Path
    if corruption == "receipt":
        Path(action.receipt_ref).write_bytes(b"changed")
    elif corruption == "missing":
        Path(action.receipt_ref).unlink()
    else:
        if corruption == "identity":
            raw = json.dumps({"action_id":"different", "output":"success"}).encode()
            Path(action.receipt_ref).write_bytes(raw)
            action = action.model_copy(update={"receipt_digest":hashlib.sha256(raw).hexdigest()})
        else:
            action = action.model_copy(update={"state":"unknown"} if corruption == "unknown" else {"reservation_ref":"unsettled"})
        with store._connection(write=True) as conn:
            conn.execute("UPDATE actions SET data=? WHERE action_id=?", (action.model_dump_json(), action.action_id))
    assert supervise_once(store, run.run_id, owner="watcher").decision == "reconcile"
    result = get_automatic_verification(store, run.run_id)
    assert result.status == "blocked" and result.reason_code == reason and result.verdict is None
    assert list_deliveries(store, run.run_id) == ()


def test_methodless_old_tasks_are_not_assigned_guessed_verification(factory):
    store, _, _, run, _, _ = factory(checks=())
    observation = supervise_once(store, run.run_id, owner="watcher")
    result = get_automatic_verification(store, run.run_id)
    assert observation.reason_code == "verification_methods_missing" and result.status == "not_configured"
    assert result.delivery_id is None and list_deliveries(store, run.run_id) == ()


def test_call_before_end_does_not_poison_later_verification(factory):
    store, _, _, run, _, _ = factory(execute=False)
    with pytest.raises(Conflict):
        verify_predefined_delivery(store, run.run_id)
    assert get_automatic_verification(store, run.run_id) is None
    supervise_once(store, run.run_id, owner="watcher")
    assert verify_predefined_delivery(store, run.run_id).verdict == "passed"


def test_changed_revision_or_stop_prevents_automatic_delivery(factory):
    store, _, task, run, _, _ = factory()
    current = store.get_revision(task.current_revision_id)
    store.revise(task.task_id, task.current_revision_id, RevisionSpec(request_text="修改要求", objective="新目标", criteria=("新标准",)))
    result = verify_predefined_delivery(store, run.run_id)
    assert result.status == "blocked" and result.reason_code == "requirements_changed"
    assert list_deliveries(store, run.run_id) == () and result.revision_id == current.revision_id
    store, _, task, run, _, _ = factory()
    cancel.request_stop(task.task_id)
    assert verify_predefined_delivery(store, run.run_id).reason_code == "stop_requested"
    assert supervise_once(store, run.run_id, owner="watcher").decision == "stopped"


def test_private_target_is_blocked_without_exposing_contents(factory):
    store = TaskStore()
    from apcore.settings import get_settings
    root = get_settings().agent_home.parent
    path = store.path.relative_to(root).as_posix()
    check = ArtifactRequirement(path=path, criterion=IndependentReview(id="criterion-1", reason="不能读控制库"))
    store, _, _, run, _, _ = factory(checks=(check,))
    result = verify_predefined_delivery(store, run.run_id)
    assert result.status == "blocked" and result.reason_code == "file_path_denied"
    assert list_deliveries(store, run.run_id) == ()


def test_worker_in_new_process_records_checks_then_caches_terminal_result(factory):
    store, _, _, run, _, grant = factory()
    before = len(store.run_actions(run.run_id))
    worker = subprocess.run([sys.executable, "-m", "apcore.tasks.worker", "--once"],
        env=os.environ.copy(), capture_output=True, timeout=45)
    assert worker.returncode == 0, worker.stderr.decode(errors="replace")
    assert get_automatic_verification(store, run.run_id).verdict == "passed"
    assert latest_observation(store, run.run_id).reason_code == "predefined_checks_recorded"
    assert run_supervision_cycle(store, owner="next").inspected == 0
    assert len(store.run_actions(run.run_id)) == before and preauth.get(grant.id).calls_used == 1


def test_process_loss_after_delivery_commit_is_recovered_by_next_worker(factory):
    store, _, _, run, _, grant = factory()
    script = '''
import os,sys
from apcore.tasks.store import TaskStore
from apcore.verification import automatic
original=automatic.create_delivery
def after_commit(*args,**kwargs):
    original(*args,**kwargs)
    os._exit(71)
automatic.create_delivery=after_commit
automatic.verify_predefined_delivery(TaskStore(),sys.argv[1])
'''
    crashed = subprocess.run([sys.executable, "-c", script, run.run_id],
        env=os.environ.copy(), capture_output=True, timeout=45)
    assert crashed.returncode == 71, crashed.stderr.decode(errors="replace")
    assert get_automatic_verification(store, run.run_id) is None
    delivery_id = list_deliveries(store, run.run_id)[0].delivery_id
    worker = subprocess.run([sys.executable, "-m", "apcore.tasks.worker", "--once"],
        env=os.environ.copy(), capture_output=True, timeout=45)
    assert worker.returncode == 0, worker.stderr.decode(errors="replace")
    assert get_automatic_verification(store, run.run_id).delivery_id == delivery_id
    assert len(list_deliveries(store, run.run_id)) == 1 and preauth.get(grant.id).calls_used == 1


def test_old_terminal_observation_without_result_is_not_skipped_forever(factory):
    from apcore.tasks.supervision import SupervisionObservation, SupervisionPolicy
    store, _, task, run, _, _ = factory()
    run = store.get_run(run.run_id)
    old = SupervisionObservation(tick_id="old", run_id=run.run_id, run_version=run.version,
        observed_revision_id=task.current_revision_id, created_at=store._now(), signal_digest="0"*64,
        decision="verify", reason_code="execution_ended_requires_verification", automatic_attempts=1,
        same_signal_attempts=1, policy=SupervisionPolicy())
    with store._connection(write=True) as conn:
        conn.execute("INSERT INTO supervision_ticks VALUES (?,?,?)", (old.tick_id, run.run_id, old.model_dump_json()))
    assert run_supervision_cycle(store, owner="upgrade").inspected == 1
    assert get_automatic_verification(store, run.run_id).verdict == "passed"
    assert latest_observation(store, run.run_id).automatic_attempts == 1


def test_project_moved_or_removed_does_not_verify_different_workspace(factory, monkeypatch):
    from types import SimpleNamespace
    store, _, _, run, root, _ = factory()
    other = root / "other"
    other.mkdir()
    monkeypatch.setattr(projects, "get_project", lambda *args: SimpleNamespace(root=str(other)))
    assert verify_predefined_delivery(store, run.run_id).reason_code == "project_workspace_changed"
    assert list_deliveries(store, run.run_id) == ()


def test_requirement_change_during_artifact_read_never_records_current_success(factory, monkeypatch):
    from apcore.verification import automatic
    store, _, task, run, _, _ = factory()
    original = automatic.create_delivery
    def after_read(*args, **kwargs):
        delivery = original(*args, **kwargs)
        store.revise(task.task_id, task.current_revision_id,
            RevisionSpec(request_text="目标已变", objective="新的交付", criteria=("新标准",)))
        return delivery
    monkeypatch.setattr(automatic, "create_delivery", after_read)
    result = verify_predefined_delivery(store, run.run_id)
    assert result.status == "blocked" and result.reason_code == "requirements_changed" and result.delivery_id is None
    assert len(list_deliveries(store, run.run_id)) == 1  # retained old-revision evidence, never relabelled current
