from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json

import pytest
from langchain_core.messages import AIMessage
from starlette.testclient import TestClient

from apcore import contract, preauth, projects
from apcore.api import app
from apcore.sdk.client import ApcoreClient, LocalClient
from apcore.service import ServiceError
from apcore.tasks.api_models import CreateTaskRequest, CreatePlanningJobRequest, CreateRunRequest, ExecuteRunRequest
from apcore.tasks.models import RevisionSpec
from apcore.tasks.planning_jobs import create_job, get_job, list_jobs, run_job, stop_job
from apcore.tasks.store import Conflict, TaskStore
from apcore.tenancy import Identity, TenantError, tenant_scope


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    with tenant_scope("default"):
        grant = preauth.register(scope=["model.m27", "tool.write_file.*"],
            expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(), source="隔离规划演练", max_calls=10)
    client = LocalClient()
    task = client.create_task(CreateTaskRequest(client_request_id="task", title="规划",
        spec=RevisionSpec(request_text="创建报告", objective="报告", criteria=("检查实际文件",))))
    request = CreatePlanningJobRequest(client_request_id="one", expected_revision_id=task.current_revision_id,
                                       preauth_id=grant.id, model_key="m27", dry=True)
    return client, task, request, grant


def proposal():
    return json.dumps({"rationale":"本地文件方案", "options":[{"id":"simple", "approach":"直接文件工具",
        "verification_method":"独立读取实际文件", "fallback":"报告阻塞"}], "selected_option_id":"simple",
        "steps":[{"id":"write", "objective":"写报告", "capability":"write_file", "acceptance_ids":["criterion-1"],
            "inputs":{"path":{"kind":"literal", "value":"report.txt"}, "content":{"kind":"literal", "value":"报告"}},"selection":{"chosen_because":"这一步要产出的东西正好是这个能力能直接给出的"}}]})


def test_http_job_replay_never_calls_planner_twice_and_sdk_can_execute_plan(setup, tmp_path):
    client, task, request, grant = setup
    root = tmp_path / "project"
    root.mkdir()
    with tenant_scope("default"):
        project = projects.create_project(name="planning", root=str(root))
    task = client.create_task(CreateTaskRequest(client_request_id="project-task", title="演练",
        project_id=project.id, spec=RevisionSpec(request_text="生成报告", objective="报告", criteria=("检查产物",))))
    request = request.model_copy(update={"expected_revision_id":task.current_revision_id})
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        ticket = remote.create_planning_job(task.task_id, request)
        assert remote.create_planning_job(task.task_id, request) == ticket
        job = remote.get_planning_job(ticket.job_id)
        assert job.status == "proposed" and job.dry and job.plan_id
        assert client.get_planning_job(job.job_id) == job
        assert remote.list_planning_jobs(task.task_id) == (job,)
        plan = remote.get_task_plan(job.plan_id)
        assert plan.options[0].estimated_cost_cny is None
        run = remote.queue_task_run(task.task_id, CreateRunRequest(client_request_id="run",
            revision_id=task.current_revision_id, plan_id=plan.plan_id))
        result = remote.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=grant.id, dry=True))
        assert result.status.value == "ended"
        path = plan.steps[0].inputs["path"].value
        assert path.startswith("one-agent-dry-plan-") and path.endswith(".txt")
        assert "不证明业务任务完成" in (root / path).read_text(encoding="utf-8")
    with tenant_scope("default"):
        assert preauth.get(grant.id).calls_used == 2  # Exactly one fake model and one actual local write.


def test_concurrent_different_keys_cannot_start_duplicate_planning(setup):
    _, task, request, _ = setup

    def start(key):
        with tenant_scope("default"):
            try:
                return create_job(TaskStore(), task.task_id, request.model_copy(update={"client_request_id":key}))
            except Conflict:
                return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(start, ("first", "second")))
    assert len([r for r in results if r is not None]) == 1


