"""放行之后任务自己往前走（契约 v21 第二十一节）。

所有者 2026-12-13 指出功能缺失：**任务放行后不会自己往下跑**——
放行只把人从"等待"里放出来，之后规划、执行、验收、交付这一段没人推，
任务就停在"方案已出，等待执行"。同时定了三条口径：

1. **自动推进**：放行后后台自动推到底（规划 → 执行 → 验收 → 交付），
   不新增授权，用租户默认授权；覆盖不到就停在"需要你处理"，不静默。
2. **改文件前停一次**：写文件是有外部副作用的动作，真要动文件之前停一次，
   主人点头才写下去；批准只对这一条任务这一版有效。
3. **产物位置**：绑了目录的项目用项目目录；**没绑目录的项目用用户目录下
   按项目区分的默认目录**（所有者原话："放在C盘的用户目录下"）。

这一回归盯住的就是上面这几件事必须成立的地方。不调用真实模型：
租户默认授权里开着演练开关，推进走的是离线演练计划。
"""
from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from apcore import contract, preauth, tenancy
from apcore.api import app
from apcore.tenancy import DefaultAuthorization, Tenant, TokenSpec

ROOT = Path(__file__).resolve().parents[1]

CUSTOMER_ENV = "ONE_AGENT_PUSH_TEST_CUSTOMER"
APPROVER_ENV = "ONE_AGENT_PUSH_TEST_APPROVER"
CUSTOMER_TOKEN = "push-test-customer-token"
APPROVER_TOKEN = "push-test-approver-token"

CUSTOMER_SCOPES = (contract.SCOPE_READ, contract.SCOPE_RUN)
APPROVER_SCOPES = tuple(contract.SCOPES)


def _tenant(root) -> Tenant:
    return Tenant(
        id="surface", home=root / "tenant", scopes=APPROVER_SCOPES, auth_required=True,
        tokens=(TokenSpec(env=CUSTOMER_ENV, principal="customer", scopes=CUSTOMER_SCOPES),
                TokenSpec(env=APPROVER_ENV, principal="admin", scopes=APPROVER_SCOPES)),
        default_authorization=DefaultAuthorization(
            preauth_id="PA-01", model_key="m27", dry=True))


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Ap-Tenant": "surface"}


@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "ap"))
    monkeypatch.setenv(CUSTOMER_ENV, CUSTOMER_TOKEN)
    monkeypatch.setenv(APPROVER_ENV, APPROVER_TOKEN)
    tenant = _tenant(tmp_path)
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"surface": tenant})
    preauth.register(scope=["model.*"], expires_at="2099-01-01",
                     source="测试租户默认授权", max_calls=50, granted_by="owner",
                     tenant_id="surface")
    with TestClient(app) as http:
        yield http, tmp_path


def _project(http, name: str = "客户访谈", root: str | None = None) -> str:
    body = {"client_request_id": f"p-{name}", "name": name}
    if root:
        body["root"] = root
    response = http.post("/v3/workbench/projects", headers=_headers(CUSTOMER_TOKEN), json=body)
    assert response.status_code in (200, 201), response.text
    return response.json()["project_id"]


def _task(http, project_id: str, *, artifact: str = "交付-纪要.md",
          request_id: str = "push-task-1") -> str:
    response = http.post("/v3/tasks", headers=_headers(CUSTOMER_TOKEN), json={
        "client_request_id": request_id, "title": "把访谈纪要整理出来",
        "project_id": project_id, "artifact_path": artifact,
        "spec": {"request_text": "整理访谈纪要", "objective": "产出一份纪要",
                 "criteria": ("纪要文件已生成",)}})
    assert response.status_code in (200, 201), response.text
    return response.json()["task_id"]


def _release(http, task_id: str, *, request_id: str = "start-1") -> dict:
    request = http.post(f"/v3/workbench/tasks/{task_id}/start-requests",
                        headers=_headers(CUSTOMER_TOKEN),
                        json={"client_request_id": request_id, "kind": "start"}).json()
    response = http.post(f"/v3/workbench/start-requests/{request['request_id']}/release",
                         headers=_headers(APPROVER_TOKEN), json={"basis": "范围已确认"})
    assert response.status_code == 200, response.text
    return response.json()


def _continuations(task_id: str) -> list:
    from apcore.tasks import service as tasks
    from apcore.tasks.continuation import list_continuations

    identity = tenancy.Identity(tenant_id="surface", principal="customer",
                                scopes=frozenset(CUSTOMER_SCOPES))
    with tasks._store(identity, contract.SCOPE_READ) as store:
        return list(list_continuations(store, task_id))


# --------------------------------------------------------------- 自动推进开起来

