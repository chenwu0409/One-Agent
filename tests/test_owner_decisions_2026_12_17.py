"""所有者 2026-12-17 四条裁决的回归。

| 裁决 | 口径 | 这里守什么 |
| --- | --- | --- |
| 一 | 默认按 OpenCode 口径派子 Agent；用户明说就照办 | 默认派、说不派就不派、说要派就得派 |
| 二 | 没绑目录不卡住：落默认目录＋告知＋可迁移 | 不再 403／不再拒绝；告知到位；能迁 |
| 三 | 不存在文件：人指定→交人；自己指定→产品自己修 | 责任分流 |
| 四 | 服务商与模型的报错原样透出 | 原文不进转义 |

不联网、不调真实模型；只用合成替身。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from m2_test_support import deny_real_network


@pytest.fixture(autouse=True)
def _fake_home(tmp_path, monkeypatch):
    """默认产物目录落在临时目录里，不往主人真实的用户目录里写东西。"""
    home = tmp_path / "userhome"
    (home / "Documents").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setenv("AP_HOME", str(tmp_path / "private"))
    return home


# ===========================================================================
# 裁决一：默认派子 Agent
# ===========================================================================


def test_the_agent_decides_by_its_own_triggers():
    """用户没说话时：**Agent 自己按触发条件判断**（不是交给用户的开关）。"""
    from apcore import delegation_policy

    assert delegation_policy.detect("把这份报告的结论整理出来") == delegation_policy.MODE_AUTO
    assert delegation_policy.detect("") == delegation_policy.MODE_AUTO
    note = delegation_policy.note(delegation_policy.MODE_AUTO)
    # 决定权在 Agent，触发条件每轮都带着。
    assert "由你自己判断" in note
    assert "该派的时候" in note
    assert "不该派的时候" in note
    assert "不是一个交给用户的开关" in note
    # 角色从受控选项目录里选，不许临场拼装。
    assert "受控选项目录" in note
    for role in ("coder", "reviewer", "researcher"):
        assert role in note


def test_the_user_words_are_obedience_not_the_decision():
    """用户明说的时候照办——那是服从要求，不是把决定权交出去。"""
    from apcore import delegation_policy

    note = delegation_policy.note(delegation_policy.MODE_AUTO)
    assert "服从用户的要求" in note
    assert "不是把决定权交出去" in note


def test_the_conversation_also_has_the_delegation_entry():
    """要有「该派就派」这个选项，这一轮就必须真的有委派工具。

    早先对话那一轮用的只读联网工具集里**没有**委派入口——于是
    「该派就派」这条口径在对话轮里根本执行不了（2026-12-17 下午实测）。
    """
    from apcore import tools

    names = {tool.name for tool in tools.tool_set(tools.TOOL_SET_READONLY_NETWORK)}
    assert "delegate_task" in names
    # 但自主不等于放开手脚：写文件、跑命令仍然不在这一套里。
    assert "write_file" not in names
    assert "run_shell" not in names


def test_the_user_saying_no_delegation_is_obeyed():
    """用户明说不要派：这一轮就不派。"""
    from apcore import delegation_policy

    assert delegation_policy.detect("这件事不要派子 Agent，你自己做完") == delegation_policy.MODE_OFF
    assert delegation_policy.detect("别用子agent了") == delegation_policy.MODE_OFF
    assert delegation_policy.detect("不需要你找分身") == delegation_policy.MODE_OFF
    assert delegation_policy.detect("don't delegate this one") == delegation_policy.MODE_OFF
    assert "不许派子 Agent" in delegation_policy.note(delegation_policy.MODE_OFF)


def test_the_user_saying_delegate_is_obeyed():
    """用户明说要派：这一轮就得派。"""
    from apcore import delegation_policy

    assert delegation_policy.detect("派个子 Agent 去做这件事") == delegation_policy.MODE_ON
    assert delegation_policy.detect("用子agent并行处理") == delegation_policy.MODE_ON
    assert "要派子 Agent" in delegation_policy.note(delegation_policy.MODE_ON)


def test_a_refusal_is_not_mistaken_for_a_request():
    """"不要派子 Agent"里也有"派子 Agent"三个字——否定必须压住肯定。"""
    from apcore import delegation_policy

    assert delegation_policy.detect("不要派子 Agent") == delegation_policy.MODE_OFF
    assert delegation_policy.detect("我不希望你们用子 Agent") == delegation_policy.MODE_OFF


def test_the_delegate_tool_refuses_when_the_user_said_no(monkeypatch):
    """用户说不派时，产品真的拦住这次委派（不静默换个角色继续干）。"""
    import importlib

    from apcore import delegation_policy, runtime_ctx, tools

    runtime_ctx.set_current_delegation_policy(delegation_policy.MODE_OFF)
    # 真委派要走执行器（会调模型）：这里只证明"产品自己拦下了"，把它替换掉。
    called = []

    def _boom(*args, **kwargs):
        called.append(args)
        raise AssertionError("不该走到真的委派执行")

    delegate = importlib.import_module("apcore.subagents.delegate")
    monkeypatch.setattr(delegate, "delegate_to_text", _boom)
    outcome = tools._delegate_task(role="reviewer", objective="看一眼")
    runtime_ctx.set_current_delegation_policy("")
    assert "不要派子 Agent" in outcome
    assert called == []


def test_the_delegate_tool_still_works_by_default(monkeypatch):
    """默认口径下不拦（真跑起来由子 Agent 执行器接手）。"""
    import importlib

    from apcore import delegation_policy, runtime_ctx, tools

    runtime_ctx.set_current_delegation_policy(delegation_policy.MODE_AUTO)
    seen = {}

    def _fake(request):
        seen["request"] = request
        return "已派出去"

    delegate = importlib.import_module("apcore.subagents.delegate")
    monkeypatch.setattr(delegate, "delegate_to_text", _fake)
    outcome = tools._delegate_task(role="reviewer", objective="看一眼")
    runtime_ctx.set_current_delegation_policy("")
    assert outcome == "已派出去"
    assert seen["request"]["role"] == "reviewer"


def test_the_delegation_note_is_carried_in_the_system_layer():
    """委派口径进系统层（每轮都带），不是只在用户那句话里出现一次。"""
    from apcore.memory.assemble import build_payload

    payload, _ = build_payload([], goal="随便干点什么")
    text = "\n".join(
        str(getattr(item, "content", "")) for item in payload
    )
    assert "由你自己判断" in text


# ===========================================================================
# 裁决二：没绑目录不卡住
# ===========================================================================


def _unbound_project(name="无目录项目"):
    from apcore import projects

    return projects.create_project(
        name=name, root="", allow_unbound=True, client_request_id=f"i13-unbound:{name}",
    )


def test_an_unbound_project_is_not_blocked_anymore():
    """以前是 403（"文件、命令与工具能力不可用"），现在照常干活。"""
    from apcore import service
    from apcore.contract import RunRequest
    from apcore.tenancy import Identity
    from apcore import contract

    project = _unbound_project()
    identity = Identity(
        tenant_id="default", principal="doc", scopes=frozenset(contract.SCOPES)
    )
    request = RunRequest(task="干活", project_id=project.id, tools=True, dry=True)
    workspace, project_id, _note = service._resolve_workspace("run-unbound-1", request, identity)
    assert project_id == project.id
    # 落点是默认产物目录，不是产品仓库根，也不是空串。
    assert workspace
    assert Path(workspace).resolve() != Path.cwd()


def test_the_user_is_told_where_the_output_lands():
    """告知到位：项目视图与运行回应里都有一句人话。"""
    from apcore import projects
    from apcore.workbench import artifacts
    from apcore.workbench import project_api

    project = _unbound_project(name="告知项目")
    state = artifacts.workspace_state(project)
    assert state is not None
    assert "工作目录" in state.note
    view = project_api._project_view(project)
    assert view.workspace_note == state.note
    # 一个项目只有一个目录：视图里给的就是那一个。
    assert view.workspace_path == str(state.path)


def test_the_user_can_move_the_output_into_their_own_folder(tmp_path):
    """用户想换位置时帮他换：**搬家**（搬走，不是复制）。"""
    from apcore import projects
    from apcore.workbench import artifacts

    project = _unbound_project(name="要迁移的项目")
    default_dir = artifacts.default_root() / artifacts.safe_folder(project.name)
    default_dir.mkdir(parents=True, exist_ok=True)
    (default_dir / "交付-报告.md").write_text("内容", encoding="utf-8")

    target = tmp_path / "我的目录"
    target.mkdir()
    updated, moved, _skipped = projects.bind_project_folder(
        project.id, str(target), migrate=True
    )
    assert updated.root == str(target.resolve())
    assert "交付-报告.md" in moved
    assert (target / "交付-报告.md").read_text(encoding="utf-8") == "内容"
    # **搬走了，原位置不留副本**（这是"合成一个目录"的关键）。
    assert not (default_dir / "交付-报告.md").exists()
    assert not default_dir.exists()


def test_migrating_never_overwrites_a_file_the_user_already_has(tmp_path):
    """同名文件保留用户原来那份，不覆盖；跳过的如实报出来。"""
    from apcore import projects
    from apcore.workbench import artifacts

    project = _unbound_project(name="不覆盖的项目")
    default_dir = artifacts.default_root() / artifacts.safe_folder(project.name)
    default_dir.mkdir(parents=True, exist_ok=True)
    (default_dir / "同名.md").write_text("默认目录那份", encoding="utf-8")
    target = tmp_path / "目标目录"
    target.mkdir()
    (target / "同名.md").write_text("用户那份", encoding="utf-8")
    _updated, moved, skipped = projects.bind_project_folder(
        project.id, str(target), migrate=True
    )
    assert moved == []
    assert "同名.md" in skipped
    assert (target / "同名.md").read_text(encoding="utf-8") == "用户那份"
    # 跳过的那个还留在原处（没覆盖用户的东西），原目录也还在。
    assert (default_dir / "同名.md").exists()


def test_a_project_has_only_one_working_directory(tmp_path):
    """一个项目只有一个目录：登记的目录没了就在**原位**重建，不另开一处。"""
    from apcore import projects
    from apcore.workbench import artifacts

    root = tmp_path / "我的目录"
    root.mkdir()
    (root / "交付.md").write_text("内容", encoding="utf-8")
    project = projects.create_project(name="只有一个目录", root=str(root))

    # 目录被人删了（或者改名了）。
    import shutil

    shutil.rmtree(root)

    state = artifacts.workspace_state(project, create=True)
    assert state is not None
    # 还在原来的路径上，没有退回默认目录。
    assert state.path == root.resolve()
    assert state.path.exists()
    assert state.degraded is True
    assert "重新建好" in state.note
    # 不落产品仓库根。
    assert state.path != Path.cwd().resolve()


def test_the_two_directory_saying_is_gone():
    """被替换的旧口径：不再有"默认目录 vs 绑定目录"两套并存的说法。"""
    from apcore import projects
    from apcore.workbench import artifacts

    project = projects.create_project(
        name="两套说法", root="", allow_unbound=True, client_request_id="i13-onesay"
    )
    state = artifacts.workspace_state(project, create=True)
    assert state is not None
    # 只有一个目录，也没有"落回默认目录"那一支。
    assert state.source == "default"
    assert "默认产物目录" not in state.note
    assert "落默认目录" not in state.note


# ===========================================================================
# 裁决三：文件不存在时责任归谁
# ===========================================================================


def test_paths_named_by_the_human_are_recognised():
    """人点名指定的路径要认得出来。"""
    from apcore import file_origin

    paths = file_origin.extract_paths("帮我看一下 D:\\资料\\访谈记录.md 还有 报告.docx")
    assert any("访谈记录.md" in item for item in paths)
    assert any("报告.docx" in item for item in paths)
    assert file_origin.looks_human_specified("D:\\资料\\访谈记录.md", paths)
    assert not file_origin.looks_human_specified("中间产物/草稿.md", paths)


def test_a_missing_file_the_agent_picked_is_repaired_by_the_product(tmp_path):
    """执行中自己指定的路径：产品自己修（唯一候选时自动改用）。"""
    from apcore import file_repair

    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "报告.md").write_text("真正的内容", encoding="utf-8")
    fixed, relative = file_repair.auto_fix(tmp_path, tmp_path / "报告.md")
    assert fixed is not None
    assert relative == "docs/报告.md"
    assert fixed.read_text(encoding="utf-8") == "真正的内容"


def test_ambiguous_missing_files_are_not_guessed(tmp_path):
    """有两个一样像的候选时**不猜**：把候选列出来让执行中的一方自己选。"""
    from apcore import file_repair

    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "报告.md").write_text("甲", encoding="utf-8")
    (tmp_path / "b" / "报告.md").write_text("乙", encoding="utf-8")
    fixed, _relative = file_repair.auto_fix(tmp_path, tmp_path / "报告.md")
    assert fixed is None
    assert len(file_repair.candidates(tmp_path, tmp_path / "报告.md")) == 2


def test_reading_a_missing_file_the_human_named_goes_back_to_the_human(tmp_path, monkeypatch):
    """人点名的文件读不到 → 交给人决定，不静默改路径。"""
    from apcore import runtime_ctx, tools

    runtime_ctx.set_current_human_paths((r"D:\资料\访谈记录.md",))
    try:
        monkeypatch.setattr(tools, "_root", lambda: tmp_path)
        outcome = tools.read_file.invoke({"path": r"D:\资料\访谈记录.md"})
    finally:
        runtime_ctx.set_current_human_paths(())
    assert "主人点名指定" in outcome


def test_reading_a_missing_file_the_agent_picked_is_fixed_automatically(tmp_path, monkeypatch):
    """执行中自己指定的文件读不到 → 产品自己修，读到并说清改用了哪个。"""
    from apcore import runtime_ctx, tools

    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "报告.md").write_text("真正的内容", encoding="utf-8")
    runtime_ctx.set_current_human_paths(())
    try:
        monkeypatch.setattr(tools, "_root", lambda: tmp_path)
        outcome = tools.read_file.invoke({"path": "报告.md"})
    finally:
        runtime_ctx.set_current_human_paths(())
    assert "自动改路径" in outcome
    assert "真正的内容" in outcome


# ===========================================================================
# 裁决四：报错原样透出
# ===========================================================================


def test_the_provider_error_is_shown_verbatim():
    """服务商的原始报错不许被转义掉（分类只当附加说明）。"""
    from apcore import modelcall

    class Boom(RuntimeError):
        pass

    original = "429 Too Many Requests: your quota for this tenant has been exhausted"

    class _Model:
        def invoke(self, payload):
            raise Boom(original)

    outcome = modelcall.call_model(
        key="m27", model=_Model(), payload=[], thread_id="", trace=None,
        node="agent", estimated_tokens=10,
    )
    assert outcome.ok is False
    assert original in outcome.detail
    # 分类信息仍在（不替换原文，只是附加）。
    assert outcome.kind


def test_the_stop_note_carries_the_raw_error():
    """停下时给主人看的那句话里也有原始报错。"""
    from apcore import graph, modelcall

    class _Outcome:
        ok = False
        kind = modelcall.KIND_UPSTREAM
        error = "HTTPStatusError: 502 Bad Gateway from provider"
        detail = "服务商/模型原始报错：HTTPStatusError: 502 Bad Gateway from provider（模型接口报错，本次调用失败。）"

    patch = graph._stop_patch({}, _Outcome())
    assert "502 Bad Gateway" in patch["messages"][0].content
    assert "502 Bad Gateway" in patch["stop_note"]
