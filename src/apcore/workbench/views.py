"""视图：同一批接口的两种返回形状（对外视图／完整视图）。

三条纪律：

1. **不为客户另开一套接口。** 同一批 `/v3` 入口支持 `view=client`（对外）与
   `view=internal`（完整）；不传时**按身份判定**：带人批准权限的（内部专家）拿完整视图，
   其余（客户侧）拿裁剪后的对外视图。这就是"字段按身份裁剪"。
2. **裁剪规则集中定义**（`ownership.INTERNAL_ONLY_FIELDS`），不散落在各接口的字段拼装里。
   内部旋钮（模型名与参数、场景标识、预算档与单价、工具名与能力内部 ID、归属修订与运行的
   内部 ID、落盘路径与哈希）不出现在对外视图。
3. **对外只表达业务口径**：状态是档位，结论是档位，执行档位是"快速／标准／精细"，
   归属是企业／群／人三个业务名字——不暴露参数与内部标识。

**完整视图＝既有领域模型本身**（`Task`／`Run`／`Delivery`／`IntakeSession`）：
既有的 HTTP 与 SDK 调用方拿到的形状只做**加字段**（归属），不改语义；
对外视图是**另一套更瘦的模型**，字段少、内部旋钮不出现。

视图**不产生新的事实**：每个字段都能追到既有记录里的真实值；
审计侧不受裁剪影响（裁剪只发生在读路径的返回形状上）。
"""
from __future__ import annotations

import re
from datetime import datetime

from ..records import Record
from ..tenancy import Identity
from ..textnorm import owner_words

# --------------------------------------------------------------------- 对外正文

#: 模型思考块（推理过程）。内部过程不进对外视图。
_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.S)


def customer_message_text(content: str) -> str:
    """对外视图的消息正文：只留用户自己的话与模型的正式回答。

    两样东西不进对外视图：
    - 模型的思考过程（`<think>…</think>`，没闭合就从标记起整段丢掉）；
    - 产品自己拼在消息上的通道标记与补齐块（见 `textnorm.owner_words`）。
    """
    text = _THINK_BLOCK.sub("", str(content or ""))
    cut = text.find("<think>")
    if cut != -1:
        text = text[:cut]
    return owner_words(text).strip()


# --------------------------------------------------------------------- 档位

#: 检查结论的业务档位（对外只说人话，不说内部枚举）。
VERDICT_LABELS = {
    "passed": "通过",
    "failed": "未通过",
    "unknown": "未知",
    "stale": "已过期",
}

#: 对外的执行档位（平台维护的映射，见 `config/budgets.yaml` 的 `tiers`）。
TIER_LABELS = {
    "quick": "快速",
    "standard": "标准",
    "precise": "精细",
    "": "未标注档位",
}


def verdict_label(verdict: str) -> str:
    return VERDICT_LABELS.get(str(verdict), "未知")


def tier_label(tier: str) -> str:
    return TIER_LABELS.get(tier, TIER_LABELS[""])


def tier_for(identity: Identity, model_key: str) -> str:
    """这次运行属于哪一档（对外只给档位，不给模型名与参数）。

    映射由平台在 `config/budgets.yaml` 的 `tiers` 里维护，客户端不得自行指定。
    **匹配不上就如实说"未标注档位"，不猜。**
    """
    if not model_key:
        return ""
    from ..settings import get_settings, load_budgets_config

    profile = ""
    try:
        from ..tenancy import load_tenants

        tenant = load_tenants().get(identity.tenant_id)
        profile = tenant.budget_profile if tenant is not None else ""
    except Exception:  # noqa: BLE001 配置坏了也不让读路径崩
        profile = ""
    if not profile:
        profile = get_settings().ap_budget_profile
    for tier, spec in (load_budgets_config().get("tiers") or {}).items():
        if not isinstance(spec, dict):
            continue
        if spec.get("model_key") == model_key and spec.get("budget_profile") == profile:
            return str(tier)
    return ""


# --------------------------------------------------------------------- 形状


