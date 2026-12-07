"""Release boundary tests use fixtures; real package checks are separately recorded."""
import hashlib
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
import pytest
from apcore.adapters.maef.client import ProcessTransport,MaefClient,MaefError
from apcore.adapters.maef.release import inspect_release,query_command,ReleaseError

@pytest.fixture
def release(tmp_path,monkeypatch):
    root=tmp_path/"release package";root.mkdir();(root/"bin").mkdir();(root/"manifest").mkdir()
    entry=root/"bin/maef.cmd";entry.write_text('@echo off\nnode "%~dp0..\\app\\tools\\maef-runtime\\maef-runtime.mjs" cli %*\n',encoding="utf-8")
    version={"tag":"0.1.0-test","version":"0.1.0","commit":"a"*40}
    (root/"VERSION").write_text(json.dumps(version),encoding="utf-8")
    (root/"manifest/freeze.json").write_text(json.dumps(version),encoding="utf-8")
    resources=[]
    for name in ("tools/maef-runtime/maef-runtime.mjs","packages/maef-cli/dist/cli.js"):
        file=root/"app"/name;file.parent.mkdir(parents=True,exist_ok=True);file.write_bytes(b"fixture")
        resources.append({"path":name,"bytes":7,"sha256":hashlib.sha256(b"fixture").hexdigest()})
    (root/"manifest/resources.json").write_text(json.dumps({"files":resources}),encoding="utf-8")
    monkeypatch.setenv("AP_HOME",str(tmp_path/"private"))
    return root,entry

def transport(release):
    root,entry=release
    return ProcessTransport(cli_path=entry,runtime_root=root.parent/"runtime",workspace=root.parent/"workspace",release_tag="0.1.0-test")

def test_release_identity_and_version_pin(release):
    root,entry=release;identity=inspect_release(entry,"0.1.0-test")
    assert identity.root==str(root.resolve()) and identity.commit=="a"*40
    with pytest.raises(ReleaseError,match="校验失败"):
        inspect_release(entry,"wrong-tag")

@pytest.mark.parametrize("target",["identity","resource","launcher"])
def test_tampered_identity_or_resources_never_dispatch(release,monkeypatch,target):
    root,_=release
    file={"identity":root/"VERSION","resource":root/"app/packages/maef-cli/dist/cli.js","launcher":root/"bin/maef.cmd"}[target]
    file.write_bytes(b"changed")
    monkeypatch.setattr(subprocess,"run",lambda *a,**k:pytest.fail("invalid release dispatched"))
    with pytest.raises(MaefError) as exc:
        transport(release).run(["help"],1)
    assert exc.value.code=="release_identity_invalid"

def test_internal_or_development_js_is_rejected(release,monkeypatch):
    root,_=release
    monkeypatch.setattr(subprocess,"run",lambda *a,**k:pytest.fail("internal CLI dispatched"))
    with pytest.raises(MaefError) as exc:
        ProcessTransport(cli_path=root/"app/packages/maef-cli/dist/cli.js").run(["help"],1)
    assert exc.value.code=="release_entry_invalid"

@pytest.mark.parametrize("argv",[["work-loop","run"],["work-loop","resume"],["work-loop","cancel"],["core","stop"],
    ["work-loop","prepare"],["quota","probe"],["work-loop","report","--out","report.json"],
    ["work-loop","report","--out-dir=other"]])
def test_only_queries_are_admitted_before_any_process(release,monkeypatch,argv):
    monkeypatch.setattr(subprocess,"run",lambda *a,**k:pytest.fail("write/unsupported command dispatched"))
    with pytest.raises(MaefError):
        transport(release).run(argv,1)

@pytest.mark.parametrize("value",['id & echo bad','id%PATH%','id!var!','id"next','id\nnext','id|next','id^next','id>file'])
def test_cmd_expansion_and_injection_are_rejected(release,monkeypatch,value):
    monkeypatch.setattr(subprocess,"run",lambda *a,**k:pytest.fail("cmd injection dispatched"))
    with pytest.raises(MaefError) as exc:
        transport(release).run(["work-loop","status","--run-id",value],1)
    assert exc.value.code=="release_argument_invalid"

def test_non_string_argument_is_controlled(release):
    with pytest.raises(ReleaseError) as exc:
        query_command(inspect_release(release[1]),["work-loop","status",{}])
    assert exc.value.code=="release_argument_invalid"

def test_public_launcher_quoted_and_environment_contains_no_real_credentials(release,monkeypatch):
    observed=[]
    monkeypatch.setenv("MODEL_API_KEY","secret sentinel")
    monkeypatch.setenv("MAEF_OPENCODE_PASSWORD","real backend sentinel")
    def process(argv,**kwargs):
        observed.append((argv,kwargs));return SimpleNamespace(returncode=0,stdout='{"status":"paused"}',stderr="sqlite warning")
    monkeypatch.setattr(subprocess,"run",process)
    result=MaefClient(transport=transport(release)).status(run_id="task with spaces")
    assert len(observed)==1 and result.ok and result.data["status"]=="paused"
    assert "不表示轮次完成" in result.reason
    argv,kwargs=observed[0]
    assert isinstance(argv,str) and " /d /v:off /s /c " in argv
    assert str(release[1]) in argv and '"task with spaces"' in argv and "cli.js" not in argv
    assert kwargs["executable"].lower().endswith("cmd.exe")
    assert kwargs.get("shell",False) is False and kwargs["timeout"]==30
    assert "MODEL_API_KEY" not in kwargs["env"] and kwargs["env"]["MAEF_OPENCODE_PASSWORD"]=="oneagent-offline-query"
    assert kwargs["env"]["USERPROFILE"].endswith("query-profile")

