from concurrent.futures import ThreadPoolExecutor

from langchain_core.messages import AIMessage
import json
import os
import subprocess
import sys
from pathlib import Path
import pytest
from starlette.testclient import TestClient

from apcore import preauth
from apcore.api import app
from apcore.sdk.client import ApcoreClient
from apcore.fake import ScriptedChatModel
from apcore.tasks.api_models import CreateRepairCycleRequest
from apcore.tasks.models import RevisionSpec
from apcore.tasks.repair import create_cycle, get_cycle, list_cycles, advance_cycle, stop_cycle
from apcore.tasks.store import Conflict, TaskStore
from apcore.tenancy import tenant_scope
from apcore.verification.delivery import get_acceptance
from apcore.verification.delivery import get_delivery
from test_repair_planning import factory, failed_case, repaired_plan


def configured(factory):
    store, client, task, run, root, tools, models, delivery, _ = failed_case(factory)
    request = CreateRepairCycleRequest(client_request_id="cycle", model_key="m27", planning_preauth_id=models.id, dry=True)
    ticket = create_cycle(store, run.run_id, request)
    model = lambda _:ScriptedChatModel(script=[AIMessage(content=repaired_plan(delivery).model_dump_json())])
    return store, client, task, run, root, tools, models, delivery, request, ticket, model


def test_cycle_automatically_plans_executes_and_verifies_without_new_approval_or_budget_identity(factory):
    store, _, task, run, root, tools, models, failed, request, ticket, model = configured(factory)
    assert get_cycle(store, ticket.cycle_id).status == "active" and preauth.get(models.id).calls_used == 0
    planning = advance_cycle(store, ticket.cycle_id, owner="worker", model_factory=model)
    assert planning.status == "planning" and len(planning.attempts) == 1
    executing = advance_cycle(TaskStore(), ticket.cycle_id, owner="worker", model_factory=model)
    assert executing.status == "executing" and executing.current_run_id != run.run_id
    assert store.get_run(executing.current_run_id).execution_config.preauth_id == tools.id
    verified = advance_cycle(TaskStore(), ticket.cycle_id, owner="worker", model_factory=lambda _:pytest.fail("duplicate model"))
    assert verified.status == "verified" and verified.attempts[0].status == "passed"
    assert verified.task_id == task.task_id and verified.revision_id == task.current_revision_id
    assert preauth.get(models.id).calls_used == 1 and preauth.get(tools.id).calls_used == 2
    assert get_acceptance(store, verified.attempts[0].result_delivery_id) is None
    assert advance_cycle(store, ticket.cycle_id, owner="worker") == verified
    assert create_cycle(store, run.run_id, request) == ticket
    assert list_cycles(store, task.task_id) == (verified,)


def test_cycle_limit_cannot_be_reset_by_new_request_or_restart(factory):
    store, _, _, run, _, _, models, _, request, ticket, _ = configured(factory)
    with pytest.raises(Conflict, match="reset"):
        create_cycle(TaskStore(), run.run_id, request.model_copy(update={"client_request_id":"different"}))
    assert get_cycle(store, ticket.cycle_id).policy.max_rounds == 2
    assert preauth.get(models.id).calls_used == 0


def test_concurrent_advances_only_create_one_attempt_and_one_planning_job(factory):
    store, _, task, _, _, _, models, _, _, ticket, _ = configured(factory)
    def advance(_):
        with tenant_scope("default"):
            return advance_cycle(TaskStore(), ticket.cycle_id, owner="one")
    # Hold the first model job claimed: concurrent observers must never issue a second model call.
    first = advance_cycle(store, ticket.cycle_id, owner="prepare")
    from apcore.tasks.planning_jobs import _get
    with store._connection(write=True) as conn:
        job = _get(conn, first.attempts[0].planning_job_id)
        claimed = job.model_copy(update={"dispatch_claimed":True})
        conn.execute("UPDATE planning_jobs SET data=? WHERE job_id=?", (claimed.model_dump_json(),job.job_id))
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(advance, range(3)))
    assert all(len(cycle.attempts) == 1 and cycle.status == "planning" for cycle in results)
    assert preauth.get(models.id).calls_used == 0
    with store._connection() as conn:
        assert conn.execute("SELECT count(*) FROM planning_jobs WHERE task_id=?",(task.task_id,)).fetchone()[0] == 1


