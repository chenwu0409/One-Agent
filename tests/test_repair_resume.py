from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json

import pytest
from langchain_core.messages import AIMessage
from starlette.testclient import TestClient

from apcore import preauth, contract
from apcore.api import app
from apcore.execution.tools import execute_action
from apcore.sdk.client import ApcoreClient
from apcore.service import ServiceError
from apcore.tasks.api_models import ResumeRepairCycleRequest, ResumeRunRequest, CreatePlanningJobRequest
from apcore.tasks.models import RevisionSpec, RunStatus, RunProblem
from apcore.tasks.planning_jobs import create_job, stop_job, get_job
from apcore.tasks.repair import get_cycle, advance_cycle, resume_cycle, stop_cycle, RepairCycle
from apcore.tasks.store import TaskStore, Conflict
from apcore.tasks.worker import run_supervision_cycle
from apcore.tasks import service
from apcore.tenancy import Identity, TenantError, tenant_scope
from test_repair_cycles import factory, configured, repaired_plan


def new_tools():
    return preauth.register(scope=["tool.write_file.*"], max_calls=10,
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(), source="隔离明确补权")


def request(cycle, key="resume"):
    return ResumeRepairCycleRequest(client_request_id=key, expected_version=cycle.version)


def paused_for_authorization(factory):
    case = configured(factory)
    store, _, _, _, _, tools, _, _, _, ticket, model = case
    advance_cycle(store,ticket.cycle_id,owner="worker",model_factory=model)
    child = advance_cycle(store,ticket.cycle_id,owner="worker",model_factory=model)
    preauth.revoke(tools.id)
    paused = advance_cycle(store,ticket.cycle_id,owner="worker")
    assert paused.status == "needs_decision" and paused.reason_code == "execution_requires_decision"
    assert paused.blocked_phase == "executing" and paused.blocked_run_version == store.get_run(child.current_run_id).version
    assert store.run_actions(child.current_run_id) == ()
    return case,paused


def test_explicitly_reauthorized_queued_run_rejoins_same_cycle_without_new_round(factory):
    case,paused = paused_for_authorization(factory)
    store,local,task,_,root,old,models,_,_,ticket,_ = case
    allowed = new_tools()
    with pytest.raises(Conflict,match="recover"):
        resume_cycle(store,ticket.cycle_id,request(paused))
    queued = store.get_run(paused.current_run_id)
    body = ResumeRunRequest(client_request_id="authorize",expected_version=queued.version,preauth_id=allowed.id)
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver",client=http)
        recovery = remote.resume_task_run(queued.run_id,body)
        assert remote.resume_task_run(queued.run_id,body) == recovery
        assert remote.get_task_run(queued.run_id).status == RunStatus.ENDED
        resumed = remote.resume_repair_cycle(ticket.cycle_id,request(paused))
        assert remote.resume_repair_cycle(ticket.cycle_id,request(paused)) == resumed
        assert resumed == local.get_repair_cycle(ticket.cycle_id)
        assert resumed.status == "executing" and resumed.attempts == paused.attempts
        assert resumed.policy == paused.policy and resumed.current_run_id == queued.run_id
        assert resumed.execution_config == paused.execution_config  # original authority remains a historical fact
        assert resumed.blocked_phase is None and resumed.blockers == ()
        finished = remote.advance_repair_cycle(ticket.cycle_id)
        assert finished.status == "verified" and len(finished.attempts) == 1
        assert finished.task_id == task.task_id
        assert http.post(f"/v3/repair-cycles/{ticket.cycle_id}/resume",json={**request(paused).model_dump(mode="json"),"policy":{"max_rounds":5}}).status_code == 422
    assert (root/"sales.csv").read_text(encoding="utf-8").endswith("20.50\n")
    assert preauth.get(old.id).calls_used == preauth.get(models.id).calls_used == preauth.get(allowed.id).calls_used == 1


