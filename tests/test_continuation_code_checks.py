"""Product orchestration with explicit synthetic isolated-check responses, not OS evidence."""
from m2_test_support import deny_real_network
import base64,json
from datetime import datetime,timedelta,timezone
import pytest
from langchain_core.messages import AIMessage
from starlette.testclient import TestClient
from apcore import preauth
from apcore.api import app
from apcore.sdk.client import ApcoreClient
from apcore.code_check_contracts import IsolatedProjectCheck
from apcore.criteria import ArtifactRequirement
from apcore.tasks.api_models import CreateTaskRequest
from apcore.tasks.models import RevisionSpec
from apcore.tasks.continuation_models import CreateContinuationRequest
from apcore.tasks.continuation import get_continuation,stop_continuation
from apcore.tasks.worker import run_supervision_cycle
from apcore.tasks.repair import get_cycle
from apcore.tasks.store import TaskStore,Conflict
from apcore.verification import code_jobs
from apcore.verification.delivery import get_delivery
from apcore.verification.check_dispatch import CheckDispatchBinding
from test_task_continuation import setup,command
from test_code_check_jobs import fake_capture


class CodeModel:
    apcore_offline=True
    def __init__(self,proposal):self.proposal=proposal;self.plans=[]
    def bind(self,**kwargs):return self
    def invoke(self,messages,**kwargs):
        payload=json.loads(messages[-1].content);self.plans.append(payload)
        proposal=json.loads(json.dumps(self.proposal));step=proposal["steps"][0]
        step["inputs"]["path"]["value"]="discount.py"
        step["inputs"]["content"]["value"]="def discounted_total(a,p): return '0.00'\n"
        if payload.get("repair_evidence"):
            evidence=payload["repair_evidence"]
            proposal["repair"]={"source_delivery_id":evidence["source_delivery_id"],
                "failed_criterion_ids":sorted({item["criterion_id"] for item in evidence["failures"]}),
                "cause_hypothesis":"Rounding was omitted from generated arithmetic", "strategy_change":"Use Decimal and explicit cent rounding"}
            step["inputs"]["content"]["value"]=("from decimal import Decimal, ROUND_HALF_UP\n"
                "def discounted_total(amount,discount_percent):\n"
                "    return format((Decimal(amount)*(1-Decimal(discount_percent)/100)).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP),'f')\n")
        return AIMessage(content=json.dumps(proposal),response_metadata={"apcore_offline":True})


