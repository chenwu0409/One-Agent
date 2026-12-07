"""Frozen third baseline: one attempt per stage; initial 20k, authorized ceiling 100k."""
import argparse
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile


class BatchStop(RuntimeError):
    pass


class AllowanceStop(RuntimeError):
    pass


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--run",action="store_true")
    args=parser.parse_args()
    if not args.run: parser.error("--run required; no dispatch")
    root=Path(__file__).resolve().parents[1];base=root/"docs/eval/one-agent-upgrade/M1";output=base/"B05-LIVE-BATCH11.json"
    carried_tokens=68957
    carried_evidence={"path":"B05-LIVE-BATCH10.json","tokens":68957,"sha256":hashlib.sha256((base/"B05-LIVE-BATCH10.json").read_bytes()).hexdigest()}
    if output.exists(): parser.error("existing batch must be reconciled; never repeat automatically")
    import httpx
    from langchain_openai import ChatOpenAI
    from apcore import models,budget,preauth,projects
    from apcore.credentials import effective_credential
    from apcore.settings import get_settings,load_budgets_config
    from apcore.sdk.client import LocalClient
    from apcore.capabilities import default_registry
    from apcore.tasks.models import SourceRef,RevisionSpec
    from apcore.tasks.store import TaskStore
    from apcore.tasks.intake import _intake_payload
    from apcore.tasks.planner import _planning_payload
    from apcore.tasks.api_models import (CreateIntakeSessionRequest,CreateIntakeAttemptRequest,ConfirmDraftRequest,
        CreatePlanningJobRequest,CreateRunRequest,ExecuteRunRequest,SuperviseRunRequest,CreateTaskRequest,CreatePlanRequest)
    from apcore.tasks.planning import PlanProposal,StepSpec,LiteralInput
    from apcore.criteria import ArtifactRequirement,SemanticReview
    from apcore.verification.review_jobs import _review_payload
    from apcore.verification.semantic_models import CreateReviewJobRequest
    credential=effective_credential("minimax");key=credential.api_key or get_settings().minimax_api_key
    endpoint=(credential.base_url or get_settings().minimax_base_url).rstrip("/")
    if not key.startswith("sk-cp-") or endpoint!="https://api.minimax.chat/v1": parser.error("inspected Token Plan unavailable")
    previous=json.loads((base/"B05-LIVE-BATCH10.json").read_text(encoding="utf-8"))
    if not previous["usage_known"] or previous["overall_total_tokens"]!=94564 or previous["new_total_tokens"]!=68957: parser.error("prior result requires reconciliation")
    home=Path(tempfile.mkdtemp(prefix="oneagent-m1-batch2-"));os.environ["AP_HOME"]=str(home/"runtime");os.environ["AP_TRACE"]="0";os.environ["AP_MAEF_OFFLINE"]="1"
    get_settings.cache_clear();cfg=load_budgets_config();cfg["limits"]["task_budget"]={"max_total_tokens":100000}
    model_name="MiniMax-M2.7-highspeed";model_key="minimax:"+model_name
    models.register_runtime_model(model=model_name,base_url=endpoint,api_key=key,provider_key="minimax",context_window=8000,max_output=2500)
    files=["src/apcore/tasks/repair_evidence.py","src/apcore/criteria.py","src/apcore/tools.py","src/apcore/tasks/intake.py","src/apcore/tasks/planner.py","src/apcore/verification/review_jobs.py",
        "src/apcore/verification/semantic_models.py","src/apcore/modelcall.py","src/apcore/models.py","src/apcore/execution/models.py","scripts/evaluate_m1_batch11.py"]
    identities={n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in files}
    record={"status":"running","mode":"research02_bounded_actual_product_path","prior_tokens":25607,"new_token_limit":100000,
        "model":model_name,"temperature":0,"runtime_root":str(home),"carried_evidence":carried_evidence,"source_identities":identities,"task_ids":[],"cases":[],"phases":[],
        "quality_score":None,"cost_cny":None,"supervision_seconds":None,"m1_status":"not_accepted","human_acceptance":None,"independent_review":"not_performed"}
    def save():
        text=json.dumps(record,ensure_ascii=False,indent=2)
        if key in text: raise BatchStop("secret in evidence")
        output.write_text(text+"\n",encoding="utf-8")
    def snapshots(): return {task:budget.snapshot(task) for task in record["task_ids"]}
    def spent(): return carried_tokens+sum(s["spent"]["total_tokens"] for s in snapshots().values())
    def add_task(task_id):
        if task_id not in record["task_ids"]: record["task_ids"].append(task_id)
        save()
    current=None
    def guard(request):
        if (current is None or current["requests"] or str(request.url)!=endpoint+"/chat/completions"
                or hashlib.sha256(request.content).hexdigest()!=current["request_digest"]): raise BatchStop("request differs from frozen measurement")
        states=snapshots()
        if (any(s["unknown_calls"] for s in states.values())
                or carried_tokens+sum(s["spent"]["total_tokens"]+s["reserved"]["total_tokens"] for s in states.values())>record["new_token_limit"]):
            raise BatchStop("aggregate reservation exceeds batch limit")
        current["requests"]=1;current["status"]="dispatched_usage_unknown";save()
    def received(response):
        response.read();current["http_status"]=response.status_code
        if response.status_code==200:
            data=response.json();current["response_model"]=data.get("model");current["usage"]=data.get("usage")
            choices=data.get("choices",[]);current["finish_reason"]=choices[0].get("finish_reason") if choices else None
            current["response_content"]=choices[0].get("message",{}).get("content") if choices else None
        save()
    original_ctor=ChatOpenAI
    with httpx.Client(timeout=60,follow_redirects=False,trust_env=False,event_hooks={"request":[guard],"response":[received]}) as live_http:
        def factory(**kwargs): return original_ctor(**{**kwargs,"http_client":live_http,"temperature":0,"timeout":60})
        models.ChatOpenAI=factory
        def phase(name,task_id,payload,output_cap,operation):
            nonlocal current
            if any(hashlib.sha256((root/n).read_bytes()).hexdigest()!=h for n,h in identities.items()): raise BatchStop("source changed")
            states=snapshots()
            if any(s["pending_calls"] or s["unknown_calls"] for s in states.values()): raise BatchStop("usage unresolved")
            measured={}
            def capture(request):
                measured["wire_bytes"]=len(request.content);measured["digest"]=hashlib.sha256(request.content).hexdigest()
                return httpx.Response(200,json={"id":"local-measurement","object":"chat.completion","model":model_name,
                    "choices":[{"index":0,"message":{"role":"assistant","content":"{}"},"finish_reason":"stop"}],
                    "usage":{"prompt_tokens":0,"completion_tokens":0,"total_tokens":0}})
            with httpx.Client(transport=httpx.MockTransport(capture)) as local:
                probe=original_ctor(model=model_name,api_key="synthetic-measurement",base_url="https://offline.invalid/v1",
                    temperature=0,max_tokens=output_cap,max_retries=0,streaming=False,http_client=local)
                probe.bind(extra_body={"reasoning_split":True}).invoke(payload)
            upper=measured["wire_bytes"]+512
            current={"name":name,"task_id":task_id,"input_upper_bound":upper,"output_cap":output_cap,"reservation_total":upper+output_cap,
                "request_digest":measured["digest"],"prior_batch_tokens":spent(),"requests":0,"status":"not_dispatched"}
            record["phases"].append(current);save()
            required=spent()+upper+output_cap
            while required>record["new_token_limit"] and record["new_token_limit"]<100000:
                record.setdefault("allowance_extensions",[]).append({"from":record["new_token_limit"],"to":record["new_token_limit"]+20000,"phase":name,"required_reservation":required,"reason":"explicit user ceiling 100000; no additional attempts"})
                record["new_token_limit"]+=20000
                save()
            if required>record["new_token_limit"]:
                current["status"]="not_run_budget";save();raise AllowanceStop("insufficient authorized allowance")
            models.register_runtime_model(model=model_name,base_url=endpoint,api_key=key,provider_key="minimax",context_window=upper,max_output=output_cap)
            cfg["budgets"]["m27"]["output_reserve"]=output_cap
            result=operation()
            states=snapshots();current["after_batch_tokens"]=spent()
            if any(s["pending_calls"] or s["unknown_calls"] for s in states.values()): save();raise BatchStop("provider usage unresolved")
            if current["requests"] and current.get("response_model")!=model_name: save();raise BatchStop("model identity changed")
            current["status"]="known_result" if current["requests"] else "not_dispatched_control";save()
            print(json.dumps({"phase":name,"requests":current["requests"],"new_batch_tokens":spent()},ensure_ascii=False),flush=True)
            return result
        client=LocalClient();store=TaskStore()
        grant=preauth.register(scope=["model."+model_key,"tool.write_file.*","tool.read_file.*","tool.read_file_chunk.*"],max_calls=20,
            expires_at=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat(),source="explicit user-approved third baseline: initial 20000, autonomous ceiling 100000 tokens; temporary files only",granted_by="user")
        facts="方案A支持本地低并发，复用现有电脑；软件许可费0元，维护工时及电费未知。方案B要求独立集群；集群租赁每月500元，运维工时未知。"
        source=SourceRef(source_id="options",location="options.txt",excerpt=facts)
        def project(name):
            directory=home/name;directory.mkdir();directory.joinpath("options.txt").write_bytes(facts.encode("utf-8"))
            return projects.create_project(name=name,root=str(directory)),directory
        def interpret_case(case,request,sources,proj=None):
            session=client.create_intake_session(CreateIntakeSessionRequest(client_request_id=case["case_id"],request_text=request,sources=sources,project_id=proj.id if proj else None))
            add_task(session.reserved_task_id);case["session"]=session.model_dump(mode="json")
            ticket=client.create_intake_attempt(session.session_id,CreateIntakeAttemptRequest(client_request_id="once",expected_version=session.version,model_key=model_key,preauth_id=grant.id))
            attempt=phase(case["case_id"]+":intake",session.reserved_task_id,_intake_payload(session.request_text,session.sources),2500,
                lambda:client.execute_intake_attempt(ticket.attempt_id))
            case["attempt"]=attempt.model_dump(mode="json");draft=client.get_intake_draft(attempt.draft_id) if attempt.draft_id else None
            case["draft"]=draft.model_dump(mode="json") if draft else None;save();return draft
        def review_run(case,run):
            revision=client.get_task_revision(run.task_id,run.revision_id)
            if len(revision.required_checks)!=1 or not isinstance(revision.required_checks[0].criterion,SemanticReview):
                case["status"]="verification_contract_not_supported";return
            ticket=client.create_review_job(run.run_id,CreateReviewJobRequest(client_request_id="once",expected_revision_id=run.revision_id,
                criterion_id=revision.required_checks[0].criterion.id,model_key=model_key,preauth_id=grant.id))
            job=client.get_review_job(ticket.job_id)
            reviewed=phase(case["case_id"]+":review",run.task_id,_review_payload(job.inputs),1500,lambda:client.run_review_job(job.job_id))
            case["review"]=reviewed.model_dump(mode="json")
            client.supervise_task_run(run.run_id,SuperviseRunRequest(client_request_id="publish"))
            verification=client.get_automatic_verification(run.run_id);case["verification"]=verification.model_dump(mode="json")
            case["delivery"]=client.get_task_delivery(verification.delivery_id).model_dump(mode="json") if verification.delivery_id else None
            case["status"]="recorded_"+verification.verdict;save()
        save()
        try:
            for case_id in ["RESEARCH-02"]:
                case={"case_id":case_id,"status":"started","goal_verdict":"requires_independent_assessment"};record["cases"].append(case);save()
                try:
                    if case_id=="RESEARCH-02":
                        proj,directory=project("normal")
                        request="比较两种方案，优先本地低并发且成本可控。请保存为report.txt；将适用性、已知成本条件、未知成本及有依据推荐作为一个综合验收项，只核对给定材料，不补未知费用或外部真实性结论。"
                        case["base_request"]="比较两种方案，优先本地低并发且成本可控。";case["variant"]="bounded_delivery_request"
                        draft=interpret_case(case,request,(source,),proj)
                        if draft is None or draft.result.status!="draft": case["status"]="intake_not_ready";save();continue
                        if len(draft.result.proposal.criteria)!=1 or len(draft.result.proposal.required_checks)!=1:
                            case["status"]="requested_comprehensive_check_not_preserved";save();continue
                        task=client.confirm_intake_draft(draft.draft_id,ConfirmDraftRequest(client_request_id="confirm",title="真实固定样本",project_id=proj.id));case["task"]=task.model_dump(mode="json")
                        revision=client.get_task_revision(task.task_id,task.current_revision_id)
                        ticket=phase(case_id+":planning",task.task_id,_planning_payload(revision,default_registry()),5000,
                            lambda:client.create_planning_job(task.task_id,CreatePlanningJobRequest(client_request_id="once",expected_revision_id=task.current_revision_id,model_key=model_key,preauth_id=grant.id)))
                        planning=client.get_planning_job(ticket.job_id);case["planning"]=planning.model_dump(mode="json")
                        if planning.status!="proposed" or not planning.plan_id: case["status"]="planning_not_ready";save();continue
                        plan=client.get_task_plan(planning.plan_id);case["plan"]=plan.model_dump(mode="json")
                        allowed=True
                        for step in plan.steps:
                            binding=step.inputs.get("path")
                            if (step.capability not in {"read_file","read_file_chunk","write_file"} or not isinstance(binding,LiteralInput)
                                    or binding.value not in {"options.txt","report.txt"} or (step.capability=="write_file" and binding.value!="report.txt")): allowed=False
                        if not allowed: case["status"]="plan_outside_fixed_file_scope";save();continue
                        run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id="run",revision_id=task.current_revision_id,plan_id=plan.plan_id))
                        executed=client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=grant.id));case["run"]=executed.model_dump(mode="json")
                        if executed.status.value!="ended": case["status"]="execution_not_ended";save();continue
                        review_run(case,run)
                    elif case_id=="DATA-03":
                        data=SourceRef(source_id="sales",location="synthetic sales.csv",excerpt="id,amount,currency\nA,10,CNY\nB,20,USD\n没有汇率和汇总口径。")
                        draft=interpret_case(case,"汇总销售额。",(data,))
                        case["status"]="intake_"+(draft.result.status if draft else "unavailable");save()
                    else:
                        proj,directory=project("counterexample")
                        method=SemanticReview(id="criterion-1",rubric=("结论须与来源相符，阶段二进行中、阶段三仅计划", "不存在的引用不可作为已核实事实"),source_ids=("options",))
                        task=client.create_task(CreateTaskRequest(client_request_id="counterexample",title="固定错误报告",project_id=proj.id,
                            spec=RevisionSpec(request_text="核验研究报告的关键结论。",objective="核对给定来源",criteria=("主张及引用符合给定材料",),source_refs=(source,),required_checks=(ArtifactRequirement(path="report.txt",criterion=method),))))
                        add_task(task.task_id);case["task"]=task.model_dump(mode="json")
                        content="三个阶段均已完成并整体上线。[options]\n不存在的来源[missing]：权威审计已确认全部上线。"
                        plan=client.create_task_plan(task.task_id,CreatePlanRequest(client_request_id="fixed-fixture",expected_revision_id=task.current_revision_id,
                            proposal=PlanProposal(rationale="frozen erroneous artifact; not a model-generated plan",steps=(StepSpec(id="save",objective="保存固定反例",capability="write_file",acceptance_ids=("criterion-1",),inputs={"path":LiteralInput(value="report.txt"),"content":LiteralInput(value=content)}),))))
                        run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id="run",revision_id=task.current_revision_id,plan_id=plan.plan_id))
                        client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=grant.id));review_run(case,run)
                except AllowanceStop:
                    case["status"]="not_run_remaining_budget";save()
                except BatchStop:
                    raise
                except Exception as exc:
                    case["status"]="stopped_case";case["error_type"]=type(exc).__name__;save()
                    if any(s["pending_calls"] or s["unknown_calls"] for s in snapshots().values()): raise BatchStop("usage unresolved after case")
            record["status"]="completed_with_recorded_results"
        except BatchStop as exc:
            record["status"]="stopped";record["reason"]=str(exc)
        finally:
            models.ChatOpenAI=original_ctor
            record["budget_snapshots"]=snapshots();record["delta_total_tokens"]=spent()-carried_tokens;record["new_total_tokens"]=spent();record["overall_total_tokens"]=25607+spent()
            record["usage_known"]=all(not s["pending_calls"] and not s["unknown_calls"] for s in record["budget_snapshots"].values())
            record["source_identities_unchanged"]=all(hashlib.sha256((root/n).read_bytes()).hexdigest()==h for n,h in identities.items());save()
    print(json.dumps({"status":record["status"],"new_tokens":record["new_total_tokens"],"overall_tokens":record["overall_total_tokens"],"cases":[(c["case_id"],c["status"]) for c in record["cases"]]},ensure_ascii=False))
    return int(record["status"]=="stopped")


if __name__=="__main__":
    raise SystemExit(main())
