# Standalone trusted WSL worker. No apcore, project imports, or caller commands here.
import argparse
import base64
import binascii
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import selectors
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import xml.etree.ElementTree as ET

PROTOCOL = 'isolated-check-v1'
PROFILES = ('discount-cents-v1', 'login-brand-v1', 'login-brand-regression-v1', 'discount-fixed85-v1', 'login-brand-primary-regression-v1')
MAX_INPUT = 1024 * 1024
MAX_LOG = 65536
MAX_IMAGE = 2 * 1024 * 1024
TIMEOUT = 60


def validate_payload(payload):
    if not isinstance(payload, dict) or set(payload) != {'protocol', 'profile', 'target', 'support_files'}:
        raise ValueError('invalid worker envelope')
    if payload['protocol'] != PROTOCOL or payload['profile'] not in PROFILES:
        raise ValueError('unsupported worker protocol/profile')
    support = payload['support_files']
    if not isinstance(support, list) or len(support) != {'discount-cents-v1':0,'login-brand-v1':1,'login-brand-regression-v1':2,'discount-fixed85-v1':0,'login-brand-primary-regression-v1':2}[payload['profile']]:
        raise ValueError('profile support input mismatch')
    decoded, total = {}, 0
    for item in [payload['target'], *support]:
        if not isinstance(item, dict) or set(item) != {'path', 'content_b64'} or not isinstance(item['path'], str):
            raise ValueError('invalid worker file')
        name = item['path']; path = PurePosixPath(name.replace('\\', '/'))
        if not name.strip() or not path.parts or path.is_absolute() or PureWindowsPath(name).drive or '..' in path.parts or any(':' in p for p in path.parts):
            raise ValueError('worker path escapes project')
        name = path.as_posix()
        if name in decoded or not isinstance(item['content_b64'], str):
            raise ValueError('duplicate/invalid worker file')
        try:
            raw = base64.b64decode(item['content_b64'], validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError('invalid worker encoding') from exc
        total += len(raw)
        if total > MAX_INPUT:
            raise ValueError('worker input limit exceeded')
        decoded[name] = raw
    return decoded


def _drop_privileges(execution=False):
    # Root executes only this fixed bootstrap, before reading any request bytes.
    import pwd
    account = pwd.getpwnam('oneagent')
    parent = Path('/sys/fs/cgroup/oneagent-checks')
    if os.getuid() != 0:
        raise RuntimeError('trusted cgroup bootstrap unavailable')
    # WSL discards cgroups on VM shutdown. Recreate only our fixed subtree,
    # under a root-only lock, before dropping privileges or reading payloads.
    import fcntl
    lock_fd = os.open('/run/oneagent-checks-bootstrap.lock', os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        if not parent.exists():
            (parent.parent/'cgroup.subtree_control').write_text('+memory +pids +cpu')
            parent.mkdir()
            (parent/'memory.max').write_text('2147483648')
            (parent/'pids.max').write_text('256')
            (parent/'cgroup.subtree_control').write_text('+memory +pids +cpu')
        if (parent/'memory.max').read_text().strip() != '2147483648' or (parent/'pids.max').read_text().strip() != '256':
            raise RuntimeError('trusted parent resource limits changed')
        for path in (parent, parent/'memory.max', parent/'pids.max', parent/'cpu.max', parent/'cgroup.subtree_control'):
            os.chown(path, 0, 0)
        parent.chmod(0o755)
        for path in (parent/'cgroup.procs', parent/'cgroup.threads'):
            os.chown(path, account.pw_uid, account.pw_gid)
    finally:
        os.close(lock_fd)
    runners = parent/'runners'; runners.mkdir(exist_ok=True)
    (runners/'cgroup.procs').write_text(str(os.getpid()))
    group=None
    if execution:
        group=parent/('check-'+uuid.uuid4().hex);group.mkdir(mode=0o755)
        (group/'memory.max').write_text('1073741824')
        (group/'pids.max').write_text('128')
        (group/'cpu.max').write_text('100000 100000')
        # Keep the directory and all limit controls owned by root. The worker
        # can enter/kill this group, but cannot replace it or raise its limits.
        for path in (group/'cgroup.procs',group/'cgroup.threads',group/'cgroup.kill'):
            os.chown(path,account.pw_uid,account.pw_gid)
        pid=os.fork()
        if pid:
            # This tiny privileged janitor never reads/parses request data.
            # The child drops privileges before its first stdin read.
            import signal
            def expire(signum,frame):
                (group/'cgroup.kill').write_text('1')
                try:os.kill(pid,signal.SIGKILL)
                except ProcessLookupError:pass
            signal.signal(signal.SIGALRM,expire);signal.alarm(90)
            try:
                _,status=os.waitpid(pid,0)
            finally:
                signal.alarm(0);(group/'cgroup.kill').write_text('1')
                for _ in range(50):
                    if 'populated 0' in (group/'cgroup.events').read_text():break
                    time.sleep(0.02)
                try:group.rmdir()
                except OSError:pass
            code=os.waitstatus_to_exitcode(status)
            os._exit(code if code>=0 else 128-code)
    os.setgroups([]); os.setgid(account.pw_gid); os.setuid(account.pw_uid)
    os.environ.clear(); os.environ.update(PATH='/usr/bin', LANG='C.UTF-8')
    return parent,group


def _sandbox(root, *, browser=False):
    args = ['/usr/bin/bwrap', '--unshare-all', '--unshare-user', '--unshare-net', '--unshare-pid', '--unshare-cgroup',
        '--new-session', '--die-with-parent', '--cap-drop', 'ALL', '--clearenv',
        '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin',
        '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
        '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',
        '--ro-bind', str(root/'project'), '/project', '--ro-bind', str(root/'checks'), '/checks',
        '--chdir', '/project', '--setenv', 'PATH', '/usr/bin', '--setenv', 'HOME', '/tmp']
    if browser:
        args += ['--ro-bind', '/opt/oneagent-browser', '/opt/oneagent-browser',
            '--ro-bind', '/opt/oneagent-browsers', '/opt/oneagent-browsers',
            '--ro-bind', '/etc/fonts', '/etc/fonts', '--bind', str(root/'output'), '/evidence',
            '--setenv', 'PLAYWRIGHT_BROWSERS_PATH', '/opt/oneagent-browsers']
    return args


def _fixed85_wrapper():
    return """import importlib.util,inspect,json,sys
from decimal import Decimal
spec=importlib.util.spec_from_file_location('candidate',sys.argv[1])
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
parameters=list(inspect.signature(module.discount).parameters.values())
signature_valid=(len(parameters)==1 and parameters[0].name=='amount' and
    parameters[0].kind==inspect.Parameter.POSITIONAL_OR_KEYWORD and parameters[0].default is inspect.Parameter.empty)
reply={'signature_valid':signature_valid}
try:
    value=module.discount(sys.argv[2])
    reply.update(rejected=False,result=str(value) if type(value) in (Decimal,str) else None)
except ValueError:
    reply.update(rejected=True,result=None)
print(json.dumps(reply))
"""


def _fixed85_tests(command):
    return """import subprocess,json
from decimal import Decimal,ROUND_HALF_UP
import pytest
COMMAND=COMMAND_VALUE
IDS=['normal','half-cent','zero-amount','negative-rejected','signature']
def call(amount):
    reply=subprocess.run(COMMAND+[amount],capture_output=True,timeout=10)
    if reply.returncode!=0:raise RuntimeError('isolated candidate call did not complete')
    try:value=json.loads(reply.stdout)
    except (ValueError,TypeError):raise RuntimeError('isolated candidate did not return one JSON result')
    if not isinstance(value,dict) or set(value)!={'signature_valid','rejected','result'}:raise RuntimeError('invalid fixed85 result')
    return value
@pytest.mark.parametrize('case',IDS,ids=IDS)
def test_discount(case):
    if case=='signature':
        assert call('1.00')['signature_valid'] is True
    elif case=='negative-rejected':
        for amount in ('-1','-0.01'):assert call(amount)['rejected'] is True
    else:
        amount={'normal':'100.00','half-cent':'0.10','zero-amount':'0.00'}[case]
        expected=(Decimal(amount)*Decimal('0.85')).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        value=call(amount)
        assert value['rejected'] is False and type(value['result']) is str and value['result']==format(expected,'.2f')
""".replace('COMMAND_VALUE',repr(command))


def _python_profile(root, target, profile="discount-cents-v1"):
    wrapper = '''import importlib.util,json,sys
spec=importlib.util.spec_from_file_location('candidate',sys.argv[1])
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
value=module.discounted_total(sys.argv[2],sys.argv[3])
print(json.dumps({'result':value}))
'''
    if profile=='discount-fixed85-v1':wrapper=_fixed85_wrapper()
    (root/'checks/call.py').write_text(wrapper)
    command = _sandbox(root) + ['--', '/usr/bin/python3', '-I', '/checks/call.py', '/project/'+target]
    # The independent pytest controller never imports candidate code. Each call runs
    # in a separate PID/network/filesystem namespace without this test controller's files.
    test = '''import subprocess,json
from decimal import Decimal,ROUND_HALF_UP
import pytest
CASES=[('10.05','10'),('0.05','10'),('100.00','100'),('100.00','0'),('0.00','10')]
IDS=['normal','half-cent','full-discount','zero-discount','zero-amount']
COMMAND=COMMAND_VALUE
@pytest.mark.parametrize('amount,percent',CASES,ids=IDS)
def test_discount(amount,percent):
    expected=(Decimal(amount)*(Decimal('100')-Decimal(percent))/Decimal('100')).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
    reply=subprocess.run(COMMAND+[amount,percent],capture_output=True,timeout=10)
    if reply.returncode!=0:raise RuntimeError('isolated candidate call did not complete')
    try:value=json.loads(reply.stdout)['result']
    except (ValueError,KeyError,TypeError):raise RuntimeError('isolated candidate did not return one JSON result')
    assert type(value) is str and value==format(expected,'.2f'), f'expected={expected}; actual={value!r}'
'''.replace('COMMAND_VALUE', repr(command))
    if profile=='discount-fixed85-v1':test=_fixed85_tests(command)
    (root/'checks/test_discount.py').write_text(test)
    controller = '''import pytest,sys
class Classification:
    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self,item,call):
        outcome=yield
        report=outcome.get_result()
        if report.when=='call':
            kind='passed' if call.excinfo is None else ('assertion' if call.excinfo.type is AssertionError else 'runtime')
            item.user_properties.append(('oneagent_failure_kind',kind))
            report.user_properties.append(('oneagent_failure_kind',kind))
raise SystemExit(pytest.main(sys.argv[1:],plugins=[Classification()]))
'''
    (root/'checks/controller.py').write_text(controller)
    return ['/usr/bin/python3', '-I', str(root/'checks/controller.py'), '-q', '-p', 'no:cacheprovider',
        '--noconftest', '--confcutdir='+str(root/'checks'), '--junitxml='+str(root/'output/tests.xml'),
        str(root/'checks/test_discount.py')]


def regression_cases(value, expected, profile='login-brand-regression-v1'):
    selector='#login-button' if profile=='login-brand-primary-regression-v1' else '#login-submit'
    case={'selector':selector,'property':'backgroundColor','equals':expected}
    if not isinstance(value,dict) or set(value)!={'cases'} or value['cases'] != [case]:
        raise ValueError('authored regression must contain the fixed, nonempty brand assertion')
    return value['cases']


def _browser_profile(root, target, support, regression=None, profile='login-brand-v1'):
    brand = json.loads((root/'project'/support).read_text(encoding='utf-8'))
    field='primary' if profile=='login-brand-primary-regression-v1' else 'login_button_color'
    selector='#login-button' if profile=='login-brand-primary-regression-v1' else '#login-submit'
    color = brand.get(field) if isinstance(brand, dict) else None
    import re
    if not isinstance(color, str) or re.fullmatch(r'#[0-9a-fA-F]{6}', color) is None:
        raise ValueError('brand specification requires '+field+'=#RRGGBB')
    expected = 'rgb('+', '.join(str(int(color[n:n+2],16)) for n in (1,3,5))+')'
    cases=regression_cases(json.loads((root/'project'/regression).read_text(encoding='utf-8')),expected,profile) if regression else []
    code = '''from playwright.sync_api import sync_playwright
import json
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    context=browser.new_context(viewport={'width':800,'height':600},java_script_enabled=False,service_workers='block')
    page=context.new_page()
    page.goto(TARGET_URL,wait_until='load',timeout=10000)
    button=page.locator(FIXED_SELECTOR)
    actual=button.evaluate('(e)=>getComputedStyle(e).backgroundColor') if button.count()==1 else None
    page.screenshot(path='/evidence/login.png',full_page=False)
    observations=[{'name':'rendered-login-brand','passed':actual==EXPECTED_COLOR,'detail':'expected='+EXPECTED_COLOR+'; actual='+str(actual)}]
    for case in REGRESSION_CASES:
        locator=page.locator(case['selector'])
        observed=locator.evaluate('(e)=>getComputedStyle(e).backgroundColor') if locator.count()==1 else None
        observations.append({'name':'authored-login-regression','passed':observed==case['equals'],'detail':'expected='+case['equals']+'; actual='+str(observed)})
    print(json.dumps({'name':'rendered-login-brand','actual':actual,'expected':EXPECTED_COLOR,'passed':actual==EXPECTED_COLOR,'browser_version':browser.version,'observations':observations}))
    browser.close()
'''.replace('TARGET_URL', repr('file:///project/'+target)).replace('EXPECTED_COLOR', repr(expected)).replace('REGRESSION_CASES', repr(cases)).replace('FIXED_SELECTOR',repr(selector))
    (root/'checks/browser.py').write_text(code)
    return _sandbox(root, browser=True)+['--', '/opt/oneagent-browser/bin/python', '-I', '/checks/browser.py']


def _monitor(command, root, group):
    canceled = threading.Event(); cancel_reason = []
    def watch():
        message = os.read(sys.stdin.fileno(), 64)
        cancel_reason.append('canceled' if message.strip()==b'STOP' else 'host_disconnected')
        canceled.set()
    threading.Thread(target=watch, daemon=True).start()
    def limits():
        import resource
        os.setsid(); (group/'cgroup.procs').write_text(str(os.getpid()))
        resource.setrlimit(resource.RLIMIT_FSIZE, (16*1024*1024,16*1024*1024))
        resource.setrlimit(resource.RLIMIT_NOFILE, (256,256))
    env={'PATH':'/usr/bin','LANG':'C.UTF-8','PYTEST_DISABLE_PLUGIN_AUTOLOAD':'1','PYTHONDONTWRITEBYTECODE':'1'}
    process = subprocess.Popen(command, cwd=root/'checks', stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, preexec_fn=limits)
    selector=selectors.DefaultSelector(); selector.register(process.stdout,selectors.EVENT_READ,'stdout'); selector.register(process.stderr,selectors.EVENT_READ,'stderr')
    logs={'stdout':bytearray(),'stderr':bytearray()}; started=time.monotonic(); reason=None
    try:
        while selector.get_map():
            if reason is None and canceled.is_set():reason=cancel_reason[0]
            if reason is None and time.monotonic()-started>TIMEOUT:reason='timeout'
            if reason is not None:(group/'cgroup.kill').write_text('1')
            for key,_ in selector.select(0.1):
                data=os.read(key.fileobj.fileno(),8192)
                if not data:selector.unregister(key.fileobj);continue
                buffer=logs[key.data]
                if len(buffer)+len(data)>MAX_LOG:
                    reason=reason or 'output_limit';data=data[:max(0,MAX_LOG-len(buffer))]
                buffer.extend(data)
        process.wait(timeout=5)
    finally:
        selector.close()
        (group/'cgroup.kill').write_text('1')
        if process.poll() is None:process.wait(timeout=5)
    return process.returncode, {key:bytes(value).decode('utf-8',errors='replace') for key,value in logs.items()}, reason


def _result(root, profile, exit_code, logs, reason, group):
    observations=[]; verdict='unknown'; screenshot=None; browser=None
    if reason is None and profile in {'discount-cents-v1','discount-fixed85-v1'}:
        report=root/'output/tests.xml'
        if report.is_file() and report.stat().st_size<=MAX_LOG:
            cases=list(ET.fromstring(report.read_bytes()).iter('testcase'))
            ids=['normal','half-cent','zero-amount','negative-rejected','signature'] if profile=='discount-fixed85-v1' else ['normal','half-cent','full-discount','zero-discount','zero-amount']
            expected={'test_discount['+key+']' for key in ids}
            if len(cases)==5 and {case.get('name') for case in cases}==expected:
                invalid=False
                for case in cases:
                    failure=case.find('failure'); error=case.find('error'); skipped=case.find('skipped')
                    markers={node.get('value') for node in case.findall('./properties/property') if node.get('name')=='oneagent_failure_kind'}
                    expected_kind='assertion' if failure is not None else 'passed'
                    if error is not None or skipped is not None or markers!={expected_kind}:invalid=True
                    observations.append({'name':case.get('name'),'passed':failure is None and error is None and skipped is None,
                        'detail':failure.get('message','')[:2000] if failure is not None else ('not completed' if error is not None or skipped is not None else 'actual isolated function output matches independent Decimal computation')})
                if not invalid and ((exit_code==0 and all(row['passed'] for row in observations)) or (exit_code==1 and any(not row['passed'] for row in observations))):
                    verdict='passed' if exit_code==0 else 'failed'
    elif reason is None and profile.startswith('login-brand') and exit_code==0:
        row=json.loads(logs['stdout']); image=root/'output/login.png'
        if (isinstance(row,dict) and type(row.get('passed')) is bool and image.is_file() and 8<=image.stat().st_size<=MAX_IMAGE):
            raw=image.read_bytes()
            if raw.startswith(b'\x89PNG\r\n\x1a\n'):
                screenshot=base64.b64encode(raw).decode('ascii'); browser=row.get('browser_version')
                observations=[{'name':'rendered-login-brand','passed':row['passed'],
                    'detail':'expected='+str(row.get('expected'))+'; actual='+str(row.get('actual'))}]
                if profile in {'login-brand-regression-v1','login-brand-primary-regression-v1'}:
                    observations=row.get('observations',[])
                    if len(observations)!=2 or [o.get('name') for o in observations]!=['rendered-login-brand','authored-login-regression'] or any(type(o.get('passed')) is not bool for o in observations):
                        observations=[]
                if observations:verdict='passed' if all(o['passed'] for o in observations) else 'failed'
    events=(group/'memory.events').read_text()
    if any(line.split()[0] in {'oom','oom_kill'} and int(line.split()[1]) for line in events.splitlines()):
        verdict='unknown';reason=reason or 'resource_limit'
    return {'status':'canceled' if reason=='canceled' else ('checked' if verdict!='unknown' else 'unknown'),
        'verdict':verdict,'reason':reason or ('checks_recorded' if verdict!='unknown' else 'check_evidence_incomplete'),
        'tests_run':len(observations),'failed_count':sum(not row['passed'] for row in observations),
        'observations':observations,'stdout':logs['stdout'],'stderr':logs['stderr'],'exit_code':exit_code,
        'screenshot_b64':screenshot,'browser_version':browser,'memory_events':events,
        'limits':{'memory_bytes':int((group/'memory.max').read_text()),'pids':int((group/'pids.max').read_text()),
                  'cpu':(group/'cpu.max').read_text().strip(),'timeout_seconds':TIMEOUT,
                  'locked':all(not os.access(group/name,os.W_OK) for name in ('memory.max','pids.max','cpu.max'))}}


def execute_payload(payload, parent, group):
    files=validate_payload(payload)
    root=Path(tempfile.mkdtemp(prefix='oneagent-check-'))
    try:
        for name in ('project','checks','output'):(root/name).mkdir()
        for name,raw in files.items():
            path=root/'project'/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        target=PurePosixPath(payload['target']['path'].replace('\\','/')).as_posix()
        if payload['profile'] in {'discount-cents-v1','discount-fixed85-v1'}:command=_python_profile(root,target,payload['profile'])
        else:
            support=[PurePosixPath(item['path'].replace('\\','/')).as_posix() for item in payload['support_files']]
            command=_browser_profile(root,target,support[0],support[1] if len(support)==2 else None,payload['profile'])
        exit_code,logs,reason=_monitor(command,root,group)
        result=_result(root,payload['profile'],exit_code,logs,reason,group)
        for _ in range(50):
            if 'populated 0' in (group/'cgroup.events').read_text():break
            time.sleep(0.02)
        result['cleanup_confirmed']='populated 0' in (group/'cgroup.events').read_text()
        if not result['cleanup_confirmed']:
            result.update(status='unknown',verdict='unknown',reason='process_cleanup_unconfirmed')
        result['profile']=payload['profile']; result['protocol']=PROTOCOL
        result['input_digest']=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        result['runner_digest']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        return result
    finally:
        (group/'cgroup.kill').write_text('1')
        try:group.rmdir()
        except OSError:pass
        if root.parent==Path(tempfile.gettempdir()) and root.name.startswith('oneagent-check-'):shutil.rmtree(root)


def main():
    parser=argparse.ArgumentParser();mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--identity',action='store_true');mode.add_argument('--execute',action='store_true');args=parser.parse_args()
    parent,group=_drop_privileges(execution=args.execute)
    if args.identity:
        print(json.dumps({'protocol':PROTOCOL,'profiles':PROFILES,'uid':os.getuid(),
            'runner_digest':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'parent_memory_bytes':int((parent/'memory.max').read_text()),'parent_pids':int((parent/'pids.max').read_text())}))
        return 0
    line=sys.stdin.buffer.raw.readline(2*MAX_INPUT+1)
    if len(line)>2*MAX_INPUT:raise ValueError('worker envelope limit exceeded')
    result=execute_payload(json.loads(line),parent,group)
    print(json.dumps(result,ensure_ascii=True),flush=True)
    return 0


if __name__=='__main__':raise SystemExit(main())