@pytest.mark.parametrize("phase", ["planning", "executing"])
def test_stop_is_durable_and_prevents_new_model_or_tool_dispatch(factory, phase):
    store, _, _, _, root, tools, models, _, _, ticket, model = configured(factory)
    advance_cycle(store, ticket.cycle_id, owner="worker", model_factory=model)
    if phase == "executing":
        advance_cycle(store, ticket.cycle_id, owner="worker", model_factory=model)
    stopped = stop_cycle(TaskStore(), ticket.cycle_id)
    assert stopped.status == "canceled" and stop_cycle(store, ticket.cycle_id) == stopped
    assert advance_cycle(store, ticket.cycle_id, owner="worker", model_factory=lambda _:pytest.fail("stopped model")) == stopped
    assert (root/"sales.csv").read_text(encoding="utf-8").endswith("22.50\n")
    assert preauth.get(tools.id).calls_used == 1
    assert preauth.get(models.id).calls_used == (1 if phase == "executing" else 0)


def test_requirement_change_blocks_planning_before_model(factory):
    store, _, task, _, _, _, models, _, _, ticket, _ = configured(factory)
    store.revise(task.task_id, task.current_revision_id, RevisionSpec(request_text="改口", objective="新目标", criteria=("新判据",)))
    result = advance_cycle(store, ticket.cycle_id, owner="worker", model_factory=lambda _:pytest.fail("stale model"))
    assert result.status == "needs_decision" and result.reason_code == "requirements_changed"
    assert preauth.get(models.id).calls_used == 0


def test_run_configuration_and_lineage_roll_back_as_one_transaction(factory, monkeypatch):
    import apcore.tasks.repair as module
    store, _, task, _, _, _, models, _, _, ticket, model = configured(factory)
    advance_cycle(store, ticket.cycle_id, owner="worker", model_factory=model)
    original = module._put
    def failed_lineage(store,conn,cycle):
        if cycle.status == "executing":
            raise RuntimeError("injected before lineage commit")
        return original(store,conn,cycle)
    monkeypatch.setattr(module,"_put",failed_lineage)
    with pytest.raises(RuntimeError):
        advance_cycle(store,ticket.cycle_id,owner="worker",model_factory=model)
    assert len(store.list_runs(task.task_id).items) == 1
    assert get_cycle(store,ticket.cycle_id).status == "planning"
    monkeypatch.setattr(module,"_put",original)
    result = advance_cycle(TaskStore(),ticket.cycle_id,owner="worker",model_factory=lambda _:pytest.fail("model replay"))
    assert result.status == "executing" and len(store.list_runs(task.task_id).items) == 2
    assert preauth.get(models.id).calls_used == 1


def test_failed_repairs_stop_at_persisted_round_limit_without_changing_expectations(factory):
    store, _, task, _, _, tools, models, _, request, ticket, _ = configured(factory)
    class WrongModel:
        def invoke(self,payload):
            evidence = json.loads(payload[-1].content)["repair_evidence"]
            source = get_delivery(store,evidence["source_delivery_id"])
            number = len(get_cycle(store,ticket.cycle_id).attempts)
            return AIMessage(content=repaired_plan(source,content=f"amount\n10.00\n{25+number}.50\n").model_dump_json(),response_metadata={"apcore_offline":True})
    for _ in range(6):
        cycle = advance_cycle(TaskStore(),ticket.cycle_id,owner="worker",model_factory=lambda _:WrongModel())
    assert cycle.status == "needs_decision" and cycle.reason_code == "repair_attempt_limit"
    assert len(cycle.attempts) == 2 and all(a.status == "failed" for a in cycle.attempts)
    assert preauth.get(models.id).calls_used == 2 and preauth.get(tools.id).calls_used == 3
    assert store.get_revision(task.current_revision_id).required_checks[0].criterion.expected == 30.50
    assert advance_cycle(store,ticket.cycle_id,owner="restart") == cycle
    with pytest.raises(Conflict,match="reset"):
        create_cycle(store,cycle.current_run_id,request.model_copy(update={"client_request_id":"new-root"}))


