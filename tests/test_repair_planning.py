from datetime import datetime, timedelta, timezone
import json

import pytest
from langchain_core.messages import AIMessage
from starlette.testclient import TestClient

from apcore import preauth
from apcore.api import app
from apcore.sdk.client import ApcoreClient
from apcore.capabilities import default_registry
from apcore.fake import ScriptedChatModel
from apcore.tasks.api_models import CreatePlanningJobRequest, CreateRunRequest, ExecuteRunRequest
from apcore.tasks.models import RevisionSpec
from apcore.tasks.planning import LiteralInput, PlanProposal, RepairBasis, SolutionOption, StepSelection, StepSpec
from apcore.tasks.planning_jobs import create_job, run_job, get_job
from apcore.tasks.repair_evidence import load_repair_evidence
from apcore.tasks.store import Conflict, TaskStore
from apcore.verification.automatic import verify_predefined_delivery
from apcore.verification.delivery import get_delivery

# Reuse the real controlled execution fixture, not fabricated failed-check JSON.
from test_automatic_verification import factory


def repaired_plan(delivery, *, content="amount\n10.00\n20.50\n"):
    return PlanProposal(rationale="根据真实金额差异修正记录", options=(SolutionOption(id="targeted",
        approach="针对错误记录修改", verification_method="按原任务金额与行数复验", fallback="保留失败证据并等待决定"),),
        selected_option_id="targeted", repair=RepairBasis(source_delivery_id=delivery.delivery_id,
            failed_criterion_ids=tuple(check.criterion_id for check in delivery.checks if check.verdict == "failed"),
            cause_hypothesis="第二行金额可能错误，尚须对照来源", strategy_change="修正第二行而非放宽总额预期"),
        steps=(StepSpec(id="fix", objective="修正CSV", capability="write_file", acceptance_ids=("criterion-1", "criterion-2"),
            inputs={"path":LiteralInput(value="sales.csv"), "content":LiteralInput(value=content)},
            selection=StepSelection(chosen_because="修复就是改写这份产出文件，写文件最直接")),))


def failed_case(factory):
    store, client, task, run, root, tool_grant = factory(content="amount\n10.00\n22.50\n")
    result = verify_predefined_delivery(store, run.run_id)
    assert result.verdict == "failed"
    delivery = get_delivery(store, result.delivery_id)
    model_grant = preauth.register(scope=["model.m27"], max_calls=5,
        expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(), source="隔离修复规划")
    request = CreatePlanningJobRequest(client_request_id="repair", expected_revision_id=task.current_revision_id,
        preauth_id=model_grant.id, model_key="m27", dry=True, repair_delivery_id=delivery.delivery_id)
    return store, client, task, run, root, tool_grant, model_grant, delivery, request


def test_failed_evidence_reaches_planner_and_repaired_file_passes_original_methods(factory):
    store, client, task, run, root, tools, model_grant, delivery, request = failed_case(factory)
    ticket, _ = create_job(store, task.task_id, request)
    captured = []
    class Model:
        def invoke(self, payload):
            evidence = json.loads(payload[-1].content)["repair_evidence"]
            captured.append(evidence)
            return AIMessage(content=repaired_plan(delivery).model_dump_json(),response_metadata={"apcore_offline":True})
    job = run_job(store, ticket.job_id, model_factory=lambda _:Model())
    assert job.status == "proposed" and captured[0]["failures"][0]["detail"] == "sum=32.50"
    assert captured[0]["prior_plan"]["plan_id"] == run.plan_id
    assert captured[0]["task_id"] == task.task_id and captured[0]["manifest_digest"] == delivery.manifest_digest
    assert preauth.get(model_grant.id).calls_used == 1
    assert create_job(store, task.task_id, request) == (ticket, None)
    assert run_job(store, ticket.job_id, model_factory=lambda _:pytest.fail("replayed model")) == job
    plan = store.get_plan(job.plan_id)
    assert plan.repair.source_delivery_id == delivery.delivery_id
    assert (root/"sales.csv").read_text(encoding="utf-8").endswith("22.50\n")  # proposal has no IO effect
    repaired = client.queue_task_run(task.task_id, CreateRunRequest(client_request_id="fixed-run",
        revision_id=task.current_revision_id, plan_id=plan.plan_id))
    client.execute_task_run(repaired.run_id, ExecuteRunRequest(preauth_id=tools.id))
    result = verify_predefined_delivery(store, repaired.run_id)
    assert result.verdict == "passed" and preauth.get(tools.id).calls_used == 2
    assert store.get_revision(task.current_revision_id).required_checks[0].criterion.expected == 30.50
    assert get_delivery(store, delivery.delivery_id).checks[0].verdict == "failed"
    # Lost responses after a later repair still replay original published proposal/ticket.
    assert create_job(TaskStore(), task.task_id, request) == (ticket, None)
    assert store.create_plan(task.task_id, task.current_revision_id, PlanProposal.model_validate(plan.model_dump(
        exclude={"task_id", "revision_id", "plan_id"})), default_registry().keys(), client_request_id="planning:"+job.job_id) == plan


