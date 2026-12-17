"""Bounded pre-confirmation text evidence; original Intake/model/authorization are reused."""
from datetime import datetime,timedelta
import hashlib,json
from pathlib import Path
from typing import Literal
from uuid import uuid4
from pydantic import Field,field_validator,model_validator
from ..records import Record
from ..execution.file_chunks import TextChunk
from .continuation_models import relative_path
from .store import Conflict,NotFound


class IntakeLookupPolicy(Record):
    paths: tuple[str,...] = Field(min_length=1,max_length=2)
    preauth_id: str = Field(min_length=1)
    max_rounds: int = Field(default=2,ge=1,le=2,strict=True)
    max_model_calls: int = Field(default=6,ge=1,le=6,strict=True)

    @field_validator("paths")
    @classmethod
    def text_paths(cls,values):
        paths=tuple(relative_path(v) for v in values)
        if len(set(paths))!=len(paths) or any(Path(p).suffix.casefold()==".csv" for p in paths):
            raise ValueError("lookup needs distinct explicit text sources; CSV requires a business method")
        return paths


class LookupResumeDecision(Record):
    model_grant_ref: str | None = Field(default=None,exclude_if=lambda value:value is None)
    rebound_attempt_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    decision_id: str
    actor: str
    decision_ref: str
    read_grant_ref: str
    created_at: datetime


class ResumeIntakeLookupRequest(Record):
    model_grant_ref: str | None = Field(default=None,min_length=1,exclude_if=lambda value:value is None)
    client_request_id: str = Field(min_length=1,max_length=200)
    expected_version: int = Field(ge=1,strict=True)
    decision_ref: str = Field(min_length=1,pattern=r".*\S.*")
    read_grant_ref: str | None = Field(default=None,min_length=1)


class IntakeLookupState(Record):
    lookup_id: str
    session_id: str
    reserved_task_id: str
    project_id: str
    workspace: str
    policy: IntakeLookupPolicy
    version: int = Field(ge=1,strict=True)
    status: Literal["configured","active","needs_decision","stopped","closed"]
    reason_code: str
    current_attempt_id: str | None = None
    round_ids: tuple[str,...] = Field(default=(),max_length=2)
    resume_decisions: tuple[LookupResumeDecision,...] = Field(default=(),max_length=20)
    created_at: datetime
    updated_at: datetime

    def read_grant(self):
        return self.resume_decisions[-1].read_grant_ref if self.resume_decisions else self.policy.preauth_id


class LookupRound(Record):
    round_id: str
    lookup_id: str
    session_id: str
    reserved_task_id: str
    source_attempt_id: str
    source_draft_id: str
    source_session_version: int = Field(ge=1,strict=True)
    sequence: int = Field(ge=1,le=2,strict=True)
    read_ids: tuple[str,...] = Field(min_length=1,max_length=2)
    next_attempt_id: str | None = None
    created_at: datetime


