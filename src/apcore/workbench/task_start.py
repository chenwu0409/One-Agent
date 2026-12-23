"""Customer-safe start requests and human decisions for the workbench.

The product rule this module implements (owner decision, 2026-12-11):

* a customer pressing "start" only **asks**; a human with approval rights releases it;
* the authorization used at release time comes from the tenant's configured default
  authorization — the client never picks a grant, a budget tier, a tool or the dry-run
  switch;
* the client **may** pick a model that is already registered in the tenant's model
  catalog; the choice is pinned on the task (or on this start request) and is honoured
  at release time — but it still has to be covered by the authorization, otherwise the
  release is **refused** (never silently swapped for another model);
* a human's conclusion is filed as a fact; it never resumes an old run. Turning it
  into work needs an explicit "redo" request **and** a second release.
"""
from __future__ import annotations

from datetime import datetime

from .. import contract, service
from ..records import Record
from ..tenancy import Identity, require_scope
from ..tasks import service as tasks
from ..tasks.models import RevisionSpec
from ..tasks.start_requests import (
    HumanDecision,
    StartRequest,
    create_start_request,
    get_human_decision,
    get_start_request,
    list_human_decisions,
    list_start_requests,
    record_human_decision,
    release_start_request,
)
from .api_models import CreateStartRequest, RecordHumanDecisionRequest, ReleaseStartRequest


class StartRequestView(Record):
    """客户可见的启动请求：状态是业务事实，内部依据不在这里。"""

    request_id: str
    task_id: str
    kind: str
    status: str
    requested_at: datetime
    waiting_for_release: bool = False
    released_at: datetime | None = None
    planning_job_id: str | None = None
    decision_available: bool = False
    message: str = ""
    #: 这次启动钉住的模型（模型键）。空＝没钉（沿用任务上钉的／默认策略）。
    selected_model: str = ""
    #: 放行留档（契约 v24 第 24.5 节）：谁放行的、依据是什么、后来自动往下跑了没有。
    released_by: str = ""
    release_basis: str = ""
    auto_push: bool = False
    auto_push_stage: str = ""
    auto_push_note: str = ""
    job_status: str = ""
    #: 这次启动用什么方式执行（E2 段 4）：`plan`＝按计划执行；`agent`＝执行期模型执行。
    execution_mode: str = "plan"
    #: 同一件事的业务说法（界面直接显示，不出现内部名）。
    execution_mode_label: str = ""


#: 两种执行方式的业务说法（界面与接口都用它，不出现内部名）。
EXECUTION_MODE_LABELS = {
    "plan": "按计划执行",
    "agent": "执行期模型执行",
}


class ReleaseOutcome(Record):
    """放行结果：放行留档（谁、何时、依据）与随之产生的推进。"""

    request: StartRequestView
    released_by: str = ""
    released_at: datetime | None = None
    basis: str = ""
    planning_job_id: str | None = None
    plan_id: str | None = None
    job_status: str = ""
    #: 放行之后**自动往下推**了没有（契约 v21 第二十一节）。
    auto_push: bool = False
    #: 自动推进现在到哪一步（人话）。
    stage: str = ""
    #: 自动推进没开成的原因（开成了就是空）。
    auto_push_note: str = ""


class HumanDecisionView(Record):
    """人的结论。客户视图只说明"已有人给出结论"，不含结论正文与依据。"""

    decision_id: str
    task_id: str
    run_id: str
    decided_at: datetime
    decided_by: str = ""
    question: str = ""
    conclusion: str = ""
    basis: str = ""


def _message(request: StartRequest) -> str:
    if request.status == "waiting_release":
        return "已请求推进，等有权的人放行。"
    if request.status == "released":
        return "已放行，已按新的安排推进。"
    if request.status == "declined":
        return "这次请求没有放行：" + (request.declined_reason or "有权的人没有同意")
    return ""


