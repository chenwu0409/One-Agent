"""Disposable real HTTP service and worker for actual browser controls, never provider traffic."""
import argparse,hashlib,json,os,socket,threading,time
from datetime import datetime,timedelta,timezone
from pathlib import Path


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--runtime',required=True);args=parser.parse_args()
    runtime=Path(args.runtime).resolve();runtime.mkdir(parents=True,exist_ok=False)
    os.environ.update(AP_HOME=str(runtime/'private'),AP_MAEF_OFFLINE='1',AP_TRACE='0',AP_EVAL_SAMPLES_DIR=str(runtime/'samples'))
    import httpx
    def deny(*args,**kwargs):raise AssertionError('UI control attempted provider HTTP')
    async def deny_async(*args,**kwargs):raise AssertionError('UI control attempted async provider HTTP')
    httpx.HTTPTransport.handle_request=deny;httpx.AsyncHTTPTransport.handle_async_request=deny_async
    from apcore import tenancy
    tenancy.load_tenants_config=lambda:{'defaults':{'scopes':['read','run','approve','manage_projects']},'tenants':{}}
    from apcore import projects,preauth,models
    from apcore.tasks.models import RevisionSpec
    from apcore.tasks.api_models import CreateTaskRequest
    from apcore.tasks.continuation import list_continuations
    from apcore.tasks.store import TaskStore
    from apcore.tasks.worker import run_supervision_cycle
    from apcore.criteria import ArtifactRequirement,TextContains
    from apcore.sdk.client import LocalClient
    from langchain_core.messages import AIMessage
    local=LocalClient();calls=[];http_calls=[];worker_errors=[]
    class Model:
        apcore_offline=True
        def bind(self,**kwargs):return self
        def invoke(self,messages,**kwargs):
            payload=json.loads(messages[-1].content);calls.append({'revision_id':payload['revision']['revision_id'],'context':payload.get('planning_context')})
            materials=payload.get('planning_context',{}).get('materials',[])
            content='UI verified: '+(materials[0]['content'] if materials else 'missing context')
            proposal={'rationale':'Synthetic model consumes actual authorized reference','options':[{'id':'simple','approach':'Use actual disclosed note','verification_method':'Original independent required method','fallback':'Stop and preserve evidence'}],'selected_option_id':'simple',
                'steps':[{'id':'write','objective':'Save actual report','capability':'write_file','acceptance_ids':['criterion-1'],'inputs':{'path':{'kind':'literal','value':'report.txt'},'content':{'kind':'literal','value':content}}}]}
            return AIMessage(content=json.dumps(proposal),response_metadata={'apcore_offline':True})
    model=Model();models.build_chat_model=lambda _:model
    from apcore.verification import review_jobs
    review_jobs.build_chat_model=lambda _:model
    grant=preauth.register(scope=['model.m27','tool.read_file_chunk.*','tool.write_file.*'],max_calls=30,
        source='M2 isolated browser control only; explicit synthetic provider',expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat())
    cases={}
    for name,note in [('normal','source-alpha'),('recover','source-beta'),('stop','source-gamma')]:
        root=runtime/name;root.mkdir();(root/'notes.txt').write_text(note,encoding='utf-8')
        project=projects.create_project(name='M2 UI '+name,root=str(root))
        task=local.create_task(CreateTaskRequest(client_request_id='ui-'+name,title='M2 UI '+name,project_id=project.id,
            spec=RevisionSpec(request_text='Read the disclosed note and deliver its required local report',objective='UI report from actual source',criteria=('Matches the actual note',),
                required_checks=(ArtifactRequirement(path='report.txt',criterion=TextContains(id='criterion-1',text='UI verified: '+note)),))))
        cases[name]={'task_id':task.task_id,'revision_id':task.current_revision_id,'root':str(root),'original_note':note}
    from apcore.api import app
    @app.middleware('http')
    async def observe(request,call_next):
        response=await call_next(request)
        http_calls.append({'method':request.method,'path':request.url.path,'status':response.status_code})
        return response
    stop=threading.Event();faulted=False
    def snapshot():
        store=TaskStore()
        return {'cases':{name:{**case,'continuations':[item.model_dump(mode='json') for item in list_continuations(store,case['task_id'])],
            'report':(Path(case['root'])/'report.txt').read_text(encoding='utf-8') if (Path(case['root'])/'report.txt').exists() else None} for name,case in cases.items()},
            'model_calls':calls,'grant_calls_used':preauth.get(grant.id).calls_used,'requests':http_calls,'worker_errors':worker_errors,'source_fault_injected':faulted,'real_provider_tokens':0}
    def publish():
        target=runtime/'observations.json';temporary=runtime/'observations.tmp'
        temporary.write_text(json.dumps(snapshot(),ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(target)
    def worker():
        nonlocal faulted
        deadline=time.monotonic()+1200
        while not stop.is_set() and time.monotonic()<deadline:
            try:
                report=run_supervision_cycle(TaskStore(),owner='real-browser-test-worker',limit=25)
                worker_errors.extend(str(error) for error in report.errors)
                if not faulted:
                    parents=list_continuations(TaskStore(),cases['recover']['task_id'])
                    if any(parent.context_snapshot_id and parent.disposition=='active' and parent.planning_job_id is None for parent in parents):
                        Path(cases['recover']['root'],'notes.txt').write_text('Injected changed source',encoding='utf-8');faulted=True
                publish()
            except Exception as exc:worker_errors.append(type(exc).__name__+': '+str(exc))
            if (runtime/'STOP-SERVER.flag').exists():break
            stop.wait(0.6)
        stop.set()
        server.should_exit=True
    import uvicorn
    listener=socket.socket();listener.bind(('127.0.0.1',0));port=listener.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='error'))
    source_paths=[Path('src/apcore/api.py'),*Path('src/apcore/static').glob('*.js'),Path('src/apcore/static/console.html'),Path(__file__)]
    metadata={'runtime_root':str(runtime),'url':f'http://127.0.0.1:{port}/','cases':cases,'grant_id':grant.id,'model_key':'m27',
        'scope':'real HTTP/browser/worker/files, explicit synthetic planning provider; no production data','source_identities':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in source_paths},'provider_http_blocked':True}
    (runtime/'session.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'url':metadata['url'],'runtime_root':str(runtime),'cases':cases,'grant_id':grant.id}),flush=True)
    thread=threading.Thread(target=worker,daemon=True);thread.start()
    try:server.run(sockets=[listener])
    finally:
        stop.set();thread.join(timeout=10);listener.close();publish()
        (runtime/'FINISHED').write_text('finished',encoding='utf-8')
    return 0


if __name__=='__main__':raise SystemExit(main())
