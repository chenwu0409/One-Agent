"""Actual public product paths with fixed synthetic files, real WSL checks and no LLM calls."""
import argparse,base64,hashlib,json,os,subprocess,time,uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from pathlib import Path

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--run',action='store_true',required=True);parser.parse_args()
 root=Path(__file__).resolve().parents[1];out=root/'docs/eval/one-agent-upgrade/M1/B04-LIVE-PRODUCT-CONTROL.json'
 if out.exists():parser.error('Existing report: reconcile rather than repeat')
 home=Path.home()/'Documents/Codex/oneagent-eval'/('m1-code-control-'+uuid.uuid4().hex);home.mkdir(parents=True)
 os.environ['AP_HOME']=str(home/'runtime');os.environ['AP_TRACE']='0'
 from apcore.settings import get_settings
 get_settings.cache_clear()
 from apcore.execution import isolated_checks
 digest=isolated_checks.worker_digest();os.environ['AP_ISOLATED_CHECKS_DISTRO']='OneAgentM1';os.environ['AP_ISOLATED_CHECKS_RUNNER_SHA256']=digest
 identity=isolated_checks.verify_runner(digest)
 from apcore import projects,preauth,budget
 from apcore.api import app
 from apcore.sdk.client import LocalClient,ApcoreClient
 from apcore.tasks.api_models import CreateTaskRequest,CreatePlanRequest,CreateRunRequest,ExecuteRunRequest
 from apcore.tasks.models import RevisionSpec
 from apcore.tasks.planning import PlanProposal,StepSpec,LiteralInput
 from apcore.criteria import ArtifactRequirement
 from apcore.code_check_contracts import IsolatedProjectCheck,BoundCheckFile
 from apcore.verification.code_models import CreateCodeCheckRequest
 from starlette.testclient import TestClient
 paths=list((root/'src/apcore').rglob('*.py'))+list((root/'src/apcore/static').glob('*.js'))+[Path(__file__),root/'requirements.lock.txt',root/'docs/contracts/isolated-code-checks.md']
 def hashes():return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
 frozen=hashes();record={'status':'prepared','runtime_root':str(home),'source_identities':frozen,'runner_identity':identity,
  'cases':[],'provider_requests':0,'actual_new_tokens':0,'current_total_tokens':153445,'authorized_ceiling':500000,
  'mode':'fixed_control_not_model_quality','m1_status':'not_accepted','human_acceptance':None}
 def save():
  pending=out.with_suffix('.pending.json');pending.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(pending,out)
 with out.open('x',encoding='utf-8') as marker:marker.write('{}')
 save();local=LocalClient();expiry=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
 bad="from decimal import Decimal,ROUND_DOWN\ndef discounted_total(amount,discount_percent):\n return format((Decimal(amount)*(100-Decimal(discount_percent))/100).quantize(Decimal('0.01'),rounding=ROUND_DOWN),'.2f')\n"
 good=bad.replace('ROUND_DOWN','ROUND_HALF_UP')
 def fixture(name,content,profile='discount-cents-v1'):
  workspace=home/name;workspace.mkdir();project=projects.create_project(name='synthetic '+name,root=str(workspace))
  support=()
  filename='discount.py'
  if profile=='login-brand-v1':
   filename='login.html';raw=json.dumps({'login_button_color':'#0066cc'}).encode();(workspace/'brand.json').write_bytes(raw)
   support=(BoundCheckFile(path='brand.json',expected_digest=hashlib.sha256(raw).hexdigest()),)
  task=local.create_task(CreateTaskRequest(client_request_id=name,title=name,project_id=project.id,
   spec=RevisionSpec(request_text='固定受限检查控制样本，不衡量模型理解',objective='实际产物检查与授权可追溯',criteria=('按独立固定检查方法核验',),
    required_checks=(ArtifactRequirement(path=filename,criterion=IsolatedProjectCheck(id='criterion-1',profile=profile,support_files=support)),))))
  tools=preauth.register(scope=['tool.write_file.*'],max_calls=1,expires_at=expiry,source='user-approved synthetic code-control fixture write')
  plan=local.create_task_plan(task.task_id,CreatePlanRequest(client_request_id='plan',expected_revision_id=task.current_revision_id,
   proposal=PlanProposal(rationale='fixed control input; not autonomous planning',steps=(StepSpec(id='save',objective='save actual fixture',capability='write_file',acceptance_ids=('criterion-1',),
    inputs={'path':LiteralInput(value=filename),'content':LiteralInput(value=content)}),))))
  run=local.queue_task_run(task.task_id,CreateRunRequest(client_request_id='run',revision_id=task.current_revision_id,plan_id=plan.plan_id));run=local.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=tools.id));assert run.status.value=='ended'
  grant=preauth.register(scope=['check.isolated.*'],max_calls=1,expires_at=expiry,source='user-approved dedicated local code-control fixture; one actual isolated check')
  ticket=local.create_code_check_job(run.run_id,CreateCodeCheckRequest(client_request_id='check',expected_revision_id=task.current_revision_id,criterion_id='criterion-1',preauth_id=grant.id))
  entry={'name':name,'task_id':task.task_id,'run_id':run.run_id,'job_id':ticket.job_id,'workspace':str(workspace),'preauth_id':grant.id,'initial_status':local.get_code_check_job(ticket.job_id).status}
  record['cases'].append(entry);save();return entry,task,run,grant,ticket
 try:
  with TestClient(app) as http:
   remote=ApcoreClient(base_url='http://testserver',client=http)
   for name,content,expected,profile in [('discount-correct',good,'passed','discount-cents-v1'),('discount-wrong',bad,'failed','discount-cents-v1'),
    ('login-correct','<html><body><button id="login-submit" style="background-color:#0066cc;color:white">Login</button></body></html>','passed','login-brand-v1')]:
    if profile=='discount-cents-v1':compile(content,name,'exec')
    entry,task,run,grant,ticket=fixture(name,content,profile)
    assert hashes()==frozen
    checked=remote.run_code_check_job(ticket.job_id);verification=remote.get_automatic_verification(run.run_id)
    entry.update(job=checked.model_dump(mode='json'),verification=verification.model_dump(mode='json'),source_digest=hashlib.sha256((home/name/('login.html' if profile=='login-brand-v1' else 'discount.py')).read_bytes()).hexdigest())
    assert checked.status=='checked' and checked.result.verdict==expected and verification.verdict==expected
    assert preauth.get(grant.id).calls_used==1 and preauth.get(grant.id).calls_reserved==0
    assert remote.run_code_check_job(ticket.job_id)==checked and preauth.get(grant.id).calls_used==1
    assert remote.get_code_check_logs(ticket.job_id).result_digest==checked.result.result_digest
    if profile=='login-brand-v1':
     image=remote.get_code_check_screenshot(ticket.job_id);assert hashlib.sha256(image).hexdigest()==checked.result.screenshot_digest
     (home/'login-actual.png').write_bytes(image);entry['screenshot_path']=str(home/'login-actual.png')
    else:entry['compilation_succeeded']=True
    entry['budget_snapshot']=budget.snapshot(task.task_id);save();print(json.dumps({'case':name,'job':checked.status,'verdict':checked.result.verdict,'actual_tests':checked.result.tests_run}),flush=True)
   # Reopen the actual API/SDK state from a fresh Windows process; no executor calls.
   original=record['cases'][0]
   code="""from apcore.sdk.client import LocalClient
from apcore.execution import isolated_checks
import sys,json
def forbidden(*a,**k):raise AssertionError('read-only recovery attempted execution')
isolated_checks.execute=forbidden
client=LocalClient();job=client.get_code_check_job(sys.argv[1]);verification=client.get_automatic_verification(job.run_id)
print(json.dumps({'job_id':job.job_id,'status':job.status,'verdict':job.result.verdict,'delivery_id':verification.delivery_id}))
"""
   child=subprocess.run([os.sys.executable,'-c',code,original['job_id']],capture_output=True,timeout=30,env={**os.environ,'PYTHONUTF8':'1'})
   assert child.returncode==0,child.stderr.decode(errors='replace');record['cross_process_read']=json.loads(child.stdout)
   assert record['cross_process_read']['delivery_id']==original['verification']['delivery_id']
   # Verify stopping an actual nonempty owned check cgroup, not only its wrapper.
   slow="import time\ntime.sleep(30)\ndef discounted_total(a,p): return '0.00'\n"
   entry,task,run,grant,ticket=fixture('cancel-inflight',slow)
   inspection="import pathlib,json;p=pathlib.Path('/sys/fs/cgroup/oneagent-checks');print(json.dumps([{'name':x.name,'pids':x.joinpath('cgroup.procs').read_text().split()} for x in p.glob('check-*') if x.is_dir() and x.joinpath('cgroup.procs').read_text().strip()]))"
   with ThreadPoolExecutor(max_workers=1) as pool:
    future=pool.submit(local.run_code_check_job,ticket.job_id);active=[];deadline=time.monotonic()+20
    while not future.done() and time.monotonic()<deadline:
     result=subprocess.run(['C:/Windows/System32/wsl.exe','-d','OneAgentM1','-u','root','--cd','/','--exec','python3','-I','-c',inspection],capture_output=True,timeout=10)
     if result.returncode==0:active=json.loads(result.stdout)
     if len(active)==1:break
    assert len(active)==1,'actual owned payload process group was not observed'
    entry['actual_group_before_stop']=active[0];save();started=time.monotonic()
    stopped=remote.stop_code_check_job(ticket.job_id)
    assert stopped.status=='unknown' and stopped.cancel_requested
    final=future.result(timeout=20);entry['stop_elapsed_seconds']=time.monotonic()-started
   entry['job']=final.model_dump(mode='json');assert final.status=='canceled' and final.result.verdict=='unknown'
   assert preauth.get(grant.id).calls_used==1
   result=subprocess.run(['C:/Windows/System32/wsl.exe','-d','OneAgentM1','-u','root','--cd','/','--exec','python3','-I','-c',inspection],capture_output=True,timeout=10)
   assert result.returncode==0 and json.loads(result.stdout)==[]
   entry['no_payload_groups_after_stop']=True;save();print(json.dumps({'case':'cancel-inflight','status':final.status,'seconds':entry['stop_elapsed_seconds']}),flush=True)
  record['status']='passed'
 except Exception as exc:record['status']='failed';record['error_type']=type(exc).__name__;record['error']=str(exc)[:1000]
 finally:record['source_unchanged']=hashes()==frozen;save()
 print(json.dumps({'status':record['status'],'source_unchanged':record['source_unchanged'],'provider_requests':0,'actual_new_tokens':0}),flush=True)
 return int(record['status']!='passed')
if __name__=='__main__':raise SystemExit(main())
