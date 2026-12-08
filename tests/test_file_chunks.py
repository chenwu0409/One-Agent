import hashlib
import json
from pathlib import Path
from datetime import datetime,timedelta,timezone
import pytest
from langchain_core.messages import AIMessage,ToolMessage
from apcore import tools,preauth
from apcore.capabilities import default_registry
from apcore.execution.file_access import FileAccessDenied
from apcore.execution.file_chunks import ReadFileChunkRequest,TextChunk,MAX_TEXT_BYTES
from apcore.execution.tools import execute_action,FileAccessBlocked
from apcore.execution.langchain_agent import run_langchain
from apcore.execution.legacy import run_legacy
from apcore.runtime_ctx import execution_workspace
from apcore.fake import ScriptedChatModel
from apcore.tasks.models import RevisionSpec,ExecutionConfig,RunStatus
from apcore.tasks.store import TaskStore


@pytest.fixture
def document(tmp_path,monkeypatch):
    monkeypatch.setenv("AP_HOME",str(tmp_path/"private"))
    root=tmp_path/"project";root.mkdir()
    text="首段🙂"*3500+"中段硬约束：禁止向客户发送。"+"尾段"*5000
    root.joinpath("notes.txt").write_bytes(text.encode("utf-8"))
    monkeypatch.setattr(tools,"_root",lambda:root)
    return root,text


def approval(*scopes):
    return preauth.register(scope=list(scopes),max_calls=20,source="isolated file ranges",
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())


def test_unicode_ranges_roundtrip_actual_bytes_and_do_not_spill_private_copy(document):
    root,text=document
    parts=[];offset=0;digest=None
    while True:
        args={"path":"notes.txt","start_char":offset,"max_chars":1999,"expected_digest":digest}
        chunk=TextChunk.model_validate(tools.read_file_chunk.invoke(args))
        assert chunk.start_char==offset and chunk.total_bytes==len(text.encode("utf-8"))
        assert chunk.digest==hashlib.sha256(text.encode("utf-8")).hexdigest()
        parts.append(chunk.content);offset=chunk.next_char;digest=chunk.digest
        if chunk.eof:
            break
    assert "".join(parts)==text and chunk.eof and chunk.start_char>0
    assert not root.parent.joinpath("private","archive").exists()


def test_changed_file_cannot_mix_old_and_new_ranges(document):
    root,_=document
    first=tools.read_file_chunk.invoke({"path":"notes.txt","max_chars":20})
    root.joinpath("notes.txt").write_text("new version"*20,encoding="utf-8")
    with pytest.raises(ValueError,match="version changed"):
        tools.read_file_chunk.invoke({"path":"notes.txt","start_char":20,"expected_digest":first["digest"]})


@pytest.mark.parametrize("changes",[{"max_chars":0},{"max_chars":8001},{"max_chars":"3"},{"start_char":True},
    {"start_char":-1},{"start_char":1},{"expected_digest":"invented"},{"allow_private":True}])
def test_invalid_or_unbound_range_rejected(document,changes):
    with pytest.raises(ValueError):
        tools.read_file_chunk.invoke({"path":"notes.txt",**changes})


def test_empty_end_directory_binary_and_large_file_are_distinct(document):
    root,_=document
    root.joinpath("empty.txt").write_bytes(b"")
    empty=tools.read_file_chunk.invoke({"path":"empty.txt"})
    assert empty["content"]=="" and empty["eof"] and empty["total_bytes"]==0
    with pytest.raises(ValueError):
        tools.read_file_chunk.invoke({"path":"empty.txt","start_char":1,"expected_digest":empty["digest"]})
    root.joinpath("binary").write_bytes(b"\xff")
    root.joinpath("large").write_bytes(b"x"*(MAX_TEXT_BYTES+1))
    for path in ("binary","large",".","missing"):
        with pytest.raises(ValueError):
            tools.read_file_chunk.invoke({"path":path})


def test_private_paths_denied_before_quota_or_dispatch(document,monkeypatch):
    root,_=document
    private=root.parent/"private";private.mkdir(exist_ok=True)
    secret=private/"control.txt";secret.write_text("private sentinel",encoding="utf-8")
    store=TaskStore();task=store.create_task("read",RevisionSpec(request_text="read",objective="read",criteria=("read",)))
    run=store.create_run(task.task_id,task.current_revision_id,"test")
    lease=store.claim_run(run.run_id,"test",60)
    monkeypatch.setattr(tools,"_root",lambda:root.parent)
    monkeypatch.setattr(preauth,"reserve",lambda *a,**k:pytest.fail("protected path reserved quota"))
    with execution_workspace(root.parent),pytest.raises(FileAccessBlocked):
        execute_action(store,lease,"read","read_file_chunk",{"path":str(secret)},tools={"read_file_chunk":tools.read_file_chunk},preauth_id="unused")
    assert store.run_actions(run.run_id)[0].state=="intent" and secret.read_text(encoding="utf-8")=="private sentinel"


