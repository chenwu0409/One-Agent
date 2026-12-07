from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import subprocess
import sys

import pytest

from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import Conflict, TaskStore


@pytest.fixture
def runtime(tmp_path):
    now = [datetime(2026, 12, 1, tzinfo=timezone.utc)]
    store = TaskStore(tmp_path / "runtime.sqlite", clock=lambda: now[0])
    task = store.create_task("任务", RevisionSpec(request_text="原话", objective="目标", criteria=("检查",)))
    run = store.create_run(task.task_id, task.current_revision_id, "test-v1")
    return store, task, run, now


def test_independent_connections_have_one_claim_winner(runtime):
    store, _, run, now = runtime

    def claim(owner):
        other = TaskStore(store.path, clock=lambda: now[0])
        try:
            return other.claim_run(run.run_id, owner, 60)
        except Conflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        leases = list(pool.map(claim, ("worker-a", "worker-b")))
    assert sum(lease is not None for lease in leases) == 1
    assert store.get_run(run.run_id).status == RunStatus.RUNNING
    assert len([e for e in store.events(run.task_id) if e.kind == "run.claimed"]) == 1


def test_expired_run_requires_reconciliation_not_redispatch(runtime):
    store, _, run, now = runtime
    lease = store.claim_run(run.run_id, "worker", 10)
    now[0] += timedelta(seconds=11)
    with pytest.raises(Conflict):
        store.heartbeat(lease, 60)
    with pytest.raises(Conflict):
        store.finish_run(lease, RunStatus.ENDED)
    recovered = store.recover_expired(run.run_id)
    assert recovered.status == RunStatus.RECOVERING
    with pytest.raises(Conflict):
        store.claim_run(run.run_id, "new-worker", 60)


def test_stop_and_task_revision_change_invalidate_lease(runtime):
    store, task, run, _ = runtime
    lease = store.claim_run(run.run_id, "worker", 60)
    store.revise(task.task_id, task.current_revision_id,
                 RevisionSpec(request_text="新要求", objective="新目标", criteria=("新检查",)))
    with pytest.raises(Conflict):
        store.heartbeat(lease, 60)
    stopped = store.stop_run(run.run_id)
    assert store.stop_run(run.run_id) == stopped
    with pytest.raises(Conflict):
        store.finish_run(lease, RunStatus.ENDED)


def test_forged_identity_or_token_is_rejected(runtime):
    store, _, run, _ = runtime
    lease = store.claim_run(run.run_id, "worker", 60)
    for updates in ({"owner":"other"}, {"token":2}):
        with pytest.raises(Conflict):
            store.heartbeat(lease.model_copy(update=updates), 60)
    renewed = store.heartbeat(lease, 120)
    assert renewed.expires_at > lease.expires_at
    assert store.finish_run(renewed, RunStatus.ENDED).status == RunStatus.ENDED


@pytest.mark.parametrize("ttl", [0, -1, float("nan"), float("inf")])
def test_invalid_ttl_does_not_change_run(runtime, ttl):
    store, _, run, _ = runtime
    with pytest.raises(ValueError):
        store.claim_run(run.run_id, "worker", ttl)
    assert store.get_run(run.run_id) == run


def test_claim_is_visible_in_a_separate_process(runtime):
    store, _, run, _ = runtime
    store.claim_run(run.run_id, "worker", 60)
    result = subprocess.run([sys.executable, "-c",
        "from pathlib import Path; from apcore.tasks.store import TaskStore; import sys; "
        "print(TaskStore(Path(sys.argv[1])).get_run(sys.argv[2]).status.value)",
        str(store.path), run.run_id], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "running"
