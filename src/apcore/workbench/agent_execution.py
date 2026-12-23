"""「执行期模型执行」这一档的放行与推进（E2 段 4，路线 A 的工作台入口）。

**为什么要有这一档**：E1 的读数查出「任务执行期不调模型、已发布经验的正文到不了
写报告的模型」这两条缺口。路线 A 把它们补上：执行期由模型自己读材料、自己写产物，
遇到适用的已发布经验可以**自己**去读正文。客户在提出启动请求时挑这一档，
产品就走这条路；不挑就是**按计划执行**（默认，行为与从前一模一样）。

**放行在这一档里就是那一次点头**：这一档没有"先放行、再单独点头改文件"这两步——
放行本身就是有权的人对"这条任务这一版改产物文件"的点头，所以这一档登记的授权
**只覆盖这一条任务这一版的这几个工具**（窄授权，任务跑完就没用了）。
「按计划执行」那一档仍然保留"改文件前再停一次"（契约 v21 第二十一节），口径不变。

**不许做的事**：

1. 不许静默降级：这一档缺什么就说清缺什么，**不**悄悄改走"按计划执行"；
2. 不许静默换模型：模型仍按既有口径取（请求钉的 → 任务钉的 → 租户默认 → 服务端默认），
   覆盖不到就明确拒绝；
3. 不许越界授权：窄授权只覆盖这一条任务这一版的这几个工具，不放大租户的大授权。
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

from .. import preauth

#: 这一档执行期用到的工具（窄授权就覆盖这些）。
#:
#: 这一份必须与执行器给模型的那几个工具**对齐**（``execution/langchain_agent.py``
#: 里挂给模型的就是这四个文件工具 ＋ 读经验这一个）。
#: 少一个就等于把模型能调的某个工具挡在授权门外——模型调它会被授权闸拦下，
#: 整次运行因此失败。
AGENT_TOOLS = ("read_file", "read_file_chunk", "summarize_sales_csv", "write_file",
               "read_experience")

#: 窄授权最多能用多少次（这条任务这一版里的调用次数上限）。
GRANT_MAX_CALLS = 60

#: 窄授权的有效期（天）。主人放行过一次，够这次任务跑完。
GRANT_DAYS = 7


def _grant_scope(task_id: str, revision_id: str, model_key: str) -> list[str]:
    """窄授权的范围：这一条任务、这一版要求、这几个工具，外加这次用的模型。

    范围形如 `tool.write_file.<任务>.<版本>.*`——只覆盖这一条任务这一版里
    这几个工具的调用，别的一概不管。
    """
    scopes = [f"tool.{name}.{task_id}.{revision_id}.*" for name in AGENT_TOOLS]
    scopes.append("model." + model_key)
    return scopes


def _register_grant(store: Any, task_id: str, revision_id: str, model_key: str,
                    *, actor: str, path: str, budget_from: str = "") -> Any:
    """登记这一档用的窄授权（放行＝那一次点头）。

    **预算照抄租户默认授权**：这一档不能因为"自己登记了一条新授权"就把
    token 与金额的上限放开——租户当初批的上限是多少，这一档就是多少
    （次数另有一个更小的上限，见 ``GRANT_MAX_CALLS``）。
    """
    deadline = (preauth.now() + timedelta(days=GRANT_DAYS)).isoformat()
    max_calls = GRANT_MAX_CALLS
    max_cost_cny = 0.0
    max_tokens = 0
    base = preauth.get(budget_from) if budget_from else None
    if base is not None:
        max_cost_cny = float(base.max_cost_cny or 0.0)
        max_tokens = int(base.max_tokens or 0)
        if base.max_calls > 0:
            max_calls = min(max_calls, int(base.max_calls))
    return preauth.register(
        scope=_grant_scope(task_id, revision_id, model_key),
        expires_at=deadline,
        source="工作台：主人放行这条任务按「执行期模型执行」推进",
        max_calls=max_calls,
        max_cost_cny=max_cost_cny,
        max_tokens=max_tokens,
        granted_by=actor,
        note=f"任务 {task_id}（第 {revision_id} 版）执行期模型执行并写产物：{path}",
    )


def release_as_agent(store, task, revision, *, request, authorization, model_key: str,
                     actor: str) -> tuple[Any, str]:
    """按「执行期模型执行」这一档推进。

    返回 `(运行, 说明)`：开成了运行非空；开不成说明写明为什么（界面直接显示）。
    """
    from ..execution.langchain_agent import run_langchain
    from ..fake import fake_factory
    from ..settings import limits
    from . import auto_push

    artifact = auto_push.artifact_of(revision)
    if not artifact:
        return None, "没有说清产物放在哪个文件，这一档没法执行期写产物"
    workspace = auto_push.workspace_of(task)
    if not workspace:
        return None, "这个任务没有落到项目上，没有可用的工作目录"
    root = Path(workspace)
    if not root.is_dir():
        return None, "这个项目的目录现在不在盘上，没有地方放产物"
    try:
        grant = _register_grant(store, task.task_id, revision.revision_id, model_key,
                                actor=actor, path=artifact,
                                budget_from=str(getattr(authorization, "preauth_id", "") or ""))
    except preauth.PreAuthError as exc:
        return None, f"这次授权没登记成：{exc}"
    dry = bool(getattr(authorization, "dry", False))
    try:
        run = store.create_run(task.task_id, revision.revision_id, "langchain-v1",
                               client_request_id=f"agent-release:{request.request_id}")
    except Exception as exc:  # noqa: BLE001 建不出运行要说明原因，不静默
        return None, f"这次执行没开成：{exc}"
    try:
        result = run_langchain(store, run.run_id, owner="workbench:" + actor,
                               lease_seconds=float(limits().get("run_lease_seconds", 300)),
                               workspace=root, preauth_id=grant.id, model_key=model_key,
                               model_factory=fake_factory() if dry else None, dry=dry)
    except Exception as exc:  # noqa: BLE001 执行期出问题要说明原因，不静默
        return None, f"执行期模型执行没跑成：{exc}"
    return result, "已按「执行期模型执行」推进"


__all__ = ["AGENT_TOOLS", "GRANT_DAYS", "GRANT_MAX_CALLS", "release_as_agent"]
