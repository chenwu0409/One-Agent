"""项目（本地目录）的回归。

守的是这几条：

1. **目录必须真实存在**：写错路径当场拒，不替主人建目录；
2. **一段目录只登记一次**：重复登记要拒（免得两个项目指同一段目录，
   对话与读写边界就说不清了）；
3. **一条对话只属于一个项目**：绑过就不换，要换请另起一条对话；
4. **工具的读写根跟着项目走**：在项目 A 的对话里，读不到项目 B 的目录；
5. **注销项目只删台账，不动磁盘上的目录**；
6. **项目台账按租户分开**：A 登记的项目，B 看不见。

全部落在临时目录里：不碰主人真实的 `.agent/`，也不碰真实仓库。
"""
from __future__ import annotations

import pathlib

import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.tenancy import Tenant, TokenSpec


@pytest.fixture()
def project_env(tmp_path, monkeypatch):
    """隔离环境：台账、状态库都在临时目录里。"""
    from apcore.settings import get_settings

    home = tmp_path / "home"
    monkeypatch.setenv("AP_HOME", str(home))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture()
def two_tenants(tmp_path, monkeypatch):
    """两个租户，各有自己的数据目录与令牌。"""
    from apcore import tenancy

    monkeypatch.setenv("AP_TEST_TOKEN_A", "token-a")
    monkeypatch.setenv("AP_TEST_TOKEN_B", "token-b")

    def _tenants():
        return {
            "t-a": Tenant(
                id="t-a",
                name="A 组",
                home=tmp_path / "a",
                scopes=contract.SCOPES,
                tokens=(TokenSpec(env="AP_TEST_TOKEN_A", principal="svc-a"),),
                auth_required=True,
            ),
            "t-b": Tenant(
                id="t-b",
                name="B 组",
                home=tmp_path / "b",
                scopes=contract.SCOPES,
                tokens=(TokenSpec(env="AP_TEST_TOKEN_B", principal="svc-b"),),
                auth_required=True,
            ),
        }

    monkeypatch.setattr(tenancy, "load_tenants", _tenants)
    return _tenants()


