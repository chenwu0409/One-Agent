"""Customer-safe task progress and decision summaries from durable task facts."""
from __future__ import annotations

from datetime import datetime

from pydantic import Field

from .. import contract, service
from ..records import Record
from ..tasks import service as tasks
from ..tenancy import Identity, require_scope
from ..tasks.api_models import AcceptDeliveryRequest
from ..tasks.api_models import ReviseTaskRequest
from ..tasks.models import RevisionSpec
from ..verification.delivery import Acceptance
from .views import DeliveryClientView, delivery_view


class TaskDecision(Record):
    task_id: str
    run_id: str
    title: str
    question: str
    status: str = "waiting_decision"
    created_at: datetime


class TaskDecisionPage(Record):
    items: tuple[TaskDecision, ...]
    next_cursor: str | None = None


class TaskRunProgress(Record):
    run_id: str
    state: str
    needs_human: bool
    question: str | None = None
    created_at: datetime


class TaskProgress(Record):
    task_id: str
    title: str
    project_id: str | None = None
    origin_conversation_id: str | None = None
    task_version: int
    request_text: str
    objective: str
    criteria: tuple[str, ...]
    constraints: tuple[str, ...]
    runs: tuple[TaskRunProgress, ...]
    has_more_runs: bool = False


class DeliveryReview(Record):
    delivery: DeliveryClientView
    task_version: int
    acceptance: Acceptance | None = None


class AcceptWorkbenchDelivery(Record):
    expected_task_version: int = Field(gt=0)
    accept_with_limits: bool = False
    note: str = Field(default="", max_length=2000)


class ReviseWorkbenchTask(Record):
    client_request_id: str = Field(min_length=1, max_length=200)
    expected_task_version: int = Field(gt=0)
    spec: RevisionSpec


def _run_progress(run) -> TaskRunProgress:
    waiting = str(run.status) == "waiting_decision"
    question = run.problem.business_decision.question if waiting and run.problem and run.problem.business_decision else None
    return TaskRunProgress(run_id=run.run_id, state=str(run.status), needs_human=waiting,
                           question=question, created_at=run.created_at)


def task_progress(task_id: str, identity: Identity) -> TaskProgress:
    require_scope(identity, contract.SCOPE_READ)
    task = tasks.get_task(task_id, identity)
    revision = tasks.get_revision(task_id, task.current_revision_id, identity)
    runs = tasks.list_runs(task_id, identity, limit=100)
    return TaskProgress(task_id=task.task_id, title=task.title, project_id=task.project_id,
                        origin_conversation_id=task.origin_conversation_id,
                        task_version=task.version,
                        request_text=revision.request_text, objective=revision.objective,
                        criteria=revision.criteria, constraints=revision.constraints,
                        runs=tuple(_run_progress(run) for run in runs.items),
                        has_more_runs=runs.next_cursor is not None)


def list_decisions(identity: Identity, *, limit: int = 50,
                   after: str | None = None, project_id: str | None = None) -> TaskDecisionPage:
    require_scope(identity, contract.SCOPE_READ)
    page = tasks.list_tasks(identity, limit=limit, after=after, project_id=project_id)
    found: list[TaskDecision] = []
    for task in page.items:
        runs = tasks.list_runs(task.task_id, identity, limit=100)
        for run in runs.items:
            progress = _run_progress(run)
            if progress.needs_human:
                found.append(TaskDecision(task_id=task.task_id, run_id=run.run_id,
                                          title=task.title,
                                          question=progress.question or "此任务等待人工决定，请联系有权处理的人核对详情。",
                                          created_at=run.created_at))
    return TaskDecisionPage(items=tuple(found), next_cursor=page.next_cursor)


def delivery_review(delivery_id: str, identity: Identity) -> DeliveryReview:
    delivery = tasks.get_delivery(delivery_id, identity)
    task = tasks.get_task(delivery.task_id, identity)
    owner, group_id, company_id = tasks.task_ownership(task.task_id, identity)
    return DeliveryReview(
        delivery=delivery_view(delivery, identity, "client", owner=owner,
                               group_id=group_id, company_id=company_id),
        task_version=task.version,
        acceptance=tasks.get_acceptance(delivery_id, identity),
    )


def accept_delivery(delivery_id: str, body: AcceptWorkbenchDelivery, identity: Identity) -> Acceptance:
    require_scope(identity, contract.SCOPE_RUN)
    delivery = tasks.get_delivery(delivery_id, identity)
    task = tasks.get_task(delivery.task_id, identity)
    if task.version != body.expected_task_version:
        raise service.ServiceError(contract.ERROR_CONFLICT, "任务要求已变化，请重新核对交付")
    return tasks.accept_delivery(
        delivery_id,
        AcceptDeliveryRequest(expected_manifest=delivery.manifest_digest,
                              accept_with_limits=body.accept_with_limits, note=body.note),
        identity,
    )


def revise_task(task_id: str, body: ReviseWorkbenchTask, identity: Identity) -> TaskProgress:
    require_scope(identity, contract.SCOPE_RUN)
    task = tasks.get_task(task_id, identity)
    if task.version != body.expected_task_version:
        raise service.ServiceError(contract.ERROR_CONFLICT, "任务要求已变化，请重新核对")
    current = tasks.get_revision(task_id, task.current_revision_id, identity)
    kept = {name: getattr(current, name) for name in RevisionSpec.model_fields}
    merged = RevisionSpec.model_validate({**kept, **body.spec.model_dump(exclude_unset=True)})
    tasks.revise_task(task_id, ReviseTaskRequest(
        client_request_id=body.client_request_id,
        expected_revision_id=task.current_revision_id,
        spec=merged,
    ), identity)
    return task_progress(task_id, identity)
