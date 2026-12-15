"""任务走到哪一步了（契约 v42 第四十二节）。

为什么要有它：任务跑起来了，主人只看到"进行中"，**看不到第几步过了、第几步卡着**。

口径四条：

1. **步骤来自计划**：任务跑起来时定下的计划步骤——**目标**就是要人看的那句话。
2. **状态来自执行痕迹**：哪一步跑过、哪一步跳过、哪一步卡住——照执行痕迹说，不猜。
3. **没有计划就没有步骤**：还没规划出方案的任务，**不摆**一份编出来的清单。
4. **按任务归属判可见**：能看这个任务，就能看它的步骤。
   这一栏是**交付进度**，不是内部思考过程——所以不带"人批准"权限也能看。
"""
from __future__ import annotations

from ..records import Record
from ..tasks import service as tasks

#: 执行痕迹里的状态 → 人话。
STATUS_LABELS: dict[str, str] = {
    "running": "进行中",
    "succeeded": "已完成",
    "skipped": "已跳过",
    "blocked": "已卡住",
}

#: 还没轮到的那一步。
STATUS_NOT_STARTED = "not_started"
STATUS_NOT_STARTED_LABEL = "还没开始"


class TaskStepView(Record):
    """计划里的一步。"""

    step_id: str
    title: str
    status: str
    status_label: str


class TaskSteps(Record):
    """一个任务的步骤清单。"""

    task_id: str
    items: tuple[TaskStepView, ...] = ()


def build(task_id: str, identity) -> TaskSteps:
    """这个任务走到哪一步了。"""
    plans = tasks.list_plans(task_id, identity)
    if not plans:
        # 没有计划 → 没有步骤。界面据此不摆这一块。
        return TaskSteps(task_id=task_id, items=())
    plan = plans[0]
    # 执行痕迹按步号归拢：**最近一次**跑过的那次说了算（同一任务可以跑多遍）。
    attempts: dict[str, str] = {}
    for run in tasks.list_runs(task_id, identity).items:
        for attempt in tasks.latest_steps(run.run_id, identity):
            attempts.setdefault(attempt.step_id, attempt.status)
    items = []
    for step in plan.steps:
        status = attempts.get(step.id, STATUS_NOT_STARTED)
        items.append(
            TaskStepView(
                step_id=step.id,
                title=step.objective,
                status=status,
                status_label=STATUS_LABELS.get(status, STATUS_NOT_STARTED_LABEL),
            )
        )
    return TaskSteps(task_id=task_id, items=tuple(items))
