"""HTTP 入口：给前端、调度器、CI 调用。

三层结构：
1. **鉴权**：每个请求解析出 (租户, 主体, 权限范围)，拿不到身份就拒。
   没有配令牌时只允许本机访问——没鉴权又对外敞开是不能接受的。
2. **业务门面**（`service.py`）：HTTP 只做路由，动作全在门��里，
   对外 SDK 走的是同一套语义。
3. **接口契约**（`contract.py`）：`/v1/*` 按契约暴露。

老的 `/runs`、`/api/*` 路径保留（转调门面），不破坏现有调用方。
"""
from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, Request, Query
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, Response
from pydantic import BaseModel

from . import contract, service
from .contract import (
    ApprovalDecisionRequest,
    ConstitutionProposalRequest,
    CredentialRequest,
    ErrorResponse,
    ModelRegisterRequest,
    ModelTestRequest,
    PreAuthRequest,
    ProjectBindFolderRequest,
    ProjectCreateRequest,
    ProviderTestRequest,
    ProjectPickRequest,
    RestoreRequest,
    RunRequest,
    RunResponse,
    TenantCreateRequest,
    TenantUpdateRequest,
    TokenIssueRequest,
)
from .adapters.maef import guard as guard_mod
from .adapters.maef.materials import MaterialError
from .adapters.maef.portal import (
    MaefApprovalRequest,
    MaefRoundActionRequest,
    MaefSubmitRequest,
)
from .adapters.maef.roundinputs import RoundInputError
from .adapters.maef.taskcard import MaefTaskConfirmRequest, MaefTaskPrepareRequest
from .tenancy import Identity, TenantError, authenticate, require_scope
from .webui import console_version
from . import release

app = FastAPI(title="Agent Platform", version=release.RELEASE_VERSION)

# 契约版本（响应头里带上，接入方能一眼看出自己在用哪一版）
CONTRACT_VERSION = contract.CONTRACT_VERSION

# Additive v3 task endpoints; existing run/thread endpoints retain their semantics.
from .tasks import service as task_service
from .workbench import project_api as workbench_projects
from .workbench import file_api as workbench_files
from .workbench import task_projection as workbench_tasks
from .workbench import task_steps as workbench_task_steps
from .workbench import todo_view as workbench_todos
from .workbench import subtask_view as workbench_subtasks
from .workbench import compact_view as workbench_compact
from .workbench import task_start as workbench_start
from .workbench import write_approval as workbench_writes
from .workbench import api_models as workbench_start_models
from .tasks.continuation_models import TaskContinuation, CreateContinuationRequest, ContinuationCommand, ResumeContinuationRequest
from .verification.check_dispatch import CheckDispatchScopePreview


@app.get("/v3/workbench/projects", response_model=workbench_projects.WorkbenchProjectPage,
         operation_id="listWorkbenchProjects")
def list_workbench_projects(request: Request, limit: int = Query(50, ge=1, le=100),
                            after: str | None = Query(None, max_length=100)):
    return workbench_projects.list_projects(current_identity(request), limit=limit, after=after)


@app.post("/v3/workbench/projects", response_model=workbench_projects.WorkbenchProject,
          status_code=201, operation_id="createWorkbenchProject")
def create_workbench_project(body: workbench_projects.CreateWorkbenchProject, request: Request):
    return workbench_projects.create_project(body, current_identity(request))


@app.get("/v3/workbench/projects/{project_id}", response_model=workbench_projects.WorkbenchProject,
         operation_id="getWorkbenchProject")
def get_workbench_project(project_id: str, request: Request):
    return workbench_projects.get_project(project_id, current_identity(request))


@app.post("/v3/workbench/projects/{project_id}/folder",
          response_model=workbench_projects.BindProjectFolderResult,
          operation_id="bindWorkbenchProjectFolder")
def bind_workbench_project_folder(project_id: str, body: workbench_projects.BindProjectFolder,
                                  request: Request):
    """给项目换/绑一个本机目录（用户想迁的时候用，裁决二）。"""
    return workbench_projects.bind_project_folder(project_id, body, current_identity(request))


@app.get("/v3/workbench/projects/{project_id}/conversations",
         response_model=workbench_projects.ConversationPage, operation_id="listWorkbenchConversations")
def list_workbench_conversations(project_id: str, request: Request,
                                  limit: int = Query(50, ge=1, le=100),
                                  after: str | None = Query(None, max_length=100)):
    return workbench_projects.list_conversations(project_id, current_identity(request), limit=limit, after=after)


@app.post("/v3/workbench/projects/{project_id}/conversations",
          response_model=workbench_projects.Conversation, status_code=201,
          operation_id="createWorkbenchConversation")
def create_workbench_conversation(project_id: str, body: workbench_projects.CreateConversation, request: Request):
    return workbench_projects.create_conversation(project_id, body, current_identity(request))


@app.get("/v3/workbench/conversations/{conversation_id}",
         response_model=workbench_projects.Conversation, operation_id="getWorkbenchConversation")
def get_workbench_conversation(conversation_id: str, request: Request):
    return workbench_projects.get_conversation(conversation_id, current_identity(request))


@app.post("/v3/workbench/conversations/{conversation_id}/rename",
          response_model=workbench_projects.Conversation, operation_id="renameWorkbenchConversation")
def rename_workbench_conversation(conversation_id: str, body: workbench_projects.RenameConversation,
                                   request: Request):
    return workbench_projects.rename_conversation(conversation_id, body, current_identity(request))


@app.get("/v3/workbench/conversations/{conversation_id}/messages",
         response_model=workbench_projects.ConversationMessages, operation_id="listWorkbenchConversationMessages")
def list_workbench_conversation_messages(conversation_id: str, request: Request,
                                         view: str = Query("", max_length=20)):
    return workbench_projects.messages(conversation_id, current_identity(request), view=view)


@app.get("/v3/workbench/conversations/{conversation_id}/files",
         response_model=workbench_projects.ConversationFiles,
         operation_id="listWorkbenchConversationFiles")
def list_workbench_conversation_files(conversation_id: str, request: Request):
    """这条会话碰过的文件（契约 v40 第四十节）。

    只给**项目内相对路径**；"读过"这一类属于过程明细，只给带"人批准"权限的主体。
    """
    return workbench_projects.conversation_files(conversation_id, current_identity(request))


@app.get("/v3/workbench/conversations/{conversation_id}/todos",
         response_model=workbench_todos.ConversationTodos,
         operation_id="listWorkbenchConversationTodos")
def list_workbench_conversation_todos(conversation_id: str, request: Request):
    """这条会话的待办清单（契约 v42 第四十二节）。

    是 Agent 自己报的：模型不调用待办工具就没有清单，界面不假装有。
    """
    return workbench_projects.conversation_todos(conversation_id, current_identity(request))


@app.get("/v3/workbench/conversations/{conversation_id}/subtasks",
         response_model=workbench_subtasks.ConversationSubtasks,
         operation_id="listWorkbenchConversationSubtasks")
def list_workbench_conversation_subtasks(conversation_id: str, request: Request):
    """这条会话里派出去的子任务（契约 v42 第四十二节）。

    只摆真派出去的：委派动作与回执都取自这条会话的真实消息。
    """
    return workbench_projects.conversation_subtasks(conversation_id, current_identity(request))


@app.get("/v3/workbench/conversations/{conversation_id}/compact",
         response_model=workbench_compact.CompactStatus,
         operation_id="getWorkbenchConversationCompact")
def get_workbench_conversation_compact(conversation_id: str, request: Request):
    """这条会话的压缩状态（契约 v44 第四十四节）。

    没压过就是"没压过"——界面据此显示「这段已经压过」或「压缩这段」。
    """
    return workbench_projects.conversation_compact_status(conversation_id, current_identity(request))


@app.post("/v3/workbench/conversations/{conversation_id}/compact",
          response_model=workbench_compact.CompactReceipt,
          operation_id="compactWorkbenchConversation")
def compact_workbench_conversation(conversation_id: str, request: Request):
    """主人手动压一次这条会话（契约 v44 第四十四节）。

    压成了就换一份下一轮送给模型的上下文；**压不动就照实说**
    （回执里的 `detail` 是给人看的那句话）。
    """
    return workbench_projects.compact_conversation(conversation_id, current_identity(request))


@app.get("/v3/workbench/tasks/{task_id}/steps",
         response_model=workbench_task_steps.TaskSteps,
         operation_id="listWorkbenchTaskSteps")
def list_workbench_task_steps(task_id: str, request: Request):
    """这个任务走到哪一步了（契约 v42 第四十二节）。

    步骤来自计划、状态来自执行痕迹；没有计划就没有步骤。
    """
    return workbench_task_steps.build(task_id, current_identity(request))


@app.get("/v3/workbench/conversations/{conversation_id}/stream",
         operation_id="streamWorkbenchConversationMessages")
def stream_workbench_conversation_messages(conversation_id: str, request: Request,
                                           seconds: int = Query(60, ge=1, le=900)):
    """会话状态推送（SSE）：状态或正文有变化就推一次，界面据此自动刷新。

    推的都是对外正文（模型思考过程与内部包装不进界面）。
    """
    identity = current_identity(request)

    def _gen():
        try:
            for snapshot in workbench_projects.conversation_stream(conversation_id, identity,
                                                                     max_seconds=int(seconds)):
                payload = json.dumps(snapshot.model_dump(), ensure_ascii=False, default=str)
                yield f"event: conversation\ndata: {payload}\n\n"
        except service.ServiceError as exc:
            payload = json.dumps(contract.error_body(exc.code, str(exc)), ensure_ascii=False)
            yield f"event: error\ndata: {payload}\n\n"

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/v3/workbench/conversations/{conversation_id}/messages",
          response_model=workbench_projects.MessageReceipt, status_code=202,
          operation_id="sendWorkbenchConversationMessage")
def send_workbench_conversation_message(conversation_id: str, body: workbench_projects.SendMessage,
                                         request: Request):
    return workbench_projects.send_message(conversation_id, body, current_identity(request))


@app.get("/v3/workbench/projects/{project_id}/files", response_model=workbench_files.FileList,
         operation_id="listWorkbenchProjectFiles")
def list_workbench_project_files(project_id: str, request: Request, path: str = Query("", max_length=500)):
    return workbench_files.list_files(project_id, current_identity(request), path)


@app.post("/v3/workbench/projects/{project_id}/attachments",
          response_model=workbench_files.AttachmentImported, status_code=201,
          operation_id="importWorkbenchProjectAttachment")
def import_workbench_project_attachment(project_id: str, body: workbench_files.ImportAttachment,
                                        request: Request):
    """把电脑上的文件收进项目目录（附件）。

    主人可以挑电脑上任意路径的文件，也可以直接粘贴图片；
    服务把它抄进项目的 ``附件/`` 目录，回一个项目内相对路径给界面，
    界面再把这条相对路径随消息交给模型（契约 v26 第 26.3 节）。
    """
    return workbench_files.import_attachment(project_id, body, current_identity(request))


@app.get("/v3/workbench/projects/{project_id}/files/preview", response_model=workbench_files.FilePreview,
         operation_id="previewWorkbenchProjectFile")
def preview_workbench_project_file(project_id: str, request: Request, path: str = Query(..., max_length=1000)):
    """预览项目里的一个文件（契约 v33 第 33.5 条）。

    路径给**项目内相对路径**或**项目内的绝对路径**都认（后者换算成相对路径）；
    文本给正文，PDF／Word 抽正文，图片给 data URL。
    """
    return workbench_files.preview_file(project_id, path, current_identity(request))


@app.get("/v3/workbench/projects/{project_id}/files/image", response_model=workbench_files.ImagePreview,
         operation_id="previewWorkbenchProjectImage")
def preview_workbench_project_image(project_id: str, request: Request, path: str = Query(..., max_length=500)):
    """项目里的一张图（附件缩略图用，契约 v32 第 32.2 条）。

    回的是 data URL：界面直接贴，不用再走一趟本地文件。
    """
    return workbench_files.preview_image(project_id, path, current_identity(request))


@app.post("/v3/workbench/projects/{project_id}/file-proposals",
          response_model=workbench_files.FileWriteProposal, status_code=201,
          operation_id="proposeWorkbenchFileWrite")
def propose_workbench_file_write(project_id: str, body: workbench_files.ProposeFileWrite, request: Request):
    return workbench_files.propose_write(project_id, body, current_identity(request))


@app.get("/v3/workbench/file-proposals/{proposal_id}",
         response_model=workbench_files.FileWriteProposal, operation_id="getWorkbenchFileWriteProposal")
def get_workbench_file_write_proposal(proposal_id: str, request: Request):
    return workbench_files.get_proposal(proposal_id, current_identity(request))


@app.post("/v3/workbench/file-proposals/{proposal_id}/apply",
          response_model=workbench_files.FileWriteReceipt, operation_id="applyWorkbenchFileWrite")
def apply_workbench_file_write(proposal_id: str, request: Request):
    return workbench_files.apply_write(proposal_id, current_identity(request))


@app.get("/v3/workbench/tasks/{task_id}/progress", response_model=workbench_tasks.TaskProgress,
         operation_id="getWorkbenchTaskProgress")
def get_workbench_task_progress(task_id: str, request: Request):
    return workbench_tasks.task_progress(task_id, current_identity(request))