def _view(request: StartRequest, *, decision_available: bool = False,
          with_basis: bool = False) -> StartRequestView:
    return StartRequestView(
        request_id=request.request_id, task_id=request.task_id, kind=request.kind,
        status=request.status, requested_at=request.requested_at,
        waiting_for_release=request.status == "waiting_release",
        released_at=request.released_at, planning_job_id=request.planning_job_id,
        decision_available=decision_available, message=_message(request),
        selected_model=getattr(request, "model_key", "") or "",
        released_by=getattr(request, "released_by", "") or "",
        # 放行依据是**放行人的内部过程**：只给有"人批准"权限的主体看（既有纪律不变）。
        release_basis=(getattr(request, "release_basis", "") or "") if with_basis else "",
        auto_push=bool(getattr(request, "auto_push", False)),
        auto_push_stage=getattr(request, "auto_push_stage", "") or "",
        auto_push_note=getattr(request, "auto_push_note", "") or "",
        job_status=getattr(request, "job_status", "") or "",
        execution_mode=getattr(request, "execution_mode", "plan") or "plan",
        execution_mode_label=EXECUTION_MODE_LABELS.get(
            getattr(request, "execution_mode", "plan") or "plan", EXECUTION_MODE_LABELS["plan"]))


def _default_authorization(identity: Identity):
    """租户配置里写明的默认执行授权；没写就是没写（不降级）。"""
    from ..tenancy import get_tenant

    return get_tenant(identity.tenant_id).default_authorization


def _require_configured_authorization(identity: Identity):
    authorization = _default_authorization(identity)
    if not authorization.configured:
        raise service.ServiceError(
            contract.ERROR_FORBIDDEN, "尚未配置可用授权，无法受理启动请求")
    return authorization


def _decision_ids(store, task_id: str) -> set[str]:
    return {item.decision_id for item in list_human_decisions(store, task_id)}


def request_start(task_id: str, body: CreateStartRequest, identity: Identity) -> StartRequestView:
    """客户提出启动请求。这只是提出请求，事情还没有开始跑。"""
    require_scope(identity, contract.SCOPE_RUN)
    task = tasks.get_task(task_id, identity)
    _require_configured_authorization(identity)
    if body.kind == "redo" and not (body.decision_id or "").strip():
        raise service.ServiceError(
            contract.ERROR_INVALID, "按新要求重做需要指明所依据的人的结论")
    # 客户可以指定这次用哪个模型，但只能是目录里已登记的模型（契约第十三节）。
    from .project_api import check_model_choice

    model_key = check_model_choice(getattr(body, "model_key", "") or "")
    with tasks._store(identity, contract.SCOPE_RUN) as store:
        if body.kind == "redo":
            decision = get_human_decision(store, body.decision_id)
            if decision.task_id != task_id:
                raise service.ServiceError(contract.ERROR_NOT_FOUND, "没有这条结论")
        request = create_start_request(
            store, task_id, task.current_revision_id,
            client_request_id=body.client_request_id, requested_by=identity.principal,
            kind=body.kind, decision_id=body.decision_id, model_key=model_key,
            execution_mode=getattr(body, "execution_mode", "plan") or "plan")
        available = _decision_ids(store, task_id)
    return _view(request, decision_available=bool(request.decision_id) or bool(available))


def list_starts(task_id: str, identity: Identity) -> tuple[StartRequestView, ...]:
    require_scope(identity, contract.SCOPE_READ)
    with tasks._store(identity, contract.SCOPE_READ) as store:
        tasks._require_task_visible_by_id(store, task_id, identity)
        requests = list_start_requests(store, task_id)
        available = _decision_ids(store, task_id)
    # 放行依据只给有"人批准"权限的主体（内部过程不外泄，既有纪律不变）。
    with_basis = identity.can(contract.SCOPE_APPROVE)
    return tuple(_view(item, decision_available=bool(item.decision_id) or bool(available),
                       with_basis=with_basis)
                 for item in requests)


