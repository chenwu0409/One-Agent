"""Explicit reuse of original native readonly facts, without a fabricated Action."""
from datetime import datetime
import hashlib,json
from pathlib import Path
from typing import Literal
from uuid import uuid4
from pydantic import Field,field_validator
from ..records import Record
from .. import preauth,sandbox
from ..runtime_ctx import execution_workspace
from .store import Conflict


class ContextReuseSelection(Record):
    path: str = Field(min_length=1)
    source_continuation_id: str = Field(min_length=1)
    source_run_id: str = Field(min_length=1)

    @field_validator("path")
    @classmethod
    def explicit_path(cls,value):
        from .continuation_models import relative_path
        return relative_path(value)


class ReadonlyContextReuse(ContextReuseSelection):
    reuse_id: str
    task_id: str
    revision_id: str
    continuation_id: str
    source_revision_id: str
    source_action_id: str
    source_input_manifest: str = Field(pattern=r"^[0-9a-f]{64}$")
    args_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    capability: Literal["read_file_chunk@v1"] = "read_file_chunk@v1"
    receipt_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    output_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    authorization_grant_ref: str
    created_at: datetime


def _digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode("utf-8")).hexdigest()


def _source(store,item,selection):
    from .continuation import get_continuation
    from .planning_context import context_sources,read_material,load_context
    from .models import RunStatus
    old=get_continuation(store,selection.source_continuation_id)
    if ((old.task_id,old.project_id,old.workspace)!=(item.task_id,item.project_id,item.workspace) or
            store.get_revision(old.revision_id).sequence>=store.get_revision(item.revision_id).sequence or
            old.policy.reuse_sources or selection.source_run_id not in old.context_run_ids):
        raise Conflict("context_reuse_unavailable")
    sources=context_sources(store,old)
    index=old.context_run_ids.index(selection.source_run_id)
    if index>=len(sources):raise Conflict("context_reuse_unavailable")
    source=sources[index];run=store.get_run(selection.source_run_id)
    if source.path!=selection.path or source.editable or source.method is not None or run.executor_version!="context-read-v1" or run.status!=RunStatus.ENDED:
        raise Conflict("context_reuse_unavailable")
    snapshot=load_context(store,old)
    if selection.source_run_id not in snapshot.read_run_ids:raise Conflict("context_reuse_unavailable")
    chunk=read_material(store,old,source,selection.source_run_id)
    actions=store.run_actions(selection.source_run_id)
    if len(actions)!=1:raise Conflict("context_reuse_unavailable")
    action=actions[0]
    args={"path":selection.path,"expected_digest":chunk.digest,"start_char":0,"max_chars":8000}
    if action.args_digest!=_digest(args):raise Conflict("context_reuse_unavailable")
    policy=item.effective_policy()
    if (selection.path not in policy.context_paths or selection.path not in policy.read_paths or
            "read_file_chunk@v1" not in policy.allowed_capabilities):raise Conflict("context_reuse_unavailable")
    with execution_workspace(Path(item.workspace)):
        if sandbox.classify("read_file_chunk",args).action==sandbox.DENY:raise Conflict("context_reuse_unavailable")
    scope=".".join(("tool","read_file_chunk",item.task_id,item.revision_id,action.args_digest))
    if not preauth.check(scope,preauth_id=policy.execution_grant_ref,calls=1).allowed:
        raise Conflict("context_reuse_unavailable")
    return old,snapshot,action,chunk


def material(store,item,proof):
    selections=[s for s in item.policy.reuse_sources if s.path==proof.path]
    if (len(selections)!=1 or proof.reuse_id not in item.context_reuse_ids or
            (proof.task_id,proof.revision_id,proof.continuation_id)!=(item.task_id,item.revision_id,item.continuation_id)):
        raise Conflict("context_reuse_unavailable")
    selected=selections[0]
    if (proof.source_continuation_id,proof.source_run_id)!=(selected.source_continuation_id,selected.source_run_id):
        raise Conflict("context_reuse_unavailable")
    old,snapshot,action,chunk=_source(store,item,selected)
    if (proof.source_revision_id,proof.source_action_id,proof.source_input_manifest,proof.args_digest,proof.receipt_digest,proof.output_digest)!=(
            old.revision_id,action.action_id,snapshot.manifest_digest,action.args_digest,action.receipt_digest,_digest(chunk.model_dump(mode="json"))):
        raise Conflict("context_reuse_unavailable")
    return chunk


def proofs(store,item):
    with store._connection() as conn:values=tuple(store._get(conn,i,ReadonlyContextReuse) for i in item.context_reuse_ids)
    if len({p.path for p in values})!=len(values):raise Conflict("context_reuse_unavailable")
    return {p.path:p for p in values}


def advance_reuse(store,item):
    from .continuation import _fence,_update
    from .continuation_models import TaskContinuation
    existing=proofs(store,item)
    for selection in item.policy.reuse_sources:
        if selection.path in existing:
            material(store,item,existing[selection.path]);continue
        old,snapshot,action,chunk=_source(store,item,selection)
        proof=ReadonlyContextReuse(**selection.model_dump(),reuse_id=uuid4().hex,task_id=item.task_id,
            revision_id=item.revision_id,continuation_id=item.continuation_id,source_revision_id=old.revision_id,
            source_action_id=action.action_id,source_input_manifest=snapshot.manifest_digest,args_digest=action.args_digest,
            receipt_digest=action.receipt_digest,output_digest=_digest(chunk.model_dump(mode="json")),
            authorization_grant_ref=item.effective_policy().execution_grant_ref,created_at=store._now())
        with store._connection(write=True) as conn:
            current=store._get(conn,item.continuation_id,TaskContinuation);_fence(store,current,item)
            if current.context_reuse_ids!=item.context_reuse_ids:raise Conflict("context reuse changed")
            conn.execute("INSERT INTO records VALUES (?,?,?,?)",(proof.reuse_id,"ReadonlyContextReuse",item.task_id,proof.model_dump_json()))
            _update(store,conn,current,context_reuse_ids=(*current.context_reuse_ids,proof.reuse_id),reason_code="context_reuse_recorded")
        return True
    return False