@app.post("/v3/workbench/tasks/{task_id}/revisions", response_model=workbench_tasks.TaskProgress,
          operation_id="reviseWorkbenchTask")
def revise_workbench_task(task_id: str, body: workbench_tasks.ReviseWorkbenchTask, request: Request):
    return workbench_tasks.revise_task(task_id, body, current_identity(request))


@app.get("/v3/workbench/decisions", response_model=workbench_tasks.TaskDecisionPage,
         operation_id="listWorkbenchDecisions")
def list_workbench_decisions(request: Request, limit: int = Query(50, ge=1, le=100),
                             after: str | None = Query(None, max_length=64),
                             project_id: str | None = Query(None, max_length=100)):
    return workbench_tasks.list_decisions(current_identity(request), limit=limit,
                                          after=after, project_id=project_id)


@app.post("/v3/workbench/tasks/{task_id}/approve-write",
          response_model=workbench_writes.WriteApprovalOutcome,
          operation_id="approveWorkbenchTaskWrite")
def approve_workbench_task_write(task_id: str, request: Request):
    """主人点头：这条任务可以改文件了。

    **口径**：改文件是唯一有外部副作用的动作，所以放行之后自动推进时，
    写到文件前会停一次。批准只对这一条任务这一版有效，不是长期放行。
    """
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_APPROVE)
    task = task_service.get_task(task_id, identity)
    with task_service._store(identity, contract.SCOPE_READ) as store:
        return workbench_writes.approve_write(store, task, identity)


@app.post("/v3/workbench/tasks/{task_id}/start-requests",
          response_model=workbench_start.StartRequestView, status_code=201,
          operation_id="requestWorkbenchTaskStart")
def request_workbench_task_start(task_id: str, body: workbench_start_models.CreateStartRequest,
                                 request: Request):
    """客户**提出**启动请求：事情还没有开始跑，等有权的人放行。"""
    return workbench_start.request_start(task_id, body, current_identity(request))


@app.get("/v3/workbench/tasks/{task_id}/start-requests",
         response_model=tuple[workbench_start.StartRequestView, ...],
         operation_id="listWorkbenchTaskStartRequests")
def list_workbench_task_start_requests(task_id: str, request: Request):
    return workbench_start.list_starts(task_id, current_identity(request))


@app.post("/v3/workbench/start-requests/{request_id}/release",
          response_model=workbench_start.ReleaseOutcome,
          operation_id="releaseWorkbenchTaskStart")
def release_workbench_task_start(request_id: str,
                                 body: workbench_start_models.ReleaseStartRequest,
                                 request: Request):
    """放行：只有带"人批准"权限的主体能放行；放行后才产生规划作业。"""
    return workbench_start.release_start(request_id, body, current_identity(request))


@app.post("/v3/workbench/tasks/{task_id}/decisions",
          response_model=workbench_start.HumanDecisionView, status_code=201,
          operation_id="recordWorkbenchTaskDecision")
def record_workbench_task_decision(task_id: str,
                                   body: workbench_start_models.RecordHumanDecisionRequest,
                                   request: Request):
    """记录人的结论：留档，但不恢复旧运行。"""
    return workbench_start.record_decision(task_id, body, current_identity(request))


@app.get("/v3/workbench/tasks/{task_id}/decisions",
         response_model=tuple[workbench_start.HumanDecisionView, ...],
         operation_id="listWorkbenchTaskDecisions")
def list_workbench_task_decisions(task_id: str, request: Request):
    return workbench_start.list_decisions(task_id, current_identity(request))


@app.get("/v3/workbench/deliveries/{delivery_id}/review",
         response_model=workbench_tasks.DeliveryReview,
         operation_id="getWorkbenchDeliveryReview")
def get_workbench_delivery_review(delivery_id: str, request: Request):
    return workbench_tasks.delivery_review(delivery_id, current_identity(request))


@app.post("/v3/workbench/deliveries/{delivery_id}/accept",
          response_model=workbench_tasks.Acceptance, operation_id="acceptWorkbenchDelivery")
def accept_workbench_delivery(delivery_id: str, body: workbench_tasks.AcceptWorkbenchDelivery,
                              request: Request):
    return workbench_tasks.accept_delivery(delivery_id, body, current_identity(request))


@app.post("/v3/tasks/{task_id}/continuations",response_model=TaskContinuation,status_code=201,operation_id="createTaskContinuation")
def create_continuation_v3(task_id: str, body: CreateContinuationRequest, request: Request):
    return task_service.create_continuation(task_id,body,current_identity(request))


@app.get("/v3/tasks/{task_id}/continuations",response_model=tuple[TaskContinuation,...],operation_id="listTaskContinuations")
def list_continuations_v3(task_id: str, request: Request):
    return task_service.list_continuations(task_id,current_identity(request))


@app.get("/v3/continuations/{continuation_id}",response_model=TaskContinuation,operation_id="getTaskContinuation")
def get_continuation_v3(continuation_id: str, request: Request):
    return task_service.get_continuation(continuation_id,current_identity(request))


@app.post("/v3/continuations/{continuation_id}/enable",response_model=TaskContinuation,status_code=202,operation_id="enableTaskContinuation")
def enable_continuation_v3(continuation_id: str, body: ContinuationCommand, request: Request):
    return task_service.enable_continuation(continuation_id,body,current_identity(request))


@app.post("/v3/continuations/{continuation_id}/advance",response_model=TaskContinuation,status_code=202,operation_id="advanceTaskContinuation")
def advance_continuation_v3(continuation_id: str, body: ContinuationCommand, request: Request):
    return task_service.advance_continuation(continuation_id,body,current_identity(request))


@app.post("/v3/continuations/{continuation_id}/stop",response_model=TaskContinuation,operation_id="stopTaskContinuation")
def stop_continuation_v3(continuation_id: str, body: ContinuationCommand, request: Request):
    return task_service.stop_continuation(continuation_id,body,current_identity(request))


@app.post("/v3/continuations/{continuation_id}/resume",response_model=TaskContinuation,status_code=202,operation_id="resumeTaskContinuation")
def resume_continuation_v3(continuation_id: str,body: ResumeContinuationRequest,request: Request):
    return task_service.resume_continuation(continuation_id,body,current_identity(request))


from .tasks.api_models import CreateTaskRequest, ReviseTaskRequest, ConfirmDraftRequest, CreateRunRequest, AcceptDeliveryRequest, ExecuteRunRequest, CreatePlanRequest
from .tasks.models import Task, Revision, Run, TaskPage, RunPage
from .tasks.intake import StoredDraft
from .verification.delivery import Delivery, CreateDeliveryRequest, Acceptance
from .workbench import uploads as wb_uploads
from .workbench.api_models import (CreateUploadRequest, DeleteUploadRequest, UploadConsentRequest,
                                    UploadConsentView, UploadDeletionView, UploadPage, UploadView)
from .workbench.ownership import is_internal, resolve_view
from .workbench.views import (DeliveryClientView, DraftClientView, IntakeSessionClientPage,
                               IntakeSessionClientView, RunClientPage, RunClientView,
                               TaskClientPage, TaskClientView, draft_view,
                               delivery_view, run_view, session_view, task_view)
from .capabilities import CapabilityView
from .tasks.planning import ValidatedPlan
from .tasks.api_models import ResumeRunRequest
from .tasks.models import RecoveryTicket, StepAttempt
from .tasks.api_models import CreatePlanningJobRequest
from .tasks.planning_jobs import PlanningJob, PlanningTicket
from .tasks.api_models import SuperviseRunRequest
from .tasks.supervision import SupervisionObservation
from .verification.automatic import AutomaticVerification
from .tasks.api_models import CreateRepairCycleRequest, RepairCycleActionRequest, ResumeRepairCycleRequest
from .tasks.repair import RepairCycle, RepairTicket
from .tasks.api_models import CreateIntakeSessionRequest, CreateIntakeAttemptRequest, IntakeAttemptActionRequest
from .tasks.intake_sessions import IntakeSession, IntakeAttempt, IntakeTicket, IntakeSessionPage
from .tasks.intake_lookup import IntakeLookupState,ResumeIntakeLookupRequest
from .verification.semantic_models import CreateReviewJobRequest,ResumeReviewRequest,ReviewJobActionRequest,ReviewJob,ReviewTicket


from .verification.automation_models import (ReviewAutomation,CreateReviewAutomationRequest,
    ResumeReviewAutomationRequest,ReviewAutomationActionRequest)


@app.post("/v3/tasks/{task_id}/review-automations",response_model=ReviewAutomation,status_code=201,operation_id="createReviewAutomation")
def create_review_automation_v3(task_id: str, body: CreateReviewAutomationRequest, request: Request):
    return task_service.create_review_automation(task_id,body,current_identity(request))


@app.get("/v3/tasks/{task_id}/review-automations",response_model=tuple[ReviewAutomation,...],operation_id="listReviewAutomations")
def list_review_automations_v3(task_id: str, request: Request):
    return task_service.list_review_automations(task_id,current_identity(request))


@app.get("/v3/review-automations/{automation_id}",response_model=ReviewAutomation,operation_id="getReviewAutomation")
def get_review_automation_v3(automation_id: str, request: Request):
    return task_service.get_review_automation(automation_id,current_identity(request))


@app.post("/v3/review-automations/{automation_id}/advance",response_model=ReviewAutomation,operation_id="advanceReviewAutomation")
def advance_review_automation_v3(automation_id: str, request: Request, body: ReviewAutomationActionRequest | None = None):
    return task_service.advance_review_automation(automation_id,current_identity(request))


@app.post("/v3/review-automations/{automation_id}/stop",response_model=ReviewAutomation,operation_id="stopReviewAutomation")
def stop_review_automation_v3(automation_id: str, request: Request, body: ReviewAutomationActionRequest | None = None):
    return task_service.stop_review_automation(automation_id,current_identity(request))


@app.post("/v3/review-automations/{automation_id}/resume",response_model=ReviewAutomation,operation_id="resumeReviewAutomation")
def resume_review_automation_v3(automation_id: str, body: ResumeReviewAutomationRequest, request: Request):
    return task_service.resume_review_automation(automation_id,body,current_identity(request))


from .verification.code_models import CreateCodeCheckRequest,CodeCheckActionRequest,CodeCheckTicket,CodeCheckJob,CodeCheckLogs


@app.post("/v3/runs/{run_id}/isolated-checks",response_model=CodeCheckTicket,status_code=201,operation_id="createCodeCheckJob")
def create_code_check_v3(run_id: str, body: CreateCodeCheckRequest, request: Request):
    return task_service.create_code_check_job(run_id,body,current_identity(request))


@app.get("/v3/runs/{run_id}/isolated-checks",response_model=tuple[CodeCheckJob,...],operation_id="listCodeCheckJobs")
def list_code_checks_v3(run_id: str, request: Request):
    return task_service.list_code_check_jobs(run_id,current_identity(request))


@app.get("/v3/isolated-checks/{job_id}",response_model=CodeCheckJob,operation_id="getCodeCheckJob")
def get_code_check_v3(job_id: str, request: Request):
    return task_service.get_code_check_job(job_id,current_identity(request))


@app.post("/v3/isolated-checks/{job_id}/run",response_model=CodeCheckJob,operation_id="runCodeCheckJob")
def run_code_check_v3(job_id: str, request: Request, body: CodeCheckActionRequest | None = None):
    return task_service.run_code_check_job(job_id,current_identity(request))


@app.post("/v3/isolated-checks/{job_id}/stop",response_model=CodeCheckJob,operation_id="stopCodeCheckJob")
def stop_code_check_v3(job_id: str, request: Request, body: CodeCheckActionRequest | None = None):
    return task_service.stop_code_check_job(job_id,current_identity(request))


@app.get("/v3/isolated-checks/{job_id}/logs",response_model=CodeCheckLogs,operation_id="getCodeCheckLogs")
def code_check_logs_v3(job_id: str, request: Request):
    return task_service.get_code_check_logs(job_id,current_identity(request))


@app.get("/v3/isolated-checks/{job_id}/screenshot",operation_id="getCodeCheckScreenshot",response_class=Response)
def code_check_screenshot_v3(job_id: str, request: Request):
    import hashlib
    raw=task_service.get_code_check_screenshot(job_id,current_identity(request))
    return Response(content=raw,media_type="image/png",headers={"ETag":'"'+hashlib.sha256(raw).hexdigest()+'"',"Cache-Control":"private, no-store"})


@app.post("/v3/runs/{run_id}/review-jobs",response_model=ReviewTicket,status_code=201,operation_id="createReviewJob")
def create_review_job_v3(run_id: str, body: CreateReviewJobRequest, request: Request):
    return task_service.create_review_job(run_id,body,current_identity(request))


@app.get("/v3/runs/{run_id}/review-jobs",response_model=tuple[ReviewJob,...],operation_id="listReviewJobs")
def list_review_jobs_v3(run_id: str, request: Request):
    return task_service.list_review_jobs(run_id,current_identity(request))


@app.get("/v3/review-jobs/{job_id}",response_model=ReviewJob,operation_id="getReviewJob")
def get_review_job_v3(job_id: str, request: Request):
    return task_service.get_review_job(job_id,current_identity(request))


@app.post("/v3/review-jobs/{job_id}/run",response_model=ReviewJob,operation_id="runReviewJob")
def run_review_job_v3(job_id: str, request: Request, body: ReviewJobActionRequest | None = None):
    return task_service.run_review_job(job_id,current_identity(request))