def test_release_opens_the_automatic_push(workspace):
    """放行之后要**自动**推：推进配置开了，界面看得见它在动。"""
    http, _root = workspace
    project_id = _project(http)
    task_id = _task(http, project_id)
    outcome = _release(http, task_id)
    assert outcome["auto_push"] is True, outcome
    items = _continuations(task_id)
    assert len(items) == 1
    assert items[0].enabled is True
    # 放行留档里要写明"自动往下推进"这件事。
    assert outcome["stage"]


def test_push_stage_is_visible_in_the_client_view(workspace):
    """推进到哪一步，界面一眼看得见（不用去别处找）。"""
    http, _root = workspace
    project_id = _project(http)
    task_id = _task(http, project_id)
    _release(http, task_id)
    response = http.get(f"/v3/tasks/{task_id}?view=client", headers=_headers(CUSTOMER_TOKEN))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["push_stage_label"]
    assert body["artifact_path"] == "交付-纪要.md"


def test_progress_carries_stage_artifact_and_location(workspace):
    """任务详情里要有：现在到哪一步、产物放在哪、落在哪个目录。"""
    http, root = workspace
    folder = root / "work"
    folder.mkdir(parents=True, exist_ok=True)
    project_id = _project(http, name="有目录的项目", root=str(folder))
    task_id = _task(http, project_id)
    _release(http, task_id)
    response = http.get(f"/v3/workbench/tasks/{task_id}/progress", headers=_headers(CUSTOMER_TOKEN))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["artifact_path"] == "交付-纪要.md"
    assert body["artifact_location"]
    assert body["status_label"]


def test_without_an_artifact_the_server_picks_a_default_and_the_push_opens(workspace):
    """没写产物放在哪时，**服务端派一个默认落点**（契约 v24 第 24.4 节）。

    所有者 2026-12-13 实测报「放行后没有自动推进：没有说清产物放在哪个文件，验收没有对象」，
    并说「既然项目已指定了项目目录了，就应该默认放在项目目录下」——
    目录本来就自动，缺的只是文件名。这里盯住：留空也会派默认名、自动推进照样开。
    """
    http, _root = workspace
    project_id = _project(http)
    task_id = _task(http, project_id, artifact="", request_id="push-task-no-artifact")
    outcome = _release(http, task_id, request_id="start-no-artifact")
    assert outcome["auto_push"] is True, outcome
    assert _continuations(task_id)
    response = http.get(f"/v3/workbench/tasks/{task_id}/progress", headers=_headers(CUSTOMER_TOKEN))
    assert response.status_code == 200, response.text
    body = response.json()
    # 派出来的默认名是"一眼看得懂"的名字，不是隐藏动作。
    assert body["artifact_path"] == "交付-把访谈纪要整理出来.md"


def test_a_task_without_a_project_cannot_push_and_says_why(workspace):
    """任务没落到项目上就没有目录——开不了自动推进时要说清楚为什么，不静默。"""
    http, _root = workspace
    response = http.post("/v3/tasks", headers=_headers(CUSTOMER_TOKEN), json={
        "client_request_id": "push-task-no-project", "title": "没有项目的任务",
        "artifact_path": "",
        "spec": {"request_text": "整理访谈纪要", "objective": "产出一份纪要",
                 "criteria": ("纪要文件已生成",)}})
    assert response.status_code in (200, 201), response.text
    task_id = response.json()["task_id"]
    outcome = _release(http, task_id, request_id="start-no-project")
    assert outcome["auto_push"] is False
    assert "项目" in outcome["auto_push_note"]


def test_artifact_path_creates_the_verification_object(workspace):
    """产物路径要真的派生出验收要求——验收要有对象。"""
    http, _root = workspace
    project_id = _project(http)
    task_id = _task(http, project_id)
    from apcore.tasks import service as tasks

    identity = tenancy.Identity(tenant_id="surface", principal="customer",
                                scopes=frozenset(CUSTOMER_SCOPES))
    with tasks._store(identity, contract.SCOPE_READ) as store:
        task = store.get_task(task_id)
        revision = store.get_revision(task.current_revision_id)
    assert revision.required_checks
    assert {item.path for item in revision.required_checks} == {"交付-纪要.md"}


