"""Bounded planning on schema v9, same task and exact scope, with durable diagnostic feedback."""
import hashlib,importlib.util,json,os
from datetime import datetime,timedelta,timezone
from pathlib import Path

def main():
 root=Path(__file__).resolve().parents[1];base=root/'docs/eval/one-agent-upgrade/M1';out=base/'B04-LIVE-CODE01-BOUNDED.json'
 if out.exists():raise SystemExit('Existing report: reconcile, never repeat')
 seed=json.loads((base/'B04-LIVE-CODE01-SCOPE.json').read_text(encoding='utf-8'));case=seed['cases'][0]
 assert seed['usage_known'] and seed['source_unchanged'] and seed['current_total_tokens']==207726 and case['planning_job']['detail']=='response_truncated'
 previous=json.loads((base/'B04-LIVE-CODE01-OUTPUT.json').read_text(encoding='utf-8'));assert previous['usage_known'] and previous['current_total_tokens']==218609 and previous['status']=='planning_not_ready'
 from apcore.credentials import effective_credential
 from apcore.settings import get_settings,load_budgets_config
 credential=effective_credential('minimax');key=credential.api_key or get_settings().minimax_api_key;endpoint=(credential.base_url or get_settings().minimax_base_url).rstrip('/')
 assert key.startswith('sk-cp-') and endpoint=='https://api.minimax.chat/v1'
 os.environ.update(AP_HOME=str(Path(seed['runtime_root'])/'runtime'),AP_TRACE='0',AP_ISOLATED_CHECKS_DISTRO='OneAgentM1');get_settings.cache_clear()
 from apcore import models,budget,preauth,modelcall
 from apcore.execution import isolated_checks
 from apcore.sdk.client import LocalClient
 from apcore.tasks.store import TaskStore
 from apcore.tasks.api_models import CreatePlanningJobRequest,CreateRunRequest,ExecuteRunRequest
 from apcore.tasks.planning import LiteralInput
 from apcore.tasks.planning_jobs import create_job,get_job,run_job
 from apcore.verification.code_models import CreateCodeCheckRequest
 os.environ['AP_ISOLATED_CHECKS_RUNNER_SHA256']=isolated_checks.worker_digest()
 client=LocalClient();store=TaskStore();task=client.get_task(case['task']['task_id']);old=client.get_planning_job(case['planning_job']['job_id']);assert old.status=='unknown' and task.current_revision_id==old.revision_id
 baseline=budget.snapshot(task.task_id);assert not baseline['pending_calls'] and not baseline['unknown_calls'];spent=baseline['spent']
 cfg=load_budgets_config();cfg['limits']['task_budget']={'max_total_tokens':spent['total_tokens']+500000-218609}
 spec=models.register_runtime_model(model='MiniMax-M2.7-highspeed',provider_key='minimax',base_url=endpoint,api_key=key,context_window=53000,max_output=10000)
 paths=list((root/'src/apcore').rglob('*.py'))+list((root/'src/apcore/static').glob('*.js'))+[Path(__file__),base/'B04-CODE01-BOUNDED-PROTOCOL.md',root/'docs/contracts/isolated-code-checks.md',root/'requirements.lock.txt',root/'config/models.yaml',root/'config/budgets.yaml']
 def hashes():return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
 frozen=hashes();frozen_root=Path(seed['runtime_root'])/'bounded-v9-frozen'
 for name in frozen:
  destination=frozen_root/name;destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes((root/name).read_bytes())
 r={'status':'prepared','runtime_root':seed['runtime_root'],'task_id':task.task_id,'revision_id':task.current_revision_id,'old_job_id':old.job_id,'phases':[],'source_identities':frozen,'output_cap':10000,'requests':0,'actual_new_tokens':0,'current_total_tokens':218609,'authorized_ceiling':500000,'baseline_spent':spent,'human_acceptance':None,'m1_status':'not_accepted'}
 def save():
  raw=json.dumps(r,ensure_ascii=False,indent=2);assert key not in raw
  pending=out.with_suffix('.pending.json');pending.write_text(raw,encoding='utf-8');os.replace(pending,out)
 with out.open('x',encoding='utf-8') as marker:marker.write('{}')
 save();expiry=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()
 permission=preauth.register(scope=['model.'+spec.key],max_calls=2,expires_at=expiry,source='user-approved M1 fixed CODE01 scope on schema v9; explicit one_correction, max2 requests, no further retries')
 ticket,_=create_job(store,task.task_id,CreatePlanningJobRequest(client_request_id='scope-bounded-v9',expected_revision_id=task.current_revision_id,model_key=spec.key,preauth_id=permission.id,proposal_recovery='one_correction'));r['job_id']=ticket.job_id;save()
 import httpx
 from langchain_openai import ChatOpenAI
 original=modelcall.call_model;phase=None
 def call(**kwargs):
  nonlocal phase
  assert len(r['phases'])<2 and kwargs['budget_task_id']==task.task_id and hashes()==frozen
  measured={}
  def capture(request):
   measured.update(wire_bytes=len(request.content),request_digest=hashlib.sha256(request.content).hexdigest())
   return httpx.Response(200,json={'id':'offline','object':'chat.completion','model':spec.model,'choices':[{'index':0,'message':{'role':'assistant','content':'{}'},'finish_reason':'stop'}],'usage':{'prompt_tokens':0,'completion_tokens':0,'total_tokens':0}})
  with httpx.Client(transport=httpx.MockTransport(capture)) as transport:
   model=ChatOpenAI(model=spec.model,api_key='synthetic',base_url='https://offline.invalid/v1',temperature=0,max_tokens=10000,max_retries=0,streaming=False,http_client=transport)
   model.bind(extra_body={'reasoning_split':True}).invoke(kwargs['payload'])
  snap=budget.snapshot(task.task_id);assert not snap['pending_calls'] and not snap['unknown_calls']
  assert measured['wire_bytes']+512<=53000 and snap['spent']['total_tokens']-spent['total_tokens']+63000<=500000-218609
  phase={**measured,'requests':0};r['phases'].append(phase);r['measurement']=measured;save();return original(**kwargs)
 def guard(request):
  assert r['requests']<2 and phase['requests']==0 and str(request.url)==endpoint+'/chat/completions' and hashlib.sha256(request.content).hexdigest()==r['measurement']['request_digest'] and hashes()==frozen
  r['requests']+=1;phase['requests']=1;r['status']='dispatched_usage_unresolved';save()
 def receive(response):
  response.read();r['http_status']=response.status_code;phase['http_status']=response.status_code
  if response.status_code==200:
   body=response.json();r['usage']=body.get('usage');r['response_model']=body.get('model');phase['usage']=body.get('usage');phase['response_model']=body.get('model')
  save()
 with httpx.Client(timeout=90,trust_env=False,follow_redirects=False,event_hooks={'request':[guard],'response':[receive]}) as transport:
  def factory(k):return ChatOpenAI(model=spec.model,base_url=endpoint,api_key=key,temperature=0,max_tokens=10000,max_retries=0,streaming=False,timeout=90,http_client=transport)
  modelcall.call_model=call
  try:
   job=run_job(store,ticket.job_id,model_factory=factory);r['planning_job']=job.model_dump(mode='json')
   from apcore.tasks.proposal_attempts import _attempts
   with store._connection() as conn:history=_attempts(conn,job)
   r['attempts']=[a.model_dump(mode='json',exclude={'input_messages','response_text'}) for a in history];save()
   if job.status!='proposed':r['status']='planning_not_ready'
   else:
    plan=client.get_task_plan(job.plan_id);r['plan']=plan.model_dump(mode='json')
    assert len(plan.steps)<=8 and all(s.capability in {'read_file','read_file_chunk','write_file'} and isinstance(s.inputs.get('path'),LiteralInput) and s.inputs['path'].value in ({'login.html','tests/login.json'} if s.capability=='write_file' else {'login.html','tests/login.json','brand.json','unrelated.html'}) for s in plan.steps)
    workspace=Path(case['workspace'])
    assert all(hashlib.sha256((workspace/p).read_bytes()).hexdigest()==digest for p,digest in case['before'].items())
    tools=preauth.register(scope=['tool.read_file.*','tool.read_file_chunk.*','tool.write_file.*'],max_calls=8,expires_at=expiry,source='user approved original CODE01 bounded synthetic plan only')
    run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id='bounded-v9-original-scope',revision_id=task.current_revision_id,plan_id=plan.plan_id));r['run_id']=run.run_id;save()
    run=client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=tools.id));r['run']=run.model_dump(mode='json');assert run.status.value=='ended'
    grant=preauth.register(scope=['check.isolated.*'],max_calls=1,expires_at=expiry,source='user approved CODE01 v3 scope one isolated browser check')
    check=client.create_code_check_job(run.run_id,CreateCodeCheckRequest(client_request_id='scope',expected_revision_id=task.current_revision_id,criterion_id='criterion-1',preauth_id=grant.id));r['code_job_id']=check.job_id;save()
    actual=client.run_code_check_job(check.job_id);r['code_job']=actual.model_dump(mode='json');verification=client.get_automatic_verification(run.run_id);r['verification']=verification.model_dump(mode='json');r['delivery']=client.get_task_delivery(verification.delivery_id).model_dump(mode='json')
    if actual.result and actual.result.screenshot_digest:
     image=client.get_code_check_screenshot(actual.job_id);assert hashlib.sha256(image).hexdigest()==actual.result.screenshot_digest
     path=Path(seed['runtime_root'])/'CODE01-bounded-v9-actual.png';path.write_bytes(image);r['screenshot_path']=str(path)
    r['unrelated_and_brand_unchanged']=all(hashlib.sha256((workspace/p).read_bytes()).hexdigest()==digest for p,digest in case['before'].items() if p!='login.html')
    assert r['unrelated_and_brand_unchanged'];r['status']='recorded_'+verification.verdict
  except Exception as exc:r['status']='stopped';r['error_type']=type(exc).__name__;r['error']=str(exc)[:1200]
  finally:
   modelcall.call_model=original;snap=budget.snapshot(task.task_id);r['budget_snapshot']=snap;r['actual_new_tokens']=snap['spent']['total_tokens']-spent['total_tokens'];r['current_total_tokens']=218609+r['actual_new_tokens'];r['overall_total_tokens']=25607+r['current_total_tokens']
   ms=importlib.util.spec_from_file_location('meter',root/'scripts/evaluate_m1_planning_recovery.py');meter=importlib.util.module_from_spec(ms);ms.loader.exec_module(meter)
   r['usage_known']=meter.reconcile_usage(snap,r['phases'],spent);r['source_unchanged']=hashes()==frozen;r['old_job_unchanged']=get_job(store,old.job_id)==old
   if not r['usage_known']:r['status']='stopped_usage_unresolved'
   save()
 print(json.dumps({k:r.get(k) for k in ('status','actual_new_tokens','current_total_tokens','usage_known','source_unchanged','error_type','error')},ensure_ascii=True));return int(r['status']!='recorded_passed')

if __name__=='__main__':raise SystemExit(main())