@app.post("/v3/review-jobs/{job_id}/resume",response_model=ReviewJob,operation_id="resumeReviewJob")
def resume_review_job_v3(job_id: str, body: ResumeReviewRequest, request: Request):
    return task_service.resume_review_job(job_id,body,current_identity(request))


@app.post("/v3/review-jobs/{job_id}/stop",response_model=ReviewJob,operation_id="stopReviewJob")
def stop_review_job_v3(job_id: str, request: Request, body: ReviewJobActionRequest | None = None):
    return task_service.stop_review_job(job_id,current_identity(request))


@app.post("/v3/intake-sessions", response_model=IntakeSession, status_code=201, operation_id="createIntakeSession")
def create_intake_session_v3(body: CreateIntakeSessionRequest, request: Request):
    return task_service.create_intake_session(body, current_identity(request))


@app.get("/v3/intake-sessions/{session_id}/lookup", response_model=IntakeLookupState, operation_id="getIntakeLookup")
def get_intake_lookup_v3(session_id: str, request: Request):
    return task_service.get_intake_lookup(session_id,current_identity(request))


@app.post("/v3/intake-sessions/{session_id}/lookup/resume",response_model=IntakeLookupState,status_code=202,operation_id="resumeIntakeLookup")
def resume_intake_lookup_v3(session_id: str,body: ResumeIntakeLookupRequest,request: Request):
    return task_service.resume_intake_lookup(session_id,body,current_identity(request))


@app.get("/v3/intake-sessions/{session_id}", response_model=IntakeSession | IntakeSessionClientView,
         operation_id="getIntakeSession")
def get_intake_session_v3(session_id: str, request: Request, view: str | None = Query(None)):
    identity = current_identity(request)
    session = task_service.get_intake_session(session_id, identity)
    if is_internal(resolve_view(view, identity)):
        return session
    return session_view(session, identity, view, owner=session.owner, group_id=session.group_id,
                        company_id=session.company_id)


@app.get("/v3/intake-sessions", response_model=IntakeSessionPage | IntakeSessionClientPage,
         operation_id="listIntakeSessions")
def list_intake_sessions_v3(request: Request, view: str | None = Query(None),
                            limit: int = Query(50, ge=1, le=100), after: str | None = None):
    identity = current_identity(request)
    page = task_service.list_intake_sessions(identity, limit=limit, after=after)
    if is_internal(resolve_view(view, identity)):
        return page
    return IntakeSessionClientPage(
        items=tuple(session_view(item, identity, view, owner=item.owner, group_id=item.group_id,
                                  company_id=item.company_id) for item in page.items),
        next_cursor=page.next_cursor)


@app.post("/v3/intake-sessions/{session_id}/attempts", response_model=IntakeTicket, status_code=202, operation_id="createIntakeAttempt")
def create_intake_attempt_v3(session_id: str, body: CreateIntakeAttemptRequest, request: Request):
    return task_service.create_intake_attempt(session_id, body, current_identity(request))


@app.get("/v3/intake-sessions/{session_id}/attempts", response_model=tuple[IntakeAttempt, ...], operation_id="listIntakeAttempts")
def list_intake_attempts_v3(session_id: str, request: Request):
    return task_service.list_intake_attempts(session_id, current_identity(request))


@app.get("/v3/intake-attempts/{attempt_id}", response_model=IntakeAttempt, operation_id="getIntakeAttempt")
def get_intake_attempt_v3(attempt_id: str, request: Request):
    return task_service.get_intake_attempt(attempt_id, current_identity(request))


@app.post("/v3/intake-attempts/{attempt_id}/execute", response_model=IntakeAttempt, operation_id="executeIntakeAttempt")
def execute_intake_attempt_v3(attempt_id: str, request: Request, body: IntakeAttemptActionRequest | None = None):
    return task_service.execute_intake_attempt(attempt_id, current_identity(request))


@app.post("/v3/intake-attempts/{attempt_id}/stop", response_model=IntakeAttempt, operation_id="stopIntakeAttempt")
def stop_intake_attempt_v3(attempt_id: str, request: Request, body: IntakeAttemptActionRequest | None = None):
    return task_service.stop_intake_attempt(attempt_id, current_identity(request))


@app.post("/v3/runs/{run_id}/supervise", response_model=SupervisionObservation, operation_id="superviseTaskRun")
def supervise_task_run_v3(run_id: str, body: SuperviseRunRequest, request: Request):
    return task_service.supervise_run(run_id, body, current_identity(request))


@app.get("/v3/runs/{run_id}/supervision", response_model=SupervisionObservation | None, operation_id="getTaskRunSupervision")
def get_task_run_supervision_v3(run_id: str, request: Request):
    return task_service.get_supervision(run_id, current_identity(request))


@app.get("/v3/runs/{run_id}/automatic-verification", response_model=AutomaticVerification | None, operation_id="getAutomaticVerification")
def get_automatic_verification_v3(run_id: str, request: Request):
    return task_service.get_automatic_verification(run_id, current_identity(request))


@app.post("/v3/runs/{run_id}/repair-cycles", response_model=RepairTicket, status_code=201, operation_id="createRepairCycle")
def create_repair_cycle_v3(run_id: str, body: CreateRepairCycleRequest, request: Request):
    return task_service.create_repair_cycle(run_id, body, current_identity(request))


@app.get("/v3/repair-cycles/{cycle_id}", response_model=RepairCycle, operation_id="getRepairCycle")
def get_repair_cycle_v3(cycle_id: str, request: Request):
    return task_service.get_repair_cycle(cycle_id, current_identity(request))


@app.get("/v3/tasks/{task_id}/repair-cycles", response_model=tuple[RepairCycle, ...], operation_id="listRepairCycles")
def list_repair_cycles_v3(task_id: str, request: Request):
    return task_service.list_repair_cycles(task_id, current_identity(request))


@app.post("/v3/repair-cycles/{cycle_id}/advance", response_model=RepairCycle, operation_id="advanceRepairCycle")
def advance_repair_cycle_v3(cycle_id: str, request: Request, body: RepairCycleActionRequest | None = None):
    return task_service.advance_repair_cycle(cycle_id, current_identity(request))


@app.post("/v3/repair-cycles/{cycle_id}/stop", response_model=RepairCycle, operation_id="stopRepairCycle")
def stop_repair_cycle_v3(cycle_id: str, request: Request, body: RepairCycleActionRequest | None = None):
    return task_service.stop_repair_cycle(cycle_id, current_identity(request))


@app.post("/v3/repair-cycles/{cycle_id}/resume", response_model=RepairCycle, operation_id="resumeRepairCycle")
def resume_repair_cycle_v3(cycle_id: str, body: ResumeRepairCycleRequest, request: Request):
    return task_service.resume_repair_cycle(cycle_id, body, current_identity(request))


@app.post("/v3/tasks/{task_id}/planning-jobs", response_model=PlanningTicket, status_code=202, operation_id="createPlanningJob")
def create_planning_job_v3(task_id: str, body: CreatePlanningJobRequest, request: Request):
    return task_service.create_planning_job(task_id, body, current_identity(request))


@app.get("/v3/tasks/{task_id}/planning-jobs", response_model=tuple[PlanningJob, ...], operation_id="listPlanningJobs")
def list_planning_jobs_v3(task_id: str, request: Request):
    return task_service.list_planning_jobs(task_id, current_identity(request))


@app.get("/v3/planning-jobs/{job_id}", response_model=PlanningJob, operation_id="getPlanningJob")
def get_planning_job_v3(job_id: str, request: Request):
    return task_service.get_planning_job(job_id, current_identity(request))


@app.post("/v3/planning-jobs/{job_id}/advance", response_model=PlanningJob, operation_id="advancePlanningJob")
def advance_planning_job_v3(job_id: str, request: Request):
    return task_service.advance_planning_job(job_id, current_identity(request))


@app.post("/v3/planning-jobs/{job_id}/stop", response_model=PlanningJob, operation_id="stopPlanningJob")
def stop_planning_job_v3(job_id: str, request: Request):
    return task_service.stop_planning_job(job_id, current_identity(request))


@app.post("/v3/runs/{run_id}/resume", response_model=RecoveryTicket, status_code=202, operation_id="resumeTaskRun")
def resume_task_run_v3(run_id: str, body: ResumeRunRequest, request: Request):
    return task_service.resume_run(run_id, body, current_identity(request))


@app.get("/v3/runs/{run_id}/steps", response_model=tuple[StepAttempt, ...], operation_id="getTaskRunSteps")
def get_task_run_steps_v3(run_id: str, request: Request):
    return task_service.latest_steps(run_id, current_identity(request))


# -- 工作台与多身份包·第一包：上传（同意凭据、留存、撤回即删、调取留痕）----------
# 上传与任务同等对待：**必须带归属**（服务端从身份推导）与**同意凭据**
# （谁同意／依据什么／范围多大），缺一直接拒——不落文件、不落记录。

def _upload_view(record) -> UploadView:
    return UploadView(
        upload_id=record.upload_id,
        filename=record.filename,
        content_type=record.content_type,
        size_bytes=record.size_bytes,
        tenant_id=record.tenant_id,
        owner=record.owner,
        company_id=record.company_id,
        group_id=record.group_id,
        task_id=record.task_id,
        project_id=getattr(record, "project_id", "") or "",
        created_at=record.created_at,
        retention_until=record.retention_until,
        consent=UploadConsentView(consented_by=record.consent.consented_by,
                                  basis=record.consent.basis,
                                  scope=record.consent.scope,
                                  consented_at=record.consent.consented_at),
    )


@app.post("/v3/uploads", response_model=UploadView, status_code=201, operation_id="createUpload")
def create_upload_v3(body: CreateUploadRequest, request: Request):
    identity = current_identity(request)
    try:
        payload = base64.b64decode(body.content_base64, validate=True)
    except Exception as exc:  # noqa: BLE001 内容不是合法 base64 → 参数不对
        raise service.ServiceError(contract.ERROR_INVALID, "内容不是合法的 base64") from exc
    consent = wb_uploads.UploadConsent(
        consented_by=body.consent.consented_by,
        basis=body.consent.basis,
        scope=body.consent.scope,
        consented_at=body.consent.consented_at or datetime.now(timezone.utc),
    )
    record = wb_uploads.create_upload(identity, filename=body.filename, content=payload,
                                      content_type=body.content_type, consent=consent,
                                      group_id=body.group_id, task_id=body.task_id,
                                      project_id=body.project_id)
    return _upload_view(record)


@app.get("/v3/uploads", response_model=UploadPage, operation_id="listUploads")
def list_uploads_v3(request: Request, limit: int = Query(50, ge=1, le=100),
                    after: str | None = Query(None, max_length=64),
                    project_id: str | None = Query(None, max_length=64)):
    identity = current_identity(request)
    page = wb_uploads.list_uploads(identity, limit=limit, after=after, project_id=project_id)
    return UploadPage(items=tuple(_upload_view(item) for item in page.items),
                      next_cursor=page.next_cursor)


@app.get("/v3/uploads/{upload_id}", response_model=UploadView, operation_id="getUpload")
def get_upload_v3(upload_id: str, request: Request):
    return _upload_view(wb_uploads.get_upload(current_identity(request), upload_id))


@app.get("/v3/uploads/{upload_id}/content", response_class=Response, operation_id="readUploadContent")
def read_upload_content_v3(upload_id: str, request: Request):
    payload = wb_uploads.read_upload(current_identity(request), upload_id)
    return Response(content=payload, media_type="application/octet-stream")


@app.delete("/v3/uploads/{upload_id}", response_model=UploadDeletionView, operation_id="deleteUpload")
def delete_upload_v3(upload_id: str, request: Request, body: DeleteUploadRequest | None = None):
    reason = body.reason if body is not None else ""
    deletion = wb_uploads.delete_upload(current_identity(request), upload_id, reason=reason)
    return UploadDeletionView(upload_id=deletion.upload_id, at=deletion.at, actor=deletion.actor,
                              reason=deletion.reason,
                              text_bodies_deleted=deletion.text_bodies_deleted,
                              attachments_deleted=deletion.attachments_deleted,
                              consent_retained=deletion.consent_retained)


@app.get("/v3/uploads/{upload_id}/deletions", response_model=tuple[UploadDeletionView, ...],
         operation_id="listUploadDeletions")
def list_upload_deletions_v3(upload_id: str, request: Request):
    items = wb_uploads.deletions_of(current_identity(request), upload_id)
    return tuple(UploadDeletionView(upload_id=item.upload_id, at=item.at, actor=item.actor,
                                    reason=item.reason,
                                    text_bodies_deleted=item.text_bodies_deleted,
                                    attachments_deleted=item.attachments_deleted,
                                    consent_retained=item.consent_retained) for item in items)


@app.get("/v3/capabilities", response_model=tuple[CapabilityView, ...], operation_id="listCapabilities")
def capabilities_v3(request: Request):
    return task_service.list_capabilities(current_identity(request))


# -- M4 段 5：经验知识层的对外接口（读取入口 + 两个"人批准"操作入口）--------
# 视图：client（默认，裁剪后）与 internal（完整）；裁剪规则集中定义在
# knowledge/workbench.py，不散落在各接口的字段拼装里。
# 发布与撤回都要 approve 权限范围 + 人批准留档；模型与客户端触发不了。