@pytest.mark.parametrize("kind", ["same_bytes", "wrong_failure", "wrong_delivery", "no_basis", "unrelated_path"])
def test_unjustified_repair_does_not_publish_plan(factory, kind):
    store, _, task, _, _, _, grant, delivery, request = failed_case(factory)
    proposal = repaired_plan(delivery)
    if kind == "same_bytes":
        proposal = repaired_plan(delivery, content="amount\n10.00\n22.50\n")
    elif kind == "wrong_failure":
        proposal = proposal.model_copy(update={"repair":proposal.repair.model_copy(update={"failed_criterion_ids":("criterion-2",)})})
    elif kind == "wrong_delivery":
        proposal = proposal.model_copy(update={"repair":proposal.repair.model_copy(update={"source_delivery_id":"invented"})})
    elif kind == "no_basis":
        proposal = proposal.model_copy(update={"repair":None})
    else:
        step = proposal.steps[0]
        proposal = proposal.model_copy(update={"steps":(step.model_copy(update={"inputs":{**step.inputs,"path":LiteralInput(value="unrelated.txt")}}),)})
    ticket, _ = create_job(store, task.task_id, request)
    job = run_job(store, ticket.job_id, model_factory=lambda _:ScriptedChatModel(script=[AIMessage(content=proposal.model_dump_json())]))
    assert job.status == "unknown" and job.plan_id is None and len(store.list_plans(task.task_id)) == 1
    assert preauth.get(grant.id).calls_used == 1


def test_stale_or_other_task_evidence_is_rejected_before_model_dispatch(factory):
    store, _, task, _, root, _, grant, delivery, request = failed_case(factory)
    other = store.create_task("另一委托", RevisionSpec(request_text="另一个任务", objective="其他", criteria=("标准",)))
    with pytest.raises(Conflict):
        create_job(store, other.task_id, request.model_copy(update={"expected_revision_id":other.current_revision_id}))
    (root/"sales.csv").write_text("amount\n1\n2\n", encoding="utf-8")
    with pytest.raises(Conflict, match="changed"):
        create_job(store, task.task_id, request)
    assert preauth.get(grant.id).calls_used == 0


def test_evidence_change_after_job_creation_prevents_model_call(factory):
    store, _, task, _, root, _, grant, _, request = failed_case(factory)
    ticket, _ = create_job(store, task.task_id, request)
    (root/"sales.csv").write_text("changed", encoding="utf-8")
    result = run_job(store, ticket.job_id, model_factory=lambda _:pytest.fail("stale evidence invoked model factory"))
    assert result.status == "unknown" and preauth.get(grant.id).calls_used == 0


def test_plain_jobs_and_plans_preserve_legacy_fingerprints(factory):
    store, _, task, _, _, grant = factory()
    request = CreatePlanningJobRequest(client_request_id="old", expected_revision_id=task.current_revision_id,
        preauth_id=grant.id, model_key="m27", dry=True)
    ticket, _ = create_job(store, task.task_id, request)
    with store._connection() as conn:
        raw = conn.execute("SELECT request_json FROM requests WHERE operation=?", ("planning_job:"+task.task_id,)).fetchone()[0]
        assert "repair_delivery_id" not in raw
        raw_plan = conn.execute("SELECT request_json FROM requests WHERE operation=?", ("create_plan:"+task.task_id,)).fetchone()[0]
        assert '"repair"' not in raw_plan
    assert create_job(TaskStore(), task.task_id, request) == (ticket, None)
    old = get_job(store, ticket.job_id).model_dump_json(exclude={"repair_delivery_id"})
    from apcore.tasks.planning_jobs import PlanningJob
    assert PlanningJob.model_validate_json(old).repair_delivery_id is None