class TaskClientView(Record):
    """任务（对外视图）。"""

    task_id: str
    title: str
    project_id: str | None = None
    origin_conversation_id: str | None = None
    #: 归属：企业／群／人（三个业务名字）。
    tenant_id: str
    owner: str
    company_id: str
    group_id: str = ""
    #: 归属是否已标注。未标注＝历史记录（没有归属字段），服务端不猜。
    ownership_marked: bool = True
    created_at: datetime
    version: int
    #: 客户自己钉在任务上的模型（模型键）。这是**客户的选择**，不是内部旋钮；
    #: 没钉＝空（按服务端既定策略取）。
    selected_model: str = ""
    #: 任务现在的处境：状态档位（机器读）与人话标签（界面直接显示）。
    status: str = "not_started"
    status_label: str = "已建立，尚未启动"
    #: 有没有启动过（跑起来过没有）。
    started: bool = False
    #: 有没有结束（这件事有结论了没有）。
    finished: bool = False
    #: 最近一次变化的时间。
    updated_at: datetime | None = None
    #: 是不是被标记归档了（契约 v46 第四十五节）：归档不是删除，东西都还在。
    archived: bool = False
    #: 是不是被软删掉了（契约 v46 第四十五节）：留痕的软删，可另找入口翻出来。
    deleted: bool = False
    #: 自动推进现在到哪一步（机器读；没开自动推进就是空）。
    push_stage: str = ""
    #: 自动推进这一步的人话（界面直接显示）。
    push_stage_label: str = ""
    #: 产物放在哪个文件（相对工作区）。
    artifact_path: str = ""
    #: 产物落在哪个目录（项目目录或用户目录下的默认产物目录）。
    artifact_location: str = ""


class RunClientView(Record):
    """运行（对外视图）。"""

    run_id: str
    task_id: str
    #: 状态档位（人话）。
    state: str
    #: 执行档位（快速／标准／精细）——对外只给档位，不给模型名与参数。
    tier: str
    tenant_id: str
    owner: str
    company_id: str
    group_id: str = ""
    ownership_marked: bool = True
    created_at: datetime


class ArtifactView(Record):
    """产物（对外视图）：只有文件名与大小，没有落盘路径与哈希。"""

    name: str
    size_bytes: int = 0


class CheckView(Record):
    """检查项（对外视图）：结论档位与说明。"""

    criterion_id: str
    verdict: str
    detail: str = ""


class DeliveryClientView(Record):
    """交付物（对外视图）。"""

    delivery_id: str
    task_id: str
    #: 交付结论档位：全部通过＝"通过"；有未通过＝"未通过"；否则"未知"。
    state: str
    artifacts: tuple[ArtifactView, ...] = ()
    checks: tuple[CheckView, ...] = ()
    requirements: tuple[str, ...] = ()
    tenant_id: str
    owner: str
    company_id: str
    group_id: str = ""
    ownership_marked: bool = True


class SourceExcerptView(Record):
    """材料摘录（对外视图）：只给业务内容，不给来源内部标识与定位指针。"""

    excerpt: str


class IntakeSessionClientView(Record):
    """理解会话（对外视图）。"""

    session_id: str
    request_text: str
    project_id: str | None = None
    #: 只给摘录：`source_id`／`location` 是内部指针（落盘位置、草案位置），不对外。
    sources: tuple[SourceExcerptView, ...] = ()
    tenant_id: str
    owner: str
    company_id: str
    group_id: str = ""
    ownership_marked: bool = True
    created_at: datetime
    version: int
    #: 会话状态档位：已确认任务＝"已确认"，否则"待确认"。
    state: str


class DraftClientView(Record):
    """理解草案（对外视图）：只给业务内容，不给来源内部标识与定位指针。"""

    draft_id: str
    request_text: str
    #: 草案状态档位：已确认任务＝"已确认"，否则"待确认"／"未知"。
    state: str
    detail: str = ""
    sources: tuple[SourceExcerptView, ...] = ()
    created_at: str
    intake_session_id: str | None = None


class TaskClientPage(Record):
    items: tuple[TaskClientView, ...]
    next_cursor: str | None = None


class RunClientPage(Record):
    items: tuple[RunClientView, ...]
    next_cursor: str | None = None


class IntakeSessionClientPage(Record):
    items: tuple[IntakeSessionClientView, ...]
    next_cursor: str | None = None


# --------------------------------------------------------------------- 构造


def _artifact_name(path: str) -> str:
    return str(path).replace("\\", "/").rsplit("/", 1)[-1]


def task_view(task, identity: Identity, view: str, *, status=None) -> TaskClientView:
    """任务（对外视图）。

    状态（有没有启动、有没有结束）按任务库里已有的事实算，不猜——口径见
    `workbench.task_status` 与契约 v20 第二十节。
    """
    from .ownership import company_of

    if status is None:
        from .task_status import status_for_task

        status = status_for_task(task, identity)
    return TaskClientView(
        task_id=task.task_id,
        title=task.title,
        project_id=task.project_id,
        origin_conversation_id=task.origin_conversation_id,
        tenant_id=identity.tenant_id,
        owner=task.owner,
        company_id=task.company_id or company_of(identity.tenant_id),
        group_id=task.group_id,
        ownership_marked=bool(task.owner),
        created_at=task.created_at,
        version=task.version,
        selected_model=getattr(task, "model_key", "") or "",
        status=status.status,
        status_label=status.status_label,
        started=status.started,
        finished=status.finished,
        updated_at=status.updated_at,
        push_stage=getattr(status, "push_stage", "") or "",
        push_stage_label=getattr(status, "push_stage_label", "") or "",
        artifact_path=getattr(status, "artifact_path", "") or "",
        artifact_location=getattr(status, "artifact_location", "") or "",
        archived=bool(getattr(task, "archived", False)),
        deleted=bool(getattr(task, "deleted", False)),
    )


