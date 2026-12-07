"""One explicit recheck using only the original task's unspent 20k allowance."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run",action="store_true")
    args=parser.parse_args()
    if not args.run:
        parser.error("--run is required; no dispatch")
    root=Path(__file__).resolve().parents[1]
    base=root/"docs/eval/one-agent-upgrade/M1"
    path=base/"B05-LIVE-REMAINING.json"
    if path.exists():
        parser.error("existing record must be reconciled; no repeated batch")
    previous=json.loads((base/"B05-LIVE-EVAL-RECHECK.json").read_text(encoding="utf-8"))
    measured=json.loads((base/"B05-LIVE-PREFLIGHT.json").read_text(encoding="utf-8"))
    if not measured["fits"] or not previous["all_usage_known"]:
        parser.error("no safe known allowance")
    import httpx
    from langchain_openai import ChatOpenAI
    from apcore import budget,preauth
    from apcore.credentials import effective_credential
    from apcore.models import register_runtime_model
    from apcore.settings import get_settings,load_budgets_config
    from apcore.tasks.store import TaskStore
    from apcore.verification.semantic_input import load_review_input
    from apcore.verification.review_jobs import get_review_job,resume_review_job,run_review_job
    from apcore.verification.semantic_models import ResumeReviewRequest
    from apcore.verification.automatic import verify_predefined_delivery

    credential=effective_credential("minimax")
    key=credential.api_key or get_settings().minimax_api_key
    endpoint=(credential.base_url or get_settings().minimax_base_url).rstrip("/")
    if not key.startswith("sk-cp-") or endpoint!="https://api.minimax.chat/v1":
        parser.error("inspected Token Plan access unavailable")
    os.environ["AP_HOME"]=str(Path(previous["runtime_root"])/"runtime")
    os.environ["AP_TRACE"]="0"
    get_settings.cache_clear()
    cfg=load_budgets_config()
    cfg["limits"]["task_budget"]={"max_total_tokens":20000}
    cfg["budgets"]["m27"]["output_reserve"]=measured["output_cap"]
    store=TaskStore();job=get_review_job(store,measured["job_id"])
    _,current=load_review_input(store,job.run_id,job.criterion_id)
    before=budget.snapshot(job.task_id)
    if (job.task_id!=measured["task_id"] or job.version!=measured["job_version"] or job.status!="unknown"
            or len(job.attempts)!=1 or job.attempts[0].dispatch_state!="response_received"
            or current.manifest_digest()!=measured["input_manifest_digest"]
            or before["spent"]["total_tokens"]!=measured["prior_tokens"]
            or before["pending_calls"] or before["unknown_calls"]
            or before["spent"]["total_tokens"]+measured["reservation_total"]>20000):
        parser.error("original job/material/shared allowance changed; no dispatch")
    spec=register_runtime_model(model="MiniMax-M2.7-highspeed",base_url=endpoint,api_key=key,provider_key="minimax",
        context_window=measured["input_upper_bound"],max_output=measured["output_cap"])
    if spec.key!=job.model_key:
        parser.error("exact original model identity differs")
    files=["src/apcore/verification/review_jobs.py","src/apcore/verification/semantic_models.py","src/apcore/modelcall.py",
        "src/apcore/models.py","src/apcore/execution/models.py","scripts/recheck_m1_review.py"]
    identities={n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in files}
    record={"mode":"original_allowance_one_known_recheck","status":"admitted_not_dispatched","prior_tokens":before["spent"]["total_tokens"],
        "batch_limit":20000,"reservation_total":measured["reservation_total"],"input_cap":measured["input_upper_bound"],"output_cap":measured["output_cap"],
        "task_id":job.task_id,"job_id":job.job_id,"before_budget":before,"before_job":job.model_dump(mode="json"),
        "source_identities":identities,"requests":0,"cost_cny":None,"quality_score":None,"m1_status":"not_accepted"}
    def save():
        raw=json.dumps(record,ensure_ascii=False,indent=2)
        if key in raw: raise RuntimeError("secret present in result; refusing write")
        path.write_text(raw+"\n",encoding="utf-8")
    def guard(request):
        if (record["requests"] or str(request.url)!=endpoint+"/chat/completions"
                or hashlib.sha256(request.content).hexdigest()!=measured["body_digest"]):
            raise RuntimeError("fixed request differs from measured input")
        record["requests"]=1;record["status"]="dispatched_usage_unknown";save()
    def received(response):
        response.read();record["http_status"]=response.status_code
        if response.status_code==200:
            data=response.json();usage=data.get("usage",{})
            record["usage"]={n:usage.get(n) for n in ("prompt_tokens","completion_tokens","total_tokens")}
            record["response_model"]=data.get("model")
            choices=data.get("choices",[])
            record["finish_reason"]=choices[0].get("finish_reason") if choices else None
            record["response_content"]=choices[0].get("message",{}).get("content") if choices else None
        save()
    save()
    try:
        grant=preauth.register(scope=["model."+spec.key],max_calls=1,
            expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),
            source="user approved 20000 total tokens; same task remaining allowance, one explicit review recheck",granted_by="user")
        resumed=resume_review_job(store,job.job_id,ResumeReviewRequest(client_request_id="remaining-measured-once",
            expected_version=job.version,preauth_id=grant.id))
        record["resumed_version"]=resumed.version;save()
        with httpx.Client(timeout=60,follow_redirects=False,trust_env=False,event_hooks={"request":[guard],"response":[received]}) as transport:
            model=ChatOpenAI(model=spec.model,api_key=key,base_url=endpoint,max_tokens=measured["output_cap"],temperature=0,
                max_retries=0,timeout=60,http_client=transport,extra_body={"thinking":{"type":"disabled"}})
            reviewed=run_review_job(store,job.job_id,model_factory=lambda _:model)
        record["after_job"]=reviewed.model_dump(mode="json")
        record["verification"]=verify_predefined_delivery(store,reviewed.run_id).model_dump(mode="json")
        record["status"]="completed_with_recorded_result"
    except Exception as exc:
        record["error_type"]=type(exc).__name__;record["status"]="stopped"
    finally:
        record["after_budget"]=budget.snapshot(job.task_id)
        record["source_identities_unchanged"]=all(hashlib.sha256((root/n).read_bytes()).hexdigest()==digest for n,digest in identities.items())
        record["total_tokens"]=record["after_budget"]["spent"]["total_tokens"]
        record["usage_known"]=not record["after_budget"]["unknown_calls"] and not record["after_budget"]["pending_calls"]
        save()
    print(json.dumps({"status":record["status"],"total_tokens":record["total_tokens"],"requests":record["requests"],
        "review_verdict":record.get("after_job",{}).get("verdict"),"verification":record.get("verification",{}).get("verdict")},ensure_ascii=False))
    return int(record["status"]=="stopped")


if __name__=="__main__":
    raise SystemExit(main())
