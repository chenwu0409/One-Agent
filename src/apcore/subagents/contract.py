"""子 Agent 委派契约：交接什么、返回什么、怎么校验。

设计原则：
1. 交接是结构化的，不是"把整段对话丢给另一个模型"；
2. 返回也是结构化的，主 Agent 拿到的是结论 + 证据指针 + 遗留问题，不是流水账；
3. 硬约束靠字段传引用（L0 宪法 / L1 账本由运行时无条件注入，不靠模型转述）。
"""
from __future__ import annotations

import json
from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field

ROLE_CODER = "coder"
ROLE_REVIEWER = "reviewer"
ROLE_TESTER = "tester"
#: 业务向角色（契约 v48 第四十七节）：受控选项目录的扩展项。
ROLE_RESEARCHER = "researcher"
ROLE_ANALYST = "analyst"
ROLE_WRITER = "writer"

#: 全部可选角色的键。**这是模型能选的全集**（固定选项集，不许临场自由组装）。
ROLES = (
    ROLE_CODER,
    ROLE_REVIEWER,
    ROLE_TESTER,
    ROLE_RESEARCHER,
    ROLE_ANALYST,
    ROLE_WRITER,
)

STATUS_DONE = "done"
STATUS_BLOCKED = "blocked"
STATUS_FAILED = "failed"


class DelegateTaskRequest(BaseModel):
    """委派工具的入参：**角色从受控选项目录里选**，不许临场自由组装。

    契约 v48 第四十七节：`role` 是**枚举**（固定选项集），模型只能在这几个里挑；
    挑了目录里没有的角色 → 运行时拒绝，并把可选项列给它（不静默换成别的角色）。
    """

    role: Literal[ROLES] = Field(  # type: ignore[valid-type]
        description=(
            "子 Agent 角色，必须从受控选项目录里选一个："
            + "、".join(ROLES)
            + "。不要自己拼装新角色名。"
        )
    )
    objective: str = Field(description="这个子 Agent 要达成的目标，一句话说清")
    acceptance: str = Field(default="", description="完成判据，每行一条")
    inputs: str = Field(default="", description="相关文件路径或证据指针，每行一条")
    constraints: str = Field(default="", description="必须遵守的硬约束，每行一条（会与 L0 宪法叠加）")
    task_id: str = Field(default="T1", description="子任务编号，默认 T1")
    notes: str = Field(default="", description="补充说明")
    continue_sub: str = Field(default="", description="续接已结束的同角色子会话时填写回执的 sub_thread")


class DelegationRequest(TypedDict, total=False):
    """主 Agent → 子 Agent 的交接单。"""

    task_id: str
    role: str
    objective: str
    inputs: list[str]  # 相关文件路径 / 证据指针
    acceptance: list[str]  # 完成判据
    constraints: list[str]  # 硬约束引用（原文引用，不是转述）
    budget_tokens: int  # 本次委派的独立预算上限
    depth: int  # 发起这次委派的父级深度（0 = 主图）；子图深度 = 本值 + 1
    notes: str


class DelegationResult(TypedDict, total=False):
    """子 Agent → 主 Agent 的回执。"""

    task_id: str
    role: str
    status: str  # done / blocked / failed
    summary: str  # 结论先行
    evidence: list[str]  # 证据指针：路径:行号 / commit / 命令输出
    open_issues: list[str]  # 没做完的、待确认的
    artifacts: list[str]  # 产出物路径
    tokens_used: int
    budget_tokens: int
    sub_thread: str  # 子图自己的 thread，回放/审计用
    attempts: int  # 实际跑了几趟（失败自动重派后 > 1）
    depth: int  # 这一趟的子图深度


REQUIRED_REQUEST_FIELDS = ("role", "objective")
REQUIRED_RESULT_FIELDS = ("task_id", "role", "status", "summary")


def validate_request(req: dict[str, Any]) -> list[str]:
    """返回问题列表，空列表表示交接单合法。"""
    problems: list[str] = []
    for field in REQUIRED_REQUEST_FIELDS:
        if not str(req.get(field, "")).strip():
            problems.append(f"缺少必填字段: {field}")
    role = str(req.get("role", ""))
    if role and role not in ROLES:
        problems.append(f"未知角色: {role}，可选: {', '.join(ROLES)}")
    budget = req.get("budget_tokens", 0)
    if budget is not None and int(budget) < 0:
        problems.append("budget_tokens 不能为负")
    return problems


def validate_result(result: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for field in REQUIRED_RESULT_FIELDS:
        if field not in result:
            problems.append(f"回执缺少必填字段: {field}")
    if result.get("status") not in (STATUS_DONE, STATUS_BLOCKED, STATUS_FAILED):
        problems.append(f"非法状态: {result.get('status')}")
    return problems


def render_request(req: dict[str, Any]) -> str:
    """把交接单渲染成子 Agent 可读的指令文本（不含 L0/L1，那些由运行时注入）。"""
    lines = [f"# 子任务 {req.get('task_id', 'T?')}", "", "## 目标", str(req.get("objective", ""))]
    if req.get("inputs"):
        lines += ["", "## 相关输入（证据指针）", *[f"- {i}" for i in req["inputs"]]]
    if req.get("acceptance"):
        lines += ["", "## 完成判据", *[f"- {a}" for a in req["acceptance"]]]
    if req.get("constraints"):
        lines += ["", "## 必须遵守的硬约束（逐字遵守）", *[f"- {c}" for c in req["constraints"]]]
    if req.get("notes"):
        lines += ["", "## 补充说明", str(req["notes"])]
    lines += [
        "",
        "## 交付要求",
        "- 结论先行，给出证据指针",
        "- 不确定的事写进「未完成」，不要用推测填空",
        "- 只做这个子任务范围的事，不要顺手改别的",
    ]
    return "\n".join(lines)


def render_result(result: dict[str, Any], max_tokens: int = 1500) -> str:
    """把回执渲染成回给主 Agent 的文本，并按 token 上限截断。

    **截断后仍然是合法 JSON**（契约 v47 第四十六节）：截断标记放进字段里，
    不再往 JSON 后面追加文字——追加会让读取端解析失败，子任务面板就永远
    显示「进行中」（旧口径的实际表现）。
    """
    payload = {
        "task_id": result.get("task_id", ""),
        "role": result.get("role", ""),
        "status": result.get("status", STATUS_FAILED),
        "summary": result.get("summary", ""),
        "evidence": result.get("evidence", []),
        "open_issues": result.get("open_issues", []),
        "artifacts": result.get("artifacts", []),
        "tokens_used": result.get("tokens_used", 0),
        "sub_thread": result.get("sub_thread", ""),
        "attempts": result.get("attempts", 1),
        "depth": result.get("depth", 1),
        "truncated": False,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    limit_chars = max(200, max_tokens * 3)  # 中文约 1.2 字符/token，留 3 倍余量足够宽松
    if len(text) > limit_chars:
        trimmed = dict(payload)
        trimmed["summary"] = str(trimmed.get("summary", ""))[: limit_chars // 2]
        trimmed["evidence"] = list(trimmed.get("evidence", []))[:10]
        trimmed["open_issues"] = list(trimmed.get("open_issues", []))[:10]
        trimmed["truncated"] = True
        trimmed["truncation_note"] = f"已按 {max_tokens} token 上限截断"
        text = json.dumps(trimmed, ensure_ascii=False, indent=2)
    return text
