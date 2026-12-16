"""Authenticated task operations shared by HTTP and local consumers."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from .. import contract
from ..service import ServiceError
from ..execution.file_access import FileAccessDenied
from ..tenancy import Identity, require_scope, tenant_scope
from .api_models import CreateTaskRequest, ReviseTaskRequest, ConfirmDraftRequest, CreateRunRequest, AcceptDeliveryRequest, ExecuteRunRequest, CreatePlanRequest
from .intake import StoredDraft
from .models import Revision, Task, Run, TaskPage, RunPage
from .store import Conflict, IncompatibleSchema, NotFound, TaskStore
from ..verification import delivery as deliveries
from ..capabilities import CapabilityView, default_registry
from .capability_selection import CapabilitySelectionError, evaluate_selection
from .planning import ValidatedPlan
from .api_models import ResumeRunRequest
from .models import RecoveryTicket, RunProblem, RunStatus, StepAttempt
from .api_models import CreatePlanningJobRequest
from .planning_jobs import PlanningJob, PlanningTicket
from .api_models import SuperviseRunRequest
from .supervision import SupervisionObservation
from .repair import RepairCycle, RepairTicket
from .api_models import CreateRepairCycleRequest, ResumeRepairCycleRequest
from ..verification.automatic import AutomaticVerification
from .api_models import CreateIntakeSessionRequest, CreateIntakeAttemptRequest
from .intake_sessions import IntakeSession, IntakeAttempt, IntakeTicket, IntakeSessionPage
from ..verification.semantic_models import CreateReviewJobRequest,ResumeReviewRequest,ReviewJob,ReviewTicket


from ..verification.automation_models import ReviewAutomation,CreateReviewAutomationRequest,ResumeReviewAutomationRequest


def create_review_automation(task_id: str, request: CreateReviewAutomationRequest, identity: Identity) -> ReviewAutomation:
    from ..verification.automation import create_automation
    with _store(identity,contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return create_automation(store,task_id,request,actor=identity.principal)


def get_review_automation(automation_id: str, identity: Identity) -> ReviewAutomation:
    from ..verification.automation import get_automation
    with _store(identity,contract.SCOPE_READ) as store:
        automation = get_automation(store,automation_id)
        _require_task_visible_by_id(store, automation.task_id, identity)
        return automation


def list_review_automations(task_id: str, identity: Identity) -> tuple[ReviewAutomation,...]:
    from ..verification.automation import list_automations
    with _store(identity,contract.SCOPE_READ) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return list_automations(store,task_id)


def advance_review_automation(automation_id: str, identity: Identity) -> ReviewAutomation:
    from ..verification.automation import advance_automation, get_automation
    with _store(identity,contract.SCOPE_RUN) as store:
        automation = get_automation(store,automation_id)
        _require_task_visible_by_id(store, automation.task_id, identity)
        return advance_automation(store,automation_id)


def stop_review_automation(automation_id: str, identity: Identity) -> ReviewAutomation:
    from ..verification.automation import stop_automation, get_automation
    with _store(identity,contract.SCOPE_RUN) as store:
        automation = get_automation(store,automation_id)
        _require_task_visible_by_id(store, automation.task_id, identity)
        return stop_automation(store,automation_id)


def resume_review_automation(automation_id: str, request: ResumeReviewAutomationRequest, identity: Identity) -> ReviewAutomation:
    from ..verification.automation import resume_automation, get_automation
    with _store(identity,contract.SCOPE_RUN) as store:
        automation = get_automation(store,automation_id)
        _require_task_visible_by_id(store, automation.task_id, identity)
        return resume_automation(store,automation_id,request)


def create_code_check_job(run_id, request, identity):
    from ..verification.code_jobs import create_code_job
    with _store(identity,contract.SCOPE_RUN) as store:
        _require_run_visible(store, run_id, identity)
        return create_code_job(store,run_id,request)


def get_code_check_job(job_id, identity):
    from ..verification.code_jobs import get_code_job
    with _store(identity,contract.SCOPE_READ) as store:
        job=get_code_job(store,job_id)
        _require_task_visible_by_id(store, job.task_id, identity)
        return job


def list_code_check_jobs(run_id, identity):
    from ..verification.code_jobs import list_code_jobs
    with _store(identity,contract.SCOPE_READ) as store:
        _require_run_visible(store, run_id, identity)
        return list_code_jobs(store,run_id)


def run_code_check_job(job_id, identity):
    from ..verification.code_jobs import run_code_job, get_code_job
    from ..verification.automatic import verify_predefined_delivery
    with _store(identity,contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, get_code_job(store,job_id).task_id, identity)
        job=run_code_job(store,job_id)
        if job.status=="checked":verify_predefined_delivery(store,job.run_id)
        return job


def stop_code_check_job(job_id, identity):
    from ..verification.code_jobs import stop_code_job, get_code_job
    with _store(identity,contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, get_code_job(store,job_id).task_id, identity)
        return stop_code_job(store,job_id)


def get_code_check_logs(job_id, identity):
    from ..verification.code_jobs import _stored
    from ..verification.code_evidence import valid_response
    from ..verification.code_models import CodeCheckLogs
    with _store(identity,contract.SCOPE_READ) as store:
        job=_stored(store,job_id)
        if not valid_response(job):raise NotFound(job_id)
        _require_task_visible_by_id(store, job.task_id, identity)
        return CodeCheckLogs(job_id=job_id,result_digest=job.result.result_digest,
            stdout=job.worker_result.stdout,stderr=job.worker_result.stderr,screenshot_digest=job.result.screenshot_digest)


def get_code_check_screenshot(job_id, identity):
    import base64
    from ..verification.code_jobs import _stored
    from ..verification.code_evidence import valid_response
    with _store(identity,contract.SCOPE_READ) as store:
        job=_stored(store,job_id)
        if not valid_response(job) or not job.worker_result.screenshot_b64:raise NotFound(job_id)
        _require_task_visible_by_id(store, job.task_id, identity)
        return base64.b64decode(job.worker_result.screenshot_b64,validate=True)


def create_review_job(run_id: str, request: CreateReviewJobRequest, identity: Identity) -> ReviewTicket:
    from ..verification.review_jobs import create_review_job as create
    with _store(identity,contract.SCOPE_RUN) as store:
        _require_run_visible(store, run_id, identity)
        return create(store,run_id,request)


def get_review_job(job_id: str, identity: Identity) -> ReviewJob:
    from ..verification.review_jobs import get_review_job as read
    with _store(identity,contract.SCOPE_READ) as store:
        job=read(store,job_id)
        _require_task_visible_by_id(store, job.task_id, identity)
        return job


def list_review_jobs(run_id: str, identity: Identity) -> tuple[ReviewJob, ...]:
    from ..verification.review_jobs import list_review_jobs as read
    with _store(identity,contract.SCOPE_READ) as store:
        _require_run_visible(store, run_id, identity)
        return read(store,run_id)


def run_review_job(job_id: str, identity: Identity) -> ReviewJob:
    from ..verification.review_jobs import run_review_job as advance, get_review_job as read
    from ..verification.automatic import verify_predefined_delivery
    with _store(identity,contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, read(store,job_id).task_id, identity)
        job = advance(store,job_id)
        if job.status == "reviewed":
            verify_predefined_delivery(store,job.run_id)
        return job


def resume_review_job(job_id: str, request: ResumeReviewRequest, identity: Identity) -> ReviewJob:
    from ..verification.review_jobs import resume_review_job as resume, get_review_job as read
    with _store(identity,contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, read(store,job_id).task_id, identity)
        return resume(store,job_id,request)


def stop_review_job(job_id: str, identity: Identity) -> ReviewJob:
    from ..verification.review_jobs import stop_review_job as stop, get_review_job as read
    with _store(identity,contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, read(store,job_id).task_id, identity)
        return stop(store,job_id)


def create_intake_session(request: CreateIntakeSessionRequest, identity: Identity) -> IntakeSession:
    from .intake_sessions import create_session
    from ..workbench.ownership import company_of
    if request.project_id is not None:
        _require_project_visible(request.project_id, identity)
    with _store(identity, contract.SCOPE_RUN) as store:
        return create_session(store, request, owner=identity.principal,
                              group_id=getattr(request, "group_id", "") or "",
                              company_id=company_of(identity.tenant_id))


def get_intake_lookup(session_id,identity):
    from .intake_lookup import get_lookup
    with _store(identity,contract.SCOPE_READ) as store:
        lookup=get_lookup(store,session_id)
        _require_session_visible_by_id(store, getattr(lookup,"session_id",session_id), identity)
        return lookup


def resume_intake_lookup(session_id,request,identity):
    from .intake_lookup import resume_lookup
    with _store(identity,contract.SCOPE_RUN) as store:
        _require_session_visible_by_id(store, session_id, identity)
        return resume_lookup(store,session_id,request,actor=identity.principal)


def get_intake_session(session_id: str, identity: Identity) -> IntakeSession:
    from .intake_sessions import get_session
    with _store(identity, contract.SCOPE_READ) as store:
        session = get_session(store, session_id)
    _require_session_visible(session, identity)
    return session


def _require_session_visible(session: IntakeSession, identity: Identity) -> None:
    from ..workbench.ownership import require_visible

    require_visible(session.owner, identity, "这个会话不属于你")


def _require_session_visible_by_id(store: TaskStore, session_id: str, identity: Identity) -> None:
    """按会话归属判可见性（会话里的尝试、草案都从会话继承归属）。"""
    from .intake_sessions import get_session

    try:
        session = get_session(store, session_id)
    except NotFound:
        raise ServiceError(contract.ERROR_NOT_FOUND, "session not found") from None
    _require_session_visible(session, identity)


def list_intake_sessions(identity: Identity, *, limit: int = 50, after: str | None = None) -> IntakeSessionPage:
    """会话清单：**服务端过滤**——只返回调用方看得见的那部分。"""
    from .intake_sessions import list_sessions
    from ..workbench.ownership import visible_to

    with _store(identity, contract.SCOPE_READ) as store:
        page = list_sessions(store, limit=limit, after=after)
        visible = [item for item in page.items if visible_to(item.owner, identity)]
    return IntakeSessionPage(items=tuple(visible), next_cursor=page.next_cursor)


def list_intake_attempts(session_id: str, identity: Identity) -> tuple[IntakeAttempt, ...]:
    from .intake_sessions import list_attempts
    with _store(identity, contract.SCOPE_READ) as store:
        _require_session_visible_by_id(store, session_id, identity)
        return list_attempts(store, session_id)


def create_intake_attempt(session_id: str, request: CreateIntakeAttemptRequest, identity: Identity) -> IntakeTicket:
    from .intake_sessions import create_attempt
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_session_visible_by_id(store, session_id, identity)
        return create_attempt(store, session_id, request, actor=identity.principal)


def get_intake_attempt(attempt_id: str, identity: Identity) -> IntakeAttempt:
    from .intake_sessions import get_attempt
    with _store(identity, contract.SCOPE_READ) as store:
        attempt=get_attempt(store, attempt_id)
        _require_session_visible_by_id(store, attempt.session_id, identity)
        return attempt


def execute_intake_attempt(attempt_id: str, identity: Identity) -> IntakeAttempt:
    from .intake_sessions import run_attempt, get_attempt
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_session_visible_by_id(store, get_attempt(store, attempt_id).session_id, identity)
        return run_attempt(store, attempt_id)


def stop_intake_attempt(attempt_id: str, identity: Identity) -> IntakeAttempt:
    from .intake_sessions import stop_attempt, get_attempt
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_session_visible_by_id(store, get_attempt(store, attempt_id).session_id, identity)
        return stop_attempt(store, attempt_id)


@contextmanager
def _store(identity: Identity, scope: str):
    require_scope(identity, scope)
    try:
        with tenant_scope(identity.tenant_id):
            yield TaskStore()
    except NotFound as exc:
        raise ServiceError(contract.ERROR_NOT_FOUND, "task or revision not found") from exc
    except Conflict as exc:
        raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
    except ValueError as exc:
        raise ServiceError("task_invalid", str(exc)) from exc
    except FileAccessDenied as exc:
        raise ServiceError(contract.ERROR_FORBIDDEN, "protected artifact path") from exc
    except (sqlite3.Error, IncompatibleSchema, OSError) as exc:
        raise ServiceError("task_storage_unavailable", "task storage unavailable") from exc


def _with_artifact_checks(spec, artifact_path: str, *, explicit: bool = True):
    """按"产物放在哪个文件"派生结构化验收要求，并把这条写进任务要求。

    客户端只说**产物在哪**（这是客户自己的口径），**验收方法由服务端派生**——
    客户端不选验收方法（契约第十二、十三节的纪律不变）。
    路径不合法就明确拒绝，不静默改成一个别的路径。

    **为什么还要写进要求**：规划模型只看得见任务要求。它不知道产物该落在哪，
    就会自己挑一个文件名；推进配置的"允许写哪些文件"只认客户说的那个，
    两边对不上，任务会停在"方案要写的文件不在允许范围"。
    把这条写进要求，两边说的是同一件事。

    **`explicit=False`（服务端自己派生的默认落点）**：只记路径、不派生结构化检查——
    "客户自己写了产物在哪"与"服务端替客户派了一个默认名"是两件事，
    后者不该把交付验收的口径改成"必须按派生的检查来交"。
    """
    from ..workbench.auto_push import checks_for_criteria
    from .continuation_models import relative_path

    path = str(artifact_path or "").strip()
    if not path:
        return spec
    try:
        normalized = relative_path(path)
    except ValueError as exc:
        raise ServiceError(contract.ERROR_INVALID,
                           f"产物路径不合法：{exc}") from exc
    checks = (checks_for_criteria(spec.criteria, normalized) if explicit
              else tuple(getattr(spec, "required_checks", ()) or ()))
    note = f"产物放在 {normalized}（相对工作区；没绑目录的项目放在这个项目自己的默认目录）"
    constraints = tuple(spec.constraints)
    if note not in constraints:
        constraints = constraints + (note,)
    return spec.model_copy(update={"required_checks": checks, "constraints": constraints,
                                   "artifact_path": normalized})


def default_artifact_path(title: str, artifact_path: str) -> str:
    """产物落点的默认值（契约 v24 第 24.4 节）。

    **为什么要有默认值**：所有者 2026-12-13 实测报「放行后没有自动推进：没有说清产物放在
    哪个文件，验收没有对象」——目录本来就自动（绑了目录用项目目录），缺的只是文件名。
    让人手敲一个文件名，既没有判断依据，又会让任务卡在"方案已出，等待执行"。

    **口径**：客户已经写了路径就照客户的（客户的口径优先）；没写就按标题派生
    `交付-<标题>.md`（相对项目目录）。**不静默改成别的路径**——派生出来的名字是
    一眼看得懂的名字，不是隐藏动作。
    """
    from ..workbench.artifacts import default_artifact_name

    path = str(artifact_path or "").strip()
    if path:
        return path
    return default_artifact_name(title)


def create_task(request: CreateTaskRequest, identity: Identity) -> Task:
    with _store(identity, contract.SCOPE_RUN) as store:
        if request.project_id is not None:
            _require_project_visible(request.project_id, identity)
        if request.origin_conversation_id is not None:
            if request.project_id is None:
                raise ServiceError(contract.ERROR_INVALID, "会话来源必须关联项目")
            from ..workbench.project_api import _visible_conversation
            conversation = _visible_conversation(request.origin_conversation_id, identity)
            if conversation["project_id"] != request.project_id:
                raise ServiceError(contract.ERROR_CONFLICT, "会话与任务不属于同一项目")
        from ..workbench.ownership import company_of
        # 客户钉的模型必须是本租户模型目录里的；目录里没有就明确拒绝，不静默换模型。
        model_key = ""
        if getattr(request, "model_key", None):
            from ..workbench.project_api import check_model_choice
            model_key = check_model_choice(request.model_key)
        artifact_given = str(getattr(request, "artifact_path", "") or "").strip()
        artifact_path = default_artifact_path(request.title, artifact_given)
        spec = _with_artifact_checks(request.spec, artifact_path, explicit=bool(artifact_given))
        return store.create_task(request.title, spec, project_id=request.project_id,
                                 client_request_id=request.client_request_id,
                                 owner=identity.principal,
                                 group_id=getattr(request, "group_id", "") or "",
                                 company_id=company_of(identity.tenant_id),
                                 origin_conversation_id=request.origin_conversation_id,
                                 model_key=model_key)


def get_task(task_id: str, identity: Identity) -> Task:
    with _store(identity, contract.SCOPE_READ) as store:
        task = store.get_task(task_id)
    _require_task_visible(task, identity)
    return task


def _require_task_visible(task: Task, identity: Identity) -> None:
    """**存在但看不见**与**不存在**分开表达：看不见按 403，不冒充 404。"""
    from ..workbench.ownership import require_visible

    require_visible(task.owner, identity, "这条任务不属于你")


#: 任务列表的三个分区（契约 v46 第四十五节）：
#: 日常（没归档也没删）／归档／已删除。
TASK_SECTIONS = ("active", "archived", "deleted")


def _in_section(task: Task, section: str) -> bool:
    """这条任务属于哪个分区。

    - 日常：没归档、没删掉——日常列表只摆这些；
    - 归档：标了归档、还没删掉；
    - 已删除：软删掉的（删了就是删了，哪怕之前标过归档）。
    """
    if section == "archived":
        return task.archived and not task.deleted
    if section == "deleted":
        return task.deleted
    return not task.archived and not task.deleted


def list_tasks(identity: Identity, *, limit: int = 50, after: str | None = None,
               project_id: str | None = None, section: str = "active") -> TaskPage:
    """任务清单：**服务端过滤**——只返回调用方看得见的那部分。

    分页语义不变（按不透明 ID 排序，`after` 是上页 `next_cursor`）：
    过滤发生在分页之内，翻页时看不到的那几条不占位。

    **分区**（契约 v46 第四十五节）：日常列表只给「没归档、没删掉」的那些；
    归档任务另有单独一个分区，已删掉的（软删）另有单独一个分区——翻页按分区各算各的。
    """
    from ..workbench.ownership import visible_to
    if project_id is not None:
        _require_project_visible(project_id, identity)
    section = section if section in TASK_SECTIONS else "active"

    with _store(identity, contract.SCOPE_READ) as store:
        items: list[Task] = []
        cursor = after
        next_cursor: str | None = None
        while True:
            page = store.list_tasks(limit, cursor)
            for task in page.items:
                if (visible_to(task.owner, identity)
                        and (project_id is None or task.project_id == project_id)
                        and _in_section(task, section)):
                    items.append(task)
                    if len(items) >= limit:
                        break
            if len(items) >= limit:
                # 这一页还有没看完的条目 → 还有下一页；否则数据到此为止。
                next_cursor = items[-1].task_id if page.next_cursor else None
                break
            if not page.next_cursor:
                break
            cursor = page.next_cursor
        return TaskPage(items=tuple(items), next_cursor=next_cursor)


#: 任务列表的三个分区（契约 v46 第四十五节）：
#: 日常（没归档也没删）／归档／已删除。
TASK_SECTIONS = ("active", "archived", "deleted")


def _in_section(task: Task, section: str) -> bool:
    """这条任务属于哪个分区。

    - 日常：没归档、没删掉——日常列表只摆这些；
    - 归档：标了归档、还没删掉；
    - 已删除：软删掉的（删了就是删了，哪怕之前标过归档）。
    """
    if section == "archived":
        return task.archived and not task.deleted
    if section == "deleted":
        return task.deleted
    return not task.archived and not task.deleted


def list_capabilities(identity: Identity) -> tuple[CapabilityView, ...]:
    require_scope(identity, contract.SCOPE_READ)
    # 角色类能力（kind="agent"）也摆在目录里：主人能一眼看见「有哪些子 Agent 可以派」。
    return default_registry(include_agents=True).views()


def create_plan(task_id: str, request: CreatePlanRequest, identity: Identity) -> ValidatedPlan:
    registry = default_registry()
    # The client's own availability claims are ignored; the product checks itself.
    proposal = request.proposal.model_copy(update={"capability_selection": ()})
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, task_id, identity)
        try:
            selection = evaluate_selection(registry, proposal)
        except CapabilitySelectionError as exc:
            raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc
        return store.create_plan(task_id, request.expected_revision_id, proposal,
            registry.keys(), capability_selection=selection,
            client_request_id=request.client_request_id)


def get_plan(plan_id: str, identity: Identity) -> ValidatedPlan:
    with _store(identity, contract.SCOPE_READ) as store:
        plan = store.get_plan(plan_id)
        _require_task_visible_by_id(store, plan.task_id, identity)
        return plan


def list_plans(task_id: str, identity: Identity) -> tuple[ValidatedPlan, ...]:
    with _store(identity, contract.SCOPE_READ) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return store.list_plans(task_id)


def create_planning_job(task_id: str, request: CreatePlanningJobRequest, identity: Identity) -> PlanningTicket:
    from .planning_jobs import create_job, run_job
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, task_id, identity)
        ticket, job = create_job(store, task_id, request)
        if job is not None:
            run_job(store, job.job_id)
        else:
            from .planning_jobs import get_job
            if get_job(store, ticket.job_id).proposal_recovery == "one_correction":
                run_job(store, ticket.job_id)
        return ticket


def advance_planning_job(job_id: str, identity: Identity) -> PlanningJob:
    from .planning_jobs import get_job, run_job
    with _store(identity, contract.SCOPE_RUN) as store:
        job = get_job(store, job_id)
        _require_task_visible_by_id(store, job.task_id, identity)
        if job.proposal_recovery != "one_correction":
            raise Conflict("this job did not select bounded proposal recovery")
        return run_job(store, job_id)


def get_planning_job(job_id: str, identity: Identity) -> PlanningJob:
    from .planning_jobs import get_job
    with _store(identity, contract.SCOPE_READ) as store:
        job=get_job(store, job_id)
        _require_task_visible_by_id(store, job.task_id, identity)
        return job


def list_planning_jobs(task_id: str, identity: Identity) -> tuple[PlanningJob, ...]:
    from .planning_jobs import list_jobs
    with _store(identity, contract.SCOPE_READ) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return list_jobs(store, task_id)


def stop_planning_job(job_id: str, identity: Identity) -> PlanningJob:
    from .planning_jobs import stop_job, get_job
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, get_job(store, job_id).task_id, identity)
        return stop_job(store, job_id)


def list_runs(task_id: str, identity: Identity, *, limit: int = 50, after: str | None = None) -> RunPage:
    with _store(identity, contract.SCOPE_READ) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return store.list_runs(task_id, limit, after)


def get_revision(task_id: str, revision_id: str, identity: Identity) -> Revision:
    with _store(identity, contract.SCOPE_READ) as store:
        _require_task_visible_by_id(store, task_id, identity)
        revision = store.get_revision(revision_id)
        if revision.task_id != task_id:
            raise ServiceError(contract.ERROR_NOT_FOUND, "task or revision not found")
        return revision


def revise_task(task_id: str, request: ReviseTaskRequest, identity: Identity) -> Revision:
    """修订任务要求＝**按新目标重做任务**（契约 v46 第四十五节）。

    改完之后，还在跑的那一轮**停在半路**（状态是「已中断」，
    与主人手动叫停的「已叫停」分开）；已经做过的都留着，不抹掉。
    """
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, task_id, identity)
        revision = store.revise(task_id, request.expected_revision_id, request.spec,
                                client_request_id=request.client_request_id)
        # 改目标那一刻还在跑的那一轮：停在半路（只在真有在跑的一轮时才记）。
        store.mark_interrupted(task_id)
        return revision


def archive_task(task_id: str, identity: Identity) -> Task:
    """标记归档：东西都还在，只是不摆在日常列表里（契约 v46 第四十五节）。"""
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return store.set_archived(task_id, True)


def unarchive_task(task_id: str, identity: Identity) -> Task:
    """取消归档：回到日常列表。"""
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return store.set_archived(task_id, False)


def delete_task(task_id: str, identity: Identity) -> Task:
    """删除任务：**留痕的软删**——记录仍在库里，可另找入口翻出来。"""
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return store.set_deleted(task_id, True)


def restore_task(task_id: str, identity: Identity) -> Task:
    """把软删的任务找回来。"""
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return store.set_deleted(task_id, False)


def get_draft(draft_id: str, identity: Identity) -> StoredDraft:
    with _store(identity, contract.SCOPE_READ) as store:
        draft = store.get_draft(draft_id)
        _require_draft_visible(store, draft, identity)
        return draft


def _require_draft_visible(store: TaskStore, draft: StoredDraft, identity: Identity) -> None:
    """草案从它的理解会话继承归属；没有会话的旧草案按"归属未标注"处理。"""
    from ..workbench.ownership import require_visible

    session_id = getattr(draft, "intake_session_id", "") or ""
    if not session_id:
        return
    from .intake_sessions import get_session

    try:
        session = get_session(store, session_id)
    except NotFound:
        raise ServiceError(contract.ERROR_NOT_FOUND, "session not found") from None
    require_visible(session.owner, identity, "这个草案不属于你")


def confirm_draft(draft_id: str, request: ConfirmDraftRequest, identity: Identity) -> Task:
    from ..workbench.ownership import company_of
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_draft_visible(store, store.get_draft(draft_id), identity)
        replay = store.replay_draft_confirmation(draft_id, request.title, request.client_request_id, request.project_id)
        if replay is not None:
            return replay
        if request.project_id is not None:
            _require_project_visible(request.project_id, identity)
        return store.confirm_draft(draft_id, request.title, request.client_request_id,
                                   project_id=request.project_id, owner=identity.principal,
                                   company_id=company_of(identity.tenant_id))


def create_run(task_id: str, request: CreateRunRequest, identity: Identity) -> Run:
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, task_id, identity)
        # Queuing is durable; it grants neither tool access nor automatic execution.
        version = request.executor_version or ("plan-v1" if request.plan_id else "legacy-v1")
        return store.create_run(task_id, request.revision_id, version,
                                client_request_id=request.client_request_id, plan_id=request.plan_id)


def get_run(run_id: str, identity: Identity) -> Run:
    with _store(identity, contract.SCOPE_READ) as store:
        run = store.get_run(run_id)
        _require_task_visible_by_id(store, run.task_id, identity)
        return run


def stop_run(run_id: str, identity: Identity) -> Run:
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_run_visible(store, run_id, identity)
        return store.stop_run(run_id)


def latest_steps(run_id: str, identity: Identity) -> tuple[StepAttempt, ...]:
    from .progress import latest_steps as read_steps
    with _store(identity, contract.SCOPE_READ) as store:
        _require_run_visible(store, run_id, identity)
        return read_steps(store, run_id)


def supervise_run(run_id: str, request: SuperviseRunRequest, identity: Identity) -> SupervisionObservation:
    from .supervision import supervise_once
    from ..settings import limits
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_run_visible(store, run_id, identity)
        return supervise_once(store, run_id, owner="supervisor:"+identity.principal,
            lease_seconds=float(limits().get("run_lease_seconds", 300)), request_key=request.client_request_id)


def get_supervision(run_id: str, identity: Identity) -> SupervisionObservation | None:
    from .supervision import latest_observation
    with _store(identity, contract.SCOPE_READ) as store:
        _require_run_visible(store, run_id, identity)
        return latest_observation(store, run_id)


def get_automatic_verification(run_id: str, identity: Identity) -> AutomaticVerification | None:
    from ..verification.automatic import get_automatic_verification as read_verification
    with _store(identity, contract.SCOPE_READ) as store:
        _require_run_visible(store, run_id, identity)
        return read_verification(store, run_id)


def create_repair_cycle(run_id: str, request: CreateRepairCycleRequest, identity: Identity) -> RepairTicket:
    from .repair import create_cycle
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_run_visible(store, run_id, identity)
        return create_cycle(store, run_id, request)


def get_repair_cycle(cycle_id: str, identity: Identity) -> RepairCycle:
    from .repair import get_cycle
    with _store(identity, contract.SCOPE_READ) as store:
        cycle=get_cycle(store, cycle_id)
        _require_task_visible_by_id(store, cycle.task_id, identity)
        return cycle


def list_repair_cycles(task_id: str, identity: Identity) -> tuple[RepairCycle, ...]:
    from .repair import list_cycles
    with _store(identity, contract.SCOPE_READ) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return list_cycles(store, task_id)


def advance_repair_cycle(cycle_id: str, identity: Identity) -> RepairCycle:
    from .repair import advance_cycle, get_cycle
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, get_cycle(store, cycle_id).task_id, identity)
        return advance_cycle(store, cycle_id, owner="repair:"+identity.principal)


def stop_repair_cycle(cycle_id: str, identity: Identity) -> RepairCycle:
    from .repair import stop_cycle, get_cycle
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, get_cycle(store, cycle_id).task_id, identity)
        return stop_cycle(store, cycle_id)


def resume_repair_cycle(cycle_id: str, request: ResumeRepairCycleRequest, identity: Identity) -> RepairCycle:
    from .repair import resume_cycle, get_cycle
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, get_cycle(store, cycle_id).task_id, identity)
        return resume_cycle(store,cycle_id,request)


def resume_run(run_id: str, request: ResumeRunRequest, identity: Identity) -> RecoveryTicket:
    from .orchestrator import continue_plan
    from ..execution.tools import ExecutionBlocked
    from ..settings import limits
    with _store(identity, contract.SCOPE_RUN) as store:
        run = store.get_run(run_id)
        _require_task_visible_by_id(store, run.task_id, identity)
        if run.execution_config is None:
            raise Conflict("run has no execution configuration")
        preauth_id = request.preauth_id or run.execution_config.preauth_id
        replay = store.replay_recovery(run_id, request.expected_version, request.client_request_id, preauth_id)
        if replay is not None:
            return replay
        if _workspace(store, run.task_id, identity).resolve() != Path(run.execution_config.workspace).resolve():
            raise Conflict("registered project workspace changed")
        ttl = float(limits().get("run_lease_seconds", 300))
        ticket, lease = store.claim_recovery(run_id, request.expected_version, request.client_request_id,
            preauth_id, "api:" + identity.principal, ttl)
        if lease is not None:
            try:
                continue_plan(store, lease, lease_seconds=ttl, preauth_id=ticket.preauth_id)
            except (ExecutionBlocked, Conflict, ValueError, OSError):
                # Ticket records a durable claim, not a promise of successful execution.
                # Idempotent HTTP retries return this ticket and never repeat the work.
                if store.get_run(run_id).status == RunStatus.RUNNING:
                    store.block_run(lease, RunStatus.RECOVERING, RunProblem(code="recovery_configuration_unavailable"))
        return ticket


def _workspace(store: TaskStore, task_id: str, identity: Identity) -> Path:
    """这个任务的工作目录（产物落点）。

    口径与 `workbench.artifacts` 同一套：绑了目录用项目目录，
    没绑目录用用户目录下的默认产物目录（按项目区分）。
    项目登记的目录已经不在盘上时明确拒绝，**不许**退到程序当前所在目录。
    """
    from .. import projects
    task = store.get_task(task_id)
    project = projects.get_project(task.project_id, tenant_id=identity.tenant_id) if task.project_id else None
    if project is None:
        raise ServiceError(contract.ERROR_CONFLICT, "任务没有落到项目上，不知道东西该放在哪")
    from ..workbench.artifacts import workspace_root
    root = workspace_root(project, create=True)
    if root is None:
        raise ServiceError(
            contract.ERROR_CONFLICT,
            "这个项目的目录已经不在本机上了（被删掉或者改名了），请重新选一个目录",
        )
    from ..workbench.ownership import require_visible
    require_visible(project.owner, identity, "这个项目不属于你")
    return root


def _require_project_visible(project_id: str, identity: Identity) -> None:
    from .. import projects
    from ..workbench.ownership import require_visible

    project = projects.get_project(project_id, tenant_id=identity.tenant_id)
    if project is None:
        raise ServiceError(contract.ERROR_NOT_FOUND, "project not found")
    require_visible(project.owner, identity, "这个项目不属于你")


def _record_knowledge_validations(store, run_id: str) -> None:
    """交付检查有结论之后，补记经验验证读数（阶段二）。

    读数由产品自己按检查结果算。补记失败**不掀掉交付结论**：
    交付成不成立与知识层的账是两件事。
    """
    from ..knowledge.validations import record_validations_for_run

    try:
        record_validations_for_run(store, run_id)
    except Exception:  # noqa: BLE001 读数补记失败不改变交付判定
        return


def create_delivery(run_id: str, request: deliveries.CreateDeliveryRequest, identity: Identity) -> deliveries.Delivery:
    with _store(identity, contract.SCOPE_RUN) as store:
        run = store.get_run(run_id)
        _require_task_visible_by_id(store, run.task_id, identity)
        delivery = deliveries.create_delivery(store, run_id, _workspace(store, run.task_id, identity), request.specs,
                                              client_request_id=request.client_request_id)
        # 交付检查有了结论 → 为这次试用过的候选补记验证读数（阶段二）：
        # 读数由产品自己按检查结果算，不采信任何人的自述。
        _record_knowledge_validations(store, run_id)
        return delivery


def get_delivery(delivery_id: str, identity: Identity) -> deliveries.Delivery:
    with _store(identity, contract.SCOPE_READ) as store:
        delivery = deliveries.get_delivery(store, delivery_id)
        _require_task_visible_by_id(store, delivery.task_id, identity)
        return delivery


def list_deliveries(run_id: str, identity: Identity) -> tuple[deliveries.Delivery, ...]:
    with _store(identity, contract.SCOPE_READ) as store:
        _require_task_visible_by_id(store, _task_id_of_run(store, run_id), identity)
        return deliveries.list_deliveries(store, run_id)


def _task_id_of_run(store: TaskStore, run_id: str) -> str:
    return store.get_run(run_id).task_id


def _require_task_visible_by_id(store: TaskStore, task_id: str, identity: Identity) -> None:
    """按任务归属判可见性（交付物与运行都从任务继承归属）。"""
    from ..workbench.ownership import require_visible

    try:
        task = store.get_task(task_id)
    except NotFound:
        raise ServiceError(contract.ERROR_NOT_FOUND, "task not found") from None
    require_visible(task.owner, identity, "这条内容不属于你")


def _require_run_visible(store: TaskStore, run_id: str, identity: Identity) -> str:
    """按运行所属任务判可见性；返回任务 ID（调用方常常还要用它取归属）。"""
    try:
        run = store.get_run(run_id)
    except NotFound:
        raise ServiceError(contract.ERROR_NOT_FOUND, "run not found") from None
    _require_task_visible_by_id(store, run.task_id, identity)
    return run.task_id


def _require_delivery_visible(store: TaskStore, delivery_id: str, identity: Identity) -> str:
    """按交付物所属任务判可见性；返回任务 ID。"""
    try:
        delivery = deliveries.get_delivery(store, delivery_id)
    except NotFound:
        raise ServiceError(contract.ERROR_NOT_FOUND, "delivery not found") from None
    _require_task_visible_by_id(store, delivery.task_id, identity)
    return delivery.task_id


def require_task_visible(task_id: str, identity: Identity) -> None:
    """**对外的可见性校验入口**（跨模块用，例如上传挂任务时）。

    看不见 → `forbidden`；不存在或跨租户 → `not_found`。
    """
    with _store(identity, contract.SCOPE_READ) as store:
        _require_task_visible_by_id(store, task_id, identity)


def task_ownership(task_id: str, identity: Identity) -> tuple[str, str, str]:
    """任务的归属三元组（人／群／企业）——视图用；可见性由调用方另行判定。"""
    with _store(identity, contract.SCOPE_READ) as store:
        task = store.get_task(task_id)
    return task.owner, task.group_id, task.company_id


def get_acceptance(delivery_id: str, identity: Identity) -> deliveries.Acceptance | None:
    with _store(identity, contract.SCOPE_READ) as store:
        _require_delivery_visible(store, delivery_id, identity)
        return deliveries.get_acceptance(store, delivery_id)


def accept_delivery(delivery_id: str, request: AcceptDeliveryRequest, identity: Identity) -> deliveries.Acceptance:
    with _store(identity, contract.SCOPE_RUN) as store:
        delivery = deliveries.get_delivery(store, delivery_id)
        _require_task_visible_by_id(store, delivery.task_id, identity)
        return deliveries.accept_delivery(store, delivery_id, request.expected_manifest,
            _workspace(store, delivery.task_id, identity), identity.principal,
            accept_with_limits=request.accept_with_limits, note=request.note)


def resolve_run_model(task, explicit: str = "", default: str = "") -> str:
    """执行时用哪个模型：调用方显式指定 → 客户钉在任务上的模型 → 服务端默认。

    客户钉在任务上的模型（`Task.model_key`）是**任务级的事实**：
    规划用它、放行用它、执行也用它（见契约第十三节）。
    """
    return str(explicit or "").strip() or str(getattr(task, "model_key", "") or "").strip() \
        or str(default or "").strip()


def execute_run(run_id: str, request: ExecuteRunRequest, identity: Identity) -> Run:
    from ..execution.legacy import run_legacy
    from ..execution.langchain_agent import run_langchain
    from ..execution.tools import ExecutionBlocked
    from ..settings import get_settings, limits
    from ..models import get_spec
    from ..fake import fake_factory
    with _store(identity, contract.SCOPE_RUN) as store:
        run = store.get_run(run_id)
        _require_task_visible_by_id(store, run.task_id, identity)
        # 模型来源：调用方显式指定 → 客户钉在任务上的模型 → 服务端默认。
        pinned = getattr(store.get_task(run.task_id), "model_key", "") or ""
        if run.executor_version == "plan-v1":
            from .orchestrator import execute_plan
            try:
                # plan-v1 的步骤是能力驱动、不直接调模型：这里只把"这次运行用哪个模型"
                # 如实记进运行配置（客户钉了就记客户钉的；没钉仍是 `none`）。
                return execute_plan(store, run_id, owner="api:" + identity.principal,
                    lease_seconds=float(limits().get("run_lease_seconds", 300)),
                    workspace=_workspace(store, run.task_id, identity), preauth_id=request.preauth_id, dry=request.dry,
                    execution_mode=request.execution_mode, model_key=request.model_key or pinned)
            except ExecutionBlocked as exc:
                raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
        if run.executor_version not in {"legacy-v1", "langchain-v1"}:
            raise Conflict("executor version is not available")
        runner = run_langchain if run.executor_version == "langchain-v1" else run_legacy
        model_key = resolve_run_model(store.get_task(run.task_id), request.model_key,
                                     get_settings().ap_default_model)
        try:
            get_spec(model_key)
        except KeyError as exc:
            raise ValueError("model is not registered") from exc
        try:
            return runner(store, run_id, owner="api:" + identity.principal,
                lease_seconds=float(limits().get("run_lease_seconds", 300)),
                workspace=_workspace(store, run.task_id, identity), preauth_id=request.preauth_id,
                model_key=model_key, model_factory=fake_factory() if request.dry else None, dry=request.dry)
        except ExecutionBlocked as exc:
            raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc


# Continuation entry points deliberately share the same tenant/permission mapping.
def create_continuation(task_id, request, identity):
    from .continuation import create_continuation as create
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return create(store,task_id,request,actor=identity.principal)


def get_continuation(continuation_id, identity):
    from .continuation import get_continuation as get
    with _store(identity, contract.SCOPE_READ) as store:
        item=get(store,continuation_id)
        _require_task_visible_by_id(store, item.task_id, identity)
        return item


def list_continuations(task_id, identity):
    from .continuation import list_continuations as items
    with _store(identity, contract.SCOPE_READ) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return items(store,task_id)


def enable_continuation(continuation_id, request, identity):
    from .continuation import enable_continuation as enable, get_continuation as get
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, get(store,continuation_id).task_id, identity)
        return enable(store,continuation_id,request)


def advance_continuation(continuation_id, request, identity):
    from .continuation import advance_continuation as advance, get_continuation as get
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, get(store,continuation_id).task_id, identity)
        return advance(store,continuation_id,request,owner="continuation:"+identity.principal)


def stop_continuation(continuation_id, request, identity):
    from .continuation import stop_continuation as stop, get_continuation as get
    with _store(identity, contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, get(store,continuation_id).task_id, identity)
        return stop(store,continuation_id,request)


def get_check_dispatch_scope(task_id,criterion_id,identity):
    from ..verification.check_dispatch import get_check_dispatch_scope as get_scope,CheckDispatchScopePreview
    with _store(identity,contract.SCOPE_READ) as store:
        _require_task_visible_by_id(store, task_id, identity)
        scope=get_scope(store,task_id,criterion_id)
        return CheckDispatchScopePreview(scope=scope,authorization_scope=scope.grant_scope())


def resume_continuation(continuation_id,request,identity):
    from .continuation import resume_continuation as resume, get_continuation as get
    with _store(identity,contract.SCOPE_RUN) as store:
        _require_task_visible_by_id(store, get(store,continuation_id).task_id, identity)
        return resume(store,continuation_id,request,actor=identity.principal)


def get_revision_impact(task_id,impact_id,identity):
    from .change_impact import get_impact
    with _store(identity,contract.SCOPE_READ) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return get_impact(store,task_id,impact_id)


def list_revision_impacts(task_id,identity):
    from .change_impact import list_impacts
    with _store(identity,contract.SCOPE_READ) as store:
        _require_task_visible_by_id(store, task_id, identity)
        return list_impacts(store,task_id)
