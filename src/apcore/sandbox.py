"""沙箱层：决定一次工具调用是自动放行、等人批，还是直接拒绝。

为什么要有这一层：
工具是 Agent 唯一能对外动手的通道。"模型自觉不干危险的事"不可靠——
防线必须落在代码里，而不是提示词里。这一层把"哪些动作能自己做、
哪些必须先问人"写成配置（config/sandbox.yaml），代码只负责执行口径。

三条口径：
1. **只读免审**：看状态、读文件、跑测试这类不改东西的操作，直接执行。
2. **改动必审**：写文件、改 git 历史、装包、委派子任务，先等人批。
3. **未登记的工具按最严处理**（要审批）：我们不知道它会干什么，就不能默认信任。
   这条同时是将来 MCP 工具的接缝——外部工具一律从这里进，一样受管控。

三层作用域（谁的口径算数）：
- **全局**：`config/sandbox.yaml`；
- **租户**：`config/tenants.yaml` 的 `tenants.<id>.sandbox`；
- **作用域（场景）**：`config/scenarios.yaml` 的 `scenarios.<名>`。

优先级 **作用域 > 租户 > 全局**，但**"禁止"是粘的**：任何一层写了禁止，
最终就是禁止（作用域不能把上层的禁止放开）。这条是安全底线——
收能力永远比放能力容易。

审批本身由 LangGraph 的 interrupt 实现（见 approvals.py 与 graph.py）：
图在这里挂起，等人给答复，再从挂起处继续——不会"先执行再问"。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .settings import load_sandbox_config

# 决策动作
ALLOW = "allow"
APPROVE = "approve"
DENY = "deny"

# 外部 MCP 工具的命名空间前缀：mcp__<服务器>__<工具>
# 带命名空间是为了不和内置工具撞名（外部服务器很常见地提供 read_file）。
MCP_PREFIX = "mcp__"


def mcp_tool_name(server: str, tool: str) -> str:
    """MCP 工具对外暴露的名字。"""
    return f"{MCP_PREFIX}{server}__{tool}"


def parse_mcp_tool_name(name: str) -> tuple[str, str] | None:
    """从工具名里拆出 (服务器, 工具)；不是 MCP 工具就返回 None。"""
    if not name.startswith(MCP_PREFIX):
        return None
    rest = name[len(MCP_PREFIX) :]
    server, sep, tool = rest.partition("__")
    if not sep or not server or not tool:
        return None
    return server, tool


@dataclass
class Decision:
    """一次工具调用的判定结果。"""

    action: str  # allow / approve / deny
    reason: str
    grant: str = ""  # 批准后授予的范围（write_once / delegate）

    @property
    def needs_approval(self) -> bool:
        return self.action == APPROVE


def tenant_overrides() -> dict[str, Any]:
    """当前租户对工具口径的覆盖（收紧或放开）。

    覆盖写在 config/tenants.yaml 的 tenants.<id>.sandbox 段：
    - deny_tools：一律直接拒绝（租户不许碰的）
    - approve_tools：一律要审批
    - allow_tools：一律放行
    - tools.<工具名>：直接改写该工具的口径（action / reason / grant）
    """
    from .tenancy import current_tenant_id, load_tenants

    tenant = load_tenants().get(current_tenant_id())
    if tenant is None:
        return {}
    return dict(tenant.sandbox or {})


def _apply_tenant_overrides(rule: dict[str, Any], tool_name: str) -> dict[str, Any]:
    """把租户覆盖套到某条工具口径上。"""
    overrides = tenant_overrides()
    if not overrides:
        return rule
    out = dict(rule)
    # 逐工具改写口径
    per_tool = overrides.get("tools", {}) or {}
    specific = per_tool.get(tool_name)
    if isinstance(specific, dict):
        out.update({k: v for k, v in specific.items() if v is not None})
    # 名单式覆盖（优先级最高：deny > approve > allow）
    if tool_name in (overrides.get("deny_tools", []) or []):
        out["action"] = DENY
        out["reason"] = f"当前租户禁止使用该工具（{tool_name}）"
        out.pop("grant", None)
    elif tool_name in (overrides.get("approve_tools", []) or []):
        out["action"] = APPROVE
        out["reason"] = f"当前租户要求该工具必须人工确认（{tool_name}）"
    elif tool_name in (overrides.get("allow_tools", []) or []):
        out["action"] = ALLOW
        out["reason"] = f"当前租户已放行该工具（{tool_name}）"
    return out


def _apply_scope_overrides(
    rule: dict[str, Any], tool_name: str, scope: str | None
) -> dict[str, Any]:
    """把作用域（场景）的覆盖套到某条工具口径上。

    作用域优先级最高，但它**只能收紧不能放开**上层的禁止：
    下层已经写了禁止的，作用域放行不生效——收能力永远比放能力容易。
    """
    from .scenario import scope_overrides

    overrides = scope_overrides(scope)
    if not overrides:
        return rule
    out = dict(rule)
    per_tool = overrides.get("tools", {}) or {}
    specific = per_tool.get(tool_name)
    if isinstance(specific, dict):
        out.update({k: v for k, v in specific.items() if v is not None})
    deny = [str(x) for x in (overrides.get("deny_tools", []) or [])]
    approve = [str(x) for x in (overrides.get("approve_tools", []) or [])]
    allow = [str(x) for x in (overrides.get("allow_tools", []) or [])]
    if tool_name in deny:
        out["action"] = DENY
        out["reason"] = f"当前场景禁止使用该工具（{tool_name}）"
        out.pop("grant", None)
    elif tool_name in approve:
        out["action"] = APPROVE
        out["reason"] = f"当前场景要求该工具必须人工确认（{tool_name}）"
    elif tool_name in allow:
        # 只在没有被上层禁止时才放行
        if out.get("action") != DENY:
            out["action"] = ALLOW
            out["reason"] = f"当前场景已放行该工具（{tool_name}）"
    # 场景只点名放行某几个工具时，其余全部收起来
    if allow and tool_name not in allow and out.get("action") != DENY:
        out["action"] = DENY
        out["reason"] = f"当前场景只放行 {'、'.join(allow)}，该工具不在其中（{tool_name}）"
        out.pop("grant", None)
    return out


def _rule(tool_name: str, scope: str | None = None) -> dict[str, Any]:
    rules = load_sandbox_config()
    tools = rules.get("tools", {}) or {}
    rule = tools.get(tool_name)
    if isinstance(rule, dict):
        return _apply_scope_overrides(
            _apply_tenant_overrides(rule, tool_name), tool_name, scope
        )

    parsed = parse_mcp_tool_name(tool_name)
    if parsed:
        # 外部 MCP 工具：口径写在 sandbox.yaml 的 mcp: 段里。
        # 没登记的工具按最严处理——我们不知道它会干什么。
        server, tool = parsed
        server_rules = (rules.get("mcp", {}) or {}).get(server) or {}
        mcp_rule = server_rules.get(tool)
        if isinstance(mcp_rule, dict):
            return _apply_scope_overrides(
                _apply_tenant_overrides(mcp_rule, tool_name), tool_name, scope
            )
        defaults = rules.get("defaults", {}) or {}
        return _apply_scope_overrides(
            _apply_tenant_overrides(
                {
                    "action": defaults.get("action", APPROVE),
                    "reason": f"外部工具 {server}/{tool} 未登记口径，按最严格口径处理",
                    "grant": "",
                },
                tool_name,
            ),
            tool_name,
            scope,
        )

    defaults = rules.get("defaults", {}) or {}
    return _apply_scope_overrides(
        _apply_tenant_overrides(
            {
                "action": defaults.get("action", APPROVE),
                "reason": defaults.get("reason", "未登记的工具，按最严格口径处理"),
                "grant": "",
            },
            tool_name,
        ),
        tool_name,
        scope,
    )


def _shell_segments(command: str) -> list[str]:
    """把一条复合命令拆成单段（按 && || ; | 换行切）。"""
    parts = re.split(r"&&|\|\||;|\||\n", command)
    return [p.strip() for p in parts if p.strip()]


def _command_words_hit(command: str, words: list[str]) -> bool:
    """命令里是否出现了这一串命令名（**整词连续**出现才算）。

    只认整词：URL 的查询参数（`?format=%l`）不是命令名。
    """
    tokens = re.findall(r"\S+", command)
    n = len(words)
    if n == 0 or len(tokens) < n:
        return False
    for i in range(len(tokens) - n + 1):
        if all(tokens[i + j].lower() == words[j].lower() for j in range(n)):
            return True
    return False


def deny_command_hit(command: str) -> str:
    """命中高危命令就返回命中的那一条，没命中返回空串。

    **只认命令位置上的命令名**（整词连续出现）。
    理由：URL 里的查询参数（`?format=%l`）不是命令名。
    老口径是整串正则匹配，于是"查一下天气"这种正常请求
    （wttr.in 的 `?format=` 参数）被判成"要格式化磁盘"直接拒掉——
    主人看到的就是"工具不让用，什么也查不到"。
    """
    rules = load_sandbox_config().get("shell", {}) or {}
    for raw in rules.get("deny_commands", []) or []:
        words = [w for w in str(raw).split() if w]
        if words and _command_words_hit(command, words):
            return str(raw)
    return ""


def _shell_action(command: str) -> Decision:
    """按命令是否只读分流。"""
    rules = load_sandbox_config().get("shell", {}) or {}
    readonly = [str(x).lower() for x in (rules.get("readonly_commands") or [])]

    hit = deny_command_hit(command)
    if hit:
        return Decision(
            action=DENY,
            reason=f"命中高危命令 '{hit}'，直接拒绝，不给审批机会",
        )

    segments = _shell_segments(command)
    if not segments:
        return Decision(action=DENY, reason="空命令")

    for seg in segments:
        low = seg.lower()
        if not any(low.startswith(cmd) for cmd in readonly):
            return Decision(
                action=APPROVE,
                reason="命令会改动系统状态，需要人工确认",
                grant="write",
            )
    return Decision(action=ALLOW, reason="只读命令，不改任何状态")


def _delegate_action(args: dict[str, Any]) -> Decision:
    """委派按**角色能力**分流（契约 v48 第四十七节）。

    三条口径：

    1. **只读角色自动放行**：不改任何东西的委派不必打断人；
    2. **会改文件的角色要人点头**：点了头，这次委派才带写入授权下去；
    3. **目录里没有的角色直接拒**：并把可选项列出来——
       不静默换成别的角色（换角色等于换了一件事，主人点头的点也会对不上）。
    """
    from .subagents.roles import catalog_keys, role_writes

    role = str((args or {}).get("role", "") or "")
    keys = catalog_keys()
    if role not in keys:
        return Decision(
            action=DENY,
            reason=f"未知角色「{role or '空'}」，可选：{'、'.join(keys)}",
        )
    if role_writes(role):
        return Decision(
            action=APPROVE,
            reason=f"这次委派由「{role}」执行，会改项目文件，需要人工确认",
            grant="delegate",
        )
    return Decision(
        action=ALLOW,
        reason=f"「{role}」是只读角色，不改任何东西，自动放行",
    )


def classify(
    tool_name: str,
    args: dict[str, Any] | None = None,
    *,
    grants: dict[str, Any] | None = None,
    scope: str | None = None,
) -> Decision:
    """判定一次工具调用。

    grants：上层已授予的权限（由人工审批产生）。例如人工批准了"委派子任务"，
    那么该子任务里的项目内改动就被授权了。

    scope：作用域（场景）名。不给就按"没有额外收放"处理。
    """
    args = args or {}
    rule = _rule(tool_name, scope)
    action = str(rule.get("action", APPROVE))
    reason = str(rule.get("reason", ""))
    grant = str(rule.get("grant", ""))

    if action == "dynamic":
        # 动态判定：按命令内容（run_shell）或按角色能力（delegate_task）分流。
        if tool_name == "delegate_task":
            decision = _delegate_action(args)
        else:
            decision = _shell_action(str(args.get("command", "")))
    elif action == ALLOW:
        # 放行也**带着规则里写明的 grant**：规则说"这次委派带什么权限下去"，
        # 就得让执行方看得见（契约 v26 第 26.2 节）。
        return Decision(action=ALLOW, reason=reason, grant=grant)
    elif action == DENY:
        return Decision(action=DENY, reason=reason or "该操作被策略拒绝")
    else:
        decision = Decision(action=APPROVE, reason=reason or "需要人工确认", grant=grant)

    if decision.action == APPROVE and grants:
        # 上层已获授权 → 直接放行。但"高危命令"是 DENY，不受授权影响。
        if decision.grant and grants.get(decision.grant):
            return Decision(action=ALLOW, reason="上层任务已获人工授权")

    return decision


def describe(tool_name: str, args: dict[str, Any] | None = None) -> str:
    """一句话描述这次调用要做什么，给审批的人看。"""
    args = args or {}
    if tool_name == "run_shell":
        return f"执行命令：{args.get('command', '')}"
    if tool_name == "write_file":
        return f"写入文件：{args.get('path', '')}"
    if tool_name == "delegate_task":
        role = str(args.get("role", "") or "")
        title = role
        writes = True
        try:
            from .subagents.roles import ROLES as ROLE_SPECS

            spec = ROLE_SPECS.get(role)
            if spec is not None:
                title = f"{spec.title}（{role}）"
                writes = spec.writes
        except Exception:  # noqa: BLE001 说清楚就行，描述失败不该拦住流程
            pass
        tail = "会改项目文件" if writes else "只读，不改任何东西"
        return f"派子任务给{title}（{tail}）：{args.get('objective', '')}"
    if tool_name == "read_file":
        return f"读取文件：{args.get('path', '')}"
    parsed = parse_mcp_tool_name(tool_name)
    if parsed:
        server, tool = parsed
        detail = ", ".join(f"{k}={v}" for k, v in list(args.items())[:3])
        text = f"调用外部工具（{server}/{tool}）"
        return text + (f"：{detail}" if detail else "")
    detail = ", ".join(f"{k}={v}" for k, v in list(args.items())[:3])
    return f"调用工具 {tool_name}" + (f"（{detail}）" if detail else "")
