"""Personal workbench project and conversation facade.

The legacy tenant-wide project/thread APIs remain separate. Every operation here
checks the principal before reading a checkpoint or dispatching a model turn.
"""
from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Any, Sequence

from pydantic import Field

from .. import contract, projects, service
from ..records import Record
from ..tenancy import Identity, require_scope
from ..tools import TOOL_SET_PLAN, TOOL_SET_PROJECT, TOOL_SET_READONLY_NETWORK
from . import context_view, process_view
from . import conversation_files as conv_files
from . import compact_view, subtask_view, todo_view
from .conversation_files import ConversationFile, ConversationFiles
from .ownership import VIEW_INTERNAL, require_visible, resolve_view, visible_to
from .views import customer_message_text


class CreateWorkbenchProject(Record):
    client_request_id: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    root: str | None = None
    note: str = Field(default="", max_length=2000)


class WorkbenchProject(Record):
    project_id: str
    name: str
    folder_bound: bool
    folder_name: str | None
    note: str
    created_at: str
    conversation_count: int
    #: 这个项目**唯一**的工作目录（一个项目只有一个目录）。
    workspace_path: str = ""
    #: 工作目录的告知：目录在哪儿、想换位置怎么换。
    workspace_note: str = ""


class WorkbenchProjectPage(Record):
    items: tuple[WorkbenchProject, ...]
    next_cursor: str | None = None


class CreateConversation(Record):
    client_request_id: str = Field(min_length=1, max_length=200)
    # 标题可以不给：会话刚建出来时用户还没说话，名字等第一条问题（见契约第十一节）。
    title: str = Field(default="", max_length=200)


class RenameConversation(Record):
    title: str = Field(min_length=1, max_length=200)


class Conversation(Record):
    conversation_id: str
    project_id: str
    title: str
    created_at: str


class ConversationPage(Record):
    items: tuple[Conversation, ...]
    next_cursor: str | None = None


class SendMessage(Record):
    client_request_id: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=20000)
    use_project_files: bool = False
    # 这一轮用目录里的哪个模型回答（可选）。只能选目录里已经有的模型，
    # 服务端逐次校验；不给＝按服务端既定策略取模型（契约 v12 第 12.2 节）。
    model: str = Field(default="", max_length=120)
    #: 工作模式（契约 v25 第 25.4 节）：
    #: - `build`：正常干活（读文件、查资料，必要时写文件——写文件仍然要人批）；
    #: - `plan`：只出方案。只读工具集：不写文件、不跑命令、不委派。
    #: 不认识的值当 `build`（安全方向：给能力只能按默认那套，不按更宽的那套）。
    mode: str = Field(default="build", max_length=20)
    #: 随这条消息带上的项目内文件（相对项目目录）。主人用输入框下方的
    #: 「+」挑的附件；模型按路径自己读。
    attachments: list[str] = Field(default_factory=list, max_length=20)


class MessageReceipt(Record):
    conversation_id: str
    status: str
    replayed: bool


class ActionView(Record):
    """过程明细里的一项（契约 v25 第 25.3 节：Agent 做了什么）。"""

    #: `thinking`（思考）或 `tool`（工具动作）。
    kind: str
    #: 工具名或"思考"。
    name: str
    #: 参数摘要或结果摘要。
    detail: str = ""
    #: 状态（已发起／已完成／失败）。
    status: str = ""
    #: 这一条的结果正文（工具的输出／命令的结果）。空＝还没结果。
    result: str = ""
    #: 这一条花了多久（秒）。0 = 没量到，不显示（契约 v34 第 34.2 条第 4 款）。
    elapsed_seconds: float = 0.0


