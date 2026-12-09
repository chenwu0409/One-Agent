from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event

from langchain_core.messages import AIMessage
import pytest

from apcore import preauth
from apcore.capabilities import default_registry, CapabilityRegistry
from apcore.tasks.models import RunStatus
from apcore.tasks.planning import LiteralInput
from apcore.tasks.repair import advance_cycle, get_cycle, stop_cycle
from apcore.tenancy import tenant_scope
from test_repair_cycles import factory, configured, repaired_plan


def test_cancel_inflight_model_preserves_consumption_but_publishes_no_plan(factory):
    store,_,task,_,root,tools,models,failed,_,ticket,_ = configured(factory)
    advance_cycle(store,ticket.cycle_id,owner="prepare")
    entered,release = Event(),Event()
    class Model:
        def invoke(self,payload):
            entered.set()
            assert release.wait(15)
            return AIMessage(content=repaired_plan(failed).model_dump_json())
    def run():
        with tenant_scope("default"):
            return advance_cycle(store,ticket.cycle_id,owner="inflight",model_factory=lambda _:Model())
    with ThreadPoolExecutor(max_workers=1) as pool:
        work=pool.submit(run)
        try:
            assert entered.wait(15)
            canceled=stop_cycle(store,ticket.cycle_id)
        finally:
            release.set()
        assert work.result(timeout=20) == canceled
    assert canceled.status == "canceled" and len(store.list_plans(task.task_id)) == len(store.list_runs(task.task_id).items) == 1
    assert (root/"sales.csv").read_text(encoding="utf-8").endswith("22.50\n")
    assert preauth.get(models.id).calls_used == 1 and preauth.get(tools.id).calls_used == 1


@pytest.mark.parametrize("intervention",["stop","revoke"])
def test_inflight_write_is_recorded_but_following_write_is_never_dispatched(factory,monkeypatch,intervention):
    from apcore.tasks import orchestrator
    store,_,_,_,root,tools,models,failed,_,ticket,_ = configured(factory)
    proposal=repaired_plan(failed)
    first=proposal.steps[0]
    later=first.model_copy(update={"id":"later","depends_on":(first.id,),
        "inputs":{"path":LiteralInput(value="sales.csv"),"content":LiteralInput(value="MUST_NOT_WRITE_AFTER_INTERVENTION")}})
    proposal=proposal.model_copy(update={"steps":(first,later)})
    class Model:
        def invoke(self,payload):
            return AIMessage(content=proposal.model_dump_json(), response_metadata={"apcore_offline": True})
    advance_cycle(store,ticket.cycle_id,owner="prepare")
    executing=advance_cycle(store,ticket.cycle_id,owner="plan",model_factory=lambda _:Model())
    assert executing.status == "executing", executing.reason_code
    entered,release=Event(),Event()
    original=default_registry().get("write_file","v1")
    calls=[]
    class Tool:
        def invoke(self,args):
            calls.append(args.copy())
            result=original.tool.invoke(args)
            entered.set()
            assert release.wait(15)
            return result
    registry=CapabilityRegistry()
    registry.register(replace(original,tool=Tool()))
    # 产品侧现在按"本次任务的适用范围"建目录（default_registry(scope=...)），
    # 这里的替身接受并忽略关键字参数即可，测的仍是在手写这件事。
    monkeypatch.setattr(orchestrator,"default_registry",lambda **_:registry)
    def run():
        with tenant_scope("default"):
            return advance_cycle(store,ticket.cycle_id,owner="inflight")
    with ThreadPoolExecutor(max_workers=1) as pool:
        work=pool.submit(run)
        try:
            assert entered.wait(15)
            action=store.run_actions(executing.current_run_id)[0]
            assert action.state == "dispatched"
            if intervention == "stop":
                stop_cycle(store,ticket.cycle_id)
            else:
                preauth.revoke(tools.id)
        finally:
            release.set()
        work.result(timeout=20)
    if intervention == "revoke":
        advance_cycle(store,ticket.cycle_id,owner="classify")
    cycle=get_cycle(store,ticket.cycle_id)
    assert cycle.status == ("canceled" if intervention == "stop" else "needs_decision")
    assert store.get_run(executing.current_run_id).status == (RunStatus.STOPPED if intervention == "stop" else RunStatus.WAITING_DECISION)
    actions=store.run_actions(executing.current_run_id)
    assert actions[0].state == "succeeded" and actions[0].receipt_digest
    assert all(a.state == "intent" and a.reservation_ref is None for a in actions[1:])
    assert len(calls) == 1 and (root/"sales.csv").read_text(encoding="utf-8").endswith("20.50\n")
    assert preauth.get(tools.id).calls_used == 2 and preauth.get(models.id).calls_used == 1
    assert cycle.attempts[0].result_delivery_id is None  # known in-flight effect is not a verified delivery
