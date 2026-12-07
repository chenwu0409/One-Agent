"""Actual CSV computation and files; only the planning model is synthetic."""
from m2_test_support import deny_real_network
import hashlib,json,os,subprocess,sys
import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError
from apcore import preauth
from apcore.criteria import ArtifactRequirement,CsvSalesSummary
from apcore.sales_contracts import SalesReport
from apcore.tasks.api_models import CreateTaskRequest
from apcore.tasks.continuation import create_continuation,enable_continuation,stop_continuation,get_continuation
from apcore.tasks.continuation_models import CreateContinuationRequest,ContinuationPolicy
from apcore.tasks.models import RevisionSpec,RunStatus
from apcore.tasks.planning_context import load_context
from apcore.tasks.proposal_attempts import PlanningAdapter
from apcore.tasks.planning_jobs import get_job
from apcore.service import ServiceError
from test_task_continuation import setup,advance,command
from test_continuation_resume import new_grant,finish
from test_sales_csv import POLICY


class SummaryModel:
    apcore_offline=True
    def __init__(self,proposal):self.proposal=proposal;self.seen=[]
    def bind(self,**kwargs):return self
    def invoke(self,messages,**kwargs):
        payload=json.loads(messages[-1].content);self.seen.append(payload)
        report=payload["planning_context"]["sales_summaries"][0]["report"]
        proposal=json.loads(json.dumps(self.proposal));step=proposal["steps"][0]
        step["inputs"]["path"]["value"]="report.json"
        step["inputs"]["content"]["value"]=json.dumps(report)
        return AIMessage(content=json.dumps(proposal),response_metadata={"apcore_offline":True})


def csv_setup(setup,monkeypatch,*,raw=None,text=False):
    store,local,old,request,_,root,_,proposal=setup
    path=root/"orders.csv"
    raw=raw if raw is not None else "id,amount\nRAW-ROW-SECRET-CANARY,1.00\n"+"".join(f"order-{n},1.00\n" for n in range(9999))
    path.write_bytes(raw.encode());digest=hashlib.sha256(path.read_bytes()).hexdigest()
    method=CsvSalesSummary(id="criterion-1",source_path="orders.csv",expected_digest=digest,policy=POLICY)
    task=local.create_task(CreateTaskRequest(client_request_id="csv-context-task",project_id=old.project_id,title="sales report",
        spec=RevisionSpec(request_text="Use the approved source and fixed sales policy to report counts, anomalies and total",
            objective="Verified sales report",criteria=("Independent reconciliation",),
            required_checks=(ArtifactRequirement(path="report.json",criterion=method),))))
    grant=new_grant(["model.m27","tool.summarize_sales_csv.*","tool.write_file.*","tool.read_file_chunk.*"])
    values=request.model_dump();values.update(client_request_id="csv-disclosure",expected_revision_id=task.current_revision_id)
    values["policy"].update(planning_grant_ref=grant.id,execution_grant_ref=grant.id,write_paths=["report.json"],
        read_paths=["orders.csv"],csv_context_criterion_ids=["criterion-1"],allowed_capabilities=["summarize_sales_csv@v1","write_file@v1"])
    if text:
        root.joinpath("notes.txt").write_text("Actual authorized reporting note",encoding="utf-8")
        values["policy"]["context_paths"]=["notes.txt"];values["policy"]["read_paths"].append("notes.txt")
        values["policy"]["allowed_capabilities"].append("read_file_chunk@v1")
    body=CreateContinuationRequest.model_validate(values)
    item=create_continuation(store,task.task_id,body,actor="local")
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    model=SummaryModel(proposal);monkeypatch.setattr("apcore.models.build_chat_model",lambda _:model)
    return store,local,task,item,grant,root,model,body


def test_actual_large_csv_summary_reaches_planner_and_independent_delivery(setup,monkeypatch):
    store,local,task,item,grant,root,model,body=csv_setup(setup,monkeypatch)
    source=root.joinpath("orders.csv").read_bytes()
    final=finish(store,item);assert final.disposition=="closed",final
    snapshot=load_context(store,final)
    assert not snapshot.chunks and len(snapshot.sales_summaries)==1
    report=SalesReport.model_validate_json(root.joinpath("report.json").read_text())
    assert report.valid_orders==10000 and report.total_cny=="10000.00"
    context=model.seen[0]["planning_context"]
    assert context["sales_summaries"][0]["report"]==report.model_dump(mode="json")
    assert len(json.dumps(context))<2500 and "RAW-ROW-SECRET-CANARY" not in json.dumps(model.seen)
    assert context["materials"]==[] and "sales_summaries" not in final.model_dump()
    assert root.joinpath("orders.csv").read_bytes()==source
    action=store.run_actions(final.context_run_ids[0])[0]
    assert action.tool=="summarize_sales_csv" and action.state=="succeeded"
    assert preauth.get(grant.id).calls_used==3 and len(model.seen)==1
    delivery=local.get_task_delivery(final.delivery_id)
    assert delivery.checks[0].checker_version=="sales-summary-cents-v1" and delivery.checks[0].verdict=="passed"
    assert local.get_delivery_acceptance(final.delivery_id) is None