class LookupRead(Record):
    read_id: str
    lookup_id: str
    session_id: str
    reserved_task_id: str
    round_id: str
    path: str
    start_char: int = Field(ge=0,strict=True)
    expected_digest: str | None
    status: Literal["pending","claimed","recorded","unknown"]
    preauth_id: str | None = None
    reservation_id: str | None = None
    receipt_digest: str | None = None
    lease_expires_at: datetime | None = None
    chunk: TextChunk | None = None
    detail: str
    created_at: datetime

    @model_validator(mode="after")
    def consistent(self):
        if (self.status=="recorded")!=(self.chunk is not None and self.receipt_digest is not None):
            raise ValueError("lookup recorded status requires actual chunk and receipt")
        if self.status=="pending" and any(v is not None for v in (self.preauth_id,self.reservation_id,self.lease_expires_at)):
            raise ValueError("pending lookup cannot contain dispatch facts")
        if self.status in {"claimed","recorded"} and self.preauth_id is None:
            raise ValueError("lookup dispatch requires original authorization")
        if self.status=="recorded" and (self.reservation_id is None or self.lease_expires_at is not None):
            raise ValueError("recorded lookup requires reservation proof and no active lease")
        return self

    def args(self):
        return dict(path=self.path,start_char=self.start_char,max_chars=8000,
                    **({"expected_digest":self.expected_digest} if self.expected_digest else {}))

    def scope(self):
        digest=hashlib.sha256(json.dumps(self.args(),sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
        return ".".join(("tool","read_file_chunk",self.reserved_task_id,"intake-"+self.session_id,digest))


def _put(conn,record):
    identity=getattr(record,{IntakeLookupState:"lookup_id",LookupRound:"round_id",LookupRead:"read_id"}[type(record)])
    conn.execute("INSERT INTO records VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
        (identity,type(record).__name__,record.reserved_task_id,record.model_dump_json()))


def _update(store,conn,state,**changes):
    updated=IntakeLookupState.model_validate({**state.model_dump(),**changes,"version":state.version+1,"updated_at":store._now()})
    _put(conn,updated)
    conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
        (state.reserved_task_id,state.lookup_id,"intake.lookup_"+updated.reason_code,store._now().isoformat()))
    return updated


def get_lookup(store,session_id):
    from .intake_sessions import get_session
    session=get_session(store,session_id)
    if session.lookup_id is None:raise NotFound(session_id)
    with store._connection() as conn:
        state=store._get(conn,session.lookup_id,IntakeLookupState)
        if (state.session_id,state.reserved_task_id)!=(session_id,session.reserved_task_id):raise Conflict("intake_lookup_ownership_changed")
        return state


def configure(store,conn,session,policy):
    from .. import projects
    from ..workbench.artifacts import bound_root
    project=projects.get_project(session.project_id) if session.project_id else None
    root=bound_root(project)
    if root is None:
        # 没绑定目录 → 客户自己的文件读不到（材料调取就是这一类）。
        # **不挡路**（所有者 2026-12-17 裁决二）：这一步不建，任务照常往下走，
        # 原因由会话上的 `lookup_note` 说清楚。
        return None
    state=IntakeLookupState(lookup_id=uuid4().hex,session_id=session.session_id,reserved_task_id=session.reserved_task_id,
        project_id=project.id,workspace=str(root),policy=policy,version=1,status="configured",
        reason_code="not_enabled",created_at=store._now(),updated_at=store._now())
    _put(conn,state);return state.lookup_id


def start(store,attempt):
    from .intake_sessions import _session
    with store._connection(write=True) as conn:
        session=_session(conn,attempt.session_id)
        if session.lookup_id is None:return
        state=store._get(conn,session.lookup_id,IntakeLookupState)
        if state.status=="configured" and attempt.status=="pending":
            _update(store,conn,state,status="active",reason_code="enabled",current_attempt_id=attempt.attempt_id)


def prepare_pending(store,attempt):
    """Keep a known unprepared call pending when authorization has expired."""
    from .. import preauth
    from .intake_sessions import get_session
    session=get_session(store,attempt.session_id)
    if session.lookup_id is None:return True
    state=get_lookup(store,session.session_id)
    if state.status!="active" or state.current_attempt_id!=attempt.attempt_id:return False
    reason=None
    try:_scope(store,state)
    except Conflict as exc:reason=str(exc)
    if reason is None and not preauth.check("model."+attempt.model_key,preauth_id=attempt.preauth_id,calls=1).allowed:
        reason="intake_lookup_model_authorization_unavailable"
    if reason is not None:
        with store._connection(write=True) as conn:
            current=store._get(conn,state.lookup_id,IntakeLookupState)
            if current.status=="active" and current.current_attempt_id==attempt.attempt_id:
                _update(store,conn,current,status="needs_decision",reason_code=reason)
        return False
    return True


def stop(store,conn,session,attempt_id):
    if session.lookup_id and session.current_attempt_id==attempt_id:
        state=store._get(conn,session.lookup_id,IntakeLookupState)
        if state.status not in {"stopped","closed"}:_update(store,conn,state,status="stopped",reason_code="stop_requested")


def _scope(store,state,*,check_budget=True):
    from .. import projects,cancel,budget
    from ..workbench.artifacts import bound_root
    from .intake_sessions import get_session
    session=get_session(store,state.session_id)
    project=projects.get_project(state.project_id)
    root=bound_root(project)
    if (session.lookup_id!=state.lookup_id or session.reserved_task_id!=state.reserved_task_id or
            session.confirmed_task_id is not None or cancel.stop_requested(state.reserved_task_id) or
            root is None or root!=Path(state.workspace) or not Path(state.workspace).is_dir()):
        raise Conflict("intake_lookup_scope_changed")
    if check_budget and not budget.check(state.reserved_task_id).get("allowed"):raise Conflict("intake_lookup_budget_unavailable")
    return session


def assert_interpretation(store,session,attempt):
    if session.lookup_id is None:return
    state=get_lookup(store,session.session_id)
    _scope(store,state)
    if state.status!="active" or state.current_attempt_id!=attempt.attempt_id:raise Conflict("intake_lookup_not_active")
    for read in _all_reads(store,state):
        if read.status=="recorded":_read_result(store,state,read)
    decisions={item.decision_id:item for item in state.resume_decisions}
    for identity in attempt.authorization_decision_ids:
        decision=decisions.get(identity)
        if decision is None or decision.rebound_attempt_id!=attempt.attempt_id or decision.model_grant_ref is None:
            raise Conflict("intake_lookup_authorization_history_unavailable")
    if attempt.authorization_decision_ids and attempt.preauth_id!=decisions[attempt.authorization_decision_ids[-1]].model_grant_ref:
        raise Conflict("intake_lookup_authorization_history_unavailable")
    used=_used_calls(store,session)
    if used>state.policy.max_model_calls or (attempt.status=="pending" and used>=state.policy.max_model_calls):
        raise Conflict("intake_lookup_model_call_limit")


def _used_calls(store,session):
    used=0
    from .intake_sessions import IntakeAttempt
    from .intake_proposals import _owner
    from .proposal_runtime import _attempts
    with store._connection() as conn:
        for row in conn.execute("SELECT data FROM intake_attempts WHERE session_id=? ORDER BY sequence",(session.session_id,)):
            item=IntakeAttempt.model_validate_json(row[0])
            history=_attempts(conn,_owner(session,item))
            used+=sum(p.status!="ready" for p in history) if history else int(item.dispatch_claimed)
    return used


def _receipt_path(store,read):
    return store.path.parent/"intake-lookup"/(read.read_id+".json")


def _read_result(store,state,read,*,current=True):
    raw=_receipt_path(store,read).read_bytes()
    digest=hashlib.sha256(raw).hexdigest()
    if read.receipt_digest not in {None,digest}:raise Conflict("intake_lookup_receipt_changed")
    data=json.loads(raw)
    if data.get("read_id")!=read.read_id:raise Conflict("intake_lookup_receipt_changed")
    chunk=TextChunk.model_validate(data["chunk"])
    if (chunk.path,chunk.start_char)!=(read.path,read.start_char) or (read.expected_digest and chunk.digest!=read.expected_digest):
        raise Conflict("intake_lookup_source_changed")
    if current:
        from ..verification.artifacts import capture
        actual=capture(Path(state.workspace),read.path)
        if (actual.digest,actual.size_bytes)!=(chunk.digest,chunk.total_bytes):raise Conflict("intake_lookup_source_changed")
    # Verify the actual text range as well as the claimed whole-file digest.
    # This is evidence validation, not a second native tool dispatch/reservation.
    from ..execution.file_chunks import read_text_chunk,ReadFileChunkRequest
    verified=read_text_chunk(Path(state.workspace),Path(state.workspace)/read.path,
        ReadFileChunkRequest(**read.args(),**({"expected_digest":chunk.digest} if read.expected_digest is None else {})))
    if verified!=chunk:raise Conflict("intake_lookup_receipt_changed")
    if read.chunk is not None and read.chunk!=chunk:raise Conflict("intake_lookup_receipt_changed")
    if read.status=="recorded" and not _settled_read(read):raise Conflict("intake_lookup_reservation_unavailable")
    return chunk,digest


def _settled_read(read):
    from .. import preauth
    grant=preauth.get(read.preauth_id)
    return grant is not None and any(entry.get("id")==read.reservation_id and entry.get("preauth_id")==read.preauth_id and
        entry.get("action")==read.scope() and entry.get("state")==preauth.SETTLED and entry.get("outcome")=="succeeded"
        for entry in grant.reservations)


def _admit_read(store,state,read):
    from .. import preauth
    chunk,digest=_read_result(store,state,read)
    grant=preauth.get(read.preauth_id)
    reservation=next((r for r in grant.reservations if r.get("id")==read.reservation_id and
        r.get("preauth_id")==read.preauth_id and r.get("action")==read.scope()),None) if grant else None
    if reservation is None:raise Conflict("intake_lookup_reservation_unavailable")
    if reservation.get("state")==preauth.RESERVED:
        settled=preauth.settle(read.reservation_id,outcome="succeeded",actual_cost_cny=0,actual_tokens=0,
            note="actual local readonly text lookup; no provider call")
        if settled is None or settled.state!=preauth.SETTLED or settled.outcome!="succeeded":
            raise Conflict("intake_lookup_reservation_unavailable")
    elif reservation.get("state")!=preauth.SETTLED or reservation.get("outcome")!="succeeded":
        raise Conflict("intake_lookup_reservation_unavailable")
    with store._connection(write=True) as conn:
        current=store._get(conn,read.read_id,LookupRead)
        if current.status=="recorded":return
        if current.status!="claimed" or current.reservation_id!=read.reservation_id:raise Conflict("intake_lookup_read_changed")
        _put(conn,current.model_copy(update={"status":"recorded","chunk":chunk,"receipt_digest":digest,
            "lease_expires_at":None,"detail":"source_recorded"}))


def _execute_read(store,state,read):
    from .. import preauth,tools
    from ..runtime_ctx import execution_workspace
    from ..execution.file_access import check_project_path
    session=_scope(store,state)
    check_project_path(Path(state.workspace)/read.path)
    from .. import sandbox
    if sandbox.classify("read_file_chunk",read.args()).action==sandbox.DENY:
        raise Conflict("intake_lookup_tool_denied")
    if not preauth.check(read.scope(),preauth_id=state.read_grant(),calls=1).allowed:
        raise Conflict("intake_lookup_authorization_unavailable")
    reservation=None
    with store._connection(write=True) as conn:
        owner=store._get(conn,state.lookup_id,IntakeLookupState)
        current=store._get(conn,read.read_id,LookupRead)
        if owner.status!="active" or current.status!="pending":return
        if owner.current_attempt_id!=session.current_attempt_id:raise Conflict("intake_lookup_input_changed")
        read=current.model_copy(update={"status":"claimed","preauth_id":owner.read_grant(),
            "lease_expires_at":store._now()+timedelta(seconds=300),"detail":"dispatch_claimed"})
        _put(conn,read)
    try:
        reservation=preauth.reserve(read.scope(),preauth_id=read.preauth_id,calls=1)
        with store._connection(write=True) as conn:
            owner=store._get(conn,state.lookup_id,IntakeLookupState)
            if owner.status!="active":raise Conflict("intake_lookup_not_active")
            read=read.model_copy(update={"reservation_id":reservation.id});_put(conn,read)
        _scope(store,owner)
        with execution_workspace(Path(state.workspace)):
            chunk=TextChunk.model_validate(tools.read_file_chunk.invoke(read.args()))
        from ..verification.artifacts import capture
        actual=capture(Path(state.workspace),read.path)
        if (actual.digest,actual.size_bytes)!=(chunk.digest,chunk.total_bytes):raise Conflict("intake_lookup_source_changed")
        path=_receipt_path(store,read);path.parent.mkdir(parents=True,exist_ok=True)
        temporary=path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"read_id":read.read_id,"chunk":chunk.model_dump(mode="json")},ensure_ascii=False),encoding="utf-8")
        temporary.replace(path)
        _admit_read(store,state,read)
    except Exception as exc:
        # Readonly does not authorize silent retries. Preserve claim/receipt for reconciliation.
        if reservation is not None and not _receipt_path(store,read).is_file():
            preauth.settle(reservation.id,outcome="unknown",actual_cost_cny=0,actual_tokens=0)
        with store._connection(write=True) as conn:
            current=store._get(conn,read.read_id,LookupRead)
            if current.status=="claimed" and not _receipt_path(store,current).is_file():
                _put(conn,current.model_copy(update={"status":"unknown","detail":"lookup_outcome_unavailable"}))
        raise Conflict("intake_lookup_read_unresolved") from exc


