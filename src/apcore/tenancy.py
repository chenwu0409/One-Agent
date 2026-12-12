"""租户与权限隔离：身份 → 边界 → 可见性。

为什么要有这一层：
今天这套是"一个人用一个进程"的设计——凭证进程级一份（按服务来源命名）、
状态一个库一个命名空间、审批清单一个全局文件、工具口径全局一份。
一旦有第二个主体，A 填的 Key 会被 B 用，A 的对话 B 能读走，
A 的审批结论 B 能顺着利用。

这一层解决三件事：

1. **身份**（谁在调）：令牌 → (租户, 主体, 权限范围)。
2. **边界**（互不串）：每个租户一份数据目录——状态库、记忆四层、审批清单、
   trace、归档、凭证各自分开，A 的数据物理上不在 B 的目录里。
3. **可见性**（谁能看到什么）：列表类接口只返回本租户的数据；
   跨租户访问一律 404（不区分"不存在"和"不归你"，避免泄露存在性）。

隔离靠**数据目录**保证，不靠进程：这样模型网关与观测仍可共享，
对外也是一个服务多租户。

租户定义在 `config/tenants.yaml`（唯一事实源），这里只做解析与判定。
"""
from __future__ import annotations

import contextvars
import hmac
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .settings import get_settings, load_tenants_config

# 默认租户：本地自用。它的数据目录就是原来的 .agent/（旧数据不迁移、不丢）。
DEFAULT_TENANT = "default"

# 谁能从本机直接调（不配令牌也行）。
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}

_current_tenant: contextvars.ContextVar[str] = contextvars.ContextVar(
    "apcore_tenant", default=DEFAULT_TENANT
)


@dataclass(frozen=True)
class TokenSpec:
    """一个访问令牌。

    令牌值只从环境变量读（`env: 名字`），不落在配置文件里——
    配置文件是纳管文件，令牌写进去就等于把钥匙挂在门上。
    """

    env: str
    principal: str = ""
    scopes: tuple[str, ...] = ()

    def value(self) -> str:
        return os.environ.get(self.env, "").strip()

    def with_scopes(self, default: tuple[str, ...]) -> "TokenSpec":
        return TokenSpec(
            env=self.env,
            principal=self.principal or self.env.lower(),
            scopes=self.scopes or default,
        )


@dataclass(frozen=True)
class DefaultAuthorization:
    """租户配置里写明的默认执行授权。

    客户安全的启动入口只认这一份配置：客户端不选模型、不选授权、不选演练开关，
    服务端从这里取。**没写就是没写**——启动入口明确拒绝，不降级、不临时挑一条既有授权。
    """

    preauth_id: str = ""
    model_key: str = ""
    dry: bool = False

    @property
    def configured(self) -> bool:
        return bool(self.preauth_id.strip())


@dataclass(frozen=True)
class Tenant:
    """一个租户：它的边界与口径。"""

    id: str
    name: str = ""
    home: Path = field(default_factory=Path)
    scopes: tuple[str, ...] = ()
    tokens: tuple[TokenSpec, ...] = ()
    sandbox: dict[str, Any] = field(default_factory=dict)
    budget_profile: str = ""
    # 这个租户是否必须带令牌才能访问。
    auth_required: bool = False
    # 租户被停用：所有令牌立刻失效，历史数据保留。
    disabled: bool = False
    # 所属企业（客户公司）：一个集团＝一个企业，其下多个分公司各占一个租户；
    # 留空表示这个租户自己就是一家独立企业。
    company: str = ""
    # 客户安全启动入口唯一可用的授权来源；缺它＝启动入口明确拒绝。
    default_authorization: DefaultAuthorization = field(default_factory=DefaultAuthorization)

    @property
    def label(self) -> str:
        return self.name or self.id


@dataclass(frozen=True)
class Identity:
    """一次调用的身份。"""

    tenant_id: str
    principal: str = ""
    scopes: frozenset[str] = frozenset()
    local: bool = False

    def can(self, scope: str) -> bool:
        return scope in self.scopes

    def as_dict(self) -> dict[str, Any]:
        return {
            "tenant": self.tenant_id,
            "principal": self.principal,
            "scopes": sorted(self.scopes),
            "local": self.local,
        }


class TenantError(RuntimeError):
    """租户相关的错误（鉴权失败 / 租户不存在）。"""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


# --------------------------------------------------------------------------
# 租户目录
# --------------------------------------------------------------------------


def _base_home() -> Path:
    """所有租户数据目录的根（默认租户自己就用它）。"""
    return get_settings().agent_home


