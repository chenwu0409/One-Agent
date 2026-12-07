"""Only immutable native readonly facts may seed a new revision's planning."""
from pathlib import Path
import pytest
from pydantic import ValidationError
from apcore.tasks.models import RevisionSpec
from apcore.tasks.store import TaskStore,Conflict
from apcore.tasks.continuation import get_continuation,create_continuation,enable_continuation
from apcore.tasks.continuation_models import CreateContinuationRequest
from apcore.tasks.planning_context import load_context
from apcore.tasks.context_reuse import ReadonlyContextReuse
from test_task_continuation import setup,command,advance
from test_planning_context import context_setup


def revised(setup,monkeypatch,*,tamper=None,complete_old=False):
    store,local,task,old,approval,root,model=context_setup(setup,monkeypatch)
    for n in range(3):old=advance(store,old,model,"old-"+str(n))
    assert old.context_snapshot_id and model.cursor==0
    if complete_old:
        for n in range(10):
            old=advance(store,old,model,"old-finish-"+str(n))
            if old.disposition!="active":break
        assert old.disposition=="closed" and old.delivery_id
    prior=store.get_revision(task.current_revision_id)
    from apcore.criteria import ArtifactRequirement,TextContains
    spec=RevisionSpec(**{k:getattr(prior,k) for k in RevisionSpec.model_fields}).model_copy(update={"request_text":"New report using the same current notes, add revised-scope","objective":"Revised report",
        "required_checks":(ArtifactRequirement(path="report.txt",criterion=TextContains(id="criterion-1",text="revised-scope")),)})
    from test_planning_context import ObservingModel
    from langchain_core.messages import AIMessage
    import json
    class RevisedModel(ObservingModel):
        def invoke(self,messages,**kwargs):
            response=super().invoke(messages,**kwargs);proposal=json.loads(response.content)
            first=proposal["steps"][0];first["inputs"]["content"]["value"]+=" revised-scope"
            branch=json.loads(json.dumps(first));branch.update(id="unchosen",depends_on=[first["id"]],condition={"fact":first["id"]+".succeeded","equals":False})
            branch["inputs"]["content"]["value"]="WRONG BRANCH"
            tail=json.loads(json.dumps(branch));tail.update(id="unchosen-tail",depends_on=["unchosen"],condition=None)
            proposal["steps"].extend([branch,tail])
            return AIMessage(content=json.dumps(proposal),response_metadata={"apcore_offline":True})
    model=RevisedModel(setup[7]);monkeypatch.setattr("apcore.models.build_chat_model",lambda _:model)
    new=store.revise(task.task_id,task.current_revision_id,spec,client_request_id="change")
    values=old.policy.model_dump();values["reuse_sources"]=[{"path":"notes.txt","source_continuation_id":old.continuation_id,"source_run_id":old.context_run_ids[0]}]
    if tamper:tamper(values,store,old,root)
    parent=create_continuation(store,task.task_id,CreateContinuationRequest(client_request_id="new-config",expected_revision_id=new.revision_id,policy=values),actor="local")
    parent=enable_continuation(store,parent.continuation_id,command(parent,"new-enable"))
    return store,local,task,old,parent,approval,root,model


def test_worker_reuses_original_read_fact_but_generates_new_plan_and_independent_delivery(setup,monkeypatch):
    from apcore.tasks.worker import run_supervision_cycle
    from apcore.tasks.change_impact import list_impacts
    store,local,task,old,parent,approval,root,model=revised(setup,monkeypatch,complete_old=True)
    previous_delivery=local.get_task_delivery(old.delivery_id)
    for n in range(12):
        result=run_supervision_cycle(TaskStore(),owner="new-process-worker",limit=3)
        assert not result.errors
        parent=get_continuation(store,parent.continuation_id)
        if parent.disposition!="active":break
    assert parent.disposition=="closed",parent
    assert parent.context_run_ids==() and len(parent.context_reuse_ids)==1
    assert model.cursor==1 and model.seen[0]["revision"]["objective"]=="Revised report"
    assert (root/"report.txt").read_text(encoding="utf-8").startswith("verified-content:")
    delivery=local.get_task_delivery(parent.delivery_id)
    assert delivery.revision_id==parent.revision_id and delivery.revision_id!=old.revision_id
    assert store.get_run(parent.run_id).plan_id!=store.get_run(old.run_id).plan_id
    assert local.get_task_delivery(old.delivery_id)==previous_delivery
    assert "revised-scope" in (root/"report.txt").read_text(encoding="utf-8")
    assert len(store.run_actions(parent.run_id))==1  # Both unchosen steps never dispatched.
    assert all(c.verdict=="passed" for c in delivery.checks)
    assert local.get_delivery_acceptance(delivery.delivery_id) is None
    snapshot=load_context(TaskStore(),parent)
    assert snapshot.read_run_ids==old.context_run_ids and snapshot.reuse_proof_ids==parent.context_reuse_ids
    with store._connection() as conn:
        proof=store._get(conn,parent.context_reuse_ids[0],ReadonlyContextReuse)
        reads=conn.execute("SELECT data FROM actions WHERE task_id=? AND json_extract(data,'$.tool')='read_file_chunk'",(task.task_id,)).fetchall()
    assert len(reads)==1 and proof.source_action_id==store.run_actions(old.context_run_ids[0])[0].action_id
    assert proof.source_input_manifest==load_context(store,old).manifest_digest
    assert list_impacts(store,task.task_id)[0].impact.to_revision_id==parent.revision_id