class ConversationMessage(Record):
    role: str
    content: str
    truncated: bool = False
    #: 这一段里 Agent 做过什么（默认收起，展开才看）。
    #: **只给带"人批准"权限的内部主体**；客户身份拿不到这一栏。
    actions: list[ActionView] = Field(default_factory=list)
    #: 这条回复是哪个模型写的（空 = 不知道，就不显示）。
    model: str = ""
    #: 这条回复等了多久（秒）。0 = 没量到，不显示。
    elapsed_seconds: float = 0.0
    #: 这一条**带上了哪些附件**（项目内相对路径）。
    #:
    #: 用户发的那条消息才有：界面把它显示成**附件本身**（图片小图、文件牌），
    #: 点得开大图／点得开预览（契约 v36 第 36.4 条）。
    #: 正文里不再出现那句"对方随这条消息附上了这些文件……"——
    #: 那句话是给模型看的，不给人看。
    attachments: list[str] = Field(default_factory=list)


class ConversationMessages(Record):
    conversation_id: str
    status: str
    items: tuple[ConversationMessage, ...]
    #: **正在进行中**的过程明细：这一轮最后一段还没落成正文的部分
    #: （模型还在思考、工具刚发起、结果刚回来）。
    #: 界面把它摆在消息列表下面单独一个折叠块——这样"Agent 正在做什么"
    #: 是**实时**的，不必等这一轮说完才看得到（契约 v26 第 26.1 节）。
    #: 同样只给带"人批准"权限的内部主体。
    live_actions: list[ActionView] = Field(default_factory=list)
    #: 这一轮现在的上下文占用（装了多少、离压缩线还有多远）。
    #: 界面据此画一条水位线——量不到就 `available=False`，不显示这一块
    #: （契约 v39 第三十九节）。
    context: context_view.ContextUsage = Field(
        default_factory=context_view.ContextUsage
    )


def _project_view(project: projects.Project) -> WorkbenchProject:
    from .artifacts import workspace_state

    state = workspace_state(project)
    return WorkbenchProject(
        project_id=project.id,
        name=project.name,
        folder_bound=bool(project.root),
        folder_name=Path(project.root).name if project.root else None,
        note=project.note,
        created_at=project.created_at,
        conversation_count=project.threads,
        workspace_path=str(state.path) if state is not None else "",
        workspace_note=state.note if state is not None else "",
    )


def _visible_project(project_id: str, identity: Identity) -> projects.Project:
    require_scope(identity, contract.SCOPE_READ)
    project = projects.get_project(project_id, tenant_id=identity.tenant_id)
    if project is None:
        raise service.ServiceError(contract.ERROR_NOT_FOUND, "project not found")
    require_visible(project.owner, identity, "这个项目不属于你")
    return project


def list_projects(identity: Identity, *, limit: int = 50, after: str | None = None) -> WorkbenchProjectPage:
    require_scope(identity, contract.SCOPE_READ)
    visible = sorted(
        (item for item in projects.list_projects(tenant_id=identity.tenant_id)
         if visible_to(item.owner, identity) and (after is None or item.id > after)),
        key=lambda item: item.id,
    )
    page = visible[:limit]
    return WorkbenchProjectPage(
        items=tuple(_project_view(item) for item in page),
        next_cursor=page[-1].id if len(visible) > limit else None,
    )


def get_project(project_id: str, identity: Identity) -> WorkbenchProject:
    return _project_view(_visible_project(project_id, identity))


def create_project(body: CreateWorkbenchProject, identity: Identity) -> WorkbenchProject:
    require_scope(identity, contract.SCOPE_RUN)
    if body.root and not identity.local:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "本机目录只能绑定同机服务")
    try:
        project = projects.create_project(
            name=body.name, root=body.root or "", note=body.note,
            tenant_id=identity.tenant_id, owner=identity.principal,
            allow_unbound=True, client_request_id=body.client_request_id,
        )
    except projects.ProjectError as exc:
        code = contract.ERROR_CONFLICT if "请求编号" in str(exc) or "已经登记" in str(exc) else contract.ERROR_INVALID
        raise service.ServiceError(code, str(exc)) from exc
    return _project_view(project)


class BindProjectFolder(Record):
    """给项目换/绑一个本机目录（用户想换位置时用，一个项目只有一个目录）。"""

    client_request_id: str = Field(min_length=1, max_length=200)
    path: str = Field(min_length=1, max_length=2000)
    #: 顺带把原工作目录里的东西**搬**进新目录（搬，不是复制；同名不覆盖）。
    migrate: bool = True


