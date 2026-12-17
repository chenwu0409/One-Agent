"""Durable interpretation attempts with one budget identity across clarifications."""
from datetime import datetime
import json
from typing import Any, Callable, Literal
from uuid import uuid4

from pydantic import Field, model_validator

from .api_models import CreateIntakeSessionRequest, CreateIntakeAttemptRequest
from .intake import Clarification, IntakeResult, StoredDraft, interpret
from .models import Record, SourceRef
from .store import TaskStore, NotFound, Conflict


class IntakeSession(Record):
    lookup_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    # 材料调取没启用时的告知（没绑定目录就读不到客户自己的文件）。
    lookup_note: str = Field(default="",exclude_if=lambda value:not value)
    session_id: str
    reserved_task_id: str
    request_text: str
    sources: tuple[SourceRef, ...]
    project_id: str | None
    created_at: datetime
    version: int = Field(ge=1)
    current_attempt_id: str | None = None
    confirmed_task_id: str | None = None
    # 归属（工作台与多身份包·第一包）：从创建起就在；老记录没有＝归属未标注。
    owner: str = ""
    group_id: str = ""
    company_id: str = ""

    @model_validator(mode="after")
    def confirmation_identity(self):
        if self.confirmed_task_id not in (None, self.reserved_task_id):
            raise ValueError("confirmation must keep the reserved task identity")
        return self


class IntakeTicket(Record):
    session_id: str
    attempt_id: str


class IntakeSessionPage(Record):
    items: tuple[IntakeSession, ...]
    next_cursor: str | None


class IntakeAttempt(IntakeTicket):
    authorization_decision_ids: tuple[str,...] = Field(default=(),exclude_if=lambda value:not value)
    sequence: int = Field(gt=0)
    actor: str
    sources: tuple[SourceRef, ...]
    clarifications: tuple[Clarification, ...]
    model_key: str
    preauth_id: str
    dry: bool
    proposal_recovery: Literal["none", "one_correction"] = Field(default="none", exclude_if=lambda value: value == "none")
    source_session_version: int | None = Field(default=None, strict=True, ge=1, exclude_if=lambda value: value is None)
    status: Literal["pending", "running", "recorded", "unknown", "canceled"]
    dispatch_claimed: bool = False
    draft_id: str | None = None
    detail: str
    created_at: datetime
    finished_at: datetime | None = None

    @model_validator(mode="after")
    def consistent_result(self):
        if len(set(self.authorization_decision_ids))!=len(self.authorization_decision_ids):
            raise ValueError("interpretation authorization decisions must be unique")
        if (self.status == "recorded") != (self.draft_id is not None):
            raise ValueError("only recorded attempts own a published draft")
        if (self.status in {"pending", "running"}) != (self.finished_at is None):
            raise ValueError("attempt completion time must match terminal status")
        if self.status in {"running", "recorded"} and not self.dispatch_claimed:
            raise ValueError("running or recorded interpretation requires a dispatch claim")
        return self


def _session(conn, session_id):
    row = conn.execute("SELECT data FROM intake_sessions WHERE session_id=?", (session_id,)).fetchone()
    if row is None:
        raise NotFound(session_id)
    return IntakeSession.model_validate_json(row[0])


def _attempt(conn, attempt_id):
    row = conn.execute("SELECT data FROM intake_attempts WHERE attempt_id=?", (attempt_id,)).fetchone()
    if row is None:
        raise NotFound(attempt_id)
    return IntakeAttempt.model_validate_json(row[0])


def get_session(store: TaskStore, session_id: str) -> IntakeSession:
    with store._connection() as conn:
        return _session(conn, session_id)


def list_sessions(store: TaskStore, *, limit: int = 50, after: str | None = None) -> IntakeSessionPage:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("page limit must be between 1 and 100")
    with store._connection() as conn:
        rows = conn.execute("SELECT session_id,data FROM intake_sessions WHERE session_id>? ORDER BY session_id LIMIT ?",
                            (after or "", limit+1)).fetchall()
        return IntakeSessionPage(items=tuple(IntakeSession.model_validate_json(row[1]) for row in rows[:limit]),
            next_cursor=rows[limit-1][0] if len(rows) > limit else None)


