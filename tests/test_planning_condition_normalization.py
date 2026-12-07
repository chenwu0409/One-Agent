"""Condition facts must stay resolvable: exact fact keys, one pointer spelling."""
from datetime import datetime, timezone

import pytest

from apcore.tasks.planner import PLANNING_FORMAT_RULES, ModelBindingError, _plan_from_model
from apcore.tasks.planning import Condition, normalize_condition_facts, resolve_condition_target
from apcore.tasks.proposal_runtime import ProposalContext, _ready


def test_fact_key_shape_is_recognised():
    assert resolve_condition_target("read.output") == ("read", "output")
    assert resolve_condition_target("read.succeeded") == ("read", "succeeded")
    assert resolve_condition_target("读取 discount.py 成功") is None
    assert resolve_condition_target("read.output.eof") is None


def test_pointer_written_inside_the_fact_is_normalized():
    condition = Condition(fact="read.output.eof", equals=True)
    assert condition.fact == "read.output"
    assert condition.output_pointer == ("eof",)


def test_pointer_and_fact_path_together_stay_unchanged_and_are_rejected():
    with pytest.raises(ValueError):
        Condition(fact="read.output.eof", equals=True, output_pointer=("status",))


def test_pointer_requires_an_output_fact():
    with pytest.raises(ValueError):
        Condition(fact="read.succeeded", equals=True, output_pointer=("status",))
    with pytest.raises(ValueError):
        Condition(fact="读取成功", equals=True, output_pointer=("status",))


def test_prose_fact_is_repaired_when_the_dependency_is_unambiguous():
    steps = [{"id": "read", "depends_on": []},
             {"id": "write", "depends_on": ["read"],
              "condition": {"fact": "读取 discount.py 成功", "equals": True}}]
    normalize_condition_facts(steps)
    assert steps[1]["condition"]["fact"] == "read.succeeded"
    assert steps[1]["condition"]["output_pointer"] == []


def test_prose_fact_naming_the_dependency_is_repaired_to_an_output_fact():
    steps = [{"id": "read-a", "depends_on": []}, {"id": "read-b", "depends_on": []},
             {"id": "write", "depends_on": ["read-a", "read-b"],
              "condition": {"fact": "read-b 读取到 eof", "equals": True,
                            "output_pointer": ["eof"]}}]
    normalize_condition_facts(steps)
    assert steps[2]["condition"]["fact"] == "read-b.output"
    assert steps[2]["condition"]["output_pointer"] == ["eof"]


def test_ambiguous_prose_fact_is_left_for_the_schema_to_reject():
    steps = [{"id": "read-a", "depends_on": []}, {"id": "read-b", "depends_on": []},
             {"id": "write", "depends_on": ["read-a", "read-b"],
              "condition": {"fact": "读取成功", "equals": True}}]
    normalize_condition_facts(steps)
    assert steps[2]["condition"]["fact"] == "读取成功"


def test_model_proposal_with_prose_fact_is_refused_before_admission():
    raw = ('{"rationale":"先读后写","steps":['
           '{"id":"read-a","objective":"读","capability":"read_file","depends_on":[],'
           '"condition":null,"acceptance_ids":["criterion-1"],'
           '"literal_inputs":{"path":"a.txt"},"output_inputs":{}},'
           '{"id":"read-b","objective":"读","capability":"read_file","depends_on":[],'
           '"condition":null,"acceptance_ids":["criterion-1"],'
           '"literal_inputs":{"path":"b.txt"},"output_inputs":{}},'
           '{"id":"write","objective":"写","capability":"write_file","depends_on":["read-a","read-b"],'
           '"condition":{"fact":"读取成功","equals":true},"acceptance_ids":["criterion-1"],'
           '"literal_inputs":{"path":"c.txt"},"output_inputs":{}}]}')
    with pytest.raises(ModelBindingError):
        _plan_from_model(raw)


def test_model_proposal_with_repairable_prose_fact_is_admitted():
    raw = ('{"rationale":"先读后写","steps":['
           '{"id":"read","objective":"读","capability":"read_file","depends_on":[],'
           '"condition":null,"acceptance_ids":["criterion-1"],'
           '"literal_inputs":{"path":"a.txt"},"output_inputs":{}},'
           '{"id":"write","objective":"写","capability":"write_file","depends_on":["read"],'
           '"condition":{"fact":"读取成功","equals":true},"acceptance_ids":["criterion-1"],'
           '"literal_inputs":{"path":"b.txt"},"output_inputs":{}}]}')
    proposal = _plan_from_model(raw)
    assert proposal.steps[1].condition.fact == "read.succeeded"


def test_correction_message_carries_the_format_rules():
    from langchain_core.messages import SystemMessage

    class _Store:
        def _now(self):
            return datetime.now(timezone.utc)

    class _Job:
        kind = "planning"
        owner_id = "job-1"
        task_id = "task-1"
        revision_id = "rev-1"
        input_version = "rev-1"
        model_key = "minimax:MiniMax-M2.7-highspeed"
        preauth_id = "PA-01"

    class _Diagnostic:
        def model_dump(self, mode="json"):
            return {"category": "schema", "code": "invalid_planning_schema"}

    class _Previous:
        response_text = "{}"
        diagnostic = _Diagnostic()

    context = ProposalContext([SystemMessage(content="规则")], "v1", "digest")
    attempt = _ready(_Store(), _Job(), 2, context, _Previous())
    correction = attempt.input_messages[-1]["data"]["content"]
    assert "format_rules" in correction
    assert "'<祖先步骤id>.succeeded'" in correction
    assert "不要输出 non_goals、assumptions 等顶层字段" in PLANNING_FORMAT_RULES
