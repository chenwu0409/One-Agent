"""One explicit manual repair proposal on a new frozen code baseline; no old cycle reset."""
import argparse, hashlib, importlib.util, json, os
from datetime import datetime, timedelta, timezone
from pathlib import Path

CARRIED=97112
CEILING=500000

def main():
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--preflight',action='store_true');mode.add_argument('--run',action='store_true')
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1];base=root/'docs/eval/one-agent-upgrade/M1'
    pre=base/'B05-M1-REPAIR2-PREFLIGHT.json';out=base/('B05-LIVE-REPAIR2.json' if args.run else pre.name)
    if out.exists():parser.error('Existing result: reconcile, never repeat')
    seed=json.loads((base/'B05-REPAIR1-PREFLIGHT.json').read_text(encoding='utf-8'))
    key='synthetic';endpoint='https://offline.invalid/v1'
    if args.run:
        from apcore.credentials import effective_credential
        from apcore.settings import get_settings
        credential=effective_credential('minimax');key=credential.api_key or get_settings().minimax_api_key
        endpoint=(credential.base_url or get_settings().minimax_base_url).rstrip('/')
        assert key.startswith('sk-cp-') and endpoint=='https://api.minimax.chat/v1'
    os.environ['AP_HOME']=str(Path(seed['runtime_root'])/'runtime');os.environ['AP_TRACE']='0'
    from apcore.settings import get_settings,load_budgets_config
    get_settings.cache_clear()
    from apcore import models,budget,preauth,modelcall
    from apcore.tasks.store import TaskStore
    from apcore.tasks.repair import get_cycle
    from apcore.tasks.planning_jobs import create_job,get_job,run_job
    from apcore.tasks.api_models import CreatePlanningJobRequest
    from apcore.tasks.proposal_attempts import _attempts
    from apcore.tasks.planner import _planning_payload
    from apcore.tasks.repair_evidence import load_repair_evidence
    from apcore.capabilities import default_registry
    store=TaskStore();cycle=get_cycle(store,seed['cycle_id']);assert cycle.status=='needs_decision'
    cycle_before=cycle.model_dump(mode='json')
    baseline=budget.snapshot(cycle.task_id);assert not baseline['pending_calls'] and not baseline['unknown_calls']
    spent=baseline['spent']
    cfg=load_budgets_config();cfg['limits']['task_budget']={'max_total_tokens':spent['total_tokens']+CEILING-CARRIED}
    spec=models.register_runtime_model(model='MiniMax-M2.7-highspeed',provider_key='minimax',base_url=endpoint,api_key=key,context_window=53000,max_output=5000)
    paths=list((root/'src/apcore').rglob('*.py'))+[Path(__file__),base/'B05-M1-REPAIR2-PROTOCOL.md',root/'requirements.lock.txt',root/'config/budgets.yaml',root/'config/models.yaml']
    def hashes():return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    identity=hashes()
    ms=importlib.util.spec_from_file_location('meter',root/'scripts/evaluate_m1_planning_recovery.py');meter=importlib.util.module_from_spec(ms);ms.loader.exec_module(meter)
    if args.run:
        frozen=json.loads(pre.read_text(encoding='utf-8'));assert frozen['source_identities']==identity and frozen['admitted'] and frozen['baseline_spent']==spent
        job=get_job(store,frozen['job_id']);assert job.status=='running' and not job.dispatch_claimed and job.repair_delivery_id==seed['source_delivery_id']
    else:
        grant=preauth.register(scope=['model.'+spec.key],max_calls=1,expires_at=(datetime.now(timezone.utc)+timedelta(hours=8)).isoformat(),source='User requested full M1 next batch; one new manual repair2 planning proposal, no old cycle reset')
        ticket,_=create_job(store,cycle.task_id,CreatePlanningJobRequest(client_request_id='m1-manual-repair2',expected_revision_id=cycle.revision_id,repair_delivery_id=seed['source_delivery_id'],model_key=spec.key,preauth_id=grant.id,dry=False))
        job=get_job(store,ticket.job_id)
    evidence=load_repair_evidence(store,job.task_id,job.revision_id,job.repair_delivery_id)
    measured=meter.measure(_planning_payload(store.get_revision(job.revision_id),default_registry(),evidence))
    admitted=measured['wire_bytes']+512<=53000 and 58000<=CEILING-CARRIED
    if args.run:assert measured==frozen['measurement']
    record={'status':'prepared' if args.run else 'preflight_complete','admitted':admitted,'source_identities':identity,'measurement':measured,'runtime_root':seed['runtime_root'],'task_id':job.task_id,'revision_id':job.revision_id,'job_id':job.job_id,'source_delivery_id':job.repair_delivery_id,'baseline_spent':spent,'requests':0,'actual_new_tokens':0,'current_total_tokens':CARRIED,'authorized_ceiling':CEILING,'m1_status':'not_accepted','cost_cny':None}
    def save():
        raw=json.dumps(record,ensure_ascii=False,indent=2)
        if args.run:assert key not in raw
        pending=out.with_suffix('.pending.json');pending.write_text(raw,encoding='utf-8');os.replace(pending,out)
    with out.open('x',encoding='utf-8') as marker:marker.write('{}')
    save()
    if args.preflight:print(json.dumps({'admitted':admitted,'job_id':job.job_id,**measured,'requests':0}));return int(not admitted)
    import httpx
    from langchain_openai import ChatOpenAI
    def guard(request):
        assert record['requests']==0 and str(request.url)==endpoint+'/chat/completions'
        assert hashlib.sha256(request.content).hexdigest()==measured['request_digest'] and hashes()==identity
        record['requests']=1;record['status']='dispatched_usage_unresolved';save()
    def receive(response):
        response.read();record['http_status']=response.status_code
        if response.status_code==200:
            body=response.json();record['usage']=body.get('usage');record['response_model']=body.get('model')
        save()
    with httpx.Client(timeout=60,follow_redirects=False,trust_env=False,event_hooks={'request':[guard],'response':[receive]}) as transport:
        def factory(k):return ChatOpenAI(model=spec.model,base_url=endpoint,api_key=key,temperature=0,max_tokens=5000,max_retries=0,streaming=False,timeout=60,http_client=transport)
        try:
            result=run_job(store,job.job_id,model_factory=factory);record['job']=result.model_dump(mode='json')
            with store._connection() as conn:attempts=_attempts(conn,result)
            record['attempts']=[a.model_dump(mode='json',exclude={'input_messages','response_text'}) for a in attempts]
            assert len(attempts)==1
            if result.plan_id:record['plan']=store.get_plan(result.plan_id).model_dump(mode='json')
            record['status']='recorded'
        except Exception as exc:record['status']='stopped';record['error_type']=type(exc).__name__
        finally:
            snap=budget.snapshot(job.task_id);record['budget_snapshot']=snap
            record['actual_new_tokens']=snap['spent']['total_tokens']-spent['total_tokens'];record['current_total_tokens']=CARRIED+record['actual_new_tokens'];record['overall_total_tokens']=25607+record['current_total_tokens']
            record['usage_known']=meter.reconcile_usage(snap,[record],spent);record['source_unchanged']=hashes()==identity
            record['old_cycle_unchanged']=get_cycle(store,seed['cycle_id']).model_dump(mode='json')==cycle_before
            if not record['usage_known']:record['status']='stopped_usage_unresolved'
            save()
    print(json.dumps({k:record.get(k) for k in ['status','actual_new_tokens','current_total_tokens','usage_known','old_cycle_unchanged','job']},ensure_ascii=True))
    return int(record['status'].startswith('stopped'))
if __name__=='__main__':raise SystemExit(main())
