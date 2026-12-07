"""Proven readonly context, produced through the original action gateway."""
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from pydantic import Field,model_validator

from ..records import Record
from ..criteria import CsvSalesSummary
from ..sales_contracts import SalesReport,SalesSummaryOutput
from ..execution.file_chunks import TextChunk
from ..runtime_ctx import execution_workspace
from ..verification.artifacts import capture
from .models import ExecutionConfig,RunProblem,RunStatus
from .store import Conflict


class PlanningSalesSummary(Record):
    criterion_id: str = Field(min_length=1)
    report: SalesReport


class PlanningContextSnapshot(Record):
    reuse_proof_ids: tuple[str,...] = Field(default=(),max_length=2,exclude_if=lambda value:not value)
    editable_paths: tuple[str,...] = Field(default=(),max_length=2,exclude_if=lambda value:not value)
    context_request_ids: tuple[str,...] = Field(default=(),max_length=2,exclude_if=lambda value:not value)
    schema_version: int = Field(default=1,ge=1,le=1,strict=True)
    context_id: str
    continuation_id: str
    task_id: str
    revision_id: str
    workspace: str
    created_at: datetime
    chunks: tuple[TextChunk,...] = Field(default=(),max_length=4,exclude_if=lambda value:not value)
    sales_summaries: tuple[PlanningSalesSummary,...] = Field(default=(),max_length=2,exclude_if=lambda value:not value)
    read_run_ids: tuple[str,...] = Field(min_length=1,max_length=4)
    manifest_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def actual_sources(self):
        if len(set(self.editable_paths))!=len(self.editable_paths) or not set(self.editable_paths)<={c.path for c in self.chunks}:
            raise ValueError("editable preimages require distinct actual text sources")
        limit=4 if self.context_request_ids else 2
        if not 1<=len(self.chunks)+len(self.sales_summaries)<=limit or len(self.read_run_ids)!=len(self.chunks)+len(self.sales_summaries):
            raise ValueError("planning context requires one receipt per bounded source")
        if len(set(self.read_run_ids))!=len(self.read_run_ids):raise ValueError("context reads must be distinct")
        return self


@dataclass(frozen=True)
class ContextSource:
    path: str
    method: CsvSalesSummary | None = None
    editable: bool = False

    @property
    def tool(self):return "summarize_sales_csv" if self.method is not None else "read_file_chunk"


def context_sources(store,item):
    """Only explicit fixed methods supply CSV scope; never infer business policy."""
    sources=[ContextSource(path) for path in item.policy.context_paths]
    sources.extend(ContextSource(path,editable=True) for path in item.policy.editable_context_paths)
    if item.policy.csv_context_criterion_ids:
        revision=store.get_revision(item.revision_id)
        methods={req.criterion.id:req.criterion for req in revision.required_checks if isinstance(req.criterion,CsvSalesSummary)}
        for identity in item.policy.csv_context_criterion_ids:
            method=methods.get(identity)
            if (method is None or method.source_path not in item.policy.read_paths or method.source_path in item.policy.write_paths):
                raise ValueError("CSV context requires a declared readonly source and explicit existing business method")
            sources.append(ContextSource(method.source_path,method))
    return tuple(sources)