def test_cancel_between_model_return_and_commit_prevents_plan_publication(setup, monkeypatch):
    _, task, request, _ = setup
    store = TaskStore()
    ticket, _ = create_job(store, task.task_id, request)
    actual = store.create_plan

    def cancel_before_transaction(*args, **kwargs):
        stop_job(store, ticket.job_id)
        return actual(*args, **kwargs)

    monkeypatch.setattr(store, "create_plan", cancel_before_transaction)

    class Model:
        def invoke(self, payload):
            return AIMessage(content=proposal(),response_metadata={"apcore_offline":True})

    result = run_job(store, ticket.job_id, model_factory=lambda key: Model())
    assert result.status == "canceled"
    assert store.list_plans(task.task_id) == ()


def test_crash_after_dispatch_claim_is_not_automatically_reinvoked(setup):
    _, task, request, _ = setup
    store = TaskStore()
    ticket, _ = create_job(store, task.task_id, request)
    calls = []

    class Crash(BaseException):
        pass

    class Model:
        def invoke(self, payload):
            calls.append(1)
            raise Crash()

    with pytest.raises(Crash):
        run_job(store, ticket.job_id, model_factory=lambda key: Model())
    assert get_job(store, ticket.job_id).dispatch_claimed
    assert run_job(store, ticket.job_id, model_factory=lambda key: Model()).status == "running"
    assert calls == [1]
    assert create_job(store, task.task_id, request)[1] is None
    with pytest.raises(Conflict):
        create_job(store, task.task_id, request.model_copy(update={"client_request_id":"another"}))


def test_requirement_change_after_model_call_leaves_unknown_not_old_plan(setup):
    _, task, request, _ = setup
    store = TaskStore()
    ticket, _ = create_job(store, task.task_id, request)

    class Model:
        def invoke(self, payload):
            store.revise(task.task_id, task.current_revision_id,
                         RevisionSpec(request_text="变更", objective="新目标", criteria=("新判据",)))
            return AIMessage(content=proposal(),response_metadata={"apcore_offline":True})

    assert run_job(store, ticket.job_id, model_factory=lambda key: Model()).status == "unknown"
    assert store.list_plans(task.task_id) == ()


def test_replay_precedes_changed_model_registry_and_different_request_conflicts(setup, monkeypatch):
    _, task, request, _ = setup
    store = TaskStore()
    ticket, _ = create_job(store, task.task_id, request)

    def unavailable(key):
        pytest.fail("request replay must not re-resolve model settings")

    monkeypatch.setattr("apcore.models.get_spec", unavailable)
    assert create_job(store, task.task_id, request) == (ticket, None)
    with pytest.raises(Conflict):
        create_job(store, task.task_id, request.model_copy(update={"dry":False}))


def test_job_scope_tenant_and_canceled_results_are_enforced(setup):
    client, task, request, _ = setup
    from apcore.tasks import service
    reader = Identity(tenant_id="default", principal="reader", scopes=frozenset({contract.SCOPE_READ}))
    with pytest.raises(TenantError):
        service.create_planning_job(task.task_id, request, reader)
    ticket, _ = create_job(TaskStore(), task.task_id, request)
    assert client.stop_planning_job(ticket.job_id).status == "canceled"
    assert client.stop_planning_job(ticket.job_id).status == "canceled"
    assert run_job(TaskStore(), ticket.job_id).status == "canceled"
    other = Identity(tenant_id="other", principal="reader", scopes=frozenset({contract.SCOPE_READ}))
    with pytest.raises(ServiceError) as error:
        service.get_planning_job(ticket.job_id, other)
    assert error.value.code == contract.ERROR_NOT_FOUND


def test_missing_model_authority_does_not_produce_a_plan(setup):
    client, task, request, _ = setup
    ticket = client.create_planning_job(task.task_id, request.model_copy(update={"preauth_id":"missing"}))
    assert client.get_planning_job(ticket.job_id).status == "unknown"
    assert client.list_task_plans(task.task_id) == ()



