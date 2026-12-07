"""Execute admitted repair2 literally, then review its actual artifact once."""
import argparse,hashlib,importlib.util,json,os
from pathlib import Path
from datetime import datetime,timedelta,timezone
CARRIED=107420
CEILING=500000

def main():
    parser=argparse.ArgumentParser();mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--preflight',action='store_true');mode.add_argument('--run',action='store_true');args=parser.parse_args()
    root=Path(__file__).resolve().parents[1];base=root/'docs/eval/one-agent-upgrade/M1'
    pre=base/'B05-REPAIR2-REVIEW-PREFLIGHT.json';out=base/('B05-LIVE-REPAIR2-REVIEW.json' if args.run else pre.name)
    if out.exists():parser.error('Existing result: reconcile, never repeat')
    seed=json.loads((base/'B05-LIVE-REPAIR2.json').read_text(encoding='utf-8'));assert seed['current_total_tokens']==CARRIED and seed['job']['status']=='proposed' and seed['usage_known']
    key='synthetic';endpoint='https://offline.invalid/v1'
    if args.run:
        from apcore.credentials import effective_credential
        from apcore.settings import get_settings
        cred=effective_credential('minimax');key=cred.api_key or get_settings().minimax_api_key;endpoint=(cred.base_url or get_settings().minimax_base_url).rstrip('/')
        assert key.startswith('sk-cp-') and endpoint=='https://api.minimax.chat/v1'
    work=Path(seed['runtime_root']);os.environ['AP_HOME']=str(work/'runtime');os.environ['AP_TRACE']='0'
    from apcore.settings import get_settings,load_budgets_config
    get_settings.cache_clear()
    from apcore import models,budget,preauth
    from apcore.sdk.client import LocalClient
    from apcore.tasks.store import TaskStore
    from apcore.tasks.api_models import CreateRunRequest,ExecuteRunRequest
    from apcore.tasks.repair import get_cycle
    from apcore.verification.semantic_models import CreateReviewJobRequest
    from apcore.verification.review_jobs import _review_payload,run_review_job
    from apcore.verification.automatic import verify_predefined_delivery
    store=TaskStore();client=LocalClient();task=store.get_task(seed['task_id'])
    oldcycle=get_cycle(store,'d63eb73d96f248f4beaca80c17ee65cf').model_dump(mode='json')
    olddelivery=client.get_task_delivery(seed['source_delivery_id']).model_dump(mode='json')
    source_digest=hashlib.sha256((work/'workspace/options.txt').read_bytes()).hexdigest()
    before=budget.snapshot(task.task_id);assert not before['pending_calls'] and not before['unknown_calls'];baseline=before['spent']
    cfg=load_budgets_config();cfg['limits']['task_budget']={'max_total_tokens':baseline['total_tokens']+CEILING-CARRIED}
    spec=models.register_runtime_model(model='MiniMax-M2.7-highspeed',provider_key='minimax',base_url=endpoint,api_key=key,context_window=20000,max_output=5000)
    paths=list((root/'src/apcore').rglob('*.py'))+[Path(__file__),root/'scripts/evaluate_m1_repair2.py',base/'B05-M1-REPAIR2-PROTOCOL.md',root/'requirements.lock.txt',root/'config/models.yaml',root/'config/budgets.yaml']
    def hashes():return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    identity=hashes()
    if args.run:
        frozen=json.loads(pre.read_text(encoding='utf-8'));assert frozen['source_identities']==identity and frozen['admitted'] and frozen['baseline_spent']==baseline
        run=client.get_task_run(frozen['run_id']);job=client.get_review_job(frozen['job_id'])
        assert run.status.value=='ended' and job.status=='queued' and not job.dry and not job.dispatch_claimed and not job.attempts
    else:
        plan=store.get_plan(seed['job']['plan_id'])
        assert len(plan.steps)==3 and all(s.capability in {'read_file','write_file'} for s in plan.steps)
        assert all(s.inputs['path'].value in {'options.txt','report.txt'} for s in plan.steps)
        expiry=(datetime.now(timezone.utc)+timedelta(hours=8)).isoformat()
        grant=preauth.register(scope=['tool.read_file.*','tool.write_file.*'],max_calls=3,expires_at=expiry,source='Explicit M1 repair2 synthetic workspace actions; original grant unchanged')
        queued=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id='manual-repair2-run',revision_id=task.current_revision_id,plan_id=plan.plan_id))
        run=client.execute_task_run(queued.run_id,ExecuteRunRequest(preauth_id=grant.id))
        assert run.status.value=='ended' and preauth.get(grant.id).calls_used==3
        content=next(s.inputs['content'].value for s in plan.steps if s.capability=='write_file')
        assert (work/'workspace/report.txt').read_bytes()==content.encode('utf-8')
        gate=verify_predefined_delivery(store,run.run_id);assert gate.verdict=='unknown'
        modelgrant=preauth.register(scope=['model.'+spec.key],max_calls=1,expires_at=expiry,source='One independent review of actual new repair2 artifact; original rubric unchanged')
        ticket=client.create_review_job(run.run_id,CreateReviewJobRequest(client_request_id='manual-repair2-review',expected_revision_id=task.current_revision_id,criterion_id='criterion-1',model_key=spec.key,preauth_id=modelgrant.id,dry=False))
        job=client.get_review_job(ticket.job_id)
    ms=importlib.util.spec_from_file_location('meter',root/'scripts/evaluate_m1_planning_recovery.py');meter=importlib.util.module_from_spec(ms);ms.loader.exec_module(meter)
    measured=meter.measure(_review_payload(job.inputs));admitted=measured['wire_bytes']+512<=20000 and 25000<=CEILING-CARRIED
    if args.run:assert measured==frozen['measurement'] and job.input_manifest_digest==frozen['input_manifest_digest']
    record={'status':'prepared' if args.run else 'preflight_complete','admitted':admitted,'source_identities':identity,'measurement':measured,'runtime_root':str(work),'task_id':task.task_id,'run_id':run.run_id,'job_id':job.job_id,'input_manifest_digest':job.input_manifest_digest,'artifact_digest':hashlib.sha256((work/'workspace/report.txt').read_bytes()).hexdigest(),'baseline_spent':baseline,'requests':0,'actual_new_tokens':0,'current_total_tokens':CARRIED,'authorized_ceiling':CEILING,'m1_status':'not_accepted','human_acceptance':None,'independent_milestone_review':'not_performed','cost_cny':None}
    def save():
        raw=json.dumps(record,ensure_ascii=False,indent=2)
        if args.run:assert key not in raw
        temp=out.with_suffix('.pending.json');temp.write_text(raw,encoding='utf-8');os.replace(temp,out)
    with out.open('x',encoding='utf-8') as marker:marker.write('{}')
    save()
    if args.preflight:print(json.dumps({'admitted':admitted,'run_id':run.run_id,'job_id':job.job_id,**measured,'requests':0}));return int(not admitted)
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
            result=run_review_job(store,job.job_id,model_factory=factory)
            record['review']=result.model_dump(mode='json',exclude={'inputs','attempts'})
            record['attempts']=[a.model_dump(mode='json',exclude={'response_text'}) for a in result.attempts]
            record['verification']=verify_predefined_delivery(store,run.run_id).model_dump(mode='json')
            record['status']='recorded'
        except Exception as exc:record['status']='stopped';record['error_type']=type(exc).__name__
        finally:
            snap=budget.snapshot(task.task_id);record['budget_snapshot']=snap
            record['actual_new_tokens']=snap['spent']['total_tokens']-baseline['total_tokens'];record['current_total_tokens']=CARRIED+record['actual_new_tokens'];record['overall_total_tokens']=25607+record['current_total_tokens']
            record['usage_known']=meter.reconcile_usage(snap,[record],baseline);record['source_unchanged']=hashes()==identity
            record['source_material_unchanged']=hashlib.sha256((work/'workspace/options.txt').read_bytes()).hexdigest()==source_digest
            record['old_cycle_unchanged']=get_cycle(store,'d63eb73d96f248f4beaca80c17ee65cf').model_dump(mode='json')==oldcycle
            record['old_failed_delivery_unchanged']=client.get_task_delivery(seed['source_delivery_id']).model_dump(mode='json')==olddelivery
            if not record['usage_known']:record['status']='stopped_usage_unresolved'
            save()
    print(json.dumps({k:record.get(k) for k in ['status','actual_new_tokens','current_total_tokens','usage_known','verification','old_cycle_unchanged','old_failed_delivery_unchanged']},ensure_ascii=True))
    return int(record['status'].startswith('stopped'))
if __name__=='__main__':raise SystemExit(main())