class BindProjectFolderResult(Record):
    project: WorkbenchProject
    migrated: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    note: str = ""


def bind_project_folder(
    project_id: str, body: BindProjectFolder, identity: Identity
) -> BindProjectFolderResult:
    """给项目换/绑一个本机目录，并把原目录里的东西**搬**过去。

    口径（所有者 2026-12-17 晚间裁决：**一个项目只有一个工作目录**）：
    换位置是**搬家**，不是复制——搬走以后原位置不留副本，
    磁盘上永远只有一份产物；目标已有的同名文件不覆盖，跳过并如实报给用户。
    """
    require_scope(identity, contract.SCOPE_RUN)
    if not identity.local:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "本机目录只能绑定同机服务")
    project = _visible_project(project_id, identity)
    try:
        updated, moved, skipped = projects.bind_project_folder(
            project_id, body.path, tenant_id=identity.tenant_id, migrate=bool(body.migrate)
        )
    except projects.ProjectError as exc:
        raise service.ServiceError(contract.ERROR_INVALID, str(exc)) from exc
    note = f"这个项目现在用这个目录：{updated.root}。"
    if moved:
        note += f"原目录里的 {len(moved)} 项已经搬过去了（搬走了，原位置不留副本）。"
    if skipped:
        note += f"有 {len(skipped)} 项同名的东西那边已经有了，没覆盖：{'、'.join(skipped[:5])}。"
    return BindProjectFolderResult(
        project=_project_view(updated), migrated=tuple(moved), skipped=tuple(skipped), note=note
    )


def _conversation_view(item: dict[str, str]) -> Conversation:
    return Conversation(**{key: item[key] for key in ("conversation_id", "project_id", "title", "created_at")})


def _visible_conversation(conversation_id: str, identity: Identity) -> dict[str, str]:
    require_scope(identity, contract.SCOPE_READ)
    item = projects.get_conversation(conversation_id, tenant_id=identity.tenant_id)
    if item is None:
        raise service.ServiceError(contract.ERROR_NOT_FOUND, "conversation not found")
    _visible_project(item["project_id"], identity)
    require_visible(item["owner"], identity, "这条会话不属于你")
    if projects.project_of_thread(conversation_id, tenant_id=identity.tenant_id) != item["project_id"]:
        raise service.ServiceError(contract.ERROR_CONFLICT, "conversation project binding is inconsistent")
    return item


def list_conversations(project_id: str, identity: Identity, *, limit: int = 50, after: str | None = None) -> ConversationPage:
    _visible_project(project_id, identity)
    visible = sorted(
        (item for item in projects.list_conversations(project_id, tenant_id=identity.tenant_id)
         if visible_to(item["owner"], identity) and (after is None or item["conversation_id"] > after)),
        key=lambda item: item["conversation_id"],
    )
    page = visible[:limit]
    return ConversationPage(
        items=tuple(_conversation_view(item) for item in page),
        next_cursor=page[-1]["conversation_id"] if len(visible) > limit else None,
    )


def create_conversation(project_id: str, body: CreateConversation, identity: Identity) -> Conversation:
    require_scope(identity, contract.SCOPE_RUN)
    _visible_project(project_id, identity)
    try:
        item = projects.create_conversation(
            project_id=project_id, owner=identity.principal, title=body.title,
            client_request_id=body.client_request_id, tenant_id=identity.tenant_id,
        )
    except projects.ProjectError as exc:
        raise service.ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
    return _conversation_view(item)


def get_conversation(conversation_id: str, identity: Identity) -> Conversation:
    return _conversation_view(_visible_conversation(conversation_id, identity))


def rename_conversation(conversation_id: str, body: RenameConversation, identity: Identity) -> Conversation:
    """改会话名。

    名字是给主人看的标签，不是事实：改它只动标题，消息、归属、可见性一律不动。
    **只有会话所有者本人能改**——别人（哪怕看得到这条会话）改了主人会莫名其妙。
    """
    require_scope(identity, contract.SCOPE_RUN)
    item = _visible_conversation(conversation_id, identity)
    if item["owner"] != identity.principal:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "只有会话所有者可以改名")
    try:
        updated = projects.rename_conversation(
            conversation_id, title=body.title, tenant_id=identity.tenant_id,
        )
    except projects.ProjectError as exc:
        raise service.ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
    return _conversation_view(updated)