def test_crash_after_plan_commit_already_published_job_without_second_model(setup,monkeypatch):
    client,task,request,grant=setup
    store=TaskStore();ticket,_=create_job(store,task.task_id,request)
    original=store.create_plan
    calls=[]
    class Crash(BaseException): pass
    def committed_then_crash(*args,**kwargs):
        original(*args,**kwargs)
        raise Crash()
    monkeypatch.setattr(store,"create_plan",committed_then_crash)
    class Model:
        def invoke(self,payload):calls.append(1);return AIMessage(content=proposal(),response_metadata={"apcore_offline":True})
    with pytest.raises(Crash):run_job(store,ticket.job_id,model_factory=lambda _:Model())
    fresh=client.get_planning_job(ticket.job_id)
    assert fresh.status=="proposed" and fresh.plan_id
    assert TaskStore().get_plan(fresh.plan_id).task_id==task.task_id
    assert run_job(TaskStore(),ticket.job_id,model_factory=lambda _:pytest.fail("must not call again"))==fresh
    assert calls==[1] and preauth.get(grant.id).calls_used==1
    assert [e.kind for e in TaskStore().events(task.task_id)].count("planning.proposed")==1



def test_real_child_exit_after_commit_is_queryable_and_replay_safe(setup):
    import os, subprocess, sys
    client,task,request,grant=setup
    ticket,_=create_job(TaskStore(),task.task_id,request)
    code="""import os,sys
from langchain_core.messages import AIMessage
from apcore.tasks.store import TaskStore
from apcore.tasks.planning_jobs import run_job
store=TaskStore();original=store.create_plan
def commit_exit(*a,**k):
    original(*a,**k)
    os._exit(17)
store.create_plan=commit_exit
class Model:
    def invoke(self,payload):return AIMessage(content=sys.argv[2],response_metadata={"apcore_offline":True})
run_job(store,sys.argv[1],model_factory=lambda _:Model())
"""
    env={**os.environ,"PYTHONUTF8":"1"}
    child=subprocess.run([sys.executable,"-c",code,ticket.job_id,proposal()],capture_output=True,env=env,timeout=30)
    assert child.returncode==17, child.stderr.decode("utf-8",errors="replace")
    job=client.get_planning_job(ticket.job_id)
    assert job.status=="proposed" and job.plan_id
    replay="""import sys,json
from apcore.tasks.store import TaskStore
from apcore.tasks.planning_jobs import run_job
def forbidden(_):raise AssertionError('second model dispatch')
job=run_job(TaskStore(),sys.argv[1],model_factory=forbidden)
print(json.dumps({'status':job.status,'plan_id':job.plan_id}))
"""
    other=subprocess.run([sys.executable,"-c",replay,ticket.job_id],capture_output=True,env=env,timeout=30)
    assert other.returncode==0, other.stderr.decode("utf-8",errors="replace")
    assert json.loads(other.stdout.decode("utf-8").strip().splitlines()[-1])=={"status":"proposed","plan_id":job.plan_id}
    assert preauth.get(grant.id).calls_used==1


