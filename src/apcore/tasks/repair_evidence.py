"""Read actual failed evidence for planning; never grant execution or rewrite checks."""
import hashlib
from pathlib import Path, PurePosixPath

from .. import cancel, projects
from ..records import Record
from ..settings import get_settings
from ..verification.artifacts import ArtifactSnapshot, CheckResult, capture
from ..verification.automatic import _action_reason
from ..verification.delivery import get_delivery
from .models import RunStatus
from .planning import LiteralInput, PlanProposal, ValidatedPlan
from .store import Conflict, TaskStore


class RepairEvidence(Record):
    source_delivery_id: str
    manifest_digest: str
    run_id: str
    task_id: str
    revision_id: str
    failures: tuple[CheckResult, ...]
    artifacts: tuple[ArtifactSnapshot, ...]
    prior_plan: ValidatedPlan | None


def load_repair_evidence(store: TaskStore, task_id: str, revision_id: str, delivery_id: str) -> RepairEvidence:
    if store.path != get_settings().task_db_path.resolve():
        raise ValueError("repair store is outside current tenant context")
    delivery = get_delivery(store, delivery_id)
    task = store.get_task(task_id)
    if (task.current_revision_id != revision_id or delivery.task_id != task_id or delivery.revision_id != revision_id):
        raise Conflict("repair evidence does not belong to current task requirements")
    run = store.get_run(delivery.run_id)
    if run.status != RunStatus.ENDED or cancel.stop_requested(run.run_id) or cancel.stop_requested(task_id):
        raise Conflict("repair source execution is not eligible")
    project = projects.get_project(task.project_id) if task.project_id else None
    from ..workbench.artifacts import workspace_root
    root = workspace_root(project, create=True)
    if root is None:
        raise Conflict("repair project is unavailable")
    if run.execution_config and root != Path(run.execution_config.workspace).resolve():
        raise Conflict("repair project workspace changed")
    if delivery.check_basis != "revision_bound" or not store.get_revision(revision_id).required_checks:
        raise Conflict("repair requires task-bound verification methods")
    failures = tuple(check for check in delivery.checks if check.verdict == "failed")
    if not failures:
        raise Conflict("repair requires actual failed checks, not an unknown result")
    if _action_reason(store, run.run_id) is not None:
        raise Conflict("repair source actions require reconciliation")
    for artifact in delivery.artifacts:
        try:
            actual = capture(root, artifact.path)
        except OSError as exc:
            raise Conflict("repair evidence artifact is unavailable") from exc
        if (actual.digest, actual.size_bytes) != (artifact.digest, artifact.size_bytes):
            raise Conflict("repair evidence artifact changed; reverify before planning")
    return RepairEvidence(source_delivery_id=delivery_id, manifest_digest=delivery.manifest_digest,
        run_id=run.run_id, task_id=task_id, revision_id=revision_id, failures=failures,
        artifacts=delivery.artifacts, prior_plan=store.get_plan(run.plan_id) if run.plan_id else None)


def validate_repair_proposal(proposal: PlanProposal, evidence: RepairEvidence) -> None:
    basis = proposal.repair
    if (basis is None or basis.source_delivery_id != evidence.source_delivery_id
            or set(basis.failed_criterion_ids) != {item.criterion_id for item in evidence.failures}):
        raise ValueError("repair proposal must address the actual failed checks and source delivery")
    failed_artifact_ids = {item.artifact_id for item in evidence.failures}
    failed_artifacts = {item.path: item for item in evidence.artifacts if item.artifact_id in failed_artifact_ids}
    for step in proposal.steps:
        if step.capability != "write_file" or step.capability_version != "v1":
            continue
        path, content = step.inputs.get("path"), step.inputs.get("content")
        if not isinstance(path, LiteralInput) or not isinstance(content, LiteralInput):
            continue
        if not isinstance(path.value, str) or not isinstance(content.value, str):
            continue
        target = PurePosixPath(path.value.replace("\\", "/"))
        if target.is_absolute() or ".." in target.parts or ":" in path.value:
            continue
        artifact = failed_artifacts.get(target.as_posix())
        # Match native write_file's exact UTF-8 bytes, without platform newline translation.
        actual_bytes = content.value.encode("utf-8")
        if artifact and hashlib.sha256(actual_bytes).hexdigest() != artifact.digest:
            return
    raise ValueError("repair proposal must change actual content of a failed artifact")
