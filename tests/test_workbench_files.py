"""File proposal flow: bounded read, preview, version check, explicit apply."""
from __future__ import annotations

import hashlib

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
    (folder / "notes.txt").write_bytes("旧内容\n".encode("utf-8"))
    project = projects.create_project(name="我的项目", root=str(folder), owner="alice")
    alice = Identity(tenant_id="default", principal="alice",
                     scopes=frozenset((contract.SCOPE_READ, contract.SCOPE_RUN)), local=True)
    bob = Identity(tenant_id="default", principal="bob",
                   scopes=frozenset((contract.SCOPE_READ, contract.SCOPE_RUN)), local=True)
    yield project, folder, alice, bob
    get_settings.cache_clear()


def test_preview_propose_conflict_and_single_file_apply(project_file_env):
    project, folder, alice, _ = project_file_env
    listing = file_api.list_files(project.id, alice)
    assert [(item.name, item.kind) for item in listing.items] == [("notes.txt", "file")]
    before = file_api.preview_file(project.id, "notes.txt", alice)
    assert before.content == "旧内容\n"
    proposal = file_api.propose_write(
        project.id,
        file_api.ProposeFileWrite(
            client_request_id="edit-1", relative_path="notes.txt",
            expected_digest=before.digest, content="新内容\n",
        ),
        alice,
    )
    assert proposal.status == "proposed"
    assert "-旧内容" in proposal.diff and "+新内容" in proposal.diff
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "旧内容\n"
    assert file_api.get_proposal(proposal.proposal_id, alice).proposal_id == proposal.proposal_id
    receipt = file_api.apply_write(proposal.proposal_id, alice)
    assert receipt.status == "applied"
    assert file_api.apply_write(proposal.proposal_id, alice) == receipt
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "新内容\n"
    assert receipt.digest == hashlib.sha256("新内容\n".encode()).hexdigest()


def test_other_person_and_path_escape_cannot_read_or_write(project_file_env, tmp_path):
    project, folder, alice, bob = project_file_env
    outside = tmp_path / "outside.txt"
    outside.write_text("秘密", encoding="utf-8")
    with pytest.raises(ServiceError) as exc:
        file_api.list_files(project.id, bob)
    assert exc.value.code == contract.ERROR_FORBIDDEN
    for raw in ("../outside.txt", str(outside)):
        with pytest.raises(ServiceError):
            file_api.preview_file(project.id, raw, alice)
    try:
        (folder / "shortcut.txt").symlink_to(outside)
    except OSError:
        pass  # Windows without Developer Mode cannot create symlinks.
    else:
        with pytest.raises(ServiceError):
            file_api.preview_file(project.id, "shortcut.txt", alice)
    assert outside.read_text(encoding="utf-8") == "秘密"


def test_changed_file_rejects_apply_without_overwrite(project_file_env):
    project, folder, alice, _ = project_file_env
    before = file_api.preview_file(project.id, "notes.txt", alice)
    proposal = file_api.propose_write(
        project.id,
        file_api.ProposeFileWrite(
            client_request_id="edit-2", relative_path="notes.txt",
            expected_digest=before.digest, content="提案内容\n",
        ),
        alice,
    )
    (folder / "notes.txt").write_bytes("其他进程已改\n".encode("utf-8"))
    with pytest.raises(ServiceError) as exc:
        file_api.apply_write(proposal.proposal_id, alice)
    assert exc.value.code == contract.ERROR_CONFLICT
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "其他进程已改\n"


def test_no_folder_has_no_file_capabilities(tmp_path, monkeypatch):
    from apcore.settings import get_settings

    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    get_settings.cache_clear()
    project = projects.create_project(name="只讨论", root="", owner="alice", allow_unbound=True)
    alice = Identity(tenant_id="default", principal="alice",
                     scopes=frozenset((contract.SCOPE_READ, contract.SCOPE_RUN)), local=True)
    with pytest.raises(ServiceError) as exc:
        file_api.list_files(project.id, alice)
    assert exc.value.code == contract.ERROR_FORBIDDEN
    get_settings.cache_clear()