#: 自动命名取几个字（超出加省略号）。
AUTO_TITLE_LIMIT = 20


def auto_title(content: str) -> str:
    """按第一条问题的正文取会话名。

    规则（契约第十一节）：去首尾空白 → 换行折成空格 → 取前 20 字 → 超出加"…"。
    取的是**用户自己的话**，不是模型回复，也不是任何内部过程。
    """
    text = " ".join(str(content or "").split())
    if not text:
        return ""
    if len(text) <= AUTO_TITLE_LIMIT:
        return text
    return text[:AUTO_TITLE_LIMIT] + "…"


def check_model_choice(model: str) -> str:
    """客户选的模型必须在本租户的模型目录里，否则明确拒绝。

    只认模型键，不认服务地址和密钥——那两样不是客户端该传的。
    """
    key = str(model or "").strip()
    if not key:
        return ""
    from ..catalog import catalog

    known = {
        str(item.get("key") or "")
        for provider in catalog().get("providers", [])
        for item in provider.get("models", [])
    }
    if key not in known:
        raise service.ServiceError(contract.ERROR_INVALID, "所选模型不在可用模型目录里")
    return key


#: 附件清单那句说明（**给模型看的**，不给主人看）。
#: 格式固定，界面据此把它从正文里摘掉，并把它里面列的路径取出来当附件清单。
_ATTACHMENT_NOTE = (
    "（对方随这条消息附上了这些文件，请一并考虑；需要时用只读工具按路径读：{listed}）"
)


def _split_attachment_note(content: str) -> tuple[str, list[str]]:
    """把"附件清单那句"从正文里摘出来。

    返回 (干净正文, 附件清单)。

    **为什么摘**：那句话是**写给模型看的**——模型要靠它知道去哪儿读附件。
    但它出现在主人自己那条气泡里，就是一堆没用的技术话（契约 v36 第 36.4 条）。
    附件本身在气泡里显示成小图／文件牌，那句话就不该再占正文。
    """
    text = str(content or "")
    marker = "（对方随这条消息附上了这些文件，请一并考虑；需要时用只读工具按路径读："
    index = text.rfind(marker)
    if index < 0:
        return text, []
    tail = text[index + len(marker):]
    if not tail.endswith("）"):
        return text, []
    listed = tail[:-1].strip()
    paths = [item.strip() for item in listed.split("、") if item.strip()]
    return text[:index].rstrip(), paths


def _attachment_paths(items: Sequence[str]) -> list[str]:
    """附件必须是**项目目录里的相对路径**。

    不给绝对路径、不给 `..`：附件是"指给模型看这个文件"，
    不是"让它去动这台机器上的任何地方"。
    """
    out: list[str] = []
    for raw in items or ():
        name = str(raw or "").replace("\\", "/").strip()
        if not name:
            continue
        rel = PurePosixPath(name)
        if rel.is_absolute() or ":" in name or any(part in ("..", "") for part in rel.parts):
            raise service.ServiceError(
                contract.ERROR_INVALID, "附件必须是项目目录里的相对路径"
            )
        out.append("/".join(rel.parts))
    return out


def _task_text(content: str, attachments: Sequence[str]) -> str:
    """这一轮给模型的话：主人的原话 + 附件清单。

    **原话逐字不动**（`request_text` 仍是主人的原话），
    附件清单只加在"这一轮要做什么"那一侧。
    """
    if not attachments:
        return content
    listed = "、".join(attachments)
    return (
        f"{content}\n\n"
        f"（对方随这条消息附上了这些文件，请一并考虑；需要时用只读工具按路径读：{listed}）"
    )