def _round_reads(store,round):
    with store._connection() as conn:return tuple(store._get(conn,identity,LookupRead) for identity in round.read_ids)


def _all_reads(store,state):
    with store._connection() as conn:rounds=tuple(store._get(conn,identity,LookupRound) for identity in state.round_ids)
    reads=[];seen=set()
    for n,round in enumerate(rounds,1):
        if (round.lookup_id,round.session_id,round.reserved_task_id,round.sequence)!=(state.lookup_id,state.session_id,state.reserved_task_id,n):
            raise Conflict("intake_lookup_ownership_changed")
        for read in _round_reads(store,round):
            if (read.lookup_id,read.session_id,read.reserved_task_id,read.round_id)!=(state.lookup_id,state.session_id,state.reserved_task_id,round.round_id):
                raise Conflict("intake_lookup_ownership_changed")
            if read.read_id in seen or read.path not in state.policy.paths:raise Conflict("intake_lookup_ownership_changed")
            seen.add(read.read_id);reads.append(read)
    return tuple(reads)


def validate_sources(store,session,*,conn=None):
    if session.lookup_id is None:return
    state=get_lookup(store,session.session_id)
    _scope(store,state,check_budget=False)
    for read in _all_reads(store,state):
        if read.status!="recorded":raise Conflict("intake_lookup_source_unresolved")
        _read_result(store,state,read)


