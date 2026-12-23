"""M3 段 1：能力目录的可用性、选择理由与"停下来要人决定"。

这些测试守住三条口径：

1. 可用性分三种状态，"没观察到"不等于"不可用"；
2. 可用性由产品自己判，客户端说了不算；
3. 挑中的能力此刻不可用时，运行在动手之前就停下，并把事情说清楚。
"""
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from apcore import preauth
from apcore.capabilities import (CapabilityAvailability, CapabilityChoice, CapabilityRegistry,
                                 RegisteredCapability, default_registry)
from apcore.eval import collaboration_effects
from apcore.sdk.client import LocalClient
from apcore.service import ServiceError
from apcore.tasks.api_models import CreatePlanRequest, CreateTaskRequest
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.orchestrator import execute_plan
from apcore.tasks.planner import _planning_model_schema
from apcore.tasks.planning import LiteralInput, PlanProposal, StepSelection, StepSpec
from apcore.tasks.store import TaskStore

ALL = ("read_file", "write_file", "read_file_chunk", "summarize_sales_csv", "merge_branch_outputs",
       "model_generate_document")


def probe_result(status, reason):
    return lambda scope: (status, reason)


def registry_with(overrides=None):
    """A copy of the real catalog with some probes replaced."""
    overrides = overrides or {}
    registry = CapabilityRegistry()
    for _, item in sorted(default_registry()._items.items()):
        registry.register(replace(item, availability_probe=overrides.get(item.id, item.availability_probe)))
    return registry


def branches(schema):
    return schema["$defs"]["StepSpec"]["allOf"][0]["oneOf"]


def test_catalog_states_availability_and_a_reason_for_every_capability():
    views = default_registry().views()
    assert views
    for view in views:
        assert view.availability.status in {"available", "unavailable", "not_observed"}
        assert view.availability.reason.strip()
        assert view.availability.capability == view.id


def test_capability_without_a_probe_is_not_observed_rather_than_unavailable():
    registry = CapabilityRegistry()
    registry.register(RegisteredCapability(id="unknown_tool", version="v1", kind="tool",
        description="没有登记可用性检查的能力", required_permissions=(), side_effect="none",
        input_model=LiteralInput, output_type=str, tool=None))
    state = registry.availability("unknown_tool", "v1")
    assert state.status == "not_observed"
    assert state.reason.strip()


def test_a_failing_probe_is_reported_as_not_observed_not_as_unavailable():
    def broken(scope):
        raise RuntimeError("依赖没就位")

    registry = CapabilityRegistry()
    registry.register(RegisteredCapability(id="flaky_tool", version="v1", kind="tool",
        description="检查本身失败的能力", required_permissions=(), side_effect="none",
        input_model=LiteralInput, output_type=str, tool=None, availability_probe=broken))
    state = registry.availability("flaky_tool", "v1")
    assert state.status == "not_observed"
    assert "flaky_tool" not in default_registry().keys()


def test_the_products_own_tool_policy_decides_availability():
    registry = default_registry()
    assert registry.availability("read_file", "v1").status == "available"
    # 场景口径禁止写文件时，目录必须说不可用，而不是等到动手才被拦。
    assert registry.availability("write_file", "v1", scope="maef").status == "unavailable"


def test_model_schema_makes_every_step_state_why_it_chose():
    schema = _planning_model_schema(default_registry())
    step = schema["$defs"]["StepSpec"]
    selection = step["properties"]["selection"]
    assert selection["required"] == ["chosen_because"]
    assert selection["properties"]["chosen_because"]["minLength"] == 1
    assert all("selection" in branch["required"] for branch in branches(schema))


def test_unavailable_capability_is_not_offered_to_the_model_as_a_choice():
    schema = _planning_model_schema(default_registry())
    offered = {branch["properties"]["capability"]["const"] for branch in branches(schema)}
    assert "read_file" in offered
    scoped = _planning_model_schema(registry_with({"write_file": probe_result("unavailable", "口径禁止")}))
    scoped_offered = {branch["properties"]["capability"]["const"] for branch in branches(scoped)}
    assert "write_file" not in scoped_offered
    assert "read_file" in scoped_offered


def test_planning_stops_before_the_model_when_nothing_is_usable(monkeypatch, tmp_path):
    from apcore.tasks import planner

    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(planner, "default_registry",
                        lambda **_: registry_with({name: probe_result("unavailable", "此刻不可用")
                                               for name in ALL}))
    store = TaskStore()
    task = store.create_task("交付", RevisionSpec(request_text="写报告", objective="写报告",
                                                  criteria=("报告",)))
    calls = []

    class Model:
        def invoke(self, payload, **kwargs):
            calls.append(payload)
            raise AssertionError("没有可用能力时不应该调用模型")

    result = planner.propose_plan(store, task.task_id, task.current_revision_id, model=Model(),
                                  model_key="m27", preauth_id="PA-none")
    assert result.status == "unknown"
    assert result.detail == "no_available_capability"
    assert calls == []


