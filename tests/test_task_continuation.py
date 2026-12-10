from m2_test_support import deny_real_network
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Event
import json

import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError
from starlette.testclient import TestClient

from apcore import preauth, projects, tools
from apcore.api import app
from apcore.criteria import ArtifactRequirement, TextContains
from apcore.fake import ScriptedChatModel
from apcore.sdk.client import LocalClient, ApcoreClient
from apcore.tasks.api_models import CreateTaskRequest
from apcore.tasks.continuation import (create_continuation, enable_continuation, advance_continuation,
    get_continuation, stop_continuation, assert_owned_dispatch)
from apcore.tasks.continuation_models import ContinuationPolicy, CreateContinuationRequest, ContinuationCommand
from apcore.tasks.models import RevisionSpec
from apcore.tasks.store import Conflict, TaskStore
from apcore.tenancy import tenant_scope


def command(item, key="next"):
    return ContinuationCommand(client_request_id=key,expected_version=item.version)


@pytest.fixture
def setup(tmp_path,monkeypatch):
    monkeypatch.setenv("AP_HOME",str(tmp_path/"private"))
    monkeypatch.setenv("AP_MAEF_OFFLINE","1")
    root=tmp_path/"project";root.mkdir()
    project=projects.create_project(name="delegation",root=str(root))
    grant=preauth.register(scope=["model.m27","tool.write_file.*"],max_calls=20,
        source="Synthetic local continuation test",expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
    local=LocalClient()
    task=local.create_task(CreateTaskRequest(client_request_id="create",title="delegated report",project_id=project.id,
        spec=RevisionSpec(request_text="Deliver a verified local report",objective="Report",criteria=("Exact required content",),
            required_checks=(ArtifactRequirement(path="report.txt",criterion=TextContains(id="criterion-1",text="verified-content")),))))
    policy=ContinuationPolicy(planning_model_key="m27",planning_grant_ref=grant.id,execution_grant_ref=grant.id,
        allowed_capabilities=("write_file@v1",),source_ids=(),read_paths=(),write_paths=("report.txt",),dry=False)
    request=CreateContinuationRequest(client_request_id="delegate",expected_revision_id=task.current_revision_id,policy=policy)
    proposal={"rationale":"Write actual content, then independently check", "options":[{"id":"simple","approach":"Use authorized file tool","verification_method":"Read actual file with original check","fallback":"Stop and report missing proof"}],"selected_option_id":"simple", "steps":[{"id":"write","objective":"Write report",
        "capability":"write_file","acceptance_ids":["criterion-1"],"inputs":{"path":{"kind":"literal","value":"report.txt"},
        "content":{"kind":"literal","value":"verified-content"}},"selection":{"chosen_because":"这一步要产出的东西正好是这个能力能直接给出的"}}]}
    model=ScriptedChatModel(script=[AIMessage(content=json.dumps(proposal),response_metadata={"apcore_offline":True})])
    monkeypatch.setattr("apcore.models.build_chat_model",lambda key:model)
    return TaskStore(),local,task,request,grant,root,model,proposal


def begin(setup):
    store,local,task,request,*_=setup
    item=local.create_task_continuation(task.task_id,request)
    return local.enable_task_continuation(item.continuation_id,command(item,"enable"))


def advance(store,item,model,key="next"):
    return advance_continuation(store,item.continuation_id,command(item,key),owner="worker-test",model_factory=lambda _:model)


def test_create_query_and_replay_do_not_dispatch_and_share_sdk_schema(setup):
    store,local,task,request,grant,root,model,_=setup
    with TestClient(app) as http:
        remote=ApcoreClient(base_url="http://testserver",client=http)
        item=remote.create_task_continuation(task.task_id,request)
        assert not item.enabled and not item.planning_job_id
        assert remote.create_task_continuation(task.task_id,request)==item
        assert local.get_task_continuation(item.continuation_id)==item
        assert remote.list_task_continuations(task.task_id)==(item,)
        assert not root.joinpath("report.txt").exists() and model.cursor==0
        assert preauth.get(grant.id).calls_used==0
        data=request.model_dump(mode="json");data["workspace"]="C:/"
        assert http.post(f"/v3/tasks/{task.task_id}/continuations",json=data).status_code==422
        assert http.get("/v3/continuations/absent").status_code==404
        assert http.get("/openapi.json").json()["paths"]["/v3/continuations/{continuation_id}/enable"]["post"]["operationId"]=="enableTaskContinuation"


def test_http_and_worker_own_actual_planning_execution_verification_delivery(setup):
    from apcore.tasks.worker import run_supervision_cycle
    store,local,task,request,grant,root,model,_=setup
    with TestClient(app) as http:
        remote=ApcoreClient(base_url="http://testserver",client=http)
        item=remote.create_task_continuation(task.task_id,request)
        item=remote.enable_task_continuation(item.continuation_id,command(item,"enable"))
        for _ in range(10):
            cycle=run_supervision_cycle(TaskStore(),owner="restarted-worker",limit=1)
            assert not cycle.errors
            item=remote.get_task_continuation(item.continuation_id)
            if item.disposition!="active":break
        assert item.disposition=="closed",item
        assert item.reason_code=="delivery_recorded"
        assert root.joinpath("report.txt").read_text(encoding="utf-8")=="verified-content"
        delivery=local.get_task_delivery(item.delivery_id)
        assert delivery.run_id==item.run_id and delivery.revision_id==task.current_revision_id
        assert all(check.verdict=="passed" for check in delivery.checks)
        assert local.get_delivery_acceptance(delivery.delivery_id) is None
        assert len(store.run_actions(item.run_id))==1 and model.cursor==1
        assert preauth.get(grant.id).calls_used==2


def test_same_command_replay_is_not_a_new_stage(setup):
    store,local,task,request,grant,root,model,_=setup
    item=begin(setup);body=command(item,"create-owned-job")
    result=advance_continuation(store,item.continuation_id,body,owner="w",model_factory=lambda _:model)
    assert result.planning_job_id and model.cursor==0
    replay=advance_continuation(store,item.continuation_id,body,owner="other",model_factory=lambda _:model)
    assert replay.lease_owner=="w"  # Original claim receipt, read latest separately.
    assert local.get_task_continuation(item.continuation_id)==result and model.cursor==0


def test_new_create_key_cannot_reset_policy_or_budget(setup):
    store,local,task,request,grant,root,model,_=setup
    item=begin(setup)
    another=CreateContinuationRequest.model_validate({**request.model_dump(),"client_request_id":"another"})
    assert create_continuation(store,task.task_id,another,actor="local").continuation_id==item.continuation_id
    changed=another.model_dump();changed["policy"]["max_plan_generations"]=2
    with pytest.raises(Conflict):create_continuation(store,task.task_id,CreateContinuationRequest.model_validate(changed),actor="local")
    assert preauth.get(grant.id).calls_used==0


def test_out_of_scope_model_plan_never_writes(setup):
    store,local,task,request,grant,root,model,proposal=setup
    proposal["steps"][0]["inputs"]["path"]["value"]="not-approved.txt"
    model=ScriptedChatModel(script=[AIMessage(content=json.dumps(proposal),response_metadata={"apcore_offline":True})])
    item=begin(setup)
    for n in range(3):item=advance(store,item,model,str(n))
    assert item.disposition=="needs_decision" and item.run_id is None
    assert item.reason_code=="plan_file_scope_changed"
    assert not root.joinpath("not-approved.txt").exists() and not root.joinpath("report.txt").exists()
    assert preauth.get(grant.id).calls_used==1


def test_actual_gateway_rechecks_path_and_grant_even_after_plan_admission(setup):
    from apcore.execution.tools import execute_action
    store,local,task,request,grant,root,model,_=setup
    item=begin(setup)
    for n in range(3):item=advance(store,item,model,str(n))
    lease=store.claim_run(item.run_id,"actual-gateway",300)
    with pytest.raises(Conflict):
        execute_action(store,lease,"invalid-path","write_file",{"path":"outside.txt","content":"no"},tools={"write_file":tools.write_file},preauth_id=grant.id)
    with pytest.raises(Conflict):
        execute_action(store,lease,"invalid-grant","write_file",{"path":"report.txt","content":"no"},tools={"write_file":tools.write_file},preauth_id="other")
    assert not root.joinpath("outside.txt").exists() and not root.joinpath("report.txt").exists()
    assert store.run_actions(item.run_id)==()


def test_stop_then_original_model_entry_never_dispatches(setup):
    from apcore.tasks.planning_jobs import run_job,get_job
    store,local,task,request,grant,root,model,_=setup
    item=advance(store,begin(setup),model)
    stopped=stop_continuation(store,item.continuation_id,command(item,"stop"))
    assert stopped.disposition=="stopped"
    assert run_job(store,item.planning_job_id,model_factory=lambda _:model).status=="canceled"
    assert model.cursor==0 and preauth.get(grant.id).calls_used==0
    with pytest.raises(Conflict):enable_continuation(store,item.continuation_id,command(stopped,"reenable"))


def test_stopped_owned_run_cannot_use_public_gateway(setup):
    store,local,task,request,grant,root,model,_=setup
    item=begin(setup)
    for n in range(3):item=advance(store,item,model,str(n))
    stopped=stop_continuation(store,item.continuation_id,command(item,"stop"))
    with pytest.raises(Conflict):assert_owned_dispatch(store,"run",item.run_id,tool="write_file",args={"path":"report.txt"},preauth_id=grant.id)
    assert store.get_run(item.run_id).status.value=="stopped" and not root.joinpath("report.txt").exists()


def test_two_workers_only_one_can_enter_the_model_phase(setup,monkeypatch):
    import apcore.tasks.planning_jobs as jobs
    store,local,task,request,grant,root,model,_=setup
    item=advance(store,begin(setup),model)
    entered,release=Event(),Event();original=jobs.run_job
    def delayed(*args,**kwargs):
        entered.set();assert release.wait(20)
        return original(*args,**kwargs)
    monkeypatch.setattr(jobs,"run_job",delayed)
    def run():
        with tenant_scope("default"):return advance(TaskStore(),item,model,"first")
    with ThreadPoolExecutor(max_workers=2) as pool:
        future=pool.submit(run);assert entered.wait(20)
        current=get_continuation(store,item.continuation_id)
        with pytest.raises(Conflict):advance(store,current,model,"second")
        release.set();result=future.result()
    assert model.cursor==1 and result.disposition=="active"


def test_unknown_claimed_model_is_not_reissued_after_lease_recovery(setup):
    from apcore.tasks.planning_jobs import get_job
    store,local,task,request,grant,root,model,_=setup
    item=advance(store,begin(setup),model)
    # A real claimed journal window, without any received response.
    from apcore.tasks.proposal_attempts import PlanningAdapter
    from apcore.tasks import proposal_runtime as runtime
    adapter=PlanningAdapter();owner=adapter.read(store,item.planning_job_id);context=adapter.context(store,owner)
    with store._connection(write=True) as conn:
        owner=adapter.claim(store,conn,owner)
        attempt=runtime._ready(store,owner,1,context)
        runtime._put(store,conn,runtime._changed(attempt,status="claimed",claimed_at=store._now(),detail="dispatch_claimed"))
    item=advance(TaskStore(),item,model,"recover")
    assert item.disposition=="needs_decision" and item.reason_code=="planning_result_pending"
    assert get_job(store,item.planning_job_id).status=="running" and model.cursor==0


def test_revision_change_and_revocation_prevent_new_model_call(setup):
    store,local,task,request,grant,root,model,_=setup
    item=advance(store,begin(setup),model)
    store.revise(task.task_id,task.current_revision_id,RevisionSpec(request_text="Changed",objective="Other",criteria=("Other",)),client_request_id="change")
    item=advance(store,item,model,"after-change")
    assert item.disposition=="needs_decision" and item.reason_code=="requirements_changed"
    assert model.cursor==0


@pytest.mark.parametrize("value", [True,"2",0,4])
def test_strict_limits(value,setup):
    values=setup[3].policy.model_dump();values["max_plan_generations"]=value
    with pytest.raises(ValidationError):ContinuationPolicy.model_validate(values)


@pytest.mark.parametrize("path", ["../outside","/absolute","C:/outside","folder/../file","a//b"])
def test_explicit_relative_scope(path,setup):
    values=setup[3].policy.model_dump();values["write_paths"]=[path]
    with pytest.raises(ValidationError):ContinuationPolicy.model_validate(values)


def test_source_disclosure_must_cover_the_actual_planner_payload(setup):
    from apcore.tasks.models import SourceRef
    store,local,task,request,grant,root,model,_=setup
    original=store.get_revision(task.current_revision_id)
    revised=store.revise(task.task_id,task.current_revision_id,RevisionSpec.model_validate({**original.model_dump(exclude={"revision_id","task_id","sequence","supersedes_revision_id","created_at"}),
        "source_refs":[SourceRef(source_id="private-source",location="notes.txt",excerpt="Synthetic notes").model_dump()]}),client_request_id="new-source")
    request=CreateContinuationRequest.model_validate({**request.model_dump(),"expected_revision_id":revised.revision_id})
    item=create_continuation(store,task.task_id,request,actor="local")
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    assert item.disposition=="needs_decision" and item.reason_code=="source_disclosure_mismatch"
    assert model.cursor==0


def test_revoke_before_paid_phase_and_read_permission_only(setup):
    from apcore.tasks import service
    from apcore.tenancy import Identity, TenantError
    from apcore import contract
    store,local,task,request,grant,root,model,_=setup
    item=advance(store,begin(setup),model)
    # 带人批准权限的读身份（工作台与多身份包·第一包起：同租户内默认仅创建者可见）
    reader=Identity(tenant_id="default",principal="reader",scopes=frozenset({contract.SCOPE_READ,contract.SCOPE_APPROVE}))
    assert service.get_continuation(item.continuation_id,reader).planning_job_id==item.planning_job_id
    with pytest.raises(TenantError):service.advance_continuation(item.continuation_id,command(item),reader)
    preauth.revoke(grant.id)
    item=advance(store,item,model,"after-revoke")
    assert item.disposition=="needs_decision" and item.reason_code=="authorization_unavailable"
    assert model.cursor==0


def test_true_subprocess_resumes_original_proposed_plan_without_model_call(setup):
    import os, subprocess, sys
    store,local,task,request,grant,root,model,_=setup
    item=begin(setup)
    for n in range(2):item=advance(store,item,model,str(n))
    code="""
import json,socket,sys
from apcore.sdk.client import LocalClient
from apcore.tasks.worker import run_supervision_cycle
from apcore.tasks.store import TaskStore
def no_network(*args,**kwargs):raise AssertionError('No network allowed in continuation recovery')
socket.socket=no_network
client=LocalClient()
for n in range(6):
 report=run_supervision_cycle(TaskStore(),owner='fresh-process',limit=1)
 assert not report.errors, report
 item=client.get_task_continuation(sys.argv[1])
 if item.disposition!='active':break
print(json.dumps({'id':item.continuation_id,'disposition':item.disposition,'run_id':item.run_id,'delivery_id':item.delivery_id}))
"""
    child=subprocess.run([sys.executable,"-c",code,item.continuation_id],capture_output=True,text=True,timeout=60,env=dict(os.environ))
    assert child.returncode==0,child.stderr
    actual=json.loads(child.stdout)
    assert actual["id"]==item.continuation_id and actual["disposition"]=="closed"
    assert model.cursor==1 and preauth.get(grant.id).calls_used==2
    assert root.joinpath("report.txt").read_text(encoding="utf-8")=="verified-content"


def test_stage_object_and_owner_reference_roll_back_together(setup,monkeypatch):
    import apcore.tasks.continuation as continuation
    store,local,task,request,grant,root,model,_=setup
    item=begin(setup);original=continuation._update
    def fail_registration(store,conn,item,**changes):
        if "planning_job_id" in changes:raise OSError("synthetic crash before owner reference")
        return original(store,conn,item,**changes)
    monkeypatch.setattr(continuation,"_update",fail_registration)
    item=advance(store,item,model)
    assert item.disposition=="needs_decision" and item.planning_job_id is None
    with store._connection() as conn:assert conn.execute("SELECT COUNT(*) FROM planning_jobs").fetchone()[0]==0
    assert preauth.get(grant.id).calls_used==0 and model.cursor==0


def test_unknown_model_is_a_public_input_error(setup):
    store,local,task,request,grant,root,model,_=setup
    data=request.model_dump(mode="json");data["policy"]["planning_model_key"]="unregistered-model"
    with TestClient(app) as http:
        assert http.post(f"/v3/tasks/{task.task_id}/continuations",json=data).status_code==422
    assert model.cursor==0


def test_new_revision_cannot_reset_automatic_planning_quota(setup):
    store,local,task,request,grant,root,model,_=setup
    values=request.model_dump();values["policy"]["max_plan_generations"]=1
    first=create_continuation(store,task.task_id,CreateContinuationRequest.model_validate(values),actor="local")
    first=enable_continuation(store,first.continuation_id,command(first,"enable"))
    for n in range(2):first=advance(store,first,model,str(n))
    revision=store.get_revision(task.current_revision_id)
    revised=store.revise(task.task_id,task.current_revision_id,RevisionSpec.model_validate(revision.model_dump(
        exclude={"revision_id","task_id","sequence","supersedes_revision_id","created_at"})),client_request_id="reword")
    values=request.model_dump();values["expected_revision_id"]=revised.revision_id;values["client_request_id"]="new-revision"
    second=create_continuation(store,task.task_id,CreateContinuationRequest.model_validate(values),actor="local")
    second=enable_continuation(store,second.continuation_id,command(second,"enable"))
    second=advance(store,second,model,"create-new-job")
    second=advance(store,second,model,"cannot-reset")
    assert second.disposition=="needs_decision" and second.reason_code=="planning_generation_limit"
    assert model.cursor==1 and preauth.get(grant.id).calls_used==1


def test_original_create_receipt_replays_after_model_availability_changes(setup,monkeypatch):
    store,local,task,request,grant,root,model,_=setup
    item=create_continuation(store,task.task_id,request,actor="local")
    def unavailable(key):raise KeyError(key)
    monkeypatch.setattr("apcore.models.get_spec",unavailable)
    assert create_continuation(store,task.task_id,request,actor="local")==item
    assert model.cursor==0 and preauth.get(grant.id).calls_used==0


def test_removed_model_stops_instead_of_infinite_unclaimed_planning(setup,monkeypatch):
    store,local,task,request,grant,root,model,_=setup
    item=advance(store,begin(setup),model)
    def unavailable(key):raise KeyError(key)
    monkeypatch.setattr("apcore.models.get_spec",unavailable)
    item=advance(store,item,model,"removed-model")
    assert item.disposition=="needs_decision" and item.reason_code=="planning_model_unavailable"
    assert model.cursor==0 and preauth.get(grant.id).calls_used==0


def test_known_not_dispatched_planning_cannot_spin_forever(setup,monkeypatch):
    import apcore.tasks.planning_jobs as jobs
    store,local,task,request,grant,root,model,_=setup
    item=advance(store,begin(setup),model)
    monkeypatch.setattr(jobs,"run_job",lambda store,job_id,**kwargs:jobs.get_job(store,job_id))
    item=advance(store,item,model,"not-dispatched")
    assert item.disposition=="needs_decision" and item.reason_code=="planning_not_dispatched"
    assert model.cursor==0 and preauth.get(grant.id).calls_used==0