def _tool_set_for(mode: str, use_project_files: bool) -> str:
    """这一轮给模型哪一套工具。

    | 模式 | 工具集 | 含义 |
    | --- | --- | --- |
    | `plan` | 只读（含读项目文件） | 只出方案：不写文件、不跑命令、不委派 |
    | `build` | 只读联网 或 项目全套 | 正常干活（写文件仍然要人批） |
    """
    if mode == "plan":
        return TOOL_SET_PLAN
    return TOOL_SET_PROJECT if use_project_files else TOOL_SET_READONLY_NETWORK


def send_message(conversation_id: str, body: SendMessage, identity: Identity) -> MessageReceipt:
    require_scope(identity, contract.SCOPE_RUN)
    item = _visible_conversation(conversation_id, identity)
    project = _visible_project(item["project_id"], identity)
    # 模式：只认 `plan`；别的值按 `build`（给能力只能按默认那套）。
    mode = "plan" if str(body.mode or "").strip().lower() == "plan" else "build"
    attachments = _attachment_paths(body.attachments)
    if attachments and not project.root:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "项目未绑定目录，不能带附件")
    if body.use_project_files and not project.root:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "项目未绑定目录，文件能力已关闭")
    # 先校验再落库：目录里没有的模型不许发出去，也不许留下半条消息。
    model_key = check_model_choice(body.model)
    try:
        record, replayed = projects.reserve_conversation_message(
            conversation_id, identity.principal, body.client_request_id, body.content,
            tenant_id=identity.tenant_id,
        )
    except projects.ProjectError as exc:
        raise service.ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
    if replayed:
        return MessageReceipt(conversation_id=conversation_id, status=record["status"], replayed=True)
    # 会话刚建出来时标题是空的（"还没起名"）：这时用第一条问题正文给它取名。
    # 只在标题为空时发生一次，且只由会话所有者触发——名字是主人的标签。
    if not item["title"] and item["owner"] == identity.principal:
        try:
            projects.rename_conversation(
                conversation_id, title=auto_title(body.content), tenant_id=identity.tenant_id,
            )
        except projects.ProjectError:
            pass
    try:
        service.submit_run(
            contract.RunRequest(
                task=_task_text(body.content, attachments),
                request_text=body.content,
                # 附件清单（项目内相对路径）：**给模型看**，也**给人看**——
                # 模型靠它知道去哪儿读；界面靠它把附件显示成小图／文件牌
                # （契约 v36 第 36.4 条）。
                attachments=list(attachments), thread_id=conversation_id,
                project_id=item["project_id"],
                # 对话链路默认就有只读联网能力（查天气、查资料自己就能查），
                # 用户不必先指定接口或 MCP。开了项目文件才另给项目读写与命令。
                tools=True,
                tool_set=_tool_set_for(mode, bool(body.use_project_files) or bool(attachments)),
                model=model_key or None,
                # 对话口径：这是聊天，不是派下来的任务。
                # 不套"目标达成才算做完"、不主动汇报任务账本、寒暄就简短回应。
                conversation=True,
            ),
            identity,
        )
    except Exception:
        # The reservation stays unknown: a lost result must not dispatch twice.
        raise
    projects.finish_conversation_message(
        identity.principal, body.client_request_id, "running", tenant_id=identity.tenant_id,
    )
    return MessageReceipt(conversation_id=conversation_id, status="running", replayed=False)


def message_body(content: str, identity: Identity) -> str:
    """会话正文按视图给：内部主体拿原文，客户拿裁剪后的正文。

    裁剪掉的只有内部过程（模型思考过程）与产品自己拼的通道标记——
    客户自己的话一个字不少。内部视图不变，审计侧也不受这条影响。
    """
    if resolve_view(None, identity) == VIEW_INTERNAL:
        return content
    return customer_message_text(content)


def _shows_on_screen(message: dict[str, Any]) -> bool:
    """这条消息在界面上要不要出现。

    工具调用那一条本身没有正文（工具结果另有消息），出现也只是一条空壳——
    但如果模型"边说话边调工具"，那半句话是有正文的，必须留住：
    丢掉它就等于界面少显示了一部分回复。
    """
    if message.get("type") not in ("human", "ai", "subtask"):
        return False
    if message.get("tool_calls"):
        return bool(str(message.get("content") or "").strip())
    return True