def _resolve_home(tenant_id: str, raw: str) -> Path:
    if not raw:
        # 默认租户沿用原来的 .agent/，旧数据原地不动；
        # 其它租户落到 .agent/tenants/<id>/。
        if tenant_id == DEFAULT_TENANT:
            return _base_home()
        return _base_home() / "tenants" / tenant_id
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    return (get_settings().project_root / path).resolve()


def tenant_home(tenant_id: str | None = None) -> Path:
    """某个租户的数据目录（记忆四层 / 状态 / trace / 审批 / 归档都在这下面）。"""
    tid = tenant_id or current_tenant_id()
    try:
        tenant = load_tenants().get(tid)
    except Exception:  # noqa: BLE001 配置坏了也别让路径解析崩
        tenant = None
    if tenant is not None:
        return tenant.home
    if tid == DEFAULT_TENANT:
        return _base_home()
    return _resolve_home(tid, "")


def current_tenant_home() -> Path:
    """当前作用域的租户目录（settings 层用它解析路径）。"""
    return tenant_home()


def ensure_tenant_home(tenant_id: str | None = None) -> Path:
    """建好租户目录结构。"""
    from .memory import layers

    home = tenant_home(tenant_id)
    for sub in ("digest", "archive", "trace", "state"):
        (home / sub).mkdir(parents=True, exist_ok=True)
    # 记忆四层的文件（宪法 / 账本）也要在租户目录里备好
    layers.bootstrap_in(home)
    return home


# --------------------------------------------------------------------------
# 租户解析
# --------------------------------------------------------------------------


def _scopes_from(raw: Any, fallback: tuple[str, ...]) -> tuple[str, ...]:
    if isinstance(raw, list) and raw:
        return tuple(str(x) for x in raw)
    return fallback


def _default_authorization_from(raw: Any) -> DefaultAuthorization:
    """把租户配置里的 ``default_authorization`` 段读成默认授权。

    写错形状（不是映射、缺授权标识）一律当成**没写**：启动入口据此明确拒绝，
    不猜、不挑一条既有授权顶上。
    """
    if not isinstance(raw, dict):
        return DefaultAuthorization()
    return DefaultAuthorization(
        preauth_id=str(raw.get("preauth_id", "") or "").strip(),
        model_key=str(raw.get("model_key", "") or "").strip(),
        dry=bool(raw.get("dry", False)),
    )


def _merge_tenant_raw(
    static: dict[str, Any], overlay: dict[str, Any]
) -> dict[str, Any]:
    """叠加配置只覆盖它**真的写了东西**的字段。

    为什么绕这一圈：叠加配置里若写下一个空的 scopes 列表，
    旧口径会把它当成"没设"→回落到全局默认权限范围。
    于是"停用一个权限很窄的租户"反而把它的权限**放大**了
    （窄权限组 run/read 被改成 run/read/approve/manage_tenants）。

    这里的规矩：**空值 = 没写 = 不覆盖静态定义**；
    只有明确写了值才算覆盖（disabled 这种开关除外，它总有含义）。
    这样叠加配置只管它自己管的事，静态定义仍是权限范围的唯一事实源。
    """
    merged = dict(static)
    for key, value in overlay.items():
        if isinstance(value, (list, dict, str)):
            if value:  # 空 = 没写 = 不覆盖
                merged[key] = value
            continue
        merged[key] = value  # 布尔开关等，直接覆盖
    return merged


def static_tenants() -> dict[str, dict[str, Any]]:
    """静态定义里的租户表（`config/tenants.yaml`，人写、纳管）。

    这是租户权限范围的事实源；治理叠加配置只能覆盖它明确写了值的字段。
    """
    cfg = load_tenants_config() or {}
    raw = cfg.get("tenants", {}) or {}
    return {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)}