@pytest.mark.parametrize("code,expected",[(0,"ok"),(1,"not_finished"),(2,"invalid"),(3,"refused"),(4,"error"),(6,"error")])
def test_exact_exit_code_preserved_without_business_success_or_retries(release,monkeypatch,code,expected):
    calls=[]
    def process(*args,**kwargs):
        calls.append(args);return SimpleNamespace(returncode=code,stdout='{"observed":true}',stderr="")
    monkeypatch.setattr(subprocess,"run",process)
    result=MaefClient(transport=transport(release)).budget_status(run_id="fixture")
    assert result.exit_code==code and result.outcome==expected and len(calls)==1
    assert "verified" not in result.as_dict() and "verification" not in result.data

def test_timeout_unknown_never_claims_cancel_or_retries(release,monkeypatch):
    calls=[]
    def process(*args,**kwargs):
        calls.append(args);raise subprocess.TimeoutExpired(args[0],kwargs["timeout"])
    monkeypatch.setattr(subprocess,"run",process)
    with pytest.raises(MaefError) as exc:
        MaefClient(transport=transport(release)).report(spec_file="fixture.json")
    assert exc.value.code=="release_timeout_unknown" and len(calls)==1

def test_overlapping_roots_refused_before_dispatch(release,monkeypatch):
    root,_=release;instance=transport(release);instance.runtime_root=root/"data"
    monkeypatch.setattr(subprocess,"run",lambda *a,**k:pytest.fail("overlapping roots dispatched"))
    with pytest.raises(MaefError) as exc:
        instance.run(["help"],1)
    assert exc.value.code=="release_roots_overlap"

def test_real_cmd_launcher_preserves_spaces_without_list2cmdline_escape(release):
    root,_=release;runtime=root/"app/tools/maef-runtime/maef-runtime.mjs"
    code=b"process.stdout.write(JSON.stringify({argv:process.argv.slice(2)}));"
    runtime.write_bytes(code)
    manifest_file=root/"manifest/resources.json";manifest=json.loads(manifest_file.read_text(encoding="utf-8"))
    item=next(item for item in manifest["files"] if item["path"]=="tools/maef-runtime/maef-runtime.mjs")
    item.update(bytes=len(code),sha256=hashlib.sha256(code).hexdigest())
    manifest_file.write_text(json.dumps(manifest),encoding="utf-8")
    result=MaefClient(transport=transport(release)).status(run_id="task with spaces")
    assert result.exit_code==0,result.stderr
    assert result.data["argv"]==["cli","work-loop","status","--run-id","task with spaces","--format","json"]

def test_local_release_refusal_consumes_no_real_attempt(release,tmp_path,monkeypatch):
    from apcore.adapters.maef.ledger import Ledger,DisciplineGuard
    monkeypatch.setattr(subprocess,"run",lambda *a,**k:pytest.fail("unavailable run dispatched"))
    ledger=Ledger(tmp_path/"ledger.json")
    guard=DisciplineGuard(MaefClient(transport=transport(release)),ledger)
    result=guard.run(spec_file="spec.json",approval_file="approval.json",round_key="round")
    assert result.called is False and result.outcome=="invalid"
    assert result.data["problem"]=="release_command_unavailable"
    assert ledger.snapshot()["attempts"]==0

def test_workspace_cannot_contain_release_even_when_runtime_is_elsewhere(release,monkeypatch,tmp_path):
    instance=transport(release);instance.workspace=release[0].parent;instance.runtime_root=tmp_path.parent/"independent-runtime"
    monkeypatch.setattr(subprocess,"run",lambda *a,**k:pytest.fail("release inside workspace dispatched"))
    with pytest.raises(MaefError) as exc:
        instance.run(["help"],1)
    assert exc.value.code=="release_roots_overlap"

def test_trusted_query_configuration_reaches_existing_client(release,monkeypatch):
    from apcore.adapters.maef import client as module
    root,entry=release
    cfg={"cli_path":str(entry),"release_tag":"0.1.0-test","query_runtime_root":str(root.parent/"data"),
        "query_workspace":str(root.parent/"work")}
    monkeypatch.delenv("AP_MAEF_CLI",raising=False)
    monkeypatch.setattr(module,"_maef_settings",lambda:cfg)
    instance=MaefClient().transport
    assert instance.cli_path==str(entry) and instance.release_tag=="0.1.0-test"
    assert instance.runtime_root==cfg["query_runtime_root"] and instance.workspace==cfg["query_workspace"]