def _headers(tenant: str, token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Ap-Tenant": tenant}


# -- 登记：目录必须真实存在 ------------------------------------------------


def test_project_requires_an_existing_directory(project_env):
    from apcore import projects

    with pytest.raises(projects.ProjectError) as exc:
        projects.create_project(name="不存在", root=str(project_env / "nope"))
    assert "目录不存在" in str(exc.value)


def test_project_rejects_a_file_as_root(project_env):
    from apcore import projects

    target = project_env / "a.txt"
    target.write_text("x", encoding="utf-8")
    with pytest.raises(projects.ProjectError) as exc:
        projects.create_project(name="文件", root=str(target))
    assert "不是目录" in str(exc.value)


def test_project_requires_a_name(project_env):
    from apcore import projects

    with pytest.raises(projects.ProjectError) as exc:
        projects.create_project(name="  ", root=str(project_env))
    assert "缺名字" in str(exc.value)


def test_same_directory_cannot_be_registered_twice(project_env):
    from apcore import projects

    root = project_env / "demo"
    root.mkdir()
    projects.create_project(name="第一个", root=str(root))
    with pytest.raises(projects.ProjectError) as exc:
        projects.create_project(name="第二个", root=str(root))
    assert "已经登记过" in str(exc.value)


def test_project_root_is_resolved_to_absolute_path(project_env):
    from apcore import projects

    root = project_env / "demo"
    root.mkdir()
    item = projects.create_project(name="演示", root=str(root))
    assert item.root == str(root.resolve())
    assert item.id


# -- 对话绑定：一条对话只属于一个项目 --------------------------------------


def test_thread_binds_to_one_project(project_env):
    from apcore import projects

    a = project_env / "a"
    b = project_env / "b"
    a.mkdir()
    b.mkdir()
    pa = projects.create_project(name="A", root=str(a))
    pb = projects.create_project(name="B", root=str(b))

    projects.bind_thread("t-1", pa.id)
    assert projects.project_of_thread("t-1") == pa.id
    # 绑同一个项目不算改
    projects.bind_thread("t-1", pa.id)
    # 换成别的项目要拒
    with pytest.raises(projects.ProjectError) as exc:
        projects.bind_thread("t-1", pb.id)
    assert "不能改" in str(exc.value)


def test_thread_without_project_has_no_workspace(project_env):
    from apcore import projects

    assert projects.project_of_thread("t-x") == ""
    assert projects.workspace_for_thread("t-x") is None


# -- 注销：只删台账，不动磁盘 ------------------------------------------------


def test_delete_project_keeps_the_directory(project_env):
    from apcore import projects

    root = project_env / "demo"
    root.mkdir()
    (root / "keep.txt").write_text("keep", encoding="utf-8")
    item = projects.create_project(name="演示", root=str(root))

    assert projects.delete_project(item.id) is True
    assert projects.get_project(item.id) is None
    # 磁盘上的东西一个都不动
    assert (root / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_delete_unknown_project_returns_false(project_env):
    from apcore import projects

    assert projects.delete_project("P-999") is False


def test_deleting_a_project_clears_its_thread_bindings(project_env):
    from apcore import projects

    root = project_env / "demo"
    root.mkdir()
    item = projects.create_project(name="演示", root=str(root))
    projects.bind_thread("t-1", item.id)
    projects.delete_project(item.id)
    assert projects.project_of_thread("t-1") == ""


# -- 工具的读写根跟着项目走 ------------------------------------------------


def test_tools_follow_the_thread_workspace(project_env, monkeypatch):
    """在项目 A 的对话里，读不到仓库根，也读不到项目 B。"""
    from apcore import runtime_ctx
    from apcore import tools

    a = project_env / "a"
    b = project_env / "b"
    a.mkdir()
    b.mkdir()

    # 工具按"当前 thread"找落脚点：图运行时的 thread_id 就是那个作用域
    monkeypatch.setattr(tools, "_current_scope", lambda: "t-a")
    runtime_ctx.register_workspace("t-a", str(a))
    try:
        assert tools._root() == a.resolve()
        # 项目内的相对路径落在项目里
        assert tools._safe_path("note.txt") == (a.resolve() / "note.txt")
        # 越界要拒
        with pytest.raises(ValueError) as exc:
            tools._safe_path(str(b / "x.txt"))
        assert "路径越界" in str(exc.value)
    finally:
        runtime_ctx.register_workspace("t-a", None)


def test_no_workspace_falls_back_to_default_root(project_env, monkeypatch):
    """没有项目时回落默认根（仓库本身），不猜也不炸。"""
    from apcore import runtime_ctx
    from apcore import tools
    from apcore.settings import get_settings

    monkeypatch.setattr(tools, "_current_scope", lambda: "t-none")
    runtime_ctx.register_workspace("t-none", None)
    assert tools._root() == get_settings().project_root


# -- 落点：项目目录优先，不落进产品仓库（契约 v25 第 25.5 节）------------------


def test_project_workspace_prefers_the_project_directory(project_env):
    """绑了目录的项目：这一轮就在项目目录里干活。"""
    from apcore import projects, service

    root = project_env / "demo"
    root.mkdir()
    project = projects.create_project(name="演示", root=str(root))
    workspace = service._project_workspace(project)
    assert pathlib.Path(workspace) == root.resolve()


def test_project_workspace_without_a_directory_is_not_the_product_repo(project_env, monkeypatch):
    """没绑目录的项目：落该项目自己的默认目录，**不是** One Agent 产品仓库。"""
    from apcore import projects, service
    from apcore.settings import get_settings

    # 默认目录在"用户目录"下：测试里把它指到临时目录，不碰主人真实的文档目录。
    fake_home = project_env / "fake-home"
    (fake_home / "Documents").mkdir(parents=True)
    monkeypatch.setattr(pathlib.Path, "home", classmethod(lambda cls: fake_home))

    project = projects.create_project(name="没绑目录的项目", root="", allow_unbound=True)
    workspace = pathlib.Path(service._project_workspace(project))
    assert workspace != get_settings().project_root.resolve()
    assert get_settings().project_root.resolve() not in workspace.parents
    assert workspace.name == "没绑目录的项目"


# -- 选本地目录：调系统的文件夹选择框 --------------------------------------


def test_pick_dir_endpoint_returns_the_chosen_path(project_env, two_tenants, monkeypatch):
    """系统选择框选中的路径要原样带回；打不开时要如实报错，不给假路径。"""
    from apcore import picker

    monkeypatch.setattr(picker, "pick_directory", lambda initial="": "C:\\work\\demo")
    with TestClient(app) as tc:
        r = tc.post(
            "/v1/projects/pick-dir",
            json={"path": ""},
            headers=_headers("t-a", "token-a"),
        )
        assert r.status_code == 200, r.text
        assert r.json()["path"] == "C:\\work\\demo"
        assert r.json()["cancelled"] is False


def test_pick_dir_endpoint_reports_cancellation(project_env, two_tenants, monkeypatch):
    """主人点了取消 = 没选，调用方要能分辨，不能当成"选了一个空目录"。"""
    from apcore import picker

    monkeypatch.setattr(picker, "pick_directory", lambda initial="": "")
    with TestClient(app) as tc:
        r = tc.post(
            "/v1/projects/pick-dir",
            json={"path": ""},
            headers=_headers("t-a", "token-a"),
        )
        assert r.status_code == 200, r.text
        assert r.json()["path"] == ""
        assert r.json()["cancelled"] is True


def test_pick_dir_endpoint_reports_failure(project_env, two_tenants, monkeypatch):
    """这台机器弹不出来时要明说，不能悄悄塞个默认目录。"""
    from apcore import picker

    def _boom(initial=""):
        raise picker.PickError("没有桌面环境")

    monkeypatch.setattr(picker, "pick_directory", _boom)
    with TestClient(app) as tc:
        r = tc.post(
            "/v1/projects/pick-dir",
            json={"path": ""},
            headers=_headers("t-a", "token-a"),
        )
        assert r.status_code == 400, r.text
        assert "没有桌面环境" in r.json()["message"]


def test_picker_module_has_no_domain_names():
    """选目录这层不认识业务：核心里不能漏进领域名。"""
    from apcore import picker

    src = pathlib.Path(picker.__file__).read_text(encoding="utf-8").lower()
    for word in ("maef", "结算", "轮次"):
        assert word not in src, f"选目录这层不该出现业务名：{word}"


# -- SDK 层：跟 HTTP 说的是同一套话 ----------------------------------------


def test_local_client_manages_projects(project_env, tmp_path):
    """SDK 也能登记项目、列目录、查对话归属——与 HTTP 说的是同一套话。"""
    from apcore.sdk import LocalClient

    demo = tmp_path / "demo"
    (demo / "sub").mkdir(parents=True)
    client = LocalClient()

    item = client.create_project("演示", str(demo))
    assert item.name == "演示"
    assert item.root == str(demo.resolve())

    assert any(p.id == item.id for p in client.list_projects())

    dirs = client.list_project_dirs(str(demo))
    assert "sub" in [x.name for x in dirs]

    result = client.run("在项目里说句话", dry=True, project_id=item.id)
    bound = client.project_of_thread(result.thread_id)
    assert bound is not None and bound.id == item.id

    client.delete_project(item.id)
    assert client.project_of_thread(result.thread_id) is None


# -- HTTP 层 ---------------------------------------------------------------


def test_http_project_crud(project_env, two_tenants):
    root = project_env / "demo"
    root.mkdir()
    with TestClient(app) as tc:
        r = tc.post(
            "/v1/projects",
            json={"name": "演示", "root": str(root)},
            headers=_headers("t-a", "token-a"),
        )
        assert r.status_code == 200, r.text
        pid = r.json()["id"]

        listing = tc.get("/v1/projects", headers=_headers("t-a", "token-a")).json()["items"]
        assert any(p["id"] == pid for p in listing)

        # B 看不见 A 的项目
        b_listing = tc.get("/v1/projects", headers=_headers("t-b", "token-b")).json()["items"]
        assert all(p["id"] != pid for p in b_listing)

        d = tc.delete(f"/v1/projects/{pid}", headers=_headers("t-a", "token-a"))
        assert d.status_code == 200, d.text


def test_http_project_rejects_missing_directory(project_env, two_tenants):
    with TestClient(app) as tc:
        r = tc.post(
            "/v1/projects",
            json={"name": "不存在", "root": str(project_env / "nope")},
            headers=_headers("t-a", "token-a"),
        )
        assert r.status_code == 400, r.text
        assert r.json()["error"] == contract.ERROR_INVALID


def test_http_browse_dirs(project_env, two_tenants):
    root = project_env / "demo"
    (root / "sub").mkdir(parents=True)
    with TestClient(app) as tc:
        r = tc.get(
            "/v1/projects/dirs",
            params={"path": str(root)},
            headers=_headers("t-a", "token-a"),
        )
        assert r.status_code == 200, r.text
        names = [i["name"] for i in r.json()["items"]]
        assert "sub" in names


def test_http_run_binds_thread_to_project(project_env, two_tenants):
    """在项目里发一条消息 → 这条对话就属于这个项目。"""
    root = project_env / "demo"
    root.mkdir()
    with TestClient(app) as tc:
        pid = tc.post(
            "/v1/projects",
            json={"name": "演示", "root": str(root)},
            headers=_headers("t-a", "token-a"),
        ).json()["id"]

        run = tc.post(
            "/v1/runs",
            json={"task": "在项目里说句话", "dry": True, "project_id": pid},
            headers=_headers("t-a", "token-a"),
        )
        assert run.status_code == 200, run.text
        tid = run.json()["thread_id"]

        r = tc.get(f"/v1/projects/of-thread/{tid}", headers=_headers("t-a", "token-a"))
        assert r.status_code == 200, r.text
        assert r.json()["project"]["id"] == pid


def test_http_run_with_unknown_project_is_rejected(project_env, two_tenants):
    with TestClient(app) as tc:
        r = tc.post(
            "/v1/runs",
            json={"task": "跑到没登记的项目里去", "dry": True, "project_id": "P-999"},
            headers=_headers("t-a", "token-a"),
        )
        assert r.status_code == 404, r.text
        assert r.json()["error"] == contract.ERROR_NOT_FOUND
