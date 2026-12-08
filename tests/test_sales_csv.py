"""Actual data, independent reconciliation, authorization and versioned delivery."""
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
import pytest
from apcore import tools,preauth
from apcore.sales_contracts import SalesPolicy,SalesReport
from apcore.criteria import ArtifactRequirement,CsvSalesSummary
from apcore.runtime_ctx import execution_workspace
from apcore.verification.artifacts import capture,check
from apcore.execution.tools import execute_action,FileAccessBlocked
from apcore.tasks.models import RevisionSpec,RunStatus
from apcore.tasks.store import TaskStore,Conflict
from apcore.verification.automatic import verify_predefined_delivery
from apcore.verification.delivery import get_delivery,accept_delivery

POLICY={"order_column":"id","amount_column":"amount","currency":"CNY","currency_column":None,
    "duplicate_rule":"same_order_same_amount","invalid_policy":"exclude_and_report","allow_negative":False}

@pytest.fixture
def source(tmp_path,monkeypatch):
    monkeypatch.setenv("AP_HOME",str(tmp_path/"private"))
    root=tmp_path/"project";root.mkdir()
    monkeypatch.setattr(tools,"_root",lambda:root)
    path=root/"sales.csv";path.write_bytes("id,amount\nA,10.00\nA,10.00\nB,20.50\nC,非法金额\n".encode())
    return root,path

def request(path,policy=None):
    return {"path":"sales.csv","expected_digest":hashlib.sha256(path.read_bytes()).hexdigest(),"policy":policy or POLICY}

def criterion(path,policy=None):
    return CsvSalesSummary(id="criterion-1",source_path="sales.csv",expected_digest=hashlib.sha256(path.read_bytes()).hexdigest(),policy=policy or POLICY)

def test_actual_clean_deduplicate_and_report_without_model_or_writes(source):
    root,path=source;raw=path.read_bytes()
    output=tools.summarize_sales_csv.invoke(request(path))
    report=SalesReport.model_validate_json(output["report_json"])
    assert (report.input_rows,report.valid_orders,report.duplicate_rows,report.invalid_rows,report.total_cny)==(4,2,1,1,"30.50")
    assert report.anomalies[0].record==5 and report.anomalies[0].reason=="invalid_amount"
    assert path.read_bytes()==raw and sorted(p.name for p in root.iterdir())==["sales.csv"]
    root.joinpath("report.json").write_text(output["report_json"],encoding="utf-8")
    result=check(root,capture(root,"report.json"),criterion(path))
    assert result.verdict=="passed" and result.input_artifacts[0].digest==output["digest"]
    assert result.checker_version=="sales-summary-cents-v1"

def test_large_input_is_computed_and_return_is_bounded(source):
    root,path=source;path.write_text("id,amount\n"+"".join(f"{n},1.00\n" for n in range(10000)),encoding="utf-8")
    output=tools.summarize_sales_csv.invoke(request(path));report=json.loads(output["report_json"])
    assert report["valid_orders"]==10000 and report["total_cny"]=="10000.00"
    assert len(output["report_json"])<1500 and len(path.read_bytes())>8000
    root.joinpath("report.json").write_text(output["report_json"],encoding="utf-8")
    assert check(root,capture(root,"report.json"),criterion(path)).verdict=="passed"

@pytest.mark.parametrize("field,value",[("total_cny","32.50"),("source_digest","0"*64),("source_path","other.csv")])
def test_independent_verifier_detects_well_formed_wrong_reports(source,field,value):
    root,path=source;report=json.loads(tools.summarize_sales_csv.invoke(request(path))["report_json"])
    report[field]=value;root.joinpath("report.json").write_text(json.dumps(report),encoding="utf-8")
    assert check(root,capture(root,"report.json"),criterion(path)).verdict=="failed"

def test_verifier_does_not_call_executor_algorithm(source,monkeypatch):
    from apcore.execution import sales_csv
    root,path=source;report=tools.summarize_sales_csv.invoke(request(path))["report_json"]
    root.joinpath("report.json").write_text(report,encoding="utf-8")
    monkeypatch.setattr(sales_csv,"summarize_sales",lambda *a:pytest.fail("verifier reused executor"))
    assert check(root,capture(root,"report.json"),criterion(path)).verdict=="passed"

@pytest.mark.parametrize("text,policy",[("id,amount\nA,10\nA,11\n",POLICY),
    ("id,amount,currency\nA,10,CNY\nB,20,USD\n",{**POLICY,"currency_column":"currency"}),
    ("id,amount\nA\n",POLICY),("id,id,amount\nA,A,10\n",POLICY)])
def test_unresolved_conflicts_and_malformed_csv_are_not_guessed(source,text,policy):
    _,path=source;path.write_text(text,encoding="utf-8")
    with pytest.raises(ValueError):
        tools.summarize_sales_csv.invoke(request(path,policy))

@pytest.mark.parametrize("change",[{"expected_digest":"0"*64},{"approved":True},{"policy":{**POLICY,"currency":"USD"}},
    {"policy":{**POLICY,"allow_negative":"false"}},{"policy":{k:v for k,v in POLICY.items() if k!="currency"}}])