def test_atomic_publication_rolls_back_plan_job_event_and_request_on_fault(setup,monkeypatch):
    from apcore.tasks import planning_jobs
    client,task,request,grant=setup
    store=TaskStore();ticket,_=create_job(store,task.task_id,request)
    original=planning_jobs._finish_in_transaction
    class Crash(BaseException):pass
    def publish_then_fail(*args,**kwargs):
        original(*args,**kwargs)
        raise Crash()
    monkeypatch.setattr(planning_jobs,"_finish_in_transaction",publish_then_fail)
    class Model:
        def invoke(self,payload):return AIMessage(content=proposal(),response_metadata={"apcore_offline":True})
    with pytest.raises(Crash):run_job(store,ticket.job_id,model_factory=lambda _:Model())
    job=get_job(TaskStore(),ticket.job_id)
    assert job.status=="running" and job.dispatch_claimed
    assert TaskStore().list_plans(task.task_id)==()
    assert not any(e.kind in {"planning.proposed","plan.created"} for e in TaskStore().events(task.task_id))
    with TaskStore()._connection() as conn:
        assert conn.execute("SELECT count(*) FROM requests WHERE operation=? AND request_key=?",("create_plan:"+task.task_id,"planning:"+ticket.job_id)).fetchone()[0]==0
    with pytest.raises(Crash):run_job(TaskStore(),ticket.job_id,model_factory=lambda _:pytest.fail("received response must not dispatch again"))
    monkeypatch.setattr(planning_jobs,"_finish_in_transaction",original)
    from apcore.tasks.planning_jobs import reconcile_job
    assert reconcile_job(TaskStore(),ticket.job_id).status=="proposed"



def test_known_committed_plan_survives_late_return_error(setup,monkeypatch):
    client,task,request,grant=setup
    store=TaskStore();ticket,_=create_job(store,task.task_id,request)
    original=store.create_plan
    def commit_then_fail(*args,**kwargs):
        original(*args,**kwargs)
        raise OSError("synthetic lost return")
    monkeypatch.setattr(store,"create_plan",commit_then_fail)
    class Model:
        def invoke(self,payload):return AIMessage(content=proposal(),response_metadata={"apcore_offline":True})
    result=run_job(store,ticket.job_id,model_factory=lambda _:Model())
    assert result.status=="proposed" and result.plan_id
    assert client.get_planning_job(ticket.job_id)==result
    assert preauth.get(grant.id).calls_used==1



def legacy_committed_window(task,request,monkeypatch):
    from apcore.tasks import planning_jobs
    store=TaskStore();ticket,_=create_job(store,task.task_id,request)
    with monkeypatch.context() as patch:
        # Emulate the old process exit window: commit Plan/request, without publishing Job.
        patch.setattr(planning_jobs,"_finish_in_transaction",lambda store,conn,job_id,result:planning_jobs._get(conn,job_id))
        class Model:
            def invoke(self,payload):return AIMessage(content=proposal(),response_metadata={"apcore_offline":True})
        assert run_job(store,ticket.job_id,model_factory=lambda _:Model()).status=="running"
    assert len(store.list_plans(task.task_id))==1
    with store._connection(write=True) as conn:
        conn.execute("DELETE FROM records WHERE kind='ProposalAttempt' AND task_id=?",(task.task_id,))  # emulate old release without any journal
    return ticket,store.list_plans(task.task_id)[0]


def test_public_replay_reconciles_old_committed_plan_without_model(setup,monkeypatch):
    client,task,request,grant=setup
    ticket,plan=legacy_committed_window(task,request,monkeypatch)
    assert client.get_planning_job(ticket.job_id).status=="running"  # GET stays read only.
    assert client.create_planning_job(task.task_id,request)==ticket
    job=client.get_planning_job(ticket.job_id)
    assert job.status=="proposed" and job.plan_id==plan.plan_id
    assert client.create_planning_job(task.task_id,request)==ticket
    assert preauth.get(grant.id).calls_used==1
    assert [e.kind for e in TaskStore().events(task.task_id)].count("planning.proposed")==1


def test_replay_without_committed_plan_keeps_the_job_running(setup,monkeypatch):
    client,task,request,grant=setup
    store=TaskStore();ticket,_=create_job(store,task.task_id,request)

    class Crash(BaseException):
        pass

    class Model:
        def invoke(self,payload):
            raise Crash()

    with pytest.raises(Crash):
        run_job(store,ticket.job_id,model_factory=lambda key:Model())
    used=preauth.get(grant.id).calls_used
    assert client.get_planning_job(ticket.job_id).status=="running"
    assert client.create_planning_job(task.task_id,request)==ticket
    job=client.get_planning_job(ticket.job_id)
    assert job.status=="running" and job.plan_id is None
    assert preauth.get(grant.id).calls_used==used  # No second dispatch, no budget use.
    assert not any(e.kind=="planning.proposed" for e in TaskStore().events(task.task_id))