def test_public_repair_job_uses_server_evidence_and_sdk_preserves_basis(factory, monkeypatch):
    from apcore.tasks import planning_jobs
    store, _, task, _, _, _, grant, delivery, request = failed_case(factory)
    monkeypatch.setattr(planning_jobs, "_offline_model", lambda *args:ScriptedChatModel(
        script=[AIMessage(content=repaired_plan(delivery).model_dump_json())]))
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        ticket = remote.create_planning_job(task.task_id, request)
        assert remote.create_planning_job(task.task_id, request) == ticket
        job = remote.get_planning_job(ticket.job_id)
        assert job.status == "proposed" and job.repair_delivery_id == delivery.delivery_id
        assert remote.get_task_plan(job.plan_id).repair.strategy_change == "修正第二行而非放宽总额预期"
        changed = request.model_copy(update={"repair_delivery_id":"different"})
        response = http.post(f"/v3/tasks/{task.task_id}/planning-jobs", json=changed.model_dump(mode="json"))
        assert response.status_code == 409
        body = request.model_dump(mode="json")
        body["failed_checks"] = [{"verdict":"failed"}]
        assert http.post(f"/v3/tasks/{task.task_id}/planning-jobs", json=body).status_code == 422
    assert preauth.get(grant.id).calls_used == 1


def test_only_unknown_result_is_not_relabelled_as_fixable_failure(factory):
    from apcore.criteria import ArtifactRequirement, IndependentReview
    method = ArtifactRequirement(path="sales.csv", criterion=IndependentReview(id="criterion-1", reason="尚需业务独立评审"))
    store, _, task, run, _, _ = factory(checks=(method,))
    result = verify_predefined_delivery(store, run.run_id)
    assert result.verdict == "unknown"
    with pytest.raises(Conflict, match="actual failed"):
        load_repair_evidence(store, task.task_id, task.current_revision_id, result.delivery_id)


def test_cancel_during_repair_model_cannot_publish_a_plan(factory):
    from apcore.tasks.planning_jobs import stop_job
    store, _, task, _, _, _, grant, delivery, request = failed_case(factory)
    ticket, _ = create_job(store, task.task_id, request)
    class CancelingModel:
        def invoke(self, payload):
            stop_job(store, ticket.job_id)
            return AIMessage(content=repaired_plan(delivery).model_dump_json())
    assert run_job(store, ticket.job_id, model_factory=lambda _:CancelingModel()).status == "canceled"
    assert len(store.list_plans(task.task_id)) == 1 and preauth.get(grant.id).calls_used == 1


def test_new_repair_parameters_do_not_inherit_an_exact_old_action_approval(factory):
    from apcore.execution.tools import authorization_scope
    from apcore.service import ServiceError
    store, client, task, run, root, _, _, delivery, _ = failed_case(factory)
    scope = authorization_scope(store.run_actions(run.run_id)[0])
    exact = preauth.register(scope=[scope], max_calls=1,
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(), source="旧动作精确授权反例")
    plan = store.create_plan(task.task_id, task.current_revision_id, repaired_plan(delivery), default_registry().keys())
    repaired = client.queue_task_run(task.task_id, CreateRunRequest(client_request_id="fix", revision_id=task.current_revision_id, plan_id=plan.plan_id))
    with pytest.raises(ServiceError):
        client.execute_task_run(repaired.run_id, ExecuteRunRequest(preauth_id=exact.id))
    assert (root/"sales.csv").read_text(encoding="utf-8").endswith("22.50\n")
    assert preauth.get(exact.id).calls_used == 0


@pytest.mark.parametrize("kind", ["valid", "wrong_delivery", "wrong_failure", "wrong_acceptance", "no_basis", "dynamic_write", "unrelated_path"])
def test_repair_generation_contract_matches_current_evidence(factory, kind):
    from jsonschema import Draft202012Validator
    from apcore.tasks.planner import _planning_payload
    store, _, task, _, _, _, _, delivery, _ = failed_case(factory)
    evidence = load_repair_evidence(store, task.task_id, task.current_revision_id, delivery.delivery_id)
    raw = repaired_plan(delivery).model_dump(mode="json")
    raw.pop("capability_selection", None)  # The model schema forbids it; the product fills it.
    step = raw["steps"][0]
    step["literal_inputs"] = {key: value["value"] for key, value in step.pop("inputs").items()}
    step["output_inputs"] = {}
    if kind == "wrong_delivery": raw["repair"]["source_delivery_id"] = "other-delivery"
    elif kind == "wrong_failure": raw["repair"]["failed_criterion_ids"] = ["criterion-not-failed"]
    elif kind == "wrong_acceptance": step["acceptance_ids"] = ["invented-requirement"]
    elif kind == "no_basis": raw["repair"] = None
    elif kind == "unrelated_path": step["literal_inputs"]["path"] = "unrelated.txt"
    elif kind == "dynamic_write":
        del step["literal_inputs"]["content"]
        step["output_inputs"]["content"] = {"kind":"step_output", "step_id":"read"}
    payload = _planning_payload(store.get_revision(task.current_revision_id), default_registry(), evidence)
    prompt = payload[0].content
    schema = json.loads(prompt[prompt.index("{"):])
    assert Draft202012Validator(schema).is_valid(raw) == (kind == "valid")
