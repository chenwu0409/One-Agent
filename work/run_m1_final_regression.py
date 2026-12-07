"""Single final whole-repository checkpoint with actual immutable input copies."""
import hashlib,json,os,subprocess,sys,time,uuid
from datetime import datetime,timezone
from pathlib import Path
import xml.etree.ElementTree as ET

def main():
 root=Path(__file__).resolve().parents[1];base=root/'docs/eval/one-agent-upgrade/M1';out=base/'FINAL-REGRESSION.json'
 if out.exists():raise SystemExit('Existing final regression: inspect/reconcile; do not duplicate')
 live=json.loads((base/'B04-LIVE-CODE01-FINAL.json').read_text(encoding='utf-8'))
 planning=json.loads((base/'B04-LIVE-CODE01-BOUNDED.json').read_text(encoding='utf-8'))
 assert live['status']=='recorded_passed' and live['source_unchanged'] and live['token_spend_unchanged'] and planning['usage_known']
 assert (base/'FINAL-REGRESSION-DESIGN.md').is_file()
 home=Path.home()/'Documents/Codex/oneagent-eval'/('m1-final-regression-'+uuid.uuid4().hex);home.mkdir(parents=True)
 paths=[]
 for folder in ('src','tests','scripts','config'):
  paths += [p for p in (root/folder).rglob('*') if p.is_file() and p.suffix in {'.py','.js','.html','.yaml','.yml','.json','.toml'} and '__pycache__' not in p.parts]
 paths += [root/name for name in ('pyproject.toml','requirements.lock.txt','AGENTS.md','DEVELOPMENT.md','GLOSSARY.md','README.md','HANDOFF.md','docs/eval/one-agent-upgrade/M1/CLOSURE.md','docs/eval/one-agent-upgrade/I00/cases.json')]
 paths += list((root/'docs/contracts').glob('*.md'))+list((root/'docs/plans').glob('*.md'))+[Path(__file__)]
 def hashes():return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths))}
 before=hashes()
 for name in before:
  destination=home/'frozen'/name;destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes((root/name).read_bytes())
 assert hashes()==before
 head=subprocess.run(['git','rev-parse','HEAD'],cwd=root,capture_output=True,text=True,check=True).stdout.strip()
 log=home/'pytest.log';junit=home/'pytest.xml'
 command=[sys.executable,'-m','pytest','-q','-p','no:cacheprovider','--junitxml',str(junit),'--basetemp',str(home/'pytest-temp')]
 record={'status':'running','head':head,'runtime_root':str(home),'source_identities':before,'command':command,'cwd':str(root),'started_at':datetime.now(timezone.utc).isoformat(),
  'log_path':str(log),'junit_path':str(junit),'model_dispatches_by_runner':0,'model_usage_metering':'not instrumented across test suite; isolated AP_HOME and offline test fixtures','m1_status':'not_accepted','human_acceptance':None}
 def save():
  pending=out.with_suffix('.pending.json');pending.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(pending,out)
 with out.open('x',encoding='utf-8') as marker:marker.write('{}')
 save();env={**os.environ,'PYTHONUTF8':'1','AP_HOME':str(home/'test-runtime'),'AP_TRACE':'0'}
 started=time.monotonic()
 with log.open('wb') as output:
  child=subprocess.Popen(command,cwd=root,env=env,stdout=output,stderr=subprocess.STDOUT);record['pid']=child.pid;save()
  code=child.wait()
 record.update(exit_code=code,elapsed_seconds=round(time.monotonic()-started,2),ended_at=datetime.now(timezone.utc).isoformat(),source_unchanged=hashes()==before)
 if junit.exists():
  tree=ET.parse(junit).getroot();suites=[tree] if tree.tag=='testsuite' else list(tree.iter('testsuite'))
  record['counts']={field:sum(int(suite.get(field,'0')) for suite in suites) for field in ('tests','errors','failures','skipped')}
  record['counts']['passed']=record['counts']['tests']-sum(record['counts'][field] for field in ('errors','failures','skipped'))
 record['status']='passed' if code==0 and record['source_unchanged'] else 'failed' if code else 'invalidated_source_changed'
 save();print(json.dumps({k:record.get(k) for k in ('status','exit_code','elapsed_seconds','counts','source_unchanged','log_path')},ensure_ascii=True),flush=True)
 return int(record['status']!='passed')

if __name__=='__main__':raise SystemExit(main())