def _new_round(store,state,session,attempt,draft):
    previous={read.path:read for read in _all_reads(store,state)}
    if len(state.round_ids)>=state.policy.max_rounds:raise Conflict("intake_lookup_round_limit")
    paths=[p for p in state.policy.paths if p not in previous or not previous[p].chunk.eof]
    if not paths:raise Conflict("intake_lookup_no_progress")
    identity=uuid4().hex;reads=[]
    for path in paths:
        old=previous.get(path)
        if old:_read_result(store,state,old)
        reads.append(LookupRead(read_id=uuid4().hex,lookup_id=state.lookup_id,session_id=state.session_id,
            reserved_task_id=state.reserved_task_id,round_id=identity,path=path,
            start_char=old.chunk.next_char if old else 0,expected_digest=old.chunk.digest if old else None,
            status="pending",detail="not_dispatched",created_at=store._now()))
    round=LookupRound(round_id=identity,lookup_id=state.lookup_id,session_id=state.session_id,
        reserved_task_id=state.reserved_task_id,source_attempt_id=attempt.attempt_id,source_draft_id=draft.draft_id,
        source_session_version=session.version,sequence=len(state.round_ids)+1,read_ids=tuple(r.read_id for r in reads),created_at=store._now())
    from .intake_sessions import _session
    with store._connection(write=True) as conn:
        current=store._get(conn,state.lookup_id,IntakeLookupState);owner=_session(conn,state.session_id)
        if (current.version,current.status,owner.version,owner.current_attempt_id)!=(state.version,"active",session.version,attempt.attempt_id):return
        _put(conn,round)
        for read in reads:_put(conn,read)
        _update(store,conn,current,round_ids=(*current.round_ids,identity),reason_code="lookup_configured")


