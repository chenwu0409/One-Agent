"""Revision changes preserve in-flight facts and fence subsequent dispatch."""
import pytest
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import TaskStore, Conflict
from apcore.tasks.orchestrator import execute_plan
from test_orchestrator import setup_plan,grant


def test_stopped_old_run_cannot_hide_inflight_effect_from_new_revision(tmp_path,monkeypatch):
    from apcore.tasks import orchestrator
    from apcore import tools
    store,task,old,root=setup_plan(tmp_path,monkeypatch,two_steps=False)
    real=orchestrator.execute_action
    observed=[]
    class ChangeDuringWrite:
        def invoke(self,args):
            result=tools.write_file.invoke(args)
            store.stop_run(old.run_id)
            revision=store.revise(task.task_id,task.current_revision_id,RevisionSpec(request_text="new requirement",objective="new",criteria=("report",)),client_request_id="change")
            run=store.create_run(task.task_id,revision.revision_id,"legacy-v1")
            with pytest.raises(Conflict,match="prior_revision_actions_unresolved"):
                store.claim_run(run.run_id,"new-worker",60)
            observed.append(run.run_id)
            return result
    def changed(*args,**kwargs):
        kwargs["tools"]={"write_file":ChangeDuringWrite()}
        return real(*args,**kwargs)
    monkeypatch.setattr(orchestrator,"execute_action",changed)
    with pytest.raises(Conflict):
        execute_plan(store,old.run_id,owner="old-worker",lease_seconds=60,workspace=root,preauth_id=grant("tool.write_file.*").id)
    assert len(observed)==1
    assert store.run_actions(old.run_id)[0].state=="succeeded"
    assert store.get_run(old.run_id).status==RunStatus.STOPPED
    assert (root/"report.txt").read_text(encoding="utf-8")=="结论：可行"
    assert store.claim_run(observed[0],"new-worker",60).run_id==observed[0]


def test_structural_impact_and_original_replay_survive_restart(tmp_path,monkeypatch):
    from apcore.tasks.change_impact import list_impacts
    from apcore.capabilities import default_registry
    from apcore.tasks.planning import PlanProposal,StepSpec,LiteralInput
    monkeypatch.setenv("AP_HOME",str(tmp_path/"home"));store=TaskStore()
    spec=RevisionSpec(request_text="keep the same instruction",objective="two outputs",criteria=("first","second"))
    task=store.create_task("two",spec)
    steps=tuple(StepSpec(id=name,objective=name,capability="write_file",acceptance_ids=("criterion-"+str(i+1),),
        inputs={"path":LiteralInput(value=name+".txt"),"content":LiteralInput(value=name)}) for i,name in enumerate(("a","b")))
    plan=store.create_plan(task.task_id,task.current_revision_id,PlanProposal(rationale="independent",steps=steps),default_registry().keys())
    changed=spec.model_copy(update={"criteria":("first changed","second")})
    new=store.revise(task.task_id,task.current_revision_id,changed,client_request_id="same")
    assert TaskStore().revise(task.task_id,task.current_revision_id,changed,client_request_id="same")==new
    views=list_impacts(TaskStore(),task.task_id);assert len(views)==1
    impact=views[0].impact
    assert impact.changed_fields==("criteria",) and impact.changed_criterion_ids==("criterion-1",)
    assert impact.affected_plans[0].plan_id==plan.plan_id and impact.affected_plans[0].step_ids==("a",)
    assert impact.checks_to_reassess==("criterion-1",)
    assert store.get_plan(plan.plan_id)==plan
    assert views[0].status=="ready_for_replanning"


def test_revision_and_impact_are_one_transaction(tmp_path,monkeypatch):
    from apcore.tasks.change_impact import list_impacts
    monkeypatch.setenv("AP_HOME",str(tmp_path/"home"));store=TaskStore()
    spec=RevisionSpec(request_text="original",objective="original",criteria=("report",));task=store.create_task("task",spec)
    original=store._put
    def fail(conn,record,kind):
        if kind=="task.revised":raise RuntimeError("simulated transaction failure")
        return original(conn,record,kind)
    monkeypatch.setattr(store,"_put",fail)
    with pytest.raises(RuntimeError):store.revise(task.task_id,task.current_revision_id,spec,client_request_id="change")
    assert store.get_task(task.task_id)==task and list_impacts(store,task.task_id)==()
    monkeypatch.setattr(store,"_put",original)
    assert store.revise(task.task_id,task.current_revision_id,spec,client_request_id="change").sequence==2
    assert len(list_impacts(store,task.task_id))==1


