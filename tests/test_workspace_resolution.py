"""工作目录的一套口径：任务的工作目录＝产物落点；客户自己的文件是另一回事。

**这里守的是什么**：早先有几处判"项目目录可用"写成 `Path(project.root).is_dir()`。
项目没登记目录时这个值是**空串**，而 `Path("")` 解析成**程序当前所在目录**——
于是工作目录会算成产品仓库根（开发期）或者安装目录（发行版）。

现在的口径（所有者 2026-12-17 裁决二：**没绑目录不卡住**）：

| 要什么 | 用哪个 | 没绑目录时 | 目录登记了但没了 |
| --- | --- | --- | --- |
| 产物落在哪／任务的工作目录 | `workspace_root()`、`workspace_for()` | 用户目录下的默认产物目录（按项目区分） | 同样落默认产物目录，并告知用户 |
| 客户自己的文件在哪 | `bound_root()` | **没有**（读不到客户目录里的文件） | **没有** |

**任何一种情况都不许退到程序当前所在目录**；材料调取缺目录时**不挡路**，
只是这一步做不了（会话上写明原因）。

不联网、不调模型；只用合成替身。
"""
from m2_test_support import deny_real_network
from pathlib import Path
import shutil

import pytest

from apcore import projects
from apcore.tasks.store import Conflict
from apcore.workbench import artifacts


@pytest.fixture(autouse=True)
def _fake_home(tmp_path, monkeypatch):
    """默认产物目录落在临时目录里，不往主人真实的用户目录里写东西。"""
    home = tmp_path / "userhome"
    (home / "Documents").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setenv("AP_HOME", str(tmp_path / "private"))
    return home


def unbound_project(name="无目录项目"):
    """登记一个**没有绑定目录**的项目（工作台允许这样建）。"""
    return projects.create_project(
        name=name, root="", allow_unbound=True, client_request_id=f"unbound:{name}",
    )


def bound_project(tmp_path, name="有目录项目"):
    root = tmp_path / "project"
    root.mkdir(exist_ok=True)
    project = projects.create_project(
        name=name, root=str(root), client_request_id=f"bound:{name}",
    )
    return project, root


def make_task(project):
    """建一条落在该项目上的任务。"""
    from apcore.sdk.client import LocalClient
    from apcore.tasks.api_models import CreateTaskRequest
    from apcore.tasks.models import RevisionSpec
    from apcore.criteria import ArtifactRequirement, TextContains

    local = LocalClient()
    return local.create_task(CreateTaskRequest(
        client_request_id="create", title="workspace task", project_id=project.id,
        spec=RevisionSpec(request_text="Deliver a report", objective="Report",
                          criteria=("Exact required content",),
                          required_checks=(ArtifactRequirement(
                              path="report.txt",
                              criterion=TextContains(id="criterion-1", text="verified-content")),))))


# ------------------------------------------------------------- 产物落在哪

def test_unbound_project_lands_in_its_own_default_directory():
    """没绑目录的项目：产物落在用户目录下、按项目区分的默认目录里。"""
    project = unbound_project()
    landing = artifacts.workspace_root(project)
    assert landing == artifacts.default_root() / artifacts.safe_folder(project.name)
    assert artifacts.default_root() in landing.parents
    # 关键：不许退到程序当前所在目录（开发期那就是产品仓库根）。
    assert landing.resolve() != Path.cwd()


def test_bound_project_lands_in_the_project_directory(tmp_path):
    project, root = bound_project(tmp_path)
    assert artifacts.workspace_root(project) == root.resolve()
    assert artifacts.workspace_for(project) == str(root.resolve())


def test_a_deleted_project_directory_falls_back_to_the_default_directory_and_says_so(tmp_path):
    """目录登记了但已经不在盘上：落默认目录继续做，并说清为什么（不卡住）。"""
    project, root = bound_project(tmp_path)
    shutil.rmtree(root)
    fallback = (artifacts.default_root() / artifacts.safe_folder(project.name)).resolve()
    assert artifacts.workspace_root(project) == fallback
    # 客户自己的文件仍然读不到——那是另一件事。
    assert artifacts.bound_root(project) is None
    assert artifacts.workspace_for(project) == str(fallback)
    state = artifacts.workspace_state(project)
    assert state is not None and state.degraded is True
    assert "不在本机上" in state.note


def test_the_chat_path_keeps_working_when_the_directory_is_gone(tmp_path):
    """对话那条路也不许把工作目录退成产品仓库根——落默认目录继续做，并告知。"""
    from apcore import service

    project, root = bound_project(tmp_path)
    shutil.rmtree(root)
    fallback = (artifacts.default_root() / artifacts.safe_folder(project.name)).resolve()
    assert service._project_workspace(project) == str(fallback)
    note = service._workspace_note(project)
    assert "不在本机上" in note
    # 关键：绝不落进程序当前所在目录（开发期那就是产品仓库根）。
    assert Path(service._project_workspace(project)).resolve() != Path.cwd()


# ------------------------------------------- 客户自己的文件是另一件事

def test_unbound_project_has_no_customer_files_to_read():
    """没绑目录的项目：读不到客户自己目录里的文件（材料调取就是这一类）。"""
    project = unbound_project()
    assert artifacts.bound_root(project) is None
    assert artifacts.bound_root(None) is None


