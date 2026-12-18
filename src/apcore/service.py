"""业务门面：HTTP 层与对外 SDK 共用的那一层。

为什么要有这一层：
以前 HTTP 接口自己直接调图、自己管运行记录、自己拼审批清单，
命令行又各写一套。现在要同时提供对外 SDK 与 Web 控制台，
如果每一处都自己拼，语义一定会漂移——"怎么等结果""挂起怎么办"
这种流程尤其容易各写各的。

所以把业务动作收进这一层：
- 提交任务、查状态、从断点继续；
- 审批清单、给结论；
- 线程列表、线程状态、对话内容；
- 用量与成本、模型目录、接入信息。

上层只做两件事：HTTP 把它暴露成接口，SDK 把它包成客户端。
两边说的是同一套话。

租户隔离在这一层生效：每个动作都在**调用方的租户作用域**里执行——
状态库、记忆四层、审批清单、凭证、用量账都落到该租户自己的目录，
别的租户看不见。
"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime
from typing import Any, Callable, Iterator

from . import contract
from .contract import (
    ApprovalDecisionRequest,
    ApprovalItemView,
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
    ErrorResponse,
    Event,
    HealthView,
    ModelRegisterRequest,
    ModelTestRequest,
    PreAuthRequest,
    ProviderTestRequest,
    PreAuthView,
    ProjectBindFolderRequest,
    ProjectCreateRequest,
    ProjectPickRequest,
    ProjectFolderBoundView,
    ProjectView,
    DirEntryView,
    RateLimitView,
    RestoreRequest,
    RestoreResultView,
    RunRequest,
    RunResponse,
    SecretFinding,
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
from . import runstate
from .settings import recursion_budget
from .tenancy import Identity, TenantError, require_scope, tenant_scope


class ServiceError(RuntimeError):
    """业务错误（带契约错误码，HTTP 层直接转状态码，SDK 直接转异常类型）。"""

    def __init__(self, code: str, message: str = ""):
        self.code = code
        super().__init__(message or code)

    def body(self) -> dict[str, Any]:
        return contract.error_body(self.code, str(self))


# --------------------------------------------------------------------------
# 运行记录（按租户分开）
# --------------------------------------------------------------------------

# (租户, run_id) → 运行状态
_RUNS: dict[tuple[str, str], dict[str, Any]] = {}
_LOCK = threading.Lock()


def _run_key(run_id: str) -> tuple[str, str]:
    from .tenancy import current_tenant_id

    return (current_tenant_id(), run_id)


def _set_run(run_id: str, **fields: Any) -> dict[str, Any]:
    key = _run_key(run_id)
    with _LOCK:
        rec = _RUNS.setdefault(key, {"status": contract.STATUS_RUNNING, "answer": None})
        rec.update(fields)
        return dict(rec)


def _get_run(run_id: str) -> dict[str, Any] | None:
    with _LOCK:
        rec = _RUNS.get(_run_key(run_id))
        return dict(rec) if rec else None


def is_running(run_id: str) -> bool:
    """这条会话**此刻**是不是正在跑（进程内视角）。

    与 `run_status` 的区别：那个函数在进程内没有记录时会退回去看状态快照，
    快照只能说明"上一轮结束时的处境"，说明不了"此刻是不是正在跑"。
    这里只回答后者，答不上来就说没有——不拿别的数凑。

    谁在等结果、要不要接着往下跑，问这个。
    """
    from .approvals import pending

    if pending(run_id):
        return True
    rec = _get_run(run_id)
    if rec:
        return str(rec.get("status", "")) in (
            contract.STATUS_RUNNING,
            contract.STATUS_STOPPING,
            contract.STATUS_WAITING_APPROVAL,
        )
    return False


def run_status(run_id: str) -> str:
    """这个 run 现在什么状态。

    口径只有一处（`runstate`）：图里的信号 → 对外的状态词。
    这里不自己判断，只负责「去哪问」。

    挂在等人审批上也算"没结束"：工具还没跑过，任务还在等。
    """
    from .approvals import pending

    if pending(run_id):
        return contract.STATUS_WAITING_APPROVAL
    rec = _get_run(run_id)
    if rec:
        return str(rec.get("status", contract.STATUS_RUNNING))
    # 没有活跃记录（老对话或命令行跑的）：看状态库里的快照
    from .webui import thread_view

    status, _ = _status_from_view(run_id, thread_view(run_id))
    return status


def _accepted_threads_on_disk(tenant_id: str) -> set[str]:
    """这个租户里，已经被主人验收过的那些轮次。

    验收记录写在审计流水里（跨进程还在）。一次读完一整批，
    不要每个对话都去翻一遍流水。
    """
    from . import audit as audit_mod

    try:
        items = audit_mod.read(tenant_id, limit=0, event="run.accepted")
    except Exception:  # noqa: BLE001  读不到就当没验收过（宁保守，不谎报）
        return set()
    return {
        str(item.get("thread_id") or "")
        for item in items
        if str(item.get("thread_id") or "")
    }


def _accepted_on_disk(run_id: str, tenant_id: str) -> bool:
    """这一轮是不是已经被主人验收过（验收记录在审计流水里，跨进程还在）。"""
    return str(run_id) in _accepted_threads_on_disk(tenant_id)


def _reject_managed_checkpoint(thread_id: str) -> None:
    if not thread_id:
        return
    from .tasks.store import TaskStore
    if thread_id in TaskStore().managed_checkpoint_keys():
        raise ServiceError(contract.ERROR_CONFLICT, "这是受控任务的内部执行记录，请从任务入口操作。")


def _view_is_conversation(view: dict[str, Any]) -> bool:
    """这条 thread 是不是对话（聊天）口径——决定对外用哪套说法。"""
    creds = (view or {}).get("run_credentials")
    if isinstance(creds, dict):
        return bool(creds.get("conversation"))
    return False


def _status_from_view(
    run_id: str,
    view: dict[str, Any],
    has_pending: bool = False,
    has_accepted: bool = False,
) -> tuple[str, str]:
    """从状态快照判定处境（进程重启后走的这条路）。

    验收这一件事要跨进程记住：内存里的运行记录会随进程消失，
    审计流水不会——所以这里补一次核对。

    `has_pending`：这条对话还挂着一份没批完的申请（工具在等主人拍板）。
    这种「挂起」在状态快照里看不出来（它既没做完也没报错），
    所以要单独告诉它——不然页面会以为它还在跑。

    `has_accepted`：主人已经点头验收过了（记录在审计流水里）。
    """
    if has_pending:
        return contract.STATUS_WAITING_APPROVAL, "这一步要你批一下才继续。"
    status, detail = runstate.classify_view(view)
    if status == contract.STATUS_AWAITING_ACCEPTANCE and has_accepted:
        return contract.STATUS_ACCEPTED, "已确认验收。"
    if status == contract.STATUS_AWAITING_ACCEPTANCE:
        from .tenancy import current_tenant_id

        if _accepted_on_disk(run_id, current_tenant_id()):
            return contract.STATUS_ACCEPTED, "已确认验收。"
    return status, detail


# --------------------------------------------------------------------------
# 提交任务
# --------------------------------------------------------------------------


def _task_text(req: RunRequest, conversation: bool = False) -> str:
    """这一轮给 Agent 看的任务描述。

    给了原话就走**两条通道**：原话逐字一块、补齐一块，标注清楚，
    Agent 随时能分辨"哪句是主人说的、哪句是我补的"。

    对话轮（工作台/客户侧聊天）不走这两条通道：对方说的是一句话，
    不是派下来的任务，原样送到模型面前就够了。
    """
    if conversation:
        return req.task
    if not str(req.request_text or "").strip():
        return req.task
    lines = ["【原话（逐字，不得改写）】", req.request_text]
    if req.gaps:
        lines += ["", "【补齐（事实性缺口，依据已标注）】"]
        for index, gap in enumerate(req.gaps, start=1):
            lines.append(f"{index}. 缺的是：{gap.missing}")
            lines.append(f"   补的是：{gap.filled}")
            lines.append(f"   依据：{gap.basis}")
    return "\n".join(lines)


def _human_message(req: RunRequest) -> HumanMessage:
    """这一轮的第一条消息：**主人原话** ＋ **附件清单**。

    口径（契约 v36 第 36.4 条）：

    - **气泡里摆主人的原话**：那句「对方随这条消息附上了这些文件……」是
      **写给模型看的**（模型要靠它知道去哪儿读附件），**不给人看**。
    - **附件清单记在消息自己身上**（随断点落盘）：界面据此把附件显示成
      小图／文件牌，点得开大图、点得开预览。
    - **清单仍然给模型**：目标（goal）里那句话原样保留。
    """
    from langchain_core.messages import HumanMessage

    task_text = _task_text(req, conversation=bool(req.conversation))
    human_text = task_text
    if req.conversation and str(req.request_text or "").strip():
        human_text = str(req.request_text)
    return HumanMessage(
        content=human_text,
        additional_kwargs={"attachments": list(req.attachments or [])},
    )


def _invoke(run_id: str, req: RunRequest, tenant_id: str, workspace: str = "") -> None:
    """后台跑一次任务（跑在调用方的租户作用域里）。

    workspace：这一次干活的项目目录（空 = 用默认根，仓库本身）。
    """
    from langchain_core.messages import AIMessage, HumanMessage

    from .approvals import pending
    from .graph import build_graph

    try:
        factory = None
        if req.dry:
            from .fake import fake_factory

            factory = fake_factory()
        graph = build_graph(
            thread_id=run_id,
            profile=req.profile or None,
            model_factory=factory,
            force_model=req.model,
            tools_enabled=req.tools,
            scenario=req.scenario or "",
            workspace=workspace,
            tool_set=req.tool_set or "",
            conversation=bool(req.conversation),
        )
        cfg = {
            "configurable": {"thread_id": run_id},
            "recursion_limit": recursion_budget(),
        }
        from . import runcfg

        task_text = _task_text(req, conversation=bool(req.conversation))
        # 主人自己那条气泡里摆**他的原话**：附件清单那句是给模型看的，
        # 不给人看（契约 v36 第 36.4 条）。清单仍然随目标（goal）给模型——
        # 模型照样知道这些文件在哪儿、按什么路径读。
        state = graph.invoke(
            {
                "messages": [_human_message(req)],
                "task": task_text,
                # 这一轮什么时候开始的（页面显示「已用时」用；续跑不覆盖它）。
                "started_at": datetime.now().isoformat(timespec="seconds"),
                # 运行凭据随状态落盘：续跑按原来的条件，不换场景
                "run_credentials": runcfg.build(
                    profile=req.profile or None,
                    model=req.model,
                    tools=req.tools,
                    scenario=req.scenario or "",
                    tool_set=req.tool_set or "",
                    recursion_limit=recursion_budget(),
                    conversation=bool(req.conversation),
                ),
            },
            config=cfg,
        )
        if state.get("__interrupt__"):
            items = pending(run_id)
            _set_run(
                run_id,
                status=contract.STATUS_WAITING_APPROVAL,
                detail="这一步要你批一下才继续。",
                answer=None,
                approvals=[
                    {
                        "id": r.id,
                        "thread_id": r.thread_id,
                        "items": [
                            {
                                "call_id": i.call_id,
                                "tool": i.tool,
                                "summary": i.summary,
                                "reason": i.reason,
                            }
                            for i in r.items
                        ],
                    }
                    for r in items
                ],
            )
            return
        messages = state.get("messages", [])
        text = [
            m.content
            for m in messages
            if isinstance(m, AIMessage) and not getattr(m, "tool_calls", None)
        ]
        # 状态由统一判定处给（图里的信号 → 对外的状态词）。
        # 这里**不许**无条件写「完成」——自检没过、被叫停、额度到线，
        # 都不是完成，各有各的说法。
        status, detail = runstate.classify(state)
        _set_run(
            run_id,
            status=status,
            detail=detail,
            answer=text[-1] if text else None,
            conversation=bool(req.conversation),
        )
    except Exception as exc:  # noqa: BLE001
        _set_run(run_id, status=contract.STATUS_FAILED, detail=str(exc), answer=str(exc))


def _check_gaps(req: RunRequest) -> None:
    """补齐的通用底线：**每条都要有依据**。

    这条是领域无关的纪律，所以放在核心：没有依据的"补"就是替主人做决定，
    不能混进去。某一领域还要更严（比如只许补事实性缺口），
    由那一层自己的契约把关（MAEF 那边是 `adapters/maef/materials.py`）。

    核心不认识任何领域，所以这里**不 import 适配层**。
    """
    for index, gap in enumerate(req.gaps, start=1):
        if not str(gap.basis or "").strip():
            raise ServiceError(
                contract.ERROR_INVALID,
                f"第 {index} 条补齐没有依据：没有依据的补齐就是替主人做决定，不许补",
            )


def _project_workspace(project) -> str:
    """这一轮的工作根目录：**项目目录优先**。

    口径（所有者 2026-12-13）：项目会话落成的文档应当落在项目目录里，
    **不落在 One Agent 产品仓库目录**。所以：

    | 项目 | 工作区 |
    | --- | --- |
    | 绑了目录的项目 | 项目目录本身 |
    | 没绑目录的项目 | 该项目自己的默认目录（`文档/One Agent/<项目名>`） |

    跟 `workbench.artifacts.workspace_for` 同一套口径——产物、续跑、文档
    落一处，不各写各的。

    **一个项目只有一个工作目录**（所有者 2026-12-17 晚间裁决）：登记了就是它，
    没登记就是用户目录下的默认位置；登记的目录不在盘上了，**在原位重建**
    （不另开一处），照常干活，不再把这一轮挡在门外。
    """
    return _workspace_of(project)[0]


def _workspace_of(project) -> tuple[str, str]:
    """这个项目的工作目录 + 这一轮要告知用户的话（**一次算清，别算两遍**）。

    告知与目录准备必须**同一次**算出来：目录刚被重建好时，事后再看就是
    "一切正常"，主人就不知道刚才那个目录被删过又被建回来了。
    """
    if project is None:
        return "", ""
    from .workbench.artifacts import workspace_state

    state = workspace_state(project, create=True)
    if state is None:
        return "", ""
    return str(state.path), state.note


def _workspace_note(project) -> str:
    """工作目录的告知文案（没有要告知的事就是空串）。"""
    return _workspace_of(project)[1]


def _resolve_workspace(
    run_id: str, req: RunRequest, identity: Identity
) -> tuple[str, str, str]:
    """这一轮的工作根目录（项目目录）。

    返回 `(目录, 项目编号, 要告知用户的话)`；目录为空表示这一轮没有项目（用默认根）。

    口径：
    - 给了项目编号 → 必须真实存在；并把这条对话绑到这个项目上。
    - 没给 → 沿用这条对话已经绑过的项目（续跑时目录不变，也不能悄悄换）。
    - 一条对话不许换项目：换项目请另起一条对话。
    """
    from . import projects as projects_mod

    tenant_id = identity.tenant_id
    project_id = str(req.project_id or "").strip()
    if project_id:
        project = projects_mod.get_project(project_id, tenant_id=tenant_id)
        if project is None:
            raise ServiceError(
                contract.ERROR_NOT_FOUND, f"没有这个项目：{project_id}"
            )
        from .workbench.ownership import require_visible
        require_visible(project.owner, identity, "这个项目不属于你")
        # 没绑目录**不挡路**（所有者 2026-12-17 裁决二）：工作目录落默认位置，
        # 照常干活，同时给用户一句告知（见 `RunResponse.workspace_note`）。
        try:
            projects_mod.bind_thread(run_id, project_id, tenant_id=tenant_id)
        except projects_mod.ProjectError as exc:
            raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
        workspace, note = _workspace_of(project)
        return workspace, project.id, note

    bound = projects_mod.project_of_thread(run_id, tenant_id=tenant_id)
    if not bound:
        return "", "", ""
    project = projects_mod.get_project(bound, tenant_id=tenant_id)
    if project is None:
        return "", "", ""
    from .workbench.ownership import require_visible
    require_visible(project.owner, identity, "这个项目不属于你")
    # 同上：没绑目录不挡路（所有者 2026-12-17 裁决二）。
    workspace, note = _workspace_of(project)
    return workspace, project.id, note


def submit_run(req: RunRequest, identity: Identity) -> RunResponse:
    """提交一个任务，立即返回句柄（不阻塞等结果）。"""
    require_scope(identity, contract.SCOPE_RUN)
    _reject_managed_checkpoint(req.thread_id or "")

    # 限流闸门（第一道）：提交前就拒，调用方立刻拿到 429，
    # 不用等任务跑起来才发现超了额度。演练（dry）不花钱，不拦。
    if not req.dry:
        from . import ratelimit as rl

        verdict = rl.gate(tenant_id=identity.tenant_id)
        if not verdict.get("allowed"):
            raise ServiceError(contract.ERROR_RATE_LIMITED, str(verdict.get("reason") or "已超限"))

    run_id = req.thread_id or f"api-{uuid.uuid4().hex[:10]}"

    # 同一件事不许同时跑两份：主人重复点「发送」时，第二次要如实说
    # 「它还在跑」，而不是悄悄开第二个执行。
    # 补充要求也一样——要么等它跑完，要么先叫停再改（主人自己选）。
    existing = _get_run(run_id)
    if existing and str(existing.get("status") or "") in (
        contract.STATUS_RUNNING,
        contract.STATUS_STOPPING,
    ):
        raise ServiceError(
            contract.ERROR_CONFLICT,
            f"这项工作正在运行中（{run_id}）。请等它跑完，"
            "或先点「停止」再调整要求——系统不会同时跑两份。",
        )

    # 任务级预算硬闸门（提交这道）：这一轮任务自己的预算已经用尽就别再起了。
    # 新任务自然是零花费；续跑已有任务（给了 thread_id）时才会真的被拦。
    if not req.dry:
        from . import budget as budget_mod

        verdict = budget_mod.check(run_id, tenant_id=identity.tenant_id)
        if not verdict.get("allowed"):
            raise ServiceError(
                contract.ERROR_BUDGET_EXHAUSTED,
                str(verdict.get("reason") or "本轮任务的预算已用尽"),
            )

    # 两条通道（阶段 6）：原话与补齐分开传。补齐缺依据 → 提交前就拒。
    _check_gaps(req)
    materials = None
    if str(req.request_text or "").strip():
        materials = {
            "request_text": req.request_text,
            "request_source": req.request_source,
            "gaps": [
                {
                    "kind": g.kind,
                    "missing": g.missing,
                    "filled": g.filled,
                    "basis": g.basis,
                }
                for g in req.gaps
            ],
            "gap_count": len(req.gaps),
            "verbatim": True,
        }

    # 项目：这条对话在哪个项目目录里干活。
    # 给了项目编号就绑定（一条对话只属于一个项目，绑过就不换）；
    # 没给就沿用这条对话已经绑过的项目（续跑时目录不变）。
    workspace, project_id, workspace_note = _resolve_workspace(run_id, req, identity)

    _set_run(
        run_id,
        status=contract.STATUS_RUNNING,
        answer=None,
        materials=materials,
        project_id=project_id,
        workspace_note=workspace_note,
        # 这一轮是聊天还是任务：决定对外用哪套说法（"已回复"还是"结果待核实"）。
        conversation=bool(req.conversation),
    )

    # 后台线程不会自动继承上下文（租户作用域在里面），所以显式复制一份
    import contextvars

    from . import cancel as cancel_mod

    # 新一轮开始：清掉上一轮的叫停信号（免得上一轮的「停」卡住这一轮）。
    # 放在起线程**之前**清：这样主人点了发送之后马上点停止，不会被这一行抹掉。
    cancel_mod.clear_stop(run_id)

    ctx = contextvars.copy_context()
    tenant_id = identity.tenant_id

    def _target() -> None:
        try:
            with tenant_scope(tenant_id):
                # `workspace` 现在就是目录本身（`_resolve_workspace` 已拆成三个返回值：
                # 目录、项目编号、告知文案）——按位置再取一次会越界，线程当场死掉、
                # 这一轮永远停在「进行中」，调用方就一直等下去。
                ctx.run(_invoke, run_id, req, tenant_id, workspace)
        except BaseException as exc:  # noqa: BLE001
            # 后台线程自己死在 `_invoke` 之外（例如起线程前的参数就出错了），
            # 这一轮就会永远停在「进行中」——界面转圈、SDK 等到超时。
            # 线程里出的任何错都是这一轮的结果：原样记下来，落到终态。
            # 记的时候要回到同一个租户作用域里——运行记录是按租户分格的，
            # 写错格子的话，调用方那边照样看不到这次失败。
            with tenant_scope(tenant_id):
                _set_run(
                    run_id,
                    status=contract.STATUS_FAILED,
                    detail=str(exc),
                    answer=str(exc),
                )

    threading.Thread(target=_target, daemon=True).start()
    return RunResponse(
        run_id=run_id,
        thread_id=run_id,
        status=contract.STATUS_RUNNING,
        workspace_note=workspace_note,
    )


def get_run(run_id: str, identity: Identity) -> RunResponse:
    """查一次运行的当前状态。"""
    require_scope(identity, contract.SCOPE_READ)
    rec = _get_run(run_id)
    if rec is None:
        # 状态库里没有 → 这个 run 不属于本租户（或不存在）
        from .webui import thread_view

        view = thread_view(run_id)
        if not view.get("exists"):
            raise ServiceError(contract.ERROR_NOT_FOUND, f"run 不存在：{run_id}")
        status, detail = _status_from_view(run_id, view)
        rec = {
            "status": status,
            "answer": None,
            "detail": detail,
            "conversation": _view_is_conversation(view),
        }
    return _run_response(run_id, rec)


def _run_response(run_id: str, rec: dict[str, Any]) -> RunResponse:
    """把运行记录拼成对外的响应（状态 + 人话标签 + 一句话说明）。"""
    status = str(rec.get("status") or contract.STATUS_RUNNING)
    detail = str(rec.get("detail") or "")
    answer = rec.get("answer")
    conversation = bool(rec.get("conversation"))
    return RunResponse(
        run_id=run_id,
        thread_id=run_id,
        status=status,
        status_label=contract.status_label(status, conversation=conversation),
        detail=detail,
        answer=answer,
        error=answer if status == contract.STATUS_FAILED else None,
        workspace_note=str(rec.get("workspace_note") or ""),
    )


def stop_run(run_id: str, identity: Identity) -> RunResponse:
    """叫停一次运行。

    口径：
    - 立刻报「正在停止」，**不再派发后续动作、不再调模型**；
    - 已经发出的外部动作（写文件、发请求、下命令）**不追回**——
      它们继续生效，需要时另行对账（这一句会写进对外的说明里）；
    - 重复点不报错（第二次只是回报当前状态）。
    """
    require_scope(identity, contract.SCOPE_RUN)
    rec = _get_run(run_id)
    if rec is None:
        # 没有内存记录（服务重启过）：按状态库里的快照判定它现在是什么处境。
        # 查得到就照实回报，查不到才说"不存在"。
        from .webui import thread_view

        view = thread_view(run_id)
        if not view.get("exists"):
            raise ServiceError(contract.ERROR_NOT_FOUND, f"run 不存在：{run_id}")
        current, _ = _status_from_view(run_id, view)
        rec = {"status": current}
    from . import cancel as cancel_mod

    cancel_mod.request_stop(run_id)
    current = str(rec.get("status") or contract.STATUS_RUNNING)
    if current in (contract.STATUS_RUNNING, contract.STATUS_STOPPING):
        _set_run(
            run_id,
            status=contract.STATUS_STOPPING,
            detail="已收到停止指令，正在收尾；已经发出的外部动作仍会生效，需要时另行核对。",
        )
    elif current in (contract.STATUS_WAITING_APPROVAL, contract.STATUS_AWAITING_USER):
        # 这会儿没有东西在跑（它挂着等你），停就是停，不用等收尾。
        _set_run(
            run_id,
            status=contract.STATUS_STOPPED,
            detail="已按你的要求停止；刚才挂起的那一步没有执行。",
        )
    elif current not in (contract.STATUS_STOPPED,):
        # 已经停过或做完了：不假装还能停，如实回报当前处境。
        _set_run(
            run_id,
            status=current,
            detail=f"这一轮已经结束（{contract.status_label(current)}），停止指令没有产生新的动作。",
        )
    return _run_response(run_id, _get_run(run_id) or rec)


def accept_run(run_id: str, identity: Identity) -> RunResponse:
    """确认验收：主人看过结果、认可了，才算「已验收」。

    没到「完成待验收」这一步的不许验收——不能让主人给一个还在跑的活儿签字。

    内存里的运行记录会随进程消失，所以没有记录时按**磁盘上的真实状态**判定：
    不然服务重启后，页面明明写着「完成待验收」，点「确认验收」却报"run 不存在"。
    """
    require_scope(identity, contract.SCOPE_RUN)
    _reject_managed_checkpoint(run_id)
    rec = _get_run(run_id)
    current = str(rec.get("status") or contract.STATUS_RUNNING) if rec else ""
    if not rec:
        # 没有内存记录：按状态库里的快照判定它现在是什么处境。
        from .webui import thread_view

        view = thread_view(run_id)
        if not view.get("exists"):
            raise ServiceError(contract.ERROR_NOT_FOUND, f"run 不存在：{run_id}")
        current, _ = _status_from_view(run_id, view)
    if current == contract.STATUS_ACCEPTED:
        return _run_response(run_id, rec or {"status": contract.STATUS_ACCEPTED})
    if current != contract.STATUS_AWAITING_ACCEPTANCE:
        raise ServiceError(
            contract.ERROR_CONFLICT,
            f"当前状态是「{contract.status_label(current)}」，还不能验收。",
        )
    _set_run(run_id, status=contract.STATUS_ACCEPTED, detail="已确认验收。")
    from . import audit as audit_mod

    audit_mod.record(
        "run.accepted",
        tenant_id=identity.tenant_id,
        thread_id=run_id,
    )
    return _run_response(run_id, _get_run(run_id) or rec)


def resume_run(run_id: str, identity: Identity) -> RunResponse:
    """审批结论给出后，从断点继续跑。"""
    require_scope(identity, contract.SCOPE_RUN)
    _reject_managed_checkpoint(run_id)
    from .approvals import PendingApprovalError
    from .graph import resume_task
    from .runcfg import ResumeCredentialsConflict, ResumeCredentialsMissing

    # 继续跑 = 主人改主意了：清掉上一轮的叫停信号。
    from . import cancel as cancel_mod

    cancel_mod.clear_stop(run_id)

    # 续跑沿用这条对话绑定的项目目录：不换目录，也不能悄悄掉回默认根。
    workspace = ""
    from . import projects as projects_mod

    bound = projects_mod.project_of_thread(run_id, tenant_id=identity.tenant_id)
    if bound:
        project = projects_mod.get_project(bound, tenant_id=identity.tenant_id)
        if project is not None:
            workspace = _project_workspace(project)

    try:
        state = resume_task(run_id, workspace=workspace)
    except PendingApprovalError as exc:
        raise ServiceError(contract.ERROR_NEEDS_APPROVAL, str(exc)) from exc
    except ResumeCredentialsMissing as exc:
        # 没有运行凭据就续不了：不能悄悄按当前默认条件接着跑
        raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc
    except ResumeCredentialsConflict as exc:
        raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
    from langchain_core.messages import AIMessage

    messages = state.get("messages", [])
    text = [
        m.content
        for m in messages
        if isinstance(m, AIMessage) and not getattr(m, "tool_calls", None)
    ]
    if state.get("__interrupt__"):
        status = contract.STATUS_WAITING_APPROVAL
        detail = "这一步要你批一下才继续。"
    else:
        status, detail = runstate.classify(state)
    _set_run(run_id, status=status, detail=detail, answer=text[-1] if text else None)
    return _run_response(run_id, _get_run(run_id) or {"status": status, "answer": text[-1] if text else None, "detail": detail})


# --------------------------------------------------------------------------
# 人工审批
# --------------------------------------------------------------------------


def _file_change(item, thread_id: str, identity: Identity) -> contract.FileChangeView | None:
    """这一项要改的文件与差异（契约 v41 第四十一节）。

    **给不出就空手回来**：不是写文件动作、项目外的路径、读不到旧内容——
    那种情况界面照旧只显示原来那句说明，不硬凑一个差异出来。

    **只给同机身份**：本地目录的内容只经同机服务给（与项目文件预览同一条纪律）——
    远端来的身份看不到差异正文。
    """
    if not identity.local:
        return None
    try:
        from .workbench import approval_diff

        change = approval_diff.preview_for_thread(item.tool, item.args, thread_id, identity)
    except Exception:  # noqa: BLE001 差异算不出来不该拖垮整张卡片
        return None
    if change is None:
        return None
    return contract.FileChangeView(**change.as_dict())


def list_approvals(thread_id: str | None, identity: Identity) -> list[ApprovalView]:
    """本租户的待批清单。

    每条待批都带**可点的选项**（契约 v25）：后台按动作类别派生，
    并把主人常用的那一项排在最前。
    """
    require_scope(identity, contract.SCOPE_READ)
    from .approvals import pending
    from .workbench import approval_habits, approval_options

    out: list[ApprovalView] = []
    standing = approval_habits.standing_categories()
    for r in pending(thread_id):
        tools = [i.tool for i in r.items]
        category = approval_options.category_of_items(tools)
        preferred = approval_habits.preferred(category)
        out.append(
            ApprovalView(
                id=r.id,
                thread_id=r.thread_id,
                created_at=r.created_at,
                decided_at=r.decided_at,
                consumed=r.consumed,
                category=category,
                category_label=approval_options.category_label(category),
                standing=sorted(standing),
                standing_labels=[
                    approval_options.category_label(item) for item in sorted(standing)
                ],
                options=[
                    contract.ApprovalOptionView(
                        key=str(o.get("key", "")),
                        label=str(o.get("label", "")),
                        hint=str(o.get("hint", "")),
                        decision=str(o.get("decision", "approve")),
                        remember=bool(o.get("remember", False)),
                        recommended=bool(o.get("recommended", False)),
                    )
                    for o in approval_options.card_options(category, preferred)
                ],
                items=[
                    ApprovalItemView(
                        call_id=i.call_id,
                        tool=i.tool,
                        summary=i.summary,
                        reason=i.reason,
                        grant=i.grant,
                        decision=i.decision,
                        file_change=_file_change(i, r.thread_id, identity),
                    )
                    for i in r.items
                ],
            )
        )
    return out


def approval_habits_summary(identity: Identity) -> dict[str, str]:
    """各类动作记住的选择（界面设置页看一眼）。

    记的是**这一类免审**（契约 v32 第 32.1 条）：清掉之后回到"每次都问"。
    """
    require_scope(identity, contract.SCOPE_READ)
    from .workbench import approval_habits

    return approval_habits.summary()


def clear_approval_habits(identity: Identity) -> dict[str, str]:
    """清掉记住的习惯（回到每次都问）。"""
    require_scope(identity, contract.SCOPE_APPROVE)
    from .workbench import approval_habits

    approval_habits.clear()
    return {}


def decide_approval(
    approval_id: str, req: ApprovalDecisionRequest, identity: Identity
) -> ApprovalView:
    """给一条请求下结论。

    主人点的是哪个选项，就按那个选项办：选项翻译成结论，
    并且**记下这一类动作的习惯**——以后同类待批把这一项排在最前
    （仍然每次都问；契约 v25）。
    """
    require_scope(identity, contract.SCOPE_APPROVE)
    from .approvals import decide, find
    from .workbench import approval_habits, approval_options

    record = find(approval_id)
    if record is None:
        raise ServiceError(contract.ERROR_NOT_FOUND, "申请不存在")
    decision = req.decision
    category = approval_options.category_of_items([i.tool for i in record.items])
    if req.option_key:
        preferred = approval_habits.preferred(category)
        option = approval_options.option_for(category, req.option_key, preferred)
        if option is None:
            raise ServiceError(contract.ERROR_INVALID, "这个选项不适用于这一类动作")
        decision = str(option.get("decision", "approve"))
        approval_habits.record(category, str(option.get("key", "")))
    updated = decide(approval_id, decision, only=req.call_ids)
    if updated is None:
        raise ServiceError(contract.ERROR_NOT_FOUND, "申请不存在")
    tools = [i.tool for i in updated.items]
    category = approval_options.category_of_items(tools)
    preferred = approval_habits.preferred(category)
    standing = approval_habits.standing_categories()
    return ApprovalView(
        id=updated.id,
        thread_id=updated.thread_id,
        created_at=updated.created_at,
        decided_at=updated.decided_at,
        consumed=updated.consumed,
        category=category,
        category_label=approval_options.category_label(category),
        standing=sorted(standing),
        standing_labels=[
            approval_options.category_label(item) for item in sorted(standing)
        ],
        options=[
            contract.ApprovalOptionView(
                key=str(o.get("key", "")),
                label=str(o.get("label", "")),
                hint=str(o.get("hint", "")),
                decision=str(o.get("decision", "approve")),
                remember=bool(o.get("remember", False)),
                recommended=bool(o.get("recommended", False)),
            )
            for o in approval_options.card_options(category, preferred)
        ],
        items=[
            ApprovalItemView(
                call_id=i.call_id,
                tool=i.tool,
                summary=i.summary,
                reason=i.reason,
                grant=i.grant,
                decision=i.decision,
                file_change=_file_change(i, updated.thread_id, identity),
            )
            for i in updated.items
        ],
    )


# --------------------------------------------------------------------------
# 线程与对话
# --------------------------------------------------------------------------


def list_threads(identity: Identity) -> list[ThreadSummary]:
    """本租户的线程列表。

    每一项都带它现在的处境（状态词 + 人话标签 + 一句话说明）——
    页面要在列表上直接显示「进行中」「等待你处理」，还要统计「待我处理」几件，
    这些不能靠页面自己猜。
    """
    require_scope(identity, contract.SCOPE_READ)
    from .approvals import pending
    from .checkpoint.store import get_store
    from .webui import thread_view

    # 还挂着的申请（等主人拍板）先算好：一份文件读一次，别每个对话读一遍。
    pending_threads = {r.thread_id for r in pending()}
    # 验收过的也先算好（审计流水读一遍就够）。
    accepted_threads = _accepted_threads_on_disk(identity.tenant_id)

    store = get_store()
    from .tasks.store import TaskStore
    managed = TaskStore().managed_checkpoint_keys()
    items: list[ThreadSummary] = []
    for t in store.list_threads():
        if t["thread_id"] in managed:
            continue
        summary = ThreadSummary(
            thread_id=t["thread_id"],
            checkpoints=int(t.get("checkpoints", 0)),
            last_ts=str(t.get("last_ts", "")),
            last_checkpoint_id=str(t.get("last_checkpoint_id", "")),
        )
        # 状态查不到就别硬填（宁缺勿假）。
        try:
            view = thread_view(t["thread_id"], store=store)
            status, detail = _status_from_view(
                t["thread_id"],
                view,
                has_pending=t["thread_id"] in pending_threads,
                has_accepted=t["thread_id"] in accepted_threads,
            )
            summary.status = status
            summary.status_label = contract.status_label(
                status, conversation=_view_is_conversation(view)
            )
            summary.detail = detail
            summary.task = str(view.get("task", "") or "")
        except Exception:  # noqa: BLE001 状态查不到不影响列表本身
            pass
        items.append(summary)
    return items


def thread_state(thread_id: str, identity: Identity) -> ThreadState:
    """一个线程的当前状态快照。"""
    require_scope(identity, contract.SCOPE_READ)
    from .webui import thread_view

    view = thread_view(thread_id)
    if not view.get("exists"):
        raise ServiceError(contract.ERROR_NOT_FOUND, f"线程不存在：{thread_id}")
    status = str(view.get("status", "") or "")
    detail = str(view.get("detail", "") or "")
    # 验收过了就是「已验收」——哪怕这次是重启后才看的（记录在审计流水里）。
    if status == contract.STATUS_AWAITING_ACCEPTANCE and _accepted_on_disk(
        thread_id, identity.tenant_id
    ):
        status, detail = contract.STATUS_ACCEPTED, "已确认验收。"
    return ThreadState(
        thread_id=thread_id,
        exists=True,
        task=str(view.get("task", "")),
        step=int(view.get("step", 0)),
        tool_rounds=int(view.get("tool_rounds", 0)),
        turn_rounds=int(view.get("turn_rounds", 0)),
        turn_total_rounds=int(view.get("turn_total_rounds", 0)),
        auto_continues=int(view.get("auto_continues", 0)),
        segments=int(view.get("segments", 0)),
        # 上限字段：0 表示不设限（契约 v38 第三十八节）。
        tool_cap=int(view.get("tool_cap") or 0),
        turn_round_cap=int(view.get("turn_round_cap") or 0),
        needs_human=bool(view.get("needs_human", False)),
        done=bool(view.get("done", False)),
        status=status,
        status_label=contract.status_label(
            status, conversation=_view_is_conversation(view)
        ),
        detail=detail,
        checkpoint_id=str(view.get("checkpoint_id", "")),
        updated_at=str(view.get("updated_at", "")),
        started_at=str(view.get("started_at", "") or ""),
        verify_note=str(view.get("verify_note", "") or ""),
        awaiting_note=str(view.get("awaiting_note", "") or ""),
        stop_note=str(view.get("stop_note", "") or ""),
        payload_report=dict(view.get("payload_report", {}) or {}),
        node_usage=dict(view.get("node_usage", {}) or {}),
        messages=view.get("messages", []) or [],
    )


def thread_messages(thread_id: str, identity: Identity) -> list[dict[str, Any]]:
    """一个线程的对话内容。"""
    state = thread_state(thread_id, identity)
    return [m.model_dump() for m in state.messages]


def thread_context(thread_id: str, identity: Identity):
    """一个线程的上下文占用（这一轮装了多少、离压缩线还有多远）。

    量不到就返回"量不到"——界面据此不显示水位线，不拿别的数凑。
    """
    require_scope(identity, contract.SCOPE_READ)
    from .webui import thread_usage_view
    from .workbench.context_view import context_usage

    view = thread_usage_view(thread_id)
    if not view.get("exists"):
        return context_usage(None, None)
    creds = view.get("run_credentials") or {}
    return context_usage(view.get("payload_report") or {}, str(creds.get("profile", "") or ""))


def thread_compact_status(thread_id: str, identity: Identity) -> dict[str, Any]:
    """这条会话的压缩状态（契约 v44 第四十四节）。

    没压过就是"没压过"——**不编一个状态出来**。
    """
    require_scope(identity, contract.SCOPE_READ)
    from .compaction import current_status

    return current_status(thread_id)


def _conversation_busy(thread_id: str) -> bool:
    """这条会话现在是不是**还在忙**（契约 v44 第四十四节：忙的时候不压）。

    判据只有一处（与 `runstate.classify_view` 同一条纪律）：
    「还在跑」＝既没做完、也没停下、也没在等谁。
    """
    from .approvals import pending

    if pending(thread_id):
        return True
    rec = _get_run(thread_id)
    if rec:
        return str(rec.get("status", "")) in (
            contract.STATUS_RUNNING,
            contract.STATUS_STOPPING,
            contract.STATUS_WAITING_APPROVAL,
        )
    # 没有活跃记录（服务重启过）：看状态快照。
    from .webui import thread_view

    view = thread_view(thread_id)
    if not view.get("exists"):
        return False
    if view.get("done") or view.get("stop_reason") or view.get("awaiting_user"):
        return False
    # 什么都没有的空会话不算「在忙」——它只是没内容可压。
    return bool(view.get("messages"))


def compact_conversation(thread_id: str, identity: Identity) -> dict[str, Any]:
    """主人手动压一次这条会话的上下文（契约 v44 第四十四节）。

    口径：

    - **压一次**：不等水位线，用的是同一套压缩器；
    - **压不动就如实说**（太短／没收益／压了会丢东西）；
    - **忙的时候不压**：这一轮还在跑，或正挂着你批的那一步；
    - **压过之后原文仍在**：会话里的消息一条不少，只是下一轮送给模型的上下文换了。
    """
    require_scope(identity, contract.SCOPE_RUN)
    from .compaction import compact_thread, current_status

    if _conversation_busy(thread_id):
        return {
            "conversation_id": thread_id,
            "ok": False,
            "reason": "busy",
            "detail": (
                "它现在还在跑（或正等你批那一步），等它跑完再压——"
                "压到一半的上下文不该被换掉。"
            ),
            "status": current_status(thread_id),
        }
    outcome = compact_thread(thread_id)
    return {
        "conversation_id": thread_id,
        "ok": bool(outcome.ok),
        "reason": outcome.reason,
        "detail": outcome.detail,
        "level": outcome.level,
        "before_tokens": outcome.before_tokens,
        "after_tokens": outcome.after_tokens,
        "gain": outcome.gain,
        "at": outcome.at,
        "status": current_status(thread_id),
    }


def replay_thread(thread_id: str, identity: Identity) -> dict[str, Any]:
    """回放时间线。"""
    require_scope(identity, contract.SCOPE_READ)
    from .checkpoint.replay import replay_timeline

    return replay_timeline(thread_id)


def diagnostics_bundle(thread_id: str, identity: Identity) -> str:
    """导出一轮对话的排障材料（人话，可直接贴给别人看）。

    为什么要这个：出问题时最费劲的不是修，是"把现场原样搬出来"。
    这里把这一轮的**对话原文、每一步回放、工具调用轨迹、审计流水**合成一份文本，
    主人自测完把这段贴回来，我就能照着定位，不用反复问"当时发生了什么"。

    只导出**本租户**自己的东西；密钥类字段一律走脱敏（见 `audit.redact`）。
    """
    require_scope(identity, contract.SCOPE_READ)
    from . import audit as audit_mod
    from . import projects as projects_mod
    from .checkpoint.replay import format_timeline, replay_timeline

    lines: list[str] = []
    lines.append(f"# 对话 {thread_id} 的排障材料")
    lines.append(f"# 导出于 {__import__('datetime').datetime.now().isoformat(timespec='seconds')}")

    # ① 这一轮在哪个项目里干活
    pid = projects_mod.project_of_thread(thread_id, tenant_id=identity.tenant_id)
    project = projects_mod.get_project(pid, tenant_id=identity.tenant_id) if pid else None
    lines.append("")
    lines.append("## 这一轮的项目")
    lines.append(
        f"- 项目：{project.name}（{project.id}）" if project else "- 项目：（无，用默认目录）"
    )
    if project:
        lines.append(f"- 工作目录：{project.root}")

    # ② 对话原文
    lines.append("")
    lines.append("## 对话原文")
    try:
        state = thread_state(thread_id, identity)
        for msg in state.messages:
            who = msg.type or "?"
            content = str(msg.content or "")
            if msg.tool_calls:
                calls = ", ".join(
                    str((tc or {}).get("name", "")) for tc in msg.tool_calls
                )
                content = f"[要调用的工具：{calls}]\n{content}"
            lines.append(f"### {who}")
            lines.append(content)
    except ServiceError:
        lines.append("（读不到这一轮的状态）")

    # ③ 回放时间线 + 工具轨迹
    lines.append("")
    lines.append("## 回放时间线")
    try:
        report = replay_timeline(thread_id)
        lines.append(format_timeline(report))
        events = report.get("trace_events", [])
        if events:
            lines.append("")
            lines.append("## 工具与模型轨迹")
            for ev in events:
                lines.append(
                    f"- {ev.get('ts')}  {ev.get('event')}  "
                    + json.dumps(
                        {k: v for k, v in ev.items() if k not in ("ts", "event")},
                        ensure_ascii=False,
                        default=str,
                    )
                )
    except Exception as exc:  # noqa: BLE001
        lines.append(f"（回放取不到：{exc}）")

    # ④ 审计流水（本租户最近的）
    lines.append("")
    lines.append("## 审计流水（最近的 50 条）")
    for item in audit_mod.read(identity.tenant_id, limit=50):
        lines.append(
            f"- {item.get('ts')}  {item.get('event')}  "
            + json.dumps(
                audit_mod.redact(
                    {k: v for k, v in item.items() if k not in ("ts", "event")}
                ),
                ensure_ascii=False,
                default=str,
            )
        )

    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# 用量与成本
# --------------------------------------------------------------------------


def usage(identity: Identity, *, include_global: bool = False) -> UsageView:
    """本租户的用量与成本。

    include_global=True 时附带进程总量（只有带管理权限的调用方才给）。
    """
    require_scope(identity, contract.SCOPE_READ)
    from .models import METER

    snap = METER.snapshot(identity.tenant_id)
    view = UsageView(
        tenant=identity.tenant_id,
        calls=int(snap.get("calls", 0)),
        input_tokens=int(snap.get("input_tokens", 0)),
        output_tokens=int(snap.get("output_tokens", 0)),
        cached_tokens=int(snap.get("cached_tokens", 0)),
        cache_write_tokens=int(snap.get("cache_write_tokens", 0)),
        cache_hit_rate=float(snap.get("cache_hit_rate", 0.0)),
        cost_cny=float(snap.get("cost_cny", 0.0)),
        by_node=dict(snap.get("by_node", {}) or {}),
    )
    if include_global and identity.can(contract.SCOPE_MANAGE_CREDENTIALS):
        view.global_totals = METER.snapshot()
    # 任务级预算闸门现状：这一轮任务自己花到哪了、离闸门还有多远
    from . import budget as budget_mod

    view.task_budget = budget_mod.tenant_summary(identity.tenant_id)
    return view


# --------------------------------------------------------------------------
# 用户约束台账
# --------------------------------------------------------------------------


def list_constraints(identity: Identity, *, include_all: bool = False) -> list[ConstraintView]:
    """看当前租户的约束台账。

    只读跟读对话同一档权限；台账不是敏感数据，外部系统需要能查。
    """
    require_scope(identity, contract.SCOPE_READ)
    from .memory import layers

    items = layers.all_constraints() if include_all else layers.active_constraints()
    return [_constraint_view(item) for item in items]


def revoke_constraint(entry_id: str, identity: Identity) -> ConstraintView:
    """撤销一条约束（追加一条"已撤销"记录，不删历史）。

    撤销是"改动"，跟给审批结论同一档权限。
    """
    require_scope(identity, contract.SCOPE_APPROVE)
    from .memory import layers

    try:
        new_id = layers.revoke_constraint(entry_id)
    except ValueError as exc:
        # 不存在（含别的租户的）按"不存在"处理，不泄露存在性
        raise ServiceError(contract.ERROR_NOT_FOUND, str(exc)) from exc

    items = {item.id: item for item in layers.all_constraints()}
    target = items.get(new_id)
    if target is None:  # 写失败了（只记 trace 不阻断）：把原条目退回去
        raise ServiceError(contract.ERROR_UPSTREAM, "撤销记录没写成功")
    _audit(
        "constraint.revoked",
        identity,
        entry_id=entry_id,
        record_id=new_id,
        result="ok",
    )
    return _constraint_view(target)


# --------------------------------------------------------------------------
# 预授权台账
# --------------------------------------------------------------------------
#
# 口径：**身份 ≠ 授权**。
# 登记一份授权跟"看"一份授权不是一回事——
# 看是读（跟读对话同档），登记与撤销是"给权限/收权限"（跟给审批结论同档）。
# 没有新增权限档。


def list_preauths(
    identity: Identity, *, include_all: bool = False
) -> list[PreAuthView]:
    """看当前租户的预授权台账。

    默认只给**还有效**的（没被撤、没过期）；`include_all=True` 才把失效的也列出来
    ——失效的也要能查：事后对账要看得见"当时有过、现在没了"。
    """
    require_scope(identity, contract.SCOPE_READ)
    from . import preauth as preauth_mod

    items = preauth_mod.list_preauths(
        include_revoked=include_all, tenant_id=identity.tenant_id
    )
    return [_preauth_view(item) for item in items]


def register_preauth(req: PreAuthRequest, identity: Identity) -> PreAuthView:
    """登记一条预授权。

    **四项缺一不可**（范围/期限/预算/来源），缺一项就拒——
    少记一项，事后就少一样能对账的东西。
    """
    require_scope(identity, contract.SCOPE_APPROVE)
    from . import preauth as preauth_mod

    try:
        item = preauth_mod.register(
            scope=list(req.scope),
            expires_at=req.expires_at,
            source=req.source,
            max_calls=req.max_calls,
            max_cost_cny=req.max_cost_cny,
            granted_by=req.granted_by or identity.principal,
            note=req.note,
            tenant_id=identity.tenant_id,
        )
    except preauth_mod.PreAuthError as exc:
        raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc

    _audit(
        "preauth.registered",
        identity,
        preauth_id=item.id,
        scope="|".join(item.scope),
        expires_at=item.expires_at,
        max_calls=item.max_calls,
        max_cost_cny=item.max_cost_cny,
        source=item.source,
        result="ok",
    )
    return _preauth_view(item)


def revoke_preauth(
    preauth_id: str, identity: Identity, *, reason: str = ""
) -> PreAuthView:
    """撤销一条预授权。撤销立刻生效。"""
    require_scope(identity, contract.SCOPE_APPROVE)
    from . import preauth as preauth_mod

    try:
        item = preauth_mod.revoke(
            preauth_id, reason=reason, tenant_id=identity.tenant_id
        )
    except preauth_mod.PreAuthError as exc:
        raise ServiceError(contract.ERROR_NOT_FOUND, str(exc)) from exc

    _audit(
        "preauth.revoked",
        identity,
        preauth_id=item.id,
        reason=reason,
        result="ok",
    )
    return _preauth_view(item)


def extend_preauth(
    preauth_id: str, expires_at: str, identity: Identity, *, reason: str = ""
) -> PreAuthView:
    """给一条预授权**延期**（只往后；用量与额度不清零）。

    这是授权到期的正经去处：走这里有留痕（谁、何时、为什么），
    不必手改台账文件。
    """
    require_scope(identity, contract.SCOPE_APPROVE)
    from . import preauth as preauth_mod

    try:
        item = preauth_mod.extend(
            preauth_id, expires_at, reason=reason,
            granted_by=identity.principal, tenant_id=identity.tenant_id,
        )
    except preauth_mod.PreAuthError as exc:
        raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc

    _audit(
        "preauth.extended",
        identity,
        preauth_id=item.id,
        expires_at=item.expires_at,
        reason=reason,
        result="ok",
    )
    return _preauth_view(item)


def check_preauth(
    action: str,
    identity: Identity,
    *,
    preauth_id: str = "",
    cost_cny: float = 0.0,
) -> dict[str, Any]:
    """问一句：这个动作在不在授权范围内？

    动作名由各领域自己定义（MAEF 那边形如 `maef.submit`），核心不认识这些名字——
    核心只管"范围匹配 + 期限 + 预算"，不管那个动作是什么意思。

    只报告，不放行：真正的放行发生在动作发生的那一刻（适配层调用前）。
    """
    require_scope(identity, contract.SCOPE_READ)
    from . import preauth as preauth_mod

    decision = preauth_mod.check(
        action,
        preauth_id=preauth_id,
        cost_cny=cost_cny,
        tenant_id=identity.tenant_id,
    )
    return decision.as_dict()


def _preauth_view(item: Any) -> PreAuthView:
    return PreAuthView(**item.as_dict())


# --------------------------------------------------------------------------
# 项目台账
# --------------------------------------------------------------------------
#
# 口径：**项目 = 一段本地目录 + 一个名字**。
# 看项目清单是读（同看对话一档）；登记与注销是"改台账"（同管租户一档）。
# 工具的读写根跟着项目走——项目目录就是这一轮能碰到的边界。


def list_projects(identity: Identity) -> list[ProjectView]:
    """看当前租户登记了哪些项目。"""
    require_scope(identity, contract.SCOPE_READ)
    from . import projects as projects_mod

    items = projects_mod.list_projects(tenant_id=identity.tenant_id)
    return [_project_view(item) for item in items]


def create_project(req: ProjectCreateRequest, identity: Identity) -> ProjectView:
    """登记一个项目（名字 + 一段本地目录）。

    目录必须真实存在且确实是目录：写错路径当场拒，不替主人建目录，
    也不悄悄把路径改成别的样子。
    """
    require_scope(identity, contract.SCOPE_APPROVE)
    from . import projects as projects_mod

    try:
        item = projects_mod.create_project(
            name=req.name,
            root=req.root,
            note=req.note,
            tenant_id=identity.tenant_id,
        )
    except projects_mod.ProjectError as exc:
        raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc

    _audit(
        "project.created",
        identity,
        project_id=item.id,
        name=item.name,
        root=item.root,
        result="ok",
    )
    return _project_view(item)


def delete_project(project_id: str, identity: Identity) -> bool:
    """注销一个项目（只删台账记录，不动磁盘上的目录）。"""
    require_scope(identity, contract.SCOPE_APPROVE)
    from . import projects as projects_mod

    ok = projects_mod.delete_project(project_id, tenant_id=identity.tenant_id)
    if not ok:
        raise ServiceError(contract.ERROR_NOT_FOUND, f"没有这个项目：{project_id}")
    _audit("project.deleted", identity, project_id=project_id, result="ok")
    return True


def list_project_dirs(path: str, identity: Identity) -> list[DirEntryView]:
    """列一个目录下的子目录（给"选本地目录"用）。"""
    require_scope(identity, contract.SCOPE_READ)
    from . import projects as projects_mod

    try:
        items = projects_mod.list_dir(path)
    except projects_mod.ProjectError as exc:
        raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc
    return [DirEntryView(**item) for item in items]


def pick_project_dir(initial: str, identity: Identity) -> dict[str, Any]:
    """弹系统的文件夹选择框，让主人点选项目目录（不用手打路径）。

    打不开对话框时如实报错（这台机器没有桌面/缺依赖），
    不返回一个假的默认目录——假路径比报错更坑。
    """
    require_scope(identity, contract.SCOPE_APPROVE)
    from . import picker

    try:
        chosen = picker.pick_directory(initial)
    except picker.PickError as exc:
        raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001  对话框起不来也算"打不开"
        raise ServiceError(
            contract.ERROR_INVALID, f"系统的目录选择框起不来：{exc}"
        ) from exc
    return {"path": chosen, "cancelled": not chosen}


def project_of_thread_view(thread_id: str, identity: Identity) -> ProjectView | None:
    """这条对话属于哪个项目（没有就返回空）。"""
    require_scope(identity, contract.SCOPE_READ)
    from . import projects as projects_mod

    pid = projects_mod.project_of_thread(thread_id, tenant_id=identity.tenant_id)
    if not pid:
        return None
    item = projects_mod.get_project(pid, tenant_id=identity.tenant_id)
    return _project_view(item) if item else None


def _project_view(item: Any) -> ProjectView:
    return ProjectView(**item.as_dict())


def bind_project_folder(
    project_id: str, req: ProjectBindFolderRequest, identity: Identity
) -> ProjectFolderBoundView:
    """给项目换/绑一个本机目录，用户想换位置时用（一个项目只有一个目录）。

    口径：

    1. 目录必须真实存在——不存在就明确说清，不替他建空目录；
    2. 默认把原工作目录里的东西**搬**进新目录（**搬，不是复制**：
       源目录搬空后删掉，磁盘上永远只有一份产物）；目标已有的同名文件不覆盖，
       跳过并如实告诉用户；
    3. 换完目录，工作目录（产物落点）随项目一起换过去。
    """
    require_scope(identity, contract.SCOPE_APPROVE)
    from . import projects as projects_mod

    try:
        item, moved, skipped = projects_mod.bind_project_folder(
            project_id, req.path, tenant_id=identity.tenant_id, migrate=bool(req.migrate)
        )
    except projects_mod.ProjectError as exc:
        raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc

    note = f"这个项目现在用这个目录：{item.root}。"
    if moved:
        note += f"原目录里的 {len(moved)} 项已经搬过去了（搬走了，原位置不留副本）。"
    if skipped:
        note += f"有 {len(skipped)} 项同名的东西那边已经有了，没覆盖：{'、'.join(skipped[:5])}。"
    _audit(
        "project.folder_bound",
        identity,
        project_id=item.id,
        root=item.root,
        migrated=len(moved),
        skipped=len(skipped),
        result="ok",
    )
    return ProjectFolderBoundView(
        project=_project_view(item), migrated=tuple(moved), skipped=tuple(skipped), note=note
    )


def _constraint_view(item: Any) -> ConstraintView:
    return ConstraintView(
        id=item.id,
        text=item.text,
        source=item.source,
        fingerprint=item.fingerprint,
        status=item.status,
        active=item.active,
        created=item.created,
        replaces=item.replaces,
    )


# --------------------------------------------------------------------------
# 租户治理
# --------------------------------------------------------------------------


def _tenant_view(tenant: Any) -> TenantView:
    """按**合并后的生效口径**给出一个租户的视图。

    租户定义有两处来源（静态定义 + 治理叠加配置），
    对外只应该给一份合并后的结果，否则会出现
    "列表里是一个权限范围，停用后返回的又是另一个"这种自相矛盾。
    """
    return TenantView(
        id=tenant.id,
        name=tenant.name,
        scopes=list(tenant.scopes),
        tokens=[
            {"env": spec.env, "principal": spec.principal, "scopes": list(spec.scopes)}
            for spec in tenant.tokens
        ],
        budget_profile=tenant.budget_profile,
        disabled=tenant.disabled,
        home=str(tenant.home),
    )


def list_tenants(identity: Identity) -> list[TenantView]:
    """看全部租户（名字、权限范围、令牌登记情况、是否停用）。

    令牌只显示环境变量名，不显示值。
    """
    require_scope(identity, contract.SCOPE_MANAGE_TENANTS)
    from .tenancy import list_tenants as _list

    return [_tenant_view(tenant) for tenant in _list()]


def create_tenant(req: TenantCreateRequest, identity: Identity) -> TenantView:
    """新建一个租户（令牌只登记环境变量名）。"""
    require_scope(identity, contract.SCOPE_MANAGE_TENANTS)
    from . import tenant_admin

    for scope in req.scopes or []:
        if scope not in contract.SCOPES:
            raise ServiceError(contract.ERROR_INVALID, f"没有这个权限范围：{scope}")
    try:
        tenant_admin.create_tenant(
            req.tenant_id,
            name=req.name,
            home=req.home,
            scopes=req.scopes,
            tokens=req.tokens,
            budget_profile=req.budget_profile,
        )
    except ValueError as exc:
        raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
    _audit(
        "tenant.created",
        identity,
        tenant=req.tenant_id,
        scopes=list(req.scopes or []),
        budget_profile=req.budget_profile,
        result="ok",
    )
    from .tenancy import get_tenant

    return _tenant_view(get_tenant(req.tenant_id))


def update_tenant(
    tenant_id: str, req: TenantUpdateRequest, identity: Identity
) -> TenantView:
    """改一个租户的定义。"""
    require_scope(identity, contract.SCOPE_MANAGE_TENANTS)
    from . import tenant_admin

    fields: dict[str, Any] = {}
    if req.name is not None:
        fields["name"] = req.name
    if req.scopes is not None:
        for scope in req.scopes:
            if scope not in contract.SCOPES:
                raise ServiceError(contract.ERROR_INVALID, f"没有这个权限范围：{scope}")
        fields["scopes"] = list(req.scopes)
    if req.budget_profile is not None:
        fields["budget_profile"] = req.budget_profile
    try:
        tenant_admin.update_tenant(tenant_id, **fields)
    except tenant_admin.TenantNotFound as exc:
        raise ServiceError(contract.ERROR_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc
    from .tenancy import get_tenant

    return _tenant_view(get_tenant(tenant_id))


def set_tenant_disabled(
    tenant_id: str, disabled: bool, identity: Identity
) -> TenantView:
    """停用/启用一个租户。

    停用 = 该租户的所有令牌**立刻失效**；历史数据全部保留，可再启用。
    """
    require_scope(identity, contract.SCOPE_MANAGE_TENANTS)
    from . import tenant_admin
    from .tenancy import get_tenant

    try:
        tenant_admin.set_disabled(tenant_id, disabled)
    except tenant_admin.TenantNotFound as exc:
        # 租户不存在：按"不存在"处理，不凭空造一个出来
        raise ServiceError(contract.ERROR_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc
    _audit(
        "tenant.disabled" if disabled else "tenant.enabled",
        identity,
        tenant=tenant_id,
        result="ok",
    )
    return _tenant_view(get_tenant(tenant_id))


# --------------------------------------------------------------------------
# 宪法（只有人能改）
# --------------------------------------------------------------------------


def constitution_text(identity: Identity) -> ConstitutionView:
    """看当前宪法全文（只读，跟读对话同一档权限）。"""
    require_scope(identity, contract.SCOPE_READ)
    from .memory import layers

    text = layers.constitution()
    return ConstitutionView(text=text, clauses=text.count("\n- C"))


def list_constitution_proposals(identity: Identity) -> list[ConstitutionProposalView]:
    """看宪法条款提议（待确认的、已生效的都在里头）。"""
    require_scope(identity, contract.SCOPE_READ)
    from . import constitution as constitution_mod

    return [
        ConstitutionProposalView(**p.as_dict())
        for p in constitution_mod.proposals()
    ]


def propose_constitution(
    req: ConstitutionProposalRequest, identity: Identity
) -> ConstitutionProposalView:
    """提议一条宪法条款（只记提议，不写宪法）。"""
    require_scope(identity, contract.SCOPE_MANAGE_CONSTITUTION)
    from . import constitution as constitution_mod

    try:
        pid = constitution_mod.propose(
            req.text,
            source=req.source,
            by=identity.principal,
            title=req.title,
        )
    except ValueError as exc:
        raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc

    items = {p.id: p for p in constitution_mod.proposals()}
    target = items.get(pid)
    if target is None:
        raise ServiceError(contract.ERROR_UPSTREAM, "提议没写成功")
    return ConstitutionProposalView(**target.as_dict())


def apply_constitution_proposal(
    proposal_id: str, identity: Identity
) -> ConstitutionProposalView:
    """确认一条提议，写进宪法（改动前先留旧版快照）。

    这是人能做的最高层动作：宪法每轮无条件注入模型视野，写错了影响每一轮。
    """
    require_scope(identity, contract.SCOPE_MANAGE_CONSTITUTION)
    from . import constitution as constitution_mod

    try:
        constitution_mod.apply(proposal_id, by=identity.principal)
    except ValueError as exc:
        raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc

    items = {p.id: p for p in constitution_mod.proposals()}
    target = items.get(proposal_id)
    if target is None:
        raise ServiceError(contract.ERROR_NOT_FOUND, "提议不存在")
    _audit(
        "constitution.applied",
        identity,
        proposal_id=proposal_id,
        clause=target.applied_clause,
        snapshot=target.snapshot,
        result="ok",
    )
    return ConstitutionProposalView(**target.as_dict())


# --------------------------------------------------------------------------
# 访问令牌
# --------------------------------------------------------------------------


def issue_token(req: TokenIssueRequest, identity: Identity) -> TokenIssued:
    """签发一把访问令牌（明文只在这里返回一次）。

    令牌只能给**自己所在的租户**签——令牌就是租户边界本身，
    不给"代别的租户签发"这个口子。
    """
    require_scope(identity, contract.SCOPE_MANAGE_TOKENS)
    from .tenancy import get_tenant
    from .tokens import issue as _issue, view as _view

    tenant = get_tenant(identity.tenant_id)
    scopes = [str(s) for s in (req.scopes or [])]
    for scope in scopes:
        if scope not in contract.SCOPES:
            raise ServiceError(contract.ERROR_INVALID, f"没有这个权限范围：{scope}")

    ttl = req.ttl_days
    if ttl is None:
        ttl = 0
    elif ttl < 0:
        raise ServiceError(contract.ERROR_INVALID, "有效期不能是负数")

    record, plaintext = _issue(
        identity.tenant_id,
        principal=req.principal or identity.principal or "svc",
        scopes=scopes or list(tenant.scopes),
        label=req.label,
        ttl_days=ttl,
        expires_at=req.expires_at,
        issued_by=identity.principal,
    )
    return TokenIssued(token=TokenView(**_view(record)), secret=plaintext)


def list_tokens(identity: Identity) -> list[TokenView]:
    """看本租户名下的令牌台账（只有元信息与掩码，没有明文）。"""
    require_scope(identity, contract.SCOPE_MANAGE_TOKENS)
    from .tokens import list_tokens as _list, view as _view

    return [TokenView(**_view(rec)) for rec in _list(identity.tenant_id)]


def revoke_token(token_id: str, identity: Identity) -> TokenView:
    """吊销一把令牌（吊销后下一次用它调用就失败）。"""
    require_scope(identity, contract.SCOPE_MANAGE_TOKENS)
    from .tokens import revoke as _revoke, view as _view

    record = _revoke(identity.tenant_id, token_id, revoked_by=identity.principal)
    if not record:
        # 别的租户令牌按"不存在"处理，不泄露存在性
        raise ServiceError(contract.ERROR_NOT_FOUND, "令牌不存在")
    return TokenView(**_view(record))


# --------------------------------------------------------------------------
# 审计与脱敏体检
# --------------------------------------------------------------------------


def _audit(event: str, identity: Identity, **fields: Any) -> None:
    """写一条审计流水（写失败不阻断业务）。

    审计是"事后能查"的东西，不是业务的前置条件——写不进去只该少一条记录，
    不该让业务动作失败（与"写记忆失败不阻断"同一口径）。
    """
    from . import audit as audit_mod

    actor = identity.principal or "unknown"
    try:
        audit_mod.record(
            event,
            tenant_id=identity.tenant_id,
            actor=actor,
            **fields,
        )
    except Exception:  # noqa: BLE001 审计失败不能拖垮业务
        return


def list_audit(
    identity: Identity, *, limit: int = 200, event: str = "", since: str = ""
) -> list[AuditEntry]:
    """看本租户的审计流水（最近的在前）。"""
    require_scope(identity, contract.SCOPE_READ)
    from . import audit as audit_mod

    return [
        AuditEntry(
            ts=str(item.get("ts", "")),
            event=str(item.get("event", "")),
            actor=str(item.get("actor", "")),
            result=str(item.get("result", "")),
            detail={
                k: v
                for k, v in item.items()
                if k not in ("ts", "event", "actor", "result")
            },
        )
        for item in audit_mod.read(identity.tenant_id, limit=limit, event=event, since=since)
    ]


def export_audit(identity: Identity, *, fmt: str = "jsonl") -> str:
    """导出本租户的审计流水（`jsonl` / `csv`）。"""
    require_scope(identity, contract.SCOPE_READ)
    from . import audit as audit_mod

    if fmt not in ("jsonl", "csv"):
        raise ServiceError(contract.ERROR_INVALID, f"不支持的导出格式：{fmt}")
    return audit_mod.export(identity.tenant_id, fmt=fmt)


def audit_summary(identity: Identity) -> AuditSummary:
    """本租户的审计概览。"""
    require_scope(identity, contract.SCOPE_READ)
    from . import audit as audit_mod

    data = audit_mod.summary(identity.tenant_id)
    return AuditSummary(**data)


def scan_secrets(identity: Identity) -> SecretScanReport:
    """脱敏体检：本租户的日志与 trace 里有没有明文密钥漏进去。

    只报告位置与类型（掩码），不删改——自动删可能把唯一的证据删了。
    """
    require_scope(identity, contract.SCOPE_READ)
    from . import audit as audit_mod

    data = audit_mod.scan(identity.tenant_id)
    return SecretScanReport(
        scanned_files=int(data.get("scanned_files", 0)),
        findings=[SecretFinding(**f) for f in data.get("findings", [])],
        clean=bool(data.get("clean", True)),
    )


# --------------------------------------------------------------------------
# 评测：样本库现状、跑评测、收录真实对话
# --------------------------------------------------------------------------


def _eval_sample_view(case: Any) -> Any:
    """把一条样本变成对外视图（含"够不够格"的判定）。"""
    from .eval.intake import assess_case

    verdict = assess_case(case)
    return contract.EvalSampleView(
        case_id=case.case_id,
        title=case.title,
        source=case.source,
        status=getattr(case, "status", "") or "",
        qualified=verdict.ok,
        reason="；".join(verdict.reasons),
        messages=len(getattr(case, "messages", []) or []),
        facts=len(getattr(case, "facts", []) or []),
    )


def eval_samples(identity: Identity) -> contract.EvalSamplesView:
    """样本库现状：本租户看得到多少样本、分别来自哪里、哪些没计入统计。

    合成样本是代码生成的，不在样本库里，但它们同样是评测集的一部分——
    所以这里一并列出，好让"面板上看到的样本数"和"报告里跑的样本数"对得上。

    人工入库的样本是项目资产，所有租户都看得到；
    自动收录的样本按租户分目录，别的租户看不到。
    """
    require_scope(identity, contract.SCOPE_READ)
    from .eval import cases as case_mod

    with tenant_scope(identity.tenant_id):
        cases = case_mod.synthetic_cases() + case_mod.load_all_cases()
        items = [_eval_sample_view(c) for c in cases]

    by_source: dict[str, int] = {}
    for item in items:
        by_source[item.source] = by_source.get(item.source, 0) + 1
    return contract.EvalSamplesView(
        total=len(items),
        by_source=by_source,
        items=items,
    )


def eval_report(identity: Identity, *, profile: str = "") -> contract.EvalReportView:
    """跑一遍评测，返回报告（红线存活率、可见率、逐样本判定）。

    只读动作：评测在临时目录里跑，不碰真实的归档与账本。
    但它确实要花点时间（约几秒），所以给外部系统的用法是"拉报告"，
    不是"高频轮询"。
    """
    require_scope(identity, contract.SCOPE_READ)
    from .eval import runner

    with tenant_scope(identity.tenant_id):
        report = runner.run_eval(profile=profile)

    return _eval_report_view(report)


def _eval_report_view(report: Any) -> contract.EvalReportView:
    """把一份评测报告转成对外视图。"""
    by_source: dict[str, int] = {}
    for r in report.results:
        by_source[r.case.source] = by_source.get(r.case.source, 0) + 1

    return contract.EvalReportView(
        profile=report.profile,
        passed=report.passed,
        total_cases=report.total_cases,
        failed_cases=report.failed_cases,
        visible_ratio=report.visible_ratio,
        survived_ratio=report.survived_ratio,
        archive_ok=report.archive_ok,
        by_source=by_source,
        cases=[
            contract.EvalCaseResultView(
                case_id=r.case.case_id,
                title=r.case.title,
                source=r.case.source,
                level=r.level,
                passed=r.passed,
                before_tokens=r.before_tokens,
                after_tokens=r.after_tokens,
                ratio=r.ratio,
                visible_ratio=r.visible_ratio,
                survived_ratio=r.survived_ratio,
                violations=list(r.violations),
            )
            for r in report.results
        ],
        excluded=[
            contract.EvalExcludedView(
                case_id=e.case_id,
                title=e.title,
                source=e.source,
                reason=e.reason,
            )
            for e in report.excluded
        ],
        promote_items=[
            {"case": cid, "kind": f.kind, "text": f.text} for cid, f in report.promote_items
        ],
    )


def eval_cycle_status(identity: Identity) -> contract.EvalCycleStatusView:
    """评测周期现状：该跑一轮评测了吗，为什么。

    只看不跑——看的人不需要任何写权限，所以这里**不碰**样本库：
    状态库里还没收的够格对话只报个数（`pending`），不替他收。
    """
    require_scope(identity, contract.SCOPE_READ)
    from .eval import cycle as cycle_mod

    with tenant_scope(identity.tenant_id):
        policy = cycle_mod.CyclePolicy.from_config()
        state = cycle_mod.load_state()
        total, real_total, pending = cycle_mod.survey()
        decision = cycle_mod.decide(
            policy, state, samples=(total, real_total), pending=pending
        )

    return contract.EvalCycleStatusView(
        due=decision.due,
        reasons=list(decision.reasons),
        new_samples=decision.new_samples,
        days_since_last=decision.days_since_last,
        sample_count=decision.sample_count,
        real_count=decision.real_count,
        pending=decision.pending,
        trigger_new_samples=policy.trigger_new_samples,
        interval_days=policy.interval_days,
        last_run_at=state.last_run_at,
    )


def eval_cycle_run(
    identity: Identity, req: contract.EvalCycleRunRequest | None = None
) -> contract.EvalCycleRunView:
    """跑一轮评测（到点才跑，除非明确要求强制跑）。

    跑的是同一套压缩保真度评测，与命令行是同一条链路；
    与基线对照时，红线退化算失败，可见性只报告。

    **跑之前先自动收录**：状态库里新攒的够格对话先收进样本库，
    这一轮评测才量得到它们。这是"随使用自迭代"的最后一环——
    主人只管干活，收样本、算该不该跑、跑，一件事不落。
    """
    require_scope(identity, contract.SCOPE_MANAGE_OPS)
    from .checkpoint.store import get_store
    from .eval import baseline as base_mod
    from .eval import cases as case_mod
    from .eval import cycle as cycle_mod
    from .eval import runner

    force = bool(getattr(req, "force", False))
    baseline_file = str(getattr(req, "baseline", "") or "")

    with tenant_scope(identity.tenant_id):
        policy = cycle_mod.CyclePolicy.from_config()
        state = cycle_mod.load_state()

        # 先收录：只收还没收过的够格对话（运行产物，不进版本管理）
        harvest = case_mod.harvest_new_cases(store=get_store())
        if harvest.written:
            _audit(
                "eval.collected",
                identity,
                collected=len(harvest.written),
                skipped=len(harvest.skipped),
                duplicated=len(harvest.duplicated),
                trigger="eval_cycle_run",
                result="ok",
            )

        total, real_total, pending = cycle_mod.survey()
        decision = cycle_mod.decide(
            policy, state, samples=(total, real_total), pending=pending
        )

        if not decision.due and not force:
            return contract.EvalCycleRunView(
                ran=False,
                skipped=True,
                reasons=list(decision.reasons),
                last_run_at=state.last_run_at,
            )

        report = runner.run_eval()

        regressions: list[str] = []
        notes: list[str] = []
        if baseline_file:
            base = base_mod.load_baseline(Path(baseline_file))
            regressions, notes = base_mod.compare(base_mod.pinned_dict(report), base)

        # 记进度时用同一把尺子：够格的真实对话总数
        total_after, real_after, _pending_after = cycle_mod.survey()
        new_state = cycle_mod.mark_run(
            state, passed=report.passed, samples=(total_after, real_after)
        )
        cycle_mod.save_state(new_state)

    _audit(
        "eval.cycle.ran",
        identity,
        total_cases=report.total_cases,
        passed=report.passed,
        regressions=len(regressions),
        result="ok",
    )
    return contract.EvalCycleRunView(
        ran=True,
        skipped=False,
        passed=report.passed and not regressions,
        report=_eval_report_view(report),
        regressions=regressions,
        notes=notes,
        reasons=list(decision.reasons),
        last_run_at=new_state.last_run_at,
    )


def eval_collect(
    identity: Identity, req: contract.EvalCollectRequest | None = None
) -> contract.EvalCollectView:
    """把本租户状态库里的真实对话收进评测集。

    只有"够格"的对话才收（冒烟测试那种只会稀释评测集）；
    收进的是自动收录目录，是运行产物，不进版本管理。
    """
    require_scope(identity, contract.SCOPE_MANAGE_OPS)
    from .checkpoint.store import get_store
    from .eval import cases as case_mod

    thread_ids = list((req.thread_ids if req else []) or [])
    with tenant_scope(identity.tenant_id):
        store = get_store()
        if not thread_ids:
            thread_ids = [row["thread_id"] for row in store.list_threads()]
        if not thread_ids:
            raise ServiceError(
                contract.ERROR_NOT_FOUND, "状态库里还没有任何对话，先在本平台真干点活再来。"
            )
        report = case_mod.export_real_cases(thread_ids, store=store)

    _audit(
        "eval.collected",
        identity,
        collected=len(report.written),
        skipped=len(report.skipped),
        duplicated=len(report.duplicated),
        result="ok",
    )
    return contract.EvalCollectView(
        collected=[p.stem for p in report.written],
        skipped=[
            {"thread_id": tid, "reasons": list(reasons)} for tid, reasons in report.skipped
        ],
        duplicated=list(report.duplicated),
        total=report.total,
    )


# --------------------------------------------------------------------------
# 模型与接入信息
# --------------------------------------------------------------------------


def model_catalog(identity: Identity) -> dict[str, Any]:
    """模型目录（服务来源 + 可选模型）。"""
    require_scope(identity, contract.SCOPE_READ)
    from .catalog import catalog

    return catalog()


def set_credential(req: CredentialRequest, identity: Identity) -> CredentialState:
    """登记接入信息（API Key / base_url）。

    默认只存内存：进程重启即失效，不落盘、不进日志、不进状态库。
    勾了 persist 才写进 .env。
    """
    require_scope(identity, contract.SCOPE_MANAGE_CREDENTIALS)
    from .credentials import persist_to_env, set_credential as _set

    try:
        _set(req.provider, api_key=req.api_key, base_url=req.base_url)
    except ValueError as exc:
        raise ServiceError(contract.ERROR_INVALID, str(exc)) from exc

    persisted = ""
    if req.persist:
        if not req.api_key:
            raise ServiceError(contract.ERROR_INVALID, "勾了记住，但没有填 API Key")
        persisted = persist_to_env(req.provider, api_key=req.api_key, base_url=req.base_url)

    from .credentials import credential_state

    state = credential_state(req.provider)
    state["persisted_to"] = persisted
    # 只记"改了凭证"，不记 Key 本身（审计层也会再脱敏一次，双保险）
    _audit(
        "credential.set",
        identity,
        provider=req.provider,
        persisted=bool(persisted),
        result="ok",
    )
    return CredentialState(**state)


def clear_credential(provider: str, identity: Identity) -> CredentialState:
    """忘掉网页上填的接入信息（只清内存态）。"""
    require_scope(identity, contract.SCOPE_MANAGE_CREDENTIALS)
    from .credentials import clear_credential as _clear, credential_state

    _clear(provider)
    _audit("credential.cleared", identity, provider=provider, result="ok")
    return CredentialState(**credential_state(provider))


def test_model(req: ModelTestRequest, identity: Identity) -> dict[str, Any]:
    """连通性测试：验证"地址 + 密钥 + 模型名"三件事是否真的通。

    不经过主图、不写记忆、不烧预算；不保存任何东西。
    """
    require_scope(identity, contract.SCOPE_READ)
    from .credentials import effective_credential
    from .models import test_connection
    from .settings import providers_config

    provider_cfg = providers_config().get(req.provider, {})
    cred = effective_credential(req.provider)
    base_url = (req.base_url or cred.base_url or provider_cfg.get("default_base_url") or "").strip()
    api_key = (req.api_key if req.api_key is not None else cred.api_key) or ""

    if not base_url:
        return {"ok": False, "latency_ms": 0, "reply": "", "error": "缺少服务地址（base_url）"}
    if provider_cfg.get("needs_key", True) and not api_key:
        return {"ok": False, "latency_ms": 0, "reply": "", "error": "缺少 API Key"}

    result = test_connection(model=req.model, base_url=base_url, api_key=api_key)
    result["base_url"] = base_url
    result["model"] = req.model
    return result


def test_provider(req: ProviderTestRequest, identity: Identity) -> dict[str, Any]:
    """服务来源级连通性测试：只验"地址 + 密钥"通不通，不涉及具体模型。

    与 `test_model` 的分工：这一条回答"这个服务接上了吗"，
    那一条回答"这个模型能用吗"。设置页上它们是两个独立的配置位。
    """
    require_scope(identity, contract.SCOPE_MANAGE_CREDENTIALS)
    from .credentials import effective_credential
    from .models import list_provider_models
    from .settings import providers_config

    provider_cfg = providers_config().get(req.provider, {})
    cred = effective_credential(req.provider)
    base_url = (req.base_url or cred.base_url or provider_cfg.get("default_base_url") or "").strip()
    api_key = (req.api_key if req.api_key is not None else cred.api_key) or ""

    if not base_url:
        return {"ok": False, "latency_ms": 0, "base_url": "", "models": [],
                "error": "缺少服务地址（base_url）"}
    if provider_cfg.get("needs_key", True) and not api_key:
        return {"ok": False, "latency_ms": 0, "base_url": base_url, "models": [],
                "error": "缺少 API Key"}

    result = list_provider_models(base_url=base_url, api_key=api_key)
    result["base_url"] = base_url
    return result


def register_model(req: ModelRegisterRequest, identity: Identity) -> dict[str, Any]:
    """在**已配置的服务来源**下登记一个模型：只填模型名。

    地址与密钥一律复用该来源已经配好的接入信息——
    模型位不重复填，也不覆盖来源位已经存好的东西。
    """
    require_scope(identity, contract.SCOPE_MANAGE_CREDENTIALS)
    from .credentials import effective_credential
    from .models import register_runtime_model
    from .settings import providers_config

    provider = req.provider
    provider_cfg = providers_config().get(provider, {})
    cred = effective_credential(provider)
    base_url = (cred.base_url or provider_cfg.get("default_base_url") or "").strip()
    api_key = cred.api_key or ""

    if not base_url:
        raise ServiceError(
            contract.ERROR_INVALID,
            "这个服务来源还没配好地址：请先在上面配好服务来源，再来添加模型",
        )
    if provider_cfg.get("needs_key", True) and not api_key:
        raise ServiceError(
            contract.ERROR_INVALID,
            "这个服务来源还没有 API Key：请先在上面配好接入信息，再来添加模型",
        )
    if not req.model:
        raise ServiceError(contract.ERROR_INVALID, "缺少模型名")

    spec = register_runtime_model(
        model=req.model,
        base_url=base_url,
        api_key=api_key,
        provider_key=provider,
    )
    _audit("model.registered", identity, provider=provider, model=req.model, result="ok")
    return {
        "key": spec.key,
        "model": spec.model,
        "base_url": spec.base_url,
        "provider": provider,
        "runtime": True,
    }


def register_custom_model(req: ModelTestRequest, identity: Identity) -> dict[str, Any]:
    """登记一个临时自定义模型（走 OpenAI 兼容协议）。"""
    require_scope(identity, contract.SCOPE_MANAGE_CREDENTIALS)
    from .catalog import CUSTOM_PROVIDER
    from .credentials import effective_credential, set_credential as _set
    from .models import register_runtime_model

    provider = req.provider or CUSTOM_PROVIDER
    cred = effective_credential(provider)
    base_url = (req.base_url or cred.base_url or "").strip()
    api_key = (req.api_key if req.api_key is not None else cred.api_key) or ""
    if not base_url:
        raise ServiceError(contract.ERROR_INVALID, "缺少服务地址（base_url）")
    if not req.model:
        raise ServiceError(contract.ERROR_INVALID, "缺少模型名")

    if req.api_key is not None or req.base_url is not None:
        _set(provider, api_key=req.api_key, base_url=req.base_url)

    spec = register_runtime_model(
        model=req.model,
        base_url=base_url,
        api_key=api_key,
        provider_key=provider,
    )
    return {
        "key": spec.key,
        "model": spec.model,
        "base_url": spec.base_url,
        "provider": provider,
        "runtime": True,
    }


# --------------------------------------------------------------------------
# 事件流
# --------------------------------------------------------------------------


def stream_events(
    run_id: str,
    identity: Identity,
    *,
    interval: float = 0.6,
    max_seconds: int = 1800,
) -> Iterator[Event]:
    """统一事件流：状态变化 + trace 事件。

    事件类型见 contract.EVENT_TYPES：
    run.started / run.state / run.approval / run.done / run.failed / run.idle / trace
    """
    require_scope(identity, contract.SCOPE_READ)
    from .webui import stream_thread

    yield Event(type=contract.EVENT_RUN_STARTED, data={"run_id": run_id})
    for raw in stream_thread(run_id, interval=interval, max_seconds=max_seconds,
                             run_status=lambda _thread_id: run_status(run_id)):
        kind = str(raw.get("event", "")) if isinstance(raw, dict) else ""
        if kind == "state":
            yield Event(type=contract.EVENT_RUN_STATE, data=raw.get("data", {}))
        elif kind == "trace":
            yield Event(type=contract.EVENT_TRACE, data=raw.get("data", {}))
        elif kind == "approval":
            yield Event(type=contract.EVENT_RUN_APPROVAL, data=raw.get("data", {}))
        elif kind == "done":
            data = raw.get("data", {}) or {}
            status = str(data.get("status") or "")
            event_type = (
                contract.EVENT_RUN_FAILED
                if status == contract.STATUS_FAILED
                else contract.EVENT_RUN_DONE
            )
            yield Event(type=event_type, data=data)
            return
        elif kind == "idle":
            yield Event(type=contract.EVENT_RUN_IDLE, data=raw.get("data", {}))


# --------------------------------------------------------------------------
# 生产化运维：健康检查 / 限流 / 备份恢复
# --------------------------------------------------------------------------


def health() -> HealthView:
    """健康检查（不认身份：给负载均衡与部署探针看）。

    两个口径分开：
    - **存活**（live）：进程还在不在。不碰任何外部依赖——
      数据库慢一点不等于进程该被重启。
    - **就绪**（ready）：能不能接活。依赖不可用就不算就绪，
      但进程仍然活着（让排障的人能进来看）。

    不含任何租户信息——这是全局视角，不是某个租户的。
    """
    from . import health as health_mod

    return health_mod.check()


def rate_limit_status(identity: Identity) -> RateLimitView:
    """本租户的限流状态（窗口内花了多少、上限多少、还剩多少）。"""
    require_scope(identity, contract.SCOPE_READ)
    from . import ratelimit as rl

    snap = rl.snapshot()
    return RateLimitView(**snap)


def reset_rate_limit(identity: Identity) -> RateLimitView:
    """把限流账本清零（窗口重开）。

    这是运维动作：确认是误伤、或者刚调高了上限之后，需要一个口子。
    """
    require_scope(identity, contract.SCOPE_MANAGE_OPS)
    from . import ratelimit as rl

    rl.reset()
    _audit("ratelimit.reset", identity, result="ok")
    return RateLimitView(**rl.snapshot())


def create_backup(identity: Identity, name: str = "") -> BackupManifestView:
    """给本租户的数据目录打一个备份包。"""
    require_scope(identity, contract.SCOPE_MANAGE_OPS)
    from . import backup as backup_mod

    try:
        manifest = backup_mod.create_backup(name=name)
    except backup_mod.BackupError as exc:
        raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
    _audit(
        "backup.created",
        identity,
        name=manifest.get("archive", ""),
        file_count=int(manifest.get("file_count", 0)),
        result="ok",
    )
    return BackupManifestView(
        backup_version=int(manifest.get("backup_version", 1)),
        created_at=str(manifest.get("created_at", "")),
        file_count=int(manifest.get("file_count", 0)),
        total_bytes=int(manifest.get("total_bytes", 0)),
        files=list(manifest.get("files", []) or []),
    )


def list_backups(identity: Identity) -> list[BackupView]:
    """本租户的备份清单（新的在前）。"""
    require_scope(identity, contract.SCOPE_MANAGE_OPS)
    from . import backup as backup_mod

    return [
        BackupView(
            name=str(item.get("name", "")),
            created_at=str(item.get("created_at", "")),
            file_count=int(item.get("file_count", 0)),
            size=int(item.get("size", 0)),
            path=str(item.get("path", "")),
        )
        for item in backup_mod.list_backups()
    ]


def restore_backup(req: RestoreRequest, identity: Identity) -> RestoreResultView:
    """把一份备份恢复回本租户的数据目录。

    先校验 sha256 再落地；目标目录非空时必须显式 `force`——
    恢复是破坏性动作，静默覆盖等于把用户的数据悄悄换掉。
    """
    require_scope(identity, contract.SCOPE_MANAGE_OPS)
    from . import backup as backup_mod

    items = backup_mod.list_backups()
    hit = next((i for i in items if i.get("name") == req.name), None)
    if hit is None:
        # 别的租户的备份在这里也看不见（物理上不在同一个目录里）
        raise ServiceError(contract.ERROR_NOT_FOUND, f"备份不存在：{req.name}")

    try:
        result = backup_mod.restore_backup(
            backup_mod.backups_dir() / req.name,
            force=bool(req.force),
        )
    except backup_mod.BackupError as exc:
        raise ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
    _audit(
        "backup.restored",
        identity,
        name=req.name,
        restored=int(result.get("restored", 0)),
        forced=bool(req.force),
        result="ok",
    )
    return RestoreResultView(
        name=req.name,
        home=str(result.get("home", "")),
        restored=int(result.get("restored", 0)),
        files=list(result.get("files", []) or []),
        verified=True,
    )
