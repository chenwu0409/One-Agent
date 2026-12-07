"""Frozen evaluation controls: zero-network requests and independent usage proof."""
import copy
import hashlib
import importlib.util
from pathlib import Path

import httpx
import pytest

_module = importlib.util.spec_from_file_location("planning1",
    Path(__file__).parents[1] / "scripts/evaluate_m1_planning_recovery.py")
runner = importlib.util.module_from_spec(_module)
_module.loader.exec_module(runner)


def snapshot(spent=0, held=0, pending=0, unknown=0):
    return {"spent": {"input_tokens": spent, "output_tokens": 0, "total_tokens": spent, "calls": int(spent > 0)},
            "reserved": {"total_tokens": held}, "pending_calls": pending, "unknown_calls": unknown}


@pytest.mark.parametrize("spent,wire,expected", [(0, 52488, None), (0, 52489, "context_exceeded"),
    (366025, 100, None), (366026, 100, "budget_exhausted"), (424025, 100, "budget_exhausted")])
def test_fixed_reservation_and_wire_bounds(spent, wire, expected):
    assert runner.admission_kind(snapshot(spent), wire) == expected


@pytest.mark.parametrize("field,value", [("pending_calls", 1), ("unknown_calls", 1),
    ("pending_calls", True), ("unknown_calls", -1), ("spent", None)])
def test_unknown_or_invalid_control_never_admits(field, value):
    state = snapshot()
    state[field] = value
    assert runner.admission_kind(state, 100) == "control_unavailable"


def test_second_call_uses_actual_release_without_reducing_fixed_bound(tmp_path, monkeypatch):
    from apcore import budget, models
    monkeypatch.setenv("AP_HOME", str(tmp_path / "runtime"))
    monkeypatch.setattr(models, "_RUNTIME", {})
    monkeypatch.setattr(budget, "task_budget_config", lambda: {"max_total_tokens": runner.CEILING - runner.CARRIED,
        "max_input_tokens": 0, "max_output_tokens": 0, "max_cost_cny": 0})
    spec = models.register_runtime_model(model=runner.MODEL_NAME, provider_key="minimax",
        base_url="https://offline.invalid/v1", api_key="synthetic",
        context_window=runner.INPUT_BOUND, max_output=runner.OUTPUT_CAP)
    first = budget.reserve_call("same-task", spec.key)
    assert first.bounds.input_tokens + first.bounds.output_tokens == runner.FIXED_RESERVATION
    assert runner.admission_kind(budget.snapshot("same-task"), 100) == "control_unavailable"
    budget.settle_call(first.id, budget.BudgetAmount(input_tokens=3000, output_tokens=1000, cost_cny=None))
    assert runner.admission_kind(budget.snapshot("same-task"), 100) is None
    second = budget.reserve_call("same-task", spec.key)
    assert second.bounds == first.bounds
    budget.settle_call(second.id, None)
    assert runner.admission_kind(budget.snapshot("same-task"), 100) == "control_unavailable"


def test_measure_matches_real_planning_serialization_without_credentials_or_network(monkeypatch, tmp_path):
    from apcore import models
    from apcore.capabilities import default_registry
    from apcore.tasks.models import RevisionSpec
    from apcore.tasks.planner import _planning_payload
    from apcore.tasks.store import TaskStore
    from langchain_openai import ChatOpenAI
    monkeypatch.setenv("AP_HOME", str(tmp_path / "runtime"))
    monkeypatch.setattr(models, "_RUNTIME", {})
    spec = models.register_runtime_model(model=runner.MODEL_NAME, provider_key="minimax",
        base_url="https://offline.invalid/v1", api_key="synthetic",
        context_window=runner.INPUT_BOUND, max_output=runner.OUTPUT_CAP)
    store = TaskStore()
    task = store.create_task("planning control", RevisionSpec(request_text="Compare the two options using only the supplied facts",
        objective="Save the comparison as report.txt", constraints=("Only supplied materials",),
        criteria=("The report keeps unknown costs unknown",)), client_request_id="control")
    revision = store.get_revision(task.current_revision_id)
    messages = _planning_payload(revision, default_registry())
    measured = runner.measure(messages)
    seen = []

    def provider(request):
        seen.append(request.content)
        return httpx.Response(200, json={"id": "offline", "object": "chat.completion", "model": runner.MODEL_NAME,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})

    with httpx.Client(transport=httpx.MockTransport(provider)) as transport:
        monkeypatch.setattr(models, "ChatOpenAI", lambda **kw: ChatOpenAI(
            **{**kw, "http_client": transport, "temperature": 0, "timeout": 60, "max_retries": 0}))
        models.structured_model(spec.key, models.build_chat_model(spec.key)).invoke(messages)
    assert len(seen) == 1
    assert measured == {"wire_bytes": len(seen[0]), "request_digest": hashlib.sha256(seen[0]).hexdigest()}


def phase():
    return {"requests": 1, "http_status": 200,
            "usage": {"prompt_tokens": 2000, "completion_tokens": 1000, "total_tokens": 3000}}


def test_transport_receipts_must_match_independent_task_ledger():
    state = snapshot(2000)
    state["spent"].update(output_tokens=1000, total_tokens=3000)
    assert runner.reconcile_usage(state, [phase(), {"requests": 0}])
    assert runner.reconcile_usage(snapshot(), [])
    for change in ({"requests": 2}, {"usage": None}, {"http_status": 500},
                   {"usage": {"prompt_tokens": True, "completion_tokens": 1000, "total_tokens": 1001}},
                   {"usage": {"prompt_tokens": 2000, "completion_tokens": 1000, "total_tokens": 3001}}):
        bad = phase()
        bad.update(change)
        assert not runner.reconcile_usage(state, [bad])
    for change in ({"unknown_calls": 1}, {"pending_calls": True}, {"spent": {}}):
        bad = copy.deepcopy(state)
        bad.update(change)
        assert not runner.reconcile_usage(bad, [phase()])
    assert not runner.reconcile_usage(snapshot(), [phase()])


def test_reused_task_ledger_is_compared_against_the_frozen_intake_baseline():
    """The inherited 3321 intake tokens must not be counted as this run's usage."""
    baseline = {"input_tokens": 2474, "output_tokens": 847, "total_tokens": 3321, "calls": 1}
    state = snapshot(3321)
    state["spent"].update(input_tokens=2474, output_tokens=847, total_tokens=3321, calls=1)
    assert not runner.reconcile_usage(state, [phase()])
    state = snapshot(6321)
    state["spent"].update(input_tokens=4474, output_tokens=1847, total_tokens=6321, calls=2)
    assert runner.reconcile_usage(state, [phase()], baseline)
    state = snapshot(6322)
    state["spent"].update(input_tokens=4474, output_tokens=1847, total_tokens=6322, calls=2)
    assert not runner.reconcile_usage(state, [phase()], baseline)