def code_state(setup,monkeypatch,*,dispatch_limit=2,unknown=False,editable=False):
    store,local,old,request,planning,root,_,proposal=setup
    task=local.create_task(CreateTaskRequest(client_request_id="code-task",title="code repair",project_id=old.project_id,
        spec=RevisionSpec(request_text="Correct cent rounding",objective="Discount cents",criteria=("Five independent behavior checks",),
            required_checks=(ArtifactRequirement(path="discount.py",criterion=IsolatedProjectCheck(id="criterion-1",profile="discount-cents-v1",allowed_write_paths=("discount.py",))),))))
    preview=local.get_check_dispatch_scope(task.task_id,"criterion-1")
    grant=preauth.register(scope=[preview.authorization_scope],max_calls=2,source="Explicit synthetic fixed code-check scope",
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
    binding=CheckDispatchBinding(scope=preview.scope,preauth_id=grant.id,max_dispatches=dispatch_limit)
    values=request.model_dump();values["expected_revision_id"]=task.current_revision_id
    values["policy"].update(write_paths=["discount.py"],code_checks=[binding.model_dump(mode="json")])
    if editable:
        root.joinpath("discount.py").write_text("def discounted_total(a,p): return '1.00'\n",encoding="utf-8")
        planning=preauth.register(scope=["model.m27","tool.write_file.*","tool.read_file_chunk.*"],max_calls=20,
            source="Explicit editable code-test approval",expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
        values["policy"].update(read_paths=["discount.py"],editable_context_paths=["discount.py"],
            allowed_capabilities=["write_file@v1","read_file_chunk@v1"],planning_grant_ref=planning.id,execution_grant_ref=planning.id)
    item=local.create_task_continuation(task.task_id,CreateContinuationRequest.model_validate(values))
    item=local.enable_task_continuation(item.continuation_id,command(item,"enable"))
    assert item.enabled,item
    model=CodeModel(proposal);calls=[]
    monkeypatch.setattr("apcore.models.build_chat_model",lambda _:model)
    monkeypatch.setattr("apcore.execution.isolated_checks.verify_runner",lambda expected:{"runner_digest":expected})
    def execute(job_id,inputs,digest,**kwargs):
        calls.append(job_id)
        if unknown:raise RuntimeError("synthetic unresolved transport, no saved capture")
        text=base64.b64decode(inputs.target.content_b64).decode()
        return fake_capture(job_id,inputs,digest,"passed" if "ROUND_HALF_UP" in text else "failed")
    monkeypatch.setattr("apcore.execution.isolated_checks.execute",execute)
    return store,local,task,item,planning,grant,root,model,calls


def drive(state,limit=32,stop_when=None):
    store,local,task,item,*_=state
    for _ in range(limit):
        result=run_supervision_cycle(TaskStore(),owner="code-loop",limit=1)
        assert not result.errors,result
        item=get_continuation(store,item.continuation_id)
        if item.disposition!="active" or (stop_when is not None and stop_when(item)):break
    return item


def test_product_code_failure_repairs_and_rechecks_using_one_original_grant(setup,monkeypatch):
    state=code_state(setup,monkeypatch);store,local,task,item,planning,grant,root,model,calls=state
    item=drive(state)
    assert item.disposition=="closed",item
    cycle=get_cycle(store,item.repair_cycle_id)
    assert cycle.status=="verified" and len(cycle.attempts)==1
    assert len(item.code_check_job_ids)==2 and len(calls)==2 and len(model.plans)==2
    assert "ROUND_HALF_UP" in root.joinpath("discount.py").read_text()
    assert get_delivery(store,cycle.attempts[0].source_delivery_id).checks[0].verdict=="failed"
    delivery=get_delivery(store,item.delivery_id)
    assert delivery.checks[0].verdict=="passed" and delivery.checks[0].code_evidence.job_id==item.code_check_job_ids[-1]
    jobs=[code_jobs._stored(store,identity) for identity in item.code_check_job_ids]
    assert jobs[0].input_manifest_digest!=jobs[1].input_manifest_digest
    assert all(job.authorization.scope==jobs[0].authorization.scope and job.preauth_id==grant.id for job in jobs)
    assert all(code_jobs._reservation_proof(job) for job in jobs)
    assert preauth.get(grant.id).calls_used==2 and preauth.get(planning.id).calls_used==4
    assert local.get_delivery_acceptance(item.delivery_id) is None
    for job in jobs:assert code_jobs.run_code_job(store,job.job_id).status=="checked"
    assert len(calls)==2


def test_parent_stop_cancels_queued_check_and_original_entry_cannot_dispatch(setup,monkeypatch):
    state=code_state(setup,monkeypatch);store,local,task,item,planning,grant,root,model,calls=state
    item=drive(state,stop_when=lambda item:bool(item.code_check_job_ids))
    assert item.code_check_job_ids and not calls
    stopped=stop_continuation(store,item.continuation_id,command(item,"stop-check"))
    assert stopped.disposition=="stopped"
    assert code_jobs.run_code_job(store,item.code_check_job_ids[0]).status=="canceled"
    assert not calls and preauth.get(grant.id).calls_used==0


def test_unknown_code_result_never_starts_another_process(setup,monkeypatch):
    state=code_state(setup,monkeypatch,unknown=True);store,local,task,item,planning,grant,root,model,calls=state
    item=drive(state)
    assert item.disposition=="needs_decision" and item.reason_code=="code_check_reconciliation_required",item
    assert len(calls)==1 and len(item.code_check_job_ids)==1 and item.repair_cycle_id is None
    for _ in range(2):assert code_jobs.run_code_job(store,item.code_check_job_ids[0]).status=="unknown"
    assert len(calls)==1 and len(model.plans)==1


def test_binding_call_limit_does_not_reset_for_repaired_run(setup,monkeypatch):
    state=code_state(setup,monkeypatch,dispatch_limit=1);store,local,task,item,planning,grant,root,model,calls=state
    item=drive(state)
    assert item.disposition=="needs_decision",item
    assert item.reason_code=="bound_code_check_dispatch_limit"
    assert len(calls)==1 and len(item.code_check_job_ids)==1 and len(model.plans)==2
    assert preauth.get(grant.id).calls_used==1 and preauth.get(planning.id).calls_used==4
    assert get_cycle(store,item.repair_cycle_id).status=="needs_decision"


def test_scope_preview_http_and_both_sdks_are_readonly_and_share_the_contract(setup):
    store,local,task,request,grant,root,model,proposal=setup
    code=local.create_task(CreateTaskRequest(client_request_id="scope",title="code",project_id=task.project_id,
        spec=RevisionSpec(request_text="code",objective="code",criteria=("discount",),required_checks=(
            ArtifactRequirement(path="future.py",criterion=IsolatedProjectCheck(id="criterion-1",profile="discount-cents-v1")),))))
    preview=local.get_check_dispatch_scope(code.task_id,"criterion-1")
    with TestClient(app) as http:
        remote=ApcoreClient(base_url="http://testserver",client=http)
        assert remote.get_check_dispatch_scope(code.task_id,"criterion-1")==preview
        path="/v3/tasks/{task_id}/check-dispatch-scopes/{criterion_id}"
        assert http.get("/openapi.json").json()["paths"][path]["get"]["operationId"]=="getCheckDispatchScope"
        assert http.get(f"/v3/tasks/{task.task_id}/check-dispatch-scopes/criterion-1").status_code==409
    assert not root.joinpath("future.py").exists() and model.cursor==0 and preauth.get(grant.id).calls_used==0
