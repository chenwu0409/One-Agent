"""子 Agent 委派：主调度把子任务交给独立子 Agent 执行。

模块划分：
- contract.py  交接单与回执的结构定义、校验、渲染、委派工具入参
- roles.py     受控选项目录（角色定义：职责 / 模型 / 预算档案 / 可用工具）
- graph.py     子图：独立状态 + 独立预算闸门 + 独立模型路由
- delegate.py  委派执行器：校验、深度拦截、落独立 thread、回执限长

**为什么这里用惰性导入**（契约 v48 第四十七节）：
委派工具要拿目录里的角色枚举（`apcore.tools` → `apcore.subagents.contract`），
而子图又依赖工具层（`apcore.subagents.graph` → `apcore.tools`）。
如果本文件在导入时就拉起 `graph`，就绕成"工具 → 目录 → 图 → 工具"的死循环。
所以这里**急切**导入不依赖工具的 `contract` 与 `roles`，
`graph`／`delegate` 的名字在第一次真正用到时才加载。
"""
from .contract import (
    ROLES,
    ROLE_ANALYST,
    ROLE_CODER,
    ROLE_RESEARCHER,
    ROLE_REVIEWER,
    ROLE_TESTER,
    ROLE_WRITER,
    STATUS_BLOCKED,
    STATUS_DONE,
    STATUS_FAILED,
    DelegateTaskRequest,
    DelegationRequest,
    DelegationResult,
    render_request,
    render_result,
    validate_request,
    validate_result,
)
from .roles import ROLES as ROLE_SPECS
from .roles import RoleSpec, get_role

#: 惰性导出的名字 → 所在子模块。
_LAZY: dict[str, str] = {
    "SubAgentState": "graph",
    "build_subagent_graph": "graph",
    "run_subagent": "graph",
    "delegate": "delegate",
    "delegate_to_text": "delegate",
    "split_items": "delegate",
}


def __getattr__(name: str):
    """第一次用到时才把子图与委派执行器拉起来（见模块说明里的循环依赖理由）。"""
    module_name = _LAZY.get(name)
    if not module_name:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib

    module = importlib.import_module(f".{module_name}", __name__)
    value = getattr(module, name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_LAZY))


__all__ = [
    "ROLES",
    "ROLE_SPECS",
    "ROLE_CODER",
    "ROLE_REVIEWER",
    "ROLE_TESTER",
    "ROLE_RESEARCHER",
    "ROLE_ANALYST",
    "ROLE_WRITER",
    "DelegateTaskRequest",
    "DelegationRequest",
    "DelegationResult",
    "SubAgentState",
    "RoleSpec",
    "build_subagent_graph",
    "run_subagent",
    "delegate",
    "delegate_to_text",
    "split_items",
    "get_role",
    "render_request",
    "render_result",
    "validate_request",
    "validate_result",
    "STATUS_DONE",
    "STATUS_BLOCKED",
    "STATUS_FAILED",
]
