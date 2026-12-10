"""归属与可见性：多身份口径的**唯一实现处**（工作台与多身份包·第一包）。

这一层回答三个问题，答案各只有一处：

1. **这条东西属于谁？**（归属）
2. **这个调用方能不能看它？**（可见性，判据只有一处：`visible_to`）
3. **对外视图里哪些字段要裁掉？**（裁剪清单：`INTERNAL_ONLY_FIELDS`）

三层归属（口径见 IM-BOT-PLAN 0.8 §15A 与所有者 2026-12-10 的裁决）：

| 层 | 标识 | 落在哪 | 说明 |
|---|---|---|---|
| 企业（客户公司） | `company_id` | 租户声明所属企业 | 一个集团＝一个企业，其下多个分公司各占一个租户；租户仍是物理隔离边界 |
| 群 | `group_id` | 任务／会话／上传上显式声明 | 租户内的群；群不是人 |
| 人 | `owner` | 服务端从身份推导 | 租户内的人＝令牌主体（principal）；同名不同租户天然不是同一个人 |

四条纪律：

1. **归属从创建起就在。** 归属由服务端从调用身份推导并落库，不是界面层临时判定的东西。
2. **归属缺失即拒绝。** 不采用"空值即所有人可见"的默认语义。
3. **可见性在服务端判。** 客户端传入的身份标识不能作为授权依据；
   列表在服务端过滤；越权按既有错误码返回（403），不存在或跨租户按 404。
4. **默认最紧。** 同一租户内默认"仅创建者可见"；带人批准权限（`approve`）的主体可见全部
   ——人得能看见候选与交付，才可能批准与处置。

知识层（`knowledge/workbench.py`）的可见性判据**转调这里**，语义一字未改：
那边是"候选第一条记录的 actor＝创建者"，这边是"任务／会话落库的 owner＝创建者"。
"""
from __future__ import annotations

from dataclasses import dataclass

from .. import contract
from ..tenancy import Identity, load_tenants


#: 完整视图（`internal`）才有、对外视图（`client`）一律裁掉的字段。
#: 清单集中在这里，不散落在各接口的字段拼装里；
#: `tests/test_workbench_multi_identity.py` 逐个对外视图模型核过这条清单
#: （清单里的名字一个都不许出现在对外视图上），所以它**不是注释，是被检查的口径**。
#:
#: 注意：资源**自身**的身份（`task_id`／`run_id`／`delivery_id`／`session_id`／
#: `upload_id`）对外可见——客户端要靠它取详情。要挡住的是**指向别的内部对象**的指针
#: （计划 ID、修订 ID、执行位置、落盘路径、内容哈希……）。
INTERNAL_ONLY_FIELDS: tuple[str, ...] = (
    "model_key",            # 模型名与参数
    "preauth_id",           # 授权标识
    "workspace",            # 工作目录
    "tool_names",           # 工具名
    "dry",                  # 演练开关
    "budget_profile",       # 预算档
    "scenario",             # 场景标识
    "capability_id",        # 能力内部 ID
    "checkpoint_key",       # 执行位置
    "executor_version",     # 执行器内部版本
    "plan_id",              # 计划内部 ID
    "current_revision_id",  # 归属修订的内部 ID
    "revision_id",          # 归属修订的内部 ID
    "manifest_digest",      # 交付清单哈希
    "check_basis",          # 检查依据（内部口径）
    "reserved_task_id",     # 预留任务身份
    "confirmed_task_id",    # 确认后的任务身份
    "current_attempt_id",   # 当前解释尝试
    "stored_path",          # 落盘路径
    "sha256",               # 内容哈希
    "source_id",            # 来源内部标识
    "source_ref",           # 来源内部指针
    "location",             # 来源定位指针（落盘位置／内部草案位置）
)

#: 视图取值
VIEW_CLIENT = "client"
VIEW_INTERNAL = "internal"
VIEWS = (VIEW_CLIENT, VIEW_INTERNAL)


