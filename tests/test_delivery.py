from decimal import Decimal

import pytest

from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import Conflict, TaskStore
from apcore.verification.artifacts import CsvSum
from apcore.verification.delivery import DeliverySpec, create_delivery, accept_delivery, get_delivery


def setup(tmp_path, expected="30.50"):
    store = TaskStore(tmp_path / "runtime.sqlite")
    task = store.create_task("销售", RevisionSpec(request_text="销售报告", objective="核验销售", criteria=("总额30.50",)))
    run = store.create_run(task.task_id, task.current_revision_id, "test")
    lease = store.claim_run(run.run_id, "worker", 60)
    store.finish_run(lease, RunStatus.ENDED)
    (tmp_path / "sales.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
    specs = (DeliverySpec(path="sales.csv", criteria=(CsvSum(id="criterion-1", column="amount", expected=Decimal(expected)),)),)
    delivery = create_delivery(store, run.run_id, tmp_path, specs)
    return store, task, delivery


def test_delivery_and_acceptance_are_persistent_and_separate(tmp_path):
    store, _, delivery = setup(tmp_path)
    acceptance = accept_delivery(store, delivery.delivery_id, delivery.manifest_digest, tmp_path, "owner")
    assert acceptance.decision == "accepted"
    assert get_delivery(TaskStore(store.path), delivery.delivery_id) == delivery
    assert accept_delivery(store, delivery.delivery_id, delivery.manifest_digest, tmp_path, "owner") == acceptance


def test_accepting_with_limits_never_changes_failed_check(tmp_path):
    store, _, delivery = setup(tmp_path, "50.00")
    with pytest.raises(Conflict):
        accept_delivery(store, delivery.delivery_id, delivery.manifest_digest, tmp_path, "owner")
    decision = accept_delivery(store, delivery.delivery_id, delivery.manifest_digest, tmp_path, "owner",
                               accept_with_limits=True, note="接受已知总额检查失败的草稿")
    assert decision.decision == "accepted_with_limits"
    assert get_delivery(store, delivery.delivery_id).checks[0].verdict == "failed"


def test_modified_artifact_or_requirement_cannot_reuse_acceptance(tmp_path):
    store, task, delivery = setup(tmp_path)
    (tmp_path / "sales.csv").write_text("amount\n99.00\n", encoding="utf-8")
    with pytest.raises(Conflict):
        accept_delivery(store, delivery.delivery_id, delivery.manifest_digest, tmp_path, "owner")
    (tmp_path / "sales.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
    store.revise(task.task_id, task.current_revision_id,
                 RevisionSpec(request_text="更改", objective="新目标", criteria=("新要求",)))
    with pytest.raises(Conflict):
        accept_delivery(store, delivery.delivery_id, delivery.manifest_digest, tmp_path, "owner")


def test_missing_requirement_check_is_rejected(tmp_path):
    store, _, delivery = setup(tmp_path)
    invalid = (DeliverySpec(path="sales.csv", criteria=(CsvSum(id="unrelated", column="amount", expected=0),)),)
    with pytest.raises(ValueError):
        create_delivery(store, delivery.run_id, tmp_path, invalid)
