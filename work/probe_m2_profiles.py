"""Synthetic fixed-profile probes in the approved WSL environment, never a model assessment."""
import base64,hashlib,json,subprocess,tempfile,time
from datetime import datetime,timezone
from pathlib import Path
from apcore.verification.code_models import CodeCheckOutput
root=Path(__file__).resolve().parents[1];base=root/"docs/eval/one-agent-upgrade/M2";out=base/"P06-REAL-PROFILES.json"
if out.exists():raise SystemExit("Existing probe; reconcile original result rather than repeat")
worker=root/"src/apcore/execution/isolated_worker.py";digest=hashlib.sha256(worker.read_bytes()).hexdigest()
home=Path.home()/"Documents/Codex/oneagent-eval"/("m2-real-profiles-"+digest[:12]);home.mkdir(parents=True,exist_ok=True)
command=["C:/Windows/System32/wsl.exe","-d","OneAgentM1","-u","root","--cd","/","--exec","/usr/bin/python3","-I","/opt/oneagent-checks/"+digest+"/worker.py"]
identity=subprocess.run(command+["--identity"],capture_output=True,timeout=30);assert identity.returncode==0,identity.stderr.decode(errors="replace")
info=json.loads(identity.stdout);assert info["runner_digest"]==digest and info["uid"]==1000 and info["parent_memory_bytes"]==2147483648 and info["parent_pids"]==256
record={"status":"running","identity":info,"worker_sha256":digest,"started_at":datetime.now(timezone.utc).isoformat(),"cases":[],"real_model_tokens_added":0,"m2_accepted":False,"human_measurement":None}
def save():out.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding="utf-8")
with out.open("x",encoding="utf-8") as f:f.write("{}")
def file(name,text):return {"path":name,"content_b64":base64.b64encode(text.encode()).decode()}
good="""from decimal import Decimal,ROUND_HALF_UP
def discount(amount):
 amount=Decimal(str(amount))
 if amount<0: raise ValueError('negative amount')
 return (amount*Decimal('0.85')).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
"""
old=json.loads((base/"fixtures/M2-CODE-02.json").read_text(encoding="utf-8"))["files"]["discount.py"]
cases=[("fixed85-original-wrong","discount-fixed85-v1",file("discount.py",old),[],"failed"),
    ("fixed85-correct","discount-fixed85-v1",file("discount.py",good),[],"passed"),
    ("fixed85-rounding-wrong","discount-fixed85-v1",file("discount.py",good.replace("ROUND_HALF_UP","ROUND_DOWN")),[],"failed"),
    ("fixed85-negative-wrong","discount-fixed85-v1",file("discount.py",good.replace(" if amount<0: raise ValueError('negative amount')\n","")),[],"failed")]
fixture=json.loads((base/"fixtures/M2-CODE-01.json").read_text(encoding="utf-8"))["files"]
brand=file("brand.json",fixture["brand.json"]);regression=file("cases.json",json.dumps({"cases":[{"selector":"#login-button","property":"backgroundColor","equals":"rgb(24, 119, 242)"}]}))
for name,html,verdict in (("primary-original-wrong",fixture["login.html"],"failed"),("primary-correct",fixture["login.html"].replace("#777777","#1877f2"),"passed")):
    cases.append((name,"login-brand-primary-regression-v1",file("login.html",html),[brand,regression],verdict))
save()
for name,profile,target,support,expected in cases:
    payload={"protocol":"isolated-check-v1","profile":profile,"target":target,"support_files":support}
    payload_hash=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    started=time.monotonic()
    with tempfile.TemporaryFile() as stdout,tempfile.TemporaryFile() as stderr:
        child=subprocess.Popen(command+["--execute"],stdin=subprocess.PIPE,stdout=stdout,stderr=stderr)
        record["active_case"]={"name":name,"pid":child.pid,"input_digest":payload_hash};save()
        child.stdin.write(json.dumps(payload).encode()+b"\n");child.stdin.flush()
        try:child.wait(timeout=95)
        except subprocess.TimeoutExpired:
            child.stdin.write(b"STOP\n");child.stdin.flush();child.wait(timeout=15)
        finally:child.stdin.close()
        stdout.seek(0);raw=stdout.read(4*1024*1024);stderr.seek(0);errors=stderr.read(65536).decode(errors="replace")
    entry={"name":name,"profile":profile,"expected":expected,"launcher_exit_code":child.returncode,"elapsed_seconds":round(time.monotonic()-started,2),"input_digest":payload_hash,"stderr":errors}
    if child.returncode==0:
        actual=json.loads(raw);CodeCheckOutput.model_validate(actual)
        image=actual.pop("screenshot_b64",None)
        if image:
            path=home/(name+".png");path.write_bytes(base64.b64decode(image));entry.update(screenshot_path=str(path),screenshot_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        entry["result"]=actual;entry["matches_expected"]=(actual["verdict"]==expected and actual["input_digest"]==payload_hash and actual["runner_digest"]==digest and actual["cleanup_confirmed"] is True)
    else:entry.update(matches_expected=False,stdout=raw.decode(errors="replace"))
    record["cases"].append(entry);record.pop("active_case",None);save();print(json.dumps({"case":name,"matches":entry["matches_expected"],"actual":entry.get("result",{}).get("verdict")}),flush=True)
record.update(status="passed" if all(c["matches_expected"] for c in record["cases"]) else "failed",ended_at=datetime.now(timezone.utc).isoformat(),worker_unchanged=hashlib.sha256(worker.read_bytes()).hexdigest()==digest);save()
raise SystemExit(int(record["status"]!="passed"))