@dataclass(frozen=True)
class Ownership:
    """一条东西的归属（不透明、只用于展示与判定）。"""

    tenant_id: str
    owner: str = ""
    company_id: str = ""
    group_id: str = ""

    @property
    def marked(self) -> bool:
        """归属是否已标注。

        未标注＝**历史记录**：本包上线前建立的东西，没有归属字段。
        服务端不猜它属于谁（见 `visible_to` 的第三条）。
        """
        return bool(self.owner)


def company_of(tenant_id: str) -> str:
    """这个租户属于哪个企业（客户公司）。

    规则：租户可以在 `config/tenants.yaml` 里声明 `company`；没声明就是自己一家
    （company＝tenant_id）。一个集团＝一个 company，其下多个分公司各占一个租户，
    各自声明同一个 `company`。
    """
    try:
        tenants = load_tenants()
    except Exception:  # noqa: BLE001 配置坏了也不让归属解析崩
        tenants = {}
    tenant = tenants.get(tenant_id)
    company = getattr(tenant, "company", "") if tenant is not None else ""
    return company or tenant_id


def ownership_of(identity: Identity, *, group_id: str = "") -> Ownership:
    """从调用身份推导归属（服务端推导，不接受客户端声明的归属主体）。"""
    return Ownership(
        tenant_id=identity.tenant_id,
        owner=identity.principal,
        company_id=company_of(identity.tenant_id),
        group_id=group_id or "",
    )


def visible_to(owner: str, identity: Identity) -> bool:
    """**可见性判定的唯一入口。** 判据只有三条：

    1. 带人批准权限（`approve`）的主体可见全部——人得能看见东西，才可能批准与处置；
    2. 否则**仅创建者可见**（默认最紧口径）；
    3. **归属未标注**（历史记录，owner 为空）只有带批准权限的主体可见——
       服务端不猜它属于谁，也不让"没归属"变成"所有人都能看"。

    租户隔离不靠这里：租户作用域在存储层就是物理隔离的（每个租户一份任务库），
    跨租户根本读不到别人的记录。

    客户端传入的身份标识不能作为授权依据：入参里没有"我要看谁的"这种字段。
    """
    if identity.can(contract.SCOPE_APPROVE):
        return True
    if not owner:
        return False
    return owner == identity.principal


def require_visible(owner: str, identity: Identity, message: str) -> None:
    """看不见就拒（403）。**存在但看不见**与**不存在**分开表达。"""
    if not visible_to(owner, identity):
        from ..service import ServiceError

        raise ServiceError(contract.ERROR_FORBIDDEN, message)


def resolve_view(view: str | None, identity: Identity) -> str:
    """定这次读取用哪种视图。

    **不传时按身份判定**：带人批准权限的（内部专家）拿完整视图，其余（客户侧）
    拿裁剪后的对外视图。这就是"字段按身份裁剪，而不是为客户另开一套接口"。

    **完整视图（`view=internal`）只对带人批准权限的主体开放**：显式指定也不例外——
    客户端不能靠传参把自己升格成内部人。内部旋钮（模型名与参数、预算档与单价、
    工具名与能力内部 ID、落盘路径与内容哈希）不因一个查询参数就流到客户侧。

    所以显式参数的优先只在**权限之内**生效：`view=client` 任何人都能显式要；
    `view=internal` 需要人批准权限，没有就按 `forbidden` 拒，不静默改口径。
    """
    if view is None or view == "":
        return VIEW_INTERNAL if identity.can(contract.SCOPE_APPROVE) else VIEW_CLIENT
    if view not in VIEWS:
        from ..service import ServiceError

        raise ServiceError(contract.ERROR_INVALID,
                           f"view must be one of {VIEWS}: {view!r}")
    if view == VIEW_INTERNAL and not identity.can(contract.SCOPE_APPROVE):
        from ..service import ServiceError

        raise ServiceError(contract.ERROR_FORBIDDEN, "完整视图需要人批准权限")
    return view


def is_internal(view: str) -> bool:
    return view == VIEW_INTERNAL


__all__ = [
    "INTERNAL_ONLY_FIELDS", "Ownership", "VIEWS", "VIEW_CLIENT", "VIEW_INTERNAL",
    "company_of", "is_internal", "ownership_of", "require_visible", "resolve_view",
    "visible_to",
]
