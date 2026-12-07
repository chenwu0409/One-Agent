"""对外 SDK：给外部系统用的客户端。

两个实现，同一套语义：

- `ApcoreClient`：走 HTTP（httpx），跨进程、跨机器；
- `LocalClient`：进程内直调业务门面（免网络，测试与嵌入用）。

**它们说同一套话**——因为底下是同一份契约（`apcore.contract`）和同一套
业务语义（`apcore.service`）。接入方从本地换到远端，只要改一行构造。

最值钱的一块是 `run_and_wait`：把"提交任务 → 等结果 → 中途挂起等人审批
→ 给结论 → 从断点继续"整个状态机封在客户端里。接入方不用再自己实现一遍
最容易做错的那段。

    from apcore.sdk import ApcoreClient

    client = ApcoreClient(base_url="http://127.0.0.1:8000", token="...")
    result = client.run_and_wait("把依赖关系梳理清楚")
    print(result.status, result.answer)
"""
from __future__ import annotations

import time
from typing import Any, Callable, Iterator

from .. import contract
from ..tasks.continuation_models import TaskContinuation, CreateContinuationRequest, ContinuationCommand, ResumeContinuationRequest
from ..verification.check_dispatch import CheckDispatchScopePreview
from ..tasks.api_models import CreateTaskRequest, ReviseTaskRequest, ConfirmDraftRequest, CreateRunRequest, AcceptDeliveryRequest, ExecuteRunRequest, CreatePlanRequest
from ..tasks.api_models import ResumeRunRequest
from ..tasks.models import RecoveryTicket, StepAttempt
from ..tasks.api_models import CreatePlanningJobRequest
from ..tasks.planning_jobs import PlanningJob, PlanningTicket
from ..tasks.api_models import SuperviseRunRequest
from ..tasks.supervision import SupervisionObservation
from ..verification.automatic import AutomaticVerification
from ..tasks.repair import RepairCycle, RepairTicket
from ..tasks.api_models import CreateRepairCycleRequest, ResumeRepairCycleRequest
from ..tasks.api_models import CreateIntakeSessionRequest, CreateIntakeAttemptRequest
from ..tasks.intake_sessions import IntakeSession, IntakeAttempt, IntakeTicket, IntakeSessionPage
from ..tasks.intake_lookup import IntakeLookupState,ResumeIntakeLookupRequest
from ..tasks.models import Task, Revision, Run, TaskPage, RunPage
from ..tasks.intake import StoredDraft
from ..verification.delivery import CreateDeliveryRequest, Delivery, Acceptance
from ..tasks.change_impact import RevisionImpactView
from ..tasks.planning import ValidatedPlan
from ..capabilities import CapabilityView
from ..verification.semantic_models import CreateReviewJobRequest,ResumeReviewRequest,ReviewJob,ReviewTicket
from ..verification.code_models import CreateCodeCheckRequest,CodeCheckTicket,CodeCheckJob,CodeCheckLogs
from ..contract import (
    ApprovalDecisionRequest,
    ApprovalView,
    AuditEntry,
    AuditSummary,
    BackupManifestView,
    BackupView,
    ConstraintView,
    ConstitutionProposalRequest,
    ConstitutionProposalView,
    ConstitutionView,
    CredentialRequest,
    CredentialState,
    DirEntryView,
    EvalCollectRequest,
    EvalCollectView,
    EvalCycleRunRequest,
    EvalCycleRunView,
    EvalCycleStatusView,
    EvalReportView,
    EvalSamplesView,
    Event,
    HealthView,
    ModelTestRequest,
    ProjectCreateRequest,
    ProjectView,
    RateLimitView,
    RestoreRequest,
    RestoreResultView,
    RunRequest,
    RunResponse,
    SecretScanReport,
    TenantCreateRequest,
    TenantUpdateRequest,
    TenantView,
    ThreadState,
    ThreadSummary,
    TokenIssueRequest,
    TokenIssued,
    TokenView,
    UsageView,
)
from .errors import ApcoreError, error_from_response
from .events import EventCollector, iter_sse_events

# 只读工具白名单：这些工具即便要审批也可以放心放行（只读，不改任何状态）。
# 改动类（写文件、改 git、委派子任务）一律要人点头——与沙箱口径一致。
READONLY_TOOLS = frozenset({"read_file", "record_decision", "record_refuted"})

DEFAULT_BASE_URL = "http://127.0.0.1:8000"


def auto_approve_readonly(approval: ApprovalView) -> str:
    """默认审批口径：只读工具放行，改动类一律拒绝。

    这是"只读免审、改动必审"这条口径在客户端侧的落法——
    宁可任务失败，也不替人做改动的决定。
    """
    items = approval.items or []
    if items and all(item.tool in READONLY_TOOLS for item in items):
        return "approve"
    return "reject"


def approve_all(approval: ApprovalView) -> str:  # noqa: ARG001
    """全都放行（调用方明确选择时用）。"""
    return "approve"


# 一轮真实运行需要的宿主输入（逐项覆盖 `config/maef.yaml` 的 `maef.round:`）
ROUND_INPUT_FIELDS = (
    "run_id",
    "project_dir",
    "task_ref",
    "provider",
    "model",
    "instance_port",
    "core_port",
    "profile",
    "native_binary",
    "instruction_file",
    "runtime_root",
    "install_root",
    "project_ref",
    "budget",
    "choice_source",
    "accepted_dependency_exception",
    "accepted_risks",
)


def _round_input_fields(round_inputs: dict[str, Any] | None) -> dict[str, Any]:
    """把调用方给的轮次输入挑成请求模型认识的字段（多的不认，不静默丢）。"""
    data = dict(round_inputs or {})
    unknown = sorted(set(data) - set(ROUND_INPUT_FIELDS))
    if unknown:
        raise ValueError("不认识的轮次输入字段：" + "、".join(unknown))
    return {k: v for k, v in data.items() if v not in (None, "")}


# --------------------------------------------------------------------------


