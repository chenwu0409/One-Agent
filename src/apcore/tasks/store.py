"""Transactional local business store; no model, tool, or checkpoint side effects."""
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import math
from pathlib import Path
import sqlite3
import json
import hashlib
from uuid import uuid4
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from ..capabilities import CapabilityChoice
    from .intake import IntakeResult, SourceRef, StoredDraft
    from .planning import PlanProposal, ValidatedPlan

from .models import Action, ExecutionConfig, Revision, RevisionSpec, Run, RunStatus, RunLease, Task, TaskEvent, TaskPage, RunPage, RecoveryTicket, RunProblem


class NotFound(LookupError):
    pass


class Conflict(ValueError):
    pass


class IncompatibleSchema(RuntimeError):
    pass


TRANSITIONS = {
    "queued": {"running", "stopped"},
    "running": {"waiting_decision", "recovering", "ended", "failed", "stopped"},
    "waiting_decision": {"running", "stopped"},
    "recovering": {"running", "failed", "stopped"},
}


class TaskStore:
    def __init__(self, path: Path | None = None, *, clock: Callable[[], datetime] | None = None):
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        if path is None:
            from ..settings import get_settings
            path = get_settings().task_db_path
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11):
                raise IncompatibleSchema(f"unsupported task schema {version}")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS records (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, task_id TEXT NOT NULL,
                    data TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS records_task ON records(task_id);
                CREATE TABLE IF NOT EXISTS requests (
                    operation TEXT NOT NULL, request_key TEXT NOT NULL,
                    request_json TEXT NOT NULL, response_json TEXT NOT NULL,
                    PRIMARY KEY(operation, request_key));
                CREATE TABLE IF NOT EXISTS intake_drafts (
                    draft_id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS run_leases (
                    run_id TEXT PRIMARY KEY, owner TEXT NOT NULL,
                    token INTEGER NOT NULL, expires_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS actions (
                    action_id TEXT PRIMARY KEY, task_id TEXT NOT NULL,
                    revision_id TEXT NOT NULL, operation_key TEXT NOT NULL,
                    data TEXT NOT NULL, UNIQUE(task_id,revision_id,operation_key));
                CREATE TABLE IF NOT EXISTS deliveries (
                    delivery_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS delivery_acceptances (
                    delivery_id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS plans (
                    plan_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, revision_id TEXT NOT NULL, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS step_attempts (
                    attempt_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, step_id TEXT NOT NULL,
                    token INTEGER NOT NULL, data TEXT NOT NULL, UNIQUE(run_id,step_id,token));
                CREATE TABLE IF NOT EXISTS planning_jobs (
                    job_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS start_requests (
                    request_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS human_decisions (
                    decision_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS supervision_ticks (
                    tick_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, data TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS supervision_run ON supervision_ticks(run_id);
                CREATE TABLE IF NOT EXISTS intake_sessions (
                    session_id TEXT PRIMARY KEY, reserved_task_id TEXT NOT NULL UNIQUE, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS intake_attempts (
                    attempt_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, sequence INTEGER NOT NULL,
                    data TEXT NOT NULL, UNIQUE(session_id,sequence));
                CREATE INDEX IF NOT EXISTS intake_session_attempt ON intake_attempts(session_id);
                CREATE TABLE IF NOT EXISTS events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL, object_id TEXT NOT NULL,
                    kind TEXT NOT NULL, created_at TEXT NOT NULL);
                PRAGMA user_version=11;
            """)

    @contextmanager
    def _connection(self, *, write=False):
        conn = sqlite3.connect(self.path, timeout=5)
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _get(conn, identity, model):
        row = conn.execute("SELECT data FROM records WHERE id=? AND kind=?", (identity, model.__name__)).fetchone()
        if row is None:
            raise NotFound(identity)
        return model.model_validate_json(row[0])

    @staticmethod
    def _put(conn, record, kind):
        identity = getattr(record, {"Task": "task_id", "Revision": "revision_id", "Run": "run_id"}[type(record).__name__])
        conn.execute("INSERT INTO records VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                     (identity, type(record).__name__, record.task_id, record.model_dump_json()))
        conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                     (record.task_id, identity, kind, datetime.now(timezone.utc).isoformat()))

    def get_task(self, task_id: str) -> Task:
        with self._connection() as conn:
            return self._get(conn, task_id, Task)

    def _new_draft(self, result: "IntakeResult", sources: tuple["SourceRef", ...] = (), *,
                   session_id: str | None = None, attempt_id: str | None = None) -> "StoredDraft":
        """Validate a draft before its caller's publishing transaction."""
        from .intake import IntakeResult, StoredDraft, proposal_spec, proposal_status
        result = IntakeResult.model_validate(result)
        draft = StoredDraft(draft_id=uuid4().hex, result=result, sources=sources,
                            created_at=datetime.now(timezone.utc).isoformat(),
                            intake_session_id=session_id, intake_attempt_id=attempt_id)
        source_ids = {source.source_id for source in draft.sources}
        if len(source_ids) != len(draft.sources):
            raise ValueError("duplicate source identity")
        if result.proposal and any(not set(gap.source_ids).issubset(source_ids) for gap in result.proposal.gaps):
            raise ValueError("draft references unavailable source")
        if result.proposal:
            proposal_spec(result.request_text, result.proposal, draft.sources)
            if result.status != proposal_status(result.proposal):
                raise ValueError("draft status does not match unresolved gaps")
        elif result.status != "unknown":
            raise ValueError("draft without a proposal must remain unknown")
        return draft

    def save_draft(self, result: "IntakeResult", sources: tuple["SourceRef", ...] = ()) -> "StoredDraft":
        """Persist an interpretation, never an approval or executable task."""
        draft = self._new_draft(result, sources)
        with self._connection(write=True) as conn:
            conn.execute("INSERT INTO intake_drafts VALUES (?,?)", (draft.draft_id, draft.model_dump_json()))
        return draft

    def get_draft(self, draft_id: str) -> "StoredDraft":
        from .intake import StoredDraft
        with self._connection() as conn:
            row = conn.execute("SELECT data FROM intake_drafts WHERE draft_id=?", (draft_id,)).fetchone()
            if row is None:
                raise NotFound(draft_id)
            return StoredDraft.model_validate_json(row[0])

    @staticmethod
    def _confirmation_payload(title: str, project_id: str | None):
        return json.dumps([title] if project_id is None else [title, project_id], ensure_ascii=False)

    def replay_draft_confirmation(self, draft_id: str, title: str, client_request_id: str,
                                  project_id: str | None = None) -> Task | None:
        with self._connection() as conn:
            return self._replay(conn, "confirm_draft:"+draft_id, client_request_id,
                                self._confirmation_payload(title, project_id), Task)

    def confirm_draft(self, draft_id: str, title: str, client_request_id: str, *, project_id: str | None = None,
                      owner: str = "", group_id: str = "", company_id: str = "") -> Task:
        """An explicit caller decision creates a task, never execution authority."""
        from .intake import StoredDraft, proposal_spec, proposal_status
        if not title.strip() or not client_request_id.strip():
            raise ValueError("title and request identity required")
        operation = "confirm_draft:" + draft_id
        payload = self._confirmation_payload(title, project_id)
        with self._connection(write=True) as conn:
            previous = self._replay(conn, operation, client_request_id, payload, Task)
            if previous is not None:
                return previous
            row = conn.execute("SELECT data FROM intake_drafts WHERE draft_id=?", (draft_id,)).fetchone()
            if row is None:
                raise NotFound(draft_id)
            draft = StoredDraft.model_validate_json(row[0])
            if (draft.result.status != "draft" or draft.result.proposal is None
                    or proposal_status(draft.result.proposal) != "draft"):
                raise Conflict("draft requires lookup or a new resolved interpretation")
            # A draft may create only one task, even under a different retry key.
            if conn.execute("SELECT 1 FROM requests WHERE operation=?", (operation,)).fetchone():
                raise Conflict("draft already confirmed")
            proposal = draft.result.proposal
            spec = proposal_spec(draft.result.request_text, proposal, draft.sources)
            session = None
            if draft.intake_session_id is not None:
                from .intake_sessions import _session, _attempt
                session = _session(conn, draft.intake_session_id)
                attempt = _attempt(conn, draft.intake_attempt_id)
                if (session.confirmed_task_id is not None or session.current_attempt_id != attempt.attempt_id
                        or attempt.session_id != session.session_id or attempt.status != "recorded"
                        or attempt.draft_id != draft.draft_id):
                    raise Conflict("intake draft is no longer the current confirmable result")
                from .intake_lookup import validate_sources
                validate_sources(self,session,conn=conn)
                if session.project_id is not None and project_id != session.project_id:
                    raise Conflict("confirmation must keep the intake session project")
            now = datetime.now(timezone.utc)
            task_id, revision_id = session.reserved_task_id if session else uuid4().hex, uuid4().hex
            if conn.execute("SELECT 1 FROM records WHERE id=?", (task_id,)).fetchone():
                raise Conflict("reserved task identity is already in use")
            task = Task(task_id=task_id, title=title, project_id=project_id,
                        current_revision_id=revision_id, version=1, created_at=now,
                        owner=owner or (session.owner if session else ""),
                        group_id=group_id or (session.group_id if session else ""),
                        company_id=company_id or (session.company_id if session else ""))
            revision = Revision(**spec.model_dump(), task_id=task_id, revision_id=revision_id,
                                sequence=1, supersedes_revision_id=None, created_at=now)
            self._put(conn, task, "task.created")
            self._put(conn, revision, "revision.created")
            conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                         (task_id, draft_id, "draft.confirmed", now.isoformat()))
            if session is not None:
                updated = session.model_copy(update={"confirmed_task_id":task_id, "version":session.version+1})
                conn.execute("UPDATE intake_sessions SET data=? WHERE session_id=?", (updated.model_dump_json(), session.session_id))
            self._remember(conn, operation, client_request_id, payload, task)
            return task

    def get_revision(self, revision_id: str) -> Revision:
        with self._connection() as conn:
            return self._get(conn, revision_id, Revision)

    def get_run(self, run_id: str) -> Run:
        with self._connection() as conn:
            return self._get(conn, run_id, Run)

    def _page(self, model, limit: int, after: str | None, task_id: str | None = None):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("page limit must be between 1 and 100")
        with self._connection() as conn:
            if task_id is not None:
                self._get(conn, task_id, Task)
            rows = conn.execute("SELECT id,data FROM records WHERE kind=? AND id>? "
                "AND (? IS NULL OR task_id=?) ORDER BY id LIMIT ?",
                (model.__name__, after or "", task_id, task_id, limit + 1)).fetchall()
            cursor = rows[limit - 1][0] if len(rows) > limit else None
            return tuple(model.model_validate_json(row[1]) for row in rows[:limit]), cursor

    def list_tasks(self, limit: int = 50, after: str | None = None) -> TaskPage:
        items, cursor = self._page(Task, limit, after)
        return TaskPage(items=items, next_cursor=cursor)

    def list_runs(self, task_id: str, limit: int = 50, after: str | None = None) -> RunPage:
        items, cursor = self._page(Run, limit, after, task_id)
        return RunPage(items=items, next_cursor=cursor)

    def managed_checkpoint_keys(self) -> set[str]:
        with self._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind='Run'").fetchall()
            return {Run.model_validate_json(row[0]).checkpoint_key for row in rows}

    def create_plan(self, task_id: str, expected_revision_id: str, proposal: "PlanProposal",
                    available_capabilities: set[str], *, client_request_id: str | None = None,
                    planning_job_id: str | None = None, planning_observation: bool = False,
                    capability_selection: tuple["CapabilityChoice", ...] = ()) -> "ValidatedPlan":
        from .planning import PlanProposal, ValidatedPlan, validate_plan
        proposal = PlanProposal.model_validate(proposal)
        operation = "create_plan:" + task_id
        request_proposal = proposal.model_dump(mode="json")
        if proposal.repair is None:
            request_proposal.pop("repair")
        # New optional fields must not invalidate an older request's idempotency key.
        if not proposal.options:
            request_proposal.pop("options")
        if proposal.selected_option_id is None:
            request_proposal.pop("selected_option_id")
        # The selection records are the product's own; they never belong to the
        # caller's intent and never take part in the idempotency key.
        request_proposal.pop("capability_selection", None)
        for step in request_proposal["steps"]:
            if not step["inputs"]:
                step.pop("inputs")
            if not step.get("selection"):
                step.pop("selection", None)
        payload = json.dumps([expected_revision_id, request_proposal], sort_keys=True)
        with self._connection() as conn:
            previous = self._replay(conn, operation, client_request_id, payload, ValidatedPlan)
            if previous is not None:
                return previous
        if proposal.repair is not None:
            from .repair_evidence import load_repair_evidence, validate_repair_proposal
            evidence = load_repair_evidence(self, task_id, expected_revision_id, proposal.repair.source_delivery_id)
            validate_repair_proposal(proposal, evidence)
        with self._connection(write=True) as conn:
            previous = self._replay(conn, operation, client_request_id, payload, ValidatedPlan)
            if previous is not None:
                return previous
            if planning_job_id is not None:
                from .continuation import assert_owned_dispatch
                assert_owned_dispatch(self,"planning",planning_job_id,conn=conn,observation=planning_observation)
                from .planning_jobs import PlanningJob
                row = conn.execute("SELECT data FROM planning_jobs WHERE job_id=?", (planning_job_id,)).fetchone()
                if row is None:
                    raise NotFound(planning_job_id)
                job = PlanningJob.model_validate_json(row[0])
                if (job.status != "running" or not job.dispatch_claimed
                        or job.task_id != task_id or job.revision_id != expected_revision_id):
                    raise Conflict("planning job is canceled, unclaimed or has incompatible requirements")
            task = self._get(conn, task_id, Task)
            if task.current_revision_id != expected_revision_id:
                raise Conflict("plan requirements changed")
            revision = self._get(conn, expected_revision_id, Revision)
            plan = validate_plan(proposal, revision, available_capabilities,
                                 capability_selection=capability_selection)
            conn.execute("INSERT INTO plans VALUES (?,?,?,?)", (plan.plan_id, task_id, plan.revision_id, plan.model_dump_json()))
            conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                         (task_id, plan.plan_id, "plan.created", datetime.now(timezone.utc).isoformat()))
            self._remember(conn, operation, client_request_id, payload, plan)
            if planning_job_id is not None:
                from .planning_jobs import _finish_in_transaction
                from .planner import PlanningResult
                _finish_in_transaction(self, conn, planning_job_id,
                    PlanningResult(status="proposed", plan=plan,
                                   detail="proposal only; independent quality assessment remains required"))
            return plan

    def get_plan(self, plan_id: str) -> "ValidatedPlan":
        from .planning import ValidatedPlan
        with self._connection() as conn:
            row = conn.execute("SELECT data FROM plans WHERE plan_id=?", (plan_id,)).fetchone()
            if row is None:
                raise NotFound(plan_id)
            return ValidatedPlan.model_validate_json(row[0])

    def list_plans(self, task_id: str) -> tuple["ValidatedPlan", ...]:
        from .planning import ValidatedPlan
        with self._connection() as conn:
            self._get(conn, task_id, Task)
            rows = conn.execute("SELECT data FROM plans WHERE task_id=? ORDER BY rowid DESC LIMIT 50", (task_id,)).fetchall()
            return tuple(ValidatedPlan.model_validate_json(row[0]) for row in rows)

    @staticmethod
    def _replay(conn, operation, key, payload, model):
        if key is None:
            return None
        row = conn.execute("SELECT request_json,response_json FROM requests WHERE operation=? AND request_key=?", (operation, key)).fetchone()
        if row is None:
            return None
        if row[0] != payload:
            raise Conflict("idempotency key reused with different request")
        return model.model_validate_json(row[1])

    @staticmethod
    def _remember(conn, operation, key, payload, record):
        if key is not None:
            conn.execute("INSERT INTO requests VALUES (?,?,?,?)", (operation, key, payload, record.model_dump_json()))

    @staticmethod
    def _spec_payload(spec: RevisionSpec):
        data = spec.model_dump(mode="json")
        # Preserve old request fingerprints when optional facts were not supplied.
        for name in ("source_refs", "assumptions", "non_goals", "required_checks"):
            if not data[name]:
                del data[name]
        return data

    def create_task(self, title: str, spec: RevisionSpec, project_id: str | None = None, *,
                    client_request_id: str | None = None, owner: str = "",
                    group_id: str = "", company_id: str = "",
                    origin_conversation_id: str | None = None,
                    model_key: str = "") -> Task:
        if not title.strip():
            raise ValueError("title must not be blank")
        spec = RevisionSpec.model_validate(spec)
        fingerprint = [title, self._spec_payload(spec), project_id, owner, group_id, company_id]
        if origin_conversation_id is not None:
            fingerprint.append(origin_conversation_id)
        if model_key:
            fingerprint.append(model_key)
        payload = json.dumps(fingerprint,
                             sort_keys=True, ensure_ascii=False)
        now = datetime.now(timezone.utc)
        task_id, revision_id = uuid4().hex, uuid4().hex
        revision = Revision(**spec.model_dump(), revision_id=revision_id, task_id=task_id,
                            sequence=1, supersedes_revision_id=None, created_at=now)
        task = Task(task_id=task_id, title=title, project_id=project_id,
                    current_revision_id=revision_id, version=1, created_at=now,
                    owner=owner, group_id=group_id, company_id=company_id,
                    origin_conversation_id=origin_conversation_id, model_key=model_key)
        with self._connection(write=True) as conn:
            previous = self._replay(conn, "create_task", client_request_id, payload, Task)
            if previous is not None:
                return previous
            self._put(conn, task, "task.created")
            self._put(conn, revision, "revision.created")
            self._remember(conn, "create_task", client_request_id, payload, task)
        return task

    def revise(self, task_id: str, expected_revision_id: str, spec: RevisionSpec, *, client_request_id: str | None = None) -> Revision:
        spec = RevisionSpec.model_validate(spec)
        operation = "revise:" + task_id
        payload = json.dumps([expected_revision_id, self._spec_payload(spec)], sort_keys=True, ensure_ascii=False)
        with self._connection(write=True) as conn:
            previous = self._replay(conn, operation, client_request_id, payload, Revision)
            if previous is not None:
                return previous
            task = self._get(conn, task_id, Task)
            if task.current_revision_id != expected_revision_id:
                raise Conflict("revision changed")
            revision = Revision(**spec.model_dump(), revision_id=uuid4().hex, task_id=task_id,
                                sequence=task.version + 1, supersedes_revision_id=expected_revision_id,
                                created_at=datetime.now(timezone.utc))
            self._put(conn, revision, "revision.created")
            from .change_impact import record_impact
            record_impact(self,conn,self._get(conn,expected_revision_id,Revision),revision)
            updated = task.model_copy(update={"current_revision_id": revision.revision_id, "version": task.version + 1})
            self._put(conn, updated, "task.revised")
            self._remember(conn, operation, client_request_id, payload, revision)
            return revision

    def mark_interrupted(self, task_id: str) -> Task:
        """改目标：还在跑的那一轮停在半路（契约 v46 第四十五节）。

        **为什么要有这一步**：改目标之后，旧版本那一轮**不能接着往下做**
        （要求已经变了）；但它也不能一直占着"这一轮还没完"的名分——
        否则按新目标重开一轮会被挡住。停在这里，并且把**停的原因**记成
        「因改目标停在半路」：与主人手动叫停分开记，界面才说得出两句话。

        没有在跑的一轮时**什么都不做**：事情本来就没停在半路上。
        """
        in_flight = {RunStatus.QUEUED, RunStatus.RUNNING,
                     RunStatus.WAITING_DECISION, RunStatus.RECOVERING}
        with self._connection(write=True) as conn:
            task = self._get(conn, task_id, Task)
            rows = conn.execute(
                "SELECT data FROM records WHERE kind='Run' AND task_id=?", (task_id,)).fetchall()
            interrupted = False
            for row in rows:
                run = Run.model_validate_json(row[0])
                if run.status in in_flight:
                    self._put(conn, run.model_copy(update={
                        "status": RunStatus.STOPPED, "interrupted": True,
                        "version": run.version + 1}), "run.interrupted")
                    interrupted = True
            if not interrupted:
                return task
            now = datetime.now(timezone.utc)
            # **任务版本不动**：版本说的是"要求改到了第几版"，
            # 中断是另一件事（改目标这一步本身已经改过版本了）。
            # 动它会让界面把"要求变了"判错。
            updated = task.model_copy(update={"interrupted_at": now})
            self._put(conn, updated, "task.interrupted")
            return updated

    def set_archived(self, task_id: str, archived: bool) -> Task:
        """归档／取消归档（契约 v46 第四十五节）。

        **归档不是删除**：东西都还在，只是不摆在日常列表里；
        记录上留一道归档标记，随时能翻出来、也能取消。

        **任务版本不动**：版本说的是"要求改到了第几版"，归档是另一件事；
        动它会让界面把"要求变了"判错（主人只是把任务收起来了）。
        """
        with self._connection(write=True) as conn:
            task = self._get(conn, task_id, Task)
            now = datetime.now(timezone.utc)
            updated = task.model_copy(update={
                "archived": archived, "archived_at": now if archived else None})
            self._put(conn, updated, "task.archived" if archived else "task.unarchived")
            return updated

    def set_deleted(self, task_id: str, deleted: bool) -> Task:
        """软删／恢复（契约 v46 第四十五节）。

        **删除是留痕的软删**：记录仍然留在库里（可另找入口翻出来），
        不是物理抹掉、不可恢复。删除的时间也记下来。

        **任务版本不动**：版本说的是"要求改到了第几版"，删掉／找回来是另一件事。
        """
        with self._connection(write=True) as conn:
            task = self._get(conn, task_id, Task)
            now = datetime.now(timezone.utc)
            updated = task.model_copy(update={
                "deleted": deleted, "deleted_at": now if deleted else None})
            self._put(conn, updated, "task.deleted" if deleted else "task.restored")
            return updated

    def create_run(self, task_id: str, revision_id: str, executor_version: str, *, client_request_id: str | None = None,
                   plan_id: str | None = None) -> Run:
        with self._connection(write=True) as conn:
            return self._create_run(conn, task_id, revision_id, executor_version,
                                    client_request_id=client_request_id, plan_id=plan_id)

    def _create_run(self, conn, task_id: str, revision_id: str, executor_version: str, *,
                    client_request_id: str | None = None, plan_id: str | None = None, continuation_id: str | None = None) -> Run:
        """Shared transaction boundary for ordinary runs and their supervised repair lineage."""
        if not executor_version.strip():
            raise ValueError("executor version required")
        operation = "create_run:" + task_id
        payload = json.dumps([revision_id, executor_version])
        if plan_id is not None:
            payload = json.dumps([revision_id, executor_version, plan_id])
        if (plan_id is None) != (executor_version != "plan-v1"):
            raise Conflict("plan-v1 requires a plan; other executors cannot ignore a bound plan")
        previous = self._replay(conn, operation, client_request_id, payload, Run)
        if previous is not None:
            return previous
        from .ownership import assert_revision_owner
        assert_revision_owner(conn,task_id,revision_id,continuation_id)
        task = self._get(conn, task_id, Task)
        if task.current_revision_id != revision_id:
            raise Conflict("run must use current task revision")
        if plan_id is not None:
            from .planning import ValidatedPlan
            row = conn.execute("SELECT data FROM plans WHERE plan_id=?", (plan_id,)).fetchone()
            if row is None:
                raise NotFound(plan_id)
            plan = ValidatedPlan.model_validate_json(row[0])
            if plan.task_id != task_id or plan.revision_id != revision_id:
                raise Conflict("plan does not belong to this task revision")
        existing_runs = conn.execute("SELECT data FROM records WHERE kind='Run' AND task_id=?", (task_id,)).fetchall()
        if any(Run.model_validate_json(row[0]).status in {
                RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.WAITING_DECISION, RunStatus.RECOVERING
        } for row in existing_runs):
            raise Conflict("task already has an unfinished run")
        run = Run(run_id=uuid4().hex, task_id=task_id, revision_id=revision_id,
                  executor_version=executor_version, checkpoint_key=uuid4().hex,
                  status=RunStatus.QUEUED, version=1, created_at=datetime.now(timezone.utc), plan_id=plan_id)
        self._put(conn, run, "run.created")
        self._remember(conn, operation, client_request_id, payload, run)
        return run

    def transition(self, run_id: str, expected_version: int, status: RunStatus) -> Run:
        status = RunStatus(status)
        with self._connection(write=True) as conn:
            run = self._get(conn, run_id, Run)
            if run.version != expected_version or status not in TRANSITIONS.get(run.status, set()):
                raise Conflict("stale run or invalid transition")
            updated = run.model_copy(update={"status": status, "version": run.version + 1})
            self._put(conn, updated, "run." + status.value)
            return updated

    def _deadline(self, ttl_seconds: float) -> datetime:
        if not math.isfinite(ttl_seconds) or ttl_seconds <= 0:
            raise ValueError("lease ttl must be finite and positive")
        return self._now() + timedelta(seconds=ttl_seconds)

    def _now(self) -> datetime:
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("clock must return timezone-aware time")
        return now.astimezone(timezone.utc)

    def claim_run(self, run_id: str, owner: str, ttl_seconds: float) -> RunLease:
        if not owner.strip():
            raise ValueError("worker identity required")
        with self._connection(write=True) as conn:
            return self._claim_run(conn, run_id, owner, ttl_seconds)

    def _claim_run(self, conn, run_id: str, owner: str, ttl_seconds: float) -> RunLease:
        if not owner.strip():
            raise ValueError("worker identity required")
        run = self._get(conn, run_id, Run)
        from .ownership import effective_owned_grant
        effective_owned_grant(conn,run)
        task = self._get(conn, run.task_id, Task)
        if run.status != RunStatus.QUEUED or task.current_revision_id != run.revision_id:
            raise Conflict("run is not eligible for dispatch")
        from .change_impact import assert_prior_effects
        assert_prior_effects(conn,run.task_id,run.revision_id)
        old = conn.execute("SELECT token FROM run_leases WHERE run_id=?", (run_id,)).fetchone()
        lease = RunLease(run_id=run_id, owner=owner, token=old[0] + 1 if old else 1,
                         expires_at=self._deadline(ttl_seconds))
        conn.execute("INSERT INTO run_leases VALUES (?,?,?,?) ON CONFLICT(run_id) DO UPDATE SET owner=excluded.owner,token=excluded.token,expires_at=excluded.expires_at",
                     (run_id, owner, lease.token, lease.expires_at.isoformat()))
        self._put(conn, run.model_copy(update={"status": RunStatus.RUNNING, "version": run.version + 1}), "run.claimed")
        return lease

    def configure_run(self, run_id: str, config: ExecutionConfig) -> Run:
        with self._connection(write=True) as conn:
            return self._configure_run(conn, run_id, config)

    def _configure_run(self, conn, run_id: str, config: ExecutionConfig) -> Run:
        run = self._get(conn, run_id, Run)
        if run.execution_config is not None:
            if run.execution_config != config:
                raise Conflict("run execution configuration is immutable")
            return run
        if run.status != RunStatus.QUEUED:
            raise Conflict("only queued runs can be configured")
        updated = run.model_copy(update={"execution_config": config, "version": run.version + 1})
        self._put(conn, updated, "run.configured")
        return updated

    def _validate_lease(self, conn, lease: RunLease) -> Run:
        run = self._get(conn, lease.run_id, Run)
        row = conn.execute("SELECT owner,token,expires_at FROM run_leases WHERE run_id=?", (lease.run_id,)).fetchone()
        task = self._get(conn, run.task_id, Task)
        if (row is None or row[0] != lease.owner or row[1] != lease.token
                or datetime.fromisoformat(row[2]) <= self._now()
                or run.status != RunStatus.RUNNING or task.current_revision_id != run.revision_id):
            raise Conflict("lease expired, revoked, or task revision changed")
        from .change_impact import assert_prior_effects
        assert_prior_effects(conn,run.task_id,run.revision_id)
        return run

    def heartbeat(self, lease: RunLease, ttl_seconds: float) -> RunLease:
        with self._connection(write=True) as conn:
            self._validate_lease(conn, lease)
            renewed = lease.model_copy(update={"expires_at": self._deadline(ttl_seconds)})
            conn.execute("UPDATE run_leases SET expires_at=? WHERE run_id=?", (renewed.expires_at.isoformat(), lease.run_id))
            return renewed

    def finish_run(self, lease: RunLease, status: RunStatus) -> Run:
        status = RunStatus(status)
        if status not in (RunStatus.ENDED, RunStatus.FAILED):
            raise ValueError("worker may finish as ended or failed only")
        with self._connection(write=True) as conn:
            run = self._validate_lease(conn, lease)
            updated = run.model_copy(update={"status": status, "version": run.version + 1})
            self._put(conn, updated, "run." + status.value)
            return updated

    def stop_run(self, run_id: str) -> Run:
        with self._connection(write=True) as conn:
            run = self._get(conn, run_id, Run)
            if run.status in (RunStatus.ENDED, RunStatus.FAILED, RunStatus.STOPPED):
                return run
            updated = run.model_copy(update={"status": RunStatus.STOPPED, "version": run.version + 1})
            self._put(conn, updated, "run.stopped")
            return updated

    def recover_expired(self, run_id: str) -> Run:
        with self._connection(write=True) as conn:
            run = self._get(conn, run_id, Run)
            row = conn.execute("SELECT expires_at FROM run_leases WHERE run_id=?", (run_id,)).fetchone()
            if run.status != RunStatus.RUNNING or row is None or datetime.fromisoformat(row[0]) > self._now():
                raise Conflict("run has no expired running lease")
            updated = run.model_copy(update={"status": RunStatus.RECOVERING, "version": run.version + 1})
            self._put(conn, updated, "run.recovery_required")
            return updated

    def prepare_action(self, lease: RunLease, operation_key: str, tool: str, args: dict) -> Action:
        if not operation_key.strip() or not tool.strip():
            raise ValueError("operation and tool identity required")
        digest = hashlib.sha256(json.dumps(args, sort_keys=True, ensure_ascii=False,
            separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
        with self._connection(write=True) as conn:
            run = self._validate_lease(conn, lease)
            row = conn.execute("SELECT data FROM actions WHERE task_id=? AND revision_id=? AND operation_key=?",
                               (run.task_id, run.revision_id, operation_key)).fetchone()
            if row:
                previous = Action.model_validate_json(row[0])
                if previous.tool != tool or previous.args_digest != digest:
                    raise Conflict("operation identity reused with different parameters")
                if (previous.run_id == run.run_id and previous.state == "intent"
                        and previous.reservation_ref is None and previous.token != lease.token):
                    previous = previous.model_copy(update={"owner": lease.owner, "token": lease.token})
                    conn.execute("UPDATE actions SET data=? WHERE action_id=?", (previous.model_dump_json(), previous.action_id))
                    self._action_event(conn, previous)
                return previous
            action = Action(action_id=uuid4().hex, task_id=run.task_id, revision_id=run.revision_id,
                run_id=run.run_id, owner=lease.owner, token=lease.token, operation_key=operation_key,
                tool=tool, args_digest=digest, state="intent")
            conn.execute("INSERT INTO actions VALUES (?,?,?,?,?)", (action.action_id, action.task_id,
                         action.revision_id, operation_key, action.model_dump_json()))
            self._action_event(conn, action)
            return action

    @staticmethod
    def _action_event(conn, action: Action) -> None:
        conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                     (action.task_id, action.action_id, "action." + action.state, datetime.now(timezone.utc).isoformat()))

    @staticmethod
    def _get_action(conn, action_id: str) -> Action:
        row = conn.execute("SELECT data FROM actions WHERE action_id=?", (action_id,)).fetchone()
        if row is None:
            raise NotFound(action_id)
        return Action.model_validate_json(row[0])

    def get_action(self, action_id: str) -> Action:
        with self._connection() as conn:
            return self._get_action(conn, action_id)

    def run_actions(self, run_id: str) -> tuple[Action, ...]:
        with self._connection() as conn:
            run = self._get(conn, run_id, Run)
            return self._run_actions(conn, run)

    @staticmethod
    def _run_actions(conn, run: Run) -> tuple[Action, ...]:
        rows = conn.execute("SELECT data FROM actions WHERE task_id=? ORDER BY rowid", (run.task_id,)).fetchall()
        return tuple(action for row in rows if (action := Action.model_validate_json(row[0])).run_id == run.run_id)

    def record_merge_evidence(self, run_id: str, merge_id: str, evidence) -> None:
        """Keep what one merge did: parts, conflicts, and the rule that applied.

        Append-only: the first successful merge of a step keeps its evidence.
        """
        from .merge import MERGE_EVIDENCE_KIND, MergeEvidence

        payload = evidence if isinstance(evidence, MergeEvidence) else MergeEvidence.model_validate(evidence)
        with self._connection(write=True) as conn:
            run = self._get(conn, run_id, Run)
            conn.execute("INSERT OR IGNORE INTO records(id,kind,task_id,data) VALUES (?,?,?,?)",
                         (f"{run_id}:{merge_id}", MERGE_EVIDENCE_KIND, run.task_id, payload.model_dump_json()))

    def merge_evidence(self, run_id: str) -> tuple[dict, ...]:
        """The merge evidence of one run, in the order the merges happened."""
        from .merge import MERGE_EVIDENCE_KIND

        with self._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? AND id LIKE ? ORDER BY id",
                                (MERGE_EVIDENCE_KIND, f"{run_id}:%")).fetchall()
        return tuple(json.loads(row[0]) for row in rows)

    def save_step_correction(self, record) -> None:
        """记下这一步的参数纠正现场：改了几回、现在用哪份参数、为什么失败。

        一次运行停下来之后再恢复，要接着上回改到第几回接着改——所以这份
        现场是**可覆盖**的（同一个步骤只有一个当前现场）。
        """
        from .plan_correction import CORRECTION_KIND, StepArgumentCorrection

        payload = record if isinstance(record, StepArgumentCorrection) \
            else StepArgumentCorrection.model_validate(record)
        with self._connection(write=True) as conn:
            conn.execute("INSERT INTO records(id,kind,task_id,data) VALUES (?,?,?,?) "
                         "ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                         (payload.identity, CORRECTION_KIND, payload.task_id,
                          payload.model_dump_json()))

    def step_correction(self, run_id: str, step_id: str):
        """这一步的参数纠正现场；没有就返回 ``None``。"""
        from .plan_correction import CORRECTION_KIND, StepArgumentCorrection

        with self._connection() as conn:
            row = conn.execute("SELECT data FROM records WHERE id=? AND kind=?",
                               (f"{run_id}:{step_id}", CORRECTION_KIND)).fetchone()
        if row is None:
            return None
        return StepArgumentCorrection.model_validate_json(row[0])

    def block_run(self, lease: RunLease, status: RunStatus, problem: RunProblem) -> Run:
        if status not in (RunStatus.RECOVERING, RunStatus.WAITING_DECISION):
            raise ValueError("explicit waiting or recovery status required")
        with self._connection(write=True) as conn:
            run = self._get(conn, lease.run_id, Run)
            row = conn.execute("SELECT owner,token FROM run_leases WHERE run_id=?", (lease.run_id,)).fetchone()
            if row is None or (row[0], row[1]) != (lease.owner, lease.token) or run.status != RunStatus.RUNNING:
                raise Conflict("problem report no longer owns the run")
            if problem.business_decision is not None:
                action=self._get_action(conn,problem.decision_action_id)
                if (status!=RunStatus.WAITING_DECISION or action.run_id!=run.run_id or action.tool!="summarize_sales_csv"
                        or action.state!="failed" or not action.receipt_ref or not action.receipt_digest):
                    raise Conflict("business question requires its actual failed native read")
            updated = run.model_copy(update={"status": status, "problem": problem, "version": run.version + 1})
            self._put(conn, updated, "run." + status.value)
            return updated

    def replay_recovery(self, run_id: str, expected_version: int, request_key: str, preauth_id: str) -> RecoveryTicket | None:
        with self._connection() as conn:
            return self._replay(conn, "recover_run:" + run_id, request_key,
                                json.dumps([expected_version, preauth_id]), RecoveryTicket)

    def claim_recovery(self, run_id: str, expected_version: int, request_key: str, preauth_id: str,
                        owner: str, ttl_seconds: float) -> tuple[RecoveryTicket, RunLease | None]:
        with self._connection(write=True) as conn:
            return self._claim_recovery(conn, run_id, expected_version, request_key, preauth_id, owner, ttl_seconds)

    def _claim_recovery(self, conn, run_id: str, expected_version: int, request_key: str, preauth_id: str,
                         owner: str, ttl_seconds: float) -> tuple[RecoveryTicket, RunLease | None]:
        if not all(value.strip() for value in (request_key, preauth_id, owner)):
            raise ValueError("recovery request, authorization and owner are required")
        payload = json.dumps([expected_version, preauth_id])
        operation = "recover_run:" + run_id
        replay = self._replay(conn, operation, request_key, payload, RecoveryTicket)
        if replay:
            return replay, None
        run = self._recovery_run(conn,run_id,expected_version)
        from .ownership import effective_owned_grant
        owned_grant=effective_owned_grant(conn,run)
        if owned_grant is not None and preauth_id!=owned_grant:
            raise Conflict("owned_recovery_grant_differs_from_continuation")
        row = conn.execute("SELECT token FROM run_leases WHERE run_id=?", (run_id,)).fetchone()
        lease = RunLease(run_id=run_id, owner=owner, token=row[0] + 1 if row else 1,
                         expires_at=self._deadline(ttl_seconds))
        conn.execute("INSERT INTO run_leases VALUES (?,?,?,?) ON CONFLICT(run_id) DO UPDATE SET owner=excluded.owner,token=excluded.token,expires_at=excluded.expires_at",
                     (run_id, owner, lease.token, lease.expires_at.isoformat()))
        self._put(conn, run.model_copy(update={"status": RunStatus.RUNNING, "version": run.version + 1, "problem": None}), "run.recovery_claimed")
        ticket = RecoveryTicket(recovery_id=uuid4().hex, run_id=run_id, lease_token=lease.token, preauth_id=preauth_id)
        self._remember(conn, operation, request_key, payload, ticket)
        return ticket, lease

    def _recovery_run(self,conn,run_id,expected_version):
        run = self._get(conn, run_id, Run)
        task = self._get(conn, run.task_id, Task)
        old_lease = conn.execute("SELECT expires_at FROM run_leases WHERE run_id=?", (run_id,)).fetchone()
        expired_running = (run.status == RunStatus.RUNNING and old_lease is not None
                           and datetime.fromisoformat(old_lease[0]) <= self._now())
        if (run.executor_version != "plan-v1" or run.execution_config is None or run.plan_id is None
                or run.version != expected_version or task.current_revision_id != run.revision_id
                or (run.status not in (RunStatus.QUEUED, RunStatus.RECOVERING, RunStatus.WAITING_DECISION) and not expired_running)):
            raise Conflict("run is not eligible for recovery")
        if run.problem is not None and run.problem.business_decision is not None:
            raise Conflict("business decision requires a revised task/source and new plan, not more authorization")
        for action in self._run_actions(conn, run):
            if not ((action.state == "intent" and action.reservation_ref is None)
                    or (action.state == "succeeded" and action.receipt_digest and action.reservation_ref)):
                # 只读能力的「已知失败」：确定什么都没发生（没写文件、没改状态），
                # 不用人核对——恢复时接着让模型改参数重调（纠正现场落库）。
                if not self._known_read_failure(conn, action):
                    raise Conflict("action requires reconciliation before recovery")
        return run

    def _known_read_failure(self, conn, action) -> bool:
        """这次失败是不是「已知失败」（只读能力本体报错，确定什么都没发生）。"""
        from ..capabilities import default_registry, read_only_capabilities, task_scope
        from ..execution.tools import known_failure_of

        try:
            task = self._get(conn, action.task_id, Task)
        except NotFound:
            return False
        registry = default_registry(scope=task_scope(self, action.task_id), store=self,
                                    task_id=action.task_id)
        if action.tool not in read_only_capabilities(registry):
            return False
        return known_failure_of(self, action, read_only=True) is not None

    def _approve_recovery(self,conn,run_id,expected_version,continuation_id):
        from .ownership import find_owner_in
        parent=find_owner_in(conn,"run",run_id)
        if parent is None or parent.continuation_id!=continuation_id or parent.disposition!="needs_decision":
            raise Conflict("recovery_approval_requires_original_parent_decision")
        run=self._recovery_run(conn,run_id,expected_version)
        status=RunStatus.QUEUED if run.status==RunStatus.QUEUED else RunStatus.RECOVERING
        updated=run.model_copy(update={"status":status,"problem":None,"version":run.version+1})
        self._put(conn,updated,"run.recovery_authorized")
        return updated

    def bind_reservation(self, action_id: str, lease: RunLease, reservation_ref: str) -> Action:
        if not reservation_ref:
            raise ValueError("reservation identity required")
        with self._connection(write=True) as conn:
            self._validate_lease(conn, lease)
            action = self._get_action(conn, action_id)
            if ((action.run_id, action.owner, action.token) != (lease.run_id, lease.owner, lease.token)
                    or action.state != "intent" or action.reservation_ref is not None):
                raise Conflict("action already reserved or not owned")
            updated = action.model_copy(update={"reservation_ref": reservation_ref})
            conn.execute("UPDATE actions SET data=? WHERE action_id=?", (updated.model_dump_json(), action_id))
            return updated

    def dispatch_action(self, action_id: str, lease: RunLease) -> Action:
        """Record dispatch intent; the caller must independently enforce authorization."""
        with self._connection(write=True) as conn:
            self._validate_lease(conn, lease)
            action = self._get_action(conn, action_id)
            if ((action.run_id, action.owner, action.token) != (lease.run_id, lease.owner, lease.token)
                    or action.state != "intent"):
                raise Conflict("action cannot be dispatched again")
            updated = action.model_copy(update={"state": "dispatched"})
            conn.execute("UPDATE actions SET data=? WHERE action_id=?", (updated.model_dump_json(), action_id))
            self._action_event(conn, updated)
            return updated

    def record_receipt(self, action_id: str, lease: RunLease, state: str, receipt_ref: str,
                       receipt_digest: str | None = None) -> Action:
        if state not in ("succeeded", "failed", "unknown") or not receipt_ref.strip():
            raise ValueError("explicit outcome and receipt reference required")
        with self._connection(write=True) as conn:
            action = self._get_action(conn, action_id)
            if ((action.run_id, action.owner, action.token) == (lease.run_id, lease.owner, lease.token)
                    and action.state == state and action.receipt_ref == receipt_ref and action.receipt_digest == receipt_digest):
                return action
            # Even an expired/stopped worker may report an effect already dispatched.
            if ((action.run_id, action.owner, action.token) != (lease.run_id, lease.owner, lease.token)
                    or action.state not in ("dispatched", "unknown")):
                raise Conflict("receipt does not belong to pending dispatch")
            updated = Action.model_validate({**action.model_dump(), "state": state, "receipt_ref": receipt_ref,
                                              "receipt_digest": receipt_digest})
            conn.execute("UPDATE actions SET data=? WHERE action_id=?", (updated.model_dump_json(), action_id))
            self._action_event(conn, updated)
            return updated

    def events(self, task_id: str) -> list[TaskEvent]:
        with self._connection() as conn:
            self._get(conn, task_id, Task)
            rows = conn.execute("SELECT sequence,task_id,object_id,kind,created_at FROM events WHERE task_id=? ORDER BY sequence", (task_id,)).fetchall()
            return [TaskEvent(**dict(zip(TaskEvent.model_fields, row))) for row in rows]

    def snapshot(self, destination: Path) -> None:
        destination = Path(destination)
        with destination.open("xb"):
            pass
        try:
            with self._connection() as source:
                target = sqlite3.connect(destination)
                try:
                    source.backup(target)
                finally:
                    target.close()
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
