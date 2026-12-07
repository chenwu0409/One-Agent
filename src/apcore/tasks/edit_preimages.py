"""Prove editable source history and derive internal conditional writes from original facts."""
from pathlib import Path
from .models import Action
from .planning import LiteralInput
from .store import Conflict


def owned_write_actions(store,parent):
    from .ownership import owned_work
    with store._connection() as conn:
        runs,_=owned_work(conn,parent)
        actions=tuple(Action.model_validate_json(row[0]) for row in conn.execute(
            "SELECT data FROM actions WHERE task_id=? AND revision_id=? ORDER BY rowid",(parent.task_id,parent.revision_id)))
    # Current intent/dispatched work has no completed effect yet. Original Run/lease
    # recovery gates own that window; unknown/failed terminal effects must fail proof.
    return tuple(a for a in actions if a.run_id in runs and a.tool=="write_file" and a.state not in {"intent","dispatched"})


def _complete_chunk(snapshot,path):
    chunks=[chunk for chunk in snapshot.chunks if chunk.path==path]
    end=0;digest=None
    for chunk in chunks:
        if chunk.start_char!=end or (digest is not None and chunk.digest!=digest):
            raise Conflict("editable_context_incomplete")
        end=chunk.next_char;digest=chunk.digest
    if not chunks or not chunks[-1].eof:raise Conflict("editable_context_incomplete")
    return digest


def validate_proposal(store,job_id,proposal):
    if job_id is None:return
    from .ownership import find_owner
    from .planning_context import load_context
    parent=find_owner(store,"planning",job_id)
    if parent is None or not parent.policy.editable_context_paths:return
    for step in proposal.steps:
        if step.capability!="write_file":continue
        path=step.inputs.get("path")
        if not isinstance(path,LiteralInput) or path.value not in parent.policy.editable_context_paths:continue
        if not isinstance(step.inputs.get("content"),LiteralInput):raise Conflict("editable_content_requires_literal")
        if not parent.context_snapshot_id:raise Conflict("editable_context_incomplete")
        snapshot=load_context(store,parent)
        _complete_chunk(snapshot,path.value)


def condition_for_action(store,lease,tool,args):
    if tool!="write_file":return None
    from .ownership import find_owner
    from .planning_context import load_context
    from .orchestrator import _receipt
    parent=find_owner(store,"run",lease.run_id)
    if parent is None or args.get("path") not in parent.policy.editable_context_paths:return None
    snapshot=load_context(store,parent)
    path=args["path"];digest=_complete_chunk(snapshot,path)
    for action in owned_write_actions(store,parent):
        # load_context already proves these actual receipts and settlements.
        for file in _receipt(store,action)["files"]:
            if file["path"]==path:digest=file["digest"]
    return str((Path(parent.workspace)/path).resolve()),digest