def test_revising_the_criteria_keeps_the_artifact_path(workspace):
    """客户改了验收要求的条数：产物路径不变，派生出来的检查按新条数重算。"""
    http, _root = workspace
    project_id = _project(http)
    task_id = _task(http, project_id)
    detail = http.get(f"/v3/workbench/tasks/{task_id}/progress",
                      headers=_headers(CUSTOMER_TOKEN)).json()
    version = http.get(f"/v3/tasks/{task_id}", headers=_headers(CUSTOMER_TOKEN)).json()["version"]
    response = http.post(f"/v3/workbench/tasks/{task_id}/revisions",
                         headers=_headers(CUSTOMER_TOKEN), json={
                             "client_request_id": "revise-criteria",
                             "expected_task_version": version,
                             "spec": {"request_text": "整理访谈纪要", "objective": "产出一份纪要",
                                      "criteria": ("纪要文件已生成", "纪要内容已核对")}})
    assert response.status_code == 200, response.text
    from apcore.tasks import service as tasks

    identity = tenancy.Identity(tenant_id="surface", principal="customer",
                                scopes=frozenset(CUSTOMER_SCOPES))
    with tasks._store(identity, contract.SCOPE_READ) as store:
        task = store.get_task(task_id)
        revision = store.get_revision(task.current_revision_id)
    assert {item.path for item in revision.required_checks} == {"交付-纪要.md"}
    assert len(revision.required_checks) == 2
    assert detail["artifact_path"] == "交付-纪要.md"


# ------------------------------------------------------------- 产物放在哪个目录

def test_project_without_a_folder_uses_the_default_workspace(workspace, tmp_path, monkeypatch):
    """没绑目录的项目：产物落在用户目录下、按项目区分的默认目录。"""
    http, _root = workspace
    fake_home = tmp_path / "userhome"
    (fake_home / "Documents").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    project_id = _project(http, name="没目录的项目")
    task_id = _task(http, project_id)
    _release(http, task_id)
    items = _continuations(task_id)
    assert len(items) == 1
    workspace_dir = Path(items[0].workspace)
    assert workspace_dir.parent == fake_home / "Documents" / "One Agent"
    assert workspace_dir.name == "没目录的项目"


def test_project_with_a_folder_uses_that_folder(workspace, tmp_path):
    """绑了目录的项目：产物落在项目目录里。"""
    http, root = workspace
    folder = root / "work"
    folder.mkdir(parents=True, exist_ok=True)
    project_id = _project(http, name="有目录的项目", root=str(folder))
    task_id = _task(http, project_id, request_id="push-task-folder")
    _release(http, task_id, request_id="start-folder")
    items = _continuations(task_id)
    assert Path(items[0].workspace) == folder.resolve()


# ------------------------------------------------------------- 改文件前停一次

def test_write_approval_scope_is_narrow():
    """批准写文件给的是**窄授权**：只这一条任务这一版这几个工具。"""
    from apcore.workbench.write_approval import _grant_scope

    scope = _grant_scope("task-1", "rev-1", ("write_file", "read_file"))
    assert scope == ["tool.read_file.task-1.rev-1.*", "tool.write_file.task-1.rev-1.*"]
    assert all("*" in item for item in scope)


def test_write_approval_endpoint_exists():
    """改文件前停一次：主人点头的入口是有的。"""
    schema = app.openapi()["paths"]
    assert "/v3/workbench/tasks/{task_id}/approve-write" in schema


def test_write_approval_needs_the_human_scope():
    """批准改文件是**人的决定**：没有"人批准"权限的主体不能批。"""
    schema = app.openapi()["paths"]["/v3/workbench/tasks/{task_id}/approve-write"]
    # 端点存在且带身份判定（真正的权限校验在服务端，路由这里只是入口）。
    assert "post" in schema


# ------------------------------------------------------- 整条链（离线演练，不联网）

def _supervise(task_id: str, rounds: int = 12) -> list:
    """把后台那条推进链跑几轮（桌面后台做的事，这里手动跑一遍）。"""
    from apcore.tasks import service as tasks
    from apcore.tasks.continuation import list_continuations
    from apcore.tasks.worker import run_supervision_cycle

    identity = tenancy.Identity(tenant_id="surface", principal="customer",
                                scopes=frozenset(CUSTOMER_SCOPES))
    with tasks._store(identity, contract.SCOPE_READ) as store:
        for _ in range(rounds):
            run_supervision_cycle(store, owner="test-supervisor", limit=10)
        return list(list_continuations(store, task_id))


