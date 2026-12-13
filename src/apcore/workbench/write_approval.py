"""改文件前停一次：主人点头，才真的写下去（契约 v21 第二十一节）。

**为什么要有这一层**：所有者 2026-12-13 定的口径——放行之后任务自己往前跑，
但**真要动文件之前要停一次**。理由很直白：写文件是唯一有外部副作用的动作，
查资料、生成方案、核对验收都可以自己跑完，写下去不行。

**停在哪**：执行到写文件那一步时，运行会挂在"等你处理"上，
原因写明是"要写哪个文件"。主人批准之后，任务从停住的地方接着跑。

**批准之后给的是什么**：一条**只对这条任务、这一版要求、管这几个工具**的
窄授权（不是把租户的大授权放大）。任务跑完它就没用了。

**不许做的事**：

1. 不许把批准变成"以后都别问"——窄授权只覆盖这一条任务这一版。
2. 不许在主人没点头之前就把文件写了。
3. 不许静默：批准失败要说明原因。
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from .. import contract, preauth, service
from ..records import Record
from ..tasks.continuation_models import ContinuationGrantChanges, ResumeContinuationRequest
from ..tenancy import Identity

#: 窄授权的有效期（天）。主人批过一次，够这次任务写完。
GRANT_DAYS = 7

#: 窄授权最多能用多少次（这条任务这一版里的工具调用次数上限）。
GRANT_MAX_CALLS = 20

#: 这些情况算"要主人点头才能写文件"。
WRITE_REASONS = {"authorization_required", "execution_requires_decision"}


class PendingWrite(Record):
    """一次等着主人点头的写文件。"""

    task_id: str
    run_id: str
    #: 要写的文件（相对工作区）。
    path: str
    #: 这条任务这一版用的工具（批准后授权覆盖的就是这些）。
    tools: tuple[str, ...] = ()
    #: 为什么停在这儿（人话）。
    reason: str = ""


class WriteApprovalOutcome(Record):
    """批准结果：批准了没有、为什么。"""

    approved: bool = False
    #: 人话：主人看到的那一句。
    message: str = ""
    #: 批准后任务接着跑（推进配置的阶段）。
    stage: str = ""


def _continuation_for(store, task_id):
    from ..tasks.continuation import list_continuations

    try:
        items = list_continuations(store, task_id)
    except Exception:  # noqa: BLE001 读不到推进记录＝没有等着批准的事
        return None
    for item in items:
        if item.disposition == "needs_decision" and item.reason_code in WRITE_REASONS:
            return item
    return None


def _plan_tools(store, run) -> tuple[str, ...]:
    """这次运行用到的工具（批准后授权就覆盖这些）。"""
    tools: set[str] = set()
    plan_id = getattr(run, "plan_id", None)
    if plan_id:
        try:
            plan = store.get_plan(plan_id)
        except Exception:  # noqa: BLE001 读不到方案就按运行配置里的工具算
            plan = None
        if plan is not None:
            tools.update(str(step.capability) for step in plan.steps)
    config = getattr(run, "execution_config", None)
    if config is not None:
        tools.update(str(name) for name in (config.tool_names or ()))
    tools.add("write_file")
    return tuple(sorted(tools))


def _pending_path(store, run, action) -> str:
    """这次写文件要写到哪个文件（相对工作区）。

    动作记录里只留了参数的摘要（不落原文），所以路径要从**方案**里找回来：
    动作的操作键形如 `plan:<方案>:<步骤>`，步骤的输入里写着写哪个文件。
    """
    parts = str(getattr(action, "operation_key", "") or "").split(":")
    if len(parts) < 3 or parts[0] != "plan":
        return ""
    try:
        plan = store.get_plan(parts[1])
    except Exception:  # noqa: BLE001 读不到方案就说清"不知道写哪儿"，不猜
        return ""
    for step in plan.steps:
        if step.id != parts[2]:
            continue
        binding = step.inputs.get("path")
        value = getattr(binding, "value", None)
        return str(value) if isinstance(value, str) else ""
    return ""


def pending_write(store, task_id: str) -> PendingWrite | None:
    """这条任务现在是不是卡在一次写文件上（卡在就是等着主人点头）。"""
    item = _continuation_for(store, task_id)
    if item is None or not item.run_id:
        return None
    run = store.get_run(item.run_id)
    if run.problem is not None and run.problem.business_decision is not None:
        return None  # 这不是授权问题，是业务判断问题，另有口径
    for action in store.run_actions(run.run_id):
        if action.tool != "write_file" or action.state != "intent" or action.reservation_ref is not None:
            continue
        path = _pending_path(store, run, action)
        if not path:
            continue
        return PendingWrite(task_id=task_id, run_id=run.run_id, path=path,
                            tools=_plan_tools(store, run), reason=item.reason_code)
    return None


def _grant_scope(task_id: str, revision_id: str, tools) -> list[str]:
    """窄授权的范围：这一条任务、这一版要求、这几个工具。

    范围形如 `tool.write_file.<任务>.<版本>.*`——只覆盖这一条任务这一版里
    这几个工具的调用，别的一概不管。
    """
    return [f"tool.{name}.{task_id}.{revision_id}.*" for name in sorted(set(tools))]


def approve_write(store, task, identity: Identity) -> WriteApprovalOutcome:
    """主人点头：登记窄授权，然后让任务从停住的地方接着跑。"""
    from ..tasks.continuation import resume_continuation

    task_id = task.task_id
    item = _continuation_for(store, task_id)
    if item is None:
        raise service.ServiceError(contract.ERROR_CONFLICT, "这条任务现在没有等你点头的写文件")
    pending = pending_write(store, task_id)
    if pending is None:
        raise service.ServiceError(contract.ERROR_CONFLICT, "这条任务现在没有等你点头的写文件")
    scope = _grant_scope(task_id, item.revision_id, pending.tools)
    deadline = (preauth.now() + timedelta(days=GRANT_DAYS)).isoformat()
    try:
        grant = preauth.register(
            scope=scope,
            expires_at=deadline,
            source="工作台：主人批准这条任务改文件",
            max_calls=GRANT_MAX_CALLS,
            granted_by=identity.principal,
            note=f"任务 {task_id}（第 {item.revision_id} 版）改文件：{pending.path}",
        )
    except preauth.PreAuthError as exc:
        raise service.ServiceError(contract.ERROR_INVALID, f"授权没登记成：{exc}") from exc
    try:
        resume_continuation(
            store, item.continuation_id,
            ResumeContinuationRequest(
                client_request_id=f"approve-write:{item.continuation_id}:{item.version}",
                expected_version=item.version,
                decision_ref=f"主人批准改文件：{pending.path}",
                grants=ContinuationGrantChanges(execution_grant_ref=grant.id)),
            actor=identity.principal)
    except Exception as exc:  # noqa: BLE001 续跑失败要说明原因，不静默
        raise service.ServiceError(contract.ERROR_CONFLICT,
                                   f"授权已登记，但任务没能接着跑：{exc}") from exc
    return WriteApprovalOutcome(approved=True,
                                message=f"已批准写入 {pending.path}，任务接着往下跑",
                                stage="executing")


def pending_for_task(store, task_id: str) -> PendingWrite | None:
    """对外用：这条任务有没有等着主人点头的写文件。"""
    try:
        return pending_write(store, task_id)
    except Exception:  # noqa: BLE001 读不到就不显示，不让界面挂掉
        return None


__all__ = ["GRANT_DAYS", "GRANT_MAX_CALLS", "PendingWrite", "WriteApprovalOutcome",
           "approve_write", "pending_for_task", "pending_write"]