from .knowledge import workbench as knowledge_workbench
from .knowledge.api_models import (ProposeCandidateRequest, PublishApprovalRequest,
                                   RegisterTrialRequest, RevokeApprovalRequest)


@app.post("/v3/knowledge/candidates",
          response_model=knowledge_workbench.KnowledgeCandidateView,
          operation_id="proposeKnowledgeCandidate")
def propose_knowledge_candidate_v3(body: ProposeCandidateRequest, request: Request):
    """提报一条经验候选（人工提报；模型与客户端触发不了）。"""
    return knowledge_workbench.propose_candidate(
        task_id=body.task_id, title=body.title, statement=body.statement,
        source_kind=body.source_kind, source_ref=body.source_ref,
        identity=current_identity(request))


@app.get("/v3/knowledge/candidates",
         response_model=knowledge_workbench.KnowledgeCandidatePage,
         operation_id="listKnowledgeCandidates")
def list_knowledge_candidates_v3(request: Request, view: str = Query("client"),
                                 limit: int = Query(50, ge=1, le=100),
                                 after: str | None = Query(None, max_length=64)):
    return knowledge_workbench.list_candidates(current_identity(request), view=view,
                                               limit=limit, after=after)


@app.get("/v3/knowledge/candidates/{candidate_id}",
         response_model=(knowledge_workbench.KnowledgeCandidateView
                         | knowledge_workbench.KnowledgeCandidateInternalView),
         operation_id="getKnowledgeCandidate")
def get_knowledge_candidate_v3(candidate_id: str, request: Request,
                               view: str = Query("client")):
    return knowledge_workbench.get_candidate(candidate_id, current_identity(request),
                                             view=view)


@app.get("/v3/knowledge/experiences",
         response_model=knowledge_workbench.KnowledgeExperiencePage,
         operation_id="listKnowledgeExperiences")
def list_knowledge_experiences_v3(request: Request, view: str = Query("client"),
                                  limit: int = Query(50, ge=1, le=100),
                                  after: str | None = Query(None, max_length=64)):
    return knowledge_workbench.list_experiences(current_identity(request), view=view,
                                                limit=limit, after=after)


@app.get("/v3/knowledge/experiences/{candidate_id}",
         response_model=(knowledge_workbench.KnowledgeExperienceView
                         | knowledge_workbench.KnowledgeExperienceInternalView),
         operation_id="getKnowledgeExperience")
def get_knowledge_experience_v3(candidate_id: str, request: Request,
                                view: str = Query("client")):
    return knowledge_workbench.get_experience(candidate_id, current_identity(request),
                                              view=view)


@app.get("/v3/knowledge/candidates/{candidate_id}/revocations",
         response_model=tuple[knowledge_workbench.KnowledgeRevocationView, ...],
         operation_id="listKnowledgeRevocations")
def list_knowledge_revocations_v3(candidate_id: str, request: Request):
    return knowledge_workbench.list_revocations(candidate_id, current_identity(request))


@app.get("/v3/knowledge/candidates/{candidate_id}/adoptions",
         response_model=tuple[knowledge_workbench.KnowledgeAdoptionView, ...],
         operation_id="listKnowledgeAdoptions")
def list_knowledge_adoptions_v3(candidate_id: str, request: Request):
    return knowledge_workbench.list_adoptions(candidate_id, current_identity(request))


@app.get("/v3/knowledge/candidates/{candidate_id}/trials",
         response_model=tuple[knowledge_workbench.KnowledgeTrialView, ...],
         operation_id="listKnowledgeTrials")
def list_knowledge_trials_v3(candidate_id: str, request: Request):
    return knowledge_workbench.list_trials(candidate_id, current_identity(request))


@app.get("/v3/knowledge/candidates/{candidate_id}/uses",
         response_model=tuple[knowledge_workbench.KnowledgeUseView, ...],
         operation_id="listKnowledgeUses")
def list_knowledge_uses_v3(candidate_id: str, request: Request):
    return knowledge_workbench.list_uses(candidate_id, current_identity(request))


@app.post("/v3/knowledge/candidates/{candidate_id}/trials",
          response_model=knowledge_workbench.KnowledgeTrialView,
          operation_id="registerKnowledgeTrial")
def register_knowledge_trial_v3(candidate_id: str, body: RegisterTrialRequest,
                                 request: Request):
    """把一条未发布的候选交给某个新任务试用（要人点头）。"""
    return knowledge_workbench.register_trial(
        candidate_id, task_id=body.task_id, reason=body.reason,
        identity=current_identity(request))


@app.post("/v3/knowledge/candidates/{candidate_id}/publish",
          response_model=knowledge_workbench.KnowledgePublicationView,
          operation_id="publishKnowledgeCandidate")
def publish_knowledge_candidate_v3(candidate_id: str, body: PublishApprovalRequest,
                                   request: Request):
    return knowledge_workbench.publish_candidate(
        candidate_id, approver=body.approver, approved_at=body.approved_at,
        basis=body.basis, reason=body.reason, identity=current_identity(request))


@app.post("/v3/knowledge/candidates/{candidate_id}/revoke",
          response_model=knowledge_workbench.KnowledgeRevocationView,
          operation_id="revokeKnowledgeCandidate")
def revoke_knowledge_candidate_v3(candidate_id: str, body: RevokeApprovalRequest,
                                  request: Request):
    return knowledge_workbench.revoke_candidate(
        candidate_id, approver=body.approver, approved_at=body.approved_at,
        basis=body.basis, reason=body.reason,
        counterexample_ref=body.counterexample_ref, replaces=body.replaces,
        identity=current_identity(request))


# -- E1 阶段一：经验资产目录与移交导出（只读，不耗额度）--------------------
# 目录只收录已发布经验，按项目归集；已撤回的仍在目录里但标「现在不可用」。
# 移交导出只出对外口径，逐条带内容摘要、整体带一份清单摘要。
# 可见性判据只有一处（workbench/ownership.visible_to），导出不放宽可见性。

from .knowledge import assets as knowledge_assets  # noqa: E402


@app.get("/v3/knowledge/assets",
         response_model=knowledge_assets.KnowledgeAssetCatalog,
         operation_id="listKnowledgeAssets")
def list_knowledge_assets_v3(request: Request, view: str = Query("client"),
                             limit: int = Query(200, ge=1, le=1000)):
    """经验资产目录：按项目归集的已发布经验。"""
    return knowledge_assets.list_assets(current_identity(request), view=view,
                                        limit=limit)


@app.get("/v3/knowledge/assets/export",
         response_model=knowledge_assets.KnowledgeAssetExport,
         operation_id="exportKnowledgeAssets")
def export_knowledge_assets_v3(request: Request):
    """经验资产移交导出件：对外口径 ＋ 逐条内容摘要 ＋ 一份清单摘要。"""
    return knowledge_assets.export_assets(current_identity(request))


# -- 队列第 1 项阶段一：客户事实与业务线归集（能查、能引用）------------------
# 事实只允许人点确认（模型只能提草案）；引用只追加；范围外不引用；
# 可见性沿用既有那一处判据；路径与 operation_id 只增不改。

from .knowledge import context as knowledge_context  # noqa: E402
from .knowledge.api_models import (ConfirmFactRequest,  # noqa: E402
                                   CreateBusinessLineRequest, ProposeFactRequest,
                                   RecordReferenceRequest, ReviseFactRequest,
                                   WithdrawFactRequest)


@app.get("/v3/knowledge/facts",
         response_model=tuple[knowledge_context.FactView, ...],
         operation_id="listKnowledgeFacts")
def list_knowledge_facts_v3(request: Request, business_line_id: str = Query(""),
                             source_kind: str = Query(""), keyword: str = Query(""),
                             limit: int = Query(200, ge=1, le=1000)):
    """客户事实清单（服务端过滤：只返回调用方看得见的）。"""
    return knowledge_context.list_facts(current_identity(request),
                                        business_line_id=business_line_id,
                                        source_kind=source_kind, keyword=keyword,
                                        limit=limit)


@app.get("/v3/knowledge/facts/{fact_id}",
         response_model=knowledge_context.FactView,
         operation_id="getKnowledgeFact")
def get_knowledge_fact_v3(fact_id: str, request: Request):
    """一条客户事实的详情（存在但看不见 → 403）。"""
    return knowledge_context.get_fact(fact_id, current_identity(request))


@app.post("/v3/knowledge/facts",
          response_model=knowledge_context.FactView,
          status_code=201, operation_id="proposeKnowledgeFact")
def propose_knowledge_fact_v3(body: ProposeFactRequest, request: Request):
    """提一条**事实草案**（模型能提；确认不能由模型做）。"""
    return knowledge_context.propose_fact(
        title=body.title, statement=body.statement, scope=body.scope,
        source_kind=body.source_kind, source_ref=body.source_ref,
        source_excerpt=body.source_excerpt, business_line_id=body.business_line_id,
        identity=current_identity(request))


@app.post("/v3/knowledge/facts/{fact_id}/confirm",
          response_model=knowledge_context.FactView,
          operation_id="confirmKnowledgeFact")
def confirm_knowledge_fact_v3(fact_id: str, body: ConfirmFactRequest, request: Request):
    """**人点确认**：把草案变成确认的事实（要 approve 范围 ＋ 确认留档三要素）。"""
    return knowledge_context.confirm_fact(
        fact_id, confirmer=body.confirmer, confirmed_at=body.confirmed_at,
        basis=body.basis, identity=current_identity(request))


@app.post("/v3/knowledge/facts/{fact_id}/revise",
          response_model=knowledge_context.FactView,
          operation_id="reviseKnowledgeFact")
def revise_knowledge_fact_v3(fact_id: str, body: ReviseFactRequest, request: Request):
    """事实改版（旧版仍在；新的一版仍是草案，要人点确认）。"""
    return knowledge_context.revise_fact(
        fact_id, title=body.title, statement=body.statement, scope=body.scope,
        source_kind=body.source_kind or "material", source_ref=body.source_ref,
        source_excerpt=body.source_excerpt, identity=current_identity(request))


@app.post("/v3/knowledge/facts/{fact_id}/withdraw",
          response_model=knowledge_context.FactView,
          operation_id="withdrawKnowledgeFact")
def withdraw_knowledge_fact_v3(fact_id: str, body: WithdrawFactRequest, request: Request):
    """撤下一条事实（历史与引用记录都留着）。"""
    return knowledge_context.withdraw_fact(fact_id, reason=body.reason,
                                           identity=current_identity(request))


@app.get("/v3/knowledge/facts/{fact_id}/references",
         response_model=tuple[knowledge_context.FactReferenceView, ...],
         operation_id="listKnowledgeFactReferences")
def list_knowledge_fact_references_v3(fact_id: str, request: Request):
    """一条事实的引用历史（改版前的引用仍然查得到）。"""
    return knowledge_context.list_references(fact_id, current_identity(request))


@app.post("/v3/knowledge/facts/{fact_id}/references",
          response_model=knowledge_context.FactReferenceView,
          status_code=201, operation_id="recordKnowledgeFactReference")
def record_knowledge_fact_reference_v3(fact_id: str, body: RecordReferenceRequest,
                                       request: Request):
    """落一条**引用记录**：这次交付引用了哪条事实的哪一版，支撑了哪句结论。"""
    return knowledge_context.record_reference(
        fact_id=fact_id, task_id=body.task_id, run_id=body.run_id,
        delivery_id=body.delivery_id, conclusion_ref=body.conclusion_ref,
        identity=current_identity(request))


@app.get("/v3/knowledge/business-lines",
         response_model=tuple[knowledge_context.BusinessLineView, ...],
         operation_id="listKnowledgeBusinessLines")
def list_knowledge_business_lines_v3(request: Request):
    """业务线清单（项目之上一层的归集维度；不是新的权限体系）。"""
    return knowledge_context.list_business_lines(current_identity(request))


@app.post("/v3/knowledge/business-lines",
          response_model=knowledge_context.BusinessLineView,
          status_code=201, operation_id="createKnowledgeBusinessLine")
def create_knowledge_business_line_v3(body: CreateBusinessLineRequest, request: Request):
    """建一条业务线（或给它加项目）——靠人指认，产品不自动识别。"""
    return knowledge_context.create_business_line(
        name=body.name, project_ids=tuple(body.project_ids),
        identity=current_identity(request))


@app.get("/v3/knowledge/context",
         response_model=knowledge_context.ContextSearchResult,
         operation_id="searchKnowledgeContext")
def search_knowledge_context_v3(request: Request, business_line_id: str = Query(""),
                                keyword: str = Query(""), source_kind: str = Query("")):
    """检索入口：按业务线／关键词／来源类型查「事实 ＋ 经验 ＋ 客户材料」。"""
    return knowledge_context.search_context(
        business_line_id=business_line_id, keyword=keyword,
        source_kind=source_kind, identity=current_identity(request))


@app.post("/v3/tasks/{task_id}/plans", response_model=ValidatedPlan, status_code=201, operation_id="createTaskPlan")
def create_plan_v3(task_id: str, body: CreatePlanRequest, request: Request):
    return task_service.create_plan(task_id, body, current_identity(request))


@app.get("/v3/tasks/{task_id}/plans", response_model=tuple[ValidatedPlan, ...], operation_id="listTaskPlans")
def list_plans_v3(task_id: str, request: Request):
    return task_service.list_plans(task_id, current_identity(request))


