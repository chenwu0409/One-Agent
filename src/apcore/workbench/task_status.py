"""任务状态：按已落库的事实说「是否启动、是否结束」。

**为什么要有这一层**：所有者 2026-12-12 实测报过——
「我刚建立了一个任务，但不知道任务的状态，是否启动，是否结束等」。
界面当时只能显示创建时间，状态得靠人去别处找。

**事实来源只有三样**（都在任务库里，不是界面自己猜的）：

| 事实 | 回答什么 |
| --- | --- |
| 运行记录（`Run`／`RunStatus`） | 有没有跑起来、跑到哪儿了、有没有收尾 |
| 推进请求（`StartRequest`） | 有没有人提出过推进、有没有人放行 |
| 规划作业（`PlanningJob`） | 放行之后规划走到哪儿了 |

**口径**（契约 v20 第二十节）：

1. 界面只问两件事：**有没有启动**、**结束了没有**。
2. 状态词只在这里定一处，界面直接显示，不自己翻译。
3. 正在跑的事最要紧：有运行在进行就报「进行中」，哪怕同时有人在提新的推进请求。
4. 什么都没有就是「已建立，尚未启动」——**建立任务不等于任务开始跑**。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from .. import contract
from ..records import Record
from ..tenancy import Identity

# --------------------------------------------------------------------------
# 状态档位（对外视图给的是业务说法，不是内部状态词）
# --------------------------------------------------------------------------

#: 任务建立了，但还没开始跑。
STATUS_NOT_STARTED = "not_started"
#: 有人提了推进请求，等有权的人放行。
STATUS_WAITING_RELEASE = "waiting_release"
#: 已放行，规划在跑。
STATUS_PLANNING = "planning"
#: 方案已出，等着执行。
STATUS_PLAN_READY = "plan_ready"
#: 有运行正在进行。
STATUS_RUNNING = "running"
#: 停在要人拍板的地方。
STATUS_WAITING_DECISION = "waiting_decision"
#: 这一轮跑完了。
STATUS_ENDED = "ended"
#: 这一轮出错了。
STATUS_FAILED = "failed"
#: 这一轮被叫停了（主人手动喊停的）。
STATUS_STOPPED = "stopped"
#: 因改目标停在半路（契约 v46 第四十五节）。
#:
#: 与「已叫停」**分开**：已叫停＝主人手动叫停那一轮；
#: 已中断＝主人改了目标，正在进行的那一件停在半路。
STATUS_INTERRUPTED = "interrupted"

#: 状态的人话标签：页面、SDK、日志统一用这套说法。
STATUS_LABELS: dict[str, str] = {
    STATUS_NOT_STARTED: "已建立，尚未启动",
    STATUS_WAITING_RELEASE: "等待放行，尚未启动",
    STATUS_PLANNING: "规划中",
    STATUS_PLAN_READY: "方案已出，等待执行",
    STATUS_RUNNING: "进行中",
    STATUS_WAITING_DECISION: "等待你处理",
    STATUS_ENDED: "已结束",
    STATUS_FAILED: "已失败",
    STATUS_STOPPED: "已叫停",
    STATUS_INTERRUPTED: "已中断",
}

#: 这些状态算「已经结束」——事情有结论了。
FINISHED_STATUSES = frozenset({STATUS_ENDED, STATUS_FAILED, STATUS_STOPPED})

#: 运行记录里算「还在动」的几种。
_ACTIVE_RUN_STATUSES = frozenset({"queued", "running", "recovering"})


class TaskStatus(Record):
    """一个任务现在的处境（对外视图）。"""

    #: 状态档位（机器读）。
    status: str = STATUS_NOT_STARTED
    #: 状态的人话标签（界面直接显示）。
    status_label: str = STATUS_LABELS[STATUS_NOT_STARTED]
    #: 有没有启动过（跑起来过没有）。
    started: bool = False
    #: 有没有结束（这件事有结论了没有）。
    finished: bool = False
    #: 最近一次变化的时间。
    updated_at: datetime | None = None
    #: 自动推进现在到哪一步（机器读；没开自动推进就是空）。
    push_stage: str = ""
    #: 自动推进这一步的人话（界面直接显示）。
    push_stage_label: str = ""
    #: 产物放在哪个文件（相对工作区）；没有产物就是空。
    artifact_path: str = ""
    #: 产物落在哪个目录（人话：项目目录或用户目录下的默认产物目录）。
    artifact_location: str = ""


def _as_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def _latest(*values: Any) -> datetime | None:
    items = [item for item in (_as_datetime(value) for value in values) if item is not None]
    return max(items) if items else None


def _status(status: str, *, started: bool, finished: bool,
            label: str = "", updated_at: datetime | None = None) -> TaskStatus:
    return TaskStatus(
        status=status,
        status_label=label or STATUS_LABELS.get(status, ""),
        started=started,
        finished=finished,
        updated_at=updated_at,
    )


def status_from_facts(
    *,
    runs: Iterable[Any] = (),
    starts: Iterable[Any] = (),
    jobs: Iterable[Any] = (),
    task_created_at: datetime | None = None,
    updated_at: datetime | None = None,
    interrupted_at: datetime | None = None,
) -> TaskStatus:
    """按三类事实算出任务现在的处境。

    判定顺序（先看"还在动的事"，再看"最近发生的事"）：

    0. **因改目标停在半路** → **已中断**（契约 v46 第四十五节）：
       主人改了目标、那一轮停在半路，而且还没有按新目标重开一轮；
    1. 有运行在进行 → **进行中**（跑着就是跑着，哪怕同时有人在提新的推进请求）；
    2. 有运行停在要人拍板的地方 → **等待你处理**；
    3. 有规划作业在跑 → **规划中**；规划缺材料 → **等待你处理**；
    4. 都没有了，看**最近发生的那件事**：
       推进请求／规划方案／收尾的运行，谁最近谁说了算。
    """
    runs = list(runs)
    starts = list(starts)
    jobs = list(jobs)

    run_statuses = [str(getattr(run, "status", "") or "") for run in runs]
    job_statuses = [str(getattr(job, "status", "") or "") for job in jobs]
    start_statuses = [str(getattr(request, "status", "") or "") for request in starts]

    # 有没有启动过：有运行、有放行过的请求，或有规划作业——都算"动过了"。
    ever_started = bool(runs) or any(status == "released" for status in start_statuses) or bool(jobs)

    stamp = _latest(task_created_at, updated_at)

    # 0) 改目标停在半路：没有比这更新的一轮，就还停在这儿。
    if interrupted_at is not None:
        newer = [run for run in runs
                 if (_as_datetime(getattr(run, "created_at", None)) or interrupted_at) > interrupted_at]
        if not newer:
            return _status(STATUS_INTERRUPTED, started=True, finished=False,
                           updated_at=interrupted_at)

    # 1) 还在跑的事最要紧。
    if any(status in _ACTIVE_RUN_STATUSES for status in run_statuses):
        return _status(STATUS_RUNNING, started=True, finished=False, updated_at=stamp)
    if "waiting_decision" in run_statuses:
        return _status(STATUS_WAITING_DECISION, started=True, finished=False, updated_at=stamp)
    # 2) 规划阶段。
    if "running" in job_statuses:
        return _status(STATUS_PLANNING, started=True, finished=False, updated_at=stamp)
    if "needs_context" in job_statuses:
        return _status(STATUS_WAITING_DECISION, started=True, finished=False, updated_at=stamp)

    # 3) 最近发生的那件事说了算。
    events: list[tuple[datetime | None, int, TaskStatus]] = []
    for request in starts:
        when = _latest(getattr(request, "released_at", None), getattr(request, "requested_at", None))
        kind = str(getattr(request, "status", "") or "")
        if kind == "waiting_release":
            status = _status(
                STATUS_WAITING_RELEASE, started=ever_started, finished=False,
                label=("等待放行：这次推进还没开始" if ever_started
                       else STATUS_LABELS[STATUS_WAITING_RELEASE]),
                updated_at=when)
        elif kind == "declined":
            status = _status(
                STATUS_NOT_STARTED, started=ever_started, finished=False,
                label="推进请求已被拒绝，尚未启动", updated_at=when)
        else:  # released：放行了但还没看到规划作业
            status = _status(
                STATUS_PLANNING, started=True, finished=False,
                label="已放行，等待开始", updated_at=when)
        events.append((when, 2, status))
    for job in jobs:
        when = _latest(getattr(job, "finished_at", None), getattr(job, "created_at", None))
        kind = str(getattr(job, "status", "") or "")
        if kind == "proposed":
            status = _status(STATUS_PLAN_READY, started=True, finished=False, updated_at=when)
        elif kind == "canceled":
            status = _status(STATUS_STOPPED, started=True, finished=True,
                             label="规划已取消", updated_at=when)
        else:
            status = _status(STATUS_PLANNING, started=True, finished=False, updated_at=when)
        events.append((when, 1, status))
    for run in runs:
        when = _as_datetime(getattr(run, "created_at", None))
        kind = str(getattr(run, "status", "") or "")
        if kind == "ended":
            status = _status(STATUS_ENDED, started=True, finished=True, updated_at=when)
        elif kind == "failed":
            status = _status(STATUS_FAILED, started=True, finished=True, updated_at=when)
        elif kind == "stopped":
            if getattr(run, "interrupted", False):
                # 因改目标停在半路：与主人手动叫停分开说。
                status = _status(STATUS_INTERRUPTED, started=True, finished=False, updated_at=when)
            else:
                status = _status(STATUS_STOPPED, started=True, finished=True, updated_at=when)
        else:
            status = _status(STATUS_RUNNING, started=True, finished=False, updated_at=when)
        events.append((when, 0, status))

    if not events:
        return _status(STATUS_NOT_STARTED, started=False, finished=False, updated_at=stamp)

    floor = datetime.min.replace(tzinfo=timezone.utc)
    newest = max(events, key=lambda item: (item[0] is not None, item[0] or floor, item[1]))
    result = newest[2]
    if result.updated_at is None:
        result = result.model_copy(update={"updated_at": stamp})
    return result


def _latest_event_time(store, task_id: str) -> datetime | None:
    """任务最近一次落事实的时间（事件流水里的最后一条）。"""
    try:
        with store._connection() as conn:
            row = conn.execute(
                "SELECT created_at FROM events WHERE task_id=? ORDER BY created_at DESC LIMIT 1",
                (task_id,)).fetchone()
    except Exception:  # noqa: BLE001 事件流水读不到不算失败，退回创建时间
        return None
    return _as_datetime(row[0]) if row else None


def push_facts(store, task) -> dict[str, str]:
    """自动推进的事实：到哪一步了、产物放在哪。

    **只按已落库的事实说话**：推进配置（`TaskContinuation`）里有没有规划作业、
    有没有运行、有没有交付物，都是记着的；产物位置取自验收要求里记的产物路径。
    """
    from ..tasks.continuation import list_continuations
    from . import auto_push

    facts = {"push_stage": "", "push_stage_label": "", "artifact_path": "",
             "artifact_location": ""}
    try:
        items = list_continuations(store, getattr(task, "task_id", ""))
    except Exception:  # noqa: BLE001 读不到推进记录不算失败，退回"没开推进"
        items = ()
    revision_id = getattr(task, "current_revision_id", "")
    if revision_id:
        try:
            revision = store.get_revision(revision_id)
        except Exception:  # noqa: BLE001 同上
            revision = None
        if revision is not None:
            artifact = auto_push.artifact_of(revision)
            if artifact:
                facts["artifact_path"] = artifact
                facts["artifact_location"] = auto_push.artifact_location(task, artifact)
    if not items:
        return facts
    item = items[0]
    run = None
    if getattr(item, "run_id", None):
        try:
            run = store.get_run(item.run_id)
        except Exception:  # noqa: BLE001 读不到运行就按推进配置本身判
            run = None
    stage, label = auto_push.stage_of(item, run)
    facts["push_stage"] = stage
    facts["push_stage_label"] = label
    return facts


def status_in_store(store, task) -> TaskStatus:
    """按任务库里已有的事实算这条任务现在的处境。"""
    from ..tasks.planning_jobs import list_jobs
    from ..tasks.start_requests import list_start_requests

    task_id = getattr(task, "task_id", "")
    runs = store.list_runs(task_id, 50).items
    starts = list_start_requests(store, task_id)
    jobs = list_jobs(store, task_id)
    result = status_from_facts(
        runs=runs, starts=starts, jobs=jobs,
        task_created_at=getattr(task, "created_at", None),
        updated_at=_latest_event_time(store, task_id),
        interrupted_at=getattr(task, "interrupted_at", None),
    )
    facts = push_facts(store, task)
    # 自动推进在跑的时候，状态说的是**这一段**：规划中／执行中／等你处理。
    stage = facts["push_stage"]
    if result.status == STATUS_INTERRUPTED:
        # 改目标停在半路时，自动推进那一段的话**不盖掉它**：
        # 任务现在的处境是「已中断」，不是「进行中」（契约 v46 第四十五节）。
        return result.model_copy(update=facts)
    if stage in {"planning", "executing", "enabled"}:
        result = result.model_copy(update={
            "status": STATUS_RUNNING, "status_label": STATUS_LABELS[STATUS_RUNNING],
            "started": True, "finished": False,
        })
    elif stage == "waiting_decision":
        result = result.model_copy(update={
            "status": STATUS_WAITING_DECISION,
            "status_label": STATUS_LABELS[STATUS_WAITING_DECISION],
            "started": True, "finished": False,
        })
    elif stage == "delivered":
        result = result.model_copy(update={
            "status": STATUS_ENDED, "status_label": "已交付，待你核对",
            "started": True, "finished": True,
        })
    return result.model_copy(update=facts)


def status_for_task(task, identity: Identity) -> TaskStatus:
    """一条任务的现状（对外视图用）。"""
    from ..tasks import service as task_service

    with task_service._store(identity, contract.SCOPE_READ) as store:
        return status_in_store(store, task)


def statuses_for_tasks(tasks, identity: Identity) -> dict[str, TaskStatus]:
    """一批任务的现状（列表页用——一次开库，批量算完）。"""
    from ..tasks import service as task_service

    with task_service._store(identity, contract.SCOPE_READ) as store:
        return {task.task_id: status_in_store(store, task) for task in tasks}


__all__ = [
    "FINISHED_STATUSES", "STATUS_FAILED", "STATUS_ENDED", "STATUS_INTERRUPTED", "STATUS_LABELS",
    "STATUS_NOT_STARTED", "STATUS_PLANNING", "STATUS_PLAN_READY", "STATUS_RUNNING",
    "STATUS_STOPPED", "STATUS_WAITING_DECISION", "STATUS_WAITING_RELEASE",
    "TaskStatus", "status_for_task", "status_from_facts", "status_in_store",
    "statuses_for_tasks",
]
