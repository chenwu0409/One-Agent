"""Explicit synthetic environment probe, never run by pytest and never a Task acceptance report."""
import argparse,base64,hashlib,json,subprocess,tempfile
from pathlib import Path

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--run',action='store_true',required=True);parser.add_argument('--output',type=Path);args=parser.parse_args()
 root=Path(__file__).resolve().parents[1];worker=root/'src/apcore/execution/isolated_worker.py';expected=hashlib.sha256(worker.read_bytes()).hexdigest()
 base=Path.home()/'Documents/Codex/oneagent-isolation';out=args.output or base/'fixed-worker-probe.json'
 if out.exists():parser.error('Existing probe result: reconcile before rerunning')
 command=['C:/Windows/System32/wsl.exe','-d','OneAgentM1','-u','root','--cd','/','--exec','python3','-I','/opt/oneagent-checks/'+expected+'/worker.py']
 identity=subprocess.run(command+['--identity'],capture_output=True,timeout=30);assert identity.returncode==0;assert json.loads(identity.stdout)['runner_digest']==expected
 record={'mode':'synthetic_environment_probe','runner_digest':expected,'identity':json.loads(identity.stdout),'cases':[],'m1_status':'not_accepted','provider_requests':0}
 def save():out.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
 def file(path,text):return {'path':path,'content_b64':base64.b64encode(text.encode()).decode()}
 bad="from decimal import Decimal,ROUND_DOWN\ndef discounted_total(amount,discount_percent):\n return format((Decimal(amount)*(100-Decimal(discount_percent))/100).quantize(Decimal('0.01'),rounding=ROUND_DOWN),'.2f')\n"
 good=bad.replace('ROUND_DOWN','ROUND_HALF_UP')
 cases=[('python-wrong','discount-cents-v1',file('discount.py',bad),[], 'failed'),('python-correct','discount-cents-v1',file('discount.py',good),[], 'passed')]
 brand=file('brand.json',json.dumps({'login_button_color':'#0066cc'}))
 goodhtml='<html><head><style>#login-submit { background-color:#0066cc; color:white }</style></head><body><button id="login-submit">Login</button></body></html>'
 badhtml=goodhtml.replace('</style>','#login-submit { background-color:#ff0000 !important; }</style>')
 cases.extend([('browser-wrong','login-brand-v1',file('login.html',badhtml),[brand],'failed'),('browser-correct','login-brand-v1',file('login.html',goodhtml),[brand],'passed')])
 save()
 for name,profile,target,support,verdict in cases:
  payload={'protocol':'isolated-check-v1','profile':profile,'target':target,'support_files':support}
  with tempfile.TemporaryFile() as stdout,tempfile.TemporaryFile() as stderr:
   process=subprocess.Popen(command+['--execute'],stdin=subprocess.PIPE,stdout=stdout,stderr=stderr)
   process.stdin.write(json.dumps(payload).encode()+b'\n');process.stdin.flush()
   try:process.wait(timeout=90)
   except subprocess.TimeoutExpired:
    process.stdin.write(b'STOP\n');process.stdin.flush();process.wait(timeout=15)
   finally:process.stdin.close()
   stdout.seek(0);raw=stdout.read(4*1024*1024);stderr.seek(0);errors=stderr.read(65536).decode(errors='replace')
  entry={'name':name,'expected_verdict':verdict,'launcher_exit_code':process.returncode,'stderr':errors}
  if process.returncode==0:
   result=json.loads(raw);image=result.pop('screenshot_b64',None)
   if image:
    data=base64.b64decode(image);(base/(name+'.png')).write_bytes(data);entry['image_sha256']=hashlib.sha256(data).hexdigest()
   entry['result']=result;entry['matches_expected']=result['verdict']==verdict and result['runner_digest']==expected
  else:entry['stdout']=raw.decode(errors='replace');entry['matches_expected']=False
  record['cases'].append(entry);save();print(json.dumps({'case':name,'matches_expected':entry['matches_expected'],'result_verdict':entry.get('result',{}).get('verdict'),'tests_run':entry.get('result',{}).get('tests_run')}),flush=True)
 record['status']='passed' if all(c['matches_expected'] for c in record['cases']) else 'failed';save()
 return int(record['status']!='passed')
if __name__=='__main__':raise SystemExit(main())