@pytest.mark.parametrize("kind",["planning_job","run"])
def test_independent_work_is_reported_and_untouched_until_explicitly_resolved(factory,kind):
    store,_,task,root_run,_,_,models,_,_,ticket,model = configured(factory)
    if kind == "planning_job":
        other,_ = create_job(store,task.task_id,CreatePlanningJobRequest(client_request_id="independent",
            expected_revision_id=task.current_revision_id,model_key="m27",preauth_id=models.id,dry=True))
        identity = other.job_id
    else:
        other = store.create_run(task.task_id,task.current_revision_id,"plan-v1",plan_id=root_run.plan_id)
        identity = other.run_id
    paused = advance_cycle(store,ticket.cycle_id,owner="worker",model_factory=lambda _:pytest.fail("conflict invoked model"))
    assert paused.status == "needs_decision" and paused.reason_code == "task_has_unfinished_work"
    assert paused.blocked_phase == "active" and paused.attempts == ()
    assert len(paused.blockers) == 1 and paused.blockers[0].object_id == identity and paused.blockers[0].kind == kind
    assert preauth.get(models.id).calls_used == 0
    assert not run_supervision_cycle(store,owner="other-worker").errors
    with pytest.raises(Conflict,match="unfinished"):
        resume_cycle(store,ticket.cycle_id,request(paused))
    if kind == "planning_job":
        assert get_job(store,identity).status == "running" and not get_job(store,identity).dispatch_claimed
        stop_job(store,identity)
    else:
        assert store.get_run(identity).status == RunStatus.QUEUED
        store.stop_run(identity)
    assert get_cycle(store,ticket.cycle_id) == paused  # clearing a blocker alone does not silently resume
    resumed = resume_cycle(TaskStore(),ticket.cycle_id,request(paused))
    assert resumed.status == "active" and resumed.attempts == ()
    for _ in range(3):
        done = advance_cycle(store,ticket.cycle_id,owner="worker",model_factory=model)
    assert done.status == "verified" and preauth.get(models.id).calls_used == 1


def test_conflict_after_model_proposal_reuses_published_plan_without_reinvoking_model(factory):
    store,_,task,root_run,_,_,models,failed,_,ticket,_ = configured(factory)
    advance_cycle(store,ticket.cycle_id,owner="prepare")
    competitors = []
    class Model:
        def invoke(self,payload):
            competitors.append(store.create_run(task.task_id,task.current_revision_id,"plan-v1",plan_id=root_run.plan_id))
            return AIMessage(content=repaired_plan(failed).model_dump_json(),response_metadata={"apcore_offline":True})
    paused = advance_cycle(store,ticket.cycle_id,owner="model",model_factory=lambda _:Model())
    assert paused.blocked_phase == "planning" and paused.reason_code == "task_has_unfinished_work"
    assert len(paused.attempts) == 1 and get_job(store,paused.attempts[0].planning_job_id).status == "proposed"
    store.stop_run(competitors[0].run_id)
    assert resume_cycle(store,ticket.cycle_id,request(paused)).status == "planning"
    child = advance_cycle(store,ticket.cycle_id,owner="worker",model_factory=lambda _:pytest.fail("replayed proposal"))
    assert child.status == "executing"
    assert advance_cycle(store,ticket.cycle_id,owner="worker").status == "verified"
    assert preauth.get(models.id).calls_used == 1


def test_resume_is_versioned_idempotent_and_does_not_undo_a_later_stop(factory):
    store,_,task,root_run,_,_,_,_,_,ticket,_ = configured(factory)
    other = store.create_run(task.task_id,task.current_revision_id,"plan-v1",plan_id=root_run.plan_id)
    paused = advance_cycle(store,ticket.cycle_id,owner="worker")
    store.stop_run(other.run_id)
    body = request(paused)
    def resume(_):
        with tenant_scope("default"):
            return resume_cycle(TaskStore(),ticket.cycle_id,body)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(resume,range(3)))
    assert results[0] == results[1] == results[2] and results[0].version == paused.version+1
    stopped = stop_cycle(store,ticket.cycle_id)
    assert resume_cycle(store,ticket.cycle_id,body) == results[0]
    assert get_cycle(store,ticket.cycle_id) == stopped
    with pytest.raises(Conflict):
        resume_cycle(store,ticket.cycle_id,body.model_copy(update={"expected_version":paused.version+1}))
    with pytest.raises(Conflict):
        resume_cycle(store,ticket.cycle_id,request(paused,"different"))


def test_unknown_effect_cannot_be_reauthorized_or_resumed_as_if_unexecuted(factory):
    store,local,_,_,root,tools,models,_,_,ticket,model = configured(factory)
    advance_cycle(store,ticket.cycle_id,owner="worker",model_factory=model)
    child = advance_cycle(store,ticket.cycle_id,owner="worker",model_factory=model)
    run = store.get_run(child.current_run_id)
    lease = store.claim_run(run.run_id,"owner",60)
    class Writer:
        def invoke(self,args):
            (root/"sales.csv").write_text("amount\n10.00\n20.50\n",encoding="utf-8")
            raise OSError("synthetic loss after file effect")
    action = execute_action(store,lease,"plan:"+run.plan_id+":fix","write_file",
        {"path":"sales.csv","content":"amount\n10.00\n20.50\n"},tools={"write_file":Writer()},preauth_id=tools.id)
    assert action.state == "unknown"
    store.block_run(lease,RunStatus.RECOVERING,RunProblem(code="step_execution_error"))
    paused = advance_cycle(store,ticket.cycle_id,owner="observer")
    assert paused.reason_code == "action_reconciliation_required"
    with pytest.raises(ServiceError):
        local.resume_task_run(run.run_id,ResumeRunRequest(client_request_id="unsafe",expected_version=store.get_run(run.run_id).version,preauth_id=new_tools().id))
    with pytest.raises(Conflict):
        resume_cycle(store,ticket.cycle_id,request(paused))
    assert len(store.run_actions(run.run_id)) == 1 and get_cycle(store,ticket.cycle_id) == paused
    assert preauth.get(models.id).calls_used == 1


