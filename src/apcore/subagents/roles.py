"""子 Agent 角色定义：谁干什么、用哪个模型、给多大预算、能碰哪些工具。

角色是"可路由的"：编码类子任务走本地/云端 coder 模型，评审与测试走通用模型。
工具按角色收窄——评审 Agent 不给写文件的能力，测试 Agent 不给改代码的能力。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..settings import subagent_tool_rounds
from .contract import ROLE_CODER, ROLE_REVIEWER, ROLE_TESTER


@dataclass(frozen=True)
class RoleSpec:
    key: str
    title: str
    model: str  # 模型注册表里的键
    budget_profile: str  # budgets.yaml 里的预算档案
    tools: tuple[str, ...]  # 允许使用的工具名
    prompt: str = ""
    #: 工具轮次上限：留空 = 交给配置决定（契约 v43 第四十三节）。
    #: 写死在这里的数字只在配置没给的时候才作数——**配置优先**。
    max_tool_rounds: int | None = None
    extra: dict = field(default_factory=dict)


CODER_PROMPT = """你是编码子 Agent。
- 只做交给你的那一个子任务，不要扩散范围。
- 改代码前先读现有实现，保持风格一致。
- 交付时给出：改了什么、证据指针（文件:行号）、还有什么没做完。
"""

REVIEWER_PROMPT = """你是代码评审子 Agent。
- 只读不改。发现问题就给证据指针（文件:行号）和具体理由。
- 按严重程度排序：会导致错误 > 会导致不可维护 > 风格建议。
- 没问题就明确说没有，不要凑数。
"""

TESTER_PROMPT = """你是测试子 Agent。
- 围绕完成判据设计并运行验证，不要改业务代码。
- 报告必须写清命令、退出码、通过/失败项。
- 跑不起来就说明卡在哪，不要伪造通过。
"""


ROLES: dict[str, RoleSpec] = {
    ROLE_CODER: RoleSpec(
        key=ROLE_CODER,
        title="编码 Agent",
        model="qwen_coder_cloud",
        budget_profile="subagent_coder",
        tools=("read_file", "write_file", "run_shell", "record_decision"),
        prompt=CODER_PROMPT,
    ),
    ROLE_REVIEWER: RoleSpec(
        key=ROLE_REVIEWER,
        title="代码评审 Agent",
        model="m27",
        budget_profile="subagent_reviewer",
        tools=("read_file", "run_shell"),
        prompt=REVIEWER_PROMPT,
    ),
    ROLE_TESTER: RoleSpec(
        key=ROLE_TESTER,
        title="测试 Agent",
        model="m27",
        budget_profile="subagent_tester",
        tools=("read_file", "run_shell"),
        prompt=TESTER_PROMPT,
    ),
}


def get_role(key: str) -> RoleSpec:
    if key not in ROLES:
        raise KeyError(f"未知子 Agent 角色: {key}，可选: {', '.join(ROLES)}")
    return ROLES[key]


def tool_round_cap(role: RoleSpec) -> int | None:
    """这个角色的工具轮次上限（`None` = 不设限）。

    口径（契约 v43 第四十三节）：
    - **配置优先**：`config/budgets.yaml` 的 `limits.subagent_tool_rounds.<角色>`
      ——0 或负数 = 不设限，正数 = 具体上限；
    - 配置没给，才看角色里写死的那个（现在是空的）；
    - 两处都没有 = **不设限**（出厂口径：默认不设限）。

    与"跑飞保护"不是一回事：跑飞保护管的是图走太多步就停，
    这里管的是子 Agent 这一趟最多调几次工具、到线就收口交回执。
    """
    cap = subagent_tool_rounds(role.key)
    if cap is not None:
        return cap
    hardcoded = role.max_tool_rounds
    if hardcoded is not None and int(hardcoded) > 0:
        return int(hardcoded)
    return None
