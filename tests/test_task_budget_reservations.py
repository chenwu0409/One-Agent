"""Budget admission checks actual dispatches, process races and persisted unknown usage."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from apcore import budget, modelcall, models


def cap(cost=0.0012, inp=0, out=0, total=0):
    return dict(max_cost_cny=cost, max_input_tokens=inp, max_output_tokens=out, max_total_tokens=total)


def spec(**changes):
    return SimpleNamespace(**(dict(context_window=100, max_output=20, price_in=10.,
        price_out=10., price_cache_in=1., price_cache_write=10., local=False) | changes))


@pytest.fixture(autouse=True)
def context(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(budget, "task_budget_config", lambda: cap())
    monkeypatch.setattr(models, "get_spec", lambda key: spec())
    monkeypatch.setattr(modelcall, "get_spec", lambda key: spec())
    monkeypatch.setattr(modelcall.rl, "gate", lambda model: {"allowed": True})


class Counter:
    def __init__(self, message=None, error=None):
        self.calls = 0
        self.message = message if message is not None else AIMessage(content="ok",
            usage_metadata=dict(input_tokens=1, output_tokens=1, total_tokens=2))
        self.error = error

    def invoke(self, payload):
        self.calls += 1
        if self.error:
            raise self.error
        return self.message


def call(model, **extra):
    return modelcall.call_model(key="test", model=model, payload=[], thread_id="run",
                               budget_task_id="task", output_reserve=20, **extra)


def entries():
    return json.loads(budget.ledger_path().read_text(encoding="utf-8"))["reservations"]


def test_real_usage_settles_once_and_returns_unused_reservation():
    model = Counter()
    assert call(model).ok and model.calls == 1
    snap = budget.snapshot("task")
    assert snap["spent"] == dict(cost_cny=.00002, input_tokens=1, output_tokens=1, total_tokens=2, calls=1)
    assert snap["reserved"]["cost_cny"] == 0 and snap["pending_calls"] == 0
    reservation = budget.BudgetReservation.model_validate(next(iter(entries().values())))
    assert reservation.bounds.cost_cny == .0012 and reservation.status == "settled"
    assert budget.settle_call(reservation.id, reservation.actual) == reservation
    assert budget.snapshot("task")["spent"]["calls"] == 1
    with pytest.raises(budget.BudgetUnavailable):
        budget.settle_call(reservation.id, None)
    # Actual spend is low, but a full second conservative bound no longer fits.
    assert call(model).kind == modelcall.KIND_BUDGET and model.calls == 1


def test_preflight_failure_releases_only_undispatched_reservation():
    model = Counter()
    def expired():
        raise RuntimeError("lease changed")
    assert call(model, preflight=expired).kind == modelcall.KIND_CONTROL
    assert model.calls == 0
    reservation = budget.BudgetReservation.model_validate(next(iter(entries().values())))
    assert reservation.status == "released"
    assert budget.release_call(reservation.id) == reservation
    assert budget.snapshot("task")["pending_calls"] == 0
    assert call(model).ok and model.calls == 1


@pytest.mark.parametrize("message,error", [(AIMessage(content="missing usage"), None),
    (None, TimeoutError("possibly dispatched")),
    (AIMessage(content="over bound", usage_metadata=dict(input_tokens=101,output_tokens=1,total_tokens=102)), None)])
def test_missing_usage_exception_or_over_bound_never_releases_or_returns_success(message, error, monkeypatch):
    model = Counter(message, error)
    result = call(model)
    assert not result.ok and model.calls == 1
    assert result.dispatch_state == ("unknown" if error is not None else "response_received")
    first = next(iter(entries().values()))
    assert first["status"] == "unknown"
    assert budget.snapshot("task")["unknown_calls"] == 1
    with pytest.raises(budget.BudgetUnavailable):
        budget.reset("task")
    with pytest.raises(budget.BudgetUnavailable):
        budget.release_call(first["id"])
    monkeypatch.setattr(budget, "task_budget_config", lambda: cap(0))
    assert not call(model).ok and model.calls == 1  # Disabling caps cannot erase unknown work.


@pytest.mark.parametrize("dimension", ["max_input_tokens", "max_output_tokens", "max_total_tokens"])
def test_token_dimensions_include_pending_bounds(dimension, monkeypatch):
    limits = cap(0)
    limits[dimension] = {"max_input_tokens":100,"max_output_tokens":20,"max_total_tokens":120}[dimension]
    monkeypatch.setattr(budget, "task_budget_config", lambda: limits)
    first = budget.reserve_call("task", "test")
    with pytest.raises(budget.BudgetExceeded):
        budget.reserve_call("task", "another-model")
    assert budget.snapshot("task")["spent"]["calls"] == 0
    assert budget.snapshot("task")["pending_calls"] == 1
    budget.release_call(first.id)
    assert budget.reserve_call("task", "test") is not None


def test_corrupt_or_unknown_reservation_is_never_discarded():
    path = budget.ledger_path()
    raw = json.dumps({"tasks":{}, "reservations":{"broken":{}}})
    path.write_text(raw, encoding="utf-8")
    model = Counter()
    assert call(model).kind == modelcall.KIND_CONTROL and model.calls == 0
    assert path.read_text(encoding="utf-8") == raw


def test_legacy_json_and_tenant_isolation(monkeypatch):
    from apcore.tenancy import tenant_scope
    path = budget.ledger_path()
    path.write_text(json.dumps({"tasks":{"old":{"cost_cny":.1,"calls":1}}}), encoding="utf-8")
    assert budget.snapshot("old")["spent"]["cost_cny"] == .1
    first = budget.reserve_call("task", "test")
    with tenant_scope("other"):
        assert budget.snapshot("task")["pending_calls"] == 0
        assert budget.reserve_call("task", "test") is not None
    assert entries()[first.id]["status"] == "held"


def test_unpriced_remote_is_not_free_and_local_zero_is_known(monkeypatch):
    monkeypatch.setattr(models, "get_spec", lambda key: spec(price_in=0., price_out=0.))
    model = Counter()
    assert call(model).kind == modelcall.KIND_CONTROL and model.calls == 0
    monkeypatch.setattr(models, "get_spec", lambda key: spec(price_in=0., price_out=0., local=True))
    assert call(model).ok and model.calls == 1


def test_unknown_price_token_usage_blocks_later_money_budget(monkeypatch):
    monkeypatch.setattr(models, "get_spec", lambda key: spec(price_in=0., price_out=0.))
    monkeypatch.setattr(budget, "task_budget_config", lambda: cap(0, total=120))
    model = Counter()
    assert call(model).ok
    assert budget.snapshot("task")["cost_unknown_calls"] == 1
    monkeypatch.setattr(budget, "task_budget_config", lambda: cap(10))
    assert not call(model).ok and model.calls == 1
    assert budget.snapshot("task")["remaining_cny"] is None


@pytest.mark.parametrize("when", ["reserve", "settle"])
def test_persistence_failure_never_dispatches_or_delivers_success(when, monkeypatch):
    original = budget._write
    writes = []
    def fail(path, data):
        writes.append(None)
        if when == "reserve" or len(writes) > 1:
            raise OSError("private path must not leak")
        original(path, data)
    monkeypatch.setattr(budget, "_write", fail)
    model = Counter()
    result = call(model)
    assert result.kind == modelcall.KIND_CONTROL
    assert result.dispatch_state == ("not_dispatched" if when == "reserve" else "response_received")
    assert model.calls == (0 if when == "reserve" else 1)
    assert "private" not in result.detail
    if when == "settle":
        assert next(iter(entries().values()))["status"] == "held"


CHILD = '''
import json, os, sys, time
from pathlib import Path
from types import SimpleNamespace
from langchain_core.messages import AIMessage
from apcore import budget, models, modelcall
root, mode = Path(sys.argv[1]), sys.argv[2]
if mode == "record":
    for i in range(25): budget.record("task",cost_cny=.00001,input_tokens=1)
    sys.exit(0)
budget.task_budget_config = lambda: dict(max_cost_cny=.0012,max_input_tokens=0,max_output_tokens=0,max_total_tokens=0)
models.get_spec = lambda key: SimpleNamespace(context_window=100,max_output=20,price_in=10.,price_out=10.,price_cache_in=1.,price_cache_write=10.,local=False)
modelcall.get_spec = models.get_spec
modelcall.rl.gate = lambda model: {"allowed": True}
marker = root / (str(os.getpid()) + ".called")
class Model:
    def invoke(self, payload):
        marker.write_text("actual invoke", encoding="utf-8")
        if mode == "crash": os._exit(71)
        while not (root / "release").exists(): time.sleep(.01)
        return AIMessage(content="ok",usage_metadata=dict(input_tokens=1,output_tokens=1,total_tokens=2))
(root / (str(os.getpid()) + ".ready")).write_text("ready",encoding="utf-8")
while not (root / "start").exists(): time.sleep(.01)
outcome = modelcall.call_model(key="test",model=Model(),payload=[],thread_id="run",budget_task_id="task",output_reserve=20)
print(json.dumps(dict(ok=outcome.ok,kind=outcome.kind)),flush=True)
'''


def wait_for(predicate, processes, timeout=20):
    """等一个条件成立。

    超时只是"没等到"，不是"不变量被打破"：整机负载高的时候，
    子进程光是把 langchain 导入进来就可能超过二十秒。
    所以"两个子进程就位"这一步给宽一点的时间（见下面的调用处），
    被守住的不变量——只有一个进程真的发起调用——一条都没有放松。
    """
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("process budget evidence timed out: " + str([p.poll() for p in processes]))
        time.sleep(.01)


def test_two_real_processes_only_one_invoke_and_crash_hold_survives(tmp_path):
    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    children = [subprocess.Popen([sys.executable, str(script), str(tmp_path), "race"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=os.environ.copy()) for _ in range(2)]
    try:
        wait_for(lambda: len(list(tmp_path.glob("*.ready"))) == 2, children, timeout=90)
        (tmp_path / "start").touch()
        wait_for(lambda: any(p.poll() is not None for p in children) and len(list(tmp_path.glob("*.called"))) >= 1, children, timeout=60)
        assert len(list(tmp_path.glob("*.called"))) == 1
        (tmp_path / "release").touch()
        results = []
        for child in children:
            stdout, stderr = child.communicate(timeout=20)
            assert child.returncode == 0, stderr
            results.append(json.loads(stdout))
        assert sum(r["ok"] for r in results) == 1
        assert sum(r["kind"] == modelcall.KIND_BUDGET for r in results) == 1
        assert budget.snapshot("task")["spent"]["calls"] == 1
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=10)
    budget.reset("task")
    crashed = subprocess.run([sys.executable, str(script), str(tmp_path), "crash"],
        capture_output=True, text=True, timeout=20, env=os.environ.copy())
    assert crashed.returncode == 71, crashed.stderr
    assert budget.snapshot("task")["pending_calls"] == 1
    model = Counter()
    assert not call(model).ok and model.calls == 0
    assert next(iter(entries().values()))["status"] == "held"


def test_real_process_accounting_cannot_overwrite_another_writer(tmp_path):
    script = tmp_path / "child-record.py"
    script.write_text(CHILD, encoding="utf-8")
    children = [subprocess.Popen([sys.executable, str(script), str(tmp_path), "record"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=os.environ.copy()) for _ in range(3)]
    try:
        for child in children:
            _, stderr = child.communicate(timeout=30)
            assert child.returncode == 0, stderr
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=10)
    snap = budget.snapshot("task")
    assert snap["spent"]["input_tokens"] == snap["spent"]["calls"] == 75
    assert snap["spent"]["cost_cny"] == .00075


def test_budget_backup_restores_inflight_bounds(tmp_path, monkeypatch):
    from apcore.backup import create_backup, restore_backup
    reservation = budget.reserve_call("task", "test")
    home = budget.ledger_path().parent.parent
    manifest = create_backup(home, name="budget-bounds")
    target = tmp_path / "restored"
    restore_backup(Path(manifest["archive"]), home=target)
    monkeypatch.setenv("AP_HOME", str(target))
    from apcore.settings import get_settings
    get_settings.cache_clear()
    assert entries()[reservation.id]["status"] == "held"
    assert budget.snapshot("task")["pending_calls"] == 1
    assert not call(Counter()).ok


def test_trusted_authorization_rejection_releases_undispatched_budget():
    from apcore.execution.models import AuthorizedModel
    base = Counter()
    result = call(AuthorizedModel(base, "test", "no-such-grant"))
    assert not result.ok and base.calls == 0
    assert result.dispatch_state == "not_dispatched"
    assert next(iter(entries().values()))["status"] == "released"
    assert budget.snapshot("task")["pending_calls"] == 0


def test_summary_and_cli_show_pending_even_before_first_usage(capsys):
    from apcore.cli import _print_task_budget
    budget.reserve_call("task", "test")
    summary = budget.tenant_summary()
    assert summary["tasks"] == 1 and summary["pending_calls"] == 1
    assert summary["reserved_cost_cny"] == .0012 and summary["cost_cny"] == 0
    _print_task_budget(summary)
    assert "预留不表示实际花费" in capsys.readouterr().out


def test_trusted_offline_model_does_not_create_a_real_reservation():
    from apcore.fake import ScriptedChatModel
    model = ScriptedChatModel(script=[AIMessage(content="offline")])
    assert call(model).ok
    assert not budget.ledger_path().exists()
    assert budget.snapshot("task")["spent"]["calls"] == 0


def test_stop_after_admission_prevents_invoke_and_releases_bounds(monkeypatch):
    stopped = []
    original = budget.reserve_call
    def reserve(*args, **kwargs):
        result = original(*args, **kwargs)
        stopped.append(True)
        return result
    monkeypatch.setattr(budget, "reserve_call", reserve)
    monkeypatch.setattr(modelcall.cancel, "stop_requested", lambda _: bool(stopped))
    model = Counter()
    assert call(model).kind == modelcall.KIND_CANCELED and model.calls == 0
    assert next(iter(entries().values()))["status"] == "released"


def test_failed_atomic_replace_preserves_previous_accounting(monkeypatch):
    budget.record("task", input_tokens=3)
    original = budget.ledger_path().read_bytes()
    def fail(*args):
        raise OSError("replace failed")
    monkeypatch.setattr(budget.os, "replace", fail)
    with pytest.raises(OSError):
        budget.record("task", input_tokens=4)
    assert budget.ledger_path().read_bytes() == original
    assert not list(budget.ledger_path().parent.glob("task_budget.json.*.tmp"))


def test_missing_task_identity_cannot_bypass_enabled_budget():
    model = Counter()
    result = modelcall.call_model(key="test", model=model, payload=[], output_reserve=20)
    assert result.kind == modelcall.KIND_CONTROL and model.calls == 0


@pytest.mark.parametrize("allowed_calls", [1, 2])
def test_subagent_work_and_finalize_charge_business_parent_not_new_thread(allowed_calls, monkeypatch):
    from apcore.graph import build_graph
    from apcore.subagents.delegate import delegate
    from apcore.runtime_ctx import get_budget_task

    monkeypatch.setattr(models, "get_spec", lambda key: spec(context_window=20000))
    monkeypatch.setattr(modelcall, "get_spec", lambda key: spec(context_window=20000))
    monkeypatch.setattr(budget, "task_budget_config", lambda: cap(.2002 * allowed_calls))
    model = Counter(AIMessage(content=json.dumps(dict(summary="synthetic result", evidence=[],
        open_issues=[], artifacts=[])), usage_metadata=dict(input_tokens=1,output_tokens=1,total_tokens=2)))
    # Real graph registration supplies the identity later used by the delegation tool.
    build_graph(thread_id="parent-checkpoint", budget_task_id="business-parent", tools_enabled=False,
                model_factory=lambda key, tools: model)
    assert get_budget_task("parent-checkpoint") == "business-parent"
    result = delegate({"task_id":"fresh-child-id", "role":"reviewer", "objective":"synthetic read-only task"},
                      parent_thread="parent-checkpoint", model_factory=lambda key, tools:model)
    assert model.calls == allowed_calls
    assert result["status"] == ("done" if allowed_calls == 2 else "blocked")
    assert budget.snapshot("business-parent")["spent"]["calls"] == allowed_calls
    assert budget.snapshot("parent-checkpoint")["spent"]["calls"] == 0
    assert budget.snapshot(result["sub_thread"])["spent"]["calls"] == 0
    assert {r["task_id"] for r in entries().values()} == {"business-parent"}


def test_small_real_cost_is_not_rounded_away_from_remaining_budget(monkeypatch):
    monkeypatch.setattr(models, "get_spec", lambda key: spec(price_in=.01, price_out=.01,
        price_cache_in=0., price_cache_write=.01))
    monkeypatch.setattr(budget, "task_budget_config", lambda: cap(.000002))
    model = Counter()
    assert call(model).ok and model.calls == 1
    assert budget.snapshot("task")["spent"]["cost_cny"] == pytest.approx(.00000002)
    assert call(model).kind == modelcall.KIND_BUDGET and model.calls == 1


def test_unpriced_unlimited_call_is_not_free_when_money_cap_is_later_enabled(monkeypatch):
    monkeypatch.setattr(models, "get_spec", lambda key: spec(price_in=0., price_out=0.))
    monkeypatch.setattr(budget, "task_budget_config", lambda: cap(0))
    model = Counter()
    assert call(model).ok and model.calls == 1
    snap = budget.snapshot("task")
    assert snap["spent"]["calls"] == 1 and snap["cost_unknown_calls"] == 1
    assert not entries()  # No bounded reservation was invented for an unlimited call.
    monkeypatch.setattr(budget, "task_budget_config", lambda: cap(100))
    assert not call(model).ok and model.calls == 1
    assert budget.snapshot("task")["remaining_cny"] is None


def test_truncated_response_is_known_spend_but_never_a_dispatchable_tool_result():
    message=AIMessage(content="{}",tool_calls=[{"name":"write_file","args":{"path":"report.txt","content":"partial"},"id":"partial"}],
        response_metadata={"finish_reason":"length"},usage_metadata=dict(input_tokens=1,output_tokens=1,total_tokens=2))
    model=Counter(message)
    outcome=call(model)
    assert not outcome.ok and outcome.kind=="response_truncated" and outcome.stopped
    assert outcome.dispatch_state=="response_received" and outcome.message==message
    assert outcome.usage["total_tokens"]==2 and model.calls==1
    snap=budget.snapshot("task")
    assert snap["spent"]["total_tokens"]==2 and snap["spent"]["calls"]==1
    assert snap["pending_calls"]==snap["unknown_calls"]==0


def test_missing_usage_is_still_unresolved_even_when_truncation_is_known():
    model=Counter(AIMessage(content="{}",response_metadata={"finish_reason":"length"}))
    outcome=call(model)
    assert not outcome.ok and outcome.kind==modelcall.KIND_CONTROL
    assert outcome.dispatch_state=="response_received" and outcome.message is None
    snap=budget.snapshot("task")
    assert snap["pending_calls"]==snap["unknown_calls"]==1
