from datetime import datetime, timedelta, timezone
import json

import pytest

from apcore import preauth, sandbox
from apcore.execution.tools import execute_action, ExecutionBlocked, authorization_scope
from apcore.tasks.models import RevisionSpec
from apcore.tasks.store import Conflict, TaskStore


class Tool:
    def __init__(self, fail=False):
        self.calls = 0
        self.fail = fail

    def invoke(self, args):
        self.calls += 1
        if self.fail:
            raise RuntimeError("external outcome unknown; sensitive")
        return {"amount": 30.5}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    store = TaskStore()
    task = store.create_task("任务", RevisionSpec(request_text="原话", objective="目标", criteria=("检查金额",)))
    run = store.create_run(task.task_id, task.current_revision_id, "test")
    lease = store.claim_run(run.run_id, "worker", 60)
    return store, lease


def grant(scope):
    return preauth.register(scope=[scope], expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                            source="测试用户明确批准", max_calls=1)


def test_actual_tool_once_with_persistent_receipt(setup):
    store, lease = setup
    action = store.prepare_action(lease, "one", "read_file", {"path":"data.csv"})
    approval = grant(authorization_scope(action))
    tool = Tool()
    result = execute_action(store, lease, "one", "read_file", {"path":"data.csv"}, tools={"read_file":tool}, preauth_id=approval.id)
    assert result.state == "succeeded" and tool.calls == 1
    with open(result.receipt_ref, encoding="utf-8") as stream:
        assert json.load(stream)["output"]["amount"] == 30.5
    with pytest.raises(Conflict):
        execute_action(store, lease, "one", "read_file", {"path":"data.csv"}, tools={"read_file":tool}, preauth_id=approval.id)
    assert tool.calls == 1


def test_unapproved_payload_is_not_invoked(setup):
    store, lease = setup
    approval = grant("tool.read_file.wrong-digest")
    tool = Tool()
    with pytest.raises(preauth.PreAuthError):
        execute_action(store, lease, "one", "read_file", {}, tools={"read_file":tool}, preauth_id=approval.id)
    assert tool.calls == 0


def test_stopped_run_cannot_invoke_tool(setup):
    store, lease = setup
    store.stop_run(lease.run_id)
    tool = Tool()
    with pytest.raises(Conflict):
        execute_action(store, lease, "one", "read_file", {}, tools={"read_file":tool}, preauth_id="not-used")
    assert tool.calls == 0


def test_tool_exception_preserves_unknown_outcome(setup):
    store, lease = setup
    action = store.prepare_action(lease, "one", "read_file", {})
    approval = grant(authorization_scope(action))
    tool = Tool(fail=True)
    result = execute_action(store, lease, "one", "read_file", {}, tools={"read_file":tool}, preauth_id=approval.id)
    assert result.state == "unknown" and tool.calls == 1
    assert "sensitive" not in open(result.receipt_ref, encoding="utf-8").read()


def test_policy_denial_cannot_be_overridden(setup, monkeypatch):
    store, lease = setup
    monkeypatch.setattr(sandbox, "classify", lambda *a: sandbox.Decision(action=sandbox.DENY, reason="denied"))
    tool = Tool()
    with pytest.raises(ExecutionBlocked):
        execute_action(store, lease, "one", "read_file", {}, tools={"read_file":tool}, preauth_id="unused")
    assert tool.calls == 0


def test_ambiguous_dispatch_commit_does_not_release_or_repeat(setup, monkeypatch):
    store, lease = setup
    action = store.prepare_action(lease, "one", "read_file", {})
    approval = grant(authorization_scope(action))
    original = store.dispatch_action
    releases = []

    def committed_then_failed(action_id, claim):
        original(action_id, claim)
        raise OSError("lost dispatch acknowledgement")

    monkeypatch.setattr(store, "dispatch_action", committed_then_failed)
    monkeypatch.setattr(preauth, "release", lambda *args, **kwargs: releases.append(args))
    tool = Tool()
    with pytest.raises(OSError):
        execute_action(store, lease, "one", "read_file", {}, tools={"read_file":tool}, preauth_id=approval.id)
    assert tool.calls == 0 and releases == []
    assert store.get_action(action.action_id).state == "dispatched"
    with pytest.raises(Conflict):
        execute_action(store, lease, "one", "read_file", {}, tools={"read_file":tool}, preauth_id=approval.id)


def test_inflight_result_is_saved_after_stop(setup):
    store, lease = setup
    action = store.prepare_action(lease, "one", "read_file", {})
    approval = grant(authorization_scope(action))

    class StopDuringCall:
        def invoke(self, args):
            store.stop_run(lease.run_id)
            return "already returned external result"

    result = execute_action(store, lease, "one", "read_file", {}, tools={"read_file":StopDuringCall()}, preauth_id=approval.id)
    assert result.state == "succeeded"
    assert store.get_run(lease.run_id).status.value == "stopped"


def test_mismatched_tenant_context_cannot_use_another_store(setup):
    from apcore.tenancy import tenant_scope
    store, lease = setup
    tool = Tool()
    with tenant_scope("other"):
        with pytest.raises(ExecutionBlocked):
            execute_action(store, lease, "one", "read_file", {}, tools={"read_file":tool}, preauth_id="unused")
    assert tool.calls == 0


def test_exact_authorization_cannot_cross_task_boundary(setup):
    store, lease = setup
    original = store.prepare_action(lease, "one", "read_file", {"path":"report.txt"})
    approval = grant(authorization_scope(original))
    task = store.create_task("另一委托", RevisionSpec(request_text="另一原话", objective="另一目标", criteria=("检查",)))
    run = store.create_run(task.task_id, task.current_revision_id, "test")
    other_lease = store.claim_run(run.run_id, "other-worker", 60)
    tool = Tool()
    with pytest.raises(preauth.PreAuthError):
        execute_action(store, other_lease, "one", "read_file", {"path":"report.txt"}, tools={"read_file":tool}, preauth_id=approval.id)
    assert tool.calls == 0