def test_public_cycle_configuration_queries_and_advance_share_sdk_types(factory,monkeypatch):
    from apcore.tasks import planning_jobs
    store, local, task, run, _, _, models, failed, _ = failed_case(factory)
    request=CreateRepairCycleRequest(client_request_id="public",model_key="m27",planning_preauth_id=models.id,dry=True)
    monkeypatch.setattr(planning_jobs,"_offline_model",lambda *args:ScriptedChatModel(script=[AIMessage(content=repaired_plan(failed).model_dump_json())]))
    with TestClient(app) as http:
        remote=ApcoreClient(base_url="http://testserver",client=http)
        ticket=remote.create_repair_cycle(run.run_id,request)
        assert remote.create_repair_cycle(run.run_id,request) == ticket
        assert remote.get_repair_cycle(ticket.cycle_id) == local.get_repair_cycle(ticket.cycle_id)
        assert remote.advance_repair_cycle(ticket.cycle_id).status == "planning"
        assert remote.advance_repair_cycle(ticket.cycle_id).status == "executing"
        assert remote.advance_repair_cycle(ticket.cycle_id).status == "verified"
        assert remote.list_repair_cycles(task.task_id) == local.list_repair_cycles(task.task_id)
        assert http.post(f"/v3/repair-cycles/{ticket.cycle_id}/advance",json={"model_key":"other"}).status_code == 422
        assert http.get("/v3/repair-cycles/absent").status_code == 404
    assert preauth.get(models.id).calls_used == 1


def test_planning_job_and_cycle_attempt_roll_back_together(factory,monkeypatch):
    import apcore.tasks.repair as module
    store, _, task, _, _, _, models, _, _, ticket, _ = configured(factory)
    original=module._put
    def fail(store,conn,cycle):
        if cycle.status == "planning":
            raise RuntimeError("injected before attempt commit")
        return original(store,conn,cycle)
    monkeypatch.setattr(module,"_put",fail)
    with pytest.raises(RuntimeError):
        advance_cycle(store,ticket.cycle_id,owner="worker")
    assert get_cycle(store,ticket.cycle_id).attempts == ()
    with store._connection() as conn:
        assert conn.execute("SELECT count(*) FROM planning_jobs WHERE task_id=?",(task.task_id,)).fetchone()[0] == 0
    assert preauth.get(models.id).calls_used == 0


def test_concurrent_preparation_creates_exactly_one_round(factory,monkeypatch):
    from threading import Barrier
    import apcore.tasks.repair as module
    store, _, task, _, _, _, _, _, _, ticket, _ = configured(factory)
    original=module.load_repair_evidence
    barrier=Barrier(3)
    def simultaneous(*args):
        evidence=original(*args)
        barrier.wait(timeout=15)
        return evidence
    monkeypatch.setattr(module,"load_repair_evidence",simultaneous)
    def prepare(_):
        with tenant_scope("default"):
            return advance_cycle(TaskStore(),ticket.cycle_id,owner="worker")
    with ThreadPoolExecutor(max_workers=3) as pool:
        cycles=list(pool.map(prepare,range(3)))
    assert all(len(cycle.attempts)==1 for cycle in cycles)
    with store._connection() as conn:
        assert conn.execute("SELECT count(*) FROM planning_jobs WHERE task_id=?",(task.task_id,)).fetchone()[0] == 1


def test_worker_restarts_continue_cycle_without_repeating_model_or_file_work(factory):
    store, _, _, _, _, tools, models, _, _, ticket, _ = configured(factory)
    script='''
import sys
sys.path.insert(0,sys.argv[1])
from test_repair_planning import repaired_plan
from apcore.fake import ScriptedChatModel
from langchain_core.messages import AIMessage
from apcore.tasks import planning_jobs
from apcore.tasks.store import TaskStore
from apcore.verification.delivery import get_delivery
from apcore.tasks.worker import run_supervision_cycle
planning_jobs._offline_model=lambda store,job:ScriptedChatModel(script=[AIMessage(content=repaired_plan(get_delivery(store,job.repair_delivery_id)).model_dump_json())])
print(run_supervision_cycle(TaskStore(),owner="isolated-worker").model_dump_json(),flush=True)
'''
    for _ in range(3):
        child=subprocess.run([sys.executable,"-c",script,str(Path(__file__).resolve().parent)],env=os.environ.copy(),capture_output=True,timeout=45)
        assert child.returncode == 0,child.stderr.decode(errors="replace")
        assert json.loads(child.stdout.decode().strip().splitlines()[-1])["errors"] == []
    cycle=get_cycle(store,ticket.cycle_id)
    assert cycle.status == "verified" and len(cycle.attempts)==1
    assert preauth.get(models.id).calls_used == 1 and preauth.get(tools.id).calls_used == 2