@pytest.mark.parametrize("kind",["file_changed","receipt_changed","wrong_run","cross_parent","authorization"])
def test_unproven_source_never_calls_model_or_writes_output(setup,monkeypatch,kind):
    def tamper(values,store,old,root):
        if kind=="file_changed":(root/"notes.txt").write_text("changed",encoding="utf-8")
        if kind=="receipt_changed":Path(store.run_actions(old.context_run_ids[0])[0].receipt_ref).write_text("{}",encoding="utf-8")
        if kind=="wrong_run":values["reuse_sources"][0]["source_run_id"]="missing"
        if kind=="cross_parent":values["reuse_sources"][0]["source_continuation_id"]="missing"
        if kind=="authorization":values["execution_grant_ref"]=setup[4].id  # Only write, no current read permission.
    store,local,task,old,parent,approval,root,model=revised(setup,monkeypatch,tamper=tamper)
    parent=advance(store,parent,model,"try-reuse")
    assert parent.disposition=="needs_decision" and model.cursor==0
    assert not (root/"report.txt").exists() and not parent.context_reuse_ids
    assert len(store.run_actions(old.context_run_ids[0]))==1


def test_source_changes_after_proof_before_planning_are_rejected(setup,monkeypatch):
    store,local,task,old,parent,approval,root,model=revised(setup,monkeypatch)
    parent=advance(store,parent,model,"reuse")
    parent=advance(store,parent,model,"freeze")
    assert parent.context_snapshot_id and parent.context_reuse_ids
    (root/"notes.txt").write_text("changed again",encoding="utf-8")
    parent=advance(store,parent,model,"stale")
    assert parent.disposition=="needs_decision" and model.cursor==0 and not (root/"report.txt").exists()


def test_reuse_requires_explicit_bounded_readonly_selection(setup,monkeypatch):
    from apcore.tasks.continuation_models import ContinuationPolicy
    base=setup[3].policy.model_dump()
    source={"path":"notes.txt","source_continuation_id":"old","source_run_id":"run"}
    for extra in ({"reuse_sources":[source]}, {"reuse_sources":[source,source],"read_paths":["notes.txt"],"context_paths":["notes.txt"],"allowed_capabilities":["read_file_chunk@v1","write_file@v1"]}):
        with pytest.raises(ValidationError):ContinuationPolicy.model_validate({**base,**extra})
    assert "reuse_sources" not in setup[3].policy.model_dump(mode="json")


def test_proof_and_parent_reference_roll_back_together(setup,monkeypatch):
    from apcore.tasks import continuation
    store,local,task,old,parent,approval,root,model=revised(setup,monkeypatch)
    original=continuation._update
    def fail(store,conn,item,**changes):
        if "context_reuse_ids" in changes:raise RuntimeError("simulated atomic publish failure")
        return original(store,conn,item,**changes)
    monkeypatch.setattr(continuation,"_update",fail)
    with pytest.raises(RuntimeError):advance(store,parent,model,"fail")
    with store._connection() as conn:assert conn.execute("SELECT count(*) FROM records WHERE kind='ReadonlyContextReuse'").fetchone()[0]==0
    assert get_continuation(store,parent.continuation_id).context_reuse_ids==() and model.cursor==0


def test_reuse_proof_is_readable_in_a_new_process_and_revoked_current_grant_blocks_planning(setup,monkeypatch):
    import os,subprocess,sys
    from apcore import preauth
    store,local,task,old,parent,approval,root,model=revised(setup,monkeypatch)
    parent=advance(store,parent,model,"reuse")
    parent=advance(store,parent,model,"freeze")
    script="""import socket,sys
socket.socket.connect=lambda *a,**k: (_ for _ in ()).throw(RuntimeError('offline child'))
socket.socket.connect_ex=socket.socket.connect
from apcore.tasks.store import TaskStore
from apcore.tasks.continuation import get_continuation
from apcore.tasks.planning_context import load_context
store=TaskStore();item=get_continuation(store,sys.argv[1]);value=load_context(store,item)
assert len(value.reuse_proof_ids)==1 and not item.context_run_ids
print(value.manifest_digest)
"""
    result=subprocess.run([sys.executable,"-c",script,parent.continuation_id],capture_output=True,text=True,env={**os.environ,"PYTHONUTF8":"1"},timeout=30)
    assert result.returncode==0,result.stderr
    assert result.stdout.strip()==load_context(store,parent).manifest_digest
    preauth.revoke(approval.id)
    parent=advance(store,parent,model,"revoked")
    assert parent.disposition=="needs_decision" and model.cursor==0 and not (root/"report.txt").exists()
