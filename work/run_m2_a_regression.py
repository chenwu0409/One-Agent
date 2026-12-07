"""One justified A integrity checkpoint; frozen inputs and isolated runtime, no live model."""
import hashlib,json,os,subprocess,sys,time,uuid
from datetime import datetime,timezone
from pathlib import Path
import xml.etree.ElementTree as ET


def main():
    root=Path(__file__).resolve().parents[1];base=root/'docs/eval/one-agent-upgrade/M2';out=base/'A-REGRESSION.json'
    if out.exists():raise SystemExit('Existing A regression: reconcile original process/log before any new run')
    last=json.loads((base/'P03-INTAKE-MODEL-REAUTH-VERIFICATION.json').read_text(encoding='utf-8'))
    assert last['exit_code']==0 and last['source_unchanged'] and last['tests']==37
    old=json.loads((base/'P03-INTAKE-MODEL-REAUTH-INPUTS.json').read_text(encoding='utf-8'))
    assert all(hashlib.sha256((root/p).read_bytes()).hexdigest()==h for p,h in old['files'].items())
    paths=set()
    for folder in ('src','tests','scripts','config','docs/contracts','docs/plans'):
        paths.update(p for p in (root/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    paths.update(root/name for name in ('pyproject.toml','requirements.lock.txt','AGENTS.md','DEVELOPMENT.md','GLOSSARY.md','README.md','HANDOFF.md',
        'docs/eval/one-agent-upgrade/M1/CLOSURE.md','docs/eval/one-agent-upgrade/I00/cases.json','docs/eval/one-agent-upgrade/M2/cases.json','docs/eval/one-agent-upgrade/M2/PROTOCOL.md'))
    paths.update((base/'fixtures').rglob('*'));paths.add(Path(__file__).resolve());paths={p for p in paths if p.is_file()}
    def hashes():return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}
    before=hashes();home=Path.home()/'Documents/Codex/oneagent-eval'/('m2-a-regression-'+uuid.uuid4().hex);home.mkdir(parents=True)
    for name in before:
        target=home/'frozen'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((root/name).read_bytes())
    assert hashes()==before
    bootstrap="""import sys,httpx

def deny(*args,**kwargs):raise AssertionError('Offline whole-repository checkpoint denied real HTTP transport')
async def deny_async(*args,**kwargs):raise AssertionError('Offline whole-repository checkpoint denied real async HTTP transport')
httpx.HTTPTransport.handle_request=deny
httpx.AsyncHTTPTransport.handle_async_request=deny_async
sys.path.insert(0,'tests')
import pytest
raise SystemExit(pytest.main(sys.argv[1:]))
"""
    junit=home/'pytest.xml';log=home/'pytest.log'
    command=[sys.executable,'-c',bootstrap,'-p','m2_test_support','-q','-p','no:cacheprovider','--junitxml',str(junit),'--basetemp',str(home/'pytest-temp')]
    record={'status':'running','head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
        'dirty_state_sha256':hashlib.sha256(subprocess.check_output(['git','status','--porcelain'],cwd=root)).hexdigest(),
        'runtime_root':str(home),'source_identities':before,'command':command,'cwd':str(root),'executable':sys.executable,'python':sys.version,
        'started_at':datetime.now(timezone.utc).isoformat(),'log_path':str(log),'junit_path':str(junit),'model_dispatches_by_runner':0,
        'model_network_guard':'HTTPX sync/async real transports denied before collection and by autouse fixture; not an OS firewall',
        'm2_status':'not_accepted','human_acceptance':None,'independent_review':'not_run','real_model_tokens_added':0}
    def save():
        pending=out.with_suffix('.pending.json');pending.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');os.replace(pending,out)
    with out.open('x',encoding='utf-8') as marker:marker.write('{}')
    save();env={**os.environ,'PYTHONUTF8':'1','AP_HOME':str(home/'test-runtime'),'AP_TRACE':'0'}
    started=time.monotonic()
    with log.open('wb') as output:
        child=subprocess.Popen(command,cwd=root,env=env,stdout=output,stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        record['pid']=child.pid;save();print(json.dumps({k:record[k] for k in ('pid','runtime_root','log_path','junit_path')}),flush=True)
        code=child.wait()
    after=hashes();record.update(exit_code=code,elapsed_seconds=round(time.monotonic()-started,2),ended_at=datetime.now(timezone.utc).isoformat(),
        source_unchanged=after==before,changed_inputs=[p for p,h in before.items() if after.get(p)!=h])
    if junit.exists():
        tree=ET.parse(junit).getroot();suites=[tree] if tree.tag=='testsuite' else list(tree.iter('testsuite'))
        record['counts']={key:sum(int(s.get(key,'0')) for s in suites) for key in ('tests','errors','failures','skipped')}
        record['counts']['passed']=record['counts']['tests']-sum(record['counts'][key] for key in ('errors','failures','skipped'))
        record['junit_sha256']=hashlib.sha256(junit.read_bytes()).hexdigest()
    record['status']='passed' if code==0 and record['source_unchanged'] else 'failed' if code else 'invalidated_source_changed'
    save();print(json.dumps({k:record.get(k) for k in ('status','exit_code','elapsed_seconds','counts','source_unchanged','changed_inputs')},ensure_ascii=True),flush=True)
    return int(record['status']!='passed')


if __name__=='__main__':raise SystemExit(main())