def get_attempt(store: TaskStore, attempt_id: str) -> IntakeAttempt:
    with store._connection() as conn:
        return _attempt(conn, attempt_id)


def list_attempts(store: TaskStore, session_id: str) -> tuple[IntakeAttempt, ...]:
    with store._connection() as conn:
        _session(conn, session_id)
        rows = conn.execute("SELECT data FROM intake_attempts WHERE session_id=? ORDER BY sequence DESC LIMIT 50", (session_id,)).fetchall()
        return tuple(IntakeAttempt.model_validate_json(row[0]) for row in rows)


def _event(store, conn, session, object_id, kind):
    conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                 (session.reserved_task_id, object_id, kind, store._now().isoformat()))


def _sources(existing, added):
    values = (*existing, *added)
    if len({source.source_id for source in values}) != len(values):
        raise ValueError("source identities must be unique; new material needs a new identity")
    return values


def create_session(store: TaskStore, request: CreateIntakeSessionRequest, *, owner: str = "",
                   group_id: str = "", company_id: str = "") -> IntakeSession:
    from .. import projects
    payload = json.dumps(request.model_dump(mode="json", exclude={"client_request_id"}), sort_keys=True)
    with store._connection(write=True) as conn:
        replay = store._replay(conn, "create_intake_session", request.client_request_id, payload, IntakeSession)
        if replay is not None:
            return replay
        if request.project_id is not None and projects.get_project(request.project_id) is None:
            raise NotFound(request.project_id)
        session = IntakeSession(session_id=uuid4().hex, reserved_task_id=uuid4().hex,
            request_text=request.request_text, sources=_sources((), request.sources), project_id=request.project_id,
            created_at=store._now(), version=1, owner=owner, group_id=group_id, company_id=company_id)
        if request.lookup_policy is not None:
            from .intake_lookup import configure
            lookup_id=configure(store,conn,session,request.lookup_policy)
            session=session.model_copy(update={
                "lookup_id":lookup_id,
                # 没绑定目录 → 这一步调取做不了（客户自己的文件读不到）。
                # **不挡路**（所有者 2026-12-17 裁决二）：任务照常往下走，
                # 只把原因说清楚，用户绑定目录后可以再调取。
                "lookup_note":"" if lookup_id else (
                    "材料调取这一步没有启用：这个项目没绑定本机目录，"
                    "客户自己的文件读不到。绑定一个目录就能调取。"
                ),
            })
        conn.execute("INSERT INTO intake_sessions VALUES (?,?,?)", (session.session_id, session.reserved_task_id, session.model_dump_json()))
        _event(store, conn, session, session.session_id, "intake.created")
        store._remember(conn, "create_intake_session", request.client_request_id, payload, session)
        return session


def create_attempt(store: TaskStore, session_id: str, request: CreateIntakeAttemptRequest, *, actor: str) -> IntakeTicket:
    with store._connection(write=True) as conn:
        return _create_attempt(store,conn,session_id,request,actor=actor)


