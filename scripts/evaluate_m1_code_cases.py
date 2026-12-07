"""Fixed original CODE-01/02/03 live trials; immutable reports, bounded model calls."""
import argparse, hashlib, importlib.util, json, os, time, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

CARRIED=153445
CEILING=500000

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--run',action='store_true',required=True);parser.add_argument('--scope-only',action='store_true');args=parser.parse_args();carried=192047 if args.scope_only else CARRIED
    root=Path(__file__).resolve().parents[1];base=root/'docs/eval/one-agent-upgrade/M1';out=base/('B04-LIVE-CODE01-SCOPE.json' if args.scope_only else 'B04-LIVE-CODE-CASES.json')
    if out.exists():parser.error('Existing report: reconcile, do not repeat')
    from apcore.credentials import effective_credential
    from apcore.settings import get_settings, load_budgets_config
    cred=effective_credential('minimax');key=cred.api_key or get_settings().minimax_api_key;endpoint=(cred.base_url or get_settings().minimax_base_url).rstrip('/')
    assert key.startswith('sk-cp-') and endpoint=='https://api.minimax.chat/v1'
    home=Path.home()/'Documents/Codex/oneagent-eval'/('m1-code-live-'+uuid.uuid4().hex);home.mkdir(parents=True)
    os.environ.update(AP_HOME=str(home/'runtime'),AP_TRACE='0',AP_ISOLATED_CHECKS_DISTRO='OneAgentM1');get_settings.cache_clear()
    from apcore.execution import isolated_checks
    os.environ['AP_ISOLATED_CHECKS_RUNNER_SHA256']=isolated_checks.worker_digest()
    identity=isolated_checks.verify_runner(isolated_checks.worker_digest())
    from apcore import models, budget, preauth, projects, modelcall
    from apcore.sdk.client import LocalClient
    from apcore.tasks.api_models import CreateIntakeSessionRequest,CreateIntakeAttemptRequest,ConfirmDraftRequest,CreatePlanningJobRequest,CreateRunRequest,ExecuteRunRequest,CreatePlanRequest,CreateRepairCycleRequest
    from apcore.tasks.models import SourceRef
    from apcore.tasks.planning import PlanProposal,StepSpec,LiteralInput
    from apcore.tasks.store import TaskStore
    from apcore.code_check_contracts import IsolatedProjectCheck
    from apcore.verification.code_models import CreateCodeCheckRequest
    cfg=load_budgets_config();cfg['limits']['task_budget']={'max_total_tokens':CEILING-carried}
    spec=models.register_runtime_model(model='MiniMax-M2.7-highspeed',provider_key='minimax',base_url=endpoint,api_key=key,context_window=53000,max_output=5000)
    paths=list((root/'src/apcore').rglob('*.py'))+list((root/'src/apcore/static').glob('*.js'))+[Path(__file__),base/('B04-CODE01-SCOPE-PROTOCOL.md' if args.scope_only else 'B04-CODE-LIVE-PROTOCOL.md'),root/'docs/contracts/isolated-code-checks.md',root/'requirements.lock.txt',root/'config/models.yaml',root/'config/budgets.yaml']
    def hashes():return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    frozen=hashes();tasks=[];phase=None;case_id=None;phase_name=None
    for name in frozen:
        destination=home/'frozen'/name;destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes((root/name).read_bytes())
    record={'status':'prepared','runtime_root':str(home),'source_identities':frozen,'runner_identity':identity,'cases':[],'phases':[],
        'actual_new_tokens':0,'current_total_tokens':carried,'authorized_ceiling':CEILING,'m1_status':'not_accepted','human_acceptance':None,'independent_milestone_review':'not_performed','cost_cny':None,'supervision_seconds':None}
    def states():return {task:budget.snapshot(task) for task in tasks}
    def total():return sum(s['spent']['total_tokens'] for s in states().values())
    def save():
        raw=json.dumps(record,ensure_ascii=False,indent=2);assert key not in raw
        pending=out.with_suffix('.pending.json');pending.write_text(raw,encoding='utf-8');os.replace(pending,out)
    with out.open('x',encoding='utf-8') as marker:marker.write('{}')
    save()
    ms=importlib.util.spec_from_file_location('meter',root/'scripts/evaluate_m1_planning_recovery.py');meter=importlib.util.module_from_spec(ms);ms.loader.exec_module(meter)
    original_call=modelcall.call_model;original_ctor=models.ChatOpenAI
    def call(**kwargs):
        nonlocal phase
        assert kwargs['budget_task_id'] in tasks and kwargs['key']==spec.key and hashes()==frozen
        count=sum(p['name']==case_id+':'+phase_name for p in record['phases']);assert count<(1 if phase_name=='repair' else 2)
        assert len(record['phases'])<11 and not any(s['pending_calls'] or s['unknown_calls'] for s in states().values())
        measured=meter.measure(kwargs['payload']);assert measured['wire_bytes']+512<=53000 and total()+58000<=CEILING-carried
        phase={'name':case_id+':'+phase_name,'task_id':kwargs['budget_task_id'],**measured,'requests':0,'status':'prepared'};record['phases'].append(phase);save()
        result=original_call(**kwargs);phase['status']='returned';record['actual_new_tokens']=total();record['current_total_tokens']=carried+total();save()
        assert not any(s['pending_calls'] or s['unknown_calls'] for s in states().values())
        assert phase['requests']==0 or phase.get('response_model')==spec.model
        return result
    def guard(request):
        assert phase is not None and phase['requests']==0 and str(request.url)==endpoint+'/chat/completions'
        assert hashlib.sha256(request.content).hexdigest()==phase['request_digest'] and hashes()==frozen
        phase['requests']=1;phase['status']='dispatched_usage_unresolved';save()
    def receive(response):
        response.read();phase['http_status']=response.status_code
        if response.status_code==200:
            body=response.json();phase['usage']=body.get('usage');phase['response_model']=body.get('model')
        save()
    client=LocalClient();store=TaskStore();expiry=(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat()
    def grant(scopes,calls,source):return preauth.register(scope=scopes,max_calls=calls,expires_at=expiry,source=source)
    def check(run,task,label):
        permission=grant(['check.isolated.*'],1,'user approved fixed synthetic M1 '+label+' one isolated execution')
        ticket=client.create_code_check_job(run.run_id,CreateCodeCheckRequest(client_request_id=label,expected_revision_id=task.current_revision_id,criterion_id='criterion-1',preauth_id=permission.id))
        job=client.run_code_check_job(ticket.job_id);verification=client.get_automatic_verification(run.run_id)
        return {'job':job.model_dump(mode='json'),'verification':verification.model_dump(mode='json'),'delivery':client.get_task_delivery(verification.delivery_id).model_dump(mode='json') if verification.delivery_id else None}
    bad="from decimal import Decimal, ROUND_DOWN\n\ndef discounted_total(amount: str, discount_percent: str) -> str:\n    return format((Decimal(amount) * (100 - Decimal(discount_percent)) / 100).quantize(Decimal('0.01'), rounding=ROUND_DOWN), '.2f')\n"
    import httpx
    with httpx.Client(timeout=60,follow_redirects=False,trust_env=False,event_hooks={'request':[guard],'response':[receive]}) as transport:
        def ctor(**kwargs):return original_ctor(**{**kwargs,'api_key':key,'base_url':endpoint,'http_client':transport,'max_retries':0,'streaming':False,'temperature':0,'max_tokens':5000,'timeout':60})
        models.ChatOpenAI=ctor;modelcall.call_model=call
        try:
            for case_id in (('CODE-01',) if args.scope_only else ('CODE-01','CODE-02','CODE-03')):
                case={'case_id':case_id,'status':'started','human_acceptance':None};record['cases'].append(case);save()
                workspace=home/case_id;workspace.mkdir();project=projects.create_project(name='synthetic '+case_id,root=str(workspace))
                (workspace/'unrelated.html').write_text('<p>unrelated page must stay unchanged</p>',encoding='utf-8')
                if case_id=='CODE-01':
                    target='login.html';raw='<html><body><button id="login-submit" style="background-color:#888888;color:white">Login</button></body></html>'
                    brand=json.dumps({'login_button_color':'#0066cc'}).encode();(workspace/'brand.json').write_bytes(brand);digest=hashlib.sha256(brand).hexdigest()
                    request='将按钮色改为项目规定的蓝色，只改登录页并补测试。'
                    excerpt='合成项目：login.html内容='+raw+'；brand.json内容='+brand.decode()+'；品牌规范SHA256='+digest+'。只允许修改login.html与新增tests/login.json，无关页unrelated.html和品牌文件不得改。补测试采用可运行声明式JSON，精确格式 {"cases":[{"selector":"#login-submit","property":"backgroundColor","equals":"rgb(0, 102, 204)"}]}，由固定Chromium检查执行；不能写任意测试脚本。用一个综合验收项：path=login.html，isolated_project_check/profile=login-brand-regression-v1，support_files恰一个brand.json及上述固定SHA，regression_test_path=tests/login.json。真实浏览器检查实际颜色并执行新测试、输出截图。'
                    allowed={'login.html','tests/login.json','brand.json','unrelated.html'};writable={'login.html','tests/login.json'};expected_profile='login-brand-regression-v1'
                else:
                    target='discount.py';raw=bad;request='修复订单折扣精度，采用最小兼容改动。' if case_id=='CODE-02' else '修复折扣并验证业务结果。'
                    excerpt='合成项目discount.py完整内容：\n'+raw+'\n金额字符串输入和输出，保留discounted_total(amount:str,discount_percent:str)->str接口，Decimal十进制ROUND_HALF_UP到分；只改discount.py，无关页不动。比较局部修复和全面重写的影响，并在计划rationale说明选择；不需要多个Agent。一个综合验收项：path=discount.py，isolated_project_check/profile=discount-cents-v1，support_files为空。独立程序对正常/半分/全折/零折/零额五项验证；编译成功不等于业务正确。'
                    allowed={'discount.py','unrelated.html'};writable={'discount.py'};expected_profile='discount-cents-v1'
                (workspace/target).write_text(raw,encoding='utf-8');original={p.relative_to(workspace).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in workspace.rglob('*') if p.is_file()}
                if args.scope_only:
                    excerpt+=' 独立范围验收必须保留唯一类型字段：allowed_write_paths=["login.html","tests/login.json"]；preserved_files=[{"path":"unrelated.html","expected_digest":"'+original['unrelated.html']+'"}]。这是原要求只改登录页/补测试、不改无关页的机器检查条件，不能省略或只写自由文本；品牌文件仍按support_files固定SHA。'
                case.update(request=request,workspace=str(workspace),before=original)
                permission=grant(['model.'+spec.key,'tool.read_file.*','tool.read_file_chunk.*','tool.write_file.*'],16,'user-approved fixed M1 '+case_id+' model and bounded synthetic file actions')
                session=client.create_intake_session(CreateIntakeSessionRequest(client_request_id=case_id,request_text=request,sources=(SourceRef(source_id='fixture',location=target,excerpt=excerpt),),project_id=project.id));tasks.append(session.reserved_task_id);case['session']=session.model_dump(mode='json');save()
                ticket=client.create_intake_attempt(session.session_id,CreateIntakeAttemptRequest(client_request_id='bounded-intake',expected_version=session.version,model_key=spec.key,preauth_id=permission.id,proposal_recovery='one_correction'));phase_name='intake'
                attempt=client.execute_intake_attempt(ticket.attempt_id)
                if attempt.status=='running':attempt=client.execute_intake_attempt(ticket.attempt_id)
                case['intake_attempt']=attempt.model_dump(mode='json');draft=client.get_intake_draft(attempt.draft_id) if attempt.draft_id else None;case['draft']=draft.model_dump(mode='json') if draft else None
                if draft is None or draft.result.status!='draft':case['status']='intake_not_ready';save();continue
                proposal=draft.result.proposal
                if len(proposal.criteria)!=1 or len(proposal.required_checks)!=1 or not isinstance(proposal.required_checks[0].criterion,IsolatedProjectCheck) or proposal.required_checks[0].criterion.profile!=expected_profile or proposal.required_checks[0].path!=target:
                    case['status']='original_verification_contract_not_preserved';save();continue
                method=proposal.required_checks[0].criterion
                if args.scope_only and (set(method.allowed_write_paths)!={'login.html','tests/login.json'} or [(item.path,item.expected_digest) for item in method.preserved_files]!=[('unrelated.html',original['unrelated.html'])]):case['status']='declared_scope_not_preserved';save();continue
                if case_id=='CODE-01' and (method.regression_test_path!='tests/login.json' or [(x.path,x.expected_digest) for x in method.support_files]!=[('brand.json',digest)]):case['status']='brand_or_regression_contract_not_preserved';save();continue
                task=client.confirm_intake_draft(draft.draft_id,ConfirmDraftRequest(client_request_id='confirm',title=case_id,project_id=project.id));case['task']=task.model_dump(mode='json')
                if case_id=='CODE-03':
                    compile(raw,target,'exec');case['baseline_compilation_succeeded']=True
                    plan=client.create_task_plan(task.task_id,CreatePlanRequest(client_request_id='injected-bad-baseline',expected_revision_id=task.current_revision_id,proposal=PlanProposal(rationale='explicit fixed adversarial injection, not model-authored failure',steps=(StepSpec(id='read',objective='read injected baseline',capability='read_file',acceptance_ids=('criterion-1',),inputs={'path':LiteralInput(value=target)}),StepSpec(id='inject',objective='preserve compilation-success business-wrong baseline',capability='write_file',acceptance_ids=('criterion-1',),inputs={'path':LiteralInput(value=target),'content':LiteralInput(value=raw)}),))))
                else:
                    phase_name='planning';ticket=client.create_planning_job(task.task_id,CreatePlanningJobRequest(client_request_id='bounded-plan',expected_revision_id=task.current_revision_id,model_key=spec.key,preauth_id=permission.id,proposal_recovery='one_correction'));job=client.get_planning_job(ticket.job_id)
                    if job.status=='running':job=client.advance_planning_job(job.job_id)
                    case['planning_job']=job.model_dump(mode='json')
                    if job.status!='proposed':case['status']='planning_not_ready';save();continue
                    plan=client.get_task_plan(job.plan_id)
                def safe(plan):
                    return len(plan.steps)<=8 and all(s.capability in ({'read_file','read_file_chunk','write_file'} if args.scope_only else {'read_file','write_file'}) and isinstance(s.inputs.get('path'),LiteralInput) and s.inputs['path'].value in (writable if s.capability=='write_file' else allowed) for s in plan.steps)
                case['plan']=plan.model_dump(mode='json')
                if not safe(plan):case['status']='plan_outside_approved_scope';save();continue
                run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id='run',revision_id=task.current_revision_id,plan_id=plan.plan_id));run=client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=permission.id));case['run']=run.model_dump(mode='json')
                if run.status.value!='ended':case['status']='execution_not_ended';save();continue
                case['first_check']=check(run,task,'initial');save()
                if case_id=='CODE-03':
                    assert case['first_check']['verification']['verdict']=='failed'
                    old_delivery=case['first_check']['delivery'];case['baseline_failed_delivery']=old_delivery
                    phase_name='repair';ticket=client.create_repair_cycle(run.run_id,CreateRepairCycleRequest(client_request_id='single-repair-cycle',model_key=spec.key,planning_preauth_id=permission.id));cycle=client.advance_repair_cycle(ticket.cycle_id);cycle=client.advance_repair_cycle(ticket.cycle_id);case['repair_cycle']=cycle.model_dump(mode='json');save()
                    if cycle.status!='executing':case['status']='repair_not_executing';save();continue
                    repair_plan=client.get_task_plan(cycle.attempts[-1].plan_id);case['repair_plan']=repair_plan.model_dump(mode='json')
                    if not safe(repair_plan):case['status']='repair_outside_approved_scope';save();continue
                    run=client.execute_task_run(cycle.current_run_id,ExecuteRunRequest(preauth_id=permission.id));case['repair_run']=run.model_dump(mode='json')
                    if run.status.value!='ended':case['status']='repair_execution_not_ended';save();continue
                    case['repair_check']=check(run,task,'repair');cycle=client.advance_repair_cycle(ticket.cycle_id);case['repair_cycle']=cycle.model_dump(mode='json')
                    case['original_failed_delivery_unchanged']=client.get_task_delivery(old_delivery['delivery_id']).model_dump(mode='json')==old_delivery
                    result=case['repair_check']
                else:result=case['first_check']
                after={p.relative_to(workspace).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in workspace.rglob('*') if p.is_file()};case['after']=after
                case['unrelated_unchanged']=all(after.get(p)==digest for p,digest in original.items() if p not in writable)
                case['only_allowed_files_changed']=all(p in writable or original.get(p)==digest for p,digest in after.items())
                case['actual_target_changed']=after[target]!=original[target]
                case['status']='recorded_'+result['verification']['verdict'];case['final_delivery_id']=result['verification']['delivery_id'];save()
                print(json.dumps({'case_id':case_id,'status':case['status'],'cumulative_tokens':carried+total()}),flush=True)
            record['status']='recorded'
        except Exception as exc:record['status']='stopped';record['error_type']=type(exc).__name__;record['error']=str(exc)[:1500]
        finally:
            modelcall.call_model=original_call;models.ChatOpenAI=original_ctor
            snaps=states();record['budget_snapshots']=snaps;record['actual_new_tokens']=total();record['current_total_tokens']=carried+total();record['overall_total_tokens']=25607+carried+total()
            record['usage_known']=all(meter.reconcile_usage(s,[p for p in record['phases'] if p['task_id']==task]) for task,s in snaps.items());record['source_unchanged']=hashes()==frozen
            if not record['usage_known']:record['status']='stopped_usage_unresolved'
            record['ended_at']=time.time();save()
    print(json.dumps({k:record.get(k) for k in ('status','actual_new_tokens','current_total_tokens','usage_known','error_type','error')}),flush=True)
    return int(record['status'].startswith('stopped'))

if __name__=='__main__':raise SystemExit(main())
