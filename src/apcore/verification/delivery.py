"""Versioned delivery evidence and human acceptance, independent of Run completion."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from uuid import uuid4
from typing import Literal

from pydantic import Field

from ..tasks.models import Record, RunStatus, Task
from ..tasks.store import Conflict, TaskStore
from .artifacts import ArtifactSnapshot, CheckResult, Criterion, capture, check
from ..criteria import ArtifactRequirement, SemanticReview, IsolatedProjectCheck, criterion_inputs
from ..execution.file_access import FileAccessDenied


class DeliverySpec(Record):
    path: str
    criteria: tuple[Criterion, ...] = Field(min_length=1)


class CreateDeliveryRequest(Record):
    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    specs: tuple[DeliverySpec, ...] = Field(min_length=1)


class Delivery(Record):
    delivery_id: str
    task_id: str
    revision_id: str
    run_id: str
    artifacts: tuple[ArtifactSnapshot, ...] = Field(min_length=1)
    specs: tuple[DeliverySpec, ...] = Field(min_length=1)
    checks: tuple[CheckResult, ...] = Field(min_length=1)
    requirements: tuple[str, ...] = Field(min_length=1)
    manifest_digest: str
    check_basis: Literal["revision_bound", "caller_configured"] = "caller_configured"


class Acceptance(Record):
    decision_id: str
    delivery_id: str
    actor: str
    decision: Literal["accepted", "accepted_with_limits"]
    note: str
    created_at: datetime


def create_delivery(store: TaskStore, run_id: str, workspace: Path, specs: tuple[DeliverySpec, ...],
                    *, client_request_id: str | None = None) -> Delivery:
    operation = "create_delivery:" + run_id
    payload = json.dumps([s.model_dump(mode="json") for s in specs], sort_keys=True)
    with store._connection() as conn:
        previous = store._replay(conn, operation, client_request_id, payload, Delivery)
        if previous is not None:
            return previous
    run = store.get_run(run_id)
    from ..tasks.planning_context import is_context_run
    if is_context_run(store,run):
        raise Conflict("context_read_not_delivery")
    if run.status != RunStatus.ENDED or not specs:
        raise Conflict("ended run and explicit artifact criteria required")
    ids = [criterion.id for spec in specs for criterion in spec.criteria]
    revision = store.get_revision(run.revision_id)
    required_ids = {f"criterion-{n}" for n in range(1, len(revision.criteria) + 1)}
    if len(ids) != len(set(ids)) or set(ids) != required_ids:
        raise ValueError("delivery must check every revision criterion exactly once")
    basis = "caller_configured"
    if revision.required_checks:
        expected = {item.criterion.id: item for item in revision.required_checks}
        supplied = {criterion.id: ArtifactRequirement(path=spec.path,criterion=criterion)
                    for spec in specs for criterion in spec.criteria}
        if supplied != expected:
            raise ValueError("delivery checks must match the predefined revision methods and targets")
        basis = "revision_bound"
    try:
        artifacts = tuple(capture(workspace, spec.path) for spec in specs)
    except FileAccessDenied:
        raise
    except (OSError, ValueError) as exc:
        raise Conflict("delivery artifact unavailable or outside workspace") from exc
    from .review_evidence import semantic_check
    from .code_evidence import code_check
    checks = tuple(semantic_check(store,run_id,workspace,artifact,criterion) if isinstance(criterion,SemanticReview)
        else (code_check(store,run_id,workspace,artifact,criterion) if isinstance(criterion,IsolatedProjectCheck)
              else check(workspace,artifact,criterion)) for spec,artifact in zip(specs,artifacts) for criterion in spec.criteria)
    manifest_data = {"artifacts":[a.model_dump(mode="json") for a in artifacts],
                          "specs":[s.model_dump(mode="json") for s in specs],
                          "checks":[c.model_dump(mode="json",exclude=({"semantic_evidence"} if c.semantic_evidence is None else set()) | ({"input_artifacts"} if not c.input_artifacts else set())) for c in checks],
                          "requirements":revision.criteria}
    if basis == "revision_bound":
        manifest_data["check_basis"] = basis
    manifest = json.dumps(manifest_data, sort_keys=True)
    delivery = Delivery(delivery_id=uuid4().hex, task_id=run.task_id, revision_id=run.revision_id,
        run_id=run_id, artifacts=artifacts, specs=specs, checks=checks,
        requirements=revision.criteria, manifest_digest=hashlib.sha256(manifest.encode()).hexdigest(), check_basis=basis)
    with store._connection(write=True) as conn:
        previous = store._replay(conn, operation, client_request_id, payload, Delivery)
        if previous is not None:
            return previous
        task = store._get(conn, run.task_id, Task)
        if task.current_revision_id != run.revision_id:
            raise Conflict("task requirements changed")
        conn.execute("INSERT INTO deliveries VALUES (?,?,?)", (delivery.delivery_id, delivery.task_id, delivery.model_dump_json()))
        conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                     (delivery.task_id, delivery.delivery_id, "delivery.created", datetime.now(timezone.utc).isoformat()))
        store._remember(conn, operation, client_request_id, payload, delivery)
    return delivery


def get_delivery(store: TaskStore, delivery_id: str) -> Delivery:
    from ..tasks.store import NotFound
    with store._connection() as conn:
        row = conn.execute("SELECT data FROM deliveries WHERE delivery_id=?", (delivery_id,)).fetchone()
        if row is None:
            raise NotFound(delivery_id)
        return Delivery.model_validate_json(row[0])


def list_deliveries(store: TaskStore, run_id: str) -> tuple[Delivery, ...]:
    run = store.get_run(run_id)
    with store._connection() as conn:
        rows = conn.execute("SELECT data FROM deliveries WHERE task_id=? AND json_extract(data,'$.run_id')=? ORDER BY rowid DESC LIMIT 50",
                            (run.task_id, run_id)).fetchall()
        return tuple(Delivery.model_validate_json(row[0]) for row in rows)


def get_acceptance(store: TaskStore, delivery_id: str) -> Acceptance | None:
    get_delivery(store, delivery_id)
    with store._connection() as conn:
        row = conn.execute("SELECT data FROM delivery_acceptances WHERE delivery_id=?", (delivery_id,)).fetchone()
        return Acceptance.model_validate_json(row[0]) if row else None


def accept_delivery(store: TaskStore, delivery_id: str, expected_manifest: str, workspace: Path,
                    actor: str, *, accept_with_limits: bool = False, note: str = "") -> Acceptance:
    from ..tasks.models import Task
    if not actor.strip() or (accept_with_limits and not note.strip()):
        raise ValueError("actor and explicit limitation note required")
    delivery = get_delivery(store, delivery_id)
    if delivery.manifest_digest != expected_manifest:
        raise Conflict("delivery version changed")
    for artifact in delivery.artifacts:
        try:
            current = capture(workspace, artifact.path)
        except FileAccessDenied:
            raise
        except (OSError, ValueError) as exc:
            raise Conflict("delivery artifact unavailable") from exc
        if current.digest != artifact.digest:
            raise Conflict("delivery artifact changed; reverify before acceptance")
    for spec in delivery.specs:
        for criterion in spec.criteria:
            for path,expected_digest in criterion_inputs(criterion):
                if expected_digest is None:
                    # Generated regression tests are bound to the actual checked
                    # version, rather than a hash guessed before implementation.
                    evidence=next((item for item in delivery.checks if item.criterion_id==criterion.id),None)
                    versions=[item.digest for item in evidence.input_artifacts if item.path==path] if evidence else []
                    if len(versions)!=1:
                        raise Conflict("delivery dynamic input has no checked version")
                    expected_digest=versions[0]
                try:
                    current=capture(workspace,path)
                except FileAccessDenied:
                    raise
                except (OSError,ValueError) as exc:
                    raise Conflict("delivery input unavailable") from exc
                if current.digest!=expected_digest:
                    raise Conflict("delivery input changed; revise and reverify before acceptance")
    for spec in delivery.specs:
        for criterion in spec.criteria:
            if isinstance(criterion,IsolatedProjectCheck):
                old=next(item for item in delivery.checks if item.criterion_id==criterion.id)
                if old.verdict in {"passed","failed"}:
                    from .code_evidence import code_check
                    artifact=next(item for item in delivery.artifacts if item.path==spec.path)
                    current=code_check(store,delivery.run_id,workspace,artifact,criterion)
                    if current.verdict!=old.verdict or current.code_evidence!=old.code_evidence:
                        raise Conflict("delivery isolated evidence unavailable or changed; reverify before acceptance")
    if not accept_with_limits and any(c.verdict != "passed" for c in delivery.checks):
        raise Conflict("delivery has failed or unknown checks")
    decision = "accepted_with_limits" if accept_with_limits else "accepted"
    acceptance = Acceptance(decision_id=uuid4().hex, delivery_id=delivery_id, actor=actor,
                            decision=decision, note=note, created_at=datetime.now(timezone.utc))
    with store._connection(write=True) as conn:
        task = store._get(conn, delivery.task_id, Task)
        if task.current_revision_id != delivery.revision_id:
            raise Conflict("delivery requirements are no longer current")
        old = conn.execute("SELECT data FROM delivery_acceptances WHERE delivery_id=?", (delivery_id,)).fetchone()
        if old:
            existing = Acceptance.model_validate_json(old[0])
            if (existing.actor, existing.decision, existing.note) != (actor, decision, note):
                raise Conflict("delivery already has a different acceptance")
            return existing
        conn.execute("INSERT INTO delivery_acceptances VALUES (?,?)", (delivery_id, acceptance.model_dump_json()))
        conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                     (delivery.task_id, acceptance.decision_id, "delivery." + decision, acceptance.created_at.isoformat()))
    return acceptance