def run_view(run, identity: Identity, view: str, *, owner: str = "", group_id: str = "",
             company_id: str = "") -> RunClientView:
    from ..contract import status_label
    from .ownership import company_of

    model_key = ""
    config = getattr(run, "execution_config", None)
    if config is not None:
        model_key = getattr(config, "model_key", "") or ""
    status = getattr(run, "status", "")
    state = status_label(getattr(status, "value", status) or "")
    if getattr(run, "interrupted", False):
        # 因改目标停在半路：与主人手动叫停分开说（契约 v46 第四十五节）。
        state = "已中断"
    return RunClientView(
        run_id=run.run_id,
        task_id=run.task_id,
        state=state,
        tier=tier_label(tier_for(identity, model_key)),
        tenant_id=identity.tenant_id,
        owner=owner,
        company_id=company_id or company_of(identity.tenant_id),
        group_id=group_id,
        ownership_marked=bool(owner),
        created_at=run.created_at,
    )


def delivery_view(delivery, identity: Identity, view: str, *, owner: str = "", group_id: str = "",
                  company_id: str = "") -> DeliveryClientView:
    from .ownership import company_of

    verdicts = {check.verdict for check in delivery.checks}
    if "failed" in verdicts:
        state = "未通过"
    elif verdicts and verdicts <= {"passed"}:
        state = "通过"
    else:
        state = "未知"
    return DeliveryClientView(
        delivery_id=delivery.delivery_id,
        task_id=delivery.task_id,
        state=state,
        artifacts=tuple(ArtifactView(name=_artifact_name(item.path), size_bytes=item.size_bytes)
                        for item in delivery.artifacts),
        checks=tuple(CheckView(criterion_id=check.criterion_id,
                               verdict=verdict_label(check.verdict),
                               detail=check.detail)
                     for check in delivery.checks),
        requirements=delivery.requirements,
        tenant_id=identity.tenant_id,
        owner=owner,
        company_id=company_id or company_of(identity.tenant_id),
        group_id=group_id,
        ownership_marked=bool(owner),
    )


def session_view(session, identity: Identity, view: str, *, owner: str = "", group_id: str = "",
                 company_id: str = "") -> IntakeSessionClientView:
    from .ownership import company_of

    return IntakeSessionClientView(
        session_id=session.session_id,
        request_text=session.request_text,
        project_id=session.project_id,
        sources=tuple(SourceExcerptView(excerpt=item.excerpt) for item in session.sources),
        tenant_id=identity.tenant_id,
        owner=owner,
        company_id=company_id or company_of(identity.tenant_id),
        group_id=group_id,
        ownership_marked=bool(owner),
        created_at=session.created_at,
        version=session.version,
        state="已确认" if session.confirmed_task_id else "待确认",
    )


def draft_view(draft, identity: Identity, view: str) -> DraftClientView:
    """理解草案的对外视图：只给内容，不给来源内部标识与定位指针。"""
    result = getattr(draft, "result", None)
    status = getattr(result, "status", "") or ""
    state = "已确认" if status == "confirmed" else ("未知" if status == "unknown" else "待确认")
    return DraftClientView(
        draft_id=draft.draft_id,
        request_text=getattr(result, "request_text", "") or "",
        state=state,
        detail=getattr(result, "detail", "") or "",
        sources=tuple(SourceExcerptView(excerpt=item.excerpt)
                      for item in getattr(draft, "sources", ()) or ()),
        created_at=draft.created_at,
        intake_session_id=getattr(draft, "intake_session_id", None),
    )


__all__ = [
    "ArtifactView", "CheckView", "DeliveryClientView", "DraftClientView",
    "IntakeSessionClientPage", "IntakeSessionClientView", "RunClientPage", "RunClientView",
    "SourceExcerptView", "TaskClientPage", "TaskClientView", "TIER_LABELS", "VERDICT_LABELS",
    "customer_message_text", "delivery_view", "draft_view", "run_view", "session_view",
    "task_view", "tier_for", "tier_label", "verdict_label",
]