@pytest.mark.parametrize("version,runner",[("langchain-v1",run_langchain),("legacy-v1",run_legacy)])
def test_actual_model_receives_middle_constraint_through_controlled_range_tool(document,version,runner):
    root,text=document
    class Recording(ScriptedChatModel):
        middle_inputs:list[str]=[]
        def _generate(self,messages,**kwargs):
            if any(isinstance(m,ToolMessage) and m.tool_call_id=="middle" for m in messages):
                self.middle_inputs.append("\n".join(str(m.content) for m in messages))
            return super()._generate(messages,**kwargs)
    digest=hashlib.sha256(text.encode("utf-8")).hexdigest()
    model=Recording(script=[AIMessage(content="read first range",tool_calls=[{"name":"read_file_chunk","id":"head",
        "args":{"path":"notes.txt","max_chars":8000}}]),
        AIMessage(content="read next range",tool_calls=[{"name":"read_file_chunk","id":"middle",
        "args":{"path":"notes.txt","start_char":8000,"max_chars":8000,"expected_digest":digest}}]),AIMessage(content="read actual text")])
    store=TaskStore();task=store.create_task("read",RevisionSpec(request_text="Read middle constraints",objective="understand source",criteria=("find constraint",)))
    run=store.create_run(task.task_id,task.current_revision_id,version)
    grant=approval("model.m27","tool.read_file_chunk.*")
    result=runner(store,run.run_id,owner="test",lease_seconds=60,workspace=root,preauth_id=grant.id,model_key="m27",model_factory=lambda *_:model)
    assert result.status==RunStatus.ENDED and model.middle_inputs
    assert "中段硬约束：禁止向客户发送。" in model.middle_inputs[0]
    assert len(store.run_actions(run.run_id))==2 and all(a.state=="succeeded" for a in store.run_actions(run.run_id))
    chunks=[]
    for action in store.run_actions(run.run_id):
        receipt=json.loads(Path(action.receipt_ref).read_text(encoding="utf-8"))
        chunk=TextChunk.model_validate(receipt["output"])
        assert chunk.digest==digest
        chunks.append(chunk)
    chunks.sort(key=lambda chunk:chunk.start_char)
    assert "中段硬约束：禁止向客户发送。" not in chunks[0].content
    assert "中段硬约束：禁止向客户发送。" in chunks[1].content


@pytest.mark.parametrize("version,runner",[("langchain-v1",run_langchain),("legacy-v1",run_legacy)])
def test_saved_executor_tool_set_does_not_expand_when_new_capability_is_added(document,version,runner):
    root,_=document
    class Bound(ScriptedChatModel):
        observed_tools:list[str]=[]
        def bind_tools(self,tools,**kwargs):
            self.observed_tools.extend(tool.name for tool in tools)
            return self
    model=Bound(script=[AIMessage(content="no work")])
    store=TaskStore();task=store.create_task("old",RevisionSpec(request_text="old",objective="old",criteria=("old",)))
    run=store.create_run(task.task_id,task.current_revision_id,version)
    grant=approval("model.m27")
    cfg=ExecutionConfig(model_key="m27",preauth_id=grant.id,workspace=str(root.resolve()),dry=False,tool_names=("read_file","write_file"))
    store.configure_run(run.run_id,cfg)
    result=runner(store,run.run_id,owner="test",lease_seconds=60,workspace=root,preauth_id=grant.id,model_key="m27",model_factory=lambda *_:model)
    assert result.execution_config==cfg and model.observed_tools and "read_file_chunk" not in model.observed_tools


def test_capability_schema_is_generated_from_the_actual_chunk_types(document):
    capability=default_registry().get("read_file_chunk","v1")
    assert capability.input_model is ReadFileChunkRequest and capability.output_type is TextChunk
    assert capability.view().output_schema==TextChunk.model_json_schema()


