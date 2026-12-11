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


def send_message(conversation_id: str, body: SendMessage, identity: Identity) -> MessageReceipt:
    require_scope(identity, contract.SCOPE_RUN)
    item = _visible_conversation(conversation_id, identity)
    project = _visible_project(item["project_id"], identity)
    if body.use_project_files and not project.root:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "项目未绑定目录，文件能力已关闭")
    try:
        record, replayed = projects.reserve_conversation_message(
            conversation_id, identity.principal, body.client_request_id, body.content,
            tenant_id=identity.tenant_id,
        )
    except projects.ProjectError as exc:
        raise service.ServiceError(contract.ERROR_CONFLICT, str(exc)) from exc
    if replayed:
        return MessageReceipt(conversation_id=conversation_id, status=record["status"], replayed=True)
    try:
        service.submit_run(
            contract.RunRequest(
                task=body.content, request_text=body.content, thread_id=conversation_id,
                project_id=item["project_id"], tools=body.use_project_files,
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


def messages(conversation_id: str, identity: Identity) -> ConversationMessages:
    _visible_conversation(conversation_id, identity)
    try:
        raw = service.thread_messages(conversation_id, identity)
        status = service.get_run(conversation_id, identity).status
    except service.ServiceError as exc:
        if exc.code != contract.ERROR_NOT_FOUND:
            raise
        raw, status = [], "new"
    items = tuple(
        ConversationMessage(
            role="user" if message["type"] == "human" else "assistant",
            content=message_body(message["content"], identity),
            truncated=bool(message.get("truncated")),
        )
        for message in raw if message.get("type") in ("human", "ai")
        and not message.get("tool_calls")
    )
    return ConversationMessages(conversation_id=conversation_id, status=status, items=items)