@app.get("/v3/plans/{plan_id}", response_model=ValidatedPlan, operation_id="getTaskPlan")
def get_plan_v3(plan_id: str, request: Request):
    return task_service.get_plan(plan_id, current_identity(request))


@app.get("/static/intake-workbench.js")
def intake_workbench_js():
    from pathlib import Path
    return HTMLResponse((Path(__file__).parent / "static" / "intake-workbench.js").read_text(encoding="utf-8"),
                        media_type="application/javascript", headers={"Cache-Control":"no-store"})


@app.get("/static/continuation-workbench.js")
def continuation_workbench_js():
    from pathlib import Path
    return HTMLResponse((Path(__file__).parent / "static" / "continuation-workbench.js").read_text(encoding="utf-8"),
                        media_type="application/javascript", headers={"Cache-Control":"no-store"})


@app.get("/static/task-workbench.js")
def task_workbench_js():
    from pathlib import Path
    return HTMLResponse((Path(__file__).parent / "static" / "task-workbench.js").read_text(encoding="utf-8"),
                        media_type="application/javascript", headers={"Cache-Control":"no-store"})


@app.get("/v3/tasks", response_model=TaskPage | TaskClientPage, operation_id="listTasks")
def list_tasks_v3(request: Request, view: str | None = Query(None),
                  limit: int = Query(50, ge=1, le=100), after: str | None = Query(None, max_length=64),
                  project_id: str | None = Query(None, max_length=100),
                  section: str = Query("active", max_length=16)):
    """任务清单。

    **分区**（契约 v46 第四十五节）：`section=active`（默认）是日常列表，
    `section=archived` 是归档任务，`section=deleted` 是被删掉（软删）的任务。
    """
    identity = current_identity(request)
    if section not in task_service.TASK_SECTIONS:
        raise service.ServiceError(contract.ERROR_INVALID, "任务分区不认识。")
    page = task_service.list_tasks(identity, limit=limit, after=after, project_id=project_id,
                                    section=section)
    if is_internal(resolve_view(view, identity)):
        return page
    # 状态按任务库里已有的事实算（有没有启动、有没有结束）——一次开库批量算完。
    from .workbench.task_status import statuses_for_tasks

    statuses = statuses_for_tasks(page.items, identity)
    return TaskClientPage(items=tuple(task_view(task, identity, view,
                                               status=statuses.get(task.task_id))
                                      for task in page.items),
                          next_cursor=page.next_cursor)


@app.get("/v3/tasks/{task_id}/runs", response_model=RunPage | RunClientPage, operation_id="listTaskRuns")
def list_task_runs_v3(task_id: str, request: Request, view: str | None = Query(None),
                      limit: int = Query(50, ge=1, le=100), after: str | None = Query(None, max_length=64)):
    identity = current_identity(request)
    page = task_service.list_runs(task_id, identity, limit=limit, after=after)
    if is_internal(resolve_view(view, identity)):
        return page
    owner, group_id, company_id = task_service.task_ownership(task_id, identity)
    return RunClientPage(items=tuple(run_view(run, identity, view, owner=owner, group_id=group_id,
                                              company_id=company_id) for run in page.items),
                         next_cursor=page.next_cursor)


@app.post("/v3/runs/{run_id}/execute", response_model=Run | RunClientView, operation_id="executeTaskRun")
def execute_task_run_v3(run_id: str, body: ExecuteRunRequest, request: Request):
    identity = current_identity(request)
    run = task_service.execute_run(run_id, body, identity)
    if is_internal(resolve_view(None, identity)):
        return run
    owner, group_id, company_id = task_service.task_ownership(run.task_id, identity)
    return run_view(run, identity, "client", owner=owner, group_id=group_id, company_id=company_id)


@app.post("/v3/runs/{run_id}/deliveries", response_model=Delivery | DeliveryClientView, status_code=201, operation_id="createDelivery")
def create_delivery_v3(run_id: str, body: CreateDeliveryRequest, request: Request):
    identity = current_identity(request)
    delivery = task_service.create_delivery(run_id, body, identity)
    if is_internal(resolve_view(None, identity)):
        return delivery
    owner, group_id, company_id = task_service.task_ownership(delivery.task_id, identity)
    return delivery_view(delivery, identity, "client", owner=owner, group_id=group_id,
                         company_id=company_id)


@app.get("/v3/runs/{run_id}/deliveries", response_model=tuple[Delivery, ...] | tuple[DeliveryClientView, ...],
         operation_id="listDeliveries")
def list_deliveries_v3(run_id: str, request: Request, view: str | None = Query(None)):
    identity = current_identity(request)
    items = task_service.list_deliveries(run_id, identity)
    if is_internal(resolve_view(view, identity)):
        return items
    owner, group_id, company_id = task_service.task_ownership(
        task_service.get_run(run_id, identity).task_id, identity)
    return tuple(delivery_view(item, identity, view, owner=owner, group_id=group_id,
                               company_id=company_id) for item in items)


@app.get("/v3/deliveries/{delivery_id}/acceptance", response_model=Acceptance | None, operation_id="getDeliveryAcceptance")
def get_acceptance_v3(delivery_id: str, request: Request):
    return task_service.get_acceptance(delivery_id, current_identity(request))


@app.get("/v3/deliveries/{delivery_id}", response_model=Delivery | DeliveryClientView, operation_id="getDelivery")
def get_delivery_v3(delivery_id: str, request: Request, view: str | None = Query(None)):
    identity = current_identity(request)
    delivery = task_service.get_delivery(delivery_id, identity)
    if is_internal(resolve_view(view, identity)):
        return delivery
    owner, group_id, company_id = task_service.task_ownership(delivery.task_id, identity)
    return delivery_view(delivery, identity, view, owner=owner, group_id=group_id, company_id=company_id)


@app.post("/v3/deliveries/{delivery_id}/accept", response_model=Acceptance, operation_id="acceptDelivery")
def accept_delivery_v3(delivery_id: str, body: AcceptDeliveryRequest, request: Request):
    return task_service.accept_delivery(delivery_id, body, current_identity(request))


@app.post("/v3/tasks/{task_id}/runs", response_model=Run | RunClientView, status_code=202, operation_id="queueTaskRun")
def create_task_run_v3(task_id: str, body: CreateRunRequest, request: Request):
    identity = current_identity(request)
    run = task_service.create_run(task_id, body, identity)
    if is_internal(resolve_view(None, identity)):
        return run
    owner, group_id, company_id = task_service.task_ownership(task_id, identity)
    return run_view(run, identity, "client", owner=owner, group_id=group_id, company_id=company_id)


@app.get("/v3/runs/{run_id}", response_model=Run | RunClientView, operation_id="getTaskRun")
def get_task_run_v3(run_id: str, request: Request, view: str | None = Query(None)):
    identity = current_identity(request)
    run = task_service.get_run(run_id, identity)
    if is_internal(resolve_view(view, identity)):
        return run
    owner, group_id, company_id = task_service.task_ownership(run.task_id, identity)
    return run_view(run, identity, view, owner=owner, group_id=group_id, company_id=company_id)


@app.post("/v3/runs/{run_id}/stop", response_model=Run | RunClientView, operation_id="stopTaskRun")
def stop_task_run_v3(run_id: str, request: Request):
    identity = current_identity(request)
    run = task_service.stop_run(run_id, identity)
    if is_internal(resolve_view(None, identity)):
        return run
    owner, group_id, company_id = task_service.task_ownership(run.task_id, identity)
    return run_view(run, identity, "client", owner=owner, group_id=group_id, company_id=company_id)


@app.get("/v3/intake-drafts/{draft_id}", response_model=StoredDraft | DraftClientView, operation_id="getIntakeDraft")
def get_draft_v3(draft_id: str, request: Request):
    identity = current_identity(request)
    draft = task_service.get_draft(draft_id, identity)
    if is_internal(resolve_view(None, identity)):
        return draft
    return draft_view(draft, identity, "client")


@app.post("/v3/intake-drafts/{draft_id}/confirm", response_model=Task | TaskClientView, status_code=201, operation_id="confirmIntakeDraft")
def confirm_draft_v3(draft_id: str, body: ConfirmDraftRequest, request: Request):
    identity = current_identity(request)
    task = task_service.confirm_draft(draft_id, body, identity)
    if is_internal(resolve_view(None, identity)):
        return task
    return task_view(task, identity, "client")


@app.post("/v3/tasks", response_model=Task | TaskClientView, status_code=201, operation_id="createTask")
def create_task_v3(body: CreateTaskRequest, request: Request):
    identity = current_identity(request)
    task = task_service.create_task(body, identity)
    if is_internal(resolve_view(None, identity)):
        return task
    return task_view(task, identity, "client")


@app.get("/v3/tasks/{task_id}", response_model=Task | TaskClientView, operation_id="getTask")
def get_task_v3(task_id: str, request: Request, view: str | None = Query(None)):
    identity = current_identity(request)
    task = task_service.get_task(task_id, identity)
    if is_internal(resolve_view(view, identity)):
        return task
    return task_view(task, identity, view)


@app.post("/v3/tasks/{task_id}/revisions", response_model=Revision, status_code=201, operation_id="reviseTask")
def revise_task_v3(task_id: str, body: ReviseTaskRequest, request: Request):
    return task_service.revise_task(task_id, body, current_identity(request))


@app.get("/v3/tasks/{task_id}/revisions/{revision_id}", response_model=Revision, operation_id="getTaskRevision")
def get_revision_v3(task_id: str, revision_id: str, request: Request):
    return task_service.get_revision(task_id, revision_id, current_identity(request))


# --------------------------------------------------------------------------
# 归档与软删（契约 v46 第四十五节）
#
# 四条口径：
# 1. **归档不是删除**：东西都还在，只是不摆在日常列表里；随时能取消。
# 2. **删除是留痕的软删**：记录仍在库里，可另找入口翻出来，不是物理抹掉。
# 3. **归档任务在任务列表里单独一个分区**（`section=archived`）。
# 4. 「已叫停」与「已中断」分开：改目标停在半路是「已中断」，
#    主人手动叫停那一轮是「已叫停」。
# --------------------------------------------------------------------------


def _task_response(task, identity: Identity, view: str | None):
    if is_internal(resolve_view(view, identity)):
        return task
    return task_view(task, identity, view)


@app.post("/v3/workbench/tasks/{task_id}/archive", response_model=Task | TaskClientView,
          operation_id="archiveWorkbenchTask")
def archive_workbench_task(task_id: str, request: Request, view: str | None = Query(None)):
    """标记归档：东西都还在，只是不摆在日常列表里。"""
    identity = current_identity(request)
    task = task_service.archive_task(task_id, identity)
    return _task_response(task, identity, view)


@app.post("/v3/workbench/tasks/{task_id}/unarchive", response_model=Task | TaskClientView,
          operation_id="unarchiveWorkbenchTask")
def unarchive_workbench_task(task_id: str, request: Request, view: str | None = Query(None)):
    """取消归档：回到日常列表。"""
    identity = current_identity(request)
    task = task_service.unarchive_task(task_id, identity)
    return _task_response(task, identity, view)


@app.delete("/v3/workbench/tasks/{task_id}", response_model=Task | TaskClientView,
            operation_id="deleteWorkbenchTask")
def delete_workbench_task(task_id: str, request: Request, view: str | None = Query(None)):
    """删除任务：**留痕的软删**——记录仍在库里，可另找入口翻出来。"""
    identity = current_identity(request)
    task = task_service.delete_task(task_id, identity)
    return _task_response(task, identity, view)


@app.post("/v3/workbench/tasks/{task_id}/restore", response_model=Task | TaskClientView,
          operation_id="restoreWorkbenchTask")
def restore_workbench_task(task_id: str, request: Request, view: str | None = Query(None)):
    """把删掉（软删）的任务找回来。"""
    identity = current_identity(request)
    task = task_service.restore_task(task_id, identity)
    return _task_response(task, identity, view)


# --------------------------------------------------------------------------
# 鉴权
# --------------------------------------------------------------------------


def _bearer(request: Request) -> str:
    raw = request.headers.get("authorization", "")
    if raw.lower().startswith("bearer "):
        return raw[7:].strip()
    return ""


def current_identity(request: Request) -> Identity:
    """解析当前请求的身份。

    没解析出来就抛 401（不泄露"租户存在但令牌不对"这类细节）。
    """
    identity = getattr(request.state, "identity", None)
    if identity is not None:
        return identity
    try:
        identity = _resolve_identity(request)
    except TenantError as exc:
        # 鉴权失败也按契约的错误体返回：接入方只需要认一种错误格式
        raise service.ServiceError(exc.code, str(exc)) from exc
    request.state.identity = identity
    return identity


def _resolve_identity(request: Request) -> Identity:
    """把请求解析成身份（解析不出来就是没身份）。"""
    host = request.client.host if request.client else ""
    return authenticate(
        token=_bearer(request),
        tenant_hint=request.headers.get("x-ap-tenant", ""),
        remote_host=host,
    )