def test_public_plan_consumes_typed_range_offsets_digest_and_text_before_original_check(document):
    from apcore import projects
    from apcore.sdk.client import LocalClient
    from apcore.tasks.api_models import CreateTaskRequest,CreatePlanRequest,CreateRunRequest,ExecuteRunRequest
    from apcore.tasks.planning import PlanProposal,StepSpec,LiteralInput,StepOutputInput,StepSelection
    from apcore.criteria import ArtifactRequirement,TextContains
    from apcore.verification.automatic import verify_predefined_delivery
    root,_=document
    project=projects.create_project(name="source ranges",root=str(root))
    client=LocalClient()
    task=client.create_task(CreateTaskRequest(client_request_id="task",title="extract source",project_id=project.id,
        spec=RevisionSpec(request_text="Extract the middle evidence",objective="preserve actual constraints",
            criteria=("middle constraint is preserved",),required_checks=(ArtifactRequirement(path="extracted.txt",
                criterion=TextContains(id="criterion-1",text="中段硬约束：禁止向客户发送。")),))))
    plan=client.create_task_plan(task.task_id,CreatePlanRequest(client_request_id="plan",expected_revision_id=task.current_revision_id,
        proposal=PlanProposal(rationale="bounded versioned ranges",steps=(
            StepSpec(id="head",objective="read first",capability="read_file_chunk",acceptance_ids=("criterion-1",),
                inputs={"path":LiteralInput(value="notes.txt"),"max_chars":LiteralInput(value=8000)},selection=StepSelection(chosen_because="只需要材料的一段，分片读取最省")),
            StepSpec(id="middle",objective="read middle",capability="read_file_chunk",depends_on=("head",),acceptance_ids=("criterion-1",),
                inputs={"path":LiteralInput(value="notes.txt"),"max_chars":LiteralInput(value=8000),
                    "start_char":StepOutputInput(step_id="head",pointer=("next_char",)),
                    "expected_digest":StepOutputInput(step_id="head",pointer=("digest",))},selection=StepSelection(chosen_because="只需要材料的一段，分片读取最省")),
            StepSpec(id="extract",objective="preserve original text",capability="write_file",depends_on=("middle",),acceptance_ids=("criterion-1",),
                inputs={"path":LiteralInput(value="extracted.txt"),"content":StepOutputInput(step_id="middle",pointer=("content",))},selection=StepSelection(chosen_because="产出就是这份文件，写文件最直接")),))))
    run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id="run",revision_id=task.current_revision_id,plan_id=plan.plan_id))
    auth=approval("tool.read_file_chunk.*","tool.write_file.*")
    assert client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=auth.id)).status==RunStatus.ENDED
    store=TaskStore()
    assert "中段硬约束：禁止向客户发送。" in root.joinpath("extracted.txt").read_text(encoding="utf-8")
    assert preauth.get(auth.id).calls_used==3 and len(store.run_actions(run.run_id))==3
    assert verify_predefined_delivery(store,run.run_id).verdict=="passed"


def test_read_and_observation_version_mismatch_is_not_a_successful_reusable_step(document):
    from apcore.verification.artifacts import capture
    root,_=document
    store=TaskStore();task=store.create_task("read",RevisionSpec(request_text="read",objective="read",criteria=("read",)))
    run=store.create_run(task.task_id,task.current_revision_id,"test")
    lease=store.claim_run(run.run_id,"test",60)
    auth=approval("tool.read_file_chunk.*")
    def changed_observation():
        root.joinpath("notes.txt").write_text("different observed version",encoding="utf-8")
        return [capture(root,"notes.txt").model_dump(mode="json")]
    action=execute_action(store,lease,"range","read_file_chunk",{"path":"notes.txt"},
        tools={"read_file_chunk":tools.read_file_chunk},preauth_id=auth.id,observe_files=changed_observation)
    assert action.state=="unknown"
    receipt=json.loads(Path(action.receipt_ref).read_text(encoding="utf-8"))
    assert "output" not in receipt and root.joinpath("notes.txt").read_text(encoding="utf-8")=="different observed version"


def test_old_read_file_grant_does_not_authorize_the_new_range_tool(document):
    root,_=document
    store=TaskStore();task=store.create_task("read",RevisionSpec(request_text="read",objective="read",criteria=("read",)))
    run=store.create_run(task.task_id,task.current_revision_id,"test")
    lease=store.claim_run(run.run_id,"test",60)
    auth=approval("tool.read_file.*")
    with pytest.raises(preauth.PreAuthError):
        execute_action(store,lease,"new-read","read_file_chunk",{"path":"notes.txt"},
            tools={"read_file_chunk":tools.read_file_chunk},preauth_id=auth.id)
    action=store.run_actions(run.run_id)[0]
    assert action.state=="intent" and action.reservation_ref is None and preauth.get(auth.id).calls_used==0
