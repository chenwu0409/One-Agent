"""Actual native data ambiguity must become a durable human decision, not retries."""
import hashlib
import json
from pathlib import Path
import pytest
from apcore import projects
from apcore.sdk.client import LocalClient
from apcore.tasks.api_models import CreateTaskRequest,CreatePlanRequest,CreateRunRequest,ExecuteRunRequest,SuperviseRunRequest,ResumeRunRequest
from apcore.tasks.models import RevisionSpec,RunStatus
from apcore.tasks.planning import StepSpec,LiteralInput,StepOutputInput,PlanProposal,StepSelection
from apcore.tasks.store import TaskStore
from apcore.tasks.service import ServiceError
from test_sales_csv import POLICY,approve


def setup_ambiguity(tmp_path,monkeypatch,*,duplicate=False):
    monkeypatch.setenv("AP_HOME",str(tmp_path/"private"))
    root=tmp_path/"project";root.mkdir()
    raw=b"id,amount\nA,10\nA,20\n" if duplicate else b"id,amount,currency\nA,10,CNY\nB,20,USD\n"
    root.joinpath("sales.csv").write_bytes(raw)
    policy=POLICY if duplicate else {**POLICY,"currency_column":"currency"}
    project=projects.create_project(name="decision",root=str(root));client=LocalClient()
    task=client.create_task(CreateTaskRequest(client_request_id="task",title="sales",project_id=project.id,
        spec=RevisionSpec(request_text="汇总销售额。",objective="summary",criteria=("correct scope and amount",))))
    steps=(StepSpec(id="compute",objective="compute only with valid scope",capability="summarize_sales_csv",acceptance_ids=("criterion-1",),
        inputs={k:LiteralInput(value=v) for k,v in {"path":"sales.csv","expected_digest":hashlib.sha256(raw).hexdigest(),"policy":policy}.items()},selection=StepSelection(chosen_because="汇总口径由程序算，专用工具最稳")),
        StepSpec(id="save",objective="save only if summary exists",capability="write_file",depends_on=("compute",),acceptance_ids=("criterion-1",),
        inputs={"path":LiteralInput(value="report.json"),"content":StepOutputInput(step_id="compute",pointer=("report_json",))},selection=StepSelection(chosen_because="产出就是这份文件，写文件最直接")))
    plan=client.create_task_plan(task.task_id,CreatePlanRequest(client_request_id="plan",expected_revision_id=task.current_revision_id,
        proposal=PlanProposal(rationale="explicit fixture; not model understanding",steps=steps)))
    run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id="run",revision_id=task.current_revision_id,plan_id=plan.plan_id))
    auth=approve("tool.summarize_sales_csv.*","tool.write_file.*")
    with pytest.raises(ServiceError):
        client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=auth.id))
    return root,client,task,client.get_task_run(run.run_id),auth


@pytest.mark.parametrize("duplicate,code",[(False,"currency_policy_required"),(True,"duplicate_policy_required")])
def test_ambiguity_reaches_public_waiting_state_and_persists_source_evidence(tmp_path,monkeypatch,duplicate,code):
    root,client,task,run,auth=setup_ambiguity(tmp_path,monkeypatch,duplicate=duplicate)
    assert run.status==RunStatus.WAITING_DECISION
    decision=run.problem.business_decision
    assert decision.code==code and decision.digest==hashlib.sha256(root.joinpath("sales.csv").read_bytes()).hexdigest()
    assert decision.path=="sales.csv" and decision.question and decision.record_number==3
    reread=TaskStore().get_run(run.run_id)
    assert reread.problem==run.problem
    actions=TaskStore().run_actions(run.run_id)
    assert len(actions)==1 and actions[0].state=="failed" and run.problem.decision_action_id==actions[0].action_id
    receipt=json.loads(Path(actions[0].receipt_ref).read_text(encoding="utf-8"))
    assert receipt["business_decision"]==decision.model_dump(mode="json") and "output" not in receipt
    assert not root.joinpath("report.json").exists() and client.get_automatic_verification(run.run_id) is None


def test_supervisor_does_not_retry_or_misclassify_a_known_business_decision(tmp_path,monkeypatch):
    root,client,_,run,_=setup_ambiguity(tmp_path,monkeypatch)
    for n in range(3):
        result=client.supervise_task_run(run.run_id,SuperviseRunRequest(client_request_id=f"observe-{n}"))
        assert result.decision=="needs_decision" and result.reason_code=="currency_policy_required"
        assert result.automatic_attempts==0
    assert len(TaskStore().run_actions(run.run_id))==1 and not root.joinpath("report.json").exists()