def test_contradictory_committed_evidence_is_reported_as_conflict(setup,monkeypatch):
    client,task,request,grant=setup
    ticket,plan=legacy_committed_window(task,request,monkeypatch)
    with TaskStore()._connection(write=True) as conn:
        row=conn.execute("SELECT request_json FROM requests WHERE operation=? AND request_key=?",
                         ("create_plan:"+task.task_id,"planning:"+ticket.job_id)).fetchone()
        fingerprint=json.loads(row[0])
        conn.execute("UPDATE requests SET request_json=? WHERE operation=? AND request_key=?",
                     (json.dumps([fingerprint[0]+"-tampered",fingerprint[1]]),
                      "create_plan:"+task.task_id,"planning:"+ticket.job_id))
    with TestClient(app) as http:
        response=http.post(f"/v3/tasks/{task.task_id}/planning-jobs",json=request.model_dump(mode="json"))
        assert response.status_code==409
    job=client.get_planning_job(ticket.job_id)
    assert job.status=="running" and job.plan_id is None
    assert not any(e.kind=="planning.proposed" for e in TaskStore().events(task.task_id))


def test_canceled_job_is_never_reconciled(setup,monkeypatch):
    client,task,request,grant=setup
    ticket,plan=legacy_committed_window(task,request,monkeypatch)
    assert client.stop_planning_job(ticket.job_id).status=="canceled"
    assert client.create_planning_job(task.task_id,request)==ticket
    job=client.get_planning_job(ticket.job_id)
    assert job.status=="canceled" and job.plan_id is None
    assert not any(e.kind=="planning.proposed" for e in TaskStore().events(task.task_id))


def test_concurrent_replays_reconcile_only_once(setup,monkeypatch):
    client,task,request,grant=setup
    ticket,plan=legacy_committed_window(task,request,monkeypatch)

    def replay(_):
        try:
            return client.create_planning_job(task.task_id,request)
        except Conflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(replay,("first","second")))
    assert results==[ticket,ticket]
    job=client.get_planning_job(ticket.job_id)
    assert job.status=="proposed" and job.plan_id==plan.plan_id
    assert [e.kind for e in TaskStore().events(task.task_id)].count("planning.proposed")==1
    assert preauth.get(grant.id).calls_used==1


def test_stale_revision_replay_restores_the_historical_fact(setup,monkeypatch):
    client,task,request,grant=setup
    ticket,plan=legacy_committed_window(task,request,monkeypatch)
    TaskStore().revise(task.task_id,task.current_revision_id,
                       RevisionSpec(request_text="后续修订",objective="新目标",criteria=("新判据",)))
    assert client.create_planning_job(task.task_id,request)==ticket
    job=client.get_planning_job(ticket.job_id)
    assert job.status=="proposed" and job.plan_id==plan.plan_id
    recorded=TaskStore().get_plan(job.plan_id)
    assert recorded.revision_id==ticket.revision_id  # The restored fact stays on its own revision.
    assert preauth.get(grant.id).calls_used==1


def test_repeated_internal_run_reconciles_without_a_second_model_call(setup,monkeypatch):
    client,task,request,grant=setup
    ticket,plan=legacy_committed_window(task,request,monkeypatch)
    job=run_job(TaskStore(),ticket.job_id,model_factory=lambda key:pytest.fail("must not dispatch again"))
    assert job.status=="proposed" and job.plan_id==plan.plan_id
    assert client.get_planning_job(ticket.job_id)==job
    assert [e.kind for e in TaskStore().events(task.task_id)].count("planning.proposed")==1
    assert preauth.get(grant.id).calls_used==1


