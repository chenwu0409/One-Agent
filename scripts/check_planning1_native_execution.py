"""Execute the unchanged real plan in a copy; never dispatch a model."""
import hashlib,json,os,shutil,uuid
from pathlib import Path
from datetime import datetime,timedelta,timezone

def digest_tree(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}

def main():
    base=Path(__file__).resolve().parents[1]/"docs/eval/one-agent-upgrade/M1"
    output=base/"B05-PLANNING1-NATIVE-EXECUTION.json"
    if output.exists():raise SystemExit("Inspect existing execution evidence; do not rerun")
    raw=(base/"B05-LIVE-PLANNING1.json").read_bytes();report=json.loads(raw)
    source=Path(report["runtime_root"])/"runtime";before=digest_tree(source)
    work=Path(os.environ["USERPROFILE"])/"Documents/Codex/oneagent-eval"/("plan1-native-"+uuid.uuid4().hex)
    work.mkdir(parents=True);shutil.copytree(source,work/"runtime")
    workspace=work/"workspace";workspace.mkdir()
    frozen=json.loads((base/"B05-LIVE-BATCH12.json").read_text(encoding="utf-8"));sources=frozen["frozen_input"]["sources"]
    assert len(sources)==1 and sources[0]["location"]=="options.txt"
    original=sources[0]["excerpt"].encode("utf-8");(workspace/"options.txt").write_bytes(original)
    os.environ["AP_HOME"]=str(work/"runtime");os.environ["AP_TRACE"]="0"
    from apcore.settings import get_settings
    from apcore import modelcall,preauth,budget
    get_settings.cache_clear()
    calls=[]
    def blocked(**kw):
        calls.append(True);raise RuntimeError("Model dispatch forbidden in native control")
    modelcall.call_model=blocked
    from apcore.tasks.store import TaskStore
    from apcore.tasks.orchestrator import execute_plan
    store=TaskStore();job=report["planning_job"];plan=store.get_plan(job["plan_id"])
    assert plan.model_dump(mode="json")==report["plan"]
    prior=budget.snapshot(job["task_id"])
    grant=preauth.register(scope=["tool.read_file.*","tool.write_file.*"],max_calls=3,
        expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),source="Synthetic workspace only; unchanged real plan native control")
    run=store.create_run(job["task_id"],job["revision_id"],"plan-v1",plan_id=job["plan_id"])
    result=execute_plan(store,run.run_id,owner="native-fixed-control",lease_seconds=60,workspace=workspace,preauth_id=grant.id)
    target=workspace/"report.txt";actual=target.read_bytes() if target.exists() else None
    actions=store.run_actions(run.run_id);after=budget.snapshot(job["task_id"])
    checks={"original_runtime_unchanged":before==digest_tree(source),"source_file_unchanged":(workspace/"options.txt").read_bytes()==original,
       "same_plan":result.plan_id==job["plan_id"],"same_task_revision":result.task_id==job["task_id"] and result.revision_id==job["revision_id"],
       "model_not_called":not calls,"budget_spend_unchanged":after["spent"]==prior["spent"],"all_three_actions_succeeded":len(actions)==3 and all(a.state=="succeeded" for a in actions)}
    record={"mode":"actual_frozen_plan_native_execution_only","runtime_root":str(work),"run_id":run.run_id,"run_status":result.status.value,
      "plan_id":job["plan_id"],"original_report_sha256":hashlib.sha256(raw).hexdigest(),"checks":checks,
      "report_equals_original_material":actual==original,"artifact_digest":hashlib.sha256(actual).hexdigest() if actual is not None else None,
      "actions":[a.model_dump(mode="json") for a in actions],"provider_requests":0,"actual_new_tokens":0,
      "current_total_tokens":83794,"authorized_ceiling":500000,"independent_semantic_review":"not_run","m1_status":"not_accepted","human_acceptance":None}
    with output.open("x",encoding="utf-8") as f:json.dump(record,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in record.items() if k not in ("actions","runtime_root")},ensure_ascii=True))
    return int(not all(checks.values()))
if __name__=="__main__":raise SystemExit(main())
