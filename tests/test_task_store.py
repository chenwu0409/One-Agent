from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3

import pytest
from pydantic import ValidationError

from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import Conflict, IncompatibleSchema, NotFound, TaskStore


def proposal(text="原始要求"):
    return RevisionSpec(request_text=text, objective="正确交付", criteria=("检查实际产物",))


def test_revision_and_run_survive_reopen_without_changing_history(tmp_path):
    path = tmp_path / "runtime.sqlite"
    store = TaskStore(path)
    task = store.create_task("委托", proposal())
    run = store.create_run(task.task_id, task.current_revision_id, "legacy-v1")
    revision = store.revise(task.task_id, task.current_revision_id, proposal("新要求"))
    reopened = TaskStore(path)
    assert reopened.get_task(task.task_id).current_revision_id == revision.revision_id
    assert reopened.get_run(run.run_id).revision_id == task.current_revision_id
    assert reopened.get_revision(task.current_revision_id).request_text == "原始要求"
    assert len({task.task_id, run.run_id, run.checkpoint_key, revision.revision_id}) == 4
    with pytest.raises(Conflict):
        reopened.create_run(task.task_id, task.current_revision_id, "legacy-v1")


def test_concurrent_revision_has_one_winner_and_no_partial_events(tmp_path):
    store = TaskStore(tmp_path / "state.sqlite")
    task = store.create_task("委托", proposal())

    def revise(_):
        try:
            store.revise(task.task_id, task.current_revision_id, proposal("更改"))
            return True
        except Conflict:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(revise, range(2))) == [False, True]
    assert store.get_task(task.task_id).version == 2
    # RevisionImpact is committed once with the winning revision (change-impact v1).
    assert [event.kind for event in store.events(task.task_id)] == [
        "task.created", "revision.created", "revision.created", "revision.impact_recorded", "task.revised"]


def test_state_transition_is_versioned_and_does_not_imply_verification(tmp_path):
    store = TaskStore(tmp_path / "state.sqlite")
    task = store.create_task("委托", proposal())
    run = store.create_run(task.task_id, task.current_revision_id, "v1")
    running = store.transition(run.run_id, 1, RunStatus.RUNNING)
    with pytest.raises(Conflict):
        store.transition(run.run_id, 1, RunStatus.ENDED)
    ended = store.transition(run.run_id, running.version, RunStatus.ENDED)
    assert "verification" not in type(ended).model_fields
    with pytest.raises(Conflict):
        store.transition(run.run_id, ended.version, RunStatus.RUNNING)


def test_isolation_snapshot_and_unknown_schema(tmp_path):
    store = TaskStore(tmp_path / "a.sqlite")
    task = store.create_task("私有任务", proposal())
    other = TaskStore(tmp_path / "b.sqlite")
    with pytest.raises(NotFound):
        other.get_task(task.task_id)
    snapshot = tmp_path / "snapshot.sqlite"
    store.snapshot(snapshot)
    assert TaskStore(snapshot).get_task(task.task_id) == task
    with pytest.raises(FileExistsError):
        store.snapshot(snapshot)
    with sqlite3.connect(snapshot) as conn:
        conn.execute("PRAGMA user_version=99")
    with pytest.raises(IncompatibleSchema):
        TaskStore(snapshot)


def test_invalid_proposal_is_not_silently_completed():
    for values in ({"criteria": ()}, {"request_text": " "}, {"criteria": ("",)}, {"done": True}):
        base = dict(request_text="要求", objective="目标", criteria=("检查",))
        base.update(values)
        with pytest.raises(ValidationError):
            RevisionSpec(**base)


def test_failed_revision_transaction_rolls_back_all_records(tmp_path, monkeypatch):
    store = TaskStore(tmp_path / "state.sqlite")
    task = store.create_task("委托", proposal())
    original = store._put

    def fail_after_insert(conn, record, kind):
        original(conn, record, kind)
        if kind == "task.revised":
            raise RuntimeError("injected persistence failure")

    monkeypatch.setattr(store, "_put", fail_after_insert)
    with pytest.raises(RuntimeError):
        store.revise(task.task_id, task.current_revision_id, proposal("更改"))
    assert store.get_task(task.task_id) == task
    assert len(store.events(task.task_id)) == 2


def test_default_store_uses_current_tenant_home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    from apcore.tenancy import tenant_scope
    with tenant_scope("default"):
        store = TaskStore()
        assert store.path == tmp_path / "state" / "task_runtime.sqlite"


def test_tenant_backup_restores_live_task_database(tmp_path):
    from apcore.backup import create_backup, restore_backup

    home = tmp_path / "home"
    store = TaskStore(home / "state" / "task_runtime.sqlite")
    task = store.create_task("备份任务", proposal())
    # Keep a live WAL reader while archiving; the archive must contain a standalone DB.
    conn = sqlite3.connect(store.path)
    try:
        conn.execute("SELECT * FROM records").fetchall()
        result = create_backup(home, name="tasks")
    finally:
        conn.close()
    destination = tmp_path / "restored"
    restore_backup(Path(result["archive"]), destination)
    assert TaskStore(destination / "state/task_runtime.sqlite").get_task(task.task_id) == task


def test_schema_one_upgrades_without_changing_existing_task(tmp_path):
    path = tmp_path / "old.sqlite"
    task = TaskStore(path).create_task("旧任务", proposal())
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TABLE requests")
        conn.execute("PRAGMA user_version=1")
    upgraded = TaskStore(path)
    assert upgraded.get_task(task.task_id) == task
    first = upgraded.create_task("新任务", proposal(), client_request_id="same")
    assert upgraded.create_task("新任务", proposal(), client_request_id="same") == first


def test_concurrent_idempotent_creation_has_single_task(tmp_path):
    store = TaskStore(tmp_path / "state.sqlite")
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = list(pool.map(lambda _: store.create_task("委托", proposal(), client_request_id="one"), range(2)))
    assert tasks[0] == tasks[1]
    assert len(store.events(tasks[0].task_id)) == 2


def test_task_cannot_create_second_unfinished_run(tmp_path):
    store = TaskStore(tmp_path / "runtime.sqlite")
    task = store.create_task("任务", proposal())
    first = store.create_run(task.task_id, task.current_revision_id, "v1")
    with pytest.raises(Conflict):
        store.create_run(task.task_id, task.current_revision_id, "v1")
    store.stop_run(first.run_id)
    second = store.create_run(task.task_id, task.current_revision_id, "v1")
    assert second.run_id != first.run_id


def test_task_pagination_has_no_duplicates_on_static_data(tmp_path):
    store = TaskStore(tmp_path / "runtime.sqlite")
    tasks = {store.create_task(str(i), proposal()).task_id for i in range(5)}
    seen, cursor = [], None
    while True:
        page = store.list_tasks(2, cursor)
        seen.extend(task.task_id for task in page.items)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert set(seen) == tasks and len(seen) == 5
