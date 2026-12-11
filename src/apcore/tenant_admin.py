"""租户治理：运行时的增删改、停用与预算绑定。

为什么要有这一层：
租户定义在 `config/tenants.yaml`（纳管文件，人写的），但运维动作
——"新建一个租户""这个租户先停用""把它绑到某个预算档案"——是**运行时的事**，
不该要求人去改纳管文件（那个文件带注释，机器改写会把注释弄丢）。

所以这里用一份**叠加配置**（overlay）承载运行时的租户治理状态：

    静态定义（config/tenants.yaml，人写、纳管）
        ＋ 叠加配置（<数据目录>/tenants.overlay.yaml，运行时可改）
        ＝ 运行时真正生效的租户表

口径：

1. **叠加优先**：同名租户以叠加配置为准；叠加里没有的静态租户照常生效。
2. **停用即失效**：租户被停用后，它名下所有令牌立刻失效——
   停用是"这个租户不再对外服务了"，不是"等它自然过期"。
3. **只停用、不删除**：停用的租户保留全部历史数据（对话、台账、审计），
   需要时能再启用。删掉的数据是再也查不回来的。
4. **预算档案可绑定**：租户可以指定用哪个预算档案（`config/budgets.yaml` 里的名字）。
5. **令牌仍然只从环境变量读**：叠加配置里也只写变量名，不写令牌值。

叠加配置落在数据目录（默认 `<数据目录>/tenants.overlay.yaml`），
可用环境变量 `AP_TENANTS_OVERLAY` 指到别处；它是运行产物，不入库。
静态定义仍在 `config/tenants.yaml`（入库、纳管）。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .settings import get_settings

# 叠加配置路径的环境变量（部署时可能想放到别处）
OVERLAY_ENV = "AP_TENANTS_OVERLAY"

# 叠加配置里一个租户可写的字段
TENANT_FIELDS = (
    "name",
    "home",
    "scopes",
    "tokens",
    "budget_profile",
    "disabled",
    "sandbox",
    "default_authorization",
)

_OVERLAY_HEADER = """# 租户治理叠加配置（运行时可改，不入库）
#
# 静态定义在 config/tenants.yaml（人写、纳管）；这里只放运行时的治理动作：
# 新建的租户、停用的租户、绑定的预算档案。叠加优先于静态定义。
#
# 口径：
#   - 令牌只写环境变量名（env:），值不落在这个文件里；
#   - 停用 = 该租户的所有令牌立刻失效；历史数据保留，可再启用；
#   - 删除 = 停用（不删数据）。
#
# 格式：
# tenants:
#   team-b:
#     name: B 组
#     home: .agent/tenants/team-b
#     scopes: [run, read]
#     tokens:
#       - env: TEAM_B_TOKEN
#         principal: svc-b
#     budget_profile: m27
#     disabled: false
"""


class TenantNotFound(ValueError):
    """租户不存在（静态定义与叠加配置里都没有）。

    单独一个类型，是为了让上层能区分"不存在"（404）
    和"请求本身不合法"（400）——凭空造一个租户是不能接受的。
    """


def _static_tenants() -> dict[str, dict[str, Any]]:
    """静态定义里的租户表（`config/tenants.yaml`）。

    跟解析层共用同一个来源，避免"治理层以为有、运行时以为没有"的分歧。
    """
    from .tenancy import static_tenants

    return static_tenants()


def overlay_path() -> Path:
    """叠加配置文件的路径。"""
    override = os.environ.get(OVERLAY_ENV, "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return get_settings().agent_home / "tenants.overlay.yaml"


def load_overlay() -> dict[str, Any]:
    """读叠加配置（没有就当空）。"""
    import yaml

    path = overlay_path()
    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def save_overlay(data: dict[str, Any]) -> Path:
    """写叠加配置（先写临时文件再替换，避免写一半被读到）。"""
    import yaml

    path = overlay_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    header = _OVERLAY_HEADER
    body = yaml.safe_dump(
        {"tenants": data.get("tenants", {})}, allow_unicode=True, sort_keys=False
    )
    tmp = path.with_suffix(".yaml.tmp")
    tmp.write_text(header + "\n" + body, encoding="utf-8")
    tmp.replace(path)
    return path


def overlay_tenants() -> dict[str, dict[str, Any]]:
    """叠加配置里的租户表。"""
    raw = load_overlay().get("tenants") or {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)}


# --------------------------------------------------------------------------
# 治理动作
# --------------------------------------------------------------------------


def create_tenant(
    tenant_id: str,
    *,
    name: str = "",
    home: str = "",
    scopes: list[str] | tuple[str, ...] = (),
    tokens: list[dict[str, Any]] | None = None,
    budget_profile: str = "",
    principal: str = "",
) -> dict[str, Any]:
    """新建一个租户（写进叠加配置）。

    令牌只登记环境变量名——值永远不落盘。
    """
    tid = (tenant_id or "").strip()
    if not tid:
        raise ValueError("租户号不能为空")
    data = load_overlay()
    tenants = data.setdefault("tenants", {})
    if tid in tenants:
        raise ValueError(f"租户已存在（叠加配置里）：{tid}")
    # 静态定义里有的同名租户：叠加配置优先（见模块口径），
    # 但只覆盖它明确写了值的字段，别把静态定义里的权限范围清空。

    token_specs: list[dict[str, Any]] = []
    for spec in tokens or []:
        env = str(spec.get("env", "")).strip()
        if not env:
            continue
        item = {"env": env}
        if spec.get("principal"):
            item["principal"] = str(spec["principal"])
        if spec.get("scopes"):
            item["scopes"] = [str(s) for s in spec["scopes"]]
        token_specs.append(item)
    if not token_specs and principal:
        token_specs.append({"env": f"{tid.upper().replace('-', '_')}_TOKEN", "principal": principal})

    # home 留空 = 走默认规则（落在数据目录下的 tenants/<租户号>/）。
    # 这里不写死 ".agent/tenants/<id>"：那是相对于项目根的路径，
    # 而数据目录是可以被环境变量指到别处的，写死会让新租户落错地方。
    entry: dict[str, Any] = {
        "name": name or tid,
        "home": home,
        "scopes": [str(s) for s in scopes] or [],
        "tokens": token_specs,
        "budget_profile": budget_profile,
        "disabled": False,
    }
    tenants[tid] = entry
    save_overlay(data)
    return dict(entry)


def update_tenant(tenant_id: str, **fields: Any) -> dict[str, Any]:
    """改一个租户的定义（只改给定的字段）。

    叠加配置里没有这个租户时（它只存在于静态定义里），
    会在叠加配置里新建一条**只含要改的字段**的记录——
    其余字段仍然以静态定义为准，不会被清空。
    """
    tid = (tenant_id or "").strip()
    if not tid:
        raise ValueError("租户号不能为空")
    data = load_overlay()
    tenants = data.setdefault("tenants", {})
    entry = tenants.get(tid)
    if entry is None:
        if tid not in _static_tenants():
            raise TenantNotFound(f"租户不存在：{tid}")
        entry = {}
        tenants[tid] = entry
    for key, value in fields.items():
        if key not in TENANT_FIELDS:
            raise ValueError(f"不能改这个字段：{key}")
        entry[key] = value
    save_overlay(data)
    return dict(entry)


def set_disabled(tenant_id: str, disabled: bool = True) -> dict[str, Any]:
    """停用/启用一个租户。

    停用 = 该租户的所有令牌立刻失效（鉴权层直接拒），历史数据全部保留。

    两条硬规矩：
    1. **不凭空造租户**：静态定义与叠加配置里都没有的租户号，按"不存在"处理。
    2. **不放大权限**：静态定义的租户被停用时，叠加配置里只写"停用"这一件事，
       它的权限范围仍以静态定义为准——写一个空的 scopes 占位会被当成
       "没设"→回落到全局默认权限，把窄权限租户放大成最宽的一档。
    """
    tid = (tenant_id or "").strip()
    if not tid:
        raise ValueError("租户号不能为空")
    data = load_overlay()
    tenants = data.setdefault("tenants", {})
    entry = tenants.get(tid)
    if entry is None:
        if tid not in _static_tenants():
            raise TenantNotFound(f"租户不存在：{tid}")
        # 静态定义的租户：叠加配置里只记"停用"这一件事，其余字段以静态定义为准
        entry = {}
        tenants[tid] = entry
    entry["disabled"] = bool(disabled)
    save_overlay(data)
    return dict(entry)


def retire_tenant(tenant_id: str) -> dict[str, Any]:
    """"删除"租户 = 停用它（**不删数据**）。

    历史数据（对话、台账、审计）留着，需要时还能启用；
    真要物理删数据，应该由人手动去数据目录处理。
    """
    return set_disabled(tenant_id, True)


def tenant_view(entry: dict[str, Any]) -> dict[str, Any]:
    """对外视图（不暴露令牌值——这里本来也只有变量名）。"""
    tokens = []
    for spec in entry.get("tokens") or []:
        tokens.append(
            {
                "env": str(spec.get("env", "")),
                "principal": str(spec.get("principal", "")),
                "scopes": [str(s) for s in (spec.get("scopes") or [])],
            }
        )
    return {
        "name": str(entry.get("name", "")),
        "home": str(entry.get("home", "")),
        "scopes": [str(s) for s in (entry.get("scopes") or [])],
        "tokens": tokens,
        "budget_profile": str(entry.get("budget_profile", "")),
        "disabled": bool(entry.get("disabled", False)),
    }
