from datetime import datetime, timedelta, timezone
import json

import pytest
from langchain_core.messages import AIMessage

from apcore import preauth
from apcore.fake import ScriptedChatModel
from apcore.tasks.models import RevisionSpec
from apcore.tasks.planner import propose_plan
from apcore.tasks.planning import CostRange, PlanProposal, SolutionOption
from apcore.tasks.store import Conflict, TaskStore


def options():
    return [dict(id="simple", approach="直接文件工具", verification_method="实际文件检查", fallback="保留草稿，报告阻塞")]


def proposal():
    return dict(rationale="已提供内容，无需多Agent", options=options(), selected_option_id="simple", steps=[
        dict(id="write", objective="创建报告", capability="write_file", acceptance_ids=["criterion-1"],
             inputs={"path": {"kind":"literal", "value":"report.txt"},
                     "content": {"kind":"literal", "value":"报告内容"}}, selection={"chosen_because":"这一步要产出的东西正好是这个能力能直接给出的"})])


def run(tmp_path, monkeypatch, raw, *, authorize=True):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    store = TaskStore()
    task = store.create_task("报告", RevisionSpec(request_text="原始委托", objective="交付报告", criteria=("报告有内容",)))
    model = ScriptedChatModel(script=[AIMessage(content=raw)])
    grant = preauth.register(scope=["model.m27" if authorize else "model.other"],
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(), source="离线模型测试", max_calls=1)
    result = propose_plan(store, task.task_id, task.current_revision_id, model=model, model_key="m27", preauth_id=grant.id)
    return store, task, result


def test_model_plan_is_persisted_as_proposal_and_does_not_execute(tmp_path, monkeypatch):
    store, task, result = run(tmp_path, monkeypatch, json.dumps(proposal()))
    assert result.status == "proposed"
    assert result.plan.options[0].estimated_cost_cny is None
    assert store.get_plan(result.plan.plan_id) == result.plan
    assert store.list_runs(task.task_id).items == ()
    assert not (tmp_path / "report.txt").exists()


@pytest.mark.parametrize("kind", ["text", "missing_input", "unavailable", "selection", "cycle"])
def test_invalid_model_plans_do_not_become_defaults(tmp_path, monkeypatch, kind):
    data = proposal()
    if kind == "missing_input":
        data["steps"][0]["inputs"] = {}
    elif kind == "unavailable":
        data["steps"][0]["capability"] = "invented"
    elif kind == "selection":
        data["selected_option_id"] = "invented"
    elif kind == "cycle":
        data["steps"][0]["depends_on"] = ["write"]
    store, task, result = run(tmp_path, monkeypatch, "完成" if kind == "text" else json.dumps(data))
    assert result.status == "unknown" and result.plan is None
    assert store.list_plans(task.task_id) == ()


def test_missing_model_authorization_leaves_no_plan(tmp_path, monkeypatch):
    store, task, result = run(tmp_path, monkeypatch, json.dumps(proposal()), authorize=False)
    assert result.status == "unknown"
    assert not store.list_plans(task.task_id)


