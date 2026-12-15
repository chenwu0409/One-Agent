"""委派执行器：主 Agent 说"派谁做什么"，这里负责跑子图并把回执交回去。

关键约束：
1. 交接单先校验，字段不全直接退回，不让子 Agent 瞎猜；
2. 子图状态写到独立 thread，主图与子图的状态互不可见、可分别回放；
3. 深度封顶：子 Agent 不再往下派（工具集里没有委派工具），这里再做一次显式拦截；
4. 回执有 token 上限，避免子 Agent 的长篇流水账灌爆主 Agent 的上下文。
"""
from __future__ import annotations

import re
from typing import Any

from ..settings import limits, max_subagent_depth
from .contract import (
    STATUS_FAILED,
    DelegationResult,
    render_result,
    validate_request,
)
from .graph import run_subagent


def split_items(raw: str) -> list[str]:
    """把模型给的换行/分号分隔文本切成条目列表。"""
    if not raw:
        return []
    parts = re.split(r"[\n;；]+", raw)
    return [p.strip(" -•\t") for p in parts if p.strip(" -•\t")]


def build_request(args: dict[str, Any]) -> dict[str, Any]:
    """把工具参数整理成一份交接单。

    主图与委派执行器共用这一份：父 Agent 自主派活与人工批准后派活
    走的是同一套交接格式（契约 v26 第 26.2 节）。
    """
    data = args if isinstance(args, dict) else {}
    return {
        "role": str(data.get("role", "") or ""),
        "objective": str(data.get("objective", "") or ""),
        "acceptance": split_items(str(data.get("acceptance", "") or "")),
        "inputs": split_items(str(data.get("inputs", "") or "")),
        "constraints": split_items(str(data.get("constraints", "") or "")),
        "task_id": str(data.get("task_id", "") or "") or "T1",
        "notes": str(data.get("notes", "") or ""),
        # 同一次回复里可能同时派好几个子任务：靠这个把子线程区分开，
        # 免得两个子任务挤在同一条线程里互相覆盖。
        "sub_id": str(data.get("sub_id", "") or ""),
    }


def current_thread_id(default: str = "default") -> str:
    """从 LangGraph 运行上下文里取当前 thread（主图 thread）。"""
    try:
        from langgraph.config import get_config

        cfg = get_config() or {}
        return str((cfg.get("configurable") or {}).get("thread_id") or default)
    except Exception:  # noqa: BLE001  脱离图运行时调用时退化成默认 thread
        return default


def delegate(
    request: dict[str, Any],
    *,
    parent_thread: str | None = None,
    model_factory=None,
    profile: str | None = None,
    grants: dict[str, Any] | None = None,
    scenario: str | None = None,
    workspace: str | None = None,
    budget_task: str | None = None,
) -> DelegationResult:
    """执行一次委派，返回结构化回执。

    ``grants`` / ``scenario`` / ``workspace`` / ``budget_task`` 可以由调用方
    显式给出（例如并行派活时，主图把父任务的上下文直接带下来）。
    不给就从父作用域里取——父 Agent 自主派活与人工批准后派活走的是同一条路。
    """
    parent = parent_thread or current_thread_id()
    task_id = str(request.get("task_id") or "T1")
    role = str(request.get("role", ""))

    problems = validate_request(request)
    if problems:
        return {
            "task_id": task_id,
            "role": role,
            "status": STATUS_FAILED,
            "summary": "交接单不合法，未执行：" + "；".join(problems),
            "evidence": [],
            "open_issues": problems,
            "artifacts": [],
            "tokens_used": 0,
            "budget_tokens": 0,
            "sub_thread": "",
        }

    # 委派深度：**0 或负数 = 不设限**（契约 v38 第三十八节）。
    max_depth = max_subagent_depth()
    depth = int(request.get("depth", 0) or 0)
    if max_depth is not None and depth >= max_depth:
        return {
            "task_id": task_id,
            "role": role,
            "status": STATUS_FAILED,
            "summary": f"委派深度已达上限 {max_depth}，不再继续下派。",
            "evidence": [],
            "open_issues": ["深度超限"],
            "artifacts": [],
            "tokens_used": 0,
            "budget_tokens": 0,
            "sub_thread": "",
        }

    sub_thread = f"sub-{parent}-{task_id}"
    sub_id = str(request.get("sub_id", "") or "").strip()
    if sub_id:
        # 同一次回复里并行派好几个子任务时，子线程要各走各的，
        # 否则两个子任务共用一条线程，状态会互相覆盖。
        safe = re.sub(r"[^0-9A-Za-z_-]+", "-", sub_id)[:40]
        sub_thread = f"{sub_thread}-{safe}"
    from ..checkpoint.store import get_store
    from ..runtime_ctx import get_model_factory, get_grants, get_scenario, get_workspace, get_budget_task

    # 父线程登记过的模型工厂优先（离线假模型场景），没有才走真实模型
    factory = model_factory or get_model_factory(parent)
    # 父级拿到的授权（人工批准过这次委派，或父 Agent 自主派活时带的授权）带进子图：
    # 子 Agent 拿不到人，问了也没人答，批过的权限必须跟得进去。
    child_grants = grants if grants is not None else get_grants(parent)
    # 父任务的能力边界带进子图：父任务收掉的工具，子 Agent 也拿不到。
    child_scenario = scenario if scenario is not None else get_scenario(parent)
    # 父任务的工作根目录带进子图：子 Agent 也在同一个项目目录里干活，
    # 不能让子 Agent 掉回默认根去读写别处。
    child_workspace = workspace if workspace is not None else get_workspace(parent)
    result = run_subagent(
        request,
        thread_id=sub_thread,
        profile=profile,
        model_factory=factory,
        checkpointer=get_store().saver,
        grants=child_grants,
        workspace=child_workspace,
        # 子 Agent 花的钱记在**父任务**头上：否则父任务的预算闸门管不到它。
        task_id=budget_task if budget_task is not None else get_budget_task(parent),
        scenario=child_scenario,
    )
    return result


def delegate_to_text(
    request: dict[str, Any],
    *,
    parent_thread: str | None = None,
    model_factory=None,
    profile: str | None = None,
    grants: dict[str, Any] | None = None,
    scenario: str | None = None,
    workspace: str | None = None,
    budget_task: str | None = None,
) -> str:
    """执行委派并渲染成回给主 Agent 的文本（受 token 上限约束）。"""
    result = delegate(
        request,
        parent_thread=parent_thread,
        model_factory=model_factory,
        profile=profile,
        grants=grants,
        scenario=scenario,
        workspace=workspace,
        budget_task=budget_task,
    )
    max_tokens = int(limits().get("subagent_return_tokens", 1500))
    return render_result(result, max_tokens)
