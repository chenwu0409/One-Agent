"""Actual Chromium UI controls over real API snapshots; mutations are explicit UI-only fixtures."""
import argparse,base64,hashlib,json,os,re,subprocess
from pathlib import Path

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--output',default='B04-UI-CONTROL.json');args=parser.parse_args();assert re.fullmatch(r'B04-UI-CONTROL[0-9]*\.json',args.output)
 root=Path(__file__).resolve().parents[1];base=root/'docs/eval/one-agent-upgrade/M1';out=base/args.output
 if out.exists():raise SystemExit('Existing UI report: inspect before another trial')
 seed=json.loads((base/'B04-LIVE-CODE01-CONTINUATION.json').read_text(encoding='utf-8'));assert seed['status']=='recorded_passed'
 os.environ.update(AP_HOME=str(Path(seed['runtime_root'])/'runtime'),AP_TRACE='0')
 from apcore.settings import get_settings
 get_settings.cache_clear()
 from apcore.api import app
 from starlette.testclient import TestClient
 task,revision,run,job=seed['task_id'],seed['revision_id'],seed['run_id'],seed['job_id']
 urls=['/v1/projects','/v1/preauths','/v3/tasks',f'/v3/tasks/{task}',f'/v3/tasks/{task}/revisions/{revision}',f'/v3/tasks/{task}/runs',f'/v3/tasks/{task}/plans',f'/v3/tasks/{task}/planning-jobs',f'/v3/tasks/{task}/repair-cycles',f'/v3/runs/{run}',f'/v3/runs/{run}/isolated-checks',f'/v3/isolated-checks/{job}',f'/v3/isolated-checks/{job}/logs']
 replies={}
 with TestClient(app) as http:
  for url in urls:
   response=http.get(url);assert response.status_code==200,(url,response.status_code);replies[url]=response.json()
  image=http.get(f'/v3/isolated-checks/{job}/screenshot');assert image.status_code==200
 assets={name:(root/'src/apcore/static'/name).read_text(encoding='utf-8') for name in ('ap-client.js','task-workbench.js')}
 ids=set(re.findall(r"byId\('([^']+)'\)",assets['task-workbench.js']))
 controls=''.join(('<select id="'+id+'"></select>') if id in {'task-project','task-authorization','task-plan-picker','task-proposal-recovery'} else ('<button id="'+id+'"></button>') if id in {'task-save','task-plan','task-run','task-more'} else ('<div id="'+id+'"></div>') for id in sorted(ids))
 html='<html><meta charset="utf-8"><body>'+controls+'<script>const IntakeWorkbench={load:async()=>{}};</script><script src="/ap-client.js"></script><script src="/task-workbench.js"></script></body></html>'
 payload={'html':html,'assets':assets,'replies':replies,'screenshot_b64':base64.b64encode(image.content).decode(),'task':task,'run':run,'job':job,'grant':seed['job']['preauth_id']}
 code=r'''
import base64,json,os,sys
os.environ['PLAYWRIGHT_BROWSERS_PATH']='/opt/oneagent-browsers'
from playwright.sync_api import sync_playwright
from urllib.parse import urlparse
d=json.load(sys.stdin);calls=[];failures=[];checks=[];state={'mode':'checked'}
job_path='/v3/isolated-checks/'+d['job'];list_path='/v3/runs/'+d['run']+'/isolated-checks'
original=d['replies'][job_path]
def current():
 value=dict(original)
 if state['mode']!='checked':value.update(status=state['mode'],result=None,detail='cancel_requested' if state['mode']=='unknown' else 'queued',cancel_requested=state['mode']=='unknown',dispatch_claimed=state['mode']=='unknown',finished_at=original['finished_at'] if state['mode']=='unknown' else None)
 return value
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
 page=browser.new_page(viewport={'width':1100,'height':850});page.on('pageerror',lambda error:failures.append(str(error)))
 def route(request_route):
  request=request_route.request;path=urlparse(request.url).path
  if path=='/':request_route.fulfill(content_type='text/html',body=d['html']);return
  if path.lstrip('/') in d['assets']:request_route.fulfill(content_type='text/javascript',body=d['assets'][path.lstrip('/')]);return
  calls.append({'method':request.method,'path':path})
  if request.headers.get('authorization')!='Bearer synthetic-ui-control' or request.headers.get('x-ap-tenant')!='synthetic-ui-fixture':failures.append('missing auth/tenant header')
  if path==job_path+'/screenshot':request_route.fulfill(content_type='image/png',body=base64.b64decode(d['screenshot_b64']));return
  if request.method=='POST':
   if path==list_path:answer={k:original[k] for k in ('job_id','task_id','revision_id','run_id','criterion_id')}
   elif path==job_path+'/run':state['mode']='checked';answer=current()
   elif path==job_path+'/stop':state['mode']='unknown';answer=current()
   else:failures.append('unexpected mutation '+path);request_route.abort();return
  elif path==list_path:answer=[current()]
  elif path==job_path:answer=current()
  elif path in d['replies']:answer=d['replies'][path]
  else:failures.append('unexpected read '+path);request_route.abort();return
  request_route.fulfill(json=answer)
 page.route('http://oneagent.test/**',route);page.goto('http://oneagent.test/')
 page.evaluate("ApClient.setAuth({token:'synthetic-ui-control',tenant:'synthetic-ui-fixture'});TaskWorkbench.load()")
 page.get_by_role('button',name='CODE-01 · 版本 1',exact=True).wait_for();page.get_by_role('button',name='CODE-01 · 版本 1',exact=True).click()
 page.get_by_role('button',name='独立代码检查',exact=True).click()
 page.get_by_text('authored-login-regression：通过',exact=False).wait_for();checks.append('actual checked fixture renders both real observations')
 page.get_by_role('button',name='查看检查日志',exact=True).click();page.locator('#task-delivery-area pre').wait_for();checks.append('actual authorized log read rendered')
 page.get_by_role('button',name='查看这次实际截图',exact=True).click();page.wait_for_function("document.querySelector('#task-delivery-area img')?.naturalWidth===800");checks.append('actual evidence PNG rendered via authenticated blob')
 assert not any(c['method']=='POST' for c in calls);checks.append('all reads and initial refresh cause zero execution')
 page.get_by_role('button',name='保存检查配置：',exact=False).click();page.get_by_text('请先明确选择这次检查使用的已有授权。',exact=True).wait_for();assert not any(c['method']=='POST' for c in calls);checks.append('missing explicit grant refuses create')
 page.locator('#task-authorization').select_option(d['grant']);page.get_by_role('button',name='保存检查配置：',exact=False).click();page.wait_for_function("document.querySelector('#task-delivery-area')?.textContent.includes('authored-login-regression')")
 assert sum(c['path']==list_path and c['method']=='POST' for c in calls)==1 and not any(c['path'].endswith('/run') for c in calls);checks.append('save only creates configuration without execution')
 state['mode']='queued';page.get_by_role('button',name='刷新检查记录（不执行代码）',exact=True).click();page.get_by_role('button',name='按已保存配置开始检查',exact=True).click();page.get_by_text('authored-login-regression：通过',exact=False).wait_for()
 assert sum(c['path']==job_path+'/run' for c in calls)==1;checks.append('explicit start uses original saved job once (UI fixture)')
 state['mode']='queued';page.get_by_role('button',name='刷新检查记录（不执行代码）',exact=True).click();page.get_by_role('button',name='请求停止此检查',exact=True).click();page.get_by_role('button',name='核对原检查结果（不会重新执行）',exact=True).wait_for()
 assert '结果待核对' in page.locator('#task-delivery-area').inner_text() and '停止已请求；尚无执行器清理确认，不能当作已取消。' in page.locator('#task-delivery-area').inner_text()
 assert sum(c['path']==job_path+'/stop' for c in calls)==1;checks.append('unconfirmed stop remains unknown, without claiming cleanup (UI fixture)')
 assert not failures,failures
 png=page.screenshot(full_page=False)
 print(json.dumps({'status':'passed','checks':checks,'requests':calls,'page_errors':failures,'browser_version':browser.version,'screenshot_b64':base64.b64encode(png).decode()}))
 browser.close()
'''
 completed=subprocess.run(['C:/Windows/System32/wsl.exe','-d','OneAgentM1','-u','oneagent','--cd','/tmp','--exec','/opt/oneagent-browser/bin/python','-I','-c',code],input=json.dumps(payload).encode(),capture_output=True,timeout=90)
 result={'status':'failed','scope':'actual-browser-ui-with-real-readonly-api-snapshots-and-explicit-mutation-fixtures','provider_requests':0,'actual_new_tokens':0,'current_total_tokens':192047,'returncode':completed.returncode,'source_identities':{str(Path('src/apcore/static')/name):hashlib.sha256(text.encode()).hexdigest() for name,text in assets.items()}}
 if completed.returncode==0:
  actual=json.loads(completed.stdout);image=base64.b64decode(actual.pop('screenshot_b64'));path=Path(seed['runtime_root'])/'code-check-ui.png';path.write_bytes(image);result.update(actual,screenshot_path=str(path),screenshot_digest=hashlib.sha256(image).hexdigest())
 else:result.update(error=completed.stderr.decode(errors='replace')[-4000:],stdout=completed.stdout.decode(errors='replace')[-1000:])
 out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({k:v for k,v in result.items() if k not in {'source_identities','requests'}},ensure_ascii=True));return int(result['status']!='passed')

if __name__=='__main__':raise SystemExit(main())