def test_missing_or_untrusted_policy_or_stale_source_is_rejected(source,change):
    _,path=source
    with pytest.raises(ValueError):
        tools.summarize_sales_csv.invoke({**request(path),**change})

def test_independent_negative_decimal_and_blank_record_handling(source):
    root,path=source;path.write_text("id,amount\n\nA,0.10\nB,0.20\nC,-0.01\n\nD,bad\n",encoding="utf-8")
    policy={**POLICY,"allow_negative":True};out=tools.summarize_sales_csv.invoke(request(path,policy))
    report=json.loads(out["report_json"]);assert report["total_cny"]=="0.29" and report["input_rows"]==4
    root.joinpath("report.json").write_text(out["report_json"],encoding="utf-8")
    assert check(root,capture(root,"report.json"),criterion(path,policy)).verdict=="passed"

def test_anomaly_sample_is_bounded_and_locatable(source):
    root,path=source;path.write_text("id,amount\n"+"".join(f"{n},invalid\n" for n in range(1000)),encoding="utf-8")
    out=tools.summarize_sales_csv.invoke(request(path));report=json.loads(out["report_json"])
    assert report["invalid_rows"]==1000 and len(report["anomalies"])==20 and report["anomalies_truncated"]
    root.joinpath("report.json").write_text(out["report_json"],encoding="utf-8")
    assert check(root,capture(root,"report.json"),criterion(path)).verdict=="passed"

def test_private_input_rejected_before_reserving_quota(source,monkeypatch):
    root,path=source;private=root.parent/"private";private.mkdir(exist_ok=True)
    secret=private/"secret.csv";secret.write_bytes(path.read_bytes())
    store=TaskStore();task=store.create_task("check",RevisionSpec(request_text="check",objective="check",criteria=("check",)))
    run=store.create_run(task.task_id,task.current_revision_id,"test");lease=store.claim_run(run.run_id,"test",60)
    monkeypatch.setattr(tools,"_root",lambda:root.parent)
    monkeypatch.setattr(preauth,"reserve",lambda *a,**k:pytest.fail("private input reserved quota"))
    with execution_workspace(root.parent),pytest.raises(FileAccessBlocked):
        execute_action(store,lease,"compute","summarize_sales_csv",{**request(secret),"path":str(secret)},
            tools={"summarize_sales_csv":tools.summarize_sales_csv},preauth_id="unused")
    assert store.run_actions(run.run_id)[0].state=="intent"

def setup_sdk(root,raw):
    from apcore import projects
    from apcore.sdk.client import LocalClient
    from apcore.tasks.api_models import CreateTaskRequest,CreatePlanRequest,CreateRunRequest
    from apcore.tasks.planning import LiteralInput,StepOutputInput,StepSpec,PlanProposal,StepSelection
    path=root/"sales.csv";path.write_bytes(raw)
    project=projects.create_project(name="sales fixture",root=str(root))
    client=LocalClient();task=client.create_task(CreateTaskRequest(client_request_id="task",title="sales",
        project_id=project.id,spec=RevisionSpec(request_text="按订单去重，汇总人民币销售额并列异常。",objective="report",
        criteria=("source reconciles with report",),required_checks=(ArtifactRequirement(path="report.json",criterion=criterion(path)),))))
    steps=(StepSpec(id="compute",objective="programmatic summary",capability="summarize_sales_csv",acceptance_ids=("criterion-1",),
        inputs={key:LiteralInput(value=value) for key,value in request(path).items()},selection=StepSelection(chosen_because="汇总口径由程序算，专用工具最稳")),
        StepSpec(id="write",objective="save computed report",capability="write_file",depends_on=("compute",),acceptance_ids=("criterion-1",),
        inputs={"path":LiteralInput(value="report.json"),"content":StepOutputInput(step_id="compute",pointer=("report_json",))},selection=StepSelection(chosen_because="产出就是这份文件，写文件最直接")))
    plan=client.create_task_plan(task.task_id,CreatePlanRequest(client_request_id="plan",expected_revision_id=task.current_revision_id,
        proposal=PlanProposal(rationale="fixed fixture policy; not model understanding",steps=steps)))
    run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id="run",revision_id=task.current_revision_id,plan_id=plan.plan_id))
    return client,task,run

def approve(*scopes):
    return preauth.register(scope=list(scopes),max_calls=10,source="isolated sales check",expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat())

