from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json

import pytest

from apcore import preauth
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import Conflict, TaskStore
from apcore.tasks.worker import run_single_action
from apcore.verification.artifacts import CsvSum, capture, check
from apcore.verification.delivery import DeliverySpec, create_delivery, accept_delivery


def test_authorized_worker_creates_actual_artifact_then_independent_check(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    output = tmp_path / "sales.csv"
    store = TaskStore()
    task = store.create_task("销售汇总", RevisionSpec(request_text="写销售结果并核验30.50总额",
        objective="可核验数据", criteria=("CSV总额30.50",)))
    run = store.create_run(task.task_id, task.current_revision_id, "single-action-v1")
    args = {"path":str(output)}
    digest = hashlib.sha256(json.dumps(args, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    approval = preauth.register(scope=["tool.write_file." + task.task_id + "." + task.current_revision_id + "." + digest],
        expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        source="测试用户批准此临时文件", max_calls=1)

    class Writer:
        calls = 0

        def invoke(self, args):
            self.calls += 1
            output.write_text("id,amount\nA,10.00\nB,20.50\n", encoding="utf-8")
            return {"artifact":str(output)}

    writer = Writer()
    options = dict(owner="worker", lease_seconds=60, operation_key="write-one",
        tool_name="write_file", args=args, tools={"write_file":writer}, preauth_id=approval.id)
    action = run_single_action(store, run.run_id, **options)
    assert action.state == "succeeded"
    assert store.get_run(run.run_id).status == RunStatus.ENDED
    snapshot = capture(tmp_path, "sales.csv")
    assert check(tmp_path, snapshot, CsvSum(id="sum", column="amount", expected=Decimal("30.50"))).verdict == "passed"
    assert check(tmp_path, snapshot, CsvSum(id="wrong", column="amount", expected=Decimal("50.00"))).verdict == "failed"
    delivery = create_delivery(store, run.run_id, tmp_path, (
        DeliverySpec(path="sales.csv", criteria=(CsvSum(id="criterion-1", column="amount", expected=Decimal("30.50")),)),))
    acceptance = accept_delivery(store, delivery.delivery_id, delivery.manifest_digest, tmp_path, "test-owner")
    assert acceptance.decision == "accepted"
    with pytest.raises(Conflict):
        run_single_action(store, run.run_id, **options)
    assert writer.calls == 1
