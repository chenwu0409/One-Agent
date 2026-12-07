import os,json,hashlib
from pathlib import Path
base=Path("docs/eval/one-agent-upgrade/M1");source=base/"B05-LIVE-PLANNING1.json";output=base/"B05-PLANNING1-RECONCILIATION.json"
if output.exists():raise SystemExit("existing reconciliation must be inspected")
raw=source.read_bytes();r=json.loads(raw);os.environ["AP_HOME"]=str(Path(r["runtime_root"])/"runtime");os.environ["AP_TRACE"]="0"
from apcore.settings import get_settings
from apcore import budget
from apcore.tasks.store import TaskStore
from apcore.tasks.planning_jobs import get_job
from apcore.tasks.proposal_attempts import _attempts
get_settings.cache_clear();store=TaskStore();job=get_job(store,r["ticket"]["job_id"])
plan=store.get_plan(job.plan_id)
with store._connection() as conn: attempts=_attempts(conn,job)
snapshot=budget.snapshot(job.task_id)
checks={"job_matches_report":job.model_dump(mode="json")==r["planning_job"],"plan_matches_report":plan.model_dump(mode="json")==r["plan"],"single_admitted_attempt":len(attempts)==1 and attempts[0].status=="admitted","attempt_plan_matches":attempts[0].plan_id==job.plan_id,"same_task_revision":attempts[0].task_id==job.task_id and attempts[0].revision_id==job.revision_id,"known_metering":attempts[0].metering_state=="known","budget_unchanged":all(snapshot[k]==r["budget_snapshot"][k] for k in ("spent","reserved","pending_calls","unknown_calls")),"no_unresolved_calls":snapshot["pending_calls"]==snapshot["unknown_calls"]==0}
usage=r["phases"][0]["usage"];delta=snapshot["spent"]["total_tokens"]-r["baseline_spent"]["total_tokens"]
checks["http_attempt_ledger_agree"]=delta==usage["total_tokens"]==attempts[0].input_tokens+attempts[0].output_tokens==7819
checks["original_report_unchanged"]=source.read_bytes()==raw
assert all(checks.values()),checks
out={"status":"reconciled","original_report_sha256":hashlib.sha256(raw).hexdigest(),"original_driver_status":r["status"],"original_error_type":r["error_type"],"cause":"PlanningAdapter.read returns ProposalOwner, but planning compatibility _attempts expects PlanningJob; postprocessing only","checks":checks,"provider_requests":0,"actual_new_tokens":0,"prior_run_actual_tokens":delta,"current_total_tokens":r["new_total_tokens"],"historical_overall_tokens":r["overall_total_tokens"],"authorized_ceiling":500000,"remaining_tokens":500000-r["new_total_tokens"],"planning_status":job.status,"plan_id":job.plan_id,"correction_effect":"not_needed","proposal_attempts":[a.model_dump(mode="json",exclude={"input_messages","response_text"}) for a in attempts],"m1_status":"not_accepted","independent_review":"not_performed","business_execution":"not_run"}
with output.open("x",encoding="utf-8") as f:json.dump(out,f,ensure_ascii=False,indent=2)
print(json.dumps({k:v for k,v in out.items() if k not in ("proposal_attempts","checks")},ensure_ascii=True))
