"""Single frozen review of actual artifact; preflight uses MockTransport only."""
import argparse,os,json,hashlib,shutil,uuid,importlib.util
from pathlib import Path
from datetime import datetime,timedelta,timezone
CARRIED=83794
CEILING=500000
INPUT_BOUND=20000
OUTPUT_CAP=5000
MODEL="MiniMax-M2.7-highspeed"
PROTOCOL="docs/eval/one-agent-upgrade/M1/B05-REAL-REVIEW1-PROTOCOL.md"

def identities(root):
    paths=set((root/"src/apcore").rglob("*.py"))
    paths.update(root/p for p in [PROTOCOL,"scripts/evaluate_m1_real_review1.py","scripts/evaluate_m1_planning_recovery.py","requirements.lock.txt","config/models.yaml","config/budgets.yaml","docs/contracts/semantic-review.md"])
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}

def tree(root):return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}

def main():
    parser=argparse.ArgumentParser();modes=parser.add_mutually_exclusive_group(required=True);modes.add_argument("--preflight",action="store_true");modes.add_argument("--run",action="store_true");args=parser.parse_args()
    root=Path(__file__).resolve().parents[1];b=root/"docs/eval/one-agent-upgrade/M1";pre=b/"B05-REAL-REVIEW1-PREFLIGHT.json";out=b/("B05-LIVE-REVIEW1.json" if args.run else pre.name)
    if out.exists():parser.error("Existing result must be reconciled, never overwritten")
    seed=json.loads((b/"B05-PLANNING1-NATIVE-EXECUTION.json").read_text(encoding="utf-8"));prior=json.loads((b/"B05-PLANNING1-RECONCILIATION.json").read_text(encoding="utf-8"))
    assert prior["current_total_tokens"]==CARRIED
    hashes=identities(root)
    if args.run:
        reconciled=b/"B05-REAL-REVIEW1-PREFLIGHT-RECONCILED.json"
        frozen=json.loads((reconciled if reconciled.exists() else pre).read_text(encoding="utf-8"));assert frozen["source_identities"]==hashes and frozen["admitted"]
    key="synthetic";endpoint="https://offline.invalid/v1"
    if args.run:
        from apcore.credentials import effective_credential
        from apcore.settings import get_settings
        credential=effective_credential("minimax");key=credential.api_key or get_settings().minimax_api_key;endpoint=(credential.base_url or get_settings().minimax_base_url).rstrip("/")
        assert key.startswith("sk-cp-") and endpoint=="https://api.minimax.chat/v1"
    original=Path(seed["runtime_root"]);original_before=tree(original)
    if args.run:
        work=Path(frozen["runtime_root"])
    else:
        work=Path(os.environ["USERPROFILE"])/"Documents/Codex/oneagent-eval"/("review1-"+uuid.uuid4().hex);work.mkdir(parents=True)
        planning=json.loads((b/"B05-LIVE-PLANNING1.json").read_text(encoding="utf-8"))
        shutil.copytree(Path(planning["runtime_root"])/"runtime",work/"runtime")
        (work/"workspace").mkdir();shutil.copy2(original/"workspace/options.txt",work/"workspace/options.txt")
    os.environ["AP_HOME"]=str(work/"runtime");os.environ["AP_TRACE"]="0"
    from apcore import models,preauth,projects,budget
    from apcore.settings import get_settings,load_budgets_config
    from apcore.tasks.store import TaskStore
    from apcore.sdk.client import LocalClient
    from apcore.verification.semantic_models import CreateReviewJobRequest
    from apcore.verification.review_jobs import _review_payload,run_review_job
    from apcore.verification.automatic import verify_predefined_delivery
    get_settings.cache_clear();store=TaskStore()
    planning=json.loads((b/"B05-LIVE-PLANNING1.json").read_text(encoding="utf-8"));task=store.get_task(planning["task_id"])
    if args.run:
        run=store.get_run(frozen["run_id"])
    else:
        from apcore.tasks.orchestrator import execute_plan
        grant_tools=preauth.register(scope=["tool.read_file.*","tool.write_file.*"],max_calls=3,expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),source="Same frozen plan in clean synthetic workspace; no model")
        queued=store.create_run(task.task_id,task.current_revision_id,"plan-v1",plan_id=planning["planning_job"]["plan_id"])
        run=execute_plan(store,queued.run_id,owner="real-review-control",lease_seconds=60,workspace=work/"workspace",preauth_id=grant_tools.id)
        assert (work/"workspace/report.txt").read_bytes()==(original/"workspace/report.txt").read_bytes()
    registry=projects.ledger_path();data=json.loads(registry.read_text(encoding="utf-8"))
    for project in data["projects"]:
        if project["id"]==task.project_id:project["root"]=str(work/"workspace")
    registry.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
    baseline=budget.snapshot(task.task_id)["spent"];cfg=load_budgets_config();cfg["limits"]["task_budget"]={"max_total_tokens":baseline["total_tokens"]+CEILING-CARRIED}
    spec=models.register_runtime_model(model=MODEL,provider_key="minimax",base_url=endpoint,api_key=key,context_window=INPUT_BOUND,max_output=OUTPUT_CAP)
    client=LocalClient()
    if args.run and frozen.get("real_job_id"):
        job=client.get_review_job(frozen["real_job_id"])
        assert not job.dry and job.status=="queued" and not job.dispatch_claimed and not job.attempts
        assert job.input_manifest_digest==frozen["input_manifest_digest"]
        assert job.model_key==spec.key
    else:
        grant=preauth.register(scope=["model."+spec.key],max_calls=1,expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),source="User-approved cumulative500k; frozen real artifact review once; no tools")
        ticket=client.create_review_job(run.run_id,CreateReviewJobRequest(client_request_id="real-review1" if args.run else "dry-review1",expected_revision_id=run.revision_id,criterion_id="criterion-1",model_key=spec.key,preauth_id=grant.id,dry=not args.run))
        job=client.get_review_job(ticket.job_id)
    module_spec=importlib.util.spec_from_file_location("measured",root/"scripts/evaluate_m1_planning_recovery.py");measure=importlib.util.module_from_spec(module_spec);module_spec.loader.exec_module(measure)
    measured=measure.measure(_review_payload(job.inputs));snap=budget.snapshot(task.task_id)
    admitted=measured["wire_bytes"]+512<=INPUT_BOUND and not snap["pending_calls"] and not snap["unknown_calls"] and INPUT_BOUND+OUTPUT_CAP<=CEILING-CARRIED
    if args.run:assert measured==frozen["measurement"]
    record={"status":"prepared" if args.run else "preflight_complete","admitted":admitted,"source_identities":hashes,"measurement":measured,"runtime_root":str(work),"run_id":run.run_id,"job_id":job.job_id,"input_manifest_digest":job.input_manifest_digest,"material_digest":job.material_digest,"baseline_spent":baseline,"transport_requests":0,"provider_requests":0,"actual_new_tokens":0,"current_total_tokens":CARRIED,"authorized_ceiling":CEILING,"m1_status":"not_accepted","cost_cny":None,"independent_review":"not_performed","human_acceptance":None}
    def save():
        raw=json.dumps(record,ensure_ascii=False,indent=2)
        if args.run and key in raw:raise RuntimeError("secret in report")
        pending=out.with_suffix(".pending.json");pending.write_text(raw,encoding="utf-8");os.replace(pending,out)
    with out.open("x",encoding="utf-8") as marker:marker.write("{}")
    save()
    if args.preflight:print(json.dumps({"admitted":admitted,**measured,"provider_requests":0}));return int(not admitted)
    assert admitted
    import httpx
    from langchain_openai import ChatOpenAI
    def guard(request):
        assert not record["transport_requests"] and str(request.url)==endpoint+"/chat/completions"
        assert hashlib.sha256(request.content).hexdigest()==measured["request_digest"] and identities(root)==hashes
        record["transport_requests"]=record["provider_requests"]=1;record["status"]="dispatched_usage_unresolved";save()
    def received(response):
        response.read();record["http_status"]=response.status_code
        if response.status_code==200:
            body=response.json();record["response_model"]=body.get("model");record["usage"]=body.get("usage")
        save()
    with httpx.Client(timeout=60,follow_redirects=False,trust_env=False,event_hooks={"request":[guard],"response":[received]}) as transport:
        try:
            def factory(k):return ChatOpenAI(model=MODEL,base_url=endpoint,api_key=key,temperature=0,max_tokens=OUTPUT_CAP,max_retries=0,streaming=False,timeout=60,http_client=transport)
            result=run_review_job(store,job.job_id,model_factory=factory)
            record["review"]=result.model_dump(mode="json",exclude={"inputs","attempts"});record["attempts"]=[a.model_dump(mode="json",exclude={"response_text"}) for a in result.attempts]
            record["verification"]=verify_predefined_delivery(store,run.run_id).model_dump(mode="json")
            record["status"]="recorded"
        except Exception as exc:record["status"]="stopped";record["error_type"]=type(exc).__name__
        finally:
            snap=budget.snapshot(task.task_id);record["budget_snapshot"]=snap;delta=snap["spent"]["total_tokens"]-baseline["total_tokens"]
            record["actual_new_tokens"]=delta;record["current_total_tokens"]=CARRIED+delta;record["overall_total_tokens"]=25607+CARRIED+delta
            phases=[{"requests":record["transport_requests"],"http_status":record.get("http_status"),"usage":record.get("usage")}]
            record["usage_known"]=measure.reconcile_usage(snap,phases,baseline)
            record["original_runtime_unchanged"]=original_before==tree(original);record["source_unchanged"]=identities(root)==hashes
            if not record["usage_known"]:record["status"]="stopped_usage_unresolved"
            save()
    print(json.dumps({k:record.get(k) for k in ("status","actual_new_tokens","current_total_tokens","usage_known","review","verification")},ensure_ascii=True))
    return int(record["status"].startswith("stopped"))
if __name__=="__main__":raise SystemExit(main())