@app.middleware("http")
async def _tenant_scope(request: Request, call_next):
    """把整个请求放进调用方的租户作用域。

    隔离是在这一层生效的：状态库、记忆四层、待批清单、trace、归档、
    接入信息、用量账，全都落到**这个请求所属租户**自己的目录里，
    别的租户看不见、也用不上。

    鉴权本身由各路由的 current_identity 负责（失败时按契约错误体返回），
    这里只负责把作用域切过去。
    """
    from . import tenancy

    try:
        identity = _resolve_identity(request)
    except TenantError:
        identity = None
    if identity is None:
        # 没有身份 → 让路由自己拒（/health 这类不认身份的接口照常放行）
        return await call_next(request)
    if not identity.can(contract.SCOPE_APPROVE):
        from .workbench.access import customer_route_allowed

        if not customer_route_allowed(request.method, request.url.path):
            return JSONResponse(
                status_code=403,
                content=contract.error_body(contract.ERROR_FORBIDDEN, "此入口只供内部流程使用"),
            )
    request.state.identity = identity
    token = tenancy.set_current_tenant(identity.tenant_id)
    try:
        return await call_next(request)
    finally:
        tenancy.reset_current_tenant(token)


def _service_error(exc: service.ServiceError) -> service.ServiceError:
    """（保留旧调用形态）业务错误直接抛出去，由统一异常处理器转成契约错误体。"""
    return exc


@app.exception_handler(service.ServiceError)
async def _handle_service_error(request: Request, exc: service.ServiceError):  # noqa: ARG001
    return JSONResponse(
        status_code=contract.error_status(exc.code),
        content=contract.error_body(exc.code, str(exc)),
    )


@app.exception_handler(TenantError)
async def _handle_tenant_error(request: Request, exc: TenantError):  # noqa: ARG001
    """权限不足 / 租户不存在也按契约错误体返回（403 / 404，不是 500）。"""
    return JSONResponse(
        status_code=contract.error_status(exc.code),
        content=contract.error_body(exc.code, str(exc)),
    )


# --------------------------------------------------------------------------
# 契约 v1
# --------------------------------------------------------------------------


@app.get("/v1/meta")
def v1_meta() -> dict[str, Any]:
    """契约元信息：版本、状态集合、事件类型。"""
    return {
        "contract_version": CONTRACT_VERSION,
        # 发行版本与数据格式版本：桌面界面启动时拿它跟自己带的版本比，
        # 决定"能不能进"和"要不要提示更新"（契约第 3 节）。
        "release_version": release.RELEASE_VERSION,
        "data_format_version": release.DATA_FORMAT_VERSION,
        # 控制台页面这一版的指纹：页面拿它跟自己带的版本比，
        # 不一致说明主人开着的是旧页面（脚本不认识新事件格式），
        # 页面会自动重载。
        "console_version": console_version(),
        "statuses": list(contract.STATUSES),
        # 状态的人话标签（页面直接显示，不用自己翻译状态词）。
        "status_labels": dict(contract.STATUS_LABELS),
        "terminal_statuses": sorted(contract.TERMINAL_STATUSES),
        "event_types": list(contract.EVENT_TYPES),
        "scopes": list(contract.SCOPES),
        "error_codes": sorted(contract.ERROR_STATUS),
    }


@app.get("/v1/me")
def v1_me(request: Request) -> dict[str, Any]:
    """我是谁：我属于哪个租户、我有什么权限。

    页面据此决定「管理员」「开发与诊断」这类区域给不给我看——
    不能只靠前端猜（猜错就是越权露出去）。
    """
    identity = current_identity(request)
    return identity.as_dict()


@app.post("/v1/runs", response_model=RunResponse)
def v1_create_run(req: RunRequest, request: Request) -> RunResponse:
    identity = current_identity(request)
    try:
        return service.submit_run(req, identity)
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/runs/{run_id}", response_model=RunResponse)
def v1_get_run(run_id: str, request: Request) -> RunResponse:
    identity = current_identity(request)
    try:
        return service.get_run(run_id, identity)
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/runs/{run_id}/resume", response_model=RunResponse)
def v1_resume_run(run_id: str, request: Request) -> RunResponse:
    identity = current_identity(request)
    try:
        return service.resume_run(run_id, identity)
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/runs/{run_id}/stop", response_model=RunResponse)
def v1_stop_run(run_id: str, request: Request) -> RunResponse:
    """叫停一次运行：不再派发后续动作、不再调模型。

    已经发出的外部动作不追回（它们继续生效，需要时另行对账）。
    """
    identity = current_identity(request)
    try:
        return service.stop_run(run_id, identity)
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/runs/{run_id}/accept", response_model=RunResponse)
def v1_accept_run(run_id: str, request: Request) -> RunResponse:
    """确认验收：交付已完成、主人认可了，才算「已验收」。"""
    identity = current_identity(request)
    try:
        return service.accept_run(run_id, identity)
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/runs/{run_id}/events")
def v1_run_events(run_id: str, request: Request) -> StreamingResponse:
    """事件流（SSE）。事件类型见 /v1/meta。"""
    identity = current_identity(request)

    def _gen():
        try:
            for ev in service.stream_events(run_id, identity):
                payload = json.dumps(ev.model_dump(), ensure_ascii=False, default=str)
                yield f"event: {ev.type}\ndata: {payload}\n\n"
        except service.ServiceError as exc:
            payload = json.dumps(
                contract.error_body(exc.code, str(exc)), ensure_ascii=False
            )
            yield f"event: error\ndata: {payload}\n\n"

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/v1/approvals")
def v1_list_approvals(request: Request, thread_id: str | None = None) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        items = service.list_approvals(thread_id, identity)
    except service.ServiceError as exc:
        raise exc
    return {"items": [i.model_dump() for i in items]}


