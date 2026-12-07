"""Real IO boundary tests; all protected content is synthetic temporary data."""
from dataclasses import replace
import hashlib
import os
from types import SimpleNamespace

import pytest

from apcore import tools, tenancy, contract
from apcore.execution import file_access
from apcore.execution.file_access import FileAccessDenied
from apcore.execution.tools import execute_action, FileAccessBlocked
from apcore.tasks.models import RevisionSpec
from apcore.tasks.store import TaskStore
from apcore.verification.artifacts import ArtifactSnapshot, TextContains, capture, check


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "runtime"))
    monkeypatch.setattr(tools, "_root", lambda: tmp_path)
    private = tmp_path / "runtime" / "control.txt"
    private.parent.mkdir()
    private.write_text("synthetic-private-sentinel", encoding="utf-8")
    return tmp_path, private


@pytest.mark.parametrize("spelling", ["relative", "absolute", "parent"])
def test_direct_native_calls_cannot_read_or_overwrite_control(workspace, spelling):
    root, private = workspace
    path = {"relative": "runtime/control.txt", "absolute": str(private),
            "parent": "runtime/../runtime/control.txt"}[spelling]
    for tool, args in ((tools.read_file, {"path": path}),
                       (tools.read_file_chunk, {"path": path}),
                       (tools.write_file, {"path": path, "content": "overwrite"})):
        with pytest.raises(FileAccessDenied) as error:
            tool.invoke(args)
        assert "synthetic-private-sentinel" not in str(error.value)
    assert private.read_text(encoding="utf-8") == "synthetic-private-sentinel"


@pytest.mark.parametrize("name", ["read_file", "read_file_chunk", "write_file"])
def test_gateway_denies_before_any_quota_reservation_or_dispatch(workspace, monkeypatch, name):
    root, private = workspace
    store = TaskStore()
    task = store.create_task("test", RevisionSpec(request_text="test", objective="test", criteria=("test",)))
    run = store.create_run(task.task_id, task.current_revision_id, "test")
    lease = store.claim_run(run.run_id, "worker", 60)
    args = {"path": str(private)}
    if name == "write_file":
        args["content"] = "overwrite"
    def forbidden(*args, **kwargs):
        pytest.fail("protected path reached authorization reserve or dispatch")
    from apcore import preauth
    monkeypatch.setattr(preauth, "reserve", forbidden)
    monkeypatch.setattr(store, "dispatch_action", forbidden)
    with pytest.raises(FileAccessBlocked):
        execute_action(store, lease, "protected", name, args,
                       tools={name: getattr(tools, name)}, preauth_id="unused")
    action = store.prepare_action(lease, "protected", name, args)
    assert action.state == "intent" and action.reservation_ref is None
    assert private.read_text(encoding="utf-8") == "synthetic-private-sentinel"


def test_verifier_does_not_become_private_content_oracle(workspace):
    root, private = workspace
    with pytest.raises(FileAccessDenied):
        capture(root, "runtime/control.txt")
    forged = ArtifactSnapshot(artifact_id="forged", path="runtime/control.txt",
        digest=hashlib.sha256(private.read_bytes()).hexdigest(), size_bytes=private.stat().st_size)
    result = check(root, forged, TextContains(id="criterion-1", text="synthetic-private-sentinel"))
    assert result.verdict == "unknown" and "sentinel" not in result.detail


def test_external_tenant_and_checkpoint_sidecars_are_private(workspace, monkeypatch):
    root, private = workspace
    other = root / "other-tenant"
    other.mkdir()
    (other / "private.txt").write_text("dummy", encoding="utf-8")
    monkeypatch.setattr(tenancy, "list_tenants", lambda: [SimpleNamespace(home=other)])
    monkeypatch.setenv("AP_STATE_DB", str(root / "outside.sqlite"))
    for path in ["other-tenant/private.txt", "outside.sqlite", "outside.sqlite-wal",
                 "outside.sqlite-shm", "outside.sqlite-journal"]:
        with pytest.raises(FileAccessDenied):
            tools.read_file.invoke({"path": path})


