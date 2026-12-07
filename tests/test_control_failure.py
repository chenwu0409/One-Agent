"""Resource control failure must block dispatch, including auxiliary calls."""
import pytest
from langchain_core.messages import AIMessage

from apcore import budget, contract, modelcall, runstate


class Counter:
    calls = 0

    def invoke(self, payload):
        self.calls += 1
        return AIMessage(content="must not be reached")


@pytest.mark.parametrize("failure", ["rate", "budget"])
def test_control_failure_sends_zero_calls(failure, monkeypatch, tmp_path):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    monkeypatch.setattr(modelcall.rl, "gate", lambda model: {"allowed": True})

    def unavailable(*args, **kwargs):
        raise OSError("sensitive internal failure")

    if failure == "rate":
        monkeypatch.setattr(modelcall.rl, "gate", unavailable)
    else:
        monkeypatch.setattr(budget, "check", unavailable)
    model = Counter()
    outcome = modelcall.call_model(key="m27", model=model, payload=[], thread_id="control-test")
    assert not outcome.ok and outcome.stopped
    assert outcome.kind == modelcall.KIND_CONTROL
    assert "sensitive" not in outcome.detail
    assert model.calls == 0


def test_control_failure_has_distinct_public_reason():
    from apcore.graph import _STOP_REASON_BY_KIND
    reason = _STOP_REASON_BY_KIND[modelcall.KIND_CONTROL]
    status, detail = runstate.classify({"stop_reason": reason, "done": True})
    assert status == contract.STATUS_FAILED
    assert "控制检查" in detail


@pytest.mark.parametrize("raw", ['broken JSON', '{}', '{"tasks":{"t":null}}', '{"tasks":{"t":{"cost_cny":NaN}}}'])
def test_corrupt_budget_is_not_reset_to_zero(raw, tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    monkeypatch.setattr(modelcall.rl, "gate", lambda model: {"allowed": True})
    path = budget.ledger_path()
    path.write_text(raw, encoding="utf-8")
    model = Counter()
    result = modelcall.call_model(key="m27", model=model, payload=[], thread_id="t")
    assert result.kind == modelcall.KIND_CONTROL
    assert model.calls == 0
    assert path.read_text(encoding="utf-8") == raw


def test_task_budget_identity_and_preflight_are_independent_of_checkpoint(monkeypatch, tmp_path):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    monkeypatch.setattr(modelcall.rl, "gate", lambda model: {"allowed": True})
    checks, records = [], []
    monkeypatch.setattr(budget, "check", lambda identity: checks.append(identity) or {"allowed":True})
    monkeypatch.setattr(modelcall, "record_usage", lambda key, ai, trace, task_id: records.append(task_id) or {})
    result = modelcall.call_model(key="m27", model=Counter(), payload=[], thread_id="checkpoint",
                                  budget_task_id="business-task", preflight=lambda: None)
    assert result.ok
    assert checks == ["business-task"] and records == ["business-task"]


def test_model_preflight_failure_sends_zero_requests(monkeypatch, tmp_path):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    monkeypatch.setattr(modelcall.rl, "gate", lambda model: {"allowed":True})
    monkeypatch.setattr(budget, "check", lambda identity: {"allowed":True})
    model = Counter()

    def expired():
        raise RuntimeError("lease revoked")

    result = modelcall.call_model(key="m27", model=model, payload=[], thread_id="run", preflight=expired)
    assert result.kind == modelcall.KIND_CONTROL and model.calls == 0
    assert result.dispatch_state == "not_dispatched"


def test_missing_dispatch_proof_does_not_mean_no_provider_call():
    # Old callers/mocks remain constructible, but cannot authorize a retry.
    result = modelcall.CallOutcome(ok=False,kind=modelcall.KIND_CONTROL)
    assert result.dispatch_state is None