def _digest(chunks,summaries=(),editable_paths=()):
    material=[c.model_dump(mode="json") for c in chunks]
    if summaries:material={"chunks":material,"sales_summaries":[s.model_dump(mode="json") for s in summaries]}
    if editable_paths:material={"materials":material,"editable_preimage_paths":list(editable_paths)}
    return hashlib.sha256(json.dumps(material,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode("utf-8")).hexdigest()


def is_context_run(store,run):
    if run.executor_version=="context-read-v1":return True
    with store._connection() as conn:
        return conn.execute("SELECT 1 FROM records WHERE kind='TaskContinuation' AND task_id=? AND "
            "EXISTS(SELECT 1 FROM json_each(json_extract(data,'$.context_run_ids')) WHERE value=?) LIMIT 1",
            (run.task_id,run.run_id)).fetchone() is not None


def read_material(store,item,source,run_id,*,start_char=0):
    from .orchestrator import _receipt,_verify_reusable
    from ..execution.tools import ExecutionBlocked
    run=store.get_run(run_id)
    if ((run.task_id,run.revision_id,run.status)!=(item.task_id,item.revision_id,RunStatus.ENDED) or
            run.executor_version not in {"context-read-v1","single-action-v1"}):raise Conflict("context_read_reconciliation_required")
    actions=store.run_actions(run_id)
    if len(actions)!=1 or actions[0].tool!=source.tool:raise Conflict("planning_context_invalid")
    try:
        effects=actions
        if source.editable:
            from .edit_preimages import owned_write_actions
            effects=(*actions,*owned_write_actions(store,item))
        _verify_reusable(store,effects,Path(item.workspace));output=_receipt(store,actions[0])["output"]
    except ExecutionBlocked as exc:raise Conflict("planning_context_stale") from exc
    actual=capture(Path(item.workspace),source.path)
    if source.method is None:
        chunk=TextChunk.model_validate(output)
        if chunk.path!=source.path or chunk.start_char!=start_char:raise Conflict("planning_context_invalid")
        if not source.editable and (actual.digest,actual.size_bytes)!=(chunk.digest,chunk.total_bytes):raise Conflict("planning_context_stale")
        return chunk
    output=SalesSummaryOutput.model_validate(output);report=SalesReport.model_validate_json(output.report_json)
    if ((report.source_path,report.source_digest,report.source_size_bytes,report.policy)!=(
            source.path,source.method.expected_digest,output.total_bytes,source.method.policy) or output.digest!=report.source_digest):
        raise Conflict("planning_context_invalid")
    if (actual.digest,actual.size_bytes)!=(report.source_digest,report.source_size_bytes):raise Conflict("planning_context_stale")
    return PlanningSalesSummary(criterion_id=source.method.id,report=report)


def context_read_refs(store,item):
    from .context_reuse import proofs
    reused=proofs(store,item);native=iter(item.context_run_ids);refs=[]
    for source in context_sources(store,item):
        if source.path in reused:refs.append(reused[source.path].source_run_id)
        else:
            try:refs.append(next(native))
            except StopIteration:raise Conflict("planning_context_invalid") from None
    if next(native,None) is not None:raise Conflict("planning_context_invalid")
    return tuple(refs)


def _materials(store,item):
    from .context_reuse import proofs,material
    sources=context_sources(store,item);reused=proofs(store,item)
    if len(item.context_run_ids)+len(reused)!=len(sources):raise Conflict("planning_context_invalid")
    if set(reused)!={s.path for s in item.policy.reuse_sources}:raise Conflict("planning_context_invalid")
    native=iter(item.context_run_ids);values=[]
    for source in sources:
        values.append(material(store,item,reused[source.path]) if source.path in reused else read_material(store,item,source,next(native)))
    return tuple(v for v in values if isinstance(v,TextChunk)),tuple(v for v in values if isinstance(v,PlanningSalesSummary))


def load_context(store,item,*,snapshot_id=None):
    identity=snapshot_id or item.context_snapshot_id
    if not identity:raise Conflict("planning_context_not_ready")
    with store._connection() as conn:snapshot=store._get(conn,identity,PlanningContextSnapshot)
    if snapshot.context_request_ids:
        from .planning_context_requests import validate_snapshot
        return validate_snapshot(store,item,snapshot)
    if (snapshot.continuation_id,snapshot.task_id,snapshot.revision_id,snapshot.workspace,snapshot.read_run_ids)!=(
            item.continuation_id,item.task_id,item.revision_id,item.workspace,context_read_refs(store,item)):raise Conflict("planning_context_invalid")
    if snapshot.reuse_proof_ids!=item.context_reuse_ids:raise Conflict("planning_context_invalid")
    chunks,summaries=_materials(store,item)
    if (snapshot.editable_paths!=tuple(item.policy.editable_context_paths) or chunks!=snapshot.chunks or
            summaries!=snapshot.sales_summaries or _digest(chunks,summaries,snapshot.editable_paths)!=snapshot.manifest_digest):
        raise Conflict("planning_context_stale")
    return snapshot


def context_for_job(store,job_id):
    from .ownership import find_owner
    item=find_owner(store,"planning",job_id)
    if item is None or not (item.policy.context_paths or item.policy.csv_context_criterion_ids or item.policy.editable_context_paths):return None
    if item.policy.context_strategy=="on_demand":
        from .planning_jobs import get_job
        job=get_job(store,job_id)
        if job.context_snapshot_id is None:return None
        value=load_context(store,item,snapshot_id=job.context_snapshot_id)
    else:value=load_context(store,item)
    return {"context_id":value.context_id,"manifest_digest":value.manifest_digest,
            "materials":[c.model_dump(mode="json") for c in value.chunks],
            **({"editable_preimage_paths":list(value.editable_paths)} if value.editable_paths else {}),
            **({"sales_summaries":[s.model_dump(mode="json") for s in value.sales_summaries]} if value.sales_summaries else {})}


def advance_context(store,item,*,owner):
    from .continuation import _fence,_update
    from .continuation_models import TaskContinuation
    from .context_reuse import advance_reuse
    if advance_reuse(store,item):return {}
    reused_paths={s.path for s in item.policy.reuse_sources}
    sources=tuple(s for s in context_sources(store,item) if s.path not in reused_paths)
    if item.context_run_ids:
        run=store.get_run(item.context_run_ids[-1])
        if run.status!=RunStatus.ENDED:
            if run.status!=RunStatus.QUEUED:raise Conflict("context_read_reconciliation_required")
            from .. import tools
            from ..execution.tools import execute_action,business_decision_from_action
            source=sources[len(item.context_run_ids)-1]
            expected=capture(Path(item.workspace),source.path)
            if source.method is not None and expected.digest!=source.method.expected_digest:raise Conflict("planning_context_stale")
            args={"path":source.path,"expected_digest":expected.digest}
            if source.method is None:args.update(start_char=0,max_chars=8000)
            else:args["policy"]=source.method.policy.model_dump(mode="json")
            lease=store.claim_run(run.run_id,owner,300)
            with execution_workspace(Path(item.workspace)):
                action=execute_action(store,lease,"context:"+item.continuation_id+":"+str(len(item.context_run_ids)),
                    source.tool,args,tools={source.tool:getattr(tools,source.tool)},preauth_id=item.effective_policy().execution_grant_ref,
                    observe_files=lambda:[capture(Path(item.workspace),source.path).model_dump(mode="json")])
            if action.state!="succeeded":
                decision=business_decision_from_action(store,action) if source.method is not None else None
                problem=RunProblem(code=decision.code if decision else "context_read_reconciliation_required",
                    business_decision=decision,decision_action_id=action.action_id if decision else None)
                store.block_run(lease,RunStatus.WAITING_DECISION if decision else RunStatus.RECOVERING,problem)
                return {"disposition":"needs_decision","reason_code":problem.code}
            store.finish_run(lease,RunStatus.ENDED)
            return {"reason_code":"context_read_recorded"}
    if len(item.context_run_ids)<len(sources):
        with store._connection(write=True) as conn:
            current=store._get(conn,item.continuation_id,TaskContinuation);_fence(store,current,item)
            source=sources[len(item.context_run_ids)]
            run=store._create_run(conn,item.task_id,item.revision_id,"context-read-v1",
                client_request_id="context:"+item.continuation_id+":"+str(len(item.context_run_ids)),continuation_id=item.continuation_id)
            store._configure_run(conn,run.run_id,ExecutionConfig(model_key="none",preauth_id=item.effective_policy().execution_grant_ref,
                workspace=item.workspace,dry=item.policy.dry,tool_names=(source.tool,)))
            _update(store,conn,current,context_run_ids=(*item.context_run_ids,run.run_id),reason_code="context_read_configured")
        return {}
    chunks,summaries=_materials(store,item)
    snapshot=PlanningContextSnapshot(context_id=uuid4().hex,continuation_id=item.continuation_id,task_id=item.task_id,
        revision_id=item.revision_id,workspace=item.workspace,created_at=store._now(),chunks=chunks,sales_summaries=summaries,
        read_run_ids=context_read_refs(store,item),reuse_proof_ids=item.context_reuse_ids,editable_paths=item.policy.editable_context_paths,
        manifest_digest=_digest(chunks,summaries,item.policy.editable_context_paths))
    with store._connection(write=True) as conn:
        current=store._get(conn,item.continuation_id,TaskContinuation);_fence(store,current,item)
        conn.execute("INSERT INTO records VALUES (?,?,?,?)",(snapshot.context_id,"PlanningContextSnapshot",item.task_id,snapshot.model_dump_json()))
        _update(store,conn,current,context_snapshot_id=snapshot.context_id,reason_code="context_recorded")
    return {}
