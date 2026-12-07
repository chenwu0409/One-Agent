"""Install an immutable trusted worker version into the already approved dedicated WSL environment."""
import argparse,hashlib,json,re,subprocess
from pathlib import Path

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--install',action='store_true',required=True);parser.add_argument('--distro',default='OneAgentM1');args=parser.parse_args()
 if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',args.distro) is None:parser.error('invalid WSL distribution identity')
 source=Path(__file__).resolve().parents[1]/'src/apcore/execution/isolated_worker.py';raw=source.read_bytes();digest=hashlib.sha256(raw).hexdigest()
 installer="""import sys,pathlib,hashlib,os
raw=sys.stdin.buffer.read();digest=sys.argv[1]
assert hashlib.sha256(raw).hexdigest()==digest
root=pathlib.Path('/opt/oneagent-checks');root.mkdir(exist_ok=True)
assert not root.is_symlink();os.chown(root,0,0);root.chmod(0o755)
version=root/digest;version.mkdir(exist_ok=True)
assert not version.is_symlink();os.chown(version,0,0);version.chmod(0o755)
target=version/'worker.py';assert not target.is_symlink()
if target.exists():assert target.read_bytes()==raw
else:
 temp=version/'worker.pending';temp.write_bytes(raw);os.chown(temp,0,0);temp.chmod(0o555);os.replace(temp,target)
version.chmod(0o555)
print(hashlib.sha256(target.read_bytes()).hexdigest())
"""
 command=['C:/Windows/System32/wsl.exe','-d',args.distro,'-u','root','--cd','/','--exec','/usr/bin/python3','-I']
 result=subprocess.run(command+['-c',installer,digest],input=raw,capture_output=True,timeout=30)
 if result.returncode!=0:raise SystemExit(result.stderr.decode(errors='replace'))
 identity=subprocess.run(command+['/opt/oneagent-checks/'+digest+'/worker.py','--identity'],capture_output=True,timeout=30)
 if identity.returncode!=0:raise SystemExit(identity.stderr.decode(errors='replace'))
 data=json.loads(identity.stdout);assert data['runner_digest']==digest and data['uid']==1000
 print(json.dumps({'distribution':args.distro,'worker_sha256':digest,'identity':data,'configuration_written':False},ensure_ascii=True))
 return 0
if __name__=='__main__':raise SystemExit(main())
