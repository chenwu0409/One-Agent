import pytest

from apcore.tasks.models import RevisionSpec
from apcore.tasks.store import TaskStore
from apcore.tasks.planning import Condition, PlanProposal, StepSpec, validate_plan, ready_steps
from apcore.tasks.planning import LiteralInput, StepOutputInput, resolve_inputs


def revision(tmp_path):
    store = TaskStore(tmp_path / "plan.sqlite")
    task = store.create_task("任务", RevisionSpec(request_text="要求", objective="目标", criteria=("检查交付",)))
    return store.get_revision(task.current_revision_id)


def step(identity, dependencies=(), condition=None):
    return StepSpec(id=identity, objective="步骤", capability="reader", depends_on=dependencies,
                    condition=condition, acceptance_ids=("criterion-1",))


def test_dependencies_and_unknown_condition_control_readiness(tmp_path):
    plan = validate_plan(PlanProposal(rationale="串行并行组合", steps=(step("a"), step("b"),
        step("c", ("a", "b"), Condition(fact="approved", equals=True)))), revision(tmp_path), {"reader@v1"})
    assert ready_steps(plan, {}, {}).ready == ("a", "b")
    assert ready_steps(plan, {"a":"succeeded", "b":"succeeded"}, {}).blocked == ("c",)
    assert ready_steps(plan, {"a":"succeeded", "b":"succeeded"}, {"approved":False}).skipped == ("c",)
    assert ready_steps(plan, {"a":"succeeded", "b":"succeeded"}, {"approved":True}).ready == ("c",)
    assert ready_steps(plan, {"a":"succeeded", "b":"succeeded"}, {"approved":1}).blocked == ("c",)


@pytest.mark.parametrize("steps", [
    (step("a"), step("a")),
    (step("a", ("missing",)),),
    (step("a", ("b",)), step("b", ("a",))),
])
def test_invalid_graph_is_rejected_before_dispatch(tmp_path, steps):
    with pytest.raises(ValueError):
        validate_plan(PlanProposal(rationale="方案", steps=steps), revision(tmp_path), {"reader@v1"})


def test_capability_and_acceptance_coverage_are_required(tmp_path):
    original = revision(tmp_path)
    with pytest.raises(ValueError):
        validate_plan(PlanProposal(rationale="方案", steps=(step("a"),)), original, set())
    with pytest.raises(ValueError):
        validate_plan(PlanProposal(rationale="方案", steps=(step("a").model_copy(update={"acceptance_ids":("unrelated",)}),)), original, {"reader@v1"})


def test_plan_persistence_and_revision_conflict(tmp_path):
    from apcore.tasks.store import Conflict
    store = TaskStore(tmp_path / "persist.sqlite")
    task = store.create_task("任务", RevisionSpec(request_text="要求", objective="目标", criteria=("检查",)))
    proposal = PlanProposal(rationale="先读", steps=(step("a"),))
    plan = store.create_plan(task.task_id, task.current_revision_id, proposal, {"reader@v1"}, client_request_id="one")
    assert store.create_plan(task.task_id, task.current_revision_id, proposal, {"reader@v1"}, client_request_id="one") == plan
    assert TaskStore(store.path).get_plan(plan.plan_id) == plan
    assert store.list_plans(task.task_id) == (plan,)
    store.revise(task.task_id, task.current_revision_id, RevisionSpec(request_text="新要求", objective="新目标", criteria=("检查",)))
    with pytest.raises(Conflict):
        store.create_plan(task.task_id, task.current_revision_id, proposal, {"reader@v1"})


def test_inputs_consume_ancestor_output_and_validate_real_tool_schema(tmp_path):
    from apcore.capabilities import default_registry
    registry = default_registry()
    first = StepSpec(id="read", objective="读取", capability="read_file", acceptance_ids=("criterion-1",),
                     inputs={"path": LiteralInput(value="source.txt")})
    second = StepSpec(id="write", objective="写入", capability="write_file", depends_on=("read",),
                      acceptance_ids=("criterion-1",), inputs={"path": LiteralInput(value="result.txt"),
                      "content": StepOutputInput(step_id="read", pointer=("rows", 0, "text"))})
    validate_plan(PlanProposal(rationale="使用真实输出", steps=(first, second)), revision(tmp_path), registry.keys())
    assert resolve_inputs(first, {}, registry) == {"path": "source.txt", "max_chars": 8000}
    assert resolve_inputs(second, {"read": {"rows": [{"text": "内容"}]}}, registry) == {
        "path": "result.txt", "content": "内容", "purpose": ""}
    for outputs in ({}, {"read": {"rows": []}}, {"read": {"rows": [{"text": {}}]}}):
        with pytest.raises(ValueError):
            resolve_inputs(second, outputs, registry)
    with pytest.raises(ValueError, match="ancestor"):
        validate_plan(PlanProposal(rationale="不可偷读无依赖步骤", steps=(first, second.model_copy(
            update={"depends_on": ()}))), revision(tmp_path), registry.keys())


