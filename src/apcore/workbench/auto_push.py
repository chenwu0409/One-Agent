"""放行之后，任务自己往前走（契约 v21 第二十一节）。

**为什么要有这一层**：所有者 2026-12-13 指出功能缺失——
在界面上把任务建好、提出请求、放行了，任务会停在"方案已出，等待执行"，
**不会自己往下跑完**。原因是后台那条"规划 → 执行 → 验收 → 交付"的自动推进链
（continuation）在工作台这条路上从没被打开过：没人开，也没人推。

**这一层做什么**：放行成功后，按任务上已有的事实派生一份推进配置并立刻启用，
后台的监管进程随后把它一路推到底。**它不发明新口径**——
推进配置用的是后台既有的那套机制（`tasks/continuation.py`），这里只负责"派生"。

**口径**：

1. **不新增授权**：规划与执行都用租户默认执行授权（默认租户是 PA-07 这一类）。
   覆盖不到就明确停在"需要你处理"，不静默换模型、不临时挑一条授权顶上。
2. **有产物才有验收**：任务得说清"做完放在哪个文件"（相对工作区），
   验收才有对象。说不清就不开自动推进，任务停在"方案已出，等待执行"，
   界面上写明为什么没开。
3. **写文件前要人批一次**：写文件是有外部副作用的动作，产品口径本来就是
   "写文件要人工确认"（`config/sandbox.yaml`）；执行授权只覆盖模型调用、
   不覆盖工具调用，所以第一次写文件就会把运行挂到"等你处理"。
   主人在「待我决定」里批了，才真的写下去。
4. **不静默失败**：开不了自动推进时，界面看到的是原因，不是空白。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .. import projects
from ..criteria import ArtifactRequirement, IndependentReview
from ..tasks.continuation_models import ContinuationPolicy, CreateContinuationRequest
from . import artifacts as artifact_paths

#: 自动推进时允许模型动用的能力（最多四个，这里只给两个）。
CAPABILITIES = ("read_file@v1", "write_file@v1")

#: 推进配置里最多列多少个可读文件（规划模型据此看项目里有什么）。
MAX_READ_PATHS = 50


def artifact_of(revision) -> str:
    """这条任务的产物放在哪个文件（相对工作区）。

    产物路径记在**这一版要求**里——那是唯一同时记着"要做什么"和"做完在哪"的地方：
    客户自己写的路径记在结构化验收检查里（`required_checks[*].path`）；
    服务端按标题派生的默认落点记在 `artifact_path`（契约 v24 第 24.4 节）。
    两条路取到的都要是**恰好一个**——一个都没有（没说）或多个（说不清）都算失败。
    """
    direct = str(getattr(revision, "artifact_path", "") or "").strip()
    if direct:
        return direct
    checks = tuple(getattr(revision, "required_checks", ()) or ())
    paths = {str(item.path) for item in checks if str(item.path or "").strip()}
    if len(paths) != 1:
        return ""
    return sorted(paths)[0]


def checks_for_criteria(criteria, artifact_path: str) -> tuple[ArtifactRequirement, ...]:
    """按验收要求生成结构化验收检查（客户端不选验收方法，这里派生）。

    每条验收要求配一条"需要人来核对"的检查：
    机器能核对的是"文件在不在、内容变没变"，判据本身要人看。
    """
    return tuple(
        ArtifactRequirement(
            path=artifact_path,
            criterion=IndependentReview(
                id=f"criterion-{index}", reason="这条验收要求需要人来核对"),
        )
        for index in range(1, len(tuple(criteria)) + 1)
    )


def rederive_checks(spec):
    """验收要求改了条数时，把派生出来的结构化验收检查按新的条数重算一遍。

    **为什么**：结构化检查是按"验收要求有几条"派生的（每条要求配一条检查）。
    客户改了要求、条数变了，旧检查就对不上了——服务端会直接拒绝这一版。
    这里按**同一个产物路径**重算：产物放哪是客户说好的，不因为改要求而变。
    """
    checks = tuple(getattr(spec, "required_checks", ()) or ())
    if not checks:
        return spec
    paths = {str(item.path) for item in checks}
    if len(paths) != 1:
        return spec
    if any(not isinstance(item.criterion, IndependentReview) for item in checks):
        # 不是这里派生的检查（别人自己写的），不动它。
        return spec
    return spec.model_copy(update={
        "required_checks": checks_for_criteria(spec.criteria, sorted(paths)[0])})


def merge_revision(base: dict, updates: dict):
    """合成新一版要求：旧版事实 + 客户改的部分。

    改验收要求时条数会变，派生出来的结构化检查必须按**新条数**重算，
    否则这一版在服务端对不上号（每条要求配一条检查），会被直接拒绝。
    """
    from ..tasks.models import RevisionSpec

    merged = {**base, **updates}
    checks = tuple(merged.get("required_checks") or ())
    if checks:
        paths = {str(item.path) for item in checks}
        if len(paths) == 1 and all(isinstance(item.criterion, IndependentReview)
                                  for item in checks):
            criteria = tuple(merged.get("criteria") or ())
            merged["required_checks"] = list(checks_for_criteria(criteria, sorted(paths)[0]))
    return RevisionSpec.model_validate(merged)


def _readable_files(workspace: str, artifact_path: str) -> tuple[str, ...]:
    """工作区里可读的文件（相对路径，最多 MAX_READ_PATHS 个）。

    规划模型只能读这里列出的文件——推进配置的"读边界"就是它的授权面。
    读边界按**工作区里实际有的文件**列（不限扩展名）：客户的项目里有什么，
    模型就能看什么；唯独产物文件本身不列（那是写出来的，不是读进来的）。
    """
    root = Path(workspace)
    if not root.is_dir():
        return ()
    found: list[str] = []
    try:
        for path in sorted(root.rglob("*")):
            if len(found) >= MAX_READ_PATHS:
                break
            if not path.is_file():
                continue
            if any(part.startswith(".") for part in path.relative_to(root).parts):
                continue
            relative = path.relative_to(root).as_posix()
            if relative == artifact_path:
                continue
            found.append(relative)
    except OSError:
        return tuple(found)
    return tuple(found)


def workspace_of(task) -> str:
    """任务的工作区：绑了目录用目录，没绑用默认产物目录（按项目区分）。"""
    project = projects.get_project(task.project_id) if task.project_id else None
    if project is None:
        return ""
    return artifact_paths.workspace_for(project)


def derive_policy(revision, task, authorization, model_key: str = "") -> tuple[ContinuationPolicy | None, str]:
    """按任务与授权派生推进配置。派生不出来就说明原因（不静默）。"""
    artifact = artifact_of(revision)
    if not artifact:
        return None, "没有说清产物放在哪个文件，验收没有对象"
    # 工作目录＝产物落点：绑了目录用项目目录，没绑目录用用户目录下的默认产物目录。
    # 项目目录登记了但已经不在盘上时，**也落默认目录继续做**
    # （所有者 2026-12-17 裁决二：没绑目录不卡住工作），绝不退到程序当前所在目录。
    workspace = workspace_of(task)
    if not workspace:
        project = projects.get_project(task.project_id) if task.project_id else None
        if project is None:
            return None, "任务没有落到项目上，没有地方放产物"
        return None, "这个项目没有可用的工作目录，产物无处可放"
    key = (str(model_key or "") or str(getattr(task, "model_key", "") or "")
           or str(getattr(authorization, "model_key", "") or ""))
    if not key:
        return None, "没有可用的模型"
    grant = str(getattr(authorization, "preauth_id", "") or "")
    if not grant:
        return None, "租户没有默认执行授权"
    policy = ContinuationPolicy(
        planning_model_key=key,
        planning_grant_ref=grant,
        execution_grant_ref=grant,
        allowed_capabilities=CAPABILITIES,
        source_ids=tuple(str(item.source_id) for item in
                         (getattr(revision, "source_refs", ()) or ())),
        read_paths=_readable_files(workspace, artifact),
        write_paths=(artifact,),
        dry=bool(getattr(authorization, "dry", False)),
    )
    return policy, ""


def open_push(store, task, revision, authorization, *, actor: str, model_key: str = ""):
    """开自动推进：派生配置 → 建立 → 启用。

    返回 `(continuation, reason)`：开成了 continuation 非空；
    开不成 reason 写明为什么（界面直接显示）。
    """
    from ..tasks.continuation import create_continuation, enable_continuation
    from ..tasks.continuation_models import ContinuationCommand

    policy, reason = derive_policy(revision, task, authorization, model_key)
    if policy is None:
        return None, reason
    try:
        item = create_continuation(
            store, task.task_id,
            CreateContinuationRequest(
                client_request_id=f"auto-push:{task.task_id}:{revision.revision_id}",
                expected_revision_id=revision.revision_id,
                policy=policy),
            actor=actor)
    except Exception as exc:  # noqa: BLE001 开不成要说明原因，不静默
        return None, f"自动推进没开成：{exc}"
    try:
        item = enable_continuation(
            store, item.continuation_id,
            ContinuationCommand(
                client_request_id=f"auto-push-enable:{item.continuation_id}",
                expected_version=item.version))
    except Exception as exc:  # noqa: BLE001 同上
        return item, f"自动推进开了但没能启用：{exc}"
    return item, ""


def stage_of(item, run=None) -> tuple[str, str]:
    """推进配置现在到哪一步了（机器读 + 人话）。

    **按事实判，不按内部状态词判**：有没有交付、跑到哪儿、规划作业在不在，
    都是已经落库的事实。人话标签是界面直接显示的那一句。

    | 阶段 | 什么时候 |
    | --- | --- |
    | `planning` | 有规划作业在跑 |
    | `executing` | 有运行在跑 |
    | `waiting_decision` | 停在要人拍板的地方（改文件前、验收待接受） |
    | `delivered` | 已经有交付物了，等人核对 |
    """
    if item is None:
        return "", ""
    disposition = str(getattr(item, "disposition", "") or "")
    # 交付物已经记下来了：主人要做的是核对，不是继续等。
    if getattr(item, "delivery_id", None):
        return "delivered", "已交付，待你核对"
    if disposition == "needs_decision":
        return "waiting_decision", "等待你处理"
    if getattr(item, "run_id", None):
        status = str(getattr(run, "status", "") or "")
        if status == "waiting_decision":
            return "waiting_decision", "等待你处理"
        return "executing", "执行中"
    if getattr(item, "planning_job_id", None) or getattr(item, "planning_job_ids", ()):
        return "planning", "规划中"
    if getattr(item, "enabled", False):
        return "enabled", "已开始推进"
    if disposition == "closed":
        return "delivered", "已交付，待你核对"
    reason = str(getattr(item, "reason_code", "") or "")
    if reason == "configured":
        return "configured", "已配置，待启动"
    return "", ""


def artifact_location(task, artifact: str) -> str:
    """产物放在哪（人话：目录位置）。

    绑了目录的项目说项目目录；没绑目录的说用户目录下的默认产物目录。
    """
    if not artifact:
        return ""
    workspace = workspace_of(task)
    return workspace


__all__ = [
    "CAPABILITIES", "MAX_READ_PATHS", "artifact_of", "checks_for_criteria",
    "derive_policy", "open_push", "stage_of", "workspace_of",
]