def test_sdk_plan_to_versioned_delivery_and_source_change_cannot_reuse_pass(source):
    from apcore.tasks.api_models import ExecuteRunRequest,SuperviseRunRequest
    root,path=source;client,task,run=setup_sdk(root,path.read_bytes());auth=approve("tool.summarize_sales_csv.*","tool.write_file.*")
    client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=auth.id))
    client.supervise_task_run(run.run_id,SuperviseRunRequest(client_request_id="check-A"))
    first=client.get_automatic_verification(run.run_id);assert first.verdict=="passed"
    store=TaskStore();delivery=get_delivery(store,first.delivery_id)
    assert delivery.checks[0].input_artifacts[0].path=="sales.csv" and len(store.run_actions(run.run_id))==2
    accepted=accept_delivery(store,delivery.delivery_id,delivery.manifest_digest,root,"tester")
    assert accepted.decision=="accepted"
    path.write_text("id,amount\nA,99.00\n",encoding="utf-8")
    current=verify_predefined_delivery(TaskStore(),run.run_id)
    assert current.verdict=="stale" and current.delivery_id!=first.delivery_id
    assert get_delivery(store,first.delivery_id).checks[0].verdict=="passed"
    with pytest.raises(Conflict,match="input changed"):
        accept_delivery(store,delivery.delivery_id,delivery.manifest_digest,root,"tester")
    from apcore.verification.delivery import get_acceptance
    assert get_acceptance(TaskStore(),delivery.delivery_id)==accepted
    assert len(store.run_actions(run.run_id))==2

def test_old_read_permission_does_not_authorize_compute_or_write(source):
    from apcore.tasks.api_models import ExecuteRunRequest
    from apcore.tasks.service import ServiceError
    root,path=source;client,task,run=setup_sdk(root,path.read_bytes());auth=approve("tool.read_file.*")
    with pytest.raises(ServiceError):
        client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=auth.id))
    actions=TaskStore().run_actions(run.run_id)
    assert len(actions)==1 and actions[0].state=="intent" and actions[0].reservation_ref is None
    assert not root.joinpath("report.json").exists()

@pytest.mark.parametrize("version",["legacy-v1","langchain-v1"])
def test_actual_executor_consumes_bounded_statistics_without_raw_rows(source,version):
    from apcore.fake import ScriptedChatModel
    from langchain_core.messages import AIMessage,ToolMessage
    from apcore.execution.legacy import run_legacy
    from apcore.execution.langchain_agent import run_langchain
    root,path=source
    class Recording(ScriptedChatModel):
        returned_reports:list[str]=[]
        def _generate(self,messages,**kwargs):
            for msg in messages:
                if isinstance(msg,ToolMessage) and msg.name=="summarize_sales_csv":
                    self.returned_reports.append(str(msg.content))
            return super()._generate(messages,**kwargs)
    model=Recording(script=[AIMessage(content="compute",tool_calls=[{"name":"summarize_sales_csv","id":"sales","args":request(path)}]),
        AIMessage(content="computed statistics only; delivery still needs verification")])
    store=TaskStore();task=store.create_task("sales",RevisionSpec(request_text="Compute statistics",objective="statistics",criteria=("computed",)))
    run=store.create_run(task.task_id,task.current_revision_id,version);auth=approve("model.m27","tool.summarize_sales_csv.*")
    runner=run_legacy if version=="legacy-v1" else run_langchain
    result=runner(store,run.run_id,owner="fixture",lease_seconds=60,workspace=root,preauth_id=auth.id,model_key="m27",model_factory=lambda *_:model)
    assert result.status==RunStatus.ENDED and model.returned_reports
    outputs=[json.loads(item) for item in model.returned_reports]
    assert all(json.loads(o["report_json"])["total_cny"]=="30.50" for o in outputs)
    assert all("C,非法金额" not in item and len(item)<2000 for item in model.returned_reports)
    assert len(store.run_actions(run.run_id))==1

def test_source_race_during_receipt_observation_is_unknown(source):
    root,path=source;store=TaskStore();task=store.create_task("read",RevisionSpec(request_text="read",objective="read",criteria=("read",)))
    run=store.create_run(task.task_id,task.current_revision_id,"test");lease=store.claim_run(run.run_id,"fixture",60)
    auth=approve("tool.summarize_sales_csv.*");args=request(path)
    def changed():
        path.write_text("id,amount\nA,99\n",encoding="utf-8")
        return [capture(root,"sales.csv").model_dump(mode="json")]
    with execution_workspace(root):
        result=execute_action(store,lease,"compute","summarize_sales_csv",args,tools={"summarize_sales_csv":tools.summarize_sales_csv},
            preauth_id=auth.id,observe_files=changed)
    assert result.state=="unknown"
    assert "output" not in json.loads(Path(result.receipt_ref).read_text(encoding="utf-8"))

@pytest.mark.parametrize("limit",["bytes","rows"])
def test_input_resource_limits_are_enforced(source,limit):
    from apcore.sales_contracts import MAX_SALES_BYTES,MAX_SALES_ROWS
    _,path=source
    path.write_bytes(b"x"*(MAX_SALES_BYTES+1) if limit=="bytes" else ("id,amount\n"+"A,1\n"*(MAX_SALES_ROWS+1)).encode())
    with pytest.raises(ValueError):
        tools.summarize_sales_csv.invoke(request(path))

def test_computation_does_not_inherit_callers_decimal_rounding(source):
    from decimal import localcontext
    _,path=source
    with localcontext() as context:
        context.prec=2
        result=tools.summarize_sales_csv.invoke(request(path))
    assert json.loads(result["report_json"])["total_cny"]=="30.50"
