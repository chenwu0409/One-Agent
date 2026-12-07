import json,os,hashlib
from pathlib import Path
b=Path("docs/eval/one-agent-upgrade/M1");r=json.loads((b/"B05-PLANNING1-NATIVE-EXECUTION.json").read_text(encoding="utf-8"))
out=b/"B05-PLANNING1-VERIFICATION-GATE.json"
if out.exists():raise SystemExit("existing evidence must be inspected")
root=Path(r["runtime_root"]);os.environ["AP_HOME"]=str(root/"runtime");os.environ["AP_TRACE"]="0"
from apcore.settings import get_settings
get_settings.cache_clear()
from apcore import projects,modelcall,budget
from apcore.tasks.store import TaskStore
from apcore.verification.automatic import verify_predefined_delivery
store=TaskStore();run=store.get_run(r["run_id"]);task=store.get_task(run.task_id)
# Relocate only the copied project registry to this synthetic execution workspace.
p=projects.ledger_path();d=json.loads(p.read_text(encoding="utf-8"));found=False
for project in d["projects"]:
 if project["id"]==task.project_id:project["root"]=str((root/"workspace").resolve());found=True
assert found
p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding="utf-8")
calls=[]
def forbidden(**kwargs):calls.append(True);raise RuntimeError("No provider calls permitted")
modelcall.call_model=forbidden
before=budget.snapshot(task.task_id);result=verify_predefined_delivery(store,run.run_id);after=budget.snapshot(task.task_id)
assert result.verdict!="passed" and not calls and before["spent"]==after["spent"]
from apcore.sdk.client import LocalClient
delivery=LocalClient().get_task_delivery(result.delivery_id) if result.delivery_id else None
record={"mode":"pre_review_no_false_completion","verification":result.model_dump(mode="json"),"checks": [c.model_dump(mode="json") for c in delivery.checks] if delivery else [],"provider_requests":0,"actual_new_tokens":0,"budget_spend_unchanged":True,"registry_relocation":"only copied registry points to synthetic workspace; original planning runtime untouched","m1_status":"not_accepted","human_acceptance":None,"limitation":"Unknown without semantic Review is correct control behavior; it is not proof that a real verifier detects this semantic defect."}
with out.open("x",encoding="utf-8") as f:json.dump(record,f,ensure_ascii=False,indent=2)
print(json.dumps({"status":result.status,"verdict":result.verdict,"reason":result.reason_code,"provider_requests":0}))
