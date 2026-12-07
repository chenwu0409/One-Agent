import json,os,importlib.util
from pathlib import Path
from datetime import datetime,timedelta,timezone
b=Path("docs/eval/one-agent-upgrade/M1");output=b/"B05-REPAIR1-PREFLIGHT.json"
if output.exists():raise SystemExit("Read prior preparation; do not recreate")
r=json.loads((b/"B05-LIVE-REVIEW1.json").read_text(encoding="utf-8"));os.environ["AP_HOME"]=str(Path(r["runtime_root"])/"runtime")
from apcore.settings import get_settings
get_settings.cache_clear()
from apcore import models,preauth,budget
from apcore.tasks.store import TaskStore
from apcore.tasks.repair_evidence import load_repair_evidence
from apcore.tasks.planner import _planning_payload
from apcore.capabilities import default_registry
from apcore.tasks.repair import create_cycle,get_cycle
from apcore.tasks.api_models import CreateRepairCycleRequest
s=TaskStore();run=s.get_run(r["run_id"]);e=load_repair_evidence(s,run.task_id,run.revision_id,r["verification"]["delivery_id"])
model=models.register_runtime_model(model="MiniMax-M2.7-highspeed",base_url="https://api.minimax.chat/v1",api_key="synthetic-unused-in-preparation",provider_key="minimax",context_window=53000,max_output=5000)
g=preauth.register(scope=["model."+model.key],max_calls=1,expires_at=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat(),source="Preparation for one bounded repair planning evaluation under user-approved cumulative500k; no dispatch at creation")
ticket=create_cycle(s,run.run_id,CreateRepairCycleRequest(client_request_id="one-real-failure-repair",model_key=model.key,planning_preauth_id=g.id))
c=get_cycle(s,ticket.cycle_id);payload=_planning_payload(s.get_revision(run.revision_id),default_registry(),e)
sp=importlib.util.spec_from_file_location("measured",Path("scripts/evaluate_m1_planning_recovery.py"));m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);measured=m.measure(payload)
original_grant=preauth.get(c.execution_config.preauth_id)
record={"mode":"repair_cycle_preparation_only","runtime_root":r["runtime_root"],"cycle_id":c.cycle_id,"cycle_status":c.status,"task_id":c.task_id,"revision_id":c.revision_id,"root_run_id":c.root_run_id,"source_delivery_id":e.source_delivery_id,"failure_detail_preserved":all(f.detail in json.dumps(e.model_dump(mode="json"),ensure_ascii=False) for f in e.failures),"failure_count":len(e.failures),"repair_payload_measurement":measured,"input_bound":53000,"output_cap":5000,"fixed_reservation":58000,"fits_wire":measured["wire_bytes"]+512<=53000,"fits_remaining":58000<=413117,"attempts":len(c.attempts),"planning_preauth_id":g.id,"inherited_execution_grant_calls_used":original_grant.calls_used,"inherited_execution_grant_max_calls":original_grant.max_calls,"provider_requests":0,"actual_new_tokens":0,"current_total_tokens":86883,"authorized_ceiling":500000,"m1_status":"not_accepted","limitations":["No repair Planner dispatch yet; synthetic unused model credential is process-local, not stored as a new credential.","Repair execution must honor inherited authorization; exhausted tool approval cannot be silently expanded.","Do not create a second cycle or reset attempts; continue this exact cycle."]}
assert c.status=="active" and not c.attempts
with output.open("x",encoding="utf-8") as f:json.dump(record,f,ensure_ascii=False,indent=2)
print(json.dumps({k:v for k,v in record.items() if k not in ("runtime_root","limitations")},ensure_ascii=True))