def _next_attempt(store,state,session,round,attempt):
    from .intake_sessions import _create_attempt,_session
    from .api_models import CreateIntakeAttemptRequest
    from .models import SourceRef
    reads=_round_reads(store,round)
    if any(read.status!="recorded" for read in reads):raise Conflict("intake_lookup_source_unresolved")
    sources=tuple(SourceRef(source_id="lookup:"+r.read_id,location="intake-lookup:"+state.lookup_id+"/"+r.read_id,
        excerpt=_read_result(store,state,r)[0].model_dump_json()) for r in reads)
    request=CreateIntakeAttemptRequest(client_request_id="lookup:"+round.round_id,expected_version=session.version,
        preauth_id=attempt.preauth_id,model_key=attempt.model_key,dry=False,proposal_recovery=attempt.proposal_recovery,sources=sources)
    with store._connection(write=True) as conn:
        current=store._get(conn,state.lookup_id,IntakeLookupState);owner=_session(conn,state.session_id)
        saved=store._get(conn,round.round_id,LookupRound)
        if saved.next_attempt_id:return
        if current.status!="active" or current.version!=state.version or owner.version!=round.source_session_version:
            raise Conflict("intake_lookup_input_changed")
        ticket=_create_attempt(store,conn,state.session_id,request,actor="intake-lookup:"+state.lookup_id,lookup_id=state.lookup_id)
        _put(conn,saved.model_copy(update={"next_attempt_id":ticket.attempt_id}))
        _update(store,conn,current,current_attempt_id=ticket.attempt_id,reason_code="interpretation_configured")


