"""附件：把电脑上的文件收进项目目录（契约 v26 第 26.3 节）。

守住三件事：

1. **附件落在项目里**，模型拿到的是项目内相对路径，不是电脑上的绝对路径；
2. **同名不覆盖**——上一次传的那份还在；
3. **没绑目录的项目没有附件**：没有地方放，就明确拒绝，不静默丢弃。
"""
from __future__ import annotations

import base64

import pytest

from apcore import contract, projects
from apcore.service import ServiceError
from apcore.tenancy import Identity
from apcore.workbench import file_api


@pytest.fixture()
def project_file_env(tmp_path, monkeypatch):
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


def _body(filename: str, content: bytes) -> file_api.ImportAttachment:
    return file_api.ImportAttachment(
        filename=filename, content_base64=base64.b64encode(content).decode("ascii"),
    )


def test_attachment_lands_in_the_project(project_file_env):
    project, folder, alice = project_file_env
    receipt = file_api.import_attachment(
        project.id, _body("说明.txt", "你好".encode("utf-8")), alice,
    )
    assert receipt.relative_path.startswith("附件/")
    assert receipt.relative_path.endswith("说明.txt")
    assert receipt.size_bytes == 6
    # 内容真的落在项目目录里，模型按这个相对路径就能读到。
    assert (folder / receipt.relative_path).read_text(encoding="utf-8") == "你好"


def test_same_name_does_not_overwrite_the_previous_one(project_file_env):
    project, folder, alice = project_file_env
    first = file_api.import_attachment(project.id, _body("a.txt", b"one"), alice)
    second = file_api.import_attachment(project.id, _body("a.txt", b"two"), alice)
    assert first.relative_path != second.relative_path
    assert (folder / first.relative_path).read_bytes() == b"one"
    assert (folder / second.relative_path).read_bytes() == b"two"


def test_path_like_name_is_reduced_to_a_plain_file_name(project_file_env):
    project, folder, alice = project_file_env
    # 名字里带路径（主人从电脑别处挑的文件）——只留文件名，不留路径。
    receipt = file_api.import_attachment(
        project.id, _body("D:\\客户资料\\秘密.txt", b"x"), alice,
    )
    name = receipt.relative_path.split("/")[-1]
    assert "/" not in name and "\\" not in name
    assert name.endswith("秘密.txt")
    assert (folder / receipt.relative_path).exists()


def test_broken_content_and_unbound_project_are_refused(project_file_env, tmp_path, monkeypatch):
    from apcore.settings import get_settings

    project, _, alice = project_file_env
    with pytest.raises(ServiceError) as exc:
        file_api.import_attachment(project.id, file_api.ImportAttachment(
            filename="x.txt", content_base64="这不是 base64",
        ), alice)
    assert exc.value.code == contract.ERROR_INVALID

    monkeypatch.setenv("AP_HOME", str(tmp_path / "home2"))
    get_settings.cache_clear()
    unbound = projects.create_project(name="只讨论", root="", owner="alice", allow_unbound=True)
    with pytest.raises(ServiceError) as exc:
        file_api.import_attachment(unbound.id, _body("x.txt", b"x"), alice)
    assert exc.value.code == contract.ERROR_FORBIDDEN
    get_settings.cache_clear()
