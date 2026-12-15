"""第八轮实测反馈的落地回归（契约 v36 第三十六节）。

五件事各有各的判据：

1. **同一份不重复传**（第 36.1 条）：同一个文件传第二次被拒，提示「此文件已上传」；
   **改名再传同样内容**也算同一份；**内容不同**照收（同名也不覆盖）。
2. **附件区省地方**（第 36.2 条）：图片只给缩略图、名字在悬停浮窗里；
   文件是「文件名＋第 2 行类型」、浮窗给全路径（这一条由窗口级验收守）。
3. **发出去立刻上屏**（第 36.3 条）：主人那句话不等后台就先摆上去；
   后台把同一条送回来时**只显示一份**（由窗口级验收守）。
4. **消息气泡里显示附件本身**（第 36.4 条）：正文里**没有**那句
   「对方随这条消息附上了这些文件……」，附件清单单独给界面。
5. **清单仍然给模型**（第 36.4 条第 4 款）：模型照样知道这些文件在哪儿、
   按什么路径读——那句话只是不给人看。
"""
from __future__ import annotations

import base64

import pytest

from apcore import contract, projects, service
from apcore.service import ServiceError
from apcore.tenancy import Identity
from apcore.workbench import file_api, project_api


@pytest.fixture()
def project_env(tmp_path, monkeypatch):
    from apcore.settings import get_settings

    monkeypatch.setenv("AP_HOME", str(tmp_path / "agent-home"))
    get_settings.cache_clear()
    folder = tmp_path / "my-project"
    folder.mkdir()
    project = projects.create_project(name="我的项目", root=str(folder), owner="alice")
    alice = Identity(tenant_id="default", principal="alice",
                     scopes=frozenset((contract.SCOPE_READ, contract.SCOPE_RUN)), local=True)
    yield project, folder, alice
    get_settings.cache_clear()


def _upload(project, alice, name: str, payload: bytes):
    return file_api.import_attachment(
        project.id,
        file_api.ImportAttachment(
            filename=name, content_base64=base64.b64encode(payload).decode("ascii")
        ),
        alice,
    )


# ------------------------------------------------------- 1. 同一份不重复传


def test_the_same_file_cannot_be_uploaded_twice(project_env):
    """同一个文件传第二次：拒，提示「此文件已上传」（契约 v36 第 36.1 条）。"""
    project, _folder, alice = project_env
    first = _upload(project, alice, "说明.txt", b"hello one agent")

    with pytest.raises(ServiceError) as exc:
        _upload(project, alice, "说明.txt", b"hello one agent")

    assert exc.value.code == contract.ERROR_CONFLICT
    assert "此文件已上传" in str(exc.value)
    assert first.relative_path.startswith("附件/")


def test_renaming_the_same_content_is_still_the_same_file(project_env):
    """改名再传**同一份内容**：还是拒（判的是内容，不是名字）。"""
    project, _folder, alice = project_env
    _upload(project, alice, "照片.jpg", b"the very same bytes")

    with pytest.raises(ServiceError) as exc:
        _upload(project, alice, "照片-改了个名.jpg", b"the very same bytes")

    assert "此文件已上传" in str(exc.value)


def test_a_different_file_with_the_same_name_is_fine(project_env):
    """同名但内容不同：照收（老规矩加序号另存，不覆盖）。"""
    project, folder, alice = project_env
    _upload(project, alice, "笔记.txt", b"first version")
    second = _upload(project, alice, "笔记.txt", b"second version, different bytes")

    assert second.relative_path != "附件/笔记.txt"
    assert (folder / "附件" / "笔记.txt").read_bytes() == b"first version"
    assert (folder / second.relative_path).read_bytes() == b"second version, different bytes"


def test_the_owner_can_upload_attachments_with_a_customer_token():
    """**客户身份也传得上去附件**：附件入口在客户安全白名单里。

    没有这一条，主人自己的令牌（只有读／跑权限）点「从电脑选文件」会收到
    「此入口只供内部流程使用」——附件根本传不上去（这是实测撞到的真缺陷）。
    """
    from apcore.workbench.access import customer_route_allowed

    assert customer_route_allowed(
        "POST", "/v3/workbench/projects/proj-1/attachments") is True
    # 读附件内容那几条照旧（只读、项目内）。
    assert customer_route_allowed(
        "GET", "/v3/workbench/projects/proj-1/files/image") is True


def test_the_full_path_is_only_given_to_the_local_identity(project_env):
    """**完整路径（磁盘绝对路径）只给本机身份**；模型那边仍然只见项目内相对路径。"""
    project, folder, alice = project_env
    imported = _upload(project, alice, "说明.txt", b"local only")

    assert imported.relative_path == "附件/说明.txt"
    assert imported.absolute_path == str(folder / "附件" / "说明.txt")
    # 远端身份连项目目录都碰不到（这条路本来就只给本机服务）。
    remote = Identity(tenant_id="default", principal="alice",
                      scopes=frozenset((contract.SCOPE_READ, contract.SCOPE_RUN)), local=False)
    with pytest.raises(ServiceError):
        _upload(project, remote, "说明.txt", b"local only")


# --------------------------------------- 2. 气泡里显示附件本身，不显示那句说明