def advance_lookup(store,lookup_id,*,model_factory=None):
    from .intake_sessions import get_session,get_attempt,run_attempt
    with store._connection() as conn:state=store._get(conn,lookup_id,IntakeLookupState)
    if state.status!="active":return state
    try:
        session=_scope(store,state)
        if state.current_attempt_id!=session.current_attempt_id:raise Conflict("intake_lookup_input_changed")
        attempt=get_attempt(store,session.current_attempt_id)
        if state.round_ids:
            with store._connection() as conn:round=store._get(conn,state.round_ids[-1],LookupRound)
            if round.next_attempt_id is None:
                for read in _round_reads(store,round):
                    if read.status=="pending":_execute_read(store,state,read);return get_lookup(store,state.session_id)
                    if read.status=="claimed":
                        if _receipt_path(store,read).is_file():_admit_read(store,state,read)
                        elif read.lease_expires_at is not None and read.lease_expires_at>store._now():return state
                        else:raise Conflict("intake_lookup_read_unresolved")
                        return get_lookup(store,state.session_id)
                    if read.status!="recorded":raise Conflict("intake_lookup_read_unresolved")
                _next_attempt(store,state,session,round,attempt)
                return get_lookup(store,state.session_id)
        if attempt.status=="pending":
            run_attempt(store,attempt.attempt_id,model_factory=model_factory)
            return get_lookup(store,state.session_id)
        if attempt.status=="running":
            from .intake_proposals import _owner
            from .proposal_runtime import _attempts
            with store._connection() as conn:history=_attempts(conn,_owner(session,attempt))
            if history and history[-1].status=="received":
                run_attempt(store,attempt.attempt_id,model_factory=model_factory);return get_lookup(store,state.session_id)
            raise Conflict("intake_lookup_interpretation_unresolved")
        if attempt.status!="recorded" or not attempt.draft_id:raise Conflict("intake_lookup_interpretation_unresolved")
        draft=store.get_draft(attempt.draft_id)
        if draft.result.status=="needs_lookup":
            if _used_calls(store,session)>=state.policy.max_model_calls:raise Conflict("intake_lookup_model_call_limit")
            _new_round(store,state,session,attempt,draft)
            return get_lookup(store,state.session_id)
        status="closed" if draft.result.status=="draft" else "needs_decision"
        reason="draft_ready" if status=="closed" else "intake_lookup_human_input_required"
        with store._connection(write=True) as conn:
            current=store._get(conn,lookup_id,IntakeLookupState)
            if current.status=="active" and current.version==state.version:
                return _update(store,conn,current,status=status,reason_code=reason)
        return get_lookup(store,state.session_id)
    except (Conflict,ValueError,OSError,KeyError) as exc:
        known={"intake_lookup_tool_denied","intake_lookup_authorization_unavailable","intake_lookup_scope_changed","intake_lookup_budget_unavailable","intake_lookup_source_changed",
            "intake_lookup_round_limit","intake_lookup_no_progress","intake_lookup_model_call_limit",
            "intake_lookup_read_unresolved","intake_lookup_interpretation_unresolved"}
        reason=str(exc) if str(exc) in known else "intake_lookup_control_unavailable"
        with store._connection(write=True) as conn:
            current=store._get(conn,lookup_id,IntakeLookupState)
            if current.status=="active":return _update(store,conn,current,status="needs_decision",reason_code=reason)
        return get_lookup(store,state.session_id)


