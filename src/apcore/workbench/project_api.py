"""Personal workbench project and conversation facade.

The legacy tenant-wide project/thread APIs remain separate. Every operation here
checks the principal before reading a checkpoint or dispatching a model turn.
"""
from __future__ import annotations

from pathlib import Path

from pydantic import Field

from .. import contract, projects, service
from ..records import Record
from ..tenancy import Identity, require_scope
from ..tools import TOOL_SET_PROJECT, TOOL_SET_READONLY_NETWORK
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


class MessageReceipt(Record):
    conversation_id: str
    status: str
    replayed: bool


class ConversationMessage(Record):
    role: str
    content: str
    truncated: bool = False


class ConversationMessages(Record):
    conversation_id: str
    status: str
    items: tuple[ConversationMessage, ...]


def _project_view(project: projects.Project) -> WorkbenchProject:
    return WorkbenchProject(
        project_id=project.id,
        name=project.name,
        folder_bound=bool(project.root),
        folder_name=Path(project.root).name if project.root else None,
        note=project.note,
        created_at=project.created_at,
        conversation_count=project.threads,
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


def send_message(conversation_id: str, body: SendMessage, identity: Identity) -> MessageReceipt:
    require_scope(identity, contract.SCOPE_RUN)
    item = _visible_conversation(conversation_id, identity)
    project = _visible_project(item["project_id"], identity)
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
                task=body.content, request_text=body.content, thread_id=conversation_id,
                project_id=item["project_id"],
                # 对话链路默认就有只读联网能力（查天气、查资料自己就能查），
                # 用户不必先指定接口或 MCP。开了项目文件才另给项目读写与命令。
                tools=True,
                tool_set=(TOOL_SET_PROJECT if body.use_project_files else TOOL_SET_READONLY_NETWORK),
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
    if message.get("type") not in ("human", "ai"):
        return False
    if message.get("tool_calls"):
        return bool(str(message.get("content") or "").strip())
    return True


def _conversation_items(
    conversation_id: str,
    identity: Identity,
    *,
    customer: bool,
) -> tuple[str, tuple[ConversationMessage, ...]]:
    """取一条会话的正文与状态。

    `customer=True` 一律走对外正文（模型思考过程与产品加的通道标记都不出现）；
    `customer=False` 时按身份给（带"人批准"权限的内部主体拿原文，v10 第十节口径不变）。
    """
    try:
        raw = service.thread_messages(conversation_id, identity)
        status = service.get_run(conversation_id, identity).status
    except service.ServiceError as exc:
        if exc.code != contract.ERROR_NOT_FOUND:
            raise
        raw, status = [], "new"
    items = []
    for message in raw:
        if not _shows_on_screen(message):
            continue
        content = (customer_message_text(message["content"]) if customer
                   else message_body(message["content"], identity))
        # 对外正文裁剪后可能什么都不剩（例如只有模型思考过程）——那就不占一条气泡。
        if not str(content or "").strip():
            continue
        items.append(ConversationMessage(
            role="user" if message["type"] == "human" else "assistant",
            content=content,
            truncated=bool(message.get("truncated")),
        ))
    return status, tuple(items)


def messages(conversation_id: str, identity: Identity, *, view: str = "") -> ConversationMessages:
    """会话消息列表。

    `view=client` 一律给**对外正文**——工作台界面是对人的门面，
    即使当前身份带内部权限也不把思考过程与内部包装摆到界面上（契约 v14 第 14.5 节）。
    """
    _visible_conversation(conversation_id, identity)
    customer = str(view or "").strip().lower() == "client"
    status, items = _conversation_items(conversation_id, identity, customer=customer)
    return ConversationMessages(conversation_id=conversation_id, status=status, items=items)


def conversation_stream(
    conversation_id: str,
    identity: Identity,
    *,
    interval: float = 0.8,
    max_seconds: int = 900,
    idle_ticks: int = 3,
):
    """会话状态推送（SSE 数据源）：状态或正文有变化才推一次。

    界面据此自动刷新，不再要求用户手点"刷新回复"。推的都是**对外正文**。
    连续若干次没有变化、且后台不在跑，就收尾（客户端需要时自行重订）。
    """
    _visible_conversation(conversation_id, identity)
    import time

    deadline = time.monotonic() + max_seconds
    last_key = ""
    quiet = 0
    while time.monotonic() < deadline:
        status, items = _conversation_items(conversation_id, identity, customer=True)
        key = status + "|" + "|".join(f"{item.role}:{len(item.content)}" for item in items)
        if key != last_key:
            last_key = key
            quiet = 0
            yield ConversationMessages(conversation_id=conversation_id, status=status, items=items)
        else:
            quiet += 1
            if quiet >= idle_ticks and status not in ("running", "starting"):
                return
        time.sleep(interval)