def _conversation_context(
    conversation_id: str,
    identity: Identity,
) -> context_view.ContextUsage:
    """这条会话现在的上下文占用（契约 v39 第三十九节）。

    量不到就返回"量不到"（`available=False`）——界面据此不显示水位线。
    这一段读不出来**不许**把消息列表一起带崩：水位线是锦上添花，
    正文才是正事。
    """
    try:
        return service.thread_context(conversation_id, identity)
    except Exception:  # noqa: BLE001 量不到就是量不到，不许把正文一起带崩
        return context_view.ContextUsage()


def _conversation_items(
    conversation_id: str,
    identity: Identity,
    *,
    customer: bool,
) -> tuple[str, tuple[ConversationMessage, ...], list[ActionView]]:
    """取一条会话的正文与状态。

    `customer=True` 一律走对外正文（模型思考过程与产品加的通道标记都不出现）；
    `customer=False` 时按身份给（带"人批准"权限的内部主体拿原文，v10 第十节口径不变）。

    第三个返回值是**还没落成正文的那一段过程明细**（`live_actions`）：
    这一轮的最后几段只有思考和工具动作、正文还没出来——这正是"实时"
    要显示的东西（契约 v26 第 26.1 节）。

    上下文占用（契约 v39 第三十九节）另取，见 `_conversation_context`——
    它量不到时只是没有水位线，不该把正文一起带崩。
    """
    try:
        raw = service.thread_messages(conversation_id, identity)
        status = service.get_run(conversation_id, identity).status
    except service.ServiceError as exc:
        if exc.code != contract.ERROR_NOT_FOUND:
            raise
        raw, status = [], "new"
    items = []
    # 过程明细（"Agent 做了什么"）：只给带"人批准"权限的内部主体。
    # 对外正文照旧裁剪——过程明细另立一栏，不混进正文（契约 v25 第 25.3 节）。
    show_process = identity.can(contract.SCOPE_APPROVE)
    parts = process_view.segments(raw)
    pending: list[dict] = []
    for index, message in enumerate(raw):
        if message.get("type") == "tool":
            # 工具结果已经并进发起它的那一段，不单独占一条。
            continue
        if not _shows_on_screen(message):
            # 思考过程被裁掉后整条没有正文：它的过程明细顺延到下一段，
            # 否则主人展开也看不到"它当时想了什么"。
            pending.extend(parts[index])
            continue
        content = str(message.get("content") or "")
        # 主人发的那条：附件清单那句是给模型看的，不给人看（契约 v36 第 36.4 条）。
        # 附件本身在气泡里显示成小图／文件牌。
        attachments: list[str] = []
        if message.get("type") == "human":
            content, noted = _split_attachment_note(content)
            # 附件清单的来源，按可靠程度依次找（契约 v36 第 36.4 条）：
            # ① 消息自己的 `attachments` 字段（随断点落盘，界面据此摆小图／文件牌）；
            # ② 消息的 `additional_kwargs`（老断点里也有这个形状）；
            # ③ 正文里那句给模型看的说明（历史消息只能这么反解）。
            attachments = [str(item) for item in (message.get("attachments") or [])]
            if not attachments:
                attachments = [
                    str(item)
                    for item in (message.get("additional_kwargs") or {}).get("attachments") or []
                ]
            if not attachments:
                attachments = noted
        # 对外正文裁剪（思考过程、通道标记）**在摘完附件清单之后**做——
        # 顺序反了会把「【原话（逐字，不得改写）】」这类标记放回去。
        content = (customer_message_text(content) if customer
                   else message_body(content, identity))
        # 对外正文裁剪后可能什么都不剩（例如只有模型思考过程）——那就不占一条气泡。
        # **但主人发的那条不一样**：他只发图不发字也是一条消息（附件就是内容）。
        if not str(content or "").strip() and not attachments:
            pending.extend(parts[index])
            continue
        actions = pending + parts[index]
        pending = []
        if message.get("type") == "human":
            # 人的新一句话 = 新一段开始：上一段的过程不串到这一段。
            actions = []
        items.append(ConversationMessage(
            role={"human": "user", "subtask": "subtask"}.get(message["type"], "assistant"),
            content=content,
            truncated=bool(message.get("truncated")),
            # 这条回复是哪个模型写的、等了多久（契约 v30 第 30.6 节）。
            # 量不到就留空——界面不显示，也不拿别的数凑。
            model=str(message.get("model") or ""),
            elapsed_seconds=float(message.get("elapsed_seconds") or 0.0),
            attachments=attachments,
            actions=(
                [ActionView(
                    kind=str(a.get("kind", "")),
                    name=str(a.get("name", "")),
                    detail=str(a.get("detail", "")),
                    status=str(a.get("status", "")),
                    result=str(a.get("result", "")),
                    elapsed_seconds=float(a.get("elapsed_seconds") or 0.0),
                ) for a in actions]
                if show_process else []
            ),
        ))
    # 走到这里还挂着的 pending：这一轮最后一段**还没有正文**——
    # 模型还在想、工具刚发起或结果刚回来。这部分就是"正在做什么"，
    # 单独作为 live_actions 交出去，界面实时显示（契约 v26 第 26.1 节）。
    live = (
        [ActionView(
            kind=str(a.get("kind", "")),
            name=str(a.get("name", "")),
            detail=str(a.get("detail", "")),
            status=str(a.get("status", "")),
            result=str(a.get("result", "")),
            elapsed_seconds=float(a.get("elapsed_seconds") or 0.0),
        ) for a in pending]
        if show_process else []
    )
    return status, tuple(items), live


