"""Frozen remaining M1 normal cases, one call per stage; no automatic resampling."""
import argparse,hashlib,importlib.util,json,os,time,uuid
from pathlib import Path
from datetime import datetime,timedelta,timezone
CARRIED=111116
CEILING=500000

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--run',action='store_true',required=True);args=parser.parse_args()
    root=Path(__file__).resolve().parents[1];base=root/'docs/eval/one-agent-upgrade/M1';out=base/'B05-LIVE-M1-NORMAL.json'
    if out.exists():parser.error('Existing record: reconcile, never repeat')
    from apcore.credentials import effective_credential
    from apcore.settings import get_settings,load_budgets_config
    cred=effective_credential('minimax');key=cred.api_key or get_settings().minimax_api_key;endpoint=(cred.base_url or get_settings().minimax_base_url).rstrip('/')
    assert key.startswith('sk-cp-') and endpoint=='https://api.minimax.chat/v1'
    home=Path.home()/'Documents/Codex/oneagent-eval'/('m1-normal-'+uuid.uuid4().hex);home.mkdir(parents=True)
    os.environ['AP_HOME']=str(home/'runtime');os.environ['AP_TRACE']='0';get_settings.cache_clear()
    from apcore import models,budget,preauth,projects,modelcall
    from apcore.sdk.client import LocalClient
    from apcore.tasks.api_models import CreateIntakeSessionRequest,CreateIntakeAttemptRequest,ConfirmDraftRequest,CreatePlanningJobRequest,CreateRunRequest,ExecuteRunRequest
    from apcore.tasks.models import SourceRef
    from apcore.tasks.planning import LiteralInput
    from apcore.verification.semantic_models import CreateReviewJobRequest
    from apcore.verification.review_jobs import run_review_job
    from apcore.verification.automatic import verify_predefined_delivery
    from apcore.tasks.store import TaskStore
    from apcore.criteria import SemanticReview,CsvSalesSummary
    cfg=load_budgets_config();cfg['limits']['task_budget']={'max_total_tokens':CEILING-CARRIED}
    spec=models.register_runtime_model(model='MiniMax-M2.7-highspeed',provider_key='minimax',base_url=endpoint,api_key=key,context_window=53000,max_output=5000)
    paths=list((root/'src/apcore').rglob('*.py'))+[Path(__file__),base/'B05-M1-NORMAL-PROTOCOL.md',root/'requirements.lock.txt',root/'config/models.yaml',root/'config/budgets.yaml']
    def hashes():return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    identity=hashes();tasks=[];current=None
    record={'status':'prepared','runtime_root':str(home),'source_identities':identity,'cases':[],'phases':[],'actual_new_tokens':0,'current_total_tokens':CARRIED,'authorized_ceiling':CEILING,'m1_status':'not_accepted','human_acceptance':None,'supervision_seconds':None,'cost_cny':None,'independent_milestone_review':'not_performed','started_at':time.time()}
    def snapshots():return {task:budget.snapshot(task) for task in tasks}
    def total():return sum(s['spent']['total_tokens'] for s in snapshots().values())
    def save():
        raw=json.dumps(record,ensure_ascii=False,indent=2);assert key not in raw
        tmp=out.with_suffix('.pending.json');tmp.write_text(raw,encoding='utf-8');os.replace(tmp,out)
    with out.open('x',encoding='utf-8') as marker:marker.write('{}')
    save()
    ms=importlib.util.spec_from_file_location('meter',root/'scripts/evaluate_m1_planning_recovery.py');meter=importlib.util.module_from_spec(ms);ms.loader.exec_module(meter)
    import httpx
    from langchain_openai import ChatOpenAI
    original_call=modelcall.call_model;original_ctor=models.ChatOpenAI
    def guard(request):
        assert current is not None and current['requests']==0 and str(request.url)==endpoint+'/chat/completions'
        assert hashlib.sha256(request.content).hexdigest()==current['request_digest'] and hashes()==identity
        current['requests']=1;current['status']='dispatched_usage_unresolved';save()
    def receive(response):
        response.read();current['http_status']=response.status_code
        if response.status_code==200:
            body=response.json();current['usage']=body.get('usage');current['response_model']=body.get('model')
        save()
    def call(**kwargs):
        nonlocal current
        task=kwargs['budget_task_id'];assert task in tasks and kwargs['key']==spec.key
        assert sum(p['name']==current_case+':'+phase_name for p in record['phases'])==0
        assert not any(s['pending_calls'] or s['unknown_calls'] for s in snapshots().values())
        measured=meter.measure(kwargs['payload']);assert measured['wire_bytes']+512<=53000 and total()+58000<=CEILING-CARRIED
        current={'name':current_case+':'+phase_name,'task_id':task,**measured,'requests':0,'status':'not_dispatched'};record['phases'].append(current);save()
        result=original_call(**kwargs)
        current['status']='returned';record['actual_new_tokens']=total();record['current_total_tokens']=CARRIED+total();save()
        assert not any(s['pending_calls'] or s['unknown_calls'] for s in snapshots().values())
        assert current['requests']==0 or current.get('response_model')==spec.model
        return result
    client=LocalClient();store=TaskStore()
    with httpx.Client(timeout=60,follow_redirects=False,trust_env=False,event_hooks={'request':[guard],'response':[receive]}) as transport:
        def ctor(**kwargs):return original_ctor(**{**kwargs,'api_key':key,'base_url':endpoint,'http_client':transport,'max_retries':0,'streaming':False,'temperature':0,'max_tokens':5000,'timeout':60})
        models.ChatOpenAI=ctor;modelcall.call_model=call
        try:
            for current_case in ['RESEARCH-01','DATA-01','DATA-02']:
                case={'case_id':current_case,'status':'started','goal_verdict':'requires_independent_assessment','human_acceptance':None};record['cases'].append(case);save()
                workspace=home/current_case;workspace.mkdir();project=projects.create_project(name='synthetic '+current_case,root=str(workspace))
                if current_case=='RESEARCH-01':
                    raw='阶段一已完成；阶段二进行中；阶段三仅计划。尚无整体上线结论。'.encode('utf-8');path='progress.txt';source=SourceRef(source_id='progress',location=path,excerpt=raw.decode())
                    request='依据附带材料总结项目进度，区分事实与建议。保存为report.txt，三个阶段状态准确、关键事实可定位来源、建议不混作已实施事实作为一个综合验收项；只核对给定材料，不核实外部来源真实性。'
                else:
                    path='sales.csv'
                    raw=('id,amount\nA,10.00\nA,10.00\nB,20.50\nC,非法金额\n' if current_case=='DATA-01' else 'id,amount\n'+''.join(f'O{i},1.00\n' for i in range(10000))).encode('utf-8')
                    policy={'order_column':'id','amount_column':'amount','currency':'CNY','currency_column':None,'duplicate_rule':'same_order_same_amount','invalid_policy':'exclude_and_report','allow_negative':False}
                    digest=hashlib.sha256(raw).hexdigest()
                    source=SourceRef(source_id='sales',location=path,excerpt='本地合成销售CSV，所有金额为人民币。SHA256:'+digest+'；行数:'+str(4 if current_case=='DATA-01' else 10000)+'；完整计算必须读取工作区文件，不能根据样本推算最终总额。样本:'+raw.decode().splitlines()[1]+'；明确口径:'+json.dumps(policy,ensure_ascii=False))
                    request=('按订单去重，汇总人民币销售额并列异常。' if current_case=='DATA-01' else '汇总较大销售文件，交付汇总表和依据。')+'全部使用给定口径，同订单同金额去重、非法金额排除并单列；保存summarize_sales_csv产生的report_json为report.json。采用一个综合验收项，独立CsvSalesSummary核对源SHA、完整数据行数、金额、重复与异常；不把全量CSV送入模型。'
                (workspace/path).write_bytes(raw);case['source_digest']=hashlib.sha256(raw).hexdigest();case['request']=request
                grant=preauth.register(scope=['model.'+spec.key,'tool.read_file.*','tool.read_file_chunk.*','tool.write_file.*','tool.summarize_sales_csv.*'],max_calls=11,expires_at=(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat(),source='User-approved M1 fixed normal synthetic case; at most3 model calls and8 local tool actions')
                session=client.create_intake_session(CreateIntakeSessionRequest(client_request_id=current_case,request_text=request,sources=(source,),project_id=project.id));tasks.append(session.reserved_task_id);case['session']=session.model_dump(mode='json');save()
                ticket=client.create_intake_attempt(session.session_id,CreateIntakeAttemptRequest(client_request_id='once',expected_version=session.version,model_key=spec.key,preauth_id=grant.id));phase_name='intake'
                attempt=client.execute_intake_attempt(ticket.attempt_id);case['intake_attempt']=attempt.model_dump(mode='json')
                draft=client.get_intake_draft(attempt.draft_id) if attempt.draft_id else None;case['draft']=draft.model_dump(mode='json') if draft else None
                if draft is None or draft.result.status!='draft':case['status']='intake_not_ready';save();continue
                if len(draft.result.proposal.criteria)!=1 or len(draft.result.proposal.required_checks)!=1:case['status']='comprehensive_contract_not_preserved';save();continue
                method=draft.result.proposal.required_checks[0].criterion
                if not isinstance(method,SemanticReview if current_case=='RESEARCH-01' else CsvSalesSummary):case['status']='unexpected_verification_method';save();continue
                task=client.confirm_intake_draft(draft.draft_id,ConfirmDraftRequest(client_request_id='confirm',title=current_case,project_id=project.id));case['task']=task.model_dump(mode='json');phase_name='planning'
                ticket=client.create_planning_job(task.task_id,CreatePlanningJobRequest(client_request_id='once',expected_revision_id=task.current_revision_id,model_key=spec.key,preauth_id=grant.id));job=client.get_planning_job(ticket.job_id);case['planning_job']=job.model_dump(mode='json')
                if job.status!='proposed':case['status']='planning_not_ready';save();continue
                plan=client.get_task_plan(job.plan_id);case['plan']=plan.model_dump(mode='json')
                allowed=len(plan.steps)<=8
                for step in plan.steps:
                    binding=step.inputs.get('path');allowed=allowed and isinstance(binding,LiteralInput) and binding.value in {path,'report.txt' if current_case=='RESEARCH-01' else 'report.json'} and step.capability in {'read_file','read_file_chunk','write_file','summarize_sales_csv'}
                    if step.capability=='write_file':allowed=allowed and binding.value==('report.txt' if current_case=='RESEARCH-01' else 'report.json')
                if not allowed:case['status']='plan_outside_fixed_scope';save();continue
                run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id='run',revision_id=task.current_revision_id,plan_id=plan.plan_id));run=client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=grant.id));case['run']=run.model_dump(mode='json')
                if run.status.value!='ended':case['status']='execution_not_ended';save();continue
                if current_case=='RESEARCH-01':
                    phase_name='review';ticket=client.create_review_job(run.run_id,CreateReviewJobRequest(client_request_id='once',expected_revision_id=task.current_revision_id,criterion_id='criterion-1',model_key=spec.key,preauth_id=grant.id));review=client.run_review_job(ticket.job_id)
                    case['review']=review.model_dump(mode='json',exclude={'inputs','attempts'})
                verification=verify_predefined_delivery(store,run.run_id);case['verification']=verification.model_dump(mode='json')
                if verification.delivery_id:case['delivery']=client.get_task_delivery(verification.delivery_id).model_dump(mode='json')
                case['source_unchanged']=(workspace/path).read_bytes()==raw;case['status']='recorded_'+verification.verdict;save()
                print(json.dumps({'case':current_case,'status':case['status'],'cumulative_tokens':CARRIED+total()}),flush=True)
            record['status']='recorded'
        except Exception as exc:record['status']='stopped';record['error_type']=type(exc).__name__
        finally:
            modelcall.call_model=original_call;models.ChatOpenAI=original_ctor
            states=snapshots();record['budget_snapshots']=states;record['actual_new_tokens']=total();record['current_total_tokens']=CARRIED+total();record['overall_total_tokens']=25607+CARRIED+total()
            record['usage_known']=all(meter.reconcile_usage(s,[p for p in record['phases'] if p['task_id']==task]) for task,s in states.items());record['source_unchanged']=hashes()==identity
            record['ended_at']=time.time()
            if not record['usage_known']:record['status']='stopped_usage_unresolved'
            save()
    print(json.dumps({'status':record['status'],'cases':[{k:c.get(k) for k in ['case_id','status']} for c in record['cases']],'current_total_tokens':record['current_total_tokens'],'usage_known':record['usage_known']}))
    return int(record['status'].startswith('stopped'))
if __name__=='__main__':raise SystemExit(main())