def load_tenants() -> dict[str, Tenant]:
    """读租户配置（静态定义 ＋ 治理叠加配置），解析成 Tenant 对象。

    静态定义在 `config/tenants.yaml`（人写、纳管）；
    叠加配置在数据目录（运行时治理动作：新建、停用、绑预算档案）。
    同名租户以叠加配置为准。
    """
    cfg = load_tenants_config()
    defaults = cfg.get("defaults", {}) or {}
    default_scopes = _scopes_from(defaults.get("scopes"), ())
    out: dict[str, Tenant] = {}

    # 静态定义
    static: dict[str, dict[str, Any]] = static_tenants()

    # 叠加配置（优先级更高）
    from . import tenant_admin

    overlay = tenant_admin.overlay_tenants()
    merged: dict[str, dict[str, Any]] = {}
    for tid in set(static) | set(overlay):
        # 叠加配置只覆盖它自己写了值的字段（见 _merge_tenant_raw）
        merged[tid] = _merge_tenant_raw(static.get(tid, {}), overlay.get(tid, {}))

    for tid, raw in merged.items():
        auth = raw.get("auth", {}) or {}
        # 租户自己的权限范围先定下来：令牌的范围不能比租户更宽
        scopes = _scopes_from(raw.get("scopes"), default_scopes)
        token_source = raw.get("tokens")
        if token_source is None:
            token_source = auth.get("tokens", []) or []
        tokens: list[TokenSpec] = []
        for spec in token_source:
            if not isinstance(spec, dict):
                continue
            env = str(spec.get("env", "")).strip()
            if not env:
                continue
            tokens.append(
                TokenSpec(
                    env=env,
                    principal=str(spec.get("principal", "")),
                    scopes=_scopes_from(spec.get("scopes"), scopes),
                )
            )
        out[str(tid)] = Tenant(
            id=str(tid),
            name=str(raw.get("name", "")),
            home=_resolve_home(str(tid), str(raw.get("home", ""))),
            scopes=scopes,
            tokens=tuple(tokens),
            sandbox=dict(raw.get("sandbox", {}) or {}),
            budget_profile=str(raw.get("budget_profile", "")),
            auth_required=bool(tokens) or bool(auth.get("required", False)),
            disabled=bool(raw.get("disabled", False)),
            company=str(raw.get("company", "")),
            default_authorization=_default_authorization_from(raw.get("default_authorization")),
        )
    if DEFAULT_TENANT not in out:
        # 没有显式配默认租户也能跑：本地自用默认免鉴权，但只允许本机访问。
        out[DEFAULT_TENANT] = Tenant(
            id=DEFAULT_TENANT,
            name="本机自用",
            home=_resolve_home(DEFAULT_TENANT, ""),
            scopes=default_scopes,
            tokens=(),
            sandbox={},
            budget_profile="",
            auth_required=False,
        )
    return out


def get_tenant(tenant_id: str) -> Tenant:
    tenants = load_tenants()
    tenant = tenants.get(tenant_id)
    if tenant is None:
        raise TenantError("not_found", f"租户不存在：{tenant_id}")
    return tenant


def list_tenants() -> list[Tenant]:
    return list(load_tenants().values())


# --------------------------------------------------------------------------
# 当前租户（请求作用域）
# --------------------------------------------------------------------------


def current_tenant_id() -> str:
    return _current_tenant.get()


def set_current_tenant(tenant_id: str) -> contextvars.Token:
    """把当前作用域切到某个租户（返回令牌，用于还原）。"""
    return _current_tenant.set(tenant_id)


def reset_current_tenant(token: contextvars.Token) -> None:
    _current_tenant.reset(token)


def tenant_scope(tenant_id: str):
    """上下文管理器：在作用域内把当前租户切过去。"""
    from contextlib import contextmanager

    @contextmanager
    def _scope():
        token = set_current_tenant(tenant_id)
        try:
            yield tenant_id
        finally:
            reset_current_tenant(token)

    return _scope()


def copy_context() -> contextvars.Context:
    """给新线程复制当前上下文（后台跑任务时要用）。"""
    return contextvars.copy_context()


# --------------------------------------------------------------------------
# 身份判定
# --------------------------------------------------------------------------


def _match_token(token: str) -> tuple[Tenant, TokenSpec] | None:
    """拿令牌去所有租户里找匹配的那一个。"""
    if not token:
        return None
    for tenant in load_tenants().values():
        for spec in tenant.tokens:
            expected = spec.value()
            if expected and hmac.compare_digest(expected, token):
                return tenant, spec
    return None


# 桌面应用启动后台时随进程传进来的一次性令牌。
# 它只对这一次运行有效（进程退出，令牌即失效），只接受本机访问。
LAUNCH_TOKEN_ENV = "AP_LAUNCH_TOKEN"
LAUNCH_TENANT_ENV = "AP_LAUNCH_TENANT"

# 一次性令牌拿到的权限范围：跑任务、看结果、给结论，外加"登记接入信息"。
# 登记接入信息（API Key）是**首启必需**：装完第一次打开，用户要能在界面里
# 填自己的模型接入信息，不依赖开发者机器上的 .env。
# 不含租户管理类操作（建租户、签令牌、改宪法等）——那些不是桌面用户该有的。
LAUNCH_SCOPES = ("read", "run", "approve", "manage_credentials")