def _revise_with_decision(store, task_id: str, revision_id: str, decision: HumanDecision) -> str:
    """按人的结论产生新版本：结论写进要求与目标，旧运行不会被恢复。"""
    revision = store.get_revision(revision_id)
    kept = {name: getattr(revision, name) for name in RevisionSpec.model_fields}
    spec = RevisionSpec.model_validate({
        **kept,
        "request_text": revision.request_text + "\n\n【人的结论】" + decision.conclusion,
        "objective": revision.objective + "（按人的结论调整：" + decision.conclusion + "）",
    })
    new_revision = store.revise(task_id, revision_id, spec,
                                client_request_id="redo:" + decision.decision_id)
    return new_revision.revision_id


def release_start(request_id: str, body: ReleaseStartRequest, identity: Identity) -> ReleaseOutcome:
    """放行：只有带"人批准"权限的主体能放行，放行后才产生规划作业。"""
    require_scope(identity, contract.SCOPE_APPROVE)
    authorization = _require_configured_authorization(identity)
    from .. import preauth
    from ..settings import get_settings
    from ..tasks.api_models import CreatePlanningJobRequest
    from ..tasks.planning_jobs import create_job, get_job, run_job

    with tasks._store(identity, contract.SCOPE_RUN) as store:
        request = get_start_request(store, request_id)
        tasks._require_task_visible_by_id(store, request.task_id, identity)
        if request.status == "released":
            job = get_job(store, request.planning_job_id) if request.planning_job_id else None
            # 已经放行过：把**当时落库的留档**原样带回来（不重新推演、不覆盖事实）。
            return _outcome(request, job, released_by=request.released_by,
                            released_at=request.released_at, basis=request.release_basis,
                            auto_push=bool(getattr(request, "auto_push", False)),
                            stage=getattr(request, "auto_push_stage", "") or "",
                            auto_push_note=getattr(request, "auto_push_note", "") or "")
        if request.status != "waiting_release":
            raise service.ServiceError(contract.ERROR_CONFLICT, "这条请求不在等待放行")
        # 模型来源：这次请求钉的 → 任务上钉的 → 租户默认授权写的 → 服务端默认。
        # 取到之后仍然要过授权校验：覆盖不到就明确拒绝，不静默换模型（契约第十三节）。
        task = store.get_task(request.task_id)
        model_key = (getattr(request, "model_key", "") or ""
                     or getattr(task, "model_key", "") or ""
                     or authorization.model_key or get_settings().ap_default_model)
        from .project_api import check_model_choice

        model_key = check_model_choice(model_key)
        decision = preauth.check("model." + model_key, preauth_id=authorization.preauth_id,
                                 tenant_id=identity.tenant_id)
        if not decision.allowed:
            raise service.ServiceError(
                contract.ERROR_FORBIDDEN, "默认授权不覆盖这次调用：" + decision.reason)
        revision_id = request.revision_id
        if request.kind == "redo":
            if not request.decision_id:
                raise service.ServiceError(contract.ERROR_INVALID, "这次重做没有指明人的结论")
            human = get_human_decision(store, request.decision_id)
            revision_id = _revise_with_decision(store, request.task_id, request.revision_id, human)
        # 执行方式（E2 段 4）：客户挑了「执行期模型执行」就走那一档；
        # 没挑（默认「按计划执行」）就走原来那条自动推进——行为与从前一模一样。
        if (getattr(request, "execution_mode", "plan") or "plan") == "agent":
            from . import agent_execution

            revision = store.get_revision(revision_id)
            task = store.get_task(request.task_id)
            result, note = agent_execution.release_as_agent(
                store, task, revision, request=request, authorization=authorization,
                model_key=model_key, actor=identity.principal)
            if result is None:
                raise service.ServiceError(contract.ERROR_CONFLICT, note)
            released = release_start_request(store, request.request_id,
                                             released_by=identity.principal, basis=body.basis,
                                             auto_push=True, auto_push_stage="执行期模型执行中",
                                             auto_push_note=note)
            return ReleaseOutcome(
                request=_view(released), released_by=identity.principal,
                released_at=released.released_at, basis=body.basis,
                auto_push=True, stage="执行期模型执行中", auto_push_note=note)
        # 放行之后**自动往下推**（契约 v21 第二十一节）：能推就开自动推进，
        # 规划由推进配置自己带起来——不再另起一个没人管的规划作业。
        from . import auto_push

        revision = store.get_revision(revision_id)
        task = store.get_task(request.task_id)
        continuation, note = auto_push.open_push(
            store, task, revision, authorization, actor=identity.principal,
            model_key=model_key)
        if continuation is not None:
            stage, stage_label = auto_push.stage_of(continuation)
            released = release_start_request(store, request.request_id,
                                             released_by=identity.principal, basis=body.basis,
                                             auto_push=True, auto_push_stage=stage_label)
            return ReleaseOutcome(
                request=_view(released), released_by=identity.principal,
                released_at=released.released_at, basis=body.basis,
                auto_push=True, stage=stage_label or "已开始推进", auto_push_note=note)
        ticket, job = create_job(store, request.task_id, CreatePlanningJobRequest(
            client_request_id="release:" + request.request_id,
            expected_revision_id=revision_id,
            preauth_id=authorization.preauth_id,
            model_key=model_key,
            dry=authorization.dry))
        if job is not None:
            job = run_job(store, job.job_id)
        else:
            job = get_job(store, ticket.job_id)
        released = release_start_request(store, request.request_id,
                                         released_by=identity.principal, basis=body.basis,
                                         planning_job_id=job.job_id,
                                         auto_push=False, auto_push_note=note,
                                         job_status=getattr(job, "status", "") or "")
    return _outcome(released, job, released_by=identity.principal,
                    released_at=released.released_at, basis=body.basis,
                    auto_push=False, auto_push_note=note)


