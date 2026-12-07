import os,json,importlib.util
from pathlib import Path
from datetime import datetime,timedelta,timezone
b=Path("docs/eval/one-agent-upgrade/M1");out=b/"B05-PLAN1-REVIEW-PREFLIGHT.json"
if out.exists():raise SystemExit("Existing preflight must be inspected")
r=json.loads((b/"B05-PLANNING1-NATIVE-EXECUTION.json").read_text(encoding="utf-8"));os.environ["AP_HOME"]=str(Path(r["runtime_root"])/"runtime");os.environ["AP_TRACE"]="0"
from apcore.settings import get_settings
get_settings.cache_clear()
from apcore import models,preauth
from apcore.sdk.client import LocalClient
from apcore.verification.semantic_models import CreateReviewJobRequest
from apcore.verification.review_jobs import _review_payload
client=LocalClient();run=client.get_task_run(r["run_id"])
spec=models.register_runtime_model(model="MiniMax-M2.7-highspeed",provider_key="minimax",base_url="https://offline.invalid/v1",api_key="synthetic",context_window=20000,max_output=5000)
grant=preauth.register(scope=["model."+spec.key],max_calls=1,expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),source="Preparation only; synthetic credential and zero network measurement")
ticket=client.create_review_job(run.run_id,CreateReviewJobRequest(client_request_id="original-criterion-review",expected_revision_id=run.revision_id,criterion_id="criterion-1",model_key=spec.key,preauth_id=grant.id))
job=client.get_review_job(ticket.job_id)
m=importlib.util.spec_from_file_location("measurement",Path("scripts/evaluate_m1_planning_recovery.py"));module=importlib.util.module_from_spec(m);m.loader.exec_module(module)
measurement=module.measure(_review_payload(job.inputs))
record={"mode":"zero_network_actual_artifact_review_preparation","runtime_root":r["runtime_root"],"run_id":run.run_id,"review_job_id":job.job_id,"review_status":job.status,"input_manifest_digest":job.input_manifest_digest,"artifact_is_actual_report":job.inputs.artifact_text==(Path(r["runtime_root"])/"workspace/report.txt").read_text(encoding="utf-8"),"measurement":measurement,"input_bound":20000,"output_cap":5000,"fixed_reservation":25000,"fits_wire":measurement["wire_bytes"]+512<=20000,"fits_remaining":25000<=416206,"provider_requests":0,"actual_new_tokens":0,"current_total_tokens":83794,"authorized_ceiling":500000,"m1_status":"not_accepted","limitation":"Prepared job has a synthetic endpoint; do not execute it against a real provider. Freeze a separate real review protocol and authorization before any paid dispatch."}
assert record["artifact_is_actual_report"]
with out.open("x",encoding="utf-8") as f:json.dump(record,f,ensure_ascii=False,indent=2)
print(json.dumps({k:v for k,v in record.items() if k not in ("runtime_root","limitation")},ensure_ascii=True))