def conversation_files(conversation_id: str, identity: Identity) -> conversation_files.ConversationFiles:
    """这条会话碰过的文件（契约 v40 第四十节）。

    可见性按**归属**判（`ownership.visible_to`）：这条会话不是你的，你连清单都拿不到。
    清单里只出现**项目内相对路径**；"读过"这一类属于过程明细，
    只给带"人批准"权限的主体（与契约 v25 第 25.3 节同一条纪律）。
    """
    item = _visible_conversation(conversation_id, identity)
    project = projects.get_project(item["project_id"], tenant_id=identity.tenant_id)
    try:
        raw = service.thread_messages(conversation_id, identity)
    except service.ServiceError as exc:
        if exc.code != contract.ERROR_NOT_FOUND:
            raise
        raw = []
    items = conv_files.collect(
        raw,
        project_root=getattr(project, "root", "") if project else "",
        identity=identity,
        show_process=identity.can(contract.SCOPE_APPROVE),
    )
    return ConversationFiles(
        conversation_id=conversation_id,
        project_id=item["project_id"],
        items=items,
    )


def conversation_todos(conversation_id: str, identity: Identity) -> todo_view.ConversationTodos:
    """这条会话的待办清单（契约 v42 第四十二节）。

    可见性按**归属**判：这条会话不是你的，你连清单都拿不到。
    没有清单就给空清单——**不假装 Agent 列过清单**。
    """
    _visible_conversation(conversation_id, identity)
    return todo_view.build(conversation_id)


def _subtask_aliveness(conversation_id: str):
    """这次委派现在的下落（"还在跑"要有凭据，契约 v66 第六十五节）。

    委派的后台执行在服务进程内（见 `subagents/registry.py`）：
    服务重启过，那些占位回执就永远停在"进行中"。这一层把真实下落问出来，
    界面才不至于让主人对着一块"进行中"干等。
    """

    def resolver(call_id: str, sub_thread: str) -> dict[str, Any]:
        from ..subagents import registry

        return registry.lookup(conversation_id, call_id)

    return resolver


def conversation_subtasks(conversation_id: str, identity: Identity) -> subtask_view.ConversationSubtasks:
    """这条会话里派出去的子任务（契约 v42 第四十二节）。

    只摆真派出去的：委派动作与它的回执都取自这条会话的真实消息。
    没派过就给空清单。
    """
    _visible_conversation(conversation_id, identity)
    try:
        raw = service.thread_messages(conversation_id, identity)
    except service.ServiceError as exc:
        if exc.code != contract.ERROR_NOT_FOUND:
            raise
        raw = []
    return subtask_view.build(
        conversation_id, raw, alive=_subtask_aliveness(conversation_id)
    )


