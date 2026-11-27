"""场景（作用域）：一份配置决定这一轮能用哪些工具。

为什么要有：同一套 Agent 骨架要服务不同领域。有的领域 Agent 该自己动手改文件，
有的领域（MAEF 场景）Agent 的活只到"准备好并提交材料"为止——写文件、通用 shell、
自己派子 Agent 这三样都必须**卸掉**，否则就变成 MAEF 之外第二套 coder/reviewer，
主人看不见。

**靠配置关，不靠提示词叮嘱**：模型不听叮嘱，配置才作数。
这里做两件事，缺一不可：
1. **不把工具绑给模型**：被关掉的工具根本不进工具签名，模型看不见它；
2. **闸门里也拒**：万一有人硬塞进来（额外注入的工具、外部 MCP），
   闸门照样拒绝，并说清为什么。

优先级：**作用域 > 租户 > 全局**。
- 全局：`config/sandbox.yaml` 的默认口径；
- 租户：`config/tenants.yaml` 的 `tenants.<id>.sandbox`；
- 作用域：`config/scenarios.yaml` 的 `scenarios.<名>`。

场景配置与租户配置同形（`deny_tools` / `approve_tools` / `allow_tools` /
`tools.<工具名>`），所以解析逻辑只有一份，口径不会两样。

场景名也是运行凭据的一部分（见 `runcfg`）：同一轮次不换场景。
"""
from __future__ import annotations

from typing import Any, Sequence

# MAEF 场景必须卸掉的三个能力（写死在这里是为了让"漏掉"这件事显眼）
MAEF_DENIED_TOOLS = ("write_file", "run_shell", "delegate_task")


def load_scenarios() -> dict[str, Any]:
    """全部场景配置（来自 config/scenarios.yaml）。"""
    from .settings import load_scenarios_config

    raw = load_scenarios_config() or {}
    scenarios = raw.get("scenarios")
    return dict(scenarios) if isinstance(scenarios, dict) else {}


def scenario_config(name: str | None) -> dict[str, Any]:
    """某个场景的配置（没有就是空 dict，表示不额外收放）。"""
    if not name:
        return {}
    item = load_scenarios().get(str(name))
    return dict(item) if isinstance(item, dict) else {}


def scenario_exists(name: str | None) -> bool:
    return bool(name) and str(name) in load_scenarios()


def list_scenarios() -> list[dict[str, Any]]:
    """场景清单（给控制台与自检看）。"""
    out: list[dict[str, Any]] = []
    for key, item in load_scenarios().items():
        cfg = dict(item) if isinstance(item, dict) else {}
        out.append(
            {
                "name": str(key),
                "description": str(cfg.get("description", "") or ""),
                "deny_tools": list(cfg.get("deny_tools", []) or []),
                "allow_tools": list(cfg.get("allow_tools", []) or []),
            }
        )
    return out


def deny_tools(name: str | None) -> list[str]:
    """这个场景禁掉的工具名。"""
    return [str(x) for x in (scenario_config(name).get("deny_tools", []) or [])]


def allow_tools(name: str | None) -> list[str]:
    """这个场景点名放行的工具名（没点名的不受影响）。"""
    return [str(x) for x in (scenario_config(name).get("allow_tools", []) or [])]


def scope_overrides(name: str | None) -> dict[str, Any]:
    """场景这一层的覆盖（与租户覆盖同形）。"""
    return scenario_config(name)


def is_denied(name: str | None, tool_name: str) -> bool:
    """这个场景下这个工具是不是禁掉了。"""
    if not name or not tool_name:
        return False
    cfg = scenario_config(name)
    if tool_name in [str(x) for x in (cfg.get("deny_tools", []) or [])]:
        return True
    # 只点名放行某几个工具时，其余全部收起来
    allowed = [str(x) for x in (cfg.get("allow_tools", []) or [])]
    if allowed and tool_name not in allowed:
        return True
    return False


def filter_tools(name: str | None, tools: Sequence[Any]) -> list[Any]:
    """按场景把工具过滤一遍：被收掉的工具根本不绑给模型。"""
    if not name:
        return list(tools)
    out: list[Any] = []
    for tool in tools:
        tool_name = str(getattr(tool, "name", "") or "")
        if is_denied(name, tool_name):
            continue
        out.append(tool)
    return out


def describe(name: str | None) -> str:
    """一句人话：这个场景收了哪些能力。"""
    cfg = scenario_config(name)
    if not cfg:
        return "默认场景（不额外收放能力）"
    bits: list[str] = []
    denied = deny_tools(name)
    if denied:
        bits.append("禁掉 " + "、".join(denied))
    allowed = allow_tools(name)
    if allowed:
        bits.append("只放行 " + "、".join(allowed))
    desc = str(cfg.get("description", "") or "")
    head = desc or name or "场景"
    return head + ("（" + "；".join(bits) + "）" if bits else "")
