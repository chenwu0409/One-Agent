"""Execute the original CODE01 model plan once with an explicit bounded read capability."""
import hashlib,json,os
from datetime import datetime,timedelta,timezone
from pathlib import Path

def main():
 root=Path(__file__).resolve().parents[1];base=root/'docs/eval/one-agent-upgrade/M1';out=base/'B04-LIVE-CODE01-FINAL.json'
 if out.exists():raise SystemExit('Existing report: reconcile, never repeat')
 seed=json.loads((base/'B04-LIVE-CODE01-BOUNDED.json').read_text(encoding='utf-8'));scope=json.loads((base/'B04-LIVE-CODE01-SCOPE.json').read_text(encoding='utf-8'));case=scope['cases'][0]
 assert seed['status']=='stopped' and seed['planning_job']['status']=='proposed' and seed['usage_known'] and seed['source_unchanged'] and seed['current_total_tokens']==228109
 def source_unchanged():return all(hashlib.sha256((root/p).read_bytes()).hexdigest()==digest for p,digest in seed['source_identities'].items())
 assert source_unchanged()
 os.environ.update(AP_HOME=str(Path(seed['runtime_root'])/'runtime'),AP_TRACE='0',AP_ISOLATED_CHECKS_DISTRO='OneAgentM1')
 from apcore.settings import get_settings
 get_settings.cache_clear()
 from apcore import preauth,modelcall,budget
 from apcore.settings import load_budgets_config
 baseline=budget.snapshot(seed['task_id']);cfg=load_budgets_config();cfg['limits']['task_budget']={'max_total_tokens':baseline['spent']['total_tokens']+500000-228109}
 from apcore.execution import isolated_checks
 from apcore.sdk.client import LocalClient
 from apcore.tasks.planning import LiteralInput
 from apcore.tasks.api_models import CreateRunRequest,ExecuteRunRequest
 from apcore.verification.code_models import CreateCodeCheckRequest
 os.environ['AP_ISOLATED_CHECKS_RUNNER_SHA256']=isolated_checks.worker_digest()
 client=LocalClient();task=client.get_task(case['task']['task_id']);plan=client.get_task_plan(seed['plan']['plan_id']);workspace=Path(case['workspace'])
 assert task.current_revision_id==case['task']['current_revision_id'] and plan.model_dump(mode='json')==seed['plan']
 assert len(plan.steps)==9 and all(s.capability in {'read_file','read_file_chunk','write_file'} and isinstance(s.inputs.get('path'),LiteralInput) and s.inputs['path'].value in ({'login.html','tests/login.json'} if s.capability=='write_file' else {'login.html','tests/login.json','brand.json','unrelated.html'}) for s in plan.steps)
 for name,digest in case['before'].items():assert hashlib.sha256((workspace/name).read_bytes()).hexdigest()==digest
 result={'status':'prepared','source_report':'B04-LIVE-CODE01-BOUNDED.json','runtime_root':seed['runtime_root'],'task_id':task.task_id,'revision_id':task.current_revision_id,'plan_id':plan.plan_id,'provider_requests':0,'actual_new_tokens':0,'current_total_tokens':228109,'human_acceptance':None,'m1_status':'not_accepted'}
 def save():
  pending=out.with_suffix('.pending.json');pending.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(pending,out)
 with out.open('x',encoding='utf-8') as marker:marker.write('{}')
 save();original=modelcall.call_model
 def no_model(**kwargs):raise AssertionError('zero-model continuation may not call a provider')
 modelcall.call_model=no_model
 try:
  expiry=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
  permission=preauth.register(scope=['tool.read_file.*','tool.read_file_chunk.*','tool.write_file.*'],max_calls=9,expires_at=expiry,source='user approved original M1 synthetic CODE01; bounded original plan including read_file_chunk, no model request')
  run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id='original-v9-nine-local-actions',revision_id=task.current_revision_id,plan_id=plan.plan_id));result['run_id']=run.run_id;save()
  run=client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=permission.id));result['run']=run.model_dump(mode='json');assert run.status.value=='ended'
  grant=preauth.register(scope=['check.isolated.*'],max_calls=1,expires_at=expiry,source='user approved M1 CODE01 original criterion; one actual isolated browser and delivered regression test')
  ticket=client.create_code_check_job(run.run_id,CreateCodeCheckRequest(client_request_id='original-criterion',expected_revision_id=task.current_revision_id,criterion_id='criterion-1',preauth_id=grant.id));result['job_id']=ticket.job_id;save()
  job=client.run_code_check_job(ticket.job_id);result['job']=job.model_dump(mode='json');verification=client.get_automatic_verification(run.run_id);result['verification']=verification.model_dump(mode='json')
  result['delivery']=client.get_task_delivery(verification.delivery_id).model_dump(mode='json')
  if job.result and job.result.screenshot_digest:
   image=client.get_code_check_screenshot(job.job_id);assert hashlib.sha256(image).hexdigest()==job.result.screenshot_digest
   path=Path(seed['runtime_root'])/'CODE01-final-v3-actual.png';path.write_bytes(image);result['screenshot_path']=str(path)
  result['after']={p.relative_to(workspace).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in workspace.rglob('*') if p.is_file()}
  result['unrelated_and_brand_unchanged']=all(result['after'].get(p)==digest for p,digest in case['before'].items() if p!='login.html')
  result['only_allowed_changes']=all(p in {'login.html','tests/login.json'} or case['before'].get(p)==digest for p,digest in result['after'].items())
  result['actual_target_changed']=result['after']['login.html']!=case['before']['login.html']
  assert result['unrelated_and_brand_unchanged'] and result['only_allowed_changes'] and result['actual_target_changed']
  result['status']='recorded_'+verification.verdict
 except Exception as exc:result['status']='stopped';result['error_type']=type(exc).__name__;result['error']=str(exc)[:1000]
 finally:
  modelcall.call_model=original;result['source_unchanged']=source_unchanged();result['budget_snapshot']=budget.snapshot(task.task_id);result['token_spend_unchanged']=result['budget_snapshot']['spent']['total_tokens']==baseline['spent']['total_tokens'];save()
 print(json.dumps({k:result.get(k) for k in ('status','source_unchanged','provider_requests','error_type','error','screenshot_path')},ensure_ascii=True))
 return int(result['status']!='recorded_passed')

if __name__=='__main__':raise SystemExit(main())