def conversation_compact_status(
    conversation_id: str, identity: Identity
) -> compact_view.CompactStatus:
    """这条会话的压缩状态（契约 v44 第四十四节）。

    可见性按**归属**判：这条会话不是你的，你连它的压缩状态都拿不到。
    没压过就是"没压过"——**不编一个状态出来**。
    """
    _visible_conversation(conversation_id, identity)
    return compact_view.build(conversation_id, service.thread_compact_status(conversation_id, identity))


def compact_conversation(
    conversation_id: str, identity: Identity
) -> compact_view.CompactReceipt:
    """主人手动压一次这条会话（契约 v44 第四十四节）。

    只有**会话所有者本人**能压：压缩改的是"下一轮送给模型的上下文"，
    这不是旁观者能替主人做的事（与"改名"同一条纪律）。

    压不动时**照实说**（太短／没收益／压了会丢东西／它还在跑）——
    回执里的 `detail` 就是给界面直接摆的那句话。
    """
    item = _visible_conversation(conversation_id, identity)
    if item["owner"] != identity.principal:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "只有会话所有者可以手动压缩")
    result = service.compact_conversation(conversation_id, identity)
    return compact_view.receipt(conversation_id, result)


def messages(conversation_id: str, identity: Identity, *, view: str = "") -> ConversationMessages:
    """会话消息列表。

    `view=client` 一律给**对外正文**——工作台界面是对人的门面，
    即使当前身份带内部权限也不把思考过程与内部包装摆到界面上（契约 v14 第 14.5 节）。
    """
    _visible_conversation(conversation_id, identity)
    customer = str(view or "").strip().lower() == "client"
    status, items, live = _conversation_items(conversation_id, identity, customer=customer)
    return ConversationMessages(
        conversation_id=conversation_id, status=status, items=items, live_actions=live,
        context=_conversation_context(conversation_id, identity),
    )


def conversation_stream(
    conversation_id: str,
    identity: Identity,
    *,
    interval: float = 0.8,
    max_seconds: int = 900,
    idle_ticks: int = 3,
):
    """会话状态推送（SSE 数据源）：状态、正文**或过程明细**有变化才推一次。

    界面据此自动刷新，不再要求用户手点"刷新回复"。推的都是**对外正文**。

    **过程明细也算变化**（契约 v26 第 26.1 节）：Agent 思考、发起工具、
    工具结果回来——这些动作往往**不改变正文长度**（正文还在生成，或这一段
    只有动作没有正文）。只看正文长度的话，这些变化就推不出去，
    界面上"做了什么"要等到下一次正文变化或重新打开会话才看得到——
    这正是所有者 2026-12-14 反馈的现象。

    连续若干次没有变化、且后台不在跑，就收尾（客户端需要时自行重订）。
    """
    _visible_conversation(conversation_id, identity)
    import time

    deadline = time.monotonic() + max_seconds
    last_key = ""
    quiet = 0
    while time.monotonic() < deadline:
        status, items, live = _conversation_items(conversation_id, identity, customer=True)
        # 上下文占用（契约 v39 第三十九节）：水位线也得跟着推，
        # 否则会话跑起来时那一格数字会一直停在打开时的样子。
        context = _conversation_context(conversation_id, identity)
        key = status + "|" + "|".join(
            f"{item.role}:{len(item.content)}:{len(item.actions)}" for item in items
        ) + "|live:" + "|".join(
            f"{a.kind}:{a.name}:{a.status}:{len(a.detail)}" for a in live
        ) + "|ctx:" + str(context.used_tokens)
        if key != last_key:
            last_key = key
            quiet = 0
            yield ConversationMessages(
                conversation_id=conversation_id, status=status, items=items, live_actions=live,
                context=context,
            )
        else:
            quiet += 1
            if quiet >= idle_ticks and status not in ("running", "starting"):
                return
        time.sleep(interval)
