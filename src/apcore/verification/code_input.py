"""Read only authoritative current material before independent code execution."""
import base64
import hashlib
from pathlib import Path
from uuid import uuid4
from .. import cancel
from ..code_check_contracts import IsolatedProjectCheck
from ..settings import get_settings
from ..tasks.models import RunStatus
from ..tasks.store import Conflict
from .artifacts import ArtifactSnapshot, _path
from .automatic import _workspace, _action_reason
from .code_models import FrozenCheckInput, FrozenCodeFile


def load_code_input(store, run_id, criterion_id):
    if store.path!=get_settings().task_db_path.resolve():
        raise ValueError("isolated check store is outside current tenant context")
    run=store.get_run(run_id);task=store.get_task(run.task_id)
    from ..tasks.planning_context import is_context_run
    if is_context_run(store,run):raise Conflict("context_read_not_delivery")
    if (run.status!=RunStatus.ENDED or task.current_revision_id!=run.revision_id or
        cancel.stop_requested(run_id) or cancel.stop_requested(run.task_id)):
        raise Conflict("isolated check requires current ended unstopped execution")
    root,reason=_workspace(run,task)
    if reason or _action_reason(store,run_id) is not None:
        raise Conflict(reason or "isolated check requires known action receipts")
    revision=store.get_revision(run.revision_id)
    requirement=next((item for item in revision.required_checks if item.criterion.id==criterion_id),None)
    if requirement is None or not isinstance(requirement.criterion,IsolatedProjectCheck):
        raise Conflict("isolated check requires the predefined code-check method")
    def freeze(name):
        path=_path(root,name)
        with path.open("rb") as stream:raw=stream.read(1048577)
        if len(raw)>1048576:raise Conflict("isolated input exceeds its complete file limit")
        artifact=ArtifactSnapshot(artifact_id=uuid4().hex,path=path.relative_to(root).as_posix(),
            digest=hashlib.sha256(raw).hexdigest(),size_bytes=len(raw))
        return FrozenCodeFile(artifact=artifact,content_b64=base64.b64encode(raw).decode("ascii"))
    target=freeze(requirement.path)
    support=tuple(freeze(item.path) for item in sorted(requirement.criterion.support_files,key=lambda item:item.path))
    if requirement.criterion.regression_test_path:
        support += (freeze(requirement.criterion.regression_test_path),)
    preserved=tuple(freeze(item.path) for item in sorted(requirement.criterion.preserved_files,key=lambda item:item.path))
    try:
        inputs=FrozenCheckInput(task_id=run.task_id,revision_id=run.revision_id,run_id=run_id,workspace=str(root),
            method=requirement.criterion,target=target,support_files=support,preserved_files=preserved)
    except ValueError as exc:raise Conflict("isolated check sources differ from their fixed versions") from exc
    latest=store.get_task(task.task_id);latest_run=store.get_run(run_id);latest_root,reason=_workspace(latest_run,latest)
    if (latest.current_revision_id!=run.revision_id or latest_run.status!=RunStatus.ENDED or reason or
        latest_root!=root or cancel.stop_requested(run_id) or cancel.stop_requested(task.task_id)):
        raise Conflict("isolated check context changed while reading actual input")
    return inputs