def _create_attempt(store,conn,session_id,request,*,actor,lookup_id=None):
    from ..models import get_spec
    from ..settings import get_settings
    operation = "intake_attempt:"+session_id
    payload = json.dumps(request.model_dump(mode="json", exclude={"client_request_id"}), sort_keys=True)
    if not actor.strip():
        raise ValueError("authenticated answer actor required")
    replay = store._replay(conn, operation, request.client_request_id, payload, IntakeTicket)
    if replay is not None:
        return replay
    session = _session(conn, session_id)
    if session.version != request.expected_version or session.confirmed_task_id is not None:
        raise Conflict("intake session changed or is already confirmed")
    if session.lookup_id is not None and (request.dry or request.proposal_recovery!="one_correction"):
        raise ValueError("lookup requires explicit durable interpretation with dry=false")
    if session.lookup_id is not None:
        from .intake_lookup import IntakeLookupState
        owner=store._get(conn,session.lookup_id,IntakeLookupState)
        if owner.status=="active" and lookup_id!=owner.lookup_id:raise Conflict("lookup_owns_active_intake")
        if lookup_id is not None and (lookup_id!=owner.lookup_id or owner.status!="active"):
            raise Conflict("lookup_owns_active_intake")
    prior = _attempt(conn, session.current_attempt_id) if session.current_attempt_id else None
    if prior and prior.status in {"pending", "running"}:
        raise Conflict("intake session already has an unfinished attempt")
    sources = _sources(prior.sources if prior else session.sources, request.sources)
    clarifications = list(prior.clarifications if prior else ())
    attempt_id = uuid4().hex
    if request.answers:
        if prior is None or prior.draft_id is None:
            raise ValueError("answers require an actual prior interpretation draft")
        row = conn.execute("SELECT data FROM intake_drafts WHERE draft_id=?", (prior.draft_id,)).fetchone()
        if row is None:
            raise NotFound(prior.draft_id)
        draft = StoredDraft.model_validate_json(row[0])
        if draft.result.proposal is None:
            raise ValueError("prior draft has no questions to answer")
        indices = [item.gap_index for item in request.answers]
        if len(set(indices)) != len(indices) or any(index >= len(draft.result.proposal.gaps) for index in indices):
            raise ValueError("answer indices must reference distinct existing gaps")
        clarifications.extend(Clarification(source_draft_id=draft.draft_id, gap_index=item.gap_index,
            question=draft.result.proposal.gaps[item.gap_index].question, answer=item.answer, actor=actor)
            for item in request.answers)
        answer_sources = tuple(SourceRef(source_id=f"answer:{attempt_id}:{item.gap_index}",
            location=f"intake-draft:{draft.draft_id}/gap/{item.gap_index}",
            excerpt="问题："+draft.result.proposal.gaps[item.gap_index].question+"\n用户补充："+item.answer)
            for item in request.answers)
        sources = _sources(sources, answer_sources)
    key = request.model_key or get_settings().ap_default_model
    try:
        get_spec(key)
    except KeyError as exc:
        raise ValueError("intake model is not registered") from exc
    attempt = IntakeAttempt(session_id=session_id, attempt_id=attempt_id, sequence=prior.sequence+1 if prior else 1,
        actor=actor, sources=sources, clarifications=tuple(clarifications), model_key=key,
        preauth_id=request.preauth_id, dry=request.dry, proposal_recovery=request.proposal_recovery,
        source_session_version=session.version+1 if request.proposal_recovery=="one_correction" else None, status="pending", detail="not_dispatched", created_at=store._now())
    conn.execute("INSERT INTO intake_attempts VALUES (?,?,?,?)", (attempt.attempt_id, session_id, attempt.sequence, attempt.model_dump_json()))
    updated = session.model_copy(update={"version":session.version+1, "current_attempt_id":attempt.attempt_id})
    conn.execute("UPDATE intake_sessions SET data=? WHERE session_id=?", (updated.model_dump_json(), session_id))
    _event(store, conn, session, attempt.attempt_id, "intake.attempt_created")
    ticket = IntakeTicket(session_id=session_id, attempt_id=attempt.attempt_id)
    store._remember(conn, operation, request.client_request_id, payload, ticket)
    return ticket



def stop_attempt(store: TaskStore, attempt_id: str) -> IntakeAttempt:
    with store._connection(write=True) as conn:
        attempt = _attempt(conn, attempt_id)
        from .intake_lookup import stop
        stop(store,conn,_session(conn,attempt.session_id),attempt_id)
        if attempt.status not in {"pending", "running"}:
            return attempt
        updated = attempt.model_copy(update={"status":"canceled", "detail":"canceled", "finished_at":store._now()})
        conn.execute("UPDATE intake_attempts SET data=? WHERE attempt_id=?", (updated.model_dump_json(), attempt_id))
        _event(store, conn, _session(conn, attempt.session_id), attempt_id, "intake.canceled")
        return updated