def test_changed_goal_does_not_gain_a_resume_path(factory):
    case,paused = paused_for_authorization(factory)
    store,_,task,_,_,_,_,_,_,ticket,_ = case
    store.revise(task.task_id,task.current_revision_id,RevisionSpec(request_text="新要求",objective="新目标",criteria=("新标准",)))
    with pytest.raises(Conflict):
        resume_cycle(store,ticket.cycle_id,request(paused))


def test_unknown_planning_does_not_gain_a_resume_path(factory):
    case = configured(factory)
    store,_,_,_,_,_,_,_,_,ticket,_ = case
    advance_cycle(store,ticket.cycle_id,owner="worker")
    # The default offline placeholder is deliberately not a valid failure-specific repair proposal.
    paused = advance_cycle(store,ticket.cycle_id,owner="worker")
    assert paused.reason_code == "planning_unavailable"
    with pytest.raises(Conflict):
        resume_cycle(store,ticket.cycle_id,request(paused))


def test_read_scope_cannot_resume_and_old_cycle_json_does_not_default_to_resolved(factory):
    case,paused = paused_for_authorization(factory)
    store,_,_,_,_,_,_,_,_,ticket,_ = case
    legacy = RepairCycle.model_validate_json(paused.model_dump_json(exclude={"blocked_phase","blocked_run_version","blockers"}))
    assert legacy.blocked_phase is None and legacy.blocked_run_version is None and legacy.blockers == ()
    with store._connection(write=True) as conn:
        conn.execute("UPDATE records SET data=? WHERE id=?",(legacy.model_dump_json(),ticket.cycle_id))
    with pytest.raises(Conflict):
        resume_cycle(store,ticket.cycle_id,request(legacy))
    with pytest.raises(TenantError):
        service.resume_repair_cycle(ticket.cycle_id,request(legacy),Identity("default","reader",(contract.SCOPE_READ,)))


def test_unconfigured_queued_run_still_cannot_be_recovered(factory):
    store,local,task,root_run,_,_,_,_,_,_,_ = configured(factory)
    other = store.create_run(task.task_id,task.current_revision_id,"plan-v1",plan_id=root_run.plan_id)
    with pytest.raises(ServiceError):
        local.resume_task_run(other.run_id,ResumeRunRequest(client_request_id="no-config",expected_version=other.version))
    assert store.get_run(other.run_id).status == RunStatus.QUEUED


def test_next_round_inherits_only_explicit_recovery_authority_and_keeps_round_limit(factory):
    store,local,_,_,_,old,models,failed,_,ticket,_ = configured(factory)
    class WrongModel:
        def invoke(self,payload):
            return AIMessage(content=repaired_plan(failed,content="amount\n10.00\n25.50\n").model_dump_json(),response_metadata={"apcore_offline":True})
    advance_cycle(store,ticket.cycle_id,owner="worker")
    child = advance_cycle(store,ticket.cycle_id,owner="worker",model_factory=lambda _:WrongModel())
    preauth.revoke(old.id)
    paused = advance_cycle(store,ticket.cycle_id,owner="worker")
    allowed = new_tools()
    local.resume_task_run(child.current_run_id,ResumeRunRequest(client_request_id="replace",expected_version=store.get_run(child.current_run_id).version,preauth_id=allowed.id))
    resume_cycle(store,ticket.cycle_id,request(paused))
    assert advance_cycle(store,ticket.cycle_id,owner="worker").status == "active"
    advance_cycle(store,ticket.cycle_id,owner="worker")
    class Model:
        def invoke(self,payload):
            from apcore.verification.delivery import get_delivery
            source = json.loads(payload[-1].content)["repair_evidence"]["source_delivery_id"]
            return AIMessage(content=repaired_plan(get_delivery(store,source)).model_dump_json(),response_metadata={"apcore_offline":True})
    next_run = advance_cycle(store,ticket.cycle_id,owner="worker",model_factory=lambda _:Model())
    assert store.get_run(next_run.current_run_id).execution_config.preauth_id == allowed.id
    done = advance_cycle(store,ticket.cycle_id,owner="worker")
    assert done.status == "verified" and len(done.attempts) == done.policy.max_rounds == 2
    assert preauth.get(old.id).calls_used == 1 and preauth.get(allowed.id).calls_used == 2 and preauth.get(models.id).calls_used == 2
