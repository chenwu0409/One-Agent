"""子 Agent 委派：主调度把子任务交给独立子 Agent 执行。

模块划分：
- contract.py  交接单与回执的结构定义、校验、渲染
- roles.py     角色定义（职责 / 模型 / 预算档案 / 可用工具）
- graph.py     子图：独立状态 + 独立预算闸门 + 独立模型路由
- delegate.py  委派执行器：校验、深度拦截、落独立 thread、回执限长
"""
from .contract import (
    ROLES,
    ROLE_CODER,
    ROLE_REVIEWER,
    ROLE_TESTER,
    STATUS_BLOCKED,
    STATUS_DONE,
    STATUS_FAILED,
    DelegationRequest,
    DelegationResult,
    render_request,
    render_result,
    validate_request,
    validate_result,
)
from .delegate import delegate, delegate_to_text, split_items
from .graph import SubAgentState, build_subagent_graph, run_subagent
from .roles import ROLES as ROLE_SPECS
from .roles import RoleSpec, get_role

__all__ = [
    "ROLES",
    "ROLE_SPECS",
    "ROLE_CODER",
    "ROLE_REVIEWER",
    "ROLE_TESTER",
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