def _outcome(request: StartRequest, job, *, released_by: str,
             released_at: datetime | None, basis: str,
             auto_push: bool = False, stage: str = "",
             auto_push_note: str = "") -> ReleaseOutcome:
    return ReleaseOutcome(
        request=_view(request), released_by=released_by, released_at=released_at, basis=basis,
        planning_job_id=request.planning_job_id or "",
        plan_id=getattr(job, "plan_id", None) or "",
        job_status=getattr(job, "status", "") or "",
        auto_push=auto_push, stage=stage, auto_push_note=auto_push_note)


def record_decision(task_id: str, body: RecordHumanDecisionRequest,
                    identity: Identity) -> HumanDecisionView:
    """记录人的结论。结论落档不等于事情跑起来：还需要一次显式的重做与放行。"""
    require_scope(identity, contract.SCOPE_APPROVE)
    tasks.get_task(task_id, identity)
    with tasks._store(identity, contract.SCOPE_RUN) as store:
        run = store.get_run(body.run_id)
        if run.task_id != task_id:
            raise service.ServiceError(contract.ERROR_NOT_FOUND, "没有这条运行")
        if str(run.status) != "waiting_decision":
            raise service.ServiceError(
                contract.ERROR_CONFLICT, "这条运行不在等待决定的状态")
        decision = record_human_decision(
            store, task_id, body.run_id, question=body.question, conclusion=body.conclusion,
            basis=body.basis, decided_by=identity.principal,
            client_request_id=body.client_request_id)
    return _decision_view(decision, identity)


def list_decisions(task_id: str, identity: Identity) -> tuple[HumanDecisionView, ...]:
    require_scope(identity, contract.SCOPE_READ)
    with tasks._store(identity, contract.SCOPE_READ) as store:
        tasks._require_task_visible_by_id(store, task_id, identity)
        decisions = list_human_decisions(store, task_id)
    return tuple(_decision_view(item, identity) for item in decisions)


def _decision_view(decision: HumanDecision, identity: Identity) -> HumanDecisionView:
    """客户只看到"已有人给出结论"；结论正文与依据只给有权的人看。"""
    if identity.can(contract.SCOPE_APPROVE):
        return HumanDecisionView(
            decision_id=decision.decision_id, task_id=decision.task_id, run_id=decision.run_id,
            decided_at=decision.decided_at, decided_by=decision.decided_by,
            question=decision.question, conclusion=decision.conclusion, basis=decision.basis)
    return HumanDecisionView(
        decision_id=decision.decision_id, task_id=decision.task_id, run_id=decision.run_id,
        decided_at=decision.decided_at)