def _match_launch_token(token: str, tenant_hint: str, local: bool) -> Identity | None:
    """桌面应用的一次性令牌。

    桌面主进程拉起后台时生成一枚令牌，通过环境变量交给后台；
    界面用它直接连上，用户不需要手抄令牌。令牌随进程消亡——
    后台一退出，令牌就没了，只对本机访问有效。
    """
    expected = (os.environ.get(LAUNCH_TOKEN_ENV) or "").strip()
    if not expected or not token or not local:
        return None
    if not hmac.compare_digest(expected, token):
        return None
    tenant_id = (os.environ.get(LAUNCH_TENANT_ENV) or tenant_hint or DEFAULT_TENANT).strip()
    tenant = load_tenants().get(tenant_id)
    if tenant is None or tenant.disabled:
        raise TenantError("unauthenticated", "令牌无效")
    if tenant_hint and tenant_hint != tenant_id:
        raise TenantError("forbidden", "令牌不能用于其它租户")
    return Identity(
        tenant_id=tenant_id,
        principal="desktop",
        scopes=frozenset(scope for scope in LAUNCH_SCOPES if scope in tenant.scopes),
        local=True,
    )


def authenticate(
    token: str = "",
    tenant_hint: str = "",
    remote_host: str = "",
) -> Identity:
    """判定一次调用的身份。

    token：来自 `Authorization: Bearer <token>`。
    tenant_hint：来自 `X-Ap-Tenant`，指明调用方想用哪个租户。
    remote_host：调用方地址，用来判断是不是本机访问。

    规则：
    - 带了令牌 → 令牌决定租户（令牌不能拿去用别的租户）。
    - 没带令牌 → 只有「不要求鉴权的租户」且「本机访问」才放行。
    """
    local = (remote_host or "").lower() in LOOPBACK_HOSTS
    tenants = load_tenants()

    if token:
        launched = _match_launch_token(token, tenant_hint, local)
        if launched is not None:
            return launched
        matched = _match_token(token)
        if matched is None:
            # 静态令牌没匹配上 → 看是不是平台自己签发的令牌（可吊销、可过期的那种）
            from . import tokens as tokens_mod

            found = tokens_mod.find_by_secret(token)
            if found is None:
                raise TenantError("unauthenticated", "令牌无效")
            tenant_id, record = found
            tenant = tenants.get(tenant_id)
            if tenant is None or tenant.disabled:
                raise TenantError("unauthenticated", "令牌无效")
            state = tokens_mod.status_of(record)
            if state == tokens_mod.STATUS_REVOKED:
                raise TenantError("unauthenticated", "令牌已吊销")
            if state == tokens_mod.STATUS_EXPIRED:
                raise TenantError("unauthenticated", "令牌已过期")
            if tenant_hint and tenant_hint != tenant_id:
                raise TenantError("forbidden", "令牌不能用于其它租户")
            tokens_mod.touch(tenant_id, str(record.get("id", "")))
            return Identity(
                tenant_id=tenant_id,
                principal=str(record.get("principal") or "svc"),
                scopes=frozenset(record.get("scopes") or tenant.scopes),
                local=local,
            )
        tenant, spec = matched
        if tenant.disabled:
            # 租户被停用：它名下所有令牌立刻失效
            raise TenantError("unauthenticated", "该租户已停用")
        if tenant_hint and tenant_hint != tenant.id:
            raise TenantError("forbidden", "令牌不能用于其它租户")
        return Identity(
            tenant_id=tenant.id,
            principal=spec.principal or spec.env.lower(),
            scopes=frozenset(spec.scopes or tenant.scopes),
            local=local,
        )

    # 没带令牌
    tid = tenant_hint or DEFAULT_TENANT
    tenant = tenants.get(tid)
    if tenant is None:
        raise TenantError("not_found", f"租户不存在：{tid}")
    if tenant.disabled:
        raise TenantError("unauthenticated", "该租户已停用")
    if tenant.auth_required:
        raise TenantError("unauthenticated", "该租户需要令牌才能访问")
    if not local:
        raise TenantError("unauthenticated", "未配置鉴权时只允许本机访问")
    return Identity(
        tenant_id=tenant.id,
        principal="local",
        scopes=frozenset(tenant.scopes),
        local=True,
    )


def require_scope(identity: Identity, scope: str) -> None:
    """没有这个权限就抛错（调用方转成 403）。"""
    if not identity.can(scope):
        raise TenantError("forbidden", f"缺少权限：{scope}")
