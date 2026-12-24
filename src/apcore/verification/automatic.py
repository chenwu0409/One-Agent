"""Deterministic revision-bound checks, independent of execution and acceptance."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import model_validator

from .. import cancel, preauth, projects
from ..execution.file_access import FileAccessDenied
from ..execution.tools import authorization_scope, known_failure_of
from ..records import Record
from ..settings import get_settings
from ..tasks.models import Run, RunStatus, Task
from ..tasks.store import Conflict, TaskStore
from .delivery import DeliverySpec, create_delivery


Reason = Literal["predefined_checks_recorded", "verification_methods_missing", "execution_not_ended",
    "stop_requested", "context_read_not_delivery", "requirements_changed", "project_unavailable", "project_workspace_changed",
    "action_reconciliation_required", "receipt_unavailable", "receipt_changed", "receipt_invalid",
    "reservation_reconciliation_required", "control_unavailable", "file_path_denied", "artifact_unavailable"]


class AutomaticVerification(Record):
    verification_id: str
    schema_version: Literal[1] = 1
    run_id: str
    task_id: str
    revision_id: str
    status: Literal["recorded", "blocked", "not_configured"]
    delivery_id: str | None = None
    verdict: Literal["passed", "failed", "unknown", "stale"] | None = None
    reason_code: Reason
    created_at: datetime
    evidence_basis: str | None = None
    review_job_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def consistent_result(self):
        if self.status == "recorded":
            if not self.delivery_id or self.verdict is None or self.reason_code != "predefined_checks_recorded":
                raise ValueError("recorded verification requires actual delivery and verdict")
        elif self.delivery_id is not None or self.verdict is not None:
            raise ValueError("unrecorded verification cannot claim delivery or verdict")
        if (self.status == "not_configured") != (self.reason_code == "verification_methods_missing"):
            raise ValueError("missing methods must remain not configured")
        return self


class VerificationHead(Record):
    head_id: str
    run_id: str
    task_id: str
    basis: str


def _select_head(store, conn, run, basis):
    identity = "verification-head:"+run.run_id
    row = conn.execute("SELECT data FROM records WHERE id=? AND kind='VerificationHead'",(identity,)).fetchone()
    if row is None and basis == "v1":
        return  # Preserve the legacy deterministic replay path and its events.
    if row is not None:
        previous = VerificationHead.model_validate_json(row[0])
        if (previous.run_id,previous.task_id) != (run.run_id,run.task_id):
            raise Conflict("verification head belongs to another run")
        if previous.basis == basis:
            return
    head = VerificationHead(head_id=identity,run_id=run.run_id,task_id=run.task_id,basis=basis)
    conn.execute("INSERT INTO records VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                 (identity,"VerificationHead",run.task_id,head.model_dump_json()))
    conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                 (run.task_id,run.run_id,"verification.evidence_selected",store._now().isoformat()))


def _operation(run_id):
    return "automatic_verification:" + run_id


def _context(store):
    if store.path != get_settings().task_db_path.resolve():
        raise ValueError("verification store is outside current tenant context")


def get_automatic_verification(store: TaskStore, run_id: str) -> AutomaticVerification | None:
    _context(store)
    with store._connection() as conn:
        run = store._get(conn, run_id, Run)
        row = conn.execute("SELECT data FROM records WHERE id=? AND kind='VerificationHead'",
                           ("verification-head:"+run_id,)).fetchone()
        if row is None:
            return store._replay(conn, _operation(run_id), "v1", "{}", AutomaticVerification)
        head = VerificationHead.model_validate_json(row[0])
        if (head.run_id,head.task_id) != (run_id,run.task_id):
            raise Conflict("verification head belongs to another run")
        result = store._replay(conn,_operation(run_id),head.basis,"{}",AutomaticVerification)
        if result is None or result.run_id != run_id or result.task_id != run.task_id:
            raise Conflict("verification head has no immutable result")
        return result


def _state_reason(run, task, store=None):
    from ..tasks.planning_context import is_context_run
    if run.executor_version=="context-read-v1" or (store is not None and is_context_run(store,run)):
        return "context_read_not_delivery"
    if getattr(run,"interrupted",False) and task.current_revision_id != run.revision_id:
        # 因改目标停在半路（契约 v46 第四十五节）：这是"要求变了"，
        # 不是"主人叫停"——两句话不能混成一句。
        return "requirements_changed"
    if cancel.stop_requested(run.run_id) or cancel.stop_requested(run.task_id) or run.status == RunStatus.STOPPED:
        return "stop_requested"
    if task.current_revision_id != run.revision_id:
        return "requirements_changed"
    if run.status != RunStatus.ENDED:
        return "execution_not_ended"
    return None


def _workspace(run, task):
    project = projects.get_project(task.project_id) if task.project_id else None
    if project is None:
        return None, "project_unavailable"
    from ..workbench.artifacts import workspace_root

    root = workspace_root(project)
    if root is None or not root.is_dir():
        return None, "project_unavailable"
    if run.execution_config is not None and root.resolve() != Path(run.execution_config.workspace).resolve():
        return None, "project_workspace_changed"
    return root, None


def _read_only_tools(store, run_id) -> frozenset[str]:
    """这次运行里**目录自己声明没有副作用**的能力。"""
    from ..capabilities import default_registry, read_only_capabilities, task_scope

    run = store.get_run(run_id)
    registry = default_registry(scope=task_scope(store, run.task_id), store=store,
                                task_id=run.task_id)
    return read_only_capabilities(registry)


def _action_reason(store, run_id):
    actions = store.run_actions(run_id)
    if not actions:
        return None
    read_only = _read_only_tools(store, run_id)
    reservations = {str(r.get("id")): r for grant in preauth.list_preauths(include_revoked=True)
                    for r in grant.reservations if r.get("preauth_id") == grant.id}
    for action in actions:
        if action.state != "succeeded":
            # 只读能力的「已知失败」：确定什么都没发生（没写文件、没改状态），
            # 不影响交付证据——它不该把这次交付拖进「要人核对」。
            if action.tool in read_only and known_failure_of(store, action, read_only=True):
                continue
            return "action_reconciliation_required"
        expected = (store.path.parent / "receipts" / (action.action_id + ".json")).resolve()
        if not action.receipt_ref or Path(action.receipt_ref).resolve() != expected or not action.receipt_digest:
            return "receipt_unavailable"
        try:
            raw = expected.read_bytes()
        except OSError:
            return "receipt_unavailable"
        if hashlib.sha256(raw).hexdigest() != action.receipt_digest:
            return "receipt_changed"
        try:
            receipt = json.loads(raw)
        except (ValueError, UnicodeError):
            return "receipt_invalid"
        if not isinstance(receipt, dict) or receipt.get("action_id") != action.action_id or "output" not in receipt:
            return "receipt_invalid"
        reservation = reservations.get(action.reservation_ref)
        if (not reservation or reservation.get("state") != preauth.SETTLED
                or reservation.get("outcome") != "succeeded" or reservation.get("action") != authorization_scope(action)):
            return "reservation_reconciliation_required"
    return None


def verify_predefined_delivery(store: TaskStore, run_id: str) -> AutomaticVerification:
    _context(store)
    run = store.get_run(run_id)
    task = store.get_task(run.task_id)
    # Calling early is a caller error, not a durable result that would poison a later ended Run.
    if run.status != RunStatus.ENDED:
        raise Conflict("automatic verification requires ended execution")
    from .review_evidence import verification_basis
    basis, review_job_ids = verification_basis(store,run)
    with store._connection() as conn:
        previous = store._replay(conn,_operation(run_id),basis,"{}",AutomaticVerification)
    if previous is not None:
        latest_basis, _ = verification_basis(store,run)
        if latest_basis != basis:
            raise Conflict("verification evidence changed during cached selection; retry with current facts")
        if basis != "v1":
            with store._connection(write=True) as conn:
                _select_head(store,conn,run,basis)
        return previous
    delivery = None
    root = None
    try:
        reason = _state_reason(run, task, store)
        revision = store.get_revision(run.revision_id)
        if reason is None and not revision.required_checks:
            reason = "verification_methods_missing"
        if reason is None:
            root, reason = _workspace(run, task)
        if reason is None:
            reason = _action_reason(store, run_id)
        if reason is None:
            grouped = {}
            for item in revision.required_checks:
                grouped.setdefault(item.path, []).append(item.criterion)
            specs = tuple(DeliverySpec(path=path, criteria=tuple(criteria)) for path, criteria in grouped.items())
            delivery = create_delivery(store, run_id, root, specs,
                                       client_request_id="automatic-verification:" + basis + ":" + run_id)
    except FileAccessDenied:
        reason = "file_path_denied"
    except Conflict:
        reason = "artifact_unavailable"
    except (OSError, preauth.PreAuthError):
        reason = "control_unavailable"
    # Evidence may arrive while files are being checked. Do not publish that
    # result under an earlier basis; its real Delivery remains independently auditable.
    latest_basis, latest_jobs = verification_basis(store,run)
    if latest_basis != basis:
        current_reason = _state_reason(store.get_run(run_id),store.get_task(run.task_id),store)
        if current_reason is None:
            raise Conflict("verification evidence changed during capture; retry with current facts")
        # A superseding task/stop decision is a known block, never a success
        # recorded under the older material's identity.
        basis,review_job_ids,reason,delivery = latest_basis,latest_jobs,current_reason,None
    with store._connection(write=True) as conn:
        previous = store._replay(conn, _operation(run_id), basis, "{}", AutomaticVerification)
        if previous is not None:
            _select_head(store,conn,run,basis)
            return previous
        current = store._get(conn, run_id, Run)
        current_task = store._get(conn, run.task_id, Task)
        state_reason = _state_reason(current, current_task, store)
        if state_reason is not None:
            reason = state_reason
        if delivery is not None and reason is None:
            # Re-read project configuration after the artifact read; no filesystem/DB atomicity claim.
            latest_root, reason = _workspace(current, current_task)
            if reason is None and latest_root != root:
                reason = "project_workspace_changed"
        verdict = None
        if delivery is not None and reason is None:
            verdicts = {check.verdict for check in delivery.checks}
            verdict = next(value for value in ("failed", "stale", "unknown", "passed") if value in verdicts)
        result = AutomaticVerification(verification_id=uuid4().hex, run_id=run_id, task_id=run.task_id,
            revision_id=run.revision_id, status="recorded" if verdict else
                ("not_configured" if reason == "verification_methods_missing" else "blocked"),
            delivery_id=delivery.delivery_id if verdict else None, verdict=verdict,
            reason_code="predefined_checks_recorded" if verdict else reason, created_at=store._now(),
            evidence_basis=basis if basis != "v1" else None,review_job_ids=review_job_ids)
        store._remember(conn, _operation(run_id), basis, "{}", result)
        _select_head(store,conn,run,basis)
        conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
            (run.task_id, result.verification_id, "verification.automatic." + result.status, result.created_at.isoformat()))
    _record_knowledge_validations(store, run_id)
    return result


def _record_knowledge_validations(store, run_id: str) -> None:
    """交付检查有结论之后，为这次试用过的候选补记验证读数（阶段二）。

    读数由产品自己按交付检查结果算，不采信任何人的自述。
    补记失败**不掀掉交付结论**：读数是知识层的账，交付成不成立是另一件事。
    """
    from ..knowledge.validations import record_validations_for_run

    try:
        record_validations_for_run(store, run_id)
    except Exception:  # noqa: BLE001 读数补记失败不改变交付判定
        return
