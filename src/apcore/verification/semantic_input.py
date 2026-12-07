"""Read independent review material from authoritative task and artifact facts."""
import hashlib
from uuid import uuid4
from pathlib import Path

from .. import cancel
from ..criteria import SemanticReview
from ..settings import get_settings
from ..tasks.models import RunStatus
from ..tasks.store import Conflict, TaskStore
from .artifacts import ArtifactSnapshot, _path
from .automatic import _workspace, _action_reason
from .semantic_models import ReviewInput


def load_review_input(store: TaskStore, run_id: str, criterion_id: str) -> tuple[Path, ReviewInput]:
    if store.path != get_settings().task_db_path.resolve():
        raise ValueError("review store is outside current tenant context")
    run = store.get_run(run_id)
    from ..tasks.planning_context import is_context_run
    if is_context_run(store,run):
        raise Conflict("context_read_not_delivery")
    task = store.get_task(run.task_id)
    if (run.status != RunStatus.ENDED or task.current_revision_id != run.revision_id or
            cancel.stop_requested(run_id) or cancel.stop_requested(run.task_id)):
        raise Conflict("review requires current, ended and unstopped execution")
    root, reason = _workspace(run, task)
    if reason:
        raise Conflict(reason)
    if _action_reason(store, run_id) is not None:
        raise Conflict("review requires known execution receipts and reservations")
    revision = store.get_revision(run.revision_id)
    requirement = next((item for item in revision.required_checks if item.criterion.id == criterion_id), None)
    if requirement is None or not isinstance(requirement.criterion, SemanticReview):
        raise Conflict("review requires the predefined semantic method")
    method = requirement.criterion
    target = _path(root, requirement.path)
    try:
        with target.open("rb") as source:
            raw = source.read(65537)
        if len(raw) > 65536:
            raise Conflict("review artifact exceeds its complete-input limit")
        text = raw.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise Conflict("review artifact cannot be read completely as UTF-8") from exc
    artifact = ArtifactSnapshot(artifact_id=uuid4().hex, path=target.relative_to(root).as_posix(),
        digest=hashlib.sha256(raw).hexdigest(), size_bytes=len(raw))
    number = int(criterion_id.removeprefix("criterion-")) - 1
    inputs = ReviewInput(task_id=run.task_id,revision_id=run.revision_id,run_id=run_id,
        request_text=revision.request_text,objective=revision.objective,constraints=revision.constraints,
        non_goals=revision.non_goals,assumptions=revision.assumptions,requirement_text=revision.criteria[number],
        method=method, artifact=artifact,artifact_text=text,
        sources=tuple(source for source in revision.source_refs if source.source_id in method.source_ids))
    # Return only a current snapshot. The job still rechecks before/after dispatch.
    current_task, current_run = store.get_task(run.task_id), store.get_run(run_id)
    latest_root, reason = _workspace(current_run, current_task)
    if (current_task.current_revision_id != run.revision_id or current_run.status != RunStatus.ENDED or
            cancel.stop_requested(run_id) or cancel.stop_requested(run.task_id)):
        raise Conflict("review requirements changed during artifact read")
    if reason or latest_root != root:
        raise Conflict("review project changed during artifact read")
    return root, inputs