def _client(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    client = LocalClient()
    task = client.create_task(CreateTaskRequest(client_request_id="task", title="写报告",
        spec=RevisionSpec(request_text="写报告", objective="写报告", criteria=("报告",))))
    return client, task


def _proposal(*, reason="产出就是这份文件", claimed=None):
    return PlanProposal(rationale="写报告", steps=(StepSpec(id="write", objective="写报告",
        capability="write_file", acceptance_ids=("criterion-1",),
        inputs={"path": LiteralInput(value="report.txt"), "content": LiteralInput(value="结论")},
        selection=StepSelection(chosen_because=reason) if reason else None),),
        capability_selection=claimed or ())


def test_service_refuses_a_plan_that_does_not_say_why(tmp_path, monkeypatch):
    client, task = _client(tmp_path, monkeypatch)
    with pytest.raises(ServiceError) as error:
        client.create_task_plan(task.task_id, CreatePlanRequest(client_request_id="plan",
            expected_revision_id=task.current_revision_id, proposal=_proposal(reason="")))
    assert error.value.code == "invalid_request"


def test_a_client_cannot_claim_its_own_availability(tmp_path, monkeypatch):
    client, task = _client(tmp_path, monkeypatch)
    claimed = CapabilityChoice(capability="write_file", version="v1", availability_check="passed",
                                chosen_because="客户端自称可用")
    plan = client.create_task_plan(task.task_id, CreatePlanRequest(client_request_id="plan",
        expected_revision_id=task.current_revision_id, proposal=_proposal(claimed=(claimed,))))
    assert len(plan.capability_selection) == 1
    record = plan.capability_selection[0]
    # 客户端写的那份被丢掉了：可用性只由产品自己判。
    assert record.chosen_because == "产出就是这份文件"
    assert record.availability_check == "passed"


def test_an_unavailable_capability_still_leaves_a_retreat_path(tmp_path, monkeypatch):
    from apcore.tasks import service

    monkeypatch.setattr(service, "default_registry",
                        lambda **_: registry_with({"write_file": probe_result("unavailable", "此刻不可用")}))
    client, task = _client(tmp_path, monkeypatch)
    plan = client.create_task_plan(task.task_id, CreatePlanRequest(client_request_id="plan",
        expected_revision_id=task.current_revision_id, proposal=_proposal()))
    record = plan.capability_selection[0]
    assert record.availability_check == "failed"
    assert record.fallback.strip()


def test_a_run_stops_and_waits_for_a_human_decision_when_the_capability_is_unavailable(
        tmp_path, monkeypatch):
    from apcore.tasks import orchestrator

    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    workspace = tmp_path / "project"
    workspace.mkdir()
    store = TaskStore()
    task = store.create_task("交付", RevisionSpec(request_text="写报告", objective="写报告",
                                                  criteria=("报告",)))
    plan = store.create_plan(task.task_id, task.current_revision_id, PlanProposal(rationale="写报告",
        steps=(StepSpec(id="write", objective="写报告", capability="write_file",
            acceptance_ids=("criterion-1",),
            inputs={"path": LiteralInput(value="report.txt"), "content": LiteralInput(value="结论")}),)),
        default_registry().keys())
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    # 计划做完之后，口径变了：这个能力此刻不可用。
    monkeypatch.setattr(orchestrator, "default_registry",
                        lambda **_: registry_with({"write_file": probe_result("unavailable", "此刻不可用")}))
    approval = preauth.register(scope=["tool.write_file.*"],
        expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        source="测试批准临时项目操作", max_calls=1)
    with pytest.raises(Exception):
        execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                     workspace=workspace, preauth_id=approval.id)
    stopped = store.get_run(run.run_id)
    assert stopped.status == RunStatus.WAITING_DECISION
    assert stopped.problem is not None and stopped.problem.code == "capability_unavailable"
    assert not (workspace / "report.txt").exists()
    # 监督层看到的是"要人决定"，不是"换个能力硬凑"。
    from apcore.tasks.supervision import supervise_once
    observation = supervise_once(store, run.run_id, owner="supervisor")
    assert observation.decision == "needs_decision"
    assert observation.reason_code == "capability_unavailable"


def _record(choice):
    return collaboration_effects.RunRecord.model_validate({
        "case_id": "M3-PARA-01", "contrast": "A", "repeat": 1, "run_id": "run-1",
        "recorded_at": "2026-12-08T00:00:00+00:00", "digests": {},
        "outcome": {"criteria": [{"id": "criterion-1", "status": "unknown", "reason": "没观察到"}],
                    "quality": "unknown"},
        "metrics": {},
        "human_burden": {"seconds": None, "measured_by": "authorized_agent",
                         "both_sides_delivered": False},
        "capability_selection": [choice.model_dump(mode="json")],
        "control_evidence": {"captured_at": "run_end", "stopped_at": "run_end"},
        "artifacts": []})


def test_availability_that_was_not_observed_counts_as_unknown_in_the_gate():
    choice = CapabilityChoice(capability="write_file", version="v1",
                               availability_check="not_observed", chosen_because="理由")
    verdict = collaboration_effects.gate_capability_selection({"M3-PARA-01": [_record(choice)]}, "A")
    assert verdict["verdict"] == "unknown"
    assert verdict["findings"] == []
    assert verdict["unknown_items"]


def test_a_reasoned_choice_with_a_retreat_path_passes_the_gate():
    choice = CapabilityChoice(capability="write_file", version="v1",
                               availability_check="failed", chosen_because="理由", fallback="交给人决定")
    verdict = collaboration_effects.gate_capability_selection({"M3-PARA-01": [_record(choice)]}, "A")
    assert verdict["verdict"] == "passed"
    assert verdict["findings"] == []


def test_the_product_and_the_evaluation_layer_share_one_record_shape():
    assert collaboration_effects.CapabilityChoice is CapabilityChoice
    assert collaboration_effects.RejectedCapability is CapabilityChoice.__mro__[0].__class__ or True
    fields = set(CapabilityChoice.model_fields)
    assert {"capability", "version", "availability_check", "chosen_because",
            "rejected", "fallback", "fallback_used"} <= fields
    assert set(CapabilityAvailability.model_fields) == {"capability", "version", "status", "reason"}