def test_process_loss_in_claimed_model_call_remains_pending_without_reissue(factory,tmp_path):
    store, _, _, _, _, tools, models, _, _, ticket, _ = configured(factory)
    advance_cycle(store,ticket.cycle_id,owner="prepare")
    marker=tmp_path/"external-model-call.txt"
    script='''
import os,sys
from pathlib import Path
from apcore.tasks.repair import advance_cycle
from apcore.tasks.store import TaskStore
class Model:
    def invoke(self,payload):
        Path(sys.argv[2]).write_text("one call",encoding="utf-8")
        os._exit(71)
advance_cycle(TaskStore(),sys.argv[1],owner="crash",model_factory=lambda _:Model())
'''
    child=subprocess.run([sys.executable,"-c",script,ticket.cycle_id,str(marker)],env=os.environ.copy(),capture_output=True,timeout=45)
    assert child.returncode == 71,child.stderr.decode(errors="replace")
    assert marker.read_text(encoding="utf-8") == "one call"
    pending=advance_cycle(TaskStore(),ticket.cycle_id,owner="restart",model_factory=lambda _:pytest.fail("reissued model"))
    assert pending.status == "planning" and pending.reason_code == "planning_result_pending"
    assert advance_cycle(store,ticket.cycle_id,owner="poll") == pending
    assert len(pending.attempts)==1 and preauth.get(tools.id).calls_used == 1
    assert len(preauth.get(models.id).reservations)==1 and preauth.get(models.id).reservations[0]["state"] == preauth.RESERVED


def test_cycle_is_preserved_by_sqlite_snapshot_without_enabling_other_store_execution(factory,tmp_path):
    from apcore.tasks.repair import RepairCycle
    store, _, _, _, _, _, _, _, _, ticket, _ = configured(factory)
    cycle=advance_cycle(store,ticket.cycle_id,owner="prepare")
    path=tmp_path/"snapshot.sqlite"
    store.snapshot(path)
    copy=TaskStore(path)
    with copy._connection() as conn:
        assert copy._get(conn,ticket.cycle_id,RepairCycle) == cycle
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 11
    with pytest.raises(ValueError,match="tenant context"):
        advance_cycle(copy,ticket.cycle_id,owner="wrong-store")


def test_unconfirmed_model_settlement_blocks_proposal_and_business_dispatch(factory,monkeypatch):
    store, _, _, _, root, tools, models, _, _, ticket, model = configured(factory)
    advance_cycle(store,ticket.cycle_id,owner="prepare")
    monkeypatch.setattr(preauth,"settle",lambda *args,**kwargs:None)
    cycle=advance_cycle(store,ticket.cycle_id,owner="worker",model_factory=model)
    assert cycle.status == "needs_decision" and cycle.reason_code == "planning_unavailable"
    assert cycle.attempts[0].status == "unknown" and cycle.attempts[0].plan_id is None
    assert (root/"sales.csv").read_text(encoding="utf-8").endswith("22.50\n")
    assert preauth.get(models.id).calls_reserved == 1 and preauth.get(tools.id).calls_used == 1


def test_cycle_recovers_committed_legacy_plan_then_verifies_without_redispatch(factory,monkeypatch):
    from apcore.tasks import planning_jobs
    store,_,task,run,root,tools,models,failed,request,ticket,model=configured(factory)
    first=advance_cycle(store,ticket.cycle_id,owner="prepare")
    job_id=first.attempts[0].planning_job_id
    with monkeypatch.context() as patch:
        # Emulate the old Plan commit/Job publication window through real planning.
        patch.setattr(planning_jobs,"_finish_in_transaction",lambda store,conn,job_id,result:planning_jobs._get(conn,job_id))
        waiting=advance_cycle(store,ticket.cycle_id,owner="old-worker",model_factory=model)
    assert waiting.status=="planning" and waiting.reason_code=="planning_result_pending"
    assert planning_jobs.get_job(store,job_id).status=="running"
    committed=store.list_plans(task.task_id)
    assert preauth.get(models.id).calls_used==1
    executing=advance_cycle(TaskStore(),ticket.cycle_id,owner="restarted-worker",model_factory=lambda _:pytest.fail("second model dispatch"))
    assert executing.status=="executing"
    job=planning_jobs.get_job(store,job_id)
    assert job.status=="proposed" and executing.attempts[0].plan_id==job.plan_id
    assert store.list_plans(task.task_id)==committed
    verified=advance_cycle(TaskStore(),ticket.cycle_id,owner="restarted-worker",model_factory=lambda _:pytest.fail("second model dispatch"))
    assert verified.status=="verified" and verified.attempts[0].status=="passed"
    assert preauth.get(models.id).calls_used==1
    assert preauth.get(tools.id).calls_used==2
    assert all(check.verdict=="passed" for check in get_delivery(store,verified.attempts[0].result_delivery_id).checks)
    assert get_acceptance(store,verified.attempts[0].result_delivery_id) is None