def test_intake_lookup_is_skipped_when_the_project_has_no_directory():
    """建任务时调取材料：没绑目录就**不挡路**——这一步跳过，原因写在会话上。"""
    from apcore.tasks.intake_lookup import configure, IntakeLookupPolicy
    from apcore.tasks.store import TaskStore

    project = unbound_project(name="无目录材料项目")
    store = TaskStore()
    session = type("S", (), {})()
    session.session_id = "s1"
    session.reserved_task_id = "t1"
    session.project_id = project.id
    with store._connection(write=True) as conn:
        lookup_id = configure(store, conn, session, IntakeLookupPolicy(paths=("notes.txt",), preauth_id="g"))
    assert lookup_id is None


# --------------------------------------------- 任务侧不许直接读 project.root

def test_task_side_never_reads_the_project_root_directly():
    """守住"别再直接读 project.root"这条：任务侧一律走 artifacts 的口径函数。"""
    sources = (
        "src/apcore/tasks/intake_lookup.py",
        "src/apcore/tasks/continuation.py",
        "src/apcore/tasks/repair_evidence.py",
        "src/apcore/tasks/supervision.py",
        "src/apcore/tasks/repair.py",
        "src/apcore/tasks/service.py",
        "src/apcore/verification/automation.py",
        "src/apcore/verification/check_dispatch.py",
        "src/apcore/verification/automatic.py",
        "src/apcore/workbench/auto_push.py",
    )
    root = Path(__file__).resolve().parents[1]
    for name in sources:
        text = (root / name).read_text(encoding="utf-8")
        assert "Path(project.root)" not in text, name
        assert "Path(item.project.root)" not in text, name


# ------------------------------------------------- 任务推进的工作目录

def _policy():
    from apcore.tasks.continuation_models import ContinuationPolicy

    return ContinuationPolicy(
        planning_model_key="m27", planning_grant_ref="g", execution_grant_ref="g",
        allowed_capabilities=("write_file@v1",), source_ids=(), read_paths=(),
        write_paths=("report.txt",), dry=False)


def test_continuation_for_an_unbound_project_uses_the_default_directory():
    """没绑目录的项目：任务照样能推进，工作目录是默认产物目录。"""
    from apcore.tasks.continuation import create_continuation
    from apcore.tasks.continuation_models import CreateContinuationRequest
    from apcore.tasks.store import TaskStore

    project = unbound_project(name="无目录任务项目")
    task = make_task(project)
    request = CreateContinuationRequest(
        client_request_id="delegate", expected_revision_id=task.current_revision_id, policy=_policy())
    item = create_continuation(TaskStore(), task.task_id, request, actor="tester")
    assert Path(item.workspace) == (artifacts.default_root() / artifacts.safe_folder(project.name)).resolve()
    # 续跑时的范围核对：登记的工作目录和当前落点一致，不会误报"项目位置已变化"。
    assert artifacts.workspace_root(project).resolve() == Path(item.workspace).resolve()


def test_continuation_uses_the_default_directory_when_the_project_directory_is_gone(tmp_path):
    """目录没了：落默认目录继续推进（不卡住），工作目录随之改落点。"""
    from apcore.tasks.continuation import create_continuation
    from apcore.tasks.continuation_models import CreateContinuationRequest
    from apcore.tasks.store import TaskStore

    project, root = bound_project(tmp_path, name="目录没了的项目")
    task = make_task(project)
    shutil.rmtree(root)
    request = CreateContinuationRequest(
        client_request_id="delegate", expected_revision_id=task.current_revision_id, policy=_policy())
    item = create_continuation(TaskStore(), task.task_id, request, actor="tester")
    assert Path(item.workspace) == (artifacts.default_root() / artifacts.safe_folder(project.name)).resolve()


def test_auto_push_keeps_working_when_the_project_directory_is_gone(tmp_path):
    """目录没了不是推进的拦路虎：工作目录落默认目录，原因里不许拿"目录"当挡箭牌。"""
    from apcore.workbench import auto_push
    from apcore.criteria import ArtifactRequirement, TextContains

    project, root = bound_project(tmp_path, name="目录没了的推进项目")
    shutil.rmtree(root)

    class _Revision:
        artifact_path = "交付-报告.md"
        required_checks = (ArtifactRequirement(
            path="交付-报告.md", criterion=TextContains(id="c1", text="x")),)

    class _Task:
        project_id = project.id
        model_key = "m27"

    policy, reason = auto_push.derive_policy(_Revision(), _Task(), None)
    # 没有模型授权这一项会先挡住推进；工作目录这一段不该再拿"目录不在"当理由。
    assert policy is None
    assert "目录" not in reason
    assert auto_push.workspace_of(_Task()) == str(
        (artifacts.default_root() / artifacts.safe_folder(project.name)).resolve())


def test_auto_push_for_an_unbound_project_uses_the_default_directory():
    """没绑目录的项目：开得了自动推进，工作目录是默认产物目录。"""
    from apcore.workbench import auto_push
    from apcore.criteria import ArtifactRequirement, TextContains

    project = unbound_project(name="无目录推进项目")

    class _Revision:
        artifact_path = "交付-报告.md"
        required_checks = (ArtifactRequirement(
            path="交付-报告.md", criterion=TextContains(id="c1", text="x")),)

    class _Task:
        project_id = project.id
        model_key = "m27"

    policy, reason = auto_push.derive_policy(_Revision(), _Task(), None)
    # 没有模型授权这一项会先挡住推进，这里只看工作目录这一段没有掉回程序目录。
    assert policy is None
    assert "没有绑定" not in reason
    assert auto_push.workspace_of(_Task()) == str(
        (artifacts.default_root() / artifacts.safe_folder(project.name)).resolve())
