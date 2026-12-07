import hashlib,json,os,subprocess,sys,time,uuid
from datetime import datetime,timezone
from pathlib import Path
import xml.etree.ElementTree as ET
root=Path(__file__).resolve().parents[1];name=sys.argv[1];tests=sys.argv[2:]
assert name.replace("-","").isalnum() and tests
out=root/"docs/eval/one-agent-upgrade/M2"/(name+".json")
if out.exists():raise SystemExit("Existing run: reconcile result rather than restart")
paths=[p for folder in ("src","tests","scripts","config","docs/contracts","docs/plans") for p in (root/folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts]
paths += [root/p for p in ("AGENTS.md","DEVELOPMENT.md","GLOSSARY.md","pyproject.toml","requirements.lock.txt")]
paths.append(Path(__file__))
def hashes():return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}
before=hashes();home=Path.home()/"Documents/Codex/oneagent-eval"/(name.lower()+"-"+uuid.uuid4().hex);home.mkdir(parents=True)
for p in paths:
    dest=home/"frozen"/p.relative_to(root);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(p.read_bytes())
assert before==hashes()
bootstrap="import sys,httpx;httpx.HTTPTransport.handle_request=lambda *a,**k:(_ for _ in ()).throw(AssertionError('offline'));sys.path.insert(0,'tests');import pytest;raise SystemExit(pytest.main(sys.argv[1:]))"
command=[sys.executable,"-c",bootstrap,"-p","m2_test_support",*tests,"-q","-p","no:cacheprovider","--junitxml",str(home/"pytest.xml"),"--basetemp",str(home/"temp")]
d={"status":"running","started_at":datetime.now(timezone.utc).isoformat(),"head":subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip(),"dirty_sha256":hashlib.sha256(subprocess.check_output(["git","status","--porcelain"],cwd=root)).hexdigest(),"files":before,"command":command,"runtime_root":str(home),"real_model_tokens_added":0}
def save():out.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding="utf-8")
with out.open("x",encoding="utf-8") as f:f.write("{}")
save();start=time.monotonic()
with (home/"pytest.log").open("wb") as log:
    child=subprocess.Popen(command,cwd=root,env={**os.environ,"AP_HOME":str(home/"home"),"PYTHONUTF8":"1","AP_TRACE":"0"},stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
    d["pid"]=child.pid;save();print(str(home),flush=True);code=child.wait()
d.update(exit_code=code,ended_at=datetime.now(timezone.utc).isoformat(),elapsed_seconds=round(time.monotonic()-start,2),source_unchanged=before==hashes())
if (home/"pytest.xml").exists():
    suites=ET.parse(home/"pytest.xml").getroot().iter("testsuite");d["counts"]={}
    for s in suites:
        for k in ("tests","failures","errors","skipped"):d["counts"][k]=d["counts"].get(k,0)+int(s.get(k,"0"))
d["status"]="passed" if code==0 and d["source_unchanged"] else "failed";save();print(json.dumps({k:v for k,v in d.items() if k not in ("files","command")}),flush=True)
raise SystemExit(code)
