"""接口契约：对外契约的唯一事实源。

为什么先做这一层：现在对外有三套入口（HTTP / 命令行 / Web 控制台），
语义各说各话——怎么等结果、挂起等人审批时怎么办、错误怎么表达，
每个接入方都得自己读文档拼请求、自己写状态机。

这份文件把「请求长什么样、响应长什么样、出错长什么样、事件长什么样」
写成一份**类型化的**定义，然后：

- HTTP 层按它暴露接口；
- 对外 SDK 按它实现客户端；
- Web 控制台按它调用（薄 JS 客户端，不再自己拼 URL 与字段）。

一条契约、三处消费，语义就不会漂移。版本号写在 CONTRACT_VERSION：
接口演进时改这里，接入方能一眼看出自己在用哪一版。

状态词表按「主人看到什么」来定，不按「代码里走到哪一步」来定。
一份工作从头到尾只有这么几种处境（v2 起）：

    running ──► awaiting_acceptance ──(人确认)──► accepted
        │
        ├────► awaiting_user        （要人拍板或给信息）
        ├────► waiting_approval ──(人给了结论)──► running
        ├────► paused_budget        （额度到线，停下等人放行）
        ├────► unverified           （动作已发出，但结果没法核实）
        ├────► stopped              （主人叫停）
        └────► failed               （接口或工具失败）

三处必须是一个意思：页面、HTTP、SDK。状态词只在这里定义一次。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# 契约版本。接口不兼容变更时递增。
CONTRACT_VERSION = "v2"

# --------------------------------------------------------------------------
# 运行状态
# --------------------------------------------------------------------------

# 每个状态都是一句「主人能听懂的话」：
# 正在做什么 / 在等谁 / 为什么停 / 做到哪一步了。

STATUS_RUNNING = "running"  # 进行中：正在执行
STATUS_STOPPING = "stopping"  # 正在停止：主人叫停了，正在收尾
STATUS_WAITING_APPROVAL = "waiting_approval"  # 等待你处理：工具动作要你批
STATUS_AWAITING_USER = "awaiting_user"  # 等待你处理：模型要你拍板或给信息
STATUS_PAUSED_BUDGET = "paused_budget"  # 已暂停：额度不足
STATUS_UNVERIFIED = "unverified"  # 结果待核实：动作发出去了，结果没法确认
STATUS_AWAITING_ACCEPTANCE = "awaiting_acceptance"  # 完成待验收
STATUS_ACCEPTED = "accepted"  # 已验收
STATUS_FAILED = "failed"  # 执行失败：接口或工具出错
STATUS_STOPPED = "stopped"  # 已停止：主人叫停的

STATUSES = (
    STATUS_RUNNING,
    STATUS_STOPPING,
    STATUS_WAITING_APPROVAL,
    STATUS_AWAITING_USER,
    STATUS_PAUSED_BUDGET,
    STATUS_UNVERIFIED,
    STATUS_AWAITING_ACCEPTANCE,
    STATUS_ACCEPTED,
    STATUS_FAILED,
    STATUS_STOPPED,
)

# 终态：这一轮不会再自己往前走了（要么做完了，要么得人出手）。
#
# 注意 waiting_approval **不算**终态：它挂着等人批，批完还能从断点接着跑；
# awaiting_user 算终态：它要的是人给一句话，不是人点一下批。
TERMINAL_STATUSES = frozenset(
    {
        STATUS_AWAITING_USER,
        STATUS_PAUSED_BUDGET,
        STATUS_UNVERIFIED,
        STATUS_AWAITING_ACCEPTANCE,
        STATUS_ACCEPTED,
        STATUS_FAILED,
        STATUS_STOPPED,
    }
)

# 「等人出手」的两种等待：等一个批（可续跑），等一句话（要新指令）。
WAITING_STATUSES = frozenset({STATUS_WAITING_APPROVAL, STATUS_AWAITING_USER})

# 状态的人话标签：页面、SDK、日志、报错文案统一用这套说法。
STATUS_LABELS = {
    STATUS_RUNNING: "进行中",
    STATUS_STOPPING: "正在停止",
    STATUS_WAITING_APPROVAL: "等待你处理",
    STATUS_AWAITING_USER: "等待你处理",
    STATUS_PAUSED_BUDGET: "已暂停：额度不足",
    STATUS_UNVERIFIED: "结果待核实",
    STATUS_AWAITING_ACCEPTANCE: "完成待验收",
    STATUS_ACCEPTED: "已验收",
    STATUS_FAILED: "执行失败",
    STATUS_STOPPED: "已停止",
}


# 对话轮（聊天）的状态标签：状态码还是同一套，但说的是聊天里的话。
#
# 为什么单独一套：聊天里没有"交付物""验收"这回事——
# 对方问的是一句话，回一句就是回完了；用任务那套"结果待核实"会让人以为
# 还要去验收什么。
CONVERSATION_STATUS_LABELS = {
    STATUS_RUNNING: "回复中",
    STATUS_STOPPING: "正在停止",
    STATUS_WAITING_APPROVAL: "等你批一下",
    STATUS_AWAITING_USER: "等你回话",
    STATUS_PAUSED_BUDGET: "已暂停：额度不足",
    STATUS_UNVERIFIED: "已回复",
    STATUS_AWAITING_ACCEPTANCE: "已回复",
    STATUS_ACCEPTED: "已回复",
    STATUS_FAILED: "没答完",
    STATUS_STOPPED: "已停止",
}


def status_label(status: str, conversation: bool = False) -> str:
    """状态的人话标签。认不出来的状态原样返回（不猜）。

    `conversation=True` 时用聊天那套说法（"已回复"而不是"结果待核实"）。
    """
    if conversation:
        return CONVERSATION_STATUS_LABELS.get(str(status), str(status))
    return STATUS_LABELS.get(str(status), str(status))


def is_terminal(status: str) -> bool:
    """这个状态是不是终态（不会再自己往前走了）。"""
    return str(status) in TERMINAL_STATUSES

# --------------------------------------------------------------------------
# 权限范围（scopes）
# --------------------------------------------------------------------------

SCOPE_RUN = "run"  # 提交任务、恢复任务
SCOPE_READ = "read"  # 看线程、对话、用量、事件
SCOPE_APPROVE = "approve"  # 给审批结论
SCOPE_MANAGE_CREDENTIALS = "manage_credentials"  # 登记/清除接入信息（API Key）
SCOPE_MANAGE_TOKENS = "manage_tokens"  # 签发/吊销访问令牌、看令牌台账
SCOPE_MANAGE_CONSTITUTION = "manage_constitution"  # 提议/确认写入 L0 宪法条款
SCOPE_MANAGE_TENANTS = "manage_tenants"  # 新建/停用/启用租户、绑预算档案
SCOPE_MANAGE_OPS = "manage_ops"  # 备份/恢复、限流账本重置（运维级动作）

SCOPES = (
    SCOPE_RUN,
    SCOPE_READ,
    SCOPE_APPROVE,
    SCOPE_MANAGE_CREDENTIALS,
    SCOPE_MANAGE_TOKENS,
    SCOPE_MANAGE_CONSTITUTION,
    SCOPE_MANAGE_TENANTS,
    SCOPE_MANAGE_OPS,
)

# --------------------------------------------------------------------------
# 错误码
# --------------------------------------------------------------------------

ERROR_UNAUTHENTICATED = "unauthenticated"  # 没带令牌 / 令牌不对
ERROR_FORBIDDEN = "forbidden"  # 令牌有效但没这个权限
ERROR_NOT_FOUND = "not_found"  # 不存在，或不属于你（不区分，避免泄露存在性）
ERROR_CONFLICT = "conflict"  # 状态冲突（比如任务已在运行）
ERROR_NEEDS_APPROVAL = "needs_approval"  # 还有事项等着人批
ERROR_INVALID = "invalid_request"  # 参数不对
ERROR_UPSTREAM = "upstream_error"  # 模型或外部服务出错
ERROR_RATE_LIMITED = "rate_limited"  # 花费超上限，本轮不再调用模型
ERROR_BUDGET_EXHAUSTED = "budget_exhausted"  # 这一轮任务自己的预算用尽，到线即停

# 错误码 → HTTP 状态码
ERROR_STATUS = {
    "task_invalid": 422,
    "task_storage_unavailable": 503,
    ERROR_UNAUTHENTICATED: 401,
    ERROR_FORBIDDEN: 403,
    ERROR_NOT_FOUND: 404,
    ERROR_CONFLICT: 409,
    ERROR_NEEDS_APPROVAL: 409,
    ERROR_INVALID: 400,
    ERROR_UPSTREAM: 502,
    ERROR_RATE_LIMITED: 429,
}

# --------------------------------------------------------------------------
# 事件类型
# --------------------------------------------------------------------------

EVENT_RUN_STARTED = "run.started"
EVENT_RUN_STATE = "run.state"  # 状态快照更新
EVENT_RUN_APPROVAL = "run.approval"  # 挂在等人审批上
EVENT_RUN_DONE = "run.done"
EVENT_RUN_FAILED = "run.failed"
EVENT_RUN_IDLE = "run.idle"  # 长时间没变化，连接保持
EVENT_TRACE = "trace"  # trace 事件流

EVENT_TYPES = (
    EVENT_RUN_STARTED,
    EVENT_RUN_STATE,
    EVENT_RUN_APPROVAL,
    EVENT_RUN_DONE,
    EVENT_RUN_FAILED,
    EVENT_RUN_IDLE,
    EVENT_TRACE,
)


# --------------------------------------------------------------------------
# 请求 / 响应模型
# --------------------------------------------------------------------------


class GapSpec(BaseModel):
    """一条补齐：缺的是什么、补的是什么、依据是什么。

    核心层只守**一条领域无关的纪律**：补齐必须有依据——
    没有依据的"补"就是替主人做方向决定，提交前就拒。
    某一领域还要更严（比如只许补事实性缺口、类别有白名单），
    由那一层自己的契约把关（核心不认识领域）。
    """

    kind: str = Field(min_length=1)  # 缺口类别（具体允许哪些，由那一层定义）
    missing: str = Field(min_length=1)  # 缺的是什么
    filled: str = Field(min_length=1)  # 补的是什么
    basis: str = Field(min_length=1)  # 依据（来源）


class RunRequest(BaseModel):
    """提交一个任务。"""

    task: str = Field(min_length=1)
    thread_id: str | None = None
    profile: str | None = None
    dry: bool = False  # 用离线假模型跑，不联网不花钱，用于演示与自检
    model: str | None = None  # 钉死模型键（网页上选的），不给就按载荷自动路由
    tools: bool = True  # 是否允许 Agent 调工具；纯聊天关掉
    # 具名工具集：这一轮绑哪一套工具（如"只读联网"）。不给就是默认全套。
    # 名字会记进运行凭据，续跑按原样还原——同一轮次不换条件。
    tool_set: str = ""
    # 场景（作用域）名：一份配置决定这一轮能用哪些能力。
    # 不给就是默认场景（不额外收放）。场景名会记进运行凭据，续跑不换场景。
    scenario: str | None = None
    # --- 数字分身的两条通道（阶段 6） --------------------------------
    # 原话：主人的话，逐字。给了它，任务描述走这条通道，不靠"整理过的需求"。
    request_text: str = ""
    # 补齐：只许补事实性缺口，每条都要有依据。
    gaps: list[GapSpec] = Field(default_factory=list)
    # 原话来源（谁说的、什么时候说的）——写进口径文件，便于回查。
    request_source: str = ""
    # 项目编号：这个任务在哪个项目目录里干活。
    # 给了就把这条对话绑到这个项目上（首次绑定后不再改）。
    project_id: str = ""
    # 这一轮是**对话**（工作台/客户侧聊天），不是派下来的任务。
    # 口径不同：不套用"目标达成才算做完"，不主动汇报任务账本，寒暄就简短回应。
    # 缺了它，一句"hello"会被答成一份带验收数字的项目状态汇报。
    conversation: bool = False
    # 这一轮带上了哪些附件（项目内相对路径）。
    #
    # 口径（契约 v36 第 36.4 条）：**附件清单给模型看，不给人看**——
    # 主人自己那条气泡里显示的是附件本身（小图／文件牌），
    # 不是那句"对方随这条消息附上了这些文件……"。
    attachments: list[str] = Field(default_factory=list)


class RunResponse(BaseModel):
    """一次运行的当前状态。

    v1 里 run_id 与 thread_id 是同一个值：一个对话就是一条线，
    后续所有接口都用它当句柄。
    """

    run_id: str
    thread_id: str
    status: str
    answer: str | None = None
    error: str | None = None
    # 人话标签（页面直接显示，不用自己翻译状态词）。
    status_label: str = ""
    # 一句话说清「为什么是这个状态」（缺什么、卡在哪、要不要人出手）。
    detail: str = ""
    # 工作目录的告知（所有者 2026-12-17 裁决二）：没绑目录或目录不在盘上时，
    # 说清「产物先落在默认目录 …，随时可以迁过去」——**告知但不挡路**。
    workspace_note: str = ""
    contract_version: str = CONTRACT_VERSION


class FileChangeView(BaseModel):
    """一次写文件会改什么（契约 v41 第四十一节）。

    **为什么要有它**：写文件本来就要人点头，但只写一句"写入文件：xxx"，
    主人点头时看不见到底要改什么。这里把**改哪个文件、改成什么样**摆出来。

    - `path`：**项目内相对路径**（项目外的路径不给差异）；
    - `kind`：新建／修改／无变化；
    - `diff`：逐行差异正文（统一 diff 格式）；
    - `note`：给主人看的一句话（例如"二进制文件，不展示逐行差异"）。
    """

    path: str
    kind: str = ""
    diff: str = ""
    added: int = 0
    removed: int = 0
    truncated: bool = False
    note: str = ""


class ApprovalItemView(BaseModel):
    """待批清单里的一项（对应一次工具调用）。"""

    call_id: str
    tool: str
    summary: str
    reason: str
    grant: str = ""
    decision: str = ""  # approve / reject，空 = 还没批
    #: 这一项要改的文件与差异（契约 v41 第四十一节）。
    #: 只给写文件那一类动作；给不出差异时是空的（界面照旧只显示那句说明）。
    file_change: FileChangeView | None = None


class ApprovalOptionView(BaseModel):
    """待批的一项可选处置（契约 v25：待批要给选项，让主人点选）。"""

    key: str
    label: str
    hint: str = ""
    decision: Literal["approve", "reject"] = "approve"
    #: 这一项是不是"记住的习惯"那一项（排在最前的那一项）。
    remember: bool = False
    recommended: bool = False


class ApprovalView(BaseModel):
    """一条待批请求（一轮里所有需要审批的调用合成一条）。"""

    id: str
    thread_id: str
    created_at: str = ""
    decided_at: str = ""
    consumed: bool = False
    items: list[ApprovalItemView] = Field(default_factory=list)
    #: 这条待批给主人哪些可点的选项（后台派生，界面照着摆按钮）。
    options: list[ApprovalOptionView] = Field(default_factory=list)
    #: 这一类动作（用于记习惯）。
    category: str = ""
    #: 这一类动作的中文名（界面直接显示，主人不用猜"这一类"是哪一类）。
    category_label: str = ""
    #: 主人已经记住「以后不问」的类别（契约 v32 第 32.1 条：界面据此说明状态）。
    standing: list[str] = Field(default_factory=list)
    #: 已经记住免审的类别的**中文名**（界面照着显示，不给主人看内部代号）。
    standing_labels: list[str] = Field(default_factory=list)


class ApprovalDecisionRequest(BaseModel):
    """给一条申请下结论。"""

    decision: Literal["approve", "reject"]
    call_ids: list[str] | None = None  # 只针对某几笔；不给则整条一个结论
    #: 主人点的是哪个选项（后台据此翻译成结论并记下习惯）。
    option_key: str | None = None


class ThreadSummary(BaseModel):
    """线程列表里的一项。"""

    thread_id: str
    checkpoints: int = 0
    last_ts: str = ""
    last_checkpoint_id: str = ""
    # 这一项现在什么处境（页面据此在列表上显示「进行中」「等待你处理」等，
    # 并统计「待我处理」有几件）。跟 run 的状态是同一套词。
    status: str = ""
    status_label: str = ""
    detail: str = ""
    # 这一项是做什么的（一句话，来自主人那条指令）
    task: str = ""


class MessageView(BaseModel):
    """一条消息（对话视图）。"""

    type: str = "unknown"
    content: str = ""
    truncated: bool = False
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    name: str | None = None
    tool_call_id: str | None = None
    #: 这一条是哪个模型写的（契约 v30 第 30.6 节）。
    #: 界面上跟在回复下面显示，让主人知道这句话是谁说的。
    model: str = ""
    #: 这一条用了几秒（从模型开始答到答完）。
    #: 没有这个数就不显示——**不猜**。
    elapsed_seconds: float = 0.0
    #: 主人这条消息带的附件（项目内相对路径，契约 v36 第 36.4 条）。
    #: 界面上据此把附件显示成小图／文件牌；没有这个字段，
    #: 附件清单会随消息落盘却带不出来——气泡里就只剩一句没头没尾的话。
    attachments: list[str] = Field(default_factory=list)


class ThreadState(BaseModel):
    """一个线程的当前状态快照。"""

    thread_id: str
    exists: bool = False
    task: str = ""
    step: int = 0
    tool_rounds: int = 0
    # 本轮（主人这一条指令）内的工具轮次 + 额度
    turn_rounds: int = 0
    turn_total_rounds: int = 0
    auto_continues: int = 0
    segments: int = 0
    # 上限：**0 表示不设限**（契约 v38 第三十八节；默认不设限）。
    tool_cap: int = 0
    turn_round_cap: int = 0
    # 这一轮是不是停在"要人来拍板"上（页面据此提示主人回话）
    needs_human: bool = False
    done: bool = False
    # 这一轮的处境（状态词 + 人话标签 + 一句话说明）。
    # 页面直接显示，不用自己翻译，也不用从 done/needs_human 猜。
    status: str = ""
    status_label: str = ""
    detail: str = ""
    checkpoint_id: str = ""
    updated_at: str = ""
    # 这一轮是什么时候开始的（页面据此显示「已用时」）
    started_at: str = ""
    # 目标自检的结论（页面据此显示「验证情况」；认不出来就是「未确认」）
    verify_note: str = ""
    # 这一轮在等什么（人话，进「仍需注意」）
    awaiting_note: str = ""
    # 停下来时的补充说明（人话，进「仍需注意」）
    stop_note: str = ""
    payload_report: dict[str, Any] = Field(default_factory=dict)
    node_usage: dict[str, Any] = Field(default_factory=dict)
    messages: list[MessageView] = Field(default_factory=list)


class UsageView(BaseModel):
    """用量与成本（按租户分账）。"""

    tenant: str = ""
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    cache_hit_rate: float = 0.0
    cost_cny: float = 0.0
    by_node: dict[str, Any] = Field(default_factory=dict)
    # 任务级预算闸门：这一轮任务自己花了多少、离闸门还有多远
    task_budget: dict[str, Any] | None = None
    # 全局累计（只有带管理权限的调用方才看得到）
    global_totals: dict[str, Any] | None = None


class CredentialRequest(BaseModel):
    """登记接入信息（API Key / base_url）。"""

    provider: str = Field(min_length=1)
    api_key: str | None = None
    base_url: str | None = None
    persist: bool = False  # 勾了才写进 .env，默认只存内存


class CredentialState(BaseModel):
    """接入信息的状态：只有"有没有配"和掩码，没有明文。"""

    provider: str
    has_key: bool = False
    masked_key: str = ""
    base_url: str = ""
    source: str = "none"
    api_key_env: str = ""
    runtime_override: bool = False
    persisted_to: str = ""


class ModelTestRequest(BaseModel):
    """连通性测试：验证"地址 + 密钥 + 模型名"三件事是否真的通。"""

    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    api_key: str | None = None
    base_url: str | None = None


class ProviderTestRequest(BaseModel):
    """服务来源级连通性测试：只验"地址 + 密钥"，不涉及具体模型。

    与 `ModelTestRequest` 的分工：来源位管"这个服务通不通"，
    模型位管"这个模型能不能用"。
    """

    provider: str = Field(min_length=1)
    api_key: str | None = None
    base_url: str | None = None


class ProviderTestResult(BaseModel):
    """来源级连通性测试的结果。"""

    ok: bool = False
    latency_ms: int = 0
    base_url: str = ""
    models: list[str] = []
    error: str = ""


class ModelRegisterRequest(BaseModel):
    """在已配置的服务来源下登记一个模型：只填模型名，不重复填地址与密钥。"""

    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)


class PreAuthRequest(BaseModel):
    """登记一条预授权。

    **四项缺一不可**：范围、期限、预算、来源。少记一项，事后就少一样能对账的东西。
    预算至少要有一项上限（次数或金额）——不限预算的授权等于没有预算。

    这里**不做**长度校验：缺项由业务层拒，并给出说人话的理由
    （"缺来源：这份授权从哪来，得写清楚"），比框架的字段校验好懂。
    """

    scope: list[str] = Field(default_factory=list)  # 这次授权管哪些动作（动作名由各领域自己定义）
    expires_at: str = ""  # 期限：到什么时候为止
    source: str = ""  # 来源：这份授权从哪来
    max_calls: int = 0  # 最多做几次（0 = 不限这一项）
    max_cost_cny: float = 0.0  # 最多花多少（0 = 不限这一项）
    granted_by: str = ""  # 谁给的
    note: str = ""


class PreAuthView(BaseModel):
    """一条预授权的对外视图。"""

    id: str
    scope: list[str] = Field(default_factory=list)
    expires_at: str = ""
    max_calls: int = 0
    max_cost_cny: float = 0.0
    source: str = ""
    granted_by: str = ""
    note: str = ""
    created_at: str = ""
    revoked: bool = False
    revoked_at: str = ""
    revoked_reason: str = ""
    calls_used: int = 0
    cost_used_cny: float = 0.0
    active: bool = True
    expired: bool = False
    calls_left: int = -1
    cost_left_cny: float = -1.0


class TokenIssueRequest(BaseModel):
    """签发一把访问令牌。

    令牌只对签发它的那个租户有效；明文只在签发这一次返回，之后查不出来。
    """

    principal: str = ""  # 这把令牌代表谁（默认 svc）
    scopes: list[str] = Field(default_factory=list)  # 留空 = 继承租户的权限范围
    label: str = ""  # 用途标注（如「调度器」「控制台」）
    ttl_days: int | None = 30  # 有效期（天）；0 = 永不过期
    expires_at: str = ""  # 绝对过期时间（给了就以它为准）


class TokenView(BaseModel):
    """一把令牌的对外视图：只有元信息与掩码，没有明文。"""

    id: str
    tenant: str = ""
    principal: str = ""
    scopes: list[str] = Field(default_factory=list)
    label: str = ""
    created_at: str = ""
    expires_at: str = ""
    revoked_at: str = ""
    last_used_at: str = ""
    status: str = "active"  # active / expired / revoked
    masked: str = ""


class TokenIssued(BaseModel):
    """签发结果：`secret` 是明文，只在这一条响应里出现一次。"""

    token: TokenView
    secret: str = ""


class ConstraintView(BaseModel):
    """用户约束台账里的一条。"""

    id: str
    text: str
    source: str = ""
    fingerprint: str = ""
    status: str = ""
    active: bool = True
    created: str = ""
    replaces: str = ""  # 这条是撤销哪一条的记录


class ConstitutionProposalRequest(BaseModel):
    """提议一条宪法条款（只是提议，不会直接写进宪法）。"""

    text: str = Field(min_length=1)
    source: str = "人工提议"
    title: str = ""


class ConstitutionProposalView(BaseModel):
    """一条宪法条款提议。"""

    id: str
    title: str = ""
    text: str = ""
    source: str = ""
    by: str = ""
    status: str = "待确认"
    created: str = ""
    applied_clause: str = ""  # 写进宪法后的条款号
    snapshot: str = ""  # 改动前旧版快照路径
    applied_at: str = ""


class ConstitutionView(BaseModel):
    """当前宪法全文 + 生效中的提议状态。"""

    text: str = ""
    clauses: int = 0


class TenantCreateRequest(BaseModel):
    """新建一个租户。"""

    tenant_id: str = Field(min_length=1)
    name: str = ""
    home: str = ""
    scopes: list[str] = Field(default_factory=list)
    tokens: list[dict[str, Any]] = Field(default_factory=list)  # 只写环境变量名
    budget_profile: str = ""


class TenantUpdateRequest(BaseModel):
    """改一个租户的定义（只改给定的字段）。"""

    name: str | None = None
    scopes: list[str] | None = None
    budget_profile: str | None = None


class TenantView(BaseModel):
    """一个租户的对外视图（令牌只有环境变量名，没有值）。"""

    id: str
    name: str = ""
    scopes: list[str] = Field(default_factory=list)
    tokens: list[dict[str, Any]] = Field(default_factory=list)
    budget_profile: str = ""
    disabled: bool = False
    home: str = ""


class ProjectCreateRequest(BaseModel):
    """新建一个项目（名字 + 一段本地目录）。"""

    name: str = Field(min_length=1)
    root: str = Field(min_length=1)
    note: str = ""


class ProjectPickRequest(BaseModel):
    """调起系统目录选择框：起点目录（可选）。"""

    path: str = ""


class ProjectBindFolderRequest(BaseModel):
    """给项目换/绑一个本机目录（用户想换位置时用，一个项目只有一个目录）。"""

    path: str = Field(min_length=1)
    #: 顺带把原工作目录里的东西**搬**进新目录（搬，不是复制；同名不覆盖）。
    migrate: bool = True


class ProjectFolderBoundView(BaseModel):
    """换目录的结果：项目视图 + 搬过去的项 + 跳过的同名项 + 一句人话。"""

    project: ProjectView
    migrated: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    note: str = ""


class ProjectView(BaseModel):
    """一个项目的对外视图。"""

    id: str
    name: str = ""
    root: str = ""
    created_at: str = ""
    note: str = ""
    threads: int = 0


class DirEntryView(BaseModel):
    """目录里的一项（给"选本地目录"用）。"""

    name: str
    path: str
    is_dir: bool = True


class AuditEntry(BaseModel):
    """一条审计流水：谁、何时、做了什么、结果。"""

    ts: str = ""
    event: str = ""
    actor: str = ""
    result: str = ""
    detail: dict[str, Any] = Field(default_factory=dict)


class AuditSummary(BaseModel):
    """审计概览。"""

    total: int = 0
    events: dict[str, int] = Field(default_factory=dict)
    latest: dict[str, str] = Field(default_factory=dict)


class SecretFinding(BaseModel):
    """体检命中的一处疑似明文密钥（只给位置与掩码，不给原文）。"""

    file: str = ""
    line: int = 0
    kind: str = ""
    masked: str = ""


class SecretScanReport(BaseModel):
    """脱敏体检报告。"""

    scanned_files: int = 0
    findings: list[SecretFinding] = Field(default_factory=list)
    clean: bool = True


class Event(BaseModel):
    """统一事件流里的一条事件。"""

    type: str
    ts: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


# --------------------------------------------------------------------------
# 生产化运维：健康检查 / 限流 / 备份恢复
# --------------------------------------------------------------------------


class HealthView(BaseModel):
    """健康检查结果。

    两种口径分开报，别混成一个 `ok`：
    - **存活**（live）：进程还在不在——不碰任何外部依赖，挂了就是挂了；
    - **就绪**（ready）：能不能接活——依赖是不是都可用。

    不含任何租户信息：这是给负载均衡看的，不是给某个租户看的。
    """

    live: bool = True
    ready: bool = True
    contract_version: str = CONTRACT_VERSION
    uptime_seconds: float = 0.0
    checks: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""


class RateLimitView(BaseModel):
    """限流状态：窗口内花了多少、上限多少、还剩多少。"""

    enabled: bool = False
    window_hours: float = 24.0
    max_cost_cny: float = 0.0
    cost_cny: float = 0.0
    calls: int = 0
    remaining_cny: float | None = None
    exceeded: bool = False
    reason: str = ""


class BackupView(BaseModel):
    """一份备份的对外视图。"""

    name: str
    created_at: str = ""
    file_count: int = 0
    size: int = 0
    path: str = ""


class BackupManifestView(BaseModel):
    """备份清单：文件路径、大小、sha256。"""

    backup_version: int = 1
    created_at: str = ""
    file_count: int = 0
    total_bytes: int = 0
    files: list[dict[str, Any]] = Field(default_factory=list)


class RestoreRequest(BaseModel):
    """恢复一份备份。

    `force` = 确认覆盖目标目录里已有的数据。不给就不覆盖——
    恢复是破坏性动作，静默覆盖等于把用户的数据悄悄换掉。
    """

    name: str = Field(min_length=1)
    force: bool = False


class RestoreResultView(BaseModel):
    """恢复结果：恢复了哪些文件、校验过没有。"""

    name: str
    home: str = ""
    restored: int = 0
    files: list[str] = Field(default_factory=list)
    verified: bool = True


# --------------------------------------------------------------------------
# 评测对外视图
# --------------------------------------------------------------------------


class EvalSampleView(BaseModel):
    """评测样本库里的一条样本。"""

    case_id: str
    title: str = ""
    source: str = ""  # synthetic（合成）/ real（人工入库）/ auto（自动收录）
    status: str = ""  # 空 = 按够格判据自动判定；active / retired = 人工判定
    qualified: bool = True  # 这条样本计不计入统计
    reason: str = ""  # 不够格的话，说清为什么
    messages: int = 0
    facts: int = 0


class EvalSamplesView(BaseModel):
    """样本库现状：有多少条、分别来自哪里、哪些没计入统计。"""

    total: int = 0
    by_source: dict[str, int] = Field(default_factory=dict)
    items: list[EvalSampleView] = Field(default_factory=list)


class EvalCaseResultView(BaseModel):
    """一个样本跑完之后的判定结果。"""

    case_id: str
    title: str = ""
    source: str = ""
    level: str = ""
    passed: bool = False
    before_tokens: int = 0
    after_tokens: int = 0
    ratio: float = 0.0
    visible_ratio: float = 1.0
    survived_ratio: float = 1.0
    violations: list[str] = Field(default_factory=list)


class EvalExcludedView(BaseModel):
    """一条没计入统计的样本（不够格或已人工降级）。"""

    case_id: str = ""
    title: str = ""
    source: str = ""
    reason: str = ""


class EvalReportView(BaseModel):
    """评测报告。

    口径与命令行出的那份报告一致：红线是硬门槛，可见性只报告不设闸。
    """

    profile: str = ""
    passed: bool = False
    total_cases: int = 0
    failed_cases: int = 0
    visible_ratio: float = 1.0
    survived_ratio: float = 1.0
    archive_ok: bool = True
    by_source: dict[str, int] = Field(default_factory=dict)
    cases: list[EvalCaseResultView] = Field(default_factory=list)
    excluded: list[EvalExcludedView] = Field(default_factory=list)
    promote_items: list[dict[str, Any]] = Field(default_factory=list)


class EvalCollectRequest(BaseModel):
    """触发一次自动收录。

    `thread_ids` 留空 = 收本租户状态库里的全部对话。
    """

    thread_ids: list[str] = Field(default_factory=list)


class EvalCollectView(BaseModel):
    """一次自动收录的结果。

    - `collected`：收下了哪些样本；
    - `skipped`：哪些没收、以及为什么没收（业务说法）；
    - `duplicated`：已经有人工入库样本、自动收录跳过的。
    """

    collected: list[str] = Field(default_factory=list)
    skipped: list[dict[str, Any]] = Field(default_factory=list)
    duplicated: list[str] = Field(default_factory=list)
    total: int = 0


class EvalCycleStatusView(BaseModel):
    """评测周期现状：该跑一轮了吗，为什么。

    - `due`：到点没到点（到点就该跑一轮评测）
    - `reasons`：人话理由，说清凭什么该跑 / 不该跑
    - `new_samples`：又攒了多少条够格的真实样本
    - `sample_count` / `real_count`：样本库现在有多少条、够格的真实对话一共多少条
    - `pending`：够格但还没收进样本库的对话数（跑一轮之前会自动收录）
    - `trigger_new_samples` / `interval_days`：触发条件（阈值来自配置）
    """

    due: bool = False
    reasons: list[str] = Field(default_factory=list)
    new_samples: int = 0
    days_since_last: float | None = None
    sample_count: int = 0
    # `real_count`：够格的真实对话总数（已入库的 + 状态库里还没收的）
    real_count: int = 0
    # `pending`：够格但还没收进样本库的对话数（跑一轮之前会自动收录）
    pending: int = 0
    trigger_new_samples: int = 0
    interval_days: int = 0
    last_run_at: str = ""


class EvalCycleRunRequest(BaseModel):
    """跑一轮评测。

    - `force`：没到点也跑（默认不到点就跳过）
    - `baseline`：与指定的基线文件对照；红线层面的倒退判失败
    """

    force: bool = False
    baseline: str = ""


class EvalCycleRunView(BaseModel):
    """跑一轮评测的结果。

    - `skipped`：没到点，被跳过了（这时 `report` 为空）
    - `report`：这一轮的评测报告
    - `regressions`：与基线对照出来的红线退化（为空即没有退化）
    - `notes`：只报告不设闸的提示
    """

    ran: bool = False
    skipped: bool = False
    passed: bool = True
    report: EvalReportView | None = None
    regressions: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    last_run_at: str = ""


class ErrorResponse(BaseModel):
    """统一的错误体。"""

    error: str  # 错误码
    message: str = ""
    contract_version: str = CONTRACT_VERSION


def error_body(code: str, message: str = "") -> dict[str, Any]:
    """统一的错误体（给 HTTP 层与 SDK 用）。"""
    return {"error": code, "message": message, "contract_version": CONTRACT_VERSION}


def error_status(code: str) -> int:
    """错误码 → HTTP 状态码。"""
    return ERROR_STATUS.get(code, 400)