@pytest.mark.parametrize("location", ("request", "response", "plan"))
def test_reconciliation_does_not_equate_json_boolean_and_integer(setup,monkeypatch,location):
    import sys
    client,task,request,grant=setup
    payload=json.loads(proposal())
    # 条件事实必须是依赖祖先的精确键，写入步骤因此依赖一个读取步骤。
    payload["steps"].insert(0,{"id":"read","objective":"读源文件","capability":"read_file",
        "acceptance_ids":["criterion-1"],"inputs":{"path":{"kind":"literal","value":"source.txt"}},"selection":{"chosen_because":"先读来源文件再写报告"}})
    payload["steps"][1]["depends_on"]=["read"]
    payload["steps"][1]["condition"]={"fact":"read.succeeded","equals":True}
    monkeypatch.setattr(sys.modules[__name__],"proposal",lambda:json.dumps(payload))
    ticket,plan=legacy_committed_window(task,request,monkeypatch)
    assert type(plan.steps[1].condition.equals) is bool
    with TaskStore()._connection(write=True) as conn:
        operation,key="create_plan:"+task.task_id,"planning:"+ticket.job_id
        if location=="plan":
            data=json.loads(conn.execute("SELECT data FROM plans WHERE plan_id=?",(plan.plan_id,)).fetchone()[0])
            data["steps"][1]["condition"]["equals"]=1
            conn.execute("UPDATE plans SET data=? WHERE plan_id=?",(json.dumps(data),plan.plan_id))
        else:
            column="request_json" if location=="request" else "response_json"
            data=json.loads(conn.execute(f"SELECT {column} FROM requests WHERE operation=? AND request_key=?",(operation,key)).fetchone()[0])
            content=data[1] if location=="request" else data
            content["steps"][1]["condition"]["equals"]=1
            conn.execute(f"UPDATE requests SET {column}=? WHERE operation=? AND request_key=?",(json.dumps(data),operation,key))
    with pytest.raises(ServiceError) as error:
        client.create_planning_job(task.task_id,request)
    assert error.value.code==contract.ERROR_CONFLICT
    assert client.get_planning_job(ticket.job_id).status=="running"
    assert not any(e.kind=="planning.proposed" for e in TaskStore().events(task.task_id))
    assert preauth.get(grant.id).calls_used==1


@pytest.mark.parametrize("damage", ("invalid_request", "invalid_response", "missing_plan", "wrong_owner", "changed_plan"))
def test_damaged_committed_evidence_does_not_publish_a_job(setup,monkeypatch,damage):
    client,task,request,grant=setup
    ticket,plan=legacy_committed_window(task,request,monkeypatch)
    with TaskStore()._connection(write=True) as conn:
        operation,key="create_plan:"+task.task_id,"planning:"+ticket.job_id
        if damage in {"invalid_request", "invalid_response"}:
            column="request_json" if damage=="invalid_request" else "response_json"
            conn.execute(f"UPDATE requests SET {column}=? WHERE operation=? AND request_key=?",("not JSON",operation,key))
        elif damage=="missing_plan":
            conn.execute("DELETE FROM plans WHERE plan_id=?",(plan.plan_id,))
        elif damage=="wrong_owner":
            conn.execute("UPDATE plans SET task_id=? WHERE plan_id=?",("another-task",plan.plan_id))
        else:
            changed=plan.model_copy(update={"rationale":"contradictory stored plan"})
            conn.execute("UPDATE plans SET data=? WHERE plan_id=?",(changed.model_dump_json(),plan.plan_id))
    with TestClient(app) as http:
        response=http.post(f"/v3/tasks/{task.task_id}/planning-jobs",json=request.model_dump(mode="json"))
        assert response.status_code==409
    assert client.get_planning_job(ticket.job_id).status=="running"
    assert not any(e.kind=="planning.proposed" for e in TaskStore().events(task.task_id))
    assert preauth.get(grant.id).calls_used==1