def test_text_and_csv_share_two_bounded_original_reads_and_new_context_protocol(setup,monkeypatch):
    store,local,task,item,grant,root,model,body=csv_setup(setup,monkeypatch,text=True)
    for n in range(6):item=advance(store,item,model,str(n))
    assert item.context_snapshot_id and item.planning_job_id and not model.seen
    snapshot=load_context(store,item)
    assert len(snapshot.chunks)==len(snapshot.sales_summaries)==1 and len(snapshot.read_run_ids)==2
    adapter=PlanningAdapter();owner=adapter.read(store,item.planning_job_id)
    context=adapter.context(store,owner)
    assert context.protocol_version.endswith("/context-v2")
    final=finish(store,item);assert final.disposition=="closed",final
    assert model.seen[0]["planning_context"]["materials"][0]["content"]=="Actual authorized reporting note"
    assert preauth.get(grant.id).calls_used==4


@pytest.mark.parametrize("change",["source","receipt"])
def test_changed_csv_or_receipt_prevents_model_dispatch(setup,monkeypatch,change):
    store,local,task,item,grant,root,model,body=csv_setup(setup,monkeypatch)
    for n in range(2):item=advance(store,item,model,str(n))
    if change=="source":root.joinpath("orders.csv").write_text("id,amount\nOther,9.00\n",encoding="utf-8")
    else:
        from pathlib import Path
        Path(store.run_actions(item.context_run_ids[0])[0].receipt_ref).write_text("{}",encoding="utf-8")
    item=advance(store,item,model,"observe-change")
    assert item.disposition=="needs_decision" and item.reason_code=="planning_context_stale",item
    assert not model.seen and preauth.get(grant.id).calls_used==1 and item.context_snapshot_id is None


def test_known_duplicate_conflict_preserves_original_business_decision(setup,monkeypatch):
    store,local,task,item,grant,root,model,body=csv_setup(setup,monkeypatch,raw="id,amount\nA,10.00\nA,11.00\n")
    final=finish(store,item)
    assert final.disposition=="needs_decision" and final.reason_code=="duplicate_policy_required",final
    run=store.get_run(final.context_run_ids[0])
    assert run.status==RunStatus.WAITING_DECISION and run.problem.business_decision.code=="duplicate_policy_required"
    action=store.run_actions(run.run_id)[0]
    assert action.state=="failed" and run.problem.decision_action_id==action.action_id
    assert not model.seen and not root.joinpath("report.json").exists() and preauth.get(grant.id).calls_used==1


def test_csv_disclosure_cannot_invent_method_or_read_writable_source(setup,monkeypatch):
    store,local,task,item,grant,root,model,body=csv_setup(setup,monkeypatch)
    # Another task allows checking rejection before any ownership record is created.
    other=local.create_task(CreateTaskRequest(client_request_id="other-source",title="other",project_id=task.project_id,
        spec=store.get_revision(task.current_revision_id).model_dump(exclude={"task_id","revision_id","sequence","supersedes_revision_id","created_at"})))
    for index,changes in enumerate([{"csv_context_criterion_ids":["criterion-missing"]},{"read_paths":[]},{"write_paths":["report.json","orders.csv"]}]):
        values=body.model_dump();values.update(client_request_id=f"bad-{index}",expected_revision_id=other.current_revision_id)
        values["policy"].update(changes)
        with pytest.raises(ServiceError):local.create_task_continuation(other.task_id,CreateContinuationRequest.model_validate(values))
        assert local.list_task_continuations(other.task_id)==()
    values=body.policy.model_dump();values.update(context_paths=["a.txt","b.txt"],read_paths=["a.txt","b.txt","orders.csv"],allowed_capabilities=["read_file_chunk@v1","summarize_sales_csv@v1","write_file@v1"])
    with pytest.raises(ValidationError):ContinuationPolicy.model_validate(values)
    assert not model.seen and preauth.get(grant.id).calls_used==0


def test_stopping_before_program_read_does_not_touch_csv_or_budget(setup,monkeypatch):
    store,local,task,item,grant,root,model,body=csv_setup(setup,monkeypatch)
    item=advance(store,item,model,"queue")
    stopped=stop_continuation(store,item.continuation_id,command(item,"stop"))
    assert store.get_run(item.context_run_ids[0]).status==RunStatus.STOPPED
    assert not store.run_actions(item.context_run_ids[0]) and not model.seen and preauth.get(grant.id).calls_used==0


def test_completed_csv_is_reused_in_new_process_without_second_computation(setup,monkeypatch):
    store,local,task,item,grant,root,model,body=csv_setup(setup,monkeypatch)
    for n in range(2):item=advance(store,item,model,str(n))
    code="""
import socket,sys,json
from apcore.tasks.worker import run_supervision_cycle
from apcore.tasks.store import TaskStore
from apcore.sdk.client import LocalClient
def no_network(*args,**kwargs):raise AssertionError('No network')
socket.socket=no_network
report=run_supervision_cycle(TaskStore(),owner='new-csv-context-process',limit=1)
assert not report.errors,report
item=LocalClient().get_task_continuation(sys.argv[1])
print(json.dumps({'snapshot':item.context_snapshot_id,'reads':item.context_run_ids}))
"""
    result=subprocess.run([sys.executable,"-c",code,item.continuation_id],capture_output=True,text=True,timeout=90,env=dict(os.environ))
    assert result.returncode==0,result.stderr
    value=json.loads(result.stdout)
    assert value["snapshot"] and value["reads"]==list(item.context_run_ids)
    assert preauth.get(grant.id).calls_used==1 and not model.seen