def _finish(store, attempt_id, result: IntakeResult | None, *, failure_detail: str | None = None):
    with store._connection(write=True) as conn:
        attempt = _attempt(conn, attempt_id)
        session = _session(conn, attempt.session_id)
        if attempt.status != "running" and not (attempt.status == "pending" and
                attempt.proposal_recovery == "one_correction" and result is None and failure_detail is not None):
            return attempt
        draft = None
        if (result is not None and session.current_attempt_id == attempt_id and session.confirmed_task_id is None):
            draft = store._new_draft(result, attempt.sources, session_id=session.session_id, attempt_id=attempt_id)
            conn.execute("INSERT INTO intake_drafts VALUES (?,?)", (draft.draft_id, draft.model_dump_json()))
            if attempt.proposal_recovery == "one_correction":
                from .intake_proposals import _owner
                from .proposal_runtime import mark_admitted
                mark_admitted(store, conn, _owner(session, attempt), draft.draft_id)
        updated = IntakeAttempt.model_validate({**attempt.model_dump(), "status":"recorded" if draft else "unknown",
            "draft_id":draft.draft_id if draft else None, "detail":result.detail if draft else (failure_detail or "interpretation_unavailable"),
            "finished_at":store._now()})
        conn.execute("UPDATE intake_attempts SET data=? WHERE attempt_id=?", (updated.model_dump_json(), attempt_id))
        _event(store, conn, session, attempt_id, "intake."+updated.status)
        return updated


def _offline_model(session, attempt):
    from langchain_core.messages import AIMessage
    from ..fake import ScriptedChatModel
    from .intake import IntakeProposal, Gap
    proposal = IntakeProposal(objective="离线演练占位："+session.request_text, constraints=("仅验证委托入口，不代表真实理解",),
        criteria=("本次仅演练解释与确认流程",), non_goals=("不自动执行真实业务",),
        gaps=() if attempt.clarifications else (Gap(question="是否仅做离线流程演练，真实业务要求另行核对？",
            strategy="ask", impact="high", reversible=False),))
    return ScriptedChatModel(script=[AIMessage(content=proposal.model_dump_json())])


def run_attempt(store: TaskStore, attempt_id: str, *, model_factory: Callable[[str], Any] | None = None) -> IntakeAttempt:
    from ..settings import get_settings
    from ..models import build_chat_model
    from ..execution.models import AuthorizedModel
    if store.path != get_settings().task_db_path.resolve():
        raise ValueError("intake store is outside current tenant context")
    attempt = get_attempt(store, attempt_id)
    if attempt.status=="pending":
        from .intake_lookup import start
        start(store,attempt)
        from .intake_lookup import prepare_pending
        if not prepare_pending(store,attempt):return get_attempt(store,attempt_id)
    if attempt.proposal_recovery == "one_correction":
        from .intake_proposals import run_recoverable_attempt
        return run_recoverable_attempt(store, attempt_id, model_factory=model_factory)
    with store._connection(write=True) as conn:
        attempt = _attempt(conn, attempt_id)
        if attempt.status != "pending" or attempt.dispatch_claimed:
            return attempt
        session = _session(conn, attempt.session_id)
        if session.confirmed_task_id is not None or session.current_attempt_id != attempt_id:
            raise Conflict("attempt is no longer current")
        attempt = attempt.model_copy(update={"status":"running", "dispatch_claimed":True, "detail":"dispatch_claimed"})
        conn.execute("UPDATE intake_attempts SET data=? WHERE attempt_id=?", (attempt.model_dump_json(), attempt_id))
        _event(store, conn, session, attempt_id, "intake.dispatch_claimed")

    def active():
        with store._connection() as conn:
            current = _attempt(conn, attempt_id)
            owner = _session(conn, session.session_id)
            if current.status != "running" or owner.current_attempt_id != attempt_id or owner.confirmed_task_id is not None:
                raise Conflict("intake interpretation is no longer active")
    try:
        active()
        model = model_factory(attempt.model_key) if model_factory else (
            _offline_model(session, attempt) if attempt.dry else build_chat_model(attempt.model_key))
        result = interpret(session.request_text, attempt.sources,
            model=AuthorizedModel(model, attempt.model_key, attempt.preauth_id), model_key=attempt.model_key,
            task_id=session.reserved_task_id, clarifications=attempt.clarifications, preflight=active)
    except Exception:
        result = None
    return _finish(store, attempt_id, result)