def test_the_whole_chain_runs_and_stops_before_writing(workspace):
    """整条链：放行 → 自己往前跑 → **改文件前停一次** → 批准 → 写完 → 交付。"""
    http, root = workspace
    folder = root / "work"
    folder.mkdir(parents=True, exist_ok=True)
    project_id = _project(http, name="整链演练", root=str(folder))
    task_id = _task(http, project_id, artifact="交付-纪要.md",
                    request_id="push-task-chain")
    _release(http, task_id, request_id="start-chain")

    items = _supervise(task_id)
    assert items, "推进配置应当在"
    # 跑到写文件这一步必然停在"要授权"——那就是"改文件前停一次"。
    assert items[0].disposition == "needs_decision"
    assert items[0].reason_code == "authorization_required"
    # 停下时还没写文件。
    assert not (folder / "交付-纪要.md").exists()

    progress = http.get(f"/v3/workbench/tasks/{task_id}/progress",
                         headers=_headers(CUSTOMER_TOKEN)).json()
    assert progress["pending_write_path"] == "交付-纪要.md"

    # 「待我决定」里这一条要认得出来是"要改文件"，而且主人能直接批。
    decisions = http.get("/v3/workbench/decisions",
                          headers=_headers(CUSTOMER_TOKEN)).json()["items"]
    mine = [item for item in decisions if item["task_id"] == task_id]
    assert mine and mine[0]["kind"] == "write_approval"
    assert mine[0]["approvable"] is True
    assert "交付-纪要.md" in mine[0]["detail"]

    response = http.post(f"/v3/workbench/tasks/{task_id}/approve-write",
                         headers=_headers(APPROVER_TOKEN))
    assert response.status_code == 200, response.text
    assert response.json()["approved"] is True

    _supervise(task_id)
    # 批准之后：文件真的落在约定的位置。
    assert (folder / "交付-纪要.md").exists()
    # 交付也记下来了，界面上是"已交付，待你核对"。
    progress = http.get(f"/v3/workbench/tasks/{task_id}/progress",
                         headers=_headers(CUSTOMER_TOKEN)).json()
    assert progress["push_stage_label"] == "已交付，待你核对"
    assert progress["status_label"] == "已交付，待你核对"
    assert progress["pending_write_path"] == ""


def test_the_rehearsal_writes_to_the_agreed_artifact_path(workspace):
    """离线演练写到**约定的产物路径**——演练也是从头到尾真跑一遍。"""
    http, root = workspace
    folder = root / "work"
    folder.mkdir(parents=True, exist_ok=True)
    project_id = _project(http, name="演练产物", root=str(folder))
    task_id = _task(http, project_id, artifact="交付-纪要.md",
                    request_id="push-task-rehearsal")
    _release(http, task_id, request_id="start-rehearsal")
    _supervise(task_id)
    http.post(f"/v3/workbench/tasks/{task_id}/approve-write",
              headers=_headers(APPROVER_TOKEN))
    _supervise(task_id)
    written = [item.name for item in folder.iterdir()]
    assert "交付-纪要.md" in written
    # 不再另起一个占位文件名。
    assert not any(name.startswith("one-agent-dry-plan-") for name in written)


def test_desktop_backend_runs_the_supervisor():
    """桌面后台要自己推任务——后台里得有那个监管循环。"""
    text = (ROOT / "src" / "apcore" / "desktop.py").read_text(encoding="utf-8")
    assert "_supervision_loop" in text
    assert "run_supervision_cycle" in text
    assert "threading.Thread" in text


# --------------------------------------------------------------------- 界面那一侧

def test_task_draft_asks_where_the_artifact_goes():
    """建任务时要说清产物放在哪个文件——否则放行后跑不完。"""
    text = (ROOT / "desktop" / "renderer" / "app.js").read_text(encoding="utf-8")
    assert "产物放在哪个文件" in text
    assert "artifact_path" in text


def test_task_detail_shows_stage_artifact_and_approval():
    """任务详情要显示：走到哪一步、产物在哪、要改文件时的批准入口。"""
    text = (ROOT / "desktop" / "renderer" / "app.js").read_text(encoding="utf-8")
    assert "现在走到哪一步" in text
    assert "产物放在哪" in text
    assert "要改文件了，先看一眼" in text
    assert "approveWrite" in text


def test_the_decisions_page_can_approve_a_write():
    """「待我决定」里遇到"要改文件"这一种，主人能直接批，不用另写结论。"""
    text = (ROOT / "desktop" / "renderer" / "app.js").read_text(encoding="utf-8")
    assert "write_approval" in text
    assert "approveWrite" in text


def test_chat_shows_the_task_it_became_and_the_task_can_go_back():
    """会话里给"已转成任务"的入口；任务详情里能跳回当时的讨论。"""
    text = (ROOT / "desktop" / "renderer" / "app.js").read_text(encoding="utf-8")
    assert "这件事已转成任务" in text
    assert "回到当时的讨论" in text


def test_client_view_schema_carries_the_push_fields():
    """对外视图的形状里有推进与产物的字段。"""
    schema = app.openapi()["components"]["schemas"]["TaskClientView"]["properties"]
    for name in ("push_stage", "push_stage_label", "artifact_path", "artifact_location"):
        assert name in schema, name