def test_backend_queries_share_sdk_types_scope_and_do_not_dispatch(tmp_path,monkeypatch):
    from starlette.testclient import TestClient
    from apcore.api import app
    from apcore.sdk.client import LocalClient,ApcoreClient
    from apcore.tasks.api_models import CreateTaskRequest,ReviseTaskRequest
    from apcore.tasks import service
    from apcore.tenancy import Identity
    from apcore import contract
    from apcore.service import ServiceError
    monkeypatch.setenv("AP_HOME",str(tmp_path/"home"));local=LocalClient()
    spec=RevisionSpec(request_text="old",objective="old",criteria=("report",))
    task=local.create_task(CreateTaskRequest(client_request_id="create",title="task",spec=spec))
    new=local.revise_task(task.task_id,ReviseTaskRequest(client_request_id="change",expected_revision_id=task.current_revision_id,
        spec=spec.model_copy(update={"objective":"new"})))
    with TestClient(app) as http:
        remote=ApcoreClient(base_url="http://testserver",client=http)
        views=remote.list_revision_impacts(task.task_id);assert views==local.list_revision_impacts(task.task_id)
        view=views[0];assert view.impact.to_revision_id==new.revision_id
        assert remote.get_revision_impact(task.task_id,view.impact.impact_id)==view
        assert http.get(f"/v3/tasks/wrong/revision-impacts/{view.impact.impact_id}").status_code==404
        assert http.get(f"/v3/tasks/{task.task_id}/revision-impacts/missing").status_code==404
        assert http.get("/openapi.json").json()["paths"]["/v3/tasks/{task_id}/revision-impacts/{impact_id}"]["get"]["operationId"]=="getRevisionImpact"
    other=Identity(tenant_id="other",principal="reader",scopes=frozenset({contract.SCOPE_READ}))
    with pytest.raises(ServiceError):service.get_revision_impact(task.task_id,view.impact.impact_id,other)
    assert not TaskStore().list_runs(task.task_id).items


@pytest.mark.parametrize("state",["dispatched","unknown"])
def test_unknown_old_action_blocks_new_version_even_after_stop(tmp_path,monkeypatch,state):
    from apcore.tasks.change_impact import list_impacts
    monkeypatch.setenv("AP_HOME",str(tmp_path/"home"));store=TaskStore()
    spec=RevisionSpec(request_text="old",objective="old",criteria=("report",));task=store.create_task("task",spec)
    run=store.create_run(task.task_id,task.current_revision_id,"legacy-v1");lease=store.claim_run(run.run_id,"old",60)
    action=store.prepare_action(lease,"write-once","write_file",{"path":"report.txt","content":"one"})
    store.dispatch_action(action.action_id,lease)
    if state=="unknown":store.record_receipt(action.action_id,lease,"unknown","missing:receipt")
    store.stop_run(run.run_id)
    new=store.revise(task.task_id,task.current_revision_id,spec)
    next_run=store.create_run(task.task_id,new.revision_id,"legacy-v1")
    assert list_impacts(store,task.task_id)[0].unresolved_action_refs==(action.action_id,)
    with pytest.raises(Conflict,match="prior_revision_actions_unresolved"):store.claim_run(next_run.run_id,"new",60)
    assert TaskStore().get_run(next_run.run_id).status==RunStatus.QUEUED


from test_task_continuation import setup,command


def test_new_continuation_waits_for_original_late_receipt_then_resumes_with_explicit_decision(setup,monkeypatch):
    from apcore import tools,preauth
    from apcore.execution.tools import execute_action
    from apcore.runtime_ctx import execution_workspace
    from apcore.verification.artifacts import capture
    from apcore.tasks.continuation_models import CreateContinuationRequest,ResumeContinuationRequest
    from apcore.tasks.change_impact import list_impacts
    from pathlib import Path
    import hashlib
    store,local,task,request,approval,root,model,_=setup
    old=store.create_run(task.task_id,task.current_revision_id,"legacy-v1");lease=store.claim_run(old.run_id,"old",60)
    original=store.record_receipt
    def unavailable(*args,**kwargs):raise OSError("simulated record window")
    monkeypatch.setattr(store,"record_receipt",unavailable)
    with execution_workspace(root),pytest.raises(OSError):
        execute_action(store,lease,"old-write","write_file",{"path":"report.txt","content":"old"},
            tools={"write_file":tools.write_file},preauth_id=approval.id,
            observe_files=lambda:[capture(root,"report.txt").model_dump(mode="json")])
    monkeypatch.setattr(store,"record_receipt",original)
    store.stop_run(old.run_id)
    prior=store.get_revision(task.current_revision_id)
    new=store.revise(task.task_id,task.current_revision_id,RevisionSpec(**{k:getattr(prior,k) for k in RevisionSpec.model_fields}).model_copy(update={"objective":"new report"}))
    parent=local.create_task_continuation(task.task_id,request.model_copy(update={"expected_revision_id":new.revision_id,"client_request_id":"new-revision"}))
    parent=local.enable_task_continuation(parent.continuation_id,command(parent,"enable-new"))
    assert parent.disposition=="needs_decision" and parent.reason_code=="prior_revision_actions_unresolved"
    body=ResumeContinuationRequest(client_request_id="resume-new",expected_version=parent.version,decision_ref="original receipt reconciled")
    with pytest.raises(Exception,match="prior_revision_actions_unresolved"):
        local.resume_task_continuation(parent.continuation_id,body)
    assert model.cursor==0
    action=store.run_actions(old.run_id)[0];receipt=store.path.parent/"receipts"/(action.action_id+".json")
    assert receipt.is_file() and (root/"report.txt").read_text(encoding="utf-8")=="old"
    store.record_receipt(action.action_id,lease,"succeeded",str(receipt),hashlib.sha256(receipt.read_bytes()).hexdigest())
    assert preauth.settle(action.reservation_ref,outcome="succeeded") is not None
    assert list_impacts(store,task.task_id)[0].unresolved_action_refs==()
    resumed=local.resume_task_continuation(parent.continuation_id,body)
    assert resumed.disposition=="active" and resumed.enabled and resumed.revision_id==new.revision_id
    assert model.cursor==0 and len(store.run_actions(old.run_id))==1