def resume_lookup(store,session_id,request,*,actor):
    from .. import preauth
    from .intake_sessions import _session,_attempt
    if not actor.strip():raise ValueError("authenticated decision actor required")
    operation="intake_lookup_resume:"+session_id
    payload=request.model_dump_json(exclude={"client_request_id"})
    with store._connection(write=True) as conn:
        replay=store._replay(conn,operation,request.client_request_id,payload,IntakeLookupState)
        if replay is not None:return replay
        session=_session(conn,session_id)
        if not session.lookup_id:raise NotFound(session_id)
        state=store._get(conn,session.lookup_id,IntakeLookupState)
        if state.version!=request.expected_version or state.status!="needs_decision":raise Conflict("intake_lookup_decision_changed")
        if state.reason_code not in {"intake_lookup_model_authorization_unavailable","intake_lookup_authorization_unavailable","intake_lookup_budget_unavailable","intake_lookup_control_unavailable","intake_lookup_human_input_required"}:
            raise Conflict("intake_lookup_requires_underlying_resolution")
        _scope(store,state)
        reads=_all_reads(store,state)
        if any(r.status in {"claimed","unknown"} for r in reads):raise Conflict("intake_lookup_read_unresolved")
        attempt=_attempt(conn,session.current_attempt_id)
        if state.reason_code=="intake_lookup_human_input_required" and (attempt.status!="pending" or not attempt.clarifications):
            raise Conflict("intake_lookup_human_answer_required")
        grant_ref=request.read_grant_ref or state.read_grant();grant=preauth.get(grant_ref)
        if grant is None or not grant.active or not any(preauth.scope_matches(scope,"tool.read_file_chunk."+state.reserved_task_id+".intake-"+session_id+".probe") for scope in grant.scope):
            raise Conflict("intake_lookup_authorization_unavailable")
        for read in reads:
            if read.status=="recorded":_read_result(store,state,read)
        rebound=None
        if state.reason_code=="intake_lookup_model_authorization_unavailable" and request.model_grant_ref is None:
            raise Conflict("intake_lookup_explicit_model_grant_required")
        if request.model_grant_ref is not None:
            from .intake_proposals import _owner
            from .proposal_runtime import _attempts
            if attempt.status!="pending" or attempt.dispatch_claimed or _attempts(conn,_owner(session,attempt)):
                raise Conflict("intake_lookup_rebind_requires_never_prepared_attempt")
            if not preauth.check("model."+attempt.model_key,preauth_id=request.model_grant_ref,calls=1).allowed:
                raise Conflict("intake_lookup_model_authorization_unavailable")
            rebound=attempt.attempt_id
        decision=LookupResumeDecision(decision_id=uuid4().hex,actor=actor,decision_ref=request.decision_ref,
            read_grant_ref=grant_ref,model_grant_ref=request.model_grant_ref,rebound_attempt_id=rebound,created_at=store._now())
        if rebound:
            updated_attempt=attempt.model_copy(update={"preauth_id":request.model_grant_ref,
                "authorization_decision_ids":(*attempt.authorization_decision_ids,decision.decision_id),"detail":"reauthorized_before_dispatch"})
            conn.execute("UPDATE intake_attempts SET data=? WHERE attempt_id=?",(updated_attempt.model_dump_json(),rebound))
        updated=_update(store,conn,state,status="active",reason_code="resumed_after_decision",current_attempt_id=session.current_attempt_id,
            resume_decisions=(*state.resume_decisions,decision))
        store._remember(conn,operation,request.client_request_id,payload,updated)
        return updated


def worker_batch(store,limit):
    with store._connection() as conn:
        return tuple(row[0] for row in conn.execute("SELECT id FROM records WHERE kind='IntakeLookupState' "
            "AND json_extract(data,'$.status')='active' ORDER BY rowid LIMIT ?",(limit,)))