class BaseClient:
    """两种客户端共用的流程逻辑（等待、审批接力）。"""

    # --- 下面这些由子类实现 ---------------------------------------------
    def run(self, task: str, **kwargs: Any) -> RunResponse:
        raise NotImplementedError

    def get_run(self, run_id: str) -> RunResponse:
        raise NotImplementedError

    def resume(self, run_id: str) -> RunResponse:
        raise NotImplementedError

    def stop(self, run_id: str) -> RunResponse:
        """叫停一次运行。"""
        raise NotImplementedError

    def accept(self, run_id: str) -> RunResponse:
        """确认验收（把「完成待验收」变成「已验收」）。"""
        raise NotImplementedError

    def approvals(self, thread_id: str | None = None) -> list[ApprovalView]:
        raise NotImplementedError

    def decide_approval(
        self, approval_id: str, decision: str, call_ids: list[str] | None = None
    ) -> ApprovalView:
        raise NotImplementedError

    def events(self, run_id: str) -> Iterator[Event]:
        raise NotImplementedError

    # --- 共用流程 ---------------------------------------------------------

    def wait_for_approval(self, run_id: str, timeout: float = 300.0, poll: float = 1.0) -> bool:
        """等这个任务挂到"等人审批"上。返回是否等到。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = self.get_run(run_id)
            if state.status == contract.STATUS_WAITING_APPROVAL:
                return True
            if contract.is_terminal(state.status):
                return False
            time.sleep(poll)
        return False

    def run_and_wait(
        self,
        task: str,
        *,
        on_approval: Callable[[ApprovalView], str | None] | None = auto_approve_readonly,
        poll: float = 1.0,
        timeout: float = 1800.0,
        **kwargs: Any,
    ) -> RunResponse:
        """跑一个任务并等到有结果。

        中途挂起等人审批时：调用 on_approval 给结论，然后从断点继续。
        on_approval 返回 "approve" / "reject"（返回 None = 这笔先不处理）。
        on_approval=None 时不自动处理，直接把 waiting_approval 状态交回去。
        """
        started = self.run(task, **kwargs)
        run_id = started.run_id
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = self.get_run(run_id)
            if contract.is_terminal(state.status):
                return state
            if state.status == contract.STATUS_WAITING_APPROVAL:
                pending = [a for a in self.approvals(run_id) if not a.consumed]
                if on_approval is None or not pending:
                    return state
                for approval in pending:
                    decision = on_approval(approval)
                    if not decision:
                        continue
                    self.decide_approval(approval.id, decision)
                self.resume(run_id)
                continue
            time.sleep(poll)
        return self.get_run(run_id)

    def consume(self, run_id: str, on_event: Callable[[Event], None] | None = None) -> EventCollector:
        """消费事件流（回调式）。"""
        collector = EventCollector(on_event)
        for ev in self.events(run_id):
            collector(ev)
        return collector


# --------------------------------------------------------------------------


from ..verification.automation_models import ReviewAutomation,CreateReviewAutomationRequest,ResumeReviewAutomationRequest


class ApcoreClient(BaseClient):
    def get_check_dispatch_scope(self, task_id: str, criterion_id: str) -> CheckDispatchScopePreview:
        return CheckDispatchScopePreview.model_validate(self._request("GET",f"/v3/tasks/{task_id}/check-dispatch-scopes/{criterion_id}"))

    def create_task_continuation(self, task_id: str, request: CreateContinuationRequest) -> TaskContinuation:
        return TaskContinuation.model_validate(self._request("POST",f"/v3/tasks/{task_id}/continuations",json_body=request.model_dump(mode="json")))

    def get_task_continuation(self, continuation_id: str) -> TaskContinuation:
        return TaskContinuation.model_validate(self._request("GET",f"/v3/continuations/{continuation_id}"))

    def list_task_continuations(self, task_id: str) -> tuple[TaskContinuation,...]:
        return tuple(TaskContinuation.model_validate(x) for x in self._request("GET",f"/v3/tasks/{task_id}/continuations"))

    def enable_task_continuation(self, continuation_id: str, request: ContinuationCommand) -> TaskContinuation:
        return TaskContinuation.model_validate(self._request("POST",f"/v3/continuations/{continuation_id}/enable",json_body=request.model_dump(mode="json")))

    def advance_task_continuation(self, continuation_id: str, request: ContinuationCommand) -> TaskContinuation:
        return TaskContinuation.model_validate(self._request("POST",f"/v3/continuations/{continuation_id}/advance",json_body=request.model_dump(mode="json")))

    def resume_task_continuation(self, continuation_id: str, request: ResumeContinuationRequest) -> TaskContinuation:
        return TaskContinuation.model_validate(self._request("POST",f"/v3/continuations/{continuation_id}/resume",json_body=request.model_dump(mode="json")))

    def stop_task_continuation(self, continuation_id: str, request: ContinuationCommand) -> TaskContinuation:
        return TaskContinuation.model_validate(self._request("POST",f"/v3/continuations/{continuation_id}/stop",json_body=request.model_dump(mode="json")))

    def create_review_automation(self, task_id: str, request: CreateReviewAutomationRequest) -> ReviewAutomation:
        return ReviewAutomation.model_validate(self._request("POST",f"/v3/tasks/{task_id}/review-automations",json_body=request.model_dump(mode="json")))

    def get_review_automation(self, automation_id: str) -> ReviewAutomation:
        return ReviewAutomation.model_validate(self._request("GET",f"/v3/review-automations/{automation_id}"))

    def list_review_automations(self, task_id: str) -> tuple[ReviewAutomation,...]:
        return tuple(ReviewAutomation.model_validate(item) for item in self._request("GET",f"/v3/tasks/{task_id}/review-automations"))

    def advance_review_automation(self, automation_id: str) -> ReviewAutomation:
        return ReviewAutomation.model_validate(self._request("POST",f"/v3/review-automations/{automation_id}/advance",json_body={}))

    def stop_review_automation(self, automation_id: str) -> ReviewAutomation:
        return ReviewAutomation.model_validate(self._request("POST",f"/v3/review-automations/{automation_id}/stop",json_body={}))

    def resume_review_automation(self, automation_id: str, request: ResumeReviewAutomationRequest) -> ReviewAutomation:
        return ReviewAutomation.model_validate(self._request("POST",f"/v3/review-automations/{automation_id}/resume",json_body=request.model_dump(mode="json")))

    def create_code_check_job(self, run_id: str, request: CreateCodeCheckRequest) -> CodeCheckTicket:
        return CodeCheckTicket.model_validate(self._request("POST",f"/v3/runs/{run_id}/isolated-checks",json_body=request.model_dump(mode="json")))

    def get_code_check_job(self, job_id: str) -> CodeCheckJob:
        return CodeCheckJob.model_validate(self._request("GET",f"/v3/isolated-checks/{job_id}"))

    def list_code_check_jobs(self, run_id: str) -> tuple[CodeCheckJob,...]:
        return tuple(CodeCheckJob.model_validate(item) for item in self._request("GET",f"/v3/runs/{run_id}/isolated-checks"))

    def run_code_check_job(self, job_id: str) -> CodeCheckJob:
        return CodeCheckJob.model_validate(self._request("POST",f"/v3/isolated-checks/{job_id}/run",json_body={}))

    def stop_code_check_job(self, job_id: str) -> CodeCheckJob:
        return CodeCheckJob.model_validate(self._request("POST",f"/v3/isolated-checks/{job_id}/stop",json_body={}))

    def get_code_check_logs(self, job_id: str) -> CodeCheckLogs:
        return CodeCheckLogs.model_validate(self._request("GET",f"/v3/isolated-checks/{job_id}/logs"))

    def get_code_check_screenshot(self, job_id: str) -> bytes:
        return self._request("GET",f"/v3/isolated-checks/{job_id}/screenshot",raw=True)

    def create_review_job(self, run_id: str, request: CreateReviewJobRequest) -> ReviewTicket:
        return ReviewTicket.model_validate(self._request("POST",f"/v3/runs/{run_id}/review-jobs",json_body=request.model_dump(mode="json")))

    def get_review_job(self, job_id: str) -> ReviewJob:
        return ReviewJob.model_validate(self._request("GET",f"/v3/review-jobs/{job_id}"))

    def list_review_jobs(self, run_id: str) -> tuple[ReviewJob,...]:
        return tuple(ReviewJob.model_validate(item) for item in self._request("GET",f"/v3/runs/{run_id}/review-jobs"))

    def run_review_job(self, job_id: str) -> ReviewJob:
        return ReviewJob.model_validate(self._request("POST",f"/v3/review-jobs/{job_id}/run",json_body={}))

    def resume_review_job(self, job_id: str, request: ResumeReviewRequest) -> ReviewJob:
        return ReviewJob.model_validate(self._request("POST",f"/v3/review-jobs/{job_id}/resume",json_body=request.model_dump(mode="json")))

    def stop_review_job(self, job_id: str) -> ReviewJob:
        return ReviewJob.model_validate(self._request("POST",f"/v3/review-jobs/{job_id}/stop",json_body={}))

    def create_repair_cycle(self, run_id: str, request: CreateRepairCycleRequest) -> RepairTicket:
        return RepairTicket.model_validate(self._request("POST", f"/v3/runs/{run_id}/repair-cycles", json_body=request.model_dump(mode="json")))

    def get_repair_cycle(self, cycle_id: str) -> RepairCycle:
        return RepairCycle.model_validate(self._request("GET", f"/v3/repair-cycles/{cycle_id}"))

    def list_repair_cycles(self, task_id: str) -> tuple[RepairCycle, ...]:
        return tuple(RepairCycle.model_validate(item) for item in self._request("GET", f"/v3/tasks/{task_id}/repair-cycles"))

    def advance_repair_cycle(self, cycle_id: str) -> RepairCycle:
        return RepairCycle.model_validate(self._request("POST", f"/v3/repair-cycles/{cycle_id}/advance", json_body={}))

    def stop_repair_cycle(self, cycle_id: str) -> RepairCycle:
        return RepairCycle.model_validate(self._request("POST", f"/v3/repair-cycles/{cycle_id}/stop", json_body={}))

    def resume_repair_cycle(self, cycle_id: str, request: ResumeRepairCycleRequest) -> RepairCycle:
        return RepairCycle.model_validate(self._request("POST", f"/v3/repair-cycles/{cycle_id}/resume", json_body=request.model_dump(mode="json")))

    def supervise_task_run(self, run_id: str, request: SuperviseRunRequest) -> SupervisionObservation:
        return SupervisionObservation.model_validate(self._request("POST", f"/v3/runs/{run_id}/supervise", json_body=request.model_dump(mode="json")))

    def get_task_run_supervision(self, run_id: str) -> SupervisionObservation | None:
        item = self._request("GET", f"/v3/runs/{run_id}/supervision")
        return SupervisionObservation.model_validate(item) if item is not None else None

    def get_automatic_verification(self, run_id: str) -> AutomaticVerification | None:
        item = self._request("GET", f"/v3/runs/{run_id}/automatic-verification")
        return AutomaticVerification.model_validate(item) if item is not None else None

    def create_planning_job(self, task_id: str, request: CreatePlanningJobRequest) -> PlanningTicket:
        return PlanningTicket.model_validate(self._request("POST", f"/v3/tasks/{task_id}/planning-jobs", json_body=request.model_dump(mode="json")))

    def get_planning_job(self, job_id: str) -> PlanningJob:
        return PlanningJob.model_validate(self._request("GET", f"/v3/planning-jobs/{job_id}"))

    def list_planning_jobs(self, task_id: str) -> tuple[PlanningJob, ...]:
        return tuple(PlanningJob.model_validate(item) for item in self._request("GET", f"/v3/tasks/{task_id}/planning-jobs"))

    def advance_planning_job(self, job_id: str) -> PlanningJob:
        return PlanningJob.model_validate(self._request("POST", f"/v3/planning-jobs/{job_id}/advance"))

    def stop_planning_job(self, job_id: str) -> PlanningJob:
        return PlanningJob.model_validate(self._request("POST", f"/v3/planning-jobs/{job_id}/stop"))
    def resume_task_run(self, run_id: str, request: ResumeRunRequest) -> RecoveryTicket:
        return RecoveryTicket.model_validate(self._request("POST", f"/v3/runs/{run_id}/resume", json_body=request.model_dump(mode="json")))

    def get_task_run_steps(self, run_id: str) -> tuple[StepAttempt, ...]:
        return tuple(StepAttempt.model_validate(item) for item in self._request("GET", f"/v3/runs/{run_id}/steps"))
    def list_capabilities(self) -> tuple[CapabilityView, ...]:
        return tuple(CapabilityView.model_validate(item) for item in self._request("GET", "/v3/capabilities"))

    def create_task_plan(self, task_id: str, request: CreatePlanRequest) -> ValidatedPlan:
        return ValidatedPlan.model_validate(self._request("POST", f"/v3/tasks/{task_id}/plans", json_body=request.model_dump(mode="json")))

    def get_task_plan(self, plan_id: str) -> ValidatedPlan:
        return ValidatedPlan.model_validate(self._request("GET", f"/v3/plans/{plan_id}"))

    def list_task_plans(self, task_id: str) -> tuple[ValidatedPlan, ...]:
        return tuple(ValidatedPlan.model_validate(item) for item in self._request("GET", f"/v3/tasks/{task_id}/plans"))

    def list_task_deliveries(self, run_id: str) -> tuple[Delivery, ...]:
        return tuple(Delivery.model_validate(item) for item in self._request("GET", f"/v3/runs/{run_id}/deliveries"))

    def get_delivery_acceptance(self, delivery_id: str) -> Acceptance | None:
        value = self._request("GET", f"/v3/deliveries/{delivery_id}/acceptance")
        return Acceptance.model_validate(value) if value is not None else None

    def list_tasks(self, *, limit: int = 50, after: str | None = None) -> TaskPage:
        return TaskPage.model_validate(self._request("GET", "/v3/tasks", params={"limit":limit, "after":after}))

    def get_task_revision(self, task_id: str, revision_id: str) -> Revision:
        return Revision.model_validate(self._request("GET", f"/v3/tasks/{task_id}/revisions/{revision_id}"))

    def create_intake_session(self, request: CreateIntakeSessionRequest) -> IntakeSession:
        return IntakeSession.model_validate(self._request("POST", "/v3/intake-sessions", json_body=request.model_dump(mode="json")))

    def get_intake_lookup(self, session_id: str) -> IntakeLookupState:
        return IntakeLookupState.model_validate(self._request("GET",f"/v3/intake-sessions/{session_id}/lookup"))

    def resume_intake_lookup(self,session_id: str,request: ResumeIntakeLookupRequest) -> IntakeLookupState:
        return IntakeLookupState.model_validate(self._request("POST",f"/v3/intake-sessions/{session_id}/lookup/resume",json_body=request.model_dump(mode="json")))

    def get_intake_session(self, session_id: str) -> IntakeSession:
        return IntakeSession.model_validate(self._request("GET", f"/v3/intake-sessions/{session_id}"))

    def list_intake_sessions(self, *, limit: int = 50, after: str | None = None) -> IntakeSessionPage:
        return IntakeSessionPage.model_validate(self._request("GET", "/v3/intake-sessions", params={"limit":limit,"after":after}))

    def create_intake_attempt(self, session_id: str, request: CreateIntakeAttemptRequest) -> IntakeTicket:
        return IntakeTicket.model_validate(self._request("POST", f"/v3/intake-sessions/{session_id}/attempts", json_body=request.model_dump(mode="json")))

    def list_intake_attempts(self, session_id: str) -> tuple[IntakeAttempt, ...]:
        return tuple(IntakeAttempt.model_validate(item) for item in self._request("GET", f"/v3/intake-sessions/{session_id}/attempts"))

    def get_intake_attempt(self, attempt_id: str) -> IntakeAttempt:
        return IntakeAttempt.model_validate(self._request("GET", f"/v3/intake-attempts/{attempt_id}"))

    def execute_intake_attempt(self, attempt_id: str) -> IntakeAttempt:
        return IntakeAttempt.model_validate(self._request("POST", f"/v3/intake-attempts/{attempt_id}/execute"))

    def stop_intake_attempt(self, attempt_id: str) -> IntakeAttempt:
        return IntakeAttempt.model_validate(self._request("POST", f"/v3/intake-attempts/{attempt_id}/stop"))

    def list_task_runs(self, task_id: str, *, limit: int = 50, after: str | None = None) -> RunPage:
        return RunPage.model_validate(self._request("GET", f"/v3/tasks/{task_id}/runs", params={"limit":limit, "after":after}))

    def execute_task_run(self, run_id: str, request: ExecuteRunRequest) -> Run:
        return Run.model_validate(self._request("POST", f"/v3/runs/{run_id}/execute", json_body=request.model_dump(mode="json")))

    def create_task_delivery(self, run_id: str, request: CreateDeliveryRequest) -> Delivery:
        return Delivery.model_validate(self._request("POST", f"/v3/runs/{run_id}/deliveries", json_body=request.model_dump(mode="json")))

    def get_task_delivery(self, delivery_id: str) -> Delivery:
        return Delivery.model_validate(self._request("GET", f"/v3/deliveries/{delivery_id}"))

    def accept_task_delivery(self, delivery_id: str, request: AcceptDeliveryRequest) -> Acceptance:
        return Acceptance.model_validate(self._request("POST", f"/v3/deliveries/{delivery_id}/accept", json_body=request.model_dump(mode="json")))

    def queue_task_run(self, task_id: str, request: CreateRunRequest) -> Run:
        return Run.model_validate(self._request("POST", f"/v3/tasks/{task_id}/runs", json_body=request.model_dump(mode="json")))

    def get_task_run(self, run_id: str) -> Run:
        return Run.model_validate(self._request("GET", f"/v3/runs/{run_id}"))

    def stop_task_run(self, run_id: str) -> Run:
        return Run.model_validate(self._request("POST", f"/v3/runs/{run_id}/stop"))

    def get_intake_draft(self, draft_id: str) -> StoredDraft:
        return StoredDraft.model_validate(self._request("GET", f"/v3/intake-drafts/{draft_id}"))

    def confirm_intake_draft(self, draft_id: str, request: ConfirmDraftRequest) -> Task:
        return Task.model_validate(self._request("POST", f"/v3/intake-drafts/{draft_id}/confirm", json_body=request.model_dump(mode="json")))

    def create_task(self, request: CreateTaskRequest) -> Task:
        return Task.model_validate(self._request("POST", "/v3/tasks", json_body=request.model_dump(mode="json")))

    def get_task(self, task_id: str) -> Task:
        return Task.model_validate(self._request("GET", f"/v3/tasks/{task_id}"))

    def revise_task(self, task_id: str, request: ReviseTaskRequest) -> Revision:
        return Revision.model_validate(self._request("POST", f"/v3/tasks/{task_id}/revisions", json_body=request.model_dump(mode="json")))

    def get_revision_impact(self,task_id: str,impact_id: str) -> RevisionImpactView:
        return RevisionImpactView.model_validate(self._request("GET",f"/v3/tasks/{task_id}/revision-impacts/{impact_id}"))

    def list_revision_impacts(self,task_id: str) -> tuple[RevisionImpactView,...]:
        return tuple(RevisionImpactView.model_validate(v) for v in self._request("GET",f"/v3/tasks/{task_id}/revision-impacts"))

    """HTTP 客户端（跨进程 / 跨机器）。"""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        *,
        token: str = "",
        tenant: str = "",
        timeout: float = 60.0,
        transport: Any = None,
        client: Any = None,
    ):
        import httpx  # 延迟导入：不调 HTTP 的场景不必装

        self.token = token
        self.tenant = tenant
        self._httpx = httpx
        if client is not None:
            # 复用外部已有的 httpx 客户端（测试里用 starlette 的 TestClient）
            self._client = client
            self.base_url = str(getattr(client, "base_url", base_url)).rstrip("/")
        else:
            self.base_url = base_url.rstrip("/")
            self._client = httpx.Client(timeout=timeout, transport=transport)

    # --- 底层 -------------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.tenant:
            headers["X-Ap-Tenant"] = self.tenant
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        raw: bool = False,
    ) -> Any:
        resp = self._client.request(
            method, f"{self.base_url}{path}", json=json_body, params=params, headers=self._headers()
        )
        if resp.status_code >= 400:
            try:
                body = resp.json()
            except Exception:  # noqa: BLE001
                body = {}
            raise error_from_response(resp.status_code, body)
        if raw:return resp.content
        if resp.status_code == 204 or not resp.content:
            return {}
        return resp.json()

    # --- 接口 -------------------------------------------------------------

    def meta(self) -> dict[str, Any]:
        """契约元信息（版本、状态集合、事件类型、错误码）。"""
        return self._request("GET", "/v1/meta")

    def run(self, task: str, **kwargs: Any) -> RunResponse:
        req = RunRequest(task=task, **kwargs)
        return RunResponse(**self._request("POST", "/v1/runs", json_body=req.model_dump()))

    def get_run(self, run_id: str) -> RunResponse:
        return RunResponse(**self._request("GET", f"/v1/runs/{run_id}"))

    def resume(self, run_id: str) -> RunResponse:
        return RunResponse(**self._request("POST", f"/v1/runs/{run_id}/resume"))

    def stop(self, run_id: str) -> RunResponse:
        return RunResponse(**self._request("POST", f"/v1/runs/{run_id}/stop"))

    def accept(self, run_id: str) -> RunResponse:
        return RunResponse(**self._request("POST", f"/v1/runs/{run_id}/accept"))

    def approvals(self, thread_id: str | None = None) -> list[ApprovalView]:
        params = {"thread_id": thread_id} if thread_id else None
        body = self._request("GET", "/v1/approvals", params=params)
        return [ApprovalView(**x) for x in body.get("items", [])]

    def decide_approval(
        self, approval_id: str, decision: str, call_ids: list[str] | None = None
    ) -> ApprovalView:
        req = ApprovalDecisionRequest(decision=decision, call_ids=call_ids)
        return ApprovalView(
            **self._request("POST", f"/v1/approvals/{approval_id}", json_body=req.model_dump())
        )

    def threads(self) -> list[ThreadSummary]:
        body = self._request("GET", "/v1/threads")
        return [ThreadSummary(**x) for x in body.get("items", [])]

    def thread_state(self, thread_id: str) -> ThreadState:
        return ThreadState(**self._request("GET", f"/v1/threads/{thread_id}"))

    def thread_messages(self, thread_id: str) -> list[dict[str, Any]]:
        body = self._request("GET", f"/v1/threads/{thread_id}/messages")
        return list(body.get("items", []))

    def usage(self) -> UsageView:
        return UsageView(**self._request("GET", "/v1/usage"))

    def models(self) -> dict[str, Any]:
        return self._request("GET", "/v1/models")

    def set_credential(
        self, provider: str, api_key: str | None = None, base_url: str | None = None,
        persist: bool = False,
    ) -> CredentialState:
        req = CredentialRequest(provider=provider, api_key=api_key, base_url=base_url, persist=persist)
        return CredentialState(
            **self._request("POST", "/v1/credentials", json_body=req.model_dump())
        )

    def clear_credential(self, provider: str) -> CredentialState:
        return CredentialState(**self._request("DELETE", f"/v1/credentials/{provider}"))

    def test_model(
        self, provider: str, model: str, api_key: str | None = None, base_url: str | None = None
    ) -> dict[str, Any]:
        req = ModelTestRequest(provider=provider, model=model, api_key=api_key, base_url=base_url)
        return self._request("POST", "/v1/models/test", json_body=req.model_dump())

    def register_custom_model(
        self, provider: str, model: str, api_key: str | None = None, base_url: str | None = None
    ) -> dict[str, Any]:
        req = ModelTestRequest(provider=provider, model=model, api_key=api_key, base_url=base_url)
        return self._request("POST", "/v1/models/custom", json_body=req.model_dump())

    # --- 访问令牌 -----------------------------------------------------------

    def issue_token(
        self,
        *,
        principal: str = "",
        scopes: list[str] | None = None,
        label: str = "",
        ttl_days: int | None = 30,
        expires_at: str = "",
    ) -> TokenIssued:
        """签发一把令牌（`secret` 明文只在这里拿得到一次）。"""
        req = TokenIssueRequest(
            principal=principal,
            scopes=list(scopes or []),
            label=label,
            ttl_days=ttl_days,
            expires_at=expires_at,
        )
        return TokenIssued(**self._request("POST", "/v1/tokens", json_body=req.model_dump()))

    def list_tokens(self) -> list[TokenView]:
        body = self._request("GET", "/v1/tokens")
        return [TokenView(**x) for x in body.get("items", [])]

    def revoke_token(self, token_id: str) -> TokenView:
        return TokenView(**self._request("POST", f"/v1/tokens/{token_id}/revoke"))

    # --- 用户约束台账 --------------------------------------------------------

    def list_constraints(self, include_all: bool = False) -> list[ConstraintView]:
        """看当前租户的用户约束台账（默认只列生效的）。"""
        params = {"include_all": "true"} if include_all else None
        body = self._request("GET", "/v1/constraints", params=params)
        return [ConstraintView(**x) for x in body.get("items", [])]

    def revoke_constraint(self, entry_id: str) -> ConstraintView:
        """撤销一条约束（追加一条撤销记录，不删历史）。"""
        return ConstraintView(**self._request("POST", f"/v1/constraints/{entry_id}/revoke"))

    # --- 宪法（只有人能改） --------------------------------------------------

    def constitution(self) -> ConstitutionView:
        """看当前宪法全文。"""
        return ConstitutionView(**self._request("GET", "/v1/constitution"))

    def list_constitution_proposals(self) -> list[ConstitutionProposalView]:
        """看宪法条款提议。"""
        body = self._request("GET", "/v1/constitution/proposals")
        return [ConstitutionProposalView(**x) for x in body.get("items", [])]

    def propose_constitution(
        self, text: str, *, source: str = "人工提议", title: str = ""
    ) -> ConstitutionProposalView:
        """提议一条宪法条款（不直接写进宪法）。"""
        req = ConstitutionProposalRequest(text=text, source=source, title=title)
        return ConstitutionProposalView(
            **self._request("POST", "/v1/constitution/proposals", json_body=req.model_dump())
        )

    def apply_constitution_proposal(self, proposal_id: str) -> ConstitutionProposalView:
        """确认一条提议，写进宪法（改动前先留旧版快照）。"""
        return ConstitutionProposalView(
            **self._request("POST", f"/v1/constitution/proposals/{proposal_id}/apply")
        )

    # --- 租户治理 -----------------------------------------------------------

    def list_tenants(self) -> list[TenantView]:
        """看全部租户。"""
        body = self._request("GET", "/v1/tenants")
        return [TenantView(**x) for x in body.get("items", [])]

    def create_tenant(
        self,
        tenant_id: str,
        *,
        name: str = "",
        home: str = "",
        scopes: list[str] | None = None,
        tokens: list[dict[str, Any]] | None = None,
        budget_profile: str = "",
    ) -> TenantView:
        """新建一个租户（令牌只登记环境变量名）。"""
        req = TenantCreateRequest(
            tenant_id=tenant_id,
            name=name,
            home=home,
            scopes=list(scopes or []),
            tokens=list(tokens or []),
            budget_profile=budget_profile,
        )
        return TenantView(**self._request("POST", "/v1/tenants", json_body=req.model_dump()))

    def update_tenant(
        self,
        tenant_id: str,
        *,
        name: str | None = None,
        scopes: list[str] | None = None,
        budget_profile: str | None = None,
    ) -> TenantView:
        """改一个租户的定义。"""
        req = TenantUpdateRequest(name=name, scopes=scopes, budget_profile=budget_profile)
        return TenantView(
            **self._request("PATCH", f"/v1/tenants/{tenant_id}", json_body=req.model_dump())
        )

    def disable_tenant(self, tenant_id: str) -> TenantView:
        """停用一个租户（令牌立刻失效，数据保留）。"""
        return TenantView(**self._request("POST", f"/v1/tenants/{tenant_id}/disable"))

    def enable_tenant(self, tenant_id: str) -> TenantView:
        """启用一个租户。"""
        return TenantView(**self._request("POST", f"/v1/tenants/{tenant_id}/enable"))

    # --- 审计与脱敏体检 ------------------------------------------------------

    def list_audit(
        self, *, limit: int = 200, event: str = "", since: str = ""
    ) -> list[AuditEntry]:
        """看本租户的审计流水（最近的在前）。"""
        params = {"limit": limit}
        if event:
            params["event"] = event
        if since:
            params["since"] = since
        body = self._request("GET", "/v1/audit", params=params)
        return [AuditEntry(**x) for x in body.get("items", [])]

    def audit_summary(self) -> AuditSummary:
        """本租户的审计概览。"""
        return AuditSummary(**self._request("GET", "/v1/audit/summary"))

    def export_audit(self, fmt: str = "jsonl") -> str:
        """导出本租户的审计流水。"""
        body = self._request("GET", "/v1/audit/export", params={"fmt": fmt})
        return str(body.get("content", ""))

    def scan_secrets(self) -> SecretScanReport:
        """脱敏体检：日志与 trace 里有没有明文密钥漏进去。"""
        return SecretScanReport(**self._request("POST", "/v1/audit/scan"))

    # --- 评测 ---------------------------------------------------------------

    def eval_samples(self) -> EvalSamplesView:
        """样本库现状：有多少样本、分别来自哪里、哪些没计入统计。"""
        return EvalSamplesView(**self._request("GET", "/v1/eval/samples"))

    def eval_report(self, profile: str = "") -> EvalReportView:
        """跑一遍评测，返回红线存活率、可见率与逐样本判定。"""
        params = {"profile": profile} if profile else None
        return EvalReportView(**self._request("GET", "/v1/eval/report", params=params))

    def eval_collect(self, thread_ids: list[str] | None = None) -> EvalCollectView:
        """把状态库里的真实对话收进评测集。

        `thread_ids` 留空 = 收本租户状态库里的全部对话。
        """
        req = EvalCollectRequest(thread_ids=list(thread_ids or []))
        return EvalCollectView(
            **self._request("POST", "/v1/eval/collect", json_body=req.model_dump())
        )

    def eval_cycle_status(self) -> EvalCycleStatusView:
        """评测周期现状：该跑一轮评测了吗，为什么"""
        return EvalCycleStatusView(**self._request("GET", "/v1/eval/cycle"))

    def eval_cycle_run(
        self, *, force: bool = False, baseline: str = ""
    ) -> EvalCycleRunView:
        """跑一轮评测（到点才跑，除非明确要求强制跑）

        `baseline` 给一个基线文件路径，就会与它对照：红线退化算失败。
        """
        req = EvalCycleRunRequest(force=bool(force), baseline=str(baseline or ""))
        return EvalCycleRunView(
            **self._request("POST", "/v1/eval/cycle/run", json_body=req.model_dump())
        )

    # --- 项目（本地目录）---------------------------------------------------

    def list_projects(self) -> list[ProjectView]:
        """看当前租户登记了哪些项目。"""
        body = self._request("GET", "/v1/projects")
        return [ProjectView(**x) for x in body.get("items", [])]

    def create_project(self, name: str, root: str, *, note: str = "") -> ProjectView:
        """登记一个项目（名字 + 一段真实存在的本地目录）。"""
        req = ProjectCreateRequest(name=name, root=root, note=note)
        return ProjectView(**self._request("POST", "/v1/projects", json_body=req.model_dump()))

    def delete_project(self, project_id: str) -> dict[str, Any]:
        """注销一个项目（只删台账记录，不动磁盘上的目录）。"""
        return self._request("DELETE", f"/v1/projects/{project_id}")

    def list_project_dirs(self, path: str) -> list[DirEntryView]:
        """列一个目录下的子目录（给"选本地目录"用）。"""
        body = self._request("GET", "/v1/projects/dirs", params={"path": path})
        return [DirEntryView(**x) for x in body.get("items", [])]

    def pick_project_dir(self, path: str = "") -> str:
        """弹系统的文件夹选择框，返回选中的路径（取消则为空串）。"""
        body = self._request(
            "POST", "/v1/projects/pick-dir", json_body={"path": path}
        )
        return str(body.get("path", "") or "")

    def project_of_thread(self, thread_id: str) -> ProjectView | None:
        """这条对话属于哪个项目（没有就返回 None）。"""
        body = self._request("GET", f"/v1/projects/of-thread/{thread_id}")
        item = body.get("project")
        return ProjectView(**item) if item else None

    def diagnostics(self, thread_id: str) -> str:
        """导出这一轮的排障材料（对话原文 + 回放 + 轨迹 + 审计流水）。"""
        body = self._request("GET", f"/v1/threads/{thread_id}/diagnostics")
        return str(body.get("content", ""))

    # --- 生产化运维 ----------------------------------------------------------

    def health(self) -> HealthView:
        """健康检查（存活 + 就绪）。"""
        return HealthView(**self._request("GET", "/health"))

    def rate_limit_status(self) -> RateLimitView:
        """本租户的限流状态。"""
        return RateLimitView(**self._request("GET", "/v1/rate-limit"))

    def reset_rate_limit(self) -> RateLimitView:
        """把限流账本清零（窗口重开）。"""
        return RateLimitView(**self._request("POST", "/v1/rate-limit/reset"))

    def list_backups(self) -> list[BackupView]:
        """本租户的备份清单。"""
        body = self._request("GET", "/v1/backups")
        return [BackupView(**x) for x in body.get("items", [])]

    def create_backup(self, name: str = "") -> BackupManifestView:
        """给本租户的数据目录打一个备份包。"""
        params = {"name": name} if name else None
        return BackupManifestView(**self._request("POST", "/v1/backups", params=params))

    def restore_backup(self, name: str, *, force: bool = False) -> RestoreResultView:
        """把一份备份恢复回本租户的数据目录。

        force=False 时目标目录非空会被拒——恢复是破坏性动作，
        静默覆盖等于把用户的数据悄悄换掉。
        """
        path = f"/v1/backups/{name}/restore"
        if force:
            path += "/force"
        return RestoreResultView(**self._request("POST", path))

    # --- 数字分身 / MAEF ---------------------------------------------------

    def maef_submit(
        self,
        request_text: str,
        *,
        gaps: list[dict[str, str]] | None = None,
        request_source: str = "",
        preauth_id: str = "",
        owner_approval: dict[str, Any] | None = None,
        round_inputs: dict[str, Any] | None = None,
    ) -> Any:
        """发起一次数字分身任务：原话（逐字）＋ 补齐清单。

        补齐每条都要有 `kind` / `missing` / `filled` / `basis`——
        没有依据的补齐在提交前就会被拒。

        - `preauth_id`：凭哪份预授权发起（不覆盖 `maef.submit` 就本地拒）；
        - `owner_approval`：当场批准（`words` / `source` / `scope` / `decided_at`）；
        - `round_inputs`：这一轮的宿主输入（授权档、任务卡、模型路线…），
          缺项从 `config/maef.yaml` 的 `maef.round:` 读。
        """
        from ..adapters.maef.portal import MaefSubmitRequest, MaefSubmitResult

        req = MaefSubmitRequest(
            request_text=request_text,
            gaps=list(gaps or []),
            request_source=request_source,
            preauth_id=preauth_id,
            owner_approval=owner_approval,
            **_round_input_fields(round_inputs),
        )
        return MaefSubmitResult(
            **self._request("POST", "/v1/maef/submit", json_body=req.model_dump())
        )

    def maef_approval(
        self,
        round_key: str,
        *,
        owner_words_file: str,
        answer_source: str,
        preauth_id: str = "",
        owner_approval: dict[str, Any] | None = None,
    ) -> Any:
        """生成批准记录：绑定**主人的原话**（助手不代签）。"""
        from ..adapters.maef.portal import MaefActionResult, MaefApprovalRequest

        req = MaefApprovalRequest(
            owner_words_file=owner_words_file,
            answer_source=answer_source,
            preauth_id=preauth_id,
            owner_approval=owner_approval,
        )
        return MaefActionResult(
            **self._request(
                "POST",
                f"/v1/maef/rounds/{round_key}/approval",
                json_body=req.model_dump(),
            )
        )

    def maef_plan(self, round_key: str, *, preauth_id: str = "") -> Any:
        """检查这一轮（无副作用）。"""
        from ..adapters.maef.portal import MaefActionResult

        return MaefActionResult(
            **self._request(
                "POST",
                f"/v1/maef/rounds/{round_key}/plan",
                json_body={"preauth_id": preauth_id, "note": ""},
            )
        )

    def maef_run(self, round_key: str, *, preauth_id: str = "") -> Any:
        """跑一次尝试（同一轮次只有一次）。"""
        from ..adapters.maef.portal import MaefActionResult

        return MaefActionResult(
            **self._request(
                "POST",
                f"/v1/maef/rounds/{round_key}/run",
                json_body={"preauth_id": preauth_id, "note": ""},
            )
        )

    def maef_resume(self, round_key: str, *, note: str, preauth_id: str = "") -> Any:
        """续跑**同一轮次**（不新建轮次，也不发第二次尝试）。"""
        from ..adapters.maef.portal import MaefActionResult

        return MaefActionResult(
            **self._request(
                "POST",
                f"/v1/maef/rounds/{round_key}/resume",
                json_body={"preauth_id": preauth_id, "note": note},
            )
        )

    def maef_status(self, round_key: str) -> Any:
        """查这一轮现在什么状态（先查原轮次，不新建轮次）。"""
        from ..adapters.maef.portal import MaefActionResult

        return MaefActionResult(
            **self._request("GET", f"/v1/maef/rounds/{round_key}/status")
        )

    def maef_rounds(self) -> list[Any]:
        """轮次清单（只有引用与状态，没有结论）。"""
        from ..adapters.maef.portal import MaefRoundView

        body = self._request("GET", "/v1/maef/rounds")
        return [MaefRoundView(**x) for x in body.get("items", [])]

    def maef_round(self, round_key: str) -> Any:
        """看一个轮次现在什么状态（先查原轮次，不新建轮次）。"""
        from ..adapters.maef.portal import MaefRoundView

        return MaefRoundView(**self._request("GET", f"/v1/maef/rounds/{round_key}"))

    def maef_pending(self) -> list[Any]:
        """待决事项：还没出结论的轮次。"""
        from ..adapters.maef.portal import MaefPendingItem

        body = self._request("GET", "/v1/maef/pending")
        return [MaefPendingItem(**x) for x in body.get("items", [])]

    def maef_gaps(self) -> list[Any]:
        """呈报缺口：材料里标出来的每一条补齐。"""
        from ..adapters.maef.portal import MaefGapItem

        body = self._request("GET", "/v1/maef/gaps")
        return [MaefGapItem(**x) for x in body.get("items", [])]

    def maef_entries(self) -> list[dict[str, Any]]:
        """入口清单（能传什么/不能做什么/失败语义）。"""
        body = self._request("GET", "/v1/maef/entries")
        return list(body.get("items", []))

    # --- 预授权（身份 ≠ 授权）---------------------------------------------

    def preauth_list(self, *, include_all: bool = False) -> list[Any]:
        """预授权台账（默认只给还有效的）。"""
        from ..contract import PreAuthView

        params = {"include_all": "true"} if include_all else None
        body = self._request("GET", "/v1/preauths", params=params)
        return [PreAuthView(**x) for x in body.get("items", [])]

    def preauth_register(
        self,
        *,
        scope: list[str],
        expires_at: str,
        source: str,
        max_calls: int = 0,
        max_cost_cny: float = 0.0,
        granted_by: str = "",
        note: str = "",
    ) -> Any:
        """登记一条预授权：范围、期限、预算、来源，缺一项就拒。"""
        from ..contract import PreAuthRequest, PreAuthView

        req = PreAuthRequest(
            scope=list(scope),
            expires_at=expires_at,
            source=source,
            max_calls=max_calls,
            max_cost_cny=max_cost_cny,
            granted_by=granted_by,
            note=note,
        )
        return PreAuthView(
            **self._request("POST", "/v1/preauths", json_body=req.model_dump())
        )

    def preauth_revoke(self, preauth_id: str, *, reason: str = "") -> Any:
        """撤销一条预授权（立刻生效）。"""
        from ..contract import PreAuthView

        params = {"reason": reason} if reason else None
        return PreAuthView(
            **self._request(
                "POST", f"/v1/preauths/{preauth_id}/revoke", params=params
            )
        )

    def preauth_check(
        self, action: str, *, preauth_id: str = "", cost_cny: float = 0.0
    ) -> dict[str, Any]:
        """问一句这个动作在不在授权范围内（只报告，不放行）。"""
        return self._request(
            "POST",
            "/v1/preauths/check",
            params={
                "action": action,
                "preauth_id": preauth_id,
                "cost_cny": cost_cny,
            },
        )

    def events(self, run_id: str) -> Iterator[Event]:
        """订阅事件流（SSE）。"""
        with self._client.stream(
            "GET", f"{self.base_url}/v1/runs/{run_id}/events", headers=self._headers()
        ) as resp:
            if resp.status_code >= 400:
                try:
                    body = resp.json()
                except Exception:  # noqa: BLE001
                    body = {}
                raise error_from_response(resp.status_code, body)
            yield from iter_sse_events(resp.iter_lines())

    def close(self) -> None:
        try:
            self._client.close()
        except Exception:  # noqa: BLE001 某些自定义 transport 没有 close
            pass

    def __enter__(self) -> "ApcoreClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


# --------------------------------------------------------------------------


class LocalClient(BaseClient):
    def get_check_dispatch_scope(self, task_id: str, criterion_id: str) -> CheckDispatchScopePreview:
        from ..tasks import service as task_service
        return task_service.get_check_dispatch_scope(task_id,criterion_id,self._identity)

    def create_task_continuation(self, task_id: str, request: CreateContinuationRequest) -> TaskContinuation:
        from ..tasks import service as task_service
        return task_service.create_continuation(task_id,request,self._identity)

    def get_task_continuation(self, continuation_id: str) -> TaskContinuation:
        from ..tasks import service as task_service
        return task_service.get_continuation(continuation_id,self._identity)

    def list_task_continuations(self, task_id: str) -> tuple[TaskContinuation,...]:
        from ..tasks import service as task_service
        return task_service.list_continuations(task_id,self._identity)

    def enable_task_continuation(self, continuation_id: str, request: ContinuationCommand) -> TaskContinuation:
        from ..tasks import service as task_service
        return task_service.enable_continuation(continuation_id,request,self._identity)

    def advance_task_continuation(self, continuation_id: str, request: ContinuationCommand) -> TaskContinuation:
        from ..tasks import service as task_service
        return task_service.advance_continuation(continuation_id,request,self._identity)

    def resume_task_continuation(self, continuation_id: str, request: ResumeContinuationRequest) -> TaskContinuation:
        from ..tasks import service as task_service
        return task_service.resume_continuation(continuation_id,request,self._identity)

    def stop_task_continuation(self, continuation_id: str, request: ContinuationCommand) -> TaskContinuation:
        from ..tasks import service as task_service
        return task_service.stop_continuation(continuation_id,request,self._identity)

    def create_review_automation(self, task_id: str, request: CreateReviewAutomationRequest) -> ReviewAutomation:
        from ..tasks import service as task_service
        return task_service.create_review_automation(task_id,request,self._identity)

    def get_review_automation(self, automation_id: str) -> ReviewAutomation:
        from ..tasks import service as task_service
        return task_service.get_review_automation(automation_id,self._identity)

    def list_review_automations(self, task_id: str) -> tuple[ReviewAutomation,...]:
        from ..tasks import service as task_service
        return task_service.list_review_automations(task_id,self._identity)

    def advance_review_automation(self, automation_id: str) -> ReviewAutomation:
        from ..tasks import service as task_service
        return task_service.advance_review_automation(automation_id,self._identity)

    def stop_review_automation(self, automation_id: str) -> ReviewAutomation:
        from ..tasks import service as task_service
        return task_service.stop_review_automation(automation_id,self._identity)

    def resume_review_automation(self, automation_id: str, request: ResumeReviewAutomationRequest) -> ReviewAutomation:
        from ..tasks import service as task_service
        return task_service.resume_review_automation(automation_id,request,self._identity)

    def create_code_check_job(self, run_id: str, request: CreateCodeCheckRequest) -> CodeCheckTicket:
        from ..tasks import service as task_service
        return task_service.create_code_check_job(run_id,request,self._identity)

    def get_code_check_job(self, job_id: str) -> CodeCheckJob:
        from ..tasks import service as task_service
        return task_service.get_code_check_job(job_id,self._identity)

    def list_code_check_jobs(self, run_id: str) -> tuple[CodeCheckJob,...]:
        from ..tasks import service as task_service
        return task_service.list_code_check_jobs(run_id,self._identity)

    def run_code_check_job(self, job_id: str) -> CodeCheckJob:
        from ..tasks import service as task_service
        return task_service.run_code_check_job(job_id,self._identity)

    def stop_code_check_job(self, job_id: str) -> CodeCheckJob:
        from ..tasks import service as task_service
        return task_service.stop_code_check_job(job_id,self._identity)

    def get_code_check_logs(self, job_id: str) -> CodeCheckLogs:
        from ..tasks import service as task_service
        return task_service.get_code_check_logs(job_id,self._identity)

    def get_code_check_screenshot(self, job_id: str) -> bytes:
        from ..tasks import service as task_service
        return task_service.get_code_check_screenshot(job_id,self._identity)

    def create_review_job(self, run_id: str, request: CreateReviewJobRequest) -> ReviewTicket:
        from ..tasks import service as task_service
        return task_service.create_review_job(run_id,request,self._identity)

    def get_review_job(self, job_id: str) -> ReviewJob:
        from ..tasks import service as task_service
        return task_service.get_review_job(job_id,self._identity)

    def list_review_jobs(self, run_id: str) -> tuple[ReviewJob,...]:
        from ..tasks import service as task_service
        return task_service.list_review_jobs(run_id,self._identity)

    def run_review_job(self, job_id: str) -> ReviewJob:
        from ..tasks import service as task_service
        return task_service.run_review_job(job_id,self._identity)

    def resume_review_job(self, job_id: str, request: ResumeReviewRequest) -> ReviewJob:
        from ..tasks import service as task_service
        return task_service.resume_review_job(job_id,request,self._identity)

    def stop_review_job(self, job_id: str) -> ReviewJob:
        from ..tasks import service as task_service
        return task_service.stop_review_job(job_id,self._identity)

    def create_repair_cycle(self, run_id: str, request: CreateRepairCycleRequest) -> RepairTicket:
        from ..tasks import service as task_service
        return task_service.create_repair_cycle(run_id, request, self._identity)

    def get_repair_cycle(self, cycle_id: str) -> RepairCycle:
        from ..tasks import service as task_service
        return task_service.get_repair_cycle(cycle_id, self._identity)

    def list_repair_cycles(self, task_id: str) -> tuple[RepairCycle, ...]:
        from ..tasks import service as task_service
        return task_service.list_repair_cycles(task_id, self._identity)

    def advance_repair_cycle(self, cycle_id: str) -> RepairCycle:
        from ..tasks import service as task_service
        return task_service.advance_repair_cycle(cycle_id, self._identity)

    def stop_repair_cycle(self, cycle_id: str) -> RepairCycle:
        from ..tasks import service as task_service
        return task_service.stop_repair_cycle(cycle_id, self._identity)

    def resume_repair_cycle(self, cycle_id: str, request: ResumeRepairCycleRequest) -> RepairCycle:
        from ..tasks import service as task_service
        return task_service.resume_repair_cycle(cycle_id, request, self._identity)

    def supervise_task_run(self, run_id: str, request: SuperviseRunRequest) -> SupervisionObservation:
        from ..tasks import service as task_service
        return task_service.supervise_run(run_id, request, self._identity)

    def get_task_run_supervision(self, run_id: str) -> SupervisionObservation | None:
        from ..tasks import service as task_service
        return task_service.get_supervision(run_id, self._identity)

    def get_automatic_verification(self, run_id: str) -> AutomaticVerification | None:
        from ..tasks import service as task_service
        return task_service.get_automatic_verification(run_id, self._identity)

    def create_planning_job(self, task_id: str, request: CreatePlanningJobRequest) -> PlanningTicket:
        from ..tasks import service as task_service
        return task_service.create_planning_job(task_id, request, self._identity)

    def get_planning_job(self, job_id: str) -> PlanningJob:
        from ..tasks import service as task_service
        return task_service.get_planning_job(job_id, self._identity)

    def list_planning_jobs(self, task_id: str) -> tuple[PlanningJob, ...]:
        from ..tasks import service as task_service
        return task_service.list_planning_jobs(task_id, self._identity)

    def advance_planning_job(self, job_id: str) -> PlanningJob:
        from ..tasks import service as task_service
        return task_service.advance_planning_job(job_id, self._identity)

    def stop_planning_job(self, job_id: str) -> PlanningJob:
        from ..tasks import service as task_service
        return task_service.stop_planning_job(job_id, self._identity)
    def resume_task_run(self, run_id: str, request: ResumeRunRequest) -> RecoveryTicket:
        from ..tasks import service as task_service
        return task_service.resume_run(run_id, request, self._identity)

    def get_task_run_steps(self, run_id: str) -> tuple[StepAttempt, ...]:
        from ..tasks import service as task_service
        return task_service.latest_steps(run_id, self._identity)
    def list_capabilities(self) -> tuple[CapabilityView, ...]:
        from ..tasks import service as task_service
        return task_service.list_capabilities(self._identity)

    def create_task_plan(self, task_id: str, request: CreatePlanRequest) -> ValidatedPlan:
        from ..tasks import service as task_service
        return task_service.create_plan(task_id, request, self._identity)

    def get_task_plan(self, plan_id: str) -> ValidatedPlan:
        from ..tasks import service as task_service
        return task_service.get_plan(plan_id, self._identity)

    def list_task_plans(self, task_id: str) -> tuple[ValidatedPlan, ...]:
        from ..tasks import service as task_service
        return task_service.list_plans(task_id, self._identity)

    def list_task_deliveries(self, run_id: str) -> tuple[Delivery, ...]:
        from ..tasks import service as task_service
        return task_service.list_deliveries(run_id, self._identity)

    def get_delivery_acceptance(self, delivery_id: str) -> Acceptance | None:
        from ..tasks import service as task_service
        return task_service.get_acceptance(delivery_id, self._identity)

    def list_tasks(self, *, limit: int = 50, after: str | None = None) -> TaskPage:
        from ..tasks import service as task_service
        return task_service.list_tasks(self._identity, limit=limit, after=after)

    def get_task_revision(self, task_id: str, revision_id: str) -> Revision:
        from ..tasks import service as task_service
        return task_service.get_revision(task_id, revision_id, self._identity)

    def create_intake_session(self, request: CreateIntakeSessionRequest) -> IntakeSession:
        from ..tasks import service as task_service
        return task_service.create_intake_session(request, self._identity)

    def get_intake_lookup(self, session_id: str) -> IntakeLookupState:
        from ..tasks import service as task_service
        return task_service.get_intake_lookup(session_id,self._identity)

    def resume_intake_lookup(self,session_id: str,request: ResumeIntakeLookupRequest) -> IntakeLookupState:
        from ..tasks import service as task_service
        return task_service.resume_intake_lookup(session_id,request,self._identity)

    def get_intake_session(self, session_id: str) -> IntakeSession:
        from ..tasks import service as task_service
        return task_service.get_intake_session(session_id, self._identity)

    def list_intake_sessions(self, *, limit: int = 50, after: str | None = None) -> IntakeSessionPage:
        from ..tasks import service as task_service
        return task_service.list_intake_sessions(self._identity, limit=limit, after=after)

    def create_intake_attempt(self, session_id: str, request: CreateIntakeAttemptRequest) -> IntakeTicket:
        from ..tasks import service as task_service
        return task_service.create_intake_attempt(session_id, request, self._identity)

    def list_intake_attempts(self, session_id: str) -> tuple[IntakeAttempt, ...]:
        from ..tasks import service as task_service
        return task_service.list_intake_attempts(session_id, self._identity)

    def get_intake_attempt(self, attempt_id: str) -> IntakeAttempt:
        from ..tasks import service as task_service
        return task_service.get_intake_attempt(attempt_id, self._identity)

    def execute_intake_attempt(self, attempt_id: str) -> IntakeAttempt:
        from ..tasks import service as task_service
        return task_service.execute_intake_attempt(attempt_id, self._identity)

    def stop_intake_attempt(self, attempt_id: str) -> IntakeAttempt:
        from ..tasks import service as task_service
        return task_service.stop_intake_attempt(attempt_id, self._identity)

    def list_task_runs(self, task_id: str, *, limit: int = 50, after: str | None = None) -> RunPage:
        from ..tasks import service as task_service
        return task_service.list_runs(task_id, self._identity, limit=limit, after=after)

    def execute_task_run(self, run_id: str, request: ExecuteRunRequest) -> Run:
        from ..tasks import service as task_service
        return task_service.execute_run(run_id, request, self._identity)

    def create_task_delivery(self, run_id: str, request: CreateDeliveryRequest) -> Delivery:
        from ..tasks import service as task_service
        return task_service.create_delivery(run_id, request, self._identity)

    def get_task_delivery(self, delivery_id: str) -> Delivery:
        from ..tasks import service as task_service
        return task_service.get_delivery(delivery_id, self._identity)

    def accept_task_delivery(self, delivery_id: str, request: AcceptDeliveryRequest) -> Acceptance:
        from ..tasks import service as task_service
        return task_service.accept_delivery(delivery_id, request, self._identity)

    def queue_task_run(self, task_id: str, request: CreateRunRequest) -> Run:
        from ..tasks import service as task_service
        return task_service.create_run(task_id, request, self._identity)

    def get_task_run(self, run_id: str) -> Run:
        from ..tasks import service as task_service
        return task_service.get_run(run_id, self._identity)

    def stop_task_run(self, run_id: str) -> Run:
        from ..tasks import service as task_service
        return task_service.stop_run(run_id, self._identity)

    def get_intake_draft(self, draft_id: str) -> StoredDraft:
        from ..tasks import service as task_service
        return task_service.get_draft(draft_id, self._identity)

    def confirm_intake_draft(self, draft_id: str, request: ConfirmDraftRequest) -> Task:
        from ..tasks import service as task_service
        return task_service.confirm_draft(draft_id, request, self._identity)

    def create_task(self, request: CreateTaskRequest) -> Task:
        from ..tasks import service as task_service
        return task_service.create_task(request, self._identity)

    def get_task(self, task_id: str) -> Task:
        from ..tasks import service as task_service
        return task_service.get_task(task_id, self._identity)

    def revise_task(self, task_id: str, request: ReviseTaskRequest) -> Revision:
        from ..tasks import service as task_service
        return task_service.revise_task(task_id, request, self._identity)

    def get_revision_impact(self,task_id: str,impact_id: str) -> RevisionImpactView:
        from ..tasks import service as task_service
        return task_service.get_revision_impact(task_id,impact_id,self._identity)

    def list_revision_impacts(self,task_id: str) -> tuple[RevisionImpactView,...]:
        from ..tasks import service as task_service
        return task_service.list_revision_impacts(task_id,self._identity)

    """进程内客户端：直接调业务门面，不走网络。

    用途：测试、脚本、以及"跑在同一进程里"的嵌入场景。
    语义与 HTTP 客户端完全一致（同一份契约、同一套门面）。
    """

    def __init__(self, tenant: str = "default"):
        from ..tenancy import Identity

        self.tenant = tenant
        self._identity = Identity(
            tenant_id=tenant,
            principal="local",
            scopes=frozenset(contract.SCOPES),
            local=True,
        )

    def _scope(self):
        from ..tenancy import tenant_scope

        return tenant_scope(self.tenant)

    # --- 接口 -------------------------------------------------------------

    def meta(self) -> dict[str, Any]:
        return {
            "contract_version": contract.CONTRACT_VERSION,
            "statuses": list(contract.STATUSES),
            "event_types": list(contract.EVENT_TYPES),
            "scopes": list(contract.SCOPES),
            "error_codes": sorted(contract.ERROR_STATUS),
        }

    def run(self, task: str, **kwargs: Any) -> RunResponse:
        from .. import service

        req = RunRequest(task=task, **kwargs)
        with self._scope():
            return service.submit_run(req, self._identity)

    def get_run(self, run_id: str) -> RunResponse:
        from .. import service

        with self._scope():
            try:
                return service.get_run(run_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def resume(self, run_id: str) -> RunResponse:
        from .. import service

        with self._scope():
            try:
                return service.resume_run(run_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def stop(self, run_id: str) -> RunResponse:
        from .. import service

        with self._scope():
            try:
                return service.stop_run(run_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def accept(self, run_id: str) -> RunResponse:
        from .. import service

        with self._scope():
            try:
                return service.accept_run(run_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def approvals(self, thread_id: str | None = None) -> list[ApprovalView]:
        from .. import service

        with self._scope():
            try:
                return service.list_approvals(thread_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def decide_approval(
        self, approval_id: str, decision: str, call_ids: list[str] | None = None
    ) -> ApprovalView:
        from .. import service

        req = ApprovalDecisionRequest(decision=decision, call_ids=call_ids)
        with self._scope():
            try:
                return service.decide_approval(approval_id, req, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def threads(self) -> list[ThreadSummary]:
        from .. import service

        with self._scope():
            try:
                return service.list_threads(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def thread_state(self, thread_id: str) -> ThreadState:
        from .. import service

        with self._scope():
            try:
                return service.thread_state(thread_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def thread_messages(self, thread_id: str) -> list[dict[str, Any]]:
        from .. import service

        with self._scope():
            try:
                return service.thread_messages(thread_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def usage(self) -> UsageView:
        from .. import service

        with self._scope():
            try:
                return service.usage(self._identity, include_global=True)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def models(self) -> dict[str, Any]:
        from .. import service

        with self._scope():
            try:
                return service.model_catalog(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def set_credential(
        self, provider: str, api_key: str | None = None, base_url: str | None = None,
        persist: bool = False,
    ) -> CredentialState:
        from .. import service

        req = CredentialRequest(provider=provider, api_key=api_key, base_url=base_url, persist=persist)
        with self._scope():
            try:
                return service.set_credential(req, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def clear_credential(self, provider: str) -> CredentialState:
        from .. import service

        with self._scope():
            try:
                return service.clear_credential(provider, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def test_model(
        self, provider: str, model: str, api_key: str | None = None, base_url: str | None = None
    ) -> dict[str, Any]:
        from .. import service

        req = ModelTestRequest(provider=provider, model=model, api_key=api_key, base_url=base_url)
        with self._scope():
            try:
                return service.test_model(req, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def events(self, run_id: str) -> Iterator[Event]:
        from .. import service

        with self._scope():
            yield from service.stream_events(run_id, self._identity)

    # --- 数字分身 / MAEF ---------------------------------------------------

    def maef_submit(
        self,
        request_text: str,
        *,
        gaps: list[dict[str, str]] | None = None,
        request_source: str = "",
        preauth_id: str = "",
        owner_approval: dict[str, Any] | None = None,
        round_inputs: dict[str, Any] | None = None,
    ) -> Any:
        """发起一次数字分身任务（进程内直调门面，语义与 HTTP 一致）。"""
        from ..adapters.maef.portal import MaefPortal, MaefSubmitRequest

        req = MaefSubmitRequest(
            request_text=request_text,
            gaps=list(gaps or []),
            request_source=request_source,
            preauth_id=preauth_id,
            owner_approval=owner_approval,
            **_round_input_fields(round_inputs),
        )
        with self._scope():
            portal = MaefPortal.for_tenant(self.tenant)
            return portal.submit(req)

    def maef_approval(
        self,
        round_key: str,
        *,
        owner_words_file: str,
        answer_source: str,
        preauth_id: str = "",
        owner_approval: dict[str, Any] | None = None,
    ) -> Any:
        """生成批准记录：绑定**主人的原话**（助手不代签）。"""
        from ..adapters.maef.portal import MaefPortal
        from ..adapters.maef import guard as guard_mod

        approval = None
        if owner_approval is not None:
            approval = guard_mod.OwnerApproval(
                words=owner_approval.get("words", ""),
                source=owner_approval.get("source", ""),
                scope=list(owner_approval.get("scope") or []),
                decided_at=owner_approval.get("decided_at", ""),
            )
        with self._scope():
            portal = MaefPortal.for_tenant(self.tenant)
            return portal.approval(
                round_key,
                owner_words_file=owner_words_file,
                answer_source=answer_source,
                preauth_id=preauth_id,
                owner_approval=approval,
            )

    def maef_plan(self, round_key: str, *, preauth_id: str = "") -> Any:
        """检查这一轮（无副作用）。"""
        from ..adapters.maef.portal import MaefPortal

        with self._scope():
            return MaefPortal.for_tenant(self.tenant).plan(
                round_key, preauth_id=preauth_id
            )

    def maef_run(self, round_key: str, *, preauth_id: str = "") -> Any:
        """跑一次尝试（同一轮次只有一次）。"""
        from ..adapters.maef.portal import MaefPortal

        with self._scope():
            return MaefPortal.for_tenant(self.tenant).run(
                round_key, preauth_id=preauth_id
            )

    def maef_resume(self, round_key: str, *, note: str, preauth_id: str = "") -> Any:
        """续跑**同一轮次**（不新建轮次，也不发第二次尝试）。"""
        from ..adapters.maef.portal import MaefPortal

        with self._scope():
            return MaefPortal.for_tenant(self.tenant).resume(
                round_key, note=note, preauth_id=preauth_id
            )

    def maef_status(self, round_key: str) -> Any:
        """查这一轮现在什么状态（先查原轮次，不新建轮次）。"""
        from ..adapters.maef.portal import MaefPortal

        with self._scope():
            return MaefPortal.for_tenant(self.tenant).status(round_key)

    def maef_rounds(self) -> list[Any]:
        """轮次清单（只有引用与状态，没有结论）。"""
        from ..adapters.maef.portal import MaefPortal

        with self._scope():
            return MaefPortal.for_tenant(self.tenant).rounds()

    def maef_round(self, round_key: str) -> Any:
        """看一个轮次现在什么状态（先查原轮次，不新建轮次）。"""
        from ..adapters.maef.portal import MaefPortal

        with self._scope():
            view = MaefPortal.for_tenant(self.tenant).reconcile(round_key)
        if view is None:
            from .errors import NotFoundError

            raise NotFoundError(f"没有这一轮：{round_key}")
        return view

    def maef_pending(self) -> list[Any]:
        """待决事项：还没出结论的轮次。"""
        from ..adapters.maef.portal import MaefPortal

        with self._scope():
            return MaefPortal.for_tenant(self.tenant).pending()

    def maef_gaps(self) -> list[Any]:
        """呈报缺口：材料里标出来的每一条补齐。"""
        from ..adapters.maef.portal import MaefPortal

        with self._scope():
            return MaefPortal.for_tenant(self.tenant).gaps()

    def maef_entries(self) -> list[dict[str, Any]]:
        """入口清单（能传什么/不能做什么/失败语义）。"""
        from ..adapters.maef.portal import MaefPortal

        return MaefPortal.entries()

    # --- 预授权（身份 ≠ 授权）---------------------------------------------

    def preauth_list(self, *, include_all: bool = False) -> list[Any]:
        """预授权台账（默认只给还有效的）。"""
        from .. import service
        from ..contract import PreAuthView

        with self._scope():
            try:
                items = service.list_preauths(self._identity, include_all=include_all)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc
            return [PreAuthView(**i.model_dump()) for i in items]

    def preauth_register(
        self,
        *,
        scope: list[str],
        expires_at: str,
        source: str,
        max_calls: int = 0,
        max_cost_cny: float = 0.0,
        granted_by: str = "",
        note: str = "",
    ) -> Any:
        """登记一条预授权：范围、期限、预算、来源，缺一项就拒。"""
        from .. import service
        from ..contract import PreAuthRequest, PreAuthView

        req = PreAuthRequest(
            scope=list(scope),
            expires_at=expires_at,
            source=source,
            max_calls=max_calls,
            max_cost_cny=max_cost_cny,
            granted_by=granted_by,
            note=note,
        )
        with self._scope():
            try:
                item = service.register_preauth(req, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc
            return PreAuthView(**item.model_dump())

    def preauth_revoke(self, preauth_id: str, *, reason: str = "") -> Any:
        """撤销一条预授权（立刻生效）。"""
        from .. import service
        from ..contract import PreAuthView

        with self._scope():
            try:
                item = service.revoke_preauth(
                    preauth_id, self._identity, reason=reason
                )
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc
            return PreAuthView(**item.model_dump())

    def preauth_check(
        self, action: str, *, preauth_id: str = "", cost_cny: float = 0.0
    ) -> dict[str, Any]:
        """问一句这个动作在不在授权范围内（只报告，不放行）。"""
        from .. import service

        with self._scope():
            try:
                return service.check_preauth(
                    action,
                    self._identity,
                    preauth_id=preauth_id,
                    cost_cny=cost_cny,
                )
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    # --- 访问令牌 -----------------------------------------------------------

    def issue_token(
        self,
        *,
        principal: str = "",
        scopes: list[str] | None = None,
        label: str = "",
        ttl_days: int | None = 30,
        expires_at: str = "",
    ) -> TokenIssued:
        from .. import service

        req = TokenIssueRequest(
            principal=principal,
            scopes=list(scopes or []),
            label=label,
            ttl_days=ttl_days,
            expires_at=expires_at,
        )
        with self._scope():
            try:
                return service.issue_token(req, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def list_tokens(self) -> list[TokenView]:
        from .. import service

        with self._scope():
            try:
                return service.list_tokens(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def revoke_token(self, token_id: str) -> TokenView:
        from .. import service

        with self._scope():
            try:
                return service.revoke_token(token_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    # --- 用户约束台账 --------------------------------------------------------

    def list_constraints(self, include_all: bool = False) -> list[ConstraintView]:
        from .. import service

        with self._scope():
            try:
                return service.list_constraints(self._identity, include_all=include_all)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def revoke_constraint(self, entry_id: str) -> ConstraintView:
        from .. import service

        with self._scope():
            try:
                return service.revoke_constraint(entry_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    # --- 宪法（只有人能改） --------------------------------------------------

    def constitution(self) -> ConstitutionView:
        from .. import service

        with self._scope():
            try:
                return service.constitution_text(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def list_constitution_proposals(self) -> list[ConstitutionProposalView]:
        from .. import service

        with self._scope():
            try:
                return service.list_constitution_proposals(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def propose_constitution(
        self, text: str, *, source: str = "人工提议", title: str = ""
    ) -> ConstitutionProposalView:
        from .. import service

        req = ConstitutionProposalRequest(text=text, source=source, title=title)
        with self._scope():
            try:
                return service.propose_constitution(req, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def apply_constitution_proposal(self, proposal_id: str) -> ConstitutionProposalView:
        from .. import service

        with self._scope():
            try:
                return service.apply_constitution_proposal(proposal_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    # --- 租户治理 -----------------------------------------------------------

    def list_tenants(self) -> list[TenantView]:
        from .. import service

        with self._scope():
            try:
                return service.list_tenants(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def create_tenant(
        self,
        tenant_id: str,
        *,
        name: str = "",
        home: str = "",
        scopes: list[str] | None = None,
        tokens: list[dict[str, Any]] | None = None,
        budget_profile: str = "",
    ) -> TenantView:
        from .. import service

        req = TenantCreateRequest(
            tenant_id=tenant_id,
            name=name,
            home=home,
            scopes=list(scopes or []),
            tokens=list(tokens or []),
            budget_profile=budget_profile,
        )
        with self._scope():
            try:
                return service.create_tenant(req, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def update_tenant(
        self,
        tenant_id: str,
        *,
        name: str | None = None,
        scopes: list[str] | None = None,
        budget_profile: str | None = None,
    ) -> TenantView:
        from .. import service

        req = TenantUpdateRequest(name=name, scopes=scopes, budget_profile=budget_profile)
        with self._scope():
            try:
                return service.update_tenant(tenant_id, req, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def disable_tenant(self, tenant_id: str) -> TenantView:
        from .. import service

        with self._scope():
            try:
                return service.set_tenant_disabled(tenant_id, True, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def enable_tenant(self, tenant_id: str) -> TenantView:
        from .. import service

        with self._scope():
            try:
                return service.set_tenant_disabled(tenant_id, False, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    # --- 审计与脱敏体检 ------------------------------------------------------

    def list_audit(
        self, *, limit: int = 200, event: str = "", since: str = ""
    ) -> list[AuditEntry]:
        from .. import service

        with self._scope():
            try:
                return service.list_audit(
                    self._identity, limit=limit, event=event, since=since
                )
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def audit_summary(self) -> AuditSummary:
        from .. import service

        with self._scope():
            try:
                return service.audit_summary(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def export_audit(self, fmt: str = "jsonl") -> str:
        from .. import service

        with self._scope():
            try:
                return service.export_audit(self._identity, fmt=fmt)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def scan_secrets(self) -> SecretScanReport:
        from .. import service

        with self._scope():
            try:
                return service.scan_secrets(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    # --- 评测 ---------------------------------------------------------------

    def eval_samples(self) -> EvalSamplesView:
        from .. import service

        with self._scope():
            try:
                return service.eval_samples(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def eval_report(self, profile: str = "") -> EvalReportView:
        from .. import service

        with self._scope():
            try:
                return service.eval_report(self._identity, profile=profile)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def eval_collect(self, thread_ids: list[str] | None = None) -> EvalCollectView:
        from .. import service

        req = EvalCollectRequest(thread_ids=list(thread_ids or []))
        with self._scope():
            try:
                return service.eval_collect(self._identity, req)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def eval_cycle_status(self) -> EvalCycleStatusView:
        from .. import service

        with self._scope():
            try:
                return service.eval_cycle_status(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def eval_cycle_run(
        self, *, force: bool = False, baseline: str = ""
    ) -> EvalCycleRunView:
        from .. import service

        req = EvalCycleRunRequest(force=bool(force), baseline=str(baseline or ""))
        with self._scope():
            try:
                return service.eval_cycle_run(self._identity, req)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    # --- 项目（本地目录）---------------------------------------------------

    def list_projects(self) -> list[ProjectView]:
        from .. import service

        with self._scope():
            try:
                return service.list_projects(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def create_project(self, name: str, root: str, *, note: str = "") -> ProjectView:
        from .. import service

        req = ProjectCreateRequest(name=name, root=root, note=note)
        with self._scope():
            try:
                return service.create_project(req, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def delete_project(self, project_id: str) -> dict[str, Any]:
        from .. import service

        with self._scope():
            try:
                service.delete_project(project_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc
            return {"project_id": project_id, "deleted": True}

    def list_project_dirs(self, path: str) -> list[DirEntryView]:
        from .. import service

        with self._scope():
            try:
                return service.list_project_dirs(path, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def pick_project_dir(self, path: str = "") -> str:
        from .. import service

        with self._scope():
            try:
                return service.pick_project_dir(path, self._identity).get("path", "")
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def project_of_thread(self, thread_id: str) -> ProjectView | None:
        from .. import service

        with self._scope():
            try:
                return service.project_of_thread_view(thread_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def diagnostics(self, thread_id: str) -> str:
        from .. import service

        with self._scope():
            try:
                return service.diagnostics_bundle(thread_id, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    # --- 生产化运维 ----------------------------------------------------------

    def health(self) -> HealthView:
        from .. import service

        return service.health()

    def rate_limit_status(self) -> RateLimitView:
        from .. import service

        with self._scope():
            try:
                return service.rate_limit_status(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def reset_rate_limit(self) -> RateLimitView:
        from .. import service

        with self._scope():
            try:
                return service.reset_rate_limit(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def list_backups(self) -> list[BackupView]:
        from .. import service

        with self._scope():
            try:
                return service.list_backups(self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def create_backup(self, name: str = "") -> BackupManifestView:
        from .. import service

        with self._scope():
            try:
                return service.create_backup(self._identity, name=name)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    def restore_backup(self, name: str, *, force: bool = False) -> RestoreResultView:
        from .. import service

        req = RestoreRequest(name=name, force=force)
        with self._scope():
            try:
                return service.restore_backup(req, self._identity)
            except service.ServiceError as exc:
                raise self._to_error(exc) from exc

    @staticmethod
    def _to_error(exc: Any) -> ApcoreError:
        code = getattr(exc, "code", contract.ERROR_UPSTREAM)
        return error_from_response(contract.error_status(code), {"error": code, "message": str(exc)})
