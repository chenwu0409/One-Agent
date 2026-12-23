"""Task-level start requests and human decisions: durable facts, not approvals in disguise.

Two facts live here:

* **StartRequest** — somebody asked to push a task forward. The request is *not* the
  work: it waits until a human with approval rights releases it. A released request
  records who released it, when, and on what basis.
* **HumanDecision** — a human answered a business ambiguity. It records the question,
  the conclusion, the basis, and the principal who decided.

Both are idempotent on ``client_request_id`` so a retried request never produces a
second record. Neither resumes an old run: a conclusion becomes a new task version
through an explicit, separately released redo request.
"""
from __future__ import annotations

from datetime import datetime
import json
from typing import Literal
from uuid import uuid4

from pydantic import Field

from .models import Record, Task
from .store import Conflict, NotFound, TaskStore


class HumanDecision(Record):
    """A human's conclusion on a task-level ambiguity, filed with who/when/basis."""

    decision_id: str
    task_id: str
    run_id: str
    question: str = Field(min_length=1)
    conclusion: str = Field(min_length=1)
    basis: str = Field(min_length=1)
    decided_by: str = Field(min_length=1)
    decided_at: datetime


class StartRequest(Record):
    """A request to push a task forward; it becomes real only after a human releases it."""

    request_id: str
    task_id: str
    revision_id: str
    kind: Literal["start", "redo"] = "start"
    requested_by: str = Field(min_length=1)
    requested_at: datetime
    decision_id: str | None = None
    status: Literal["waiting_release", "released", "declined"] = "waiting_release"
    released_by: str = ""
    released_at: datetime | None = None
    release_basis: str = ""
    planning_job_id: str | None = None
    #: 这次启动钉住的模型（模型键）。空＝没钉，沿用任务上钉的／默认策略。
    model_key: str = ""
    #: 这次启动**用什么方式执行**（E2 段 4）：
    #: `plan`＝按计划执行（默认，行为与从前一模一样）；
    #: `agent`＝执行期模型执行（执行期由模型自己读材料、自己写产物）。
    #: 这是**业务上的一个选择**，不是内部开关：客户可以自己挑。
    execution_mode: Literal["plan", "agent"] = "plan"
    declined_reason: str = ""
    #: 放行之后**自动往下推**了没有（契约 v21 第二十一节、v24 第 24.5 节）。
    #: 这三行**落库**：关掉页面再打开任务详情，仍然看得见当时的结果与原因。
    auto_push: bool = False
    auto_push_stage: str = ""
    auto_push_note: str = ""
    #: 放行时规划作业的状态（人话来自后台，界面不自己翻译）。
    job_status: str = ""


def _start_row(conn, request_id: str):
    row = conn.execute("SELECT data FROM start_requests WHERE request_id=?", (request_id,)).fetchone()
    if row is None:
        raise NotFound(request_id)
    return StartRequest.model_validate_json(row[0])


def get_start_request(store: TaskStore, request_id: str) -> StartRequest:
    with store._connection() as conn:
        return _start_row(conn, request_id)


def list_start_requests(store: TaskStore, task_id: str) -> tuple[StartRequest, ...]:
    with store._connection() as conn:
        store._get(conn, task_id, Task)
        rows = conn.execute(
            "SELECT data FROM start_requests WHERE task_id=? ORDER BY rowid DESC LIMIT 50",
            (task_id,)).fetchall()
        return tuple(StartRequest.model_validate_json(row[0]) for row in rows)


def _decision_row(conn, decision_id: str) -> HumanDecision:
    row = conn.execute("SELECT data FROM human_decisions WHERE decision_id=?", (decision_id,)).fetchone()
    if row is None:
        raise NotFound(decision_id)
    return HumanDecision.model_validate_json(row[0])


def get_human_decision(store: TaskStore, decision_id: str) -> HumanDecision:
    with store._connection() as conn:
        return _decision_row(conn, decision_id)


def list_human_decisions(store: TaskStore, task_id: str) -> tuple[HumanDecision, ...]:
    with store._connection() as conn:
        store._get(conn, task_id, Task)
        rows = conn.execute(
            "SELECT data FROM human_decisions WHERE task_id=? ORDER BY rowid DESC LIMIT 50",
            (task_id,)).fetchall()
        return tuple(HumanDecision.model_validate_json(row[0]) for row in rows)


def _start_payload(kind: str, revision_id: str, decision_id: str | None, model_key: str,
                   execution_mode: str = "plan") -> str:
    return json.dumps(
        {"kind": kind, "revision_id": revision_id, "decision_id": decision_id or "",
         "model_key": model_key or "", "execution_mode": execution_mode or "plan"},
        sort_keys=True, ensure_ascii=False)