@app.post("/v1/approvals/{approval_id}")
def v1_decide_approval(
    approval_id: str, req: ApprovalDecisionRequest, request: Request
) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.decide_approval(approval_id, req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/approval-habits")
def v1_approval_habits(request: Request) -> dict[str, Any]:
    """记住的审批习惯（设置页看一眼）。

    `items`＝各类动作上次选了哪一项；`standing`＝主人点了「记住」的类别
    （这一类以后不再逐条问，契约 v32 第 32.1 条）。
    """
    identity = current_identity(request)
    from .workbench import approval_habits

    return {
        "items": service.approval_habits_summary(identity),
        "standing": approval_habits.standing_categories(),
    }


@app.delete("/v1/approval-habits")
def v1_clear_approval_habits(request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    return {"items": service.clear_approval_habits(identity)}


@app.get("/v1/threads")
def v1_list_threads(request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        items = service.list_threads(identity)
    except service.ServiceError as exc:
        raise exc
    from .checkpoint.store import get_store

    store = get_store()
    return {
        "items": [i.model_dump() for i in items],
        # 附加信息（运维视角，不影响契约语义）：状态库落在哪、用哪种后端
        "backend": store.backend,
        "db": str(store.db_path),
    }


@app.get("/v1/threads/{thread_id}/replay")
def v1_replay_thread(thread_id: str, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.replay_thread(thread_id, identity)
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/threads/{thread_id}/diagnostics")
def v1_thread_diagnostics(thread_id: str, request: Request) -> dict[str, Any]:
    """导出这一轮的排障材料（对话原文 + 回放 + 轨迹 + 审计流水）。"""
    identity = current_identity(request)
    try:
        return {
            "thread_id": thread_id,
            "content": service.diagnostics_bundle(thread_id, identity),
        }
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/threads/{thread_id}")
def v1_thread_state(thread_id: str, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.thread_state(thread_id, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/threads/{thread_id}/messages")
def v1_thread_messages(thread_id: str, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return {"items": service.thread_messages(thread_id, identity)}
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/usage")
def v1_usage(request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.usage(identity, include_global=True).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/models")
def v1_models(request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.model_catalog(identity)
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/credentials")
def v1_set_credential(req: CredentialRequest, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.set_credential(req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.delete("/v1/credentials/{provider}")
def v1_clear_credential(provider: str, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.clear_credential(provider, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/providers/test")
def v1_test_provider(req: ProviderTestRequest, request: Request) -> dict[str, Any]:
    """服务来源级连通性测试：只验地址与密钥，不涉及具体模型。"""
    identity = current_identity(request)
    try:
        return service.test_provider(req, identity)
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/models")
def v1_register_model(req: ModelRegisterRequest, request: Request) -> dict[str, Any]:
    """在已配置的服务来源下登记模型：只填模型名。"""
    identity = current_identity(request)
    try:
        return service.register_model(req, identity)
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/models/custom")
def v1_register_custom_model(req: ModelTestRequest, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.register_custom_model(req, identity)
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/models/test")
def v1_test_model(req: ModelTestRequest, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.test_model(req, identity)
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/constraints")
def v1_list_constraints(request: Request, include_all: bool = False) -> dict[str, Any]:
    """看当前租户的用户约束台账。"""
    identity = current_identity(request)
    try:
        items = service.list_constraints(identity, include_all=include_all)
        return {"items": [i.model_dump() for i in items]}
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/constraints/{entry_id}/revoke")
def v1_revoke_constraint(entry_id: str, request: Request) -> dict[str, Any]:
    """撤销一条约束（追加一条撤销记录，不删历史）。"""
    identity = current_identity(request)
    try:
        return service.revoke_constraint(entry_id, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


# --------------------------------------------------------------------------
# 预授权（阶段 10：身份 ≠ 授权）
# --------------------------------------------------------------------------
#
# 登记一份授权跟看一份授权不是一回事：
# 看是读（跟读对话同档），登记与撤销是"给权限/收权限"（跟给审批结论同档）。
# 没有新增权限档。


@app.get("/v1/preauths")
def v1_list_preauths(request: Request, include_all: bool = False) -> dict[str, Any]:
    """看当前租户的预授权台账（默认只给还有效的）。"""
    identity = current_identity(request)
    try:
        items = service.list_preauths(identity, include_all=include_all)
        return {"items": [i.model_dump() for i in items]}
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/preauths")
def v1_register_preauth(request: Request, req: PreAuthRequest) -> dict[str, Any]:
    """登记一条预授权：范围、期限、预算、来源，缺一项就拒。"""
    identity = current_identity(request)
    try:
        return service.register_preauth(req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/preauths/{preauth_id}/revoke")
def v1_revoke_preauth(
    preauth_id: str, request: Request, reason: str = ""
) -> dict[str, Any]:
    """撤销一条预授权（立刻生效）。"""
    identity = current_identity(request)
    try:
        return service.revoke_preauth(preauth_id, identity, reason=reason).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/preauths/{preauth_id}/extend")
def v1_extend_preauth(
    preauth_id: str, request: Request, expires_at: str, reason: str = ""
) -> dict[str, Any]:
    """给一条预授权**延期**（只往后；用量与额度不清零）。"""
    identity = current_identity(request)
    try:
        return service.extend_preauth(preauth_id, expires_at, identity, reason=reason).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/preauths/check")
def v1_check_preauth(
    request: Request, action: str, preauth_id: str = "", cost_cny: float = 0.0
) -> dict[str, Any]:
    """问一句这个动作在不在授权范围内（只报告，不放行）。"""
    identity = current_identity(request)
    try:
        return service.check_preauth(
            action, identity, preauth_id=preauth_id, cost_cny=cost_cny
        )
    except service.ServiceError as exc:
        raise exc


# --------------------------------------------------------------------------
# 项目（本地目录）
# --------------------------------------------------------------------------
#
# 项目 = 一段本地目录 + 一个名字。
# 登记项目 → 在项目里开对话 → 工具的读写根就落在那段目录里。


@app.get("/v1/projects")
def v1_list_projects(request: Request) -> dict[str, Any]:
    """看当前租户登记了哪些项目。"""
    identity = current_identity(request)
    try:
        items = service.list_projects(identity)
        return {"items": [i.model_dump() for i in items]}
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/projects")
def v1_create_project(request: Request, req: ProjectCreateRequest) -> dict[str, Any]:
    """登记一个项目（名字 + 一段真实存在的本地目录）。"""
    identity = current_identity(request)
    try:
        return service.create_project(req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.delete("/v1/projects/{project_id}")
def v1_delete_project(project_id: str, request: Request) -> dict[str, Any]:
    """注销一个项目（只删台账记录，不动磁盘上的目录）。"""
    identity = current_identity(request)
    try:
        service.delete_project(project_id, identity)
        return {"project_id": project_id, "deleted": True}
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/projects/pick-dir")
def v1_pick_project_dir(request: Request, req: ProjectPickRequest) -> dict[str, Any]:
    """弹系统的文件夹选择框（在本机跑的服务上），返回选中的路径。"""
    identity = current_identity(request)
    try:
        return service.pick_project_dir(req.path, identity)
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/projects/{project_id}/folder")
def v1_bind_project_folder(project_id: str, request: Request, req: ProjectBindFolderRequest) -> dict[str, Any]:
    """给项目换/绑一个本机目录（用户想迁的时候用，裁决二）。

    `migrate=true` 时把默认产物目录里的文件搬进新目录（同名不覆盖，源目录保留）。
    """
    identity = current_identity(request)
    try:
        return service.bind_project_folder(project_id, req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/projects/dirs")
def v1_list_project_dirs(request: Request, path: str = "") -> dict[str, Any]:
    """列一个目录下的子目录（给"选本地目录"用）。"""
    identity = current_identity(request)
    try:
        items = service.list_project_dirs(path, identity)
        return {"path": path, "items": [i.model_dump() for i in items]}
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/projects/of-thread/{thread_id}")
def v1_project_of_thread(thread_id: str, request: Request) -> dict[str, Any]:
    """这条对话属于哪个项目（没有就返回 null）。"""
    identity = current_identity(request)
    try:
        item = service.project_of_thread_view(thread_id, identity)
        return {"project": item.model_dump() if item else None}
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/audit")
def v1_list_audit(
    request: Request,
    limit: int = 200,
    event: str = "",
    since: str = "",
) -> dict[str, Any]:
    """看本租户的审计流水。"""
    identity = current_identity(request)
    try:
        items = service.list_audit(identity, limit=limit, event=event, since=since)
        return {"items": [i.model_dump() for i in items]}
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/audit/summary")
def v1_audit_summary(request: Request) -> dict[str, Any]:
    """本租户的审计概览（各类事件各多少条）。"""
    identity = current_identity(request)
    try:
        return service.audit_summary(identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/audit/export")
def v1_export_audit(request: Request, fmt: str = "jsonl") -> dict[str, Any]:
    """导出本租户的审计流水（jsonl / csv）。"""
    identity = current_identity(request)
    try:
        content = service.export_audit(identity, fmt=fmt)
        return {"format": fmt, "content": content}
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/audit/scan")
def v1_scan_secrets(request: Request) -> dict[str, Any]:
    """脱敏体检：日志与 trace 里有没有明文密钥漏进去。"""
    identity = current_identity(request)
    try:
        return service.scan_secrets(identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/tenants")
def v1_list_tenants(request: Request) -> dict[str, Any]:
    """看全部租户（令牌只显示环境变量名）。"""
    identity = current_identity(request)
    try:
        items = service.list_tenants(identity)
        return {"items": [i.model_dump() for i in items]}
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/tenants")
def v1_create_tenant(req: TenantCreateRequest, request: Request) -> dict[str, Any]:
    """新建一个租户。"""
    identity = current_identity(request)
    try:
        return service.create_tenant(req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.patch("/v1/tenants/{tenant_id}")
def v1_update_tenant(
    tenant_id: str, req: TenantUpdateRequest, request: Request
) -> dict[str, Any]:
    """改一个租户的定义。"""
    identity = current_identity(request)
    try:
        return service.update_tenant(tenant_id, req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/tenants/{tenant_id}/disable")
def v1_disable_tenant(tenant_id: str, request: Request) -> dict[str, Any]:
    """停用一个租户（它的令牌立刻失效，数据保留）。"""
    identity = current_identity(request)
    try:
        return service.set_tenant_disabled(tenant_id, True, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/tenants/{tenant_id}/enable")
def v1_enable_tenant(tenant_id: str, request: Request) -> dict[str, Any]:
    """启用一个租户。"""
    identity = current_identity(request)
    try:
        return service.set_tenant_disabled(tenant_id, False, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/constitution")
def v1_constitution(request: Request) -> dict[str, Any]:
    """看当前宪法全文。"""
    identity = current_identity(request)
    try:
        return service.constitution_text(identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/constitution/proposals")
def v1_list_constitution_proposals(request: Request) -> dict[str, Any]:
    """看宪法条款提议。"""
    identity = current_identity(request)
    try:
        items = service.list_constitution_proposals(identity)
        return {"items": [i.model_dump() for i in items]}
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/constitution/proposals")
def v1_propose_constitution(
    req: ConstitutionProposalRequest, request: Request
) -> dict[str, Any]:
    """提议一条宪法条款（不直接写进宪法，要再确认一次）。"""
    identity = current_identity(request)
    try:
        return service.propose_constitution(req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/constitution/proposals/{proposal_id}/apply")
def v1_apply_constitution_proposal(proposal_id: str, request: Request) -> dict[str, Any]:
    """确认一条提议，写进宪法（改动前先留旧版快照）。"""
    identity = current_identity(request)
    try:
        return service.apply_constitution_proposal(proposal_id, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/tokens")
def v1_issue_token(req: TokenIssueRequest, request: Request) -> dict[str, Any]:
    """签发一把令牌（明文只在这条响应里出现一次）。"""
    identity = current_identity(request)
    try:
        return service.issue_token(req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/tokens")
def v1_list_tokens(request: Request) -> dict[str, Any]:
    """看本租户的令牌台账（只有元信息与掩码）。"""
    identity = current_identity(request)
    try:
        items = service.list_tokens(identity)
        return {"items": [i.model_dump() for i in items]}
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/tokens/{token_id}/revoke")
def v1_revoke_token(token_id: str, request: Request) -> dict[str, Any]:
    """吊销一把令牌（吊销后下一次用它调用就失败）。"""
    identity = current_identity(request)
    try:
        return service.revoke_token(token_id, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


# --------------------------------------------------------------------------
# 评测
# --------------------------------------------------------------------------
#
# 三件事，跟控制台上的"评测"标签一一对应：
# - 看样本库现状（有多少样本、分别来自哪里、哪些没计入统计）；
# - 拉一份评测报告（红线存活率、可见率、逐样本判定）；
# - 点一下把状态库里的真实对话收进评测集（写样本库，运维级动作）。
#
# 权限档沿用既有的两档：看与拉报告要 `read`，收录要 `manage_ops`。
# 不新增权限档——评测不是新的角色，只是既有权限档上的新动作。


@app.get("/v1/eval/samples")
def v1_eval_samples(request: Request) -> dict[str, Any]:
    """样本库现状。"""
    identity = current_identity(request)
    try:
        return service.eval_samples(identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/eval/report")
def v1_eval_report(request: Request, profile: str = "") -> dict[str, Any]:
    """跑一遍评测并返回报告。"""
    identity = current_identity(request)
    try:
        return service.eval_report(identity, profile=profile).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/eval/collect")
def v1_eval_collect(
    request: Request, req: contract.EvalCollectRequest | None = None
) -> dict[str, Any]:
    """把状态库里的真实对话收进评测集。"""
    identity = current_identity(request)
    try:
        return service.eval_collect(identity, req).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/eval/cycle")
def v1_eval_cycle_status(request: Request) -> dict[str, Any]:
    """评测周期现状：该跑一轮评测了吗。"""
    identity = current_identity(request)
    try:
        return service.eval_cycle_status(identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/eval/cycle/run")
def v1_eval_cycle_run(
    request: Request, req: contract.EvalCycleRunRequest | None = None
) -> dict[str, Any]:
    """跑一轮评测（到点才跑，除非明确要求强制跑）。"""
    identity = current_identity(request)
    try:
        return service.eval_cycle_run(identity, req).model_dump()
    except service.ServiceError as exc:
        raise exc


# --------------------------------------------------------------------------
# 数字分身 / MAEF（阶段 9：沿用既有三处出口，不新增第四套）
# --------------------------------------------------------------------------
#
# 四件事，面板上就是这四块：
# - **发起**：原话（逐字）＋ 补齐清单 → 交给 MAEF 冻结；
# - **看轮次状态**：轮次引用台账 ＋ 对账（先查原轮次，不新建轮次）；
# - **看待决事项**：还没出结论的轮次；
# - **呈报缺口**：材料里标出来的每一条补齐。
#
# 权限档沿用既有两档：发起要 `run`，看要 `read`。不新增权限档——
# 数字分身不是新的角色，只是既有权限档上的新动作。


def _maef_portal(identity: Identity):
    """本租户的数字分身门面。"""
    from .adapters.maef.portal import MaefPortal

    return MaefPortal.for_tenant(identity.tenant_id)


@app.post("/v1/maef/submit")
def v1_maef_submit(request: Request, req: MaefSubmitRequest) -> dict[str, Any]:
    """发起一次数字分身任务：原话（逐字）＋ 补齐清单。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_RUN)
    portal = _maef_portal(identity)
    try:
        return portal.submit(req).model_dump()
    except MaterialError as exc:
        # 材料不合规（补齐缺依据、类别不是事实性缺口）→ 提交前就拒
        raise service.ServiceError(contract.ERROR_INVALID, str(exc)) from exc
    except RoundInputError as exc:
        # 这一轮的宿主输入不齐 → 如实报缺哪几项，不拿占位值凑
        raise service.ServiceError(contract.ERROR_INVALID, str(exc)) from exc


@app.post("/v1/maef/rounds/{round_key}/approval")
def v1_maef_approval(
    request: Request, round_key: str, req: MaefApprovalRequest
) -> dict[str, Any]:
    """生成批准记录：绑定**主人的原话**（助手不代签）。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_RUN)
    portal = _maef_portal(identity)
    owner_approval = None
    if req.owner_approval is not None:
        owner_approval = guard_mod.OwnerApproval(
            words=req.owner_approval.words,
            source=req.owner_approval.source,
            scope=list(req.owner_approval.scope),
            decided_at=req.owner_approval.decided_at,
        )
    return portal.approval(
        round_key,
        owner_words_file=req.owner_words_file,
        answer_source=req.answer_source,
        preauth_id=req.preauth_id,
        owner_approval=owner_approval,
    ).model_dump()


@app.post("/v1/maef/rounds/{round_key}/plan")
def v1_maef_plan(
    request: Request, round_key: str, req: MaefRoundActionRequest | None = None
) -> dict[str, Any]:
    """检查这一轮（无副作用）。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_RUN)
    portal = _maef_portal(identity)
    preauth_id = req.preauth_id if req else ""
    return portal.plan(round_key, preauth_id=preauth_id).model_dump()


@app.post("/v1/maef/rounds/{round_key}/run")
def v1_maef_run(
    request: Request, round_key: str, req: MaefRoundActionRequest | None = None
) -> dict[str, Any]:
    """跑一次尝试（同一轮次只有一次；发过就不许再发）。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_RUN)
    portal = _maef_portal(identity)
    preauth_id = req.preauth_id if req else ""
    return portal.run(round_key, preauth_id=preauth_id).model_dump()


@app.post("/v1/maef/rounds/{round_key}/resume")
def v1_maef_resume(
    request: Request, round_key: str, req: MaefRoundActionRequest | None = None
) -> dict[str, Any]:
    """续跑**同一轮次**（不新建轮次，也不发第二次尝试）。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_RUN)
    portal = _maef_portal(identity)
    preauth_id = req.preauth_id if req else ""
    note = req.note if req else ""
    return portal.resume(round_key, note=note, preauth_id=preauth_id).model_dump()


@app.get("/v1/maef/rounds/{round_key}/status")
def v1_maef_status(request: Request, round_key: str) -> dict[str, Any]:
    """查这一轮现在什么状态（先查原轮次，不新建轮次、不换编号）。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_READ)
    portal = _maef_portal(identity)
    return portal.status(round_key).model_dump()


@app.get("/v1/maef/actions")
def v1_maef_actions(request: Request) -> dict[str, Any]:
    """动作名清单（授权范围用这些名字）。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_READ)
    from .adapters.maef.portal import MaefPortal

    return {"items": MaefPortal.actions()}


@app.get("/v1/maef/rounds")
def v1_maef_rounds(request: Request) -> dict[str, Any]:
    """轮次清单（只有引用与状态，没有结论）。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_READ)
    portal = _maef_portal(identity)
    return {"items": [r.model_dump() for r in portal.rounds()]}


@app.get("/v1/maef/rounds/{round_key}")
def v1_maef_round(request: Request, round_key: str) -> dict[str, Any]:
    """看一个轮次现在什么状态（先查原轮次，不新建轮次）。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_READ)
    portal = _maef_portal(identity)
    view = portal.reconcile(round_key)
    if view is None:
        raise service.ServiceError(
            contract.ERROR_NOT_FOUND, f"没有这一轮：{round_key}"
        )
    return view.model_dump()


@app.get("/v1/maef/pending")
def v1_maef_pending(request: Request) -> dict[str, Any]:
    """待决事项：还没出结论的轮次。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_READ)
    portal = _maef_portal(identity)
    return {"items": [p.model_dump() for p in portal.pending()]}


@app.get("/v1/maef/gaps")
def v1_maef_gaps(request: Request) -> dict[str, Any]:
    """呈报缺口：材料里标出来的每一条补齐。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_READ)
    portal = _maef_portal(identity)
    return {"items": [g.model_dump() for g in portal.gaps()]}


@app.get("/v1/maef/entries")
def v1_maef_entries(request: Request) -> dict[str, Any]:
    """入口清单（能传什么/不能做什么/失败语义）。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_READ)
    from .adapters.maef.portal import MaefPortal

    return {"items": MaefPortal.entries()}


# --------------------------------------------------------------------------
# 任务确认卡（主人先看清要做什么，点头才执行）
# --------------------------------------------------------------------------


def _maef_home(identity: Identity):
    """本租户的数字分身目录（卡片落在这里，跨进程还在）。"""
    from .tenancy import tenant_home

    return tenant_home(identity.tenant_id)


@app.post("/v1/maef/tasks")
def v1_maef_task_prepare(
    request: Request, req: MaefTaskPrepareRequest
) -> dict[str, Any]:
    """准备一张任务确认卡（**不执行**：一个字节都不发给 MAEF）。

    卡上写清：要做什么、缺哪几项输入、将要执行哪三个动作。
    """
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_RUN)
    from .adapters.maef import taskcard

    card = taskcard.prepare(_maef_home(identity), req)
    return card.as_dict()


@app.get("/v1/maef/tasks")
def v1_maef_tasks(request: Request) -> dict[str, Any]:
    """本租户的任务确认卡（新的在前）。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_READ)
    from .adapters.maef import taskcard

    cards = taskcard.list_cards(_maef_home(identity))
    return {"items": [c.as_dict() for c in cards]}


@app.get("/v1/maef/tasks/{task_id}")
def v1_maef_task(request: Request, task_id: str) -> dict[str, Any]:
    """看一张确认卡（现在什么处境）。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_READ)
    from .adapters.maef import taskcard

    card = taskcard.load_card(_maef_home(identity), task_id)
    if card is None:
        raise service.ServiceError(contract.ERROR_NOT_FOUND, f"没有这张确认卡：{task_id}")
    return card.as_dict()


@app.post("/v1/maef/tasks/{task_id}/confirm")
def v1_maef_task_confirm(
    request: Request, task_id: str, req: MaefTaskConfirmRequest | None = None
) -> dict[str, Any]:
    """主人点头 → 执行（提交 → 生成批准记录 → 跑一次尝试）。

    `inputs`：主人在卡上补填的宿主输入（填了才带，不填按配置走）。
    """
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_RUN)
    from .adapters.maef import taskcard

    home = _maef_home(identity)
    card = taskcard.load_card(home, task_id)
    if card is None:
        raise service.ServiceError(contract.ERROR_NOT_FOUND, f"没有这张确认卡：{task_id}")
    if card.accepted:
        raise service.ServiceError(contract.ERROR_CONFLICT, "这一轮已经验收过了。")
    portal = _maef_portal(identity)
    inputs = dict(req.inputs or {}) if req is not None else {}
    card = taskcard.confirm(home, portal, card, inputs)
    return card.as_dict()


@app.get("/v1/maef/tasks/{task_id}/evidence")
def v1_maef_task_evidence(request: Request, task_id: str) -> dict[str, Any]:
    """看这一轮的证据（读 MAEF 那边的报告；读多少说多少，读不到就如实说读不到）。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_READ)
    from .adapters.maef import taskcard

    card = taskcard.load_card(_maef_home(identity), task_id)
    if card is None:
        raise service.ServiceError(contract.ERROR_NOT_FOUND, f"没有这张确认卡：{task_id}")
    pointer = card.evidence_path or card.report_pointer
    report: dict[str, Any] = {}
    reason = ""
    if card.round_key:
        portal = _maef_portal(identity)
        result = portal.report(card.round_key)
        if result.outcome == "ok":
            detail = result.detail or {}
            report = dict(detail.get("report") or {})
            pointer = pointer or str(detail.get("evidence_path") or "")
        else:
            reason = result.reason or "读不到这一轮的报告"
    return {
        "pointer": pointer,
        "report_pointer": card.report_pointer,
        "report": report,
        "text": _report_text(report),
        "reason": reason,
        "readable": bool(report),
    }


def _report_text(report: dict[str, Any]) -> str:
    """把报告整理成给人看的一段话（读到什么写什么，不加工）。"""
    if not report:
        return ""
    lines = []
    for label, key in (
        ("结论", "conclusion"),
        ("摘要", "summary"),
        ("轮次", "run_id"),
        ("尝试", "attempt_used"),
        ("续跑次数", "resumes"),
    ):
        value = report.get(key)
        if value not in (None, "", [], {}):
            lines.append(f"{label}：{value}")
    extra = {
        k: v
        for k, v in report.items()
        if k not in ("conclusion", "summary", "run_id", "attempt_used", "resumes", "ok")
    }
    if extra:
        lines.append("明细：" + json.dumps(extra, ensure_ascii=False))
    return "\n".join(lines)


@app.post("/v1/maef/tasks/{task_id}/accept")
def v1_maef_task_accept(request: Request, task_id: str) -> dict[str, Any]:
    """主人验收：跑完了，主人点头才算完。"""
    identity = current_identity(request)
    require_scope(identity, contract.SCOPE_RUN)
    from .adapters.maef import taskcard
    from . import audit as audit_mod

    home = _maef_home(identity)
    card = taskcard.load_card(home, task_id)
    if card is None:
        raise service.ServiceError(contract.ERROR_NOT_FOUND, f"没有这张确认卡：{task_id}")
    card = taskcard.accept(home, card)
    if card.accepted:
        audit_mod.record(
            "maef.task.accepted",
            tenant_id=identity.tenant_id,
            thread_id=card.round_key,
            task_id=card.task_id,
        )
    return card.as_dict()


# --------------------------------------------------------------------------
# 健康检查（不认身份：不泄露任何租户信息）
# --------------------------------------------------------------------------
#
# 两个口径分开报，别混成一个 ok：
#   /health/live  —— 进程还在不在。不碰任何外部依赖，永远快、永远不误报。
#   /health/ready —— 能不能接活。数据目录写不进去、配置读不出来，就别往这儿发流量。
#
# 分开的理由：把两者混成一个"ok"时，依赖抖一下会被当成进程挂了，
# 于是所有流量被摘掉、进程被重启——重启又治不好依赖抖动，只把还在排队
# 等它恢复的请求也一起弄死。
#
# 都不回数据目录的绝对路径：健康检查是给部署与负载均衡看的，
# 不该顺着它摸到某个租户的数据在哪。


@app.get("/health")
def health() -> dict[str, Any]:
    """完整健康视图（存活 + 就绪 + 各项检查）。"""
    from .models import budget_summary

    view = service.health()
    data = view.model_dump()
    # ok 是老接口留下的字段，等价于"就绪"。
    data["ok"] = view.ready
    # 预算档案是全局配置，不含租户信息，可以带出去。
    data["budget"] = budget_summary()
    return data


@app.get("/health/live")
def health_live() -> JSONResponse:
    """存活探针：只回答"进程还在不在"，不碰外部依赖。"""
    view = service.health()
    return JSONResponse(
        status_code=200 if view.live else 503,
        content={
            "live": view.live,
            "contract_version": view.contract_version,
            "uptime_seconds": view.uptime_seconds,
        },
    )


@app.get("/health/ready")
def health_ready() -> JSONResponse:
    """就绪探针：回答"现在能不能接活"。"""
    view = service.health()
    return JSONResponse(
        status_code=200 if view.ready else 503,
        content=view.model_dump(),
    )


# --------------------------------------------------------------------------
# 生产化运维：限流 / 备份恢复
# --------------------------------------------------------------------------


@app.get("/v1/rate-limit")
def v1_rate_limit(request: Request) -> dict[str, Any]:
    """本租户的限流状态（窗口内花了多少、上限多少、还剩多少）。"""
    identity = current_identity(request)
    try:
        return service.rate_limit_status(identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/rate-limit/reset")
def v1_reset_rate_limit(request: Request) -> dict[str, Any]:
    """把限流账本清零（窗口重开）。"""
    identity = current_identity(request)
    try:
        return service.reset_rate_limit(identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/v1/backups")
def v1_list_backups(request: Request) -> dict[str, Any]:
    """本租户的备份清单（新的在前）。"""
    identity = current_identity(request)
    try:
        items = service.list_backups(identity)
        return {"items": [i.model_dump() for i in items]}
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/backups")
def v1_create_backup(request: Request, name: str = "") -> dict[str, Any]:
    """给本租户的数据目录打一个备份包（返回清单）。"""
    identity = current_identity(request)
    try:
        return service.create_backup(identity, name=name).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/backups/{backup_name}/restore")
def v1_restore_backup(backup_name: str, request: Request) -> dict[str, Any]:
    """把一份备份恢复回本租户的数据目录。

    目标目录非空时必须带 force=true——恢复是破坏性动作，
    静默覆盖等于把用户的数据悄悄换掉。
    """
    identity = current_identity(request)
    req = RestoreRequest(name=backup_name, force=False)
    try:
        return service.restore_backup(req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/v1/backups/{backup_name}/restore/force")
def v1_restore_backup_force(backup_name: str, request: Request) -> dict[str, Any]:
    """确认覆盖：把一份备份恢复回本租户的数据目录。"""
    identity = current_identity(request)
    req = RestoreRequest(name=backup_name, force=True)
    try:
        return service.restore_backup(req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


# --------------------------------------------------------------------------
# 旧接口（保留兼容，转调业务门面）
# --------------------------------------------------------------------------


@app.post("/runs", response_model=RunResponse)
def create_run(req: RunRequest, request: Request) -> RunResponse:
    identity = current_identity(request)
    try:
        return service.submit_run(req, identity)
    except service.ServiceError as exc:
        raise exc


@app.get("/runs/{thread_id}", response_model=RunResponse)
def get_run(thread_id: str, request: Request) -> RunResponse:
    identity = current_identity(request)
    try:
        return service.get_run(thread_id, identity)
    except service.ServiceError as exc:
        raise exc


@app.get("/usage")
def usage(request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.usage(identity, include_global=True).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/api/approvals")
def list_approvals(request: Request, thread_id: str | None = None) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        items = service.list_approvals(thread_id, identity)
    except service.ServiceError as exc:
        raise exc
    return {"items": [i.model_dump() for i in items]}


@app.post("/api/approvals/{approval_id}")
def decide_approval(
    approval_id: str, req: ApprovalDecisionRequest, request: Request
) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.decide_approval(approval_id, req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/runs/{thread_id}/resume")
def resume_run(thread_id: str, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.resume_run(thread_id, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/threads")
def list_threads(request: Request) -> dict[str, Any]:
    from .checkpoint.store import get_store

    identity = current_identity(request)
    store = get_store()
    return {
        "backend": store.backend,
        "db": str(store.db_path),
        "threads": [t.model_dump() for t in service.list_threads(identity)],
    }


@app.get("/threads/{thread_id}/replay")
def replay_thread(thread_id: str, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.replay_thread(thread_id, identity)
    except service.ServiceError as exc:
        raise exc


# --------------------------------------------------------------------------
# 控制台页面
# --------------------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
def console() -> HTMLResponse:
    """Agent 控制台：能看见对话、线程列表与回放时间线。

    不许缓存：页面里的脚本认事件格式，旧脚本会让主人看到
    "我发了消息，界面没反应"。宁可每次多取一次，也别给主人一个会骗人的页面。
    """
    from .webui import console_page

    return HTMLResponse(
        console_page(),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
    )


@app.get("/static/ap-client.js")
def console_client_js() -> HTMLResponse:
    """控制台用的薄客户端（请求封装与错误归一，路径按契约 /v1/*）。"""
    from .webui import client_js

    return HTMLResponse(
        client_js(),
        media_type="application/javascript",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
        },
    )


@app.get("/api/console/threads")
def console_threads(request: Request) -> dict[str, Any]:
    from .checkpoint.store import get_store

    identity = current_identity(request)
    store = get_store()
    return {
        "backend": store.backend,
        "db": str(store.db_path),
        "threads": [t.model_dump() for t in service.list_threads(identity)],
    }


@app.get("/api/console/state/{thread_id}")
def console_state(thread_id: str, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.thread_state(thread_id, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.get("/api/console/stream/{thread_id}")
def console_stream(thread_id: str, request: Request) -> StreamingResponse:
    """SSE：持续推送状态变化与 trace 事件。"""
    identity = current_identity(request)

    def _gen():
        try:
            for raw in service.stream_events(thread_id, identity):
                payload = json.dumps(raw.model_dump(), ensure_ascii=False, default=str)
                yield f"event: {raw.type}\ndata: {payload}\n\n"
        except service.ServiceError as exc:
            payload = json.dumps(contract.error_body(exc.code, str(exc)), ensure_ascii=False)
            yield f"event: error\ndata: {payload}\n\n"

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --------------------------------------------------------------------------
# 模型与凭证（旧路径，保留兼容）
# --------------------------------------------------------------------------


@app.get("/api/models")
def api_models(request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.model_catalog(identity)
    except service.ServiceError as exc:
        raise exc


@app.post("/api/credentials")
def api_set_credential(req: CredentialRequest, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.set_credential(req, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.delete("/api/credentials/{provider}")
def api_clear_credential(provider: str, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.clear_credential(provider, identity).model_dump()
    except service.ServiceError as exc:
        raise exc


@app.post("/api/models/custom")
def api_register_custom_model(req: ModelTestRequest, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.register_custom_model(req, identity)
    except service.ServiceError as exc:
        raise exc


@app.post("/api/models/test")
def api_test_model(req: ModelTestRequest, request: Request) -> dict[str, Any]:
    identity = current_identity(request)
    try:
        return service.test_model(req, identity)
    except service.ServiceError as exc:
        raise exc


@app.get("/v3/tasks/{task_id}/check-dispatch-scopes/{criterion_id}",response_model=CheckDispatchScopePreview,operation_id="getCheckDispatchScope")
def get_check_dispatch_scope_v3(task_id: str,criterion_id: str,request: Request):
    return task_service.get_check_dispatch_scope(task_id,criterion_id,current_identity(request))


from .tasks.change_impact import RevisionImpactView


@app.get("/v3/tasks/{task_id}/revision-impacts",response_model=tuple[RevisionImpactView,...],operation_id="listRevisionImpacts")
def list_revision_impacts_v3(task_id: str,request: Request):
    return task_service.list_revision_impacts(task_id,current_identity(request))


@app.get("/v3/tasks/{task_id}/revision-impacts/{impact_id}",response_model=RevisionImpactView,operation_id="getRevisionImpact")
def get_revision_impact_v3(task_id: str,impact_id: str,request: Request):
    return task_service.get_revision_impact(task_id,impact_id,current_identity(request))
