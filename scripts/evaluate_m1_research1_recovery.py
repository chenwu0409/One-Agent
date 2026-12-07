"""Explicit one-correction policy for the existing RESEARCH-01 task; old failure preserved."""
import hashlib,importlib.util,json,os
from datetime import datetime,timedelta,timezone
from pathlib import Path

def main():
 root=Path(__file__).resolve().parents[1];base=root/'docs/eval/one-agent-upgrade/M1';out=base/'B05-LIVE-RESEARCH1-RECOVERY.json'
 if out.exists():raise SystemExit('Existing result: reconcile, never repeat')
 seed=json.loads((base/'B05-LIVE-M1-NORMAL.json').read_text(encoding='utf-8'));case=seed['cases'][0];assert seed['usage_known'] and case['status']=='planning_not_ready' and seed['current_total_tokens']==142724
 from apcore.credentials import effective_credential
 from apcore.settings import get_settings,load_budgets_config
 cred=effective_credential('minimax');key=cred.api_key or get_settings().minimax_api_key;endpoint=(cred.base_url or get_settings().minimax_base_url).rstrip('/');assert key.startswith('sk-cp-') and endpoint=='https://api.minimax.chat/v1'
 os.environ['AP_HOME']=str(Path(seed['runtime_root'])/'runtime');os.environ['AP_TRACE']='0';get_settings.cache_clear()
 from apcore import budget,models,preauth,modelcall
 from apcore.tasks.store import TaskStore
 from apcore.tasks.planning_jobs import create_job,run_job,get_job
 from apcore.tasks.api_models import CreatePlanningJobRequest
 from apcore.tasks.proposal_attempts import _attempts
 store=TaskStore();task=store.get_task(case['task']['task_id']);oldjob=get_job(store,case['planning_job']['job_id']);assert oldjob.status=='unknown'
 baseline=budget.snapshot(task.task_id);assert not baseline['unknown_calls'] and not baseline['pending_calls'];spent=baseline['spent']
 cfg=load_budgets_config();cfg['limits']['task_budget']={'max_total_tokens':spent['total_tokens']+500000-142724}
 spec=models.register_runtime_model(model='MiniMax-M2.7-highspeed',provider_key='minimax',base_url=endpoint,api_key=key,context_window=53000,max_output=5000)
 grant=preauth.register(scope=['model.'+spec.key],max_calls=2,expires_at=(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat(),source='M1 existing RESEARCH-01; explicit bounded one_correction trial, old none failure unchanged')
 ticket,_=create_job(store,task.task_id,CreatePlanningJobRequest(client_request_id='research1-bounded-policy',expected_revision_id=task.current_revision_id,model_key=spec.key,preauth_id=grant.id,proposal_recovery='one_correction'))
 paths=list((root/'src/apcore').rglob('*.py'))+[Path(__file__),base/'B05-RESEARCH1-RECOVERY-PROTOCOL.md',root/'requirements.lock.txt',root/'config/models.yaml',root/'config/budgets.yaml']
 def hashes():return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
 identity=hashes();r={'status':'prepared','runtime_root':seed['runtime_root'],'task_id':task.task_id,'revision_id':task.current_revision_id,'job_id':ticket.job_id,'old_job_id':oldjob.job_id,'source_identities':identity,'phases':[],'baseline_spent':spent,'actual_new_tokens':0,'current_total_tokens':142724,'authorized_ceiling':500000,'m1_status':'not_accepted','human_acceptance':None};phase=None
 def save():
  raw=json.dumps(r,ensure_ascii=False,indent=2);assert key not in raw
  tmp=out.with_suffix('.pending.json');tmp.write_text(raw,encoding='utf-8');os.replace(tmp,out)
 with out.open('x',encoding='utf-8') as f:f.write('{}')
 save()
 ms=importlib.util.spec_from_file_location('meter',root/'scripts/evaluate_m1_planning_recovery.py');meter=importlib.util.module_from_spec(ms);ms.loader.exec_module(meter)
 original=modelcall.call_model
 def call(**kwargs):
  nonlocal phase
  assert len(r['phases'])<2 and kwargs['budget_task_id']==task.task_id
  snap=budget.snapshot(task.task_id);measured=meter.measure(kwargs['payload'])
  assert not snap['pending_calls'] and not snap['unknown_calls'] and measured['wire_bytes']+512<=53000
  assert snap['spent']['total_tokens']-spent['total_tokens']+58000<=500000-142724
  phase={**measured,'requests':0};r['phases'].append(phase);save();return original(**kwargs)
 import httpx
 from langchain_openai import ChatOpenAI
 def guard(request):
  assert phase is not None and phase['requests']==0 and str(request.url)==endpoint+'/chat/completions'
  assert hashlib.sha256(request.content).hexdigest()==phase['request_digest'] and hashes()==identity
  phase['requests']=1;r['status']='dispatched_usage_unresolved';save()
 def receive(response):
  response.read();phase['http_status']=response.status_code
  if response.status_code==200:
   body=response.json();phase['usage']=body.get('usage');phase['response_model']=body.get('model')
  save()
 with httpx.Client(timeout=60,follow_redirects=False,trust_env=False,event_hooks={'request':[guard],'response':[receive]}) as transport:
  def factory(k):return ChatOpenAI(model=spec.model,base_url=endpoint,api_key=key,temperature=0,max_tokens=5000,max_retries=0,streaming=False,timeout=60,http_client=transport)
  modelcall.call_model=call
  try:
   for _ in range(2):
    job=run_job(store,ticket.job_id,model_factory=factory)
    if job.status!='running':break
   r['job']=job.model_dump(mode='json')
   with store._connection() as conn:attempts=_attempts(conn,job)
   r['attempts']=[a.model_dump(mode='json',exclude={'input_messages','response_text'}) for a in attempts]
   if job.plan_id:r['plan']=store.get_plan(job.plan_id).model_dump(mode='json')
   r['status']='recorded'
  except Exception as exc:r['status']='stopped';r['error_type']=type(exc).__name__
  finally:
   modelcall.call_model=original;snap=budget.snapshot(task.task_id);r['budget_snapshot']=snap;r['actual_new_tokens']=snap['spent']['total_tokens']-spent['total_tokens'];r['current_total_tokens']=142724+r['actual_new_tokens'];r['overall_total_tokens']=25607+r['current_total_tokens'];r['usage_known']=meter.reconcile_usage(snap,r['phases'],spent);r['source_unchanged']=hashes()==identity;r['old_job_unchanged']=get_job(store,oldjob.job_id)==oldjob
   if not r['usage_known']:r['status']='stopped_usage_unresolved'
   save()
 print(json.dumps({k:r.get(k) for k in ['status','actual_new_tokens','current_total_tokens','usage_known','job','old_job_unchanged']},ensure_ascii=True))
 return int(r['status'].startswith('stopped'))
if __name__=='__main__':raise SystemExit(main())
