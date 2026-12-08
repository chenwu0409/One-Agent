"""Whole public delegation path; synthetic model HTTP never measures model quality."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import httpx
import pytest
from starlette.testclient import TestClient

from apcore import budget, models, preauth, projects
from apcore.api import app
from apcore.criteria import ArtifactRequirement, CsvSalesSummary, SemanticReview
from apcore.sdk.client import ApcoreClient, LocalClient
from apcore.tasks.api_models import (CreateIntakeSessionRequest, CreateIntakeAttemptRequest,
    ConfirmDraftRequest, CreatePlanningJobRequest, CreateRunRequest, ExecuteRunRequest,
    SuperviseRunRequest, AcceptDeliveryRequest)
from apcore.tasks.intake import IntakeProposal
from apcore.tasks.models import SourceRef
from apcore.tasks.store import TaskStore
from apcore.verification.semantic_models import CreateReviewJobRequest


@pytest.mark.parametrize("kind", ["data", "research"])
@pytest.mark.parametrize("recover_intake", [False, True])
def test_public_intake_plan_execute_verify_accept_and_restart(tmp_path, monkeypatch, kind, recover_intake):
    monkeypatch.setenv("AP_HOME", str(tmp_path/"runtime"))
    monkeypatch.setattr(budget, "task_budget_config", lambda: {"max_cost_cny":0,"max_input_tokens":0,"max_output_tokens":0,"max_total_tokens":500000})
    workspace=tmp_path/"project";workspace.mkdir()
    project=projects.create_project(name="synthetic complete delegation",root=str(workspace))
    policy={"order_column":"id","amount_column":"amount","currency":"CNY","currency_column":None,
        "duplicate_rule":"same_order_same_amount","invalid_policy":"exclude_and_report","allow_negative":False}
    raw="id,amount\nA,10.00\nA,10.00\nB,20.50\nC,非法金额\n".encode("utf-8")
    digest=hashlib.sha256(raw).hexdigest()
    facts="阶段一已完成；阶段二进行中；阶段三仅计划。尚无整体上线结论。"
    report=f"事实：{facts}\n建议：继续跟踪阶段二。\n来源：progress.txt。"
    if kind=="data":
        workspace.joinpath("sales.csv").write_bytes(raw)
        request="按订单去重，汇总人民币销售额并列异常。同订单同金额去重；非法金额排除单列。"
        source=SourceRef(source_id="sales",location="sales.csv",excerpt="所有金额为CNY。源SHA256："+digest)
        method=CsvSalesSummary(id="criterion-1",source_path="sales.csv",expected_digest=digest,policy=policy)
        path="report.json"
        steps=[{"id":"compute","objective":"程序计算","capability":"summarize_sales_csv","acceptance_ids":["criterion-1"],
            "inputs":{k:{"kind":"literal","value":v} for k,v in {"path":"sales.csv","expected_digest":digest,"policy":policy}.items()},"selection":{"chosen_because":"这一步要产出的东西正好是这个能力能直接给出的"}},
            {"id":"save","objective":"保存真实计算","capability":"write_file","depends_on":["compute"],"acceptance_ids":["criterion-1"],
            "inputs":{"path":{"kind":"literal","value":path},"content":{"kind":"step_output","step_id":"compute","pointer":["report_json"]}},"selection":{"chosen_because":"这一步要产出的东西正好是这个能力能直接给出的"}}]
    else:
        request="依据附带材料总结项目进度，区分事实与建议。"
        source=SourceRef(source_id="progress",location="progress.txt",excerpt=facts)
        method=SemanticReview(id="criterion-1",rubric=("阶段状态符合来源，事实和建议明确区分",),source_ids=("progress",))
        path="report.txt"
        steps=[{"id":"save","objective":"保存候选报告","capability":"write_file","acceptance_ids":["criterion-1"],
            "inputs":{"path":{"kind":"literal","value":path},"content":{"kind":"literal","value":report}},"selection":{"chosen_because":"这一步要产出的东西正好是这个能力能直接给出的"}}]
    proposal=IntakeProposal(objective=request,constraints=("只使用提供资料",),criteria=("报告符合来源与明确业务口径",),gaps=(),
        required_checks=(ArtifactRequirement(path=path,criterion=method),))
    plan={"rationale":"simple registered native capabilities", "options":[{"id":"native","approach":"原生有界工具",
        "verification_method":"独立核对实际产物与来源","fallback":"保留问题与证据"}],"selected_option_id":"native","steps":steps}
    review={"items":[{"rubric_id":"rubric-1","verdict":"passed","reason":"实际报告与给定来源状态一致，建议另列",
        "citations":[{"document_id":"artifact","quote":facts},{"document_id":"source:progress","quote":facts}]}]}
    paired = proposal.model_dump(mode="json", exclude={"criteria", "required_checks"})
    check = proposal.required_checks[0].model_dump(mode="json")
    del check["criterion"]["id"]
    paired["criteria"] = [{"statement": proposal.criteria[0], "check": check}]
    projected_plan = json.loads(json.dumps(plan))
    for step in projected_plan["steps"]:
        bindings = step.pop("inputs")
        step["capability_version"] = "v1"
        step["literal_inputs"] = {name: binding["value"] for name,binding in bindings.items() if binding["kind"] == "literal"}
        step["output_inputs"] = {name: binding for name,binding in bindings.items() if binding["kind"] == "step_output"}
    responses=[json.dumps(paired,ensure_ascii=False),json.dumps(projected_plan,ensure_ascii=False)]
    if recover_intake:responses.insert(0,"not JSON")
    if kind=="research": responses.append(json.dumps(review,ensure_ascii=False))
    requests=[]
    def provider(request):
        assert request.headers["authorization"]=="Bearer synthetic-evaluation-key"
        body=json.loads(request.content);requests.append(body)
        assert len(requests)<=len(responses),"unexpected extra model dispatch"
        return httpx.Response(200,json={"id":"synthetic-"+str(len(requests)),"object":"chat.completion","model":"MiniMax-M2.7",
            "choices":[{"index":0,"message":{"role":"assistant","content":responses[len(requests)-1]},"finish_reason":"stop"}],
            "usage":{"prompt_tokens":100,"completion_tokens":50,"total_tokens":150}})
    constructor=models.ChatOpenAI
    grant=preauth.register(scope=["model.m27","tool.summarize_sales_csv.*","tool.write_file.*"],max_calls=10,
        expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),source="synthetic model HTTP and temporary project only")
    with httpx.Client(transport=httpx.MockTransport(provider)) as model_http:
        def build(**kwargs):
            return constructor(**{**kwargs,"api_key":"synthetic-evaluation-key","base_url":"https://offline.invalid/v1","http_client":model_http})
        monkeypatch.setattr(models,"ChatOpenAI",build)
        with TestClient(app) as http:
            remote=ApcoreClient(base_url="http://testserver",client=http)
            session=remote.create_intake_session(CreateIntakeSessionRequest(client_request_id="session",request_text=request,
                sources=(source,),project_id=project.id))
            ticket=remote.create_intake_attempt(session.session_id,CreateIntakeAttemptRequest(client_request_id="interpret",
                expected_version=session.version,preauth_id=grant.id,model_key="m27",proposal_recovery="one_correction" if recover_intake else "none"))
            interpreted=remote.execute_intake_attempt(ticket.attempt_id)
            assert interpreted.draft_id and remote.get_intake_draft(interpreted.draft_id).result.status=="draft"
            assert LocalClient().execute_intake_attempt(ticket.attempt_id)==interpreted and len(requests)==(2 if recover_intake else 1)
            assert budget.snapshot(session.reserved_task_id)["spent"]["total_tokens"]==150*(2 if recover_intake else 1)
            task=remote.confirm_intake_draft(interpreted.draft_id,ConfirmDraftRequest(client_request_id="confirm",title="synthetic",project_id=project.id))
            assert task.task_id==session.reserved_task_id
            if recover_intake:
                from apcore.tasks.intake_proposals import IntakeAdapter
                from apcore.tasks.proposal_runtime import _attempts
                reopened=TaskStore()
                with reopened._connection() as conn:
                    owner=IntakeAdapter().read(reopened,ticket.attempt_id,conn)
                    history=_attempts(conn,owner)
                assert [a.status for a in history]==["invalid","admitted"]
                assert all(a.revision_id is None for a in history)
                assert history[-1].draft_id==interpreted.draft_id
            revision=remote.get_task_revision(task.task_id,task.current_revision_id)
            assert revision.request_text==request and revision.required_checks[0].criterion==method
            planning_request=CreatePlanningJobRequest(client_request_id="planning",expected_revision_id=task.current_revision_id,
                preauth_id=grant.id,model_key="m27")
            planning=remote.create_planning_job(task.task_id,planning_request)
            job=remote.get_planning_job(planning.job_id)
            assert job.status=="proposed" and job.plan_id and len(requests)==(3 if recover_intake else 2)
            assert remote.create_planning_job(task.task_id,planning_request)==planning and len(requests)==(3 if recover_intake else 2)
            run=remote.queue_task_run(task.task_id,CreateRunRequest(client_request_id="run",revision_id=task.current_revision_id,plan_id=job.plan_id))
            executed=remote.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=grant.id))
            assert executed.status.value=="ended"
            if kind=="research":
                review_ticket=remote.create_review_job(run.run_id,CreateReviewJobRequest(client_request_id="review",expected_revision_id=task.current_revision_id,
                    criterion_id="criterion-1",model_key="m27",preauth_id=grant.id))
                reviewed=remote.run_review_job(review_ticket.job_id)
                assert reviewed.status=="reviewed" and reviewed.verdict=="passed"
                assert reviewed.inputs.artifact_text==workspace.joinpath(path).read_bytes().decode("utf-8")
                assert remote.run_review_job(review_ticket.job_id)==reviewed and len(requests)==(4 if recover_intake else 3)
            remote.supervise_task_run(run.run_id,SuperviseRunRequest(client_request_id="verify"))
            verification=remote.get_automatic_verification(run.run_id)
            assert verification.verdict=="passed"
            delivery=remote.get_task_delivery(verification.delivery_id)
            accepted=remote.accept_task_delivery(delivery.delivery_id,AcceptDeliveryRequest(expected_manifest=delivery.manifest_digest))
            assert accepted.decision=="accepted" and len(requests)==len(responses)
            if kind=="data":
                actual=json.loads(workspace.joinpath(path).read_text(encoding="utf-8"))
                assert (actual["valid_orders"],actual["duplicate_rows"],actual["invalid_rows"],actual["total_cny"])==(2,1,1,"30.50")
                assert delivery.checks[0].input_artifacts[0].digest==digest
                assert workspace.joinpath("sales.csv").read_bytes()==raw
    actions=TaskStore().run_actions(run.run_id)
    assert len(actions)==(2 if kind=="data" else 1) and all(a.state=="succeeded" for a in actions)
    assert preauth.get(grant.id).calls_used==len(responses)+len(actions)
    snap=budget.snapshot(task.task_id)
    assert snap["spent"]["total_tokens"]==150*len(responses) and snap["pending_calls"]==0
    code="""from apcore.sdk.client import LocalClient
import json,sys
client=LocalClient()
session=client.get_intake_session(sys.argv[1]);run=client.get_task_run(sys.argv[2]);delivery=client.get_task_delivery(sys.argv[3])
accepted=client.get_delivery_acceptance(delivery.delivery_id)
print(json.dumps({'task':session.confirmed_task_id,'run_task':run.task_id,'delivery_task':delivery.task_id,'decision':accepted.decision}))
"""
    child=subprocess.run([sys.executable,"-c",code,session.session_id,run.run_id,delivery.delivery_id],capture_output=True,text=True,
        encoding="utf-8",timeout=30,env={**os.environ,"PYTHONUTF8":"1"})
    assert child.returncode==0,child.stderr
    assert json.loads(child.stdout.strip().splitlines()[-1])=={"task":task.task_id,"run_task":task.task_id,"delivery_task":task.task_id,"decision":"accepted"}