@pytest.mark.parametrize("name", [".env", ".env.production", ".ENV.secret"])
def test_credentials_denied(workspace, name):
    with pytest.raises(FileAccessDenied):
        tools.write_file.invoke({"path": name, "content": "dummy"})


@pytest.mark.parametrize("name", [".env.example", ".env.sample", ".env.template", "business.txt"])
def test_business_files_and_templates_support_real_io_and_verification(workspace, name):
    root, _ = workspace
    tools.write_file.invoke({"path": name, "content": "public example"})
    assert "public example" in tools.read_file.invoke({"path": name})
    artifact = capture(root, name)
    assert check(root, artifact, TextContains(id="criterion-1", text="public example")).verdict == "passed"


def test_installation_read_allowed_write_denied_staging_copy_allowed(workspace, monkeypatch):
    root, _ = workspace
    installation = root / "installation"
    installation.mkdir()
    (installation / "source.py").write_text("public source", encoding="utf-8")
    policy = replace(file_access.current_policy(), installation_root=installation)
    monkeypatch.setattr(file_access, "current_policy", lambda: policy)
    assert "public source" in tools.read_file.invoke({"path": "installation/source.py"})
    with pytest.raises(FileAccessDenied):
        tools.write_file.invoke({"path": "installation/source.py", "content": "changed"})
    tools.write_file.invoke({"path": "staging/source.py", "content": "changed"})
    assert (installation / "source.py").read_text(encoding="utf-8") == "public source"
    assert (root / "staging/source.py").read_text(encoding="utf-8") == "changed"


def test_actual_hardlink_alias_cannot_bypass_policy(workspace):
    root, private = workspace
    alias = root / "alias.txt"
    os.link(private, alias)
    for name, args in [("read_file", {"path": str(alias)}),
                       ("read_file_chunk", {"path": str(alias)}),
                       ("write_file", {"path": str(alias), "content": "changed"})]:
        with pytest.raises(FileAccessDenied, match="hardlink_unsupported"):
            getattr(tools, name).invoke(args)
    assert private.read_text(encoding="utf-8") == "synthetic-private-sentinel"


def test_actual_directory_link_resolves_to_protected_target(workspace):
    root, private = workspace
    alias = root / "linked-runtime"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(private.parent), str(alias))
    else:
        alias.symlink_to(private.parent, target_is_directory=True)
    assert (alias / private.name).resolve() == private.resolve()
    with pytest.raises(FileAccessDenied, match="runtime_private"):
        tools.read_file.invoke({"path": str(alias / private.name)})


@pytest.mark.skipif(os.name != "nt", reason="Windows alternate stream syntax")
def test_alternate_stream_denied_without_creating_stream(workspace):
    with pytest.raises(FileAccessDenied, match="alternate_stream"):
        tools.write_file.invoke({"path": "business.txt:private", "content": "changed"})


def test_registry_failure_is_closed(workspace, monkeypatch):
    def broken():
        raise OSError("unavailable")
    monkeypatch.setattr(tenancy, "list_tenants", broken)
    with pytest.raises(FileAccessDenied, match="control_policy_unavailable"):
        tools.read_file.invoke({"path": "business.txt"})


def test_service_maps_protected_artifact_to_permission_refusal(workspace):
    from apcore.tasks.service import _store
    from apcore.service import ServiceError
    identity = tenancy.Identity(tenant_id="default", principal="test", scopes=frozenset(contract.SCOPES))
    with pytest.raises(ServiceError) as error:
        with _store(identity, contract.SCOPE_READ):
            capture(workspace[0], "runtime/control.txt")
    assert error.value.code == contract.ERROR_FORBIDDEN


@pytest.mark.parametrize("content", ["first\nsecond\n", "first\r\nsecond\r\n", "mixed\r\nline\nend\r"])
def test_native_save_preserves_input_bytes_and_reports_actual_digest(workspace, content):
    root, _ = workspace
    reply = tools.write_file.invoke({"path":"report.txt", "content":content})
    raw = (root / "report.txt").read_bytes()
    assert raw == content.encode("utf-8")
    assert "sha=" + hashlib.sha1(raw).hexdigest()[:12] in reply