def create_start_request(
    store: TaskStore,
    task_id: str,
    revision_id: str,
    *,
    client_request_id: str,
    requested_by: str,
    kind: Literal["start", "redo"] = "start",
    decision_id: str | None = None,
    model_key: str = "",
    execution_mode: Literal["plan", "agent"] = "plan",
) -> StartRequest:
    """Record one request to push a task forward.

    The same request key never produces a second record, and one task version never
    holds two requests of the same kind waiting for release: a second push would
    otherwise queue a second plan for the same requirements.
    """
    operation = "start_request:" + task_id
    payload = _start_payload(kind, revision_id, decision_id, model_key, execution_mode)
    with store._connection() as conn:
        replay = store._replay(conn, operation, client_request_id, payload, StartRequest)
    if replay is not None:
        return replay
    with store._connection(write=True) as conn:
        replay = store._replay(conn, operation, client_request_id, payload, StartRequest)
        if replay is not None:
            return replay
        row = conn.execute(
            "SELECT data FROM start_requests WHERE task_id=? ORDER BY rowid DESC",
            (task_id,)).fetchall()
        existing = next((item for item in
                         (StartRequest.model_validate_json(data[0]) for data in row)
                         if item.revision_id == revision_id and item.kind == kind
                         and item.status == "waiting_release"), None)
        if existing is not None:
            # 同一条待放行的请求又提了一次，而且这次**明确指定了模型或执行方式**：
            # 以最新一次的选择为准（客户改主意了就该改），不静默沿用旧的。
            update = {}
            if model_key and existing.model_key != model_key:
                update["model_key"] = model_key
            if execution_mode and existing.execution_mode != execution_mode:
                update["execution_mode"] = execution_mode
            if update:
                existing = existing.model_copy(update=update)
                conn.execute("UPDATE start_requests SET data=? WHERE request_id=?",
                             (existing.model_dump_json(), existing.request_id))
                conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                             (task_id, existing.request_id, "task.start_requested",
                              store._now().isoformat()))
            store._remember(conn, operation, client_request_id, payload, existing)
            return existing
        request = StartRequest(
            request_id=uuid4().hex, task_id=task_id, revision_id=revision_id, kind=kind,
            requested_by=requested_by, requested_at=store._now(), decision_id=decision_id,
            status="waiting_release", model_key=model_key or "",
            execution_mode=execution_mode or "plan")
        conn.execute("INSERT INTO start_requests VALUES (?,?,?)",
                     (request.request_id, task_id, request.model_dump_json()))
        conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                     (task_id, request.request_id, "task.start_requested", store._now().isoformat()))
        store._remember(conn, operation, client_request_id, payload, request)
        return request


def record_human_decision(
    store: TaskStore,
    task_id: str,
    run_id: str,
    *,
    question: str,
    conclusion: str,
    basis: str,
    decided_by: str,
    client_request_id: str,
) -> HumanDecision:
    """File a human's conclusion. It is a fact about the task, never a resumed run."""
    operation = "human_decision:" + task_id
    payload = json.dumps(
        {"run_id": run_id, "question": question, "conclusion": conclusion, "basis": basis},
        sort_keys=True, ensure_ascii=False)
    with store._connection() as conn:
        replay = store._replay(conn, operation, client_request_id, payload, HumanDecision)
    if replay is not None:
        return replay
    with store._connection(write=True) as conn:
        replay = store._replay(conn, operation, client_request_id, payload, HumanDecision)
        if replay is not None:
            return replay
        decision = HumanDecision(
            decision_id=uuid4().hex, task_id=task_id, run_id=run_id, question=question,
            conclusion=conclusion, basis=basis, decided_by=decided_by, decided_at=store._now())
        conn.execute("INSERT INTO human_decisions VALUES (?,?,?)",
                     (decision.decision_id, task_id, decision.model_dump_json()))
        conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                     (task_id, decision.decision_id, "task.decided", store._now().isoformat()))
        store._remember(conn, operation, client_request_id, payload, decision)
        return decision


def release_start_request(
    store: TaskStore,
    request_id: str,
    *,
    released_by: str,
    basis: str,
    planning_job_id: str | None = None,
    auto_push: bool = False,
    auto_push_stage: str = "",
    auto_push_note: str = "",
    job_status: str = "",
) -> StartRequest:
    """Mark a request released and file who released it, when, and on what basis.

    **自动推进的结果与原因也一起落库**（契约 v24 第 24.5 节）：放行留档不能只在
    放行那一瞬间看得到——关掉页面再打开，仍然要能看到"当时为什么没往下跑"。
    """
    with store._connection(write=True) as conn:
        request = _start_row(conn, request_id)
        if request.status == "released":
            return request
        if request.status != "waiting_release":
            raise Conflict("start request is not waiting for release")
        released = request.model_copy(update={
            "status": "released", "released_by": released_by, "released_at": store._now(),
            "release_basis": basis, "planning_job_id": planning_job_id,
            "auto_push": auto_push, "auto_push_stage": auto_push_stage,
            "auto_push_note": auto_push_note, "job_status": job_status})
        conn.execute("UPDATE start_requests SET data=? WHERE request_id=?",
                     (released.model_dump_json(), request_id))
        conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                     (released.task_id, request_id, "task.start_released", store._now().isoformat()))
        return released


def decline_start_request(store: TaskStore, request_id: str, *, declined_by: str,
                          reason: str) -> StartRequest:
    """Record that a request will not be released; the reason stays on file."""
    with store._connection(write=True) as conn:
        request = _start_row(conn, request_id)
        if request.status != "waiting_release":
            return request
        declined = request.model_copy(update={
            "status": "declined", "released_by": declined_by,
            "declined_reason": reason})
        conn.execute("UPDATE start_requests SET data=? WHERE request_id=?",
                     (declined.model_dump_json(), request_id))
        conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                     (declined.task_id, request_id, "task.start_declined", store._now().isoformat()))
        return declined