def test_more_authorization_cannot_answer_the_business_question(tmp_path,monkeypatch):
    root,client,_,run,_=setup_ambiguity(tmp_path,monkeypatch)
    extra=approve("tool.*")
    with pytest.raises(ServiceError,match="business decision"):
        client.resume_task_run(run.run_id,ResumeRunRequest(client_request_id="more-grant",expected_version=run.version,preauth_id=extra.id))
    assert client.get_task_run(run.run_id)==run and len(TaskStore().run_actions(run.run_id))==1


def test_real_restart_reads_same_question_and_source_version(tmp_path,monkeypatch):
    import os,subprocess,sys
    _,_,_,run,_=setup_ambiguity(tmp_path,monkeypatch)
    code="from apcore.sdk.client import LocalClient;import sys;print(LocalClient().get_task_run(sys.argv[1]).model_dump_json())"
    child=subprocess.run([sys.executable,"-c",code,run.run_id],capture_output=True,text=True,encoding="utf-8",timeout=30,
        env={**os.environ,"PYTHONUTF8":"1"})
    assert child.returncode==0,child.stderr
    actual=json.loads(child.stdout.strip().splitlines()[-1])
    assert actual["status"]=="waiting_decision" and actual["problem"]==run.problem.model_dump(mode="json")


@pytest.mark.parametrize("change,expected",[("receipt","reconcile"),("source","replan")])
def test_changed_evidence_never_becomes_a_retry_or_pass(tmp_path,monkeypatch,change,expected):
    root,client,_,run,_=setup_ambiguity(tmp_path,monkeypatch)
    if change=="receipt":
        action=TaskStore().run_actions(run.run_id)[0];Path(action.receipt_ref).write_bytes(b"corrupt")
    else:
        root.joinpath("sales.csv").write_text("id,amount,currency\nA,10,CNY\n",encoding="utf-8")
    result=client.supervise_task_run(run.run_id,SuperviseRunRequest(client_request_id="changed-input"))
    assert result.decision==expected and result.automatic_attempts==0
    assert not root.joinpath("report.json").exists() and len(TaskStore().run_actions(run.run_id))==1


def test_real_owner_revision_can_finish_without_rewriting_original_refusal(tmp_path,monkeypatch):
    from apcore.criteria import ArtifactRequirement,CsvSalesSummary
    from apcore.tasks.api_models import ReviseTaskRequest
    root,client,task,run,auth=setup_ambiguity(tmp_path,monkeypatch)
    original=root.joinpath("sales.csv").read_bytes()
    client.stop_task_run(run.run_id)
    corrected=b"id,amount\nA,10.00\n";root.joinpath("cny-only.csv").write_bytes(corrected)
    digest=hashlib.sha256(corrected).hexdigest()
    revision=client.revise_task(task.task_id,ReviseTaskRequest(client_request_id="owner-scope",expected_revision_id=task.current_revision_id,
        spec=RevisionSpec(request_text="仅统计人民币订单；美元不纳入且不换汇，使用我更正后的cny-only.csv。",objective="CNY summary",
        criteria=("CNY source reconciles",),required_checks=(ArtifactRequirement(path="report.json",
        criterion=CsvSalesSummary(id="criterion-1",source_path="cny-only.csv",expected_digest=digest,policy=POLICY)),))))
    compute=StepSpec(id="compute",objective="explicit revised scope",capability="summarize_sales_csv",acceptance_ids=("criterion-1",),
        inputs={k:LiteralInput(value=v) for k,v in {"path":"cny-only.csv","expected_digest":digest,"policy":POLICY}.items()},selection=StepSelection(chosen_because="汇总口径由程序算，专用工具最稳"))
    save=StepSpec(id="save",objective="save result",capability="write_file",depends_on=("compute",),acceptance_ids=("criterion-1",),
        inputs={"path":LiteralInput(value="report.json"),"content":StepOutputInput(step_id="compute",pointer=("report_json",))},selection=StepSelection(chosen_because="产出就是这份文件，写文件最直接"))
    plan=client.create_task_plan(task.task_id,CreatePlanRequest(client_request_id="revised-plan",expected_revision_id=revision.revision_id,
        proposal=PlanProposal(rationale="actual explicit fixture owner answer; no guessed rate",steps=(compute,save))))
    new=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id="revised-run",revision_id=revision.revision_id,plan_id=plan.plan_id))
    client.execute_task_run(new.run_id,ExecuteRunRequest(preauth_id=auth.id))
    client.supervise_task_run(new.run_id,SuperviseRunRequest(client_request_id="verify-revised"))
    assert client.get_automatic_verification(new.run_id).verdict=="passed"
    assert json.loads(root.joinpath("report.json").read_text(encoding="utf-8"))["total_cny"]=="10.00"
    assert client.get_task_run(run.run_id).problem==run.problem and client.get_task_run(run.run_id).status==RunStatus.STOPPED
    assert root.joinpath("sales.csv").read_bytes()==original
    assert TaskStore().run_actions(run.run_id)[0].state=="failed" and len(TaskStore().run_actions(new.run_id))==2