def test_reconcile_rejects_another_tenant_store(setup,monkeypatch):
    from apcore.tasks.planning_jobs import reconcile_job
    client,task,request,grant=setup
    ticket,plan=legacy_committed_window(task,request,monkeypatch)
    store=TaskStore()
    with tenant_scope("other"):
        with pytest.raises(ValueError,match="outside current tenant"):
            reconcile_job(store,ticket.job_id)
    assert client.get_planning_job(ticket.job_id).status=="running"


def test_transaction_replay_reconciles_and_rolls_back_on_failed_event(setup,monkeypatch):
    from apcore.tasks import planning_jobs
    client,task,request,grant=setup
    ticket,plan=legacy_committed_window(task,request,monkeypatch)
    store=TaskStore()
    def unavailable(*args):
        raise OSError("synthetic event failure")
    with monkeypatch.context() as patch:
        patch.setattr(planning_jobs,"_event",unavailable)
        with pytest.raises(OSError):
            planning_jobs.reconcile_job(store,ticket.job_id)
    assert client.get_planning_job(ticket.job_id).status=="running"
    with store._connection(write=True) as conn:
        assert planning_jobs._create_job(store,conn,task.task_id,request)==(ticket,None)
    assert client.get_planning_job(ticket.job_id).plan_id==plan.plan_id
    assert [e.kind for e in store.events(task.task_id)].count("planning.proposed")==1
    assert preauth.get(grant.id).calls_used==1


@pytest.mark.parametrize("valid",[False,True])
def test_single_normal_plan_keeps_response_without_adding_retry(setup,valid):
    from apcore.fake import ScriptedChatModel
    from apcore.tasks.proposal_attempts import _attempts
    _,task,request,_=setup;store=TaskStore();ticket,_=create_job(store,task.task_id,request)
    raw=proposal() if valid else "private invalid response"
    model=ScriptedChatModel(script=[AIMessage(content=raw,usage_metadata={"input_tokens":4,"output_tokens":4,"total_tokens":8})])
    result=run_job(store,ticket.job_id,model_factory=lambda _:model)
    with store._connection() as conn:attempts=_attempts(conn,result)
    assert len(attempts)==1 and attempts[0].response_text==raw
    assert attempts[0].status==("admitted" if valid else "invalid")
    assert run_job(store,ticket.job_id,model_factory=lambda _:pytest.fail("single job redispatched"))==result
    assert model.cursor==1 and "proposal_recovery" not in result.model_dump(mode="json")


def test_single_normal_received_response_reconciles_without_model(setup,monkeypatch):
    from apcore.fake import ScriptedChatModel
    from apcore.tasks.proposal_attempts import PlanningAdapter
    from apcore.tasks.planning_jobs import reconcile_job
    _,task,request,_=setup;store=TaskStore();ticket,_=create_job(store,task.task_id,request)
    model=ScriptedChatModel(script=[AIMessage(content=proposal(),usage_metadata={"input_tokens":4,"output_tokens":4,"total_tokens":8})])
    class Crash(BaseException):pass
    with monkeypatch.context() as patch:
        patch.setattr(PlanningAdapter,"admit",lambda *a:(_ for _ in ()).throw(Crash()))
        with pytest.raises(Crash):run_job(store,ticket.job_id,model_factory=lambda _:model)
    result=reconcile_job(TaskStore(),ticket.job_id)
    assert result.status=="proposed" and model.cursor==1


def test_internal_legacy_reconciliation_precedes_current_revision_context(setup,monkeypatch):
    client,task,request,grant=setup
    ticket,plan=legacy_committed_window(task,request,monkeypatch)
    TaskStore().revise(task.task_id,task.current_revision_id,RevisionSpec(request_text="later revision",objective="later",criteria=("new",)))
    result=run_job(TaskStore(),ticket.job_id,model_factory=lambda _:pytest.fail("legacy response missing cannot dispatch"))
    assert result.status=="proposed" and result.plan_id==plan.plan_id
    assert preauth.get(grant.id).calls_used==1
