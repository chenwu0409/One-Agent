"""运行凭据：这一轮任务是用什么条件跑的，续跑必须按同样的条件。

为什么要有：跨重启续跑时，如果模型、预算档案、工具集悄悄换了，
同一件事前后就不是同一件事了——"同一轮次不得换条件"这条纪律在 Agent 侧同样要成立。
（MAEF 侧同一轮次只有一次尝试，`resume` 不换条件；这边是对齐同一口径。）

凭据记在 checkpoint 的状态里（`AgentState.run_credentials`），所以它跟着状态一起落盘：
换进程、换机器、重启服务都还在。

三条规则：
1. **有凭据就按凭据续跑**：恢复时用凭据里的模型、预算档案与工具开关，
   不看"当下的默认值"（默认配置早变了，这一轮还是原来那一轮）。
2. **凭据缺失不兜底**：没有凭据的旧任务不能续跑——直接说清楚，
   而不是悄悄按当前默认值跑出一个"看起来接上了、其实条件都换了"的结果。
3. **显式改条件要拦**：调用方明确要求换模型/换档案，而凭据里是别的，
   就拒绝并说清楚"同一轮次不能换条件"，让人去开新一轮，而不是把这一轮改掉。

`extra_tools` 只记录名字，不负责重建（那是自检与测试用的临时工具，
生产路径上没有它们）。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Sequence

# 凭据里记的字段
FIELD_PROFILE = "profile"
FIELD_MODEL = "model"
FIELD_TOOLS = "tools"
FIELD_TOOLS_EXTRA = "tools_extra"
FIELD_SCENARIO = "scenario"
FIELD_TOOL_SET = "tool_set"
FIELD_RECURSION_LIMIT = "recursion_limit"
FIELD_CREATED_AT = "created_at"
# 这一轮是"对话"还是"任务"。口径不同（对话不套任务完成口径），
# 记进凭据：续跑必须还原同一套口径，不能续着续着变成另一种。
FIELD_CONVERSATION = "conversation"

DEFAULT_RECURSION_LIMIT = 60


class ResumeCredentialsMissing(RuntimeError):
    """这条任务没有运行凭据，不能按原条件续跑。"""


class ResumeCredentialsConflict(RuntimeError):
    """调用方要改这一轮的条件（模型/档案/工具开关），同一轮次不许改。"""


def build(
    *,
    profile: str | None = None,
    model: str | None = None,
    tools: bool = True,
    tools_extra: Sequence[str] = (),
    scenario: str = "",
    tool_set: str = "",
    recursion_limit: int = DEFAULT_RECURSION_LIMIT,
    conversation: bool = False,
) -> dict[str, Any]:
    """记一份运行凭据。"""
    return {
        FIELD_PROFILE: profile or "",
        FIELD_MODEL: model or "",
        FIELD_TOOLS: bool(tools),
        FIELD_TOOLS_EXTRA: list(tools_extra or []),
        FIELD_SCENARIO: scenario or "",
        FIELD_TOOL_SET: tool_set or "",
        FIELD_RECURSION_LIMIT: int(recursion_limit or DEFAULT_RECURSION_LIMIT),
        FIELD_CONVERSATION: bool(conversation),
        FIELD_CREATED_AT: datetime.now().isoformat(timespec="seconds"),
    }


def is_valid(creds: Any) -> bool:
    """这份凭据像不像样。"""
    if not isinstance(creds, dict):
        return False
    if FIELD_CREATED_AT not in creds:
        return False
    return FIELD_TOOLS in creds and FIELD_PROFILE in creds


def describe(creds: dict[str, Any] | None) -> str:
    """一句人话，说明这一轮是用什么条件跑的。"""
    if not is_valid(creds):
        return "（没有运行凭据）"
    parts = [
        f"模型 {creds.get(FIELD_MODEL) or '自动路由'}",
        f"预算档案 {creds.get(FIELD_PROFILE) or '默认'}",
        f"工具 {'开' if creds.get(FIELD_TOOLS) else '关'}",
    ]
    if creds.get(FIELD_TOOL_SET):
        parts.append("工具集 " + str(creds.get(FIELD_TOOL_SET)))
    if creds.get(FIELD_CONVERSATION):
        parts.append("对话口径")
    if creds.get(FIELD_SCENARIO):
        from .scenario import describe as scenario_describe

        parts.append("场景 " + scenario_describe(str(creds.get(FIELD_SCENARIO))))
    return "，".join(parts)


def from_state(values: dict[str, Any] | None) -> dict[str, Any] | None:
    """从 checkpoint 的状态里取出凭据（没有就是 None）。"""
    if not isinstance(values, dict):
        return None
    creds = values.get("run_credentials")
    return creds if is_valid(creds) else None


def reconcile(
    creds: dict[str, Any] | None,
    *,
    profile: str | None = None,
    model: str | None = None,
    tools: bool | None = None,
    scenario: str | None = None,
    tool_set: str | None = None,
    conversation: bool | None = None,
) -> dict[str, Any]:
    """把凭据与调用方的要求对一遍，得出这一轮该怎么跑。

    - 凭据是有的：按凭据走；调用方明确要求换条件 → 拒绝。
    - 凭据没有：按调用方给的来（并由调用方决定要不要允许续跑）。
    """
    if not is_valid(creds):
        out = build(
            profile=profile,
            model=model,
            tools=bool(tools),
            scenario=scenario or "",
            tool_set=tool_set or "",
            conversation=bool(conversation),
        )
        return out

    cred_profile = str(creds.get(FIELD_PROFILE) or "")
    cred_model = str(creds.get(FIELD_MODEL) or "")
    cred_tools = bool(creds.get(FIELD_TOOLS))
    cred_scenario = str(creds.get(FIELD_SCENARIO) or "")
    cred_tool_set = str(creds.get(FIELD_TOOL_SET) or "")
    cred_conversation = bool(creds.get(FIELD_CONVERSATION))

    if profile is not None and cred_profile and profile != cred_profile:
        raise ResumeCredentialsConflict(
            f"这一轮原来用的是预算档案「{cred_profile}」，"
            f"不能改成「{profile}」：同一轮次不换条件，请开新一轮。"
        )
    if model is not None and cred_model and model != cred_model:
        raise ResumeCredentialsConflict(
            f"这一轮原来用的是模型「{cred_model}」，"
            f"不能改成「{model}」：同一轮次不换条件，请开新一轮。"
        )
    if tools is not None and bool(tools) != cred_tools:
        raise ResumeCredentialsConflict(
            "这一轮原来"
            + ("开着工具" if cred_tools else "关着工具")
            + "，不能改：同一轮次不换条件，请开新一轮。"
        )
    if scenario is not None and cred_scenario and scenario != cred_scenario:
        raise ResumeCredentialsConflict(
            f"这一轮原来用的是场景「{cred_scenario}」，"
            f"不能改成「{scenario}」：同一轮次不换条件，请开新一轮。"
        )
    if tool_set is not None and cred_tool_set and tool_set != cred_tool_set:
        raise ResumeCredentialsConflict(
            f"这一轮原来用的是工具集「{cred_tool_set}」，"
            f"不能改成「{tool_set}」：同一轮次不换条件，请开新一轮。"
        )
    if conversation is not None and bool(conversation) != cred_conversation:
        raise ResumeCredentialsConflict(
            "这一轮原来是"
            + ("对话口径" if cred_conversation else "任务口径")
            + "，不能改：同一轮次不换条件，请开新一轮。"
        )

    return {
        FIELD_PROFILE: cred_profile or (profile or ""),
        FIELD_MODEL: cred_model or (model or ""),
        FIELD_TOOLS: cred_tools,
        FIELD_TOOLS_EXTRA: list(creds.get(FIELD_TOOLS_EXTRA) or []),
        FIELD_SCENARIO: cred_scenario or (scenario or ""),
        FIELD_TOOL_SET: cred_tool_set or (tool_set or ""),
        FIELD_RECURSION_LIMIT: int(
            creds.get(FIELD_RECURSION_LIMIT) or DEFAULT_RECURSION_LIMIT
        ),
        FIELD_CONVERSATION: cred_conversation or bool(conversation),
        FIELD_CREATED_AT: str(creds.get(FIELD_CREATED_AT) or ""),
    }