def test_stable_read_refusal_becomes_unknown_if_observation_changes(tmp_path,monkeypatch):
    from apcore import tools
    from apcore.execution.tools import execute_action
    from apcore.runtime_ctx import execution_workspace
    from apcore.verification.artifacts import capture
    root=tmp_path/"project";root.mkdir();monkeypatch.setenv("AP_HOME",str(tmp_path/"private"))
    source=root/"sales.csv";source.write_bytes(b"id,amount,currency\nA,10,CNY\nB,20,USD\n")
    digest=hashlib.sha256(source.read_bytes()).hexdigest()
    store=TaskStore();task=store.create_task("read",RevisionSpec(request_text="read",objective="read",criteria=("read",)))
    run=store.create_run(task.task_id,task.current_revision_id,"test");lease=store.claim_run(run.run_id,"fixture",60)
    auth=approve("tool.summarize_sales_csv.*")
    def changed():
        source.write_bytes(b"id,amount,currency\nA,10,CNY\n")
        return [capture(root,"sales.csv").model_dump(mode="json")]
    with execution_workspace(root):
        action=execute_action(store,lease,"read","summarize_sales_csv",{"path":"sales.csv","expected_digest":digest,
            "policy":{**POLICY,"currency_column":"currency"}},tools={"summarize_sales_csv":tools.summarize_sales_csv},
            preauth_id=auth.id,observe_files=changed)
    assert action.state=="unknown"
    assert "business_decision" not in json.loads(Path(action.receipt_ref).read_text(encoding="utf-8"))

@pytest.mark.parametrize("version",["legacy-v1","langchain-v1"])
def test_model_executors_pause_before_the_next_model_or_report_write(tmp_path,monkeypatch,version):
    from apcore.fake import ScriptedChatModel
    from langchain_core.messages import AIMessage
    from apcore.execution.legacy import run_legacy
    from apcore.execution.langchain_agent import run_langchain
    from apcore.execution.tools import ExecutionBlocked
    from apcore.tasks.store import Conflict
    monkeypatch.setenv("AP_HOME",str(tmp_path/"private"));root=tmp_path/"project";root.mkdir()
    raw=b"id,amount,currency\nA,10,CNY\nB,20,USD\n";root.joinpath("sales.csv").write_bytes(raw)
    args={"path":"sales.csv","expected_digest":hashlib.sha256(raw).hexdigest(),"policy":{**POLICY,"currency_column":"currency"}}
    model=ScriptedChatModel(script=[AIMessage(content="compute",tool_calls=[{"name":"summarize_sales_csv","id":"compute","args":args}]),
        AIMessage(content="must not reach guessed report",tool_calls=[{"name":"write_file","id":"bad","args":{"path":"report.json","content":"guessed"}}])])
    project=projects.create_project(name="scope",root=str(root));store=TaskStore()
    task=store.create_task("scope",RevisionSpec(request_text="汇总销售额",objective="sales",criteria=("correct scope",)),project_id=project.id)
    run=store.create_run(task.task_id,task.current_revision_id,version);auth=approve("model.m27","tool.summarize_sales_csv.*","tool.write_file.*")
    runner=run_legacy if version=="legacy-v1" else run_langchain
    try:
        runner(store,run.run_id,owner="fixture",lease_seconds=60,workspace=root,preauth_id=auth.id,model_key="m27",model_factory=lambda *_:model)
    except (ExecutionBlocked,Conflict):
        pass
    current=store.get_run(run.run_id)
    assert current.status==RunStatus.WAITING_DECISION and current.problem.code=="currency_policy_required"
    assert model.cursor==1 and len(store.run_actions(run.run_id))==1 and not root.joinpath("report.json").exists()
    from apcore.tasks.supervision import supervise_once
    assert supervise_once(store,run.run_id,owner="observer",request_key="observe").decision=="needs_decision"
