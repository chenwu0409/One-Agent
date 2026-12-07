"""Once-only real repair planning on the already configured cycle."""
import os,json,hashlib,importlib.util
from pathlib import Path
import httpx
from langchain_openai import ChatOpenAI

def main():
 root=Path(__file__).resolve().parents[1];b=root/"docs/eval/one-agent-upgrade/M1";out=b/"B05-LIVE-REPAIR1.json"
 if out.exists():raise SystemExit("Existing report: reconcile, never repeat")
 f=json.loads((b/"B05-REPAIR1-PREFLIGHT.json").read_text(encoding="utf-8"))
 from apcore.credentials import effective_credential
 from apcore.settings import get_settings,load_budgets_config
 credential=effective_credential("minimax");key=credential.api_key or get_settings().minimax_api_key;endpoint=(credential.base_url or get_settings().minimax_base_url).rstrip("/")
 assert key.startswith("sk-cp-") and endpoint=="https://api.minimax.chat/v1"
 os.environ["AP_HOME"]=str(Path(f["runtime_root"])/"runtime");os.environ["AP_TRACE"]="0";get_settings.cache_clear()
 from apcore import models,budget,modelcall
 from apcore.tasks.repair import advance_cycle,get_cycle
 from apcore.tasks.store import TaskStore
 from apcore.tasks.planning_jobs import get_job
 store=TaskStore();cycle=get_cycle(store,f["cycle_id"]);assert cycle.status in {"active","planning"}
 before=budget.snapshot(cycle.task_id);assert not before["pending_calls"] and not before["unknown_calls"]
 baseline=dict(before["spent"]);cfg=load_budgets_config();cfg["limits"]["task_budget"]={"max_total_tokens":baseline["total_tokens"]+500000-86883}
 spec=models.register_runtime_model(model="MiniMax-M2.7-highspeed",base_url=endpoint,api_key=key,provider_key="minimax",context_window=53000,max_output=5000)
 paths=list((root/"src/apcore").rglob("*.py"))+[Path(__file__),b/"B05-REPAIR-PAIR-PROTOCOL.md",root/"requirements.lock.txt"]
 def hashes():return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
 identity=hashes();r={"status":"prepared","cycle_id":cycle.cycle_id,"task_id":cycle.task_id,"runtime_root":f["runtime_root"],"source_identities":identity,"baseline_spent":baseline,"phases":[],"actual_new_tokens":0,"current_total_tokens":86883,"authorized_ceiling":500000,"m1_status":"not_accepted","cost_cny":None}
 def save():
  text=json.dumps(r,ensure_ascii=False,indent=2);assert key not in text
  temp=out.with_suffix(".pending.json");temp.write_text(text,encoding="utf-8");os.replace(temp,out)
 with out.open("x",encoding="utf-8") as marker:marker.write("{}")
 save()
 ms=importlib.util.spec_from_file_location("meter",root/"scripts/evaluate_m1_planning_recovery.py");meter=importlib.util.module_from_spec(ms);ms.loader.exec_module(meter)
 original_call=modelcall.call_model;phase=None
 def guard(request):
  assert phase is not None and phase["requests"]==0 and str(request.url)==endpoint+"/chat/completions"
  assert hashlib.sha256(request.content).hexdigest()==phase["request_digest"] and hashes()==identity
  phase["requests"]=1;r["status"]="dispatched_usage_unresolved";save()
 def receive(response):
  response.read();phase["http_status"]=response.status_code
  if response.status_code==200:
   data=response.json();phase["usage"]=data.get("usage");phase["response_model"]=data.get("model")
  save()
 def call(**kwargs):
  nonlocal phase
  assert not r["phases"] and kwargs["budget_task_id"]==cycle.task_id and kwargs["key"]==spec.key
  phase={**meter.measure(kwargs["payload"]),"requests":0};r["phases"].append(phase);save()
  snap=budget.snapshot(cycle.task_id)
  assert phase["wire_bytes"]+512<=53000 and not snap["pending_calls"] and not snap["unknown_calls"]
  assert snap["spent"]["total_tokens"]-baseline["total_tokens"]+58000<=500000-86883
  return original_call(**kwargs)
 with httpx.Client(timeout=60,follow_redirects=False,trust_env=False,event_hooks={"request":[guard],"response":[receive]}) as client:
  def factory(k):return ChatOpenAI(model=spec.model,base_url=endpoint,api_key=key,temperature=0,max_tokens=5000,max_retries=0,streaming=False,timeout=60,http_client=client)
  modelcall.call_model=call
  try:
   if cycle.status=="active":cycle=advance_cycle(store,cycle.cycle_id,owner="fixed-repair1",model_factory=factory)
   assert cycle.status=="planning"
   cycle=advance_cycle(store,cycle.cycle_id,owner="fixed-repair1",model_factory=factory)
   r["cycle"]=cycle.model_dump(mode="json");job=get_job(store,cycle.attempts[-1].planning_job_id);r["job"]=job.model_dump(mode="json")
   if job.plan_id:r["plan"]=store.get_plan(job.plan_id).model_dump(mode="json")
   r["status"]="recorded"
  except Exception as exc:r["status"]="stopped";r["error_type"]=type(exc).__name__
  finally:
   modelcall.call_model=original_call;snap=budget.snapshot(cycle.task_id);r["budget_snapshot"]=snap
   r["actual_new_tokens"]=snap["spent"]["total_tokens"]-baseline["total_tokens"];r["current_total_tokens"]=86883+r["actual_new_tokens"];r["overall_total_tokens"]=25607+r["current_total_tokens"]
   r["usage_known"]=meter.reconcile_usage(snap,r["phases"],baseline);r["source_unchanged"]=hashes()==identity
   if not r["usage_known"]:r["status"]="stopped_usage_unresolved"
   save()
 print(json.dumps({"status":r["status"],"current_total_tokens":r["current_total_tokens"],"actual_new_tokens":r["actual_new_tokens"],"usage_known":r["usage_known"],"cycle_status":r.get("cycle",{}).get("status"),"planning_status":r.get("job",{}).get("status")},ensure_ascii=True))
 return int(r["status"].startswith("stopped"))
if __name__=="__main__":raise SystemExit(main())