def test_old_revision_is_rejected_before_model_invocation(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    store = TaskStore()
    spec = RevisionSpec(request_text="委托", objective="目标", criteria=("检查",))
    task = store.create_task("任务", spec)
    store.revise(task.task_id, task.current_revision_id, spec)

    class MustNotInvoke:
        def invoke(self, payload):
            pytest.fail("stale goal invoked model")

    with pytest.raises(Conflict):
        propose_plan(store, task.task_id, task.current_revision_id, model=MustNotInvoke(), model_key="m27", preauth_id="missing")


@pytest.mark.parametrize("lower,upper", [(2, 1), (-1, 2), (0, "Infinity")])
def test_unknown_cost_cannot_be_faked_by_invalid_range(lower, upper):
    with pytest.raises(ValueError):
        CostRange(lower=lower, upper=upper)


def test_empty_and_duplicate_solution_selection_rejected():
    data = proposal()
    option = SolutionOption.model_validate(options()[0])
    for changes in ({"options": (), "selected_option_id": "simple"},
                    {"options": (option, option), "selected_option_id": "simple"}):
        with pytest.raises(ValueError):
            PlanProposal.model_validate({**data, **changes})


@pytest.mark.parametrize("kind", ["valid", "missing", "invented", "wrong_version"])
def test_generation_schema_carries_real_capability_binding_fields(kind):
    from jsonschema import Draft202012Validator
    from apcore.capabilities import default_registry
    from apcore.tasks.planner import _planning_payload
    raw = proposal()
    step = raw["steps"][0]
    step["capability_version"] = "v1"
    step["literal_inputs"] = {name: binding["value"] for name, binding in step.pop("inputs").items()}
    step["output_inputs"] = {}
    if kind == "missing": del step["literal_inputs"]["content"]
    elif kind == "invented": step["output_inputs"] = {"source_content":{"kind":"step_output","step_id":"read"}}
    elif kind == "wrong_version": step["capability_version"] = "invented"
    revision = RevisionSpec(request_text="report", objective="report", criteria=("content",))
    prompt = _planning_payload(revision, default_registry())[0].content
    schema = json.loads(prompt[prompt.index('{'):])
    assert Draft202012Validator(schema).is_valid(raw) == (kind == "valid")


@pytest.mark.parametrize("invalid", [False, True])
def test_model_literal_values_are_wrapped_without_changing_domain_or_accepting_conflicts(tmp_path, monkeypatch, invalid):
    data = proposal()
    step = data["steps"][0]
    del step["inputs"]
    step["literal_inputs"] = {"path":"report.txt", "content":"facts", "purpose":"save report"}
    step["output_inputs"] = {}
    if invalid:
        step["output_inputs"]["content"] = {"kind":"step_output", "step_id":"read"}
    store, task, result = run(tmp_path, monkeypatch, json.dumps(data))
    assert result.status == ("unknown" if invalid else "proposed")
    if not invalid:
        assert result.plan.steps[0].inputs["purpose"].model_dump() == {"kind":"literal", "value":"save report"}
        assert result.plan.steps[0].inputs["content"].value == "facts"
        assert not store.list_runs(task.task_id).items


@pytest.mark.parametrize("mode", ["dual", "invalid_reference", "old_mixed"])
def test_projected_model_never_repairs_ambiguous_or_old_mixed_binding(mode,tmp_path,monkeypatch):
    raw=proposal();step=raw["steps"][0]
    if mode=="dual":step["literal_inputs"]={"purpose":"save"}
    elif mode=="old_mixed":step["inputs"]["purpose"]="save"
    else:
        del step["inputs"];step["literal_inputs"]={"path":"report.txt","content":"facts"}
        step["output_inputs"]={"purpose":{"kind":"literal","value":"save"}}
    store,task,result=run(tmp_path,monkeypatch,json.dumps(raw))
    assert result.status=="unknown" and not store.list_plans(task.task_id)


@pytest.mark.parametrize("mode,expected", [("json","invalid_planning_json"),("schema","invalid_planning_schema"),("binding","invalid_planning_input_binding")])
def test_known_model_contract_failures_keep_safe_actionable_classification(tmp_path,monkeypatch,mode,expected):
    raw=proposal()
    if mode=="schema":raw["steps"][0]["inputs"]["purpose"]="synthetic-private-value"
    if mode=="binding":raw["steps"][0]["literal_inputs"]={"purpose":"synthetic-private-value"}
    store,task,result=run(tmp_path,monkeypatch,"{" if mode=="json" else json.dumps(raw))
    assert result.detail==expected and result.status=="unknown"
    assert not store.list_plans(task.task_id) and "synthetic-private-value" not in result.detail


def test_model_schema_does_not_advertise_unused_canonical_literal_wrapper():
    from apcore.capabilities import default_registry
    from apcore.tasks.planner import _planning_model_schema
    schema=_planning_model_schema(default_registry())
    assert "LiteralInput" not in schema["$defs"]
    assert "inputs" not in schema["$defs"]["StepSpec"]["properties"]
    assert "literal_inputs" in schema["$defs"]["StepSpec"]["properties"]