NOTE_RAW = [
    {
        "type": "human",
        "content": (
            "看看这两张图\n\n（对方随这条消息附上了这些文件，请一并考虑；"
            "需要时用只读工具按路径读：附件/图一.jpg、附件/图二.jpg）"
        ),
        "additional_kwargs": {"attachments": ["附件/图一.jpg", "附件/图二.jpg"]},
    },
    {"type": "ai", "content": "看到了。"},
]


@pytest.fixture()
def conversation(monkeypatch):
    monkeypatch.setattr(service, "thread_messages", lambda *args, **kwargs: list(NOTE_RAW))

    class _Run:
        status = "idle"

    monkeypatch.setattr(service, "get_run", lambda *args, **kwargs: _Run())
    monkeypatch.setattr(project_api, "_visible_conversation",
                        lambda conversation_id, identity: {"conversation_id": conversation_id})


def _identity():
    return Identity(tenant_id="default", principal="alice",
                    scopes=frozenset((contract.SCOPE_READ, contract.SCOPE_RUN)), local=True)


def test_the_bubble_does_not_show_that_technical_line(conversation):
    """主人那条气泡里**没有**那句「对方随这条消息附上了这些文件……」（第 36.4 条）。"""
    view = project_api.messages("conv-1", _identity(), view="client")
    first = view.items[0]

    assert first.role == "user"
    assert "随这条消息附上了这些文件" not in first.content
    assert first.content.strip() == "看看这两张图"


def test_the_bubble_carries_the_attachments_themselves(conversation):
    """附件清单单独给界面：界面据此把附件显示成小图／文件牌。"""
    view = project_api.messages("conv-1", _identity(), view="client")
    first = view.items[0]

    assert list(first.attachments) == ["附件/图一.jpg", "附件/图二.jpg"]


def test_the_model_still_gets_the_attachment_list():
    """那句话只是**不给人看**：给模型的目标里仍然有附件路径（第 36.4 条第 4 款）。"""
    text = project_api._task_text("看看这两张图", ["附件/图一.jpg", "附件/图二.jpg"])

    assert "附件/图一.jpg" in text
    assert "附件/图二.jpg" in text


def test_the_first_message_is_the_owner_words_and_carries_the_attachments():
    """后台发给图的第一条消息：**原话** ＋ **附件清单**（气泡里只显示原话）。"""
    from apcore import service as service_mod

    request = contract.RunRequest(
        task=project_api._task_text("看看这两张图", ["附件/图一.jpg"]),
        request_text="看看这两张图",
        conversation=True,
        attachments=["附件/图一.jpg"],
    )
    message = service_mod._human_message(request)

    assert message.content == "看看这两张图"
    assert "随这条消息附上了这些文件" not in message.content
    assert list(message.additional_kwargs.get("attachments") or []) == ["附件/图一.jpg"]
    # 模型那边（目标）仍然带着附件路径。
    assert "附件/图一.jpg" in service_mod._task_text(request, conversation=True)


def test_an_old_message_still_gets_its_attachments(monkeypatch):
    """老消息（没带附件清单字段）：从那句话里把路径取回来，附件照样显示。"""
    raw = [{
        "type": "human",
        "content": (
            "看看这张图\n\n（对方随这条消息附上了这些文件，请一并考虑；"
            "需要时用只读工具按路径读：附件/老消息.jpg）"
        ),
    }]
    monkeypatch.setattr(service, "thread_messages", lambda *args, **kwargs: list(raw))

    class _Run:
        status = "idle"

    monkeypatch.setattr(service, "get_run", lambda *args, **kwargs: _Run())
    monkeypatch.setattr(project_api, "_visible_conversation",
                        lambda conversation_id, identity: {"conversation_id": conversation_id})

    view = project_api.messages("conv-1", _identity(), view="client")

    assert list(view.items[0].attachments) == ["附件/老消息.jpg"]
    assert "随这条消息附上了这些文件" not in view.items[0].content


def test_the_stored_message_carries_the_attachment_list():
    """**附件清单随消息落盘、也随消息带出来**（契约 v36 第 36.4 条）。

    没有这一条：清单记在消息身上了，却在读消息的那一层被丢掉——
    气泡里就只剩主人那句话，附件不见了（附件本该显示成小图／文件牌）。
    """
    from langchain_core.messages import HumanMessage

    from apcore import webui

    view = webui._message_view(HumanMessage(
        content="看看这张图",
        additional_kwargs={"attachments": ["附件/图一.jpg"]},
    ))

    assert list(view["attachments"]) == ["附件/图一.jpg"]


def test_the_bubble_gets_the_attachments_from_the_stored_message(monkeypatch):
    """后台把主人那条送回来时，附件清单**跟着回来**（界面据此摆小图／文件牌）。"""
    raw = [{
        "type": "human",
        "content": "看看这张图",
        "attachments": ["附件/图一.jpg"],
    }]
    monkeypatch.setattr(service, "thread_messages", lambda *args, **kwargs: list(raw))

    class _Run:
        status = "idle"

    monkeypatch.setattr(service, "get_run", lambda *args, **kwargs: _Run())
    monkeypatch.setattr(project_api, "_visible_conversation",
                        lambda conversation_id, identity: {"conversation_id": conversation_id})

    view = project_api.messages("conv-1", _identity(), view="client")

    assert list(view.items[0].attachments) == ["附件/图一.jpg"]
    assert view.items[0].content == "看看这张图"
