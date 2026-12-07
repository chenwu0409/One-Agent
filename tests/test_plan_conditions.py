"""Actual native branch dispatch; no model, script, or manufactured receipt."""
import pytest
from apcore.capabilities import default_registry
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.planning import Condition, LiteralInput, PlanProposal, StepSpec, validate_plan
from apcore.tasks.orchestrator import execute_plan, PlanBlocked
from apcore.tasks.store import TaskStore
from apcore.verification.artifacts import TextContains
from apcore.verification.delivery import create_delivery, DeliverySpec
from test_orchestrator import grant


def step(identity, *, dependencies=(), condition=None, path=None):
    return StepSpec(id=identity, objective=identity, capability="write_file" if path else "read_file_chunk",
        depends_on=dependencies, condition=condition, acceptance_ids=("criterion-1",),
        inputs={"path":LiteralInput(value=path or "flag.txt"),
            **({"content":LiteralInput(value="current result")} if path else {})})


def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME",str(tmp_path/"home"))
    root=tmp_path/"project";root.mkdir();(root/"flag.txt").write_text("yes",encoding="utf-8")
    store=TaskStore();task=store.create_task("branch",RevisionSpec(request_text="branch",objective="branch",criteria=("report",)))
    return store,task,root


@pytest.mark.parametrize("fact",["a.output","a.succeeded","b.output","missing.succeeded"])
def test_condition_rejects_nonancestor_before_plan_is_saved(tmp_path,monkeypatch,fact):
    store,task,root=setup(tmp_path,monkeypatch)
    with pytest.raises(ValueError,match="ancestor"):
        store.create_plan(task.task_id,task.current_revision_id,PlanProposal(rationale="bad reference",steps=(
            step("a"),step("b",condition=Condition(fact=fact,equals=True),path="report.txt"))),default_registry().keys())
    assert store.list_plans(task.task_id)==()
    assert not (root/"report.txt").exists()


@pytest.mark.parametrize("flag",["yes","no"])
def test_real_structured_receipt_selects_one_branch_and_drains_skipped_subtree(tmp_path,monkeypatch,flag):
    store,task,root=setup(tmp_path,monkeypatch);(root/"flag.txt").write_text(flag,encoding="utf-8")
    branches=[]
    for value in ("yes","no"):
        branches.extend((step(value,dependencies=("read",),condition=Condition(fact="read.output",equals=value,
            output_pointer=("content",)),path=value+".txt"),step(value+"-child",dependencies=(value,),path=value+"-child.txt")))
    plan=store.create_plan(task.task_id,task.current_revision_id,PlanProposal(rationale="actual branch",steps=(step("read"),*branches)),default_registry().keys())
    run=store.create_run(task.task_id,task.current_revision_id,"plan-v1",plan_id=plan.plan_id)
    approved=grant("tool.read_file_chunk.*","tool.write_file.*")
    assert execute_plan(store,run.run_id,owner="test",lease_seconds=60,workspace=root,preauth_id=approved.id).status==RunStatus.ENDED
    other="no" if flag=="yes" else "yes"
    assert (root/(flag+".txt")).read_text(encoding="utf-8")=="current result"
    assert (root/(flag+"-child.txt")).exists()
    assert not (root/(other+".txt")).exists() and not (root/(other+"-child.txt")).exists()
    actions=store.run_actions(run.run_id)
    assert len(actions)==3 and all(a.state=="succeeded" for a in actions)
    delivery=create_delivery(store,run.run_id,root,(DeliverySpec(path=flag+".txt",criteria=(TextContains(id="criterion-1",text="current result"),)),))
    assert delivery.checks[0].verdict=="passed"


@pytest.mark.parametrize("pointer,equals",[(("missing",),"yes"),(("content",),True),((),"yes")])
def test_unknown_receipt_condition_never_dispatches_write(tmp_path,monkeypatch,pointer,equals):
    store,task,root=setup(tmp_path,monkeypatch)
    plan=store.create_plan(task.task_id,task.current_revision_id,PlanProposal(rationale="unknown",steps=(step("read"),
        step("write",dependencies=("read",),condition=Condition(fact="read.output",equals=equals,output_pointer=pointer),path="report.txt"))),default_registry().keys())
    run=store.create_run(task.task_id,task.current_revision_id,"plan-v1",plan_id=plan.plan_id)
    with pytest.raises(PlanBlocked,match="condition_or_dependency_unresolved"):
        execute_plan(store,run.run_id,owner="test",lease_seconds=60,workspace=root,preauth_id=grant("tool.read_file_chunk.*","tool.write_file.*").id)
    assert not (root/"report.txt").exists() and len(store.run_actions(run.run_id))==1


@pytest.mark.parametrize("pointer",[(True,),(-1,),(1.5,),tuple("x" for _ in range(17))])
def test_condition_pointer_is_bounded_and_strict(pointer):
    with pytest.raises(ValueError):Condition(fact="read.output",equals="yes",output_pointer=pointer)


def test_old_condition_json_is_unchanged_and_success_fact_has_no_pointer():
    assert Condition(fact="read.succeeded",equals=True).model_dump(mode="json")=={"fact":"read.succeeded","equals":True}
    with pytest.raises(ValueError):Condition(fact="read.succeeded",equals=True,output_pointer=("content",))