def test_missing_and_extra_inputs_do_not_become_executable():
    from apcore.capabilities import default_registry
    for inputs in ({}, {"path": LiteralInput(value="a"), "invented": LiteralInput(value=True)}):
        candidate = StepSpec(id="read", objective="读取", capability="read_file",
                             acceptance_ids=("criterion-1",), inputs=inputs)
        with pytest.raises(ValueError):
            resolve_inputs(candidate, {}, default_registry())


@pytest.mark.parametrize("pointer", [(True,), (-1,), (1.5,)])
def test_invalid_output_pointer(pointer):
    with pytest.raises(ValueError):
        StepOutputInput(step_id="a", pointer=pointer)


def test_nonfinite_literal_is_rejected():
    with pytest.raises(ValueError):
        LiteralInput(value={"nested": float("inf")})


def test_run_binding_cannot_use_another_tasks_plan_or_legacy_executor(tmp_path):
    from apcore.tasks.store import Conflict, NotFound
    store = TaskStore(tmp_path / "binding.sqlite")
    spec = RevisionSpec(request_text="要求", objective="目标", criteria=("检查",))
    first = store.create_task("一", spec)
    second = store.create_task("二", spec)
    plan = store.create_plan(first.task_id, first.current_revision_id,
        PlanProposal(rationale="方案", steps=(step("a"),)), {"reader@v1"})
    with pytest.raises(Conflict):
        store.create_run(second.task_id, second.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    with pytest.raises(Conflict):
        store.create_run(first.task_id, first.current_revision_id, "legacy-v1", plan_id=plan.plan_id)
    with pytest.raises(Conflict):
        store.create_run(first.task_id, first.current_revision_id, "plan-v1")
    with pytest.raises(NotFound):
        store.create_run(first.task_id, first.current_revision_id, "plan-v1", plan_id="missing")
    run = store.create_run(first.task_id, first.current_revision_id, "plan-v1", plan_id=plan.plan_id,
                           client_request_id="same")
    assert store.create_run(first.task_id, first.current_revision_id, "plan-v1", plan_id=plan.plan_id,
                             client_request_id="same") == run
    assert TaskStore(store.path).get_run(run.run_id).plan_id == plan.plan_id
    store.stop_run(run.run_id)
    current = store.revise(first.task_id, first.current_revision_id, spec)
    with pytest.raises(Conflict):
        store.create_run(first.task_id, current.revision_id, "plan-v1", plan_id=plan.plan_id)


def test_old_plan_request_key_survives_optional_schema_fields(tmp_path):
    import json
    store = TaskStore(tmp_path / "compat.sqlite")
    task = store.create_task("任务", RevisionSpec(request_text="要求", objective="目标", criteria=("检查",)))
    proposal = PlanProposal(rationale="旧结构计划", steps=(step("a"),))
    plan = store.create_plan(task.task_id, task.current_revision_id, proposal, {"reader@v1"}, client_request_id="old")
    legacy = proposal.model_dump(mode="json", exclude={"options", "selected_option_id", "repair"})
    assert "repair" not in legacy  # Historical schema predates this optional field.
    legacy.pop("capability_selection", None)  # Product-filled; never part of the caller's intent.
    for item in legacy["steps"]:
        item.pop("inputs")
        item.pop("selection", None)  # Historical schema predates the selection reason.
    with store._connection(write=True) as conn:
        conn.execute("UPDATE requests SET request_json=? WHERE operation=? AND request_key=?",
                     (json.dumps([task.current_revision_id, legacy], sort_keys=True), "create_plan:"+task.task_id, "old"))
    assert store.create_plan(task.task_id, task.current_revision_id, proposal, {"reader@v1"}, client_request_id="old") == plan

