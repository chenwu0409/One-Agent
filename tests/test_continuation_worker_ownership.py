from m2_test_support import deny_real_network
from apcore.tasks.continuation import get_continuation
from apcore.tasks.models import RunStatus
from apcore.tasks.worker import run_supervision_cycle
from apcore.tasks.supervision import latest_observation
from test_task_continuation import setup,begin,advance,command
from test_planning_context import context_setup
from apcore.tasks.continuation_models import ResumeContinuationRequest


def test_default_worker_advances_owned_work_only_through_parent(setup):
    store,local,task,body,grant,root,model,proposal=setup
    item=begin(setup)
    for _ in range(3):
        cycle=run_supervision_cycle(store,owner="default-worker",limit=25)
        assert not cycle.errors
        item=get_continuation(store,item.continuation_id)
    assert item.run_id and store.get_run(item.run_id).status==RunStatus.QUEUED
    assert cycle.inspected==0 and cycle.continuations==1 and not store.run_actions(item.run_id)
    assert model.cursor==1 and not root.joinpath("report.txt").exists()


def test_paused_parent_does_not_let_legacy_worker_consume_child_attempts(setup,monkeypatch):
    store,local,task,item,grant,root,model=context_setup(setup,monkeypatch)
    for n in range(10):
        item=advance(store,item,model,str(n))
        if item.run_id:break
    assert item.run_id and store.get_run(item.run_id).status==RunStatus.QUEUED
    original=root.joinpath("notes.txt").read_bytes()
    root.joinpath("notes.txt").write_text("Changed source pending a decision",encoding="utf-8")
    cycle=run_supervision_cycle(store,owner="default-worker",limit=25)
    item=get_continuation(store,item.continuation_id)
    assert item.disposition=="needs_decision" and item.reason_code=="planning_context_stale"
    assert store.get_run(item.run_id).status==RunStatus.QUEUED
    assert latest_observation(store,item.run_id) is None and not store.run_actions(item.run_id)
    assert not root.joinpath("report.txt").exists() and model.cursor==1
    root.joinpath("notes.txt").write_bytes(original)
    item=local.resume_task_continuation(item.continuation_id,ResumeContinuationRequest(
        client_request_id="restore-source",expected_version=item.version,decision_ref="original-source-restored"))
    for _ in range(8):
        cycle=run_supervision_cycle(store,owner="default-worker",limit=25)
        assert not cycle.errors
        item=get_continuation(store,item.continuation_id)
        if item.disposition!="active":break
    assert item.disposition=="closed",item
    assert len(store.run_actions(item.run_id))==1 and model.cursor==1
