from datetime import datetime, timedelta, timezone

import pytest

from apcore.tasks.models import RevisionSpec
from apcore.tasks.store import Conflict, TaskStore


def setup(tmp_path):
    clock = [datetime(2026, 12, 1, tzinfo=timezone.utc)]
    store = TaskStore(tmp_path / "runtime.sqlite", clock=lambda: clock[0])
    task = store.create_task("任务", RevisionSpec(request_text="原话", objective="目标", criteria=("检查",)))
    run = store.create_run(task.task_id, task.current_revision_id, "test")
    lease = store.claim_run(run.run_id, "worker", 60)
    return store, lease, clock


def test_same_operation_cannot_be_dispatched_twice(tmp_path):
    store, lease, _ = setup(tmp_path)
    action = store.prepare_action(lease, "submit-one", "submit", {"amount": 10})
    assert store.prepare_action(lease, "submit-one", "submit", {"amount": 10}) == action
    with pytest.raises(Conflict):
        store.prepare_action(lease, "submit-one", "submit", {"amount": 20})
    store.dispatch_action(action.action_id, lease)
    with pytest.raises(Conflict):
        store.dispatch_action(action.action_id, lease)


def test_stopped_worker_can_record_inflight_effect_but_not_dispatch(tmp_path):
    store, lease, clock = setup(tmp_path)
    action = store.prepare_action(lease, "one", "submit", {})
    store.dispatch_action(action.action_id, lease)
    store.stop_run(lease.run_id)
    clock[0] += timedelta(seconds=100)
    outcome = store.record_receipt(action.action_id, lease, "unknown", "receipt/disconnect")
    assert outcome.state == "unknown"
    with pytest.raises(Conflict):
        store.dispatch_action(action.action_id, lease)
    confirmed = store.record_receipt(action.action_id, lease, "succeeded", "receipt/external-query")
    assert store.record_receipt(action.action_id, lease, "succeeded", "receipt/external-query") == confirmed
    events = store.events(action.task_id)
    assert events[-1].kind == "action.succeeded"
    assert store.get_action(action.action_id) == confirmed
