"""Feedback is actionable schema evidence without leaking arbitrary input values."""
import json

from langchain_core.messages import AIMessage

from apcore.tasks.api_models import CreateIntakeAttemptRequest
from apcore.tasks.models import SourceRef
from apcore.tasks.intake_sessions import create_attempt,run_attempt
from apcore.tasks.planning_jobs import create_job,run_job
from test_intake_sessions import setup as intake_setup
from test_planning_jobs import setup as planning_setup,proposal


def message(text):
    return AIMessage(content=text,usage_metadata={"input_tokens":5,"output_tokens":5,"total_tokens":10})


def test_missing_check_wrappers_are_located_in_the_actual_paired_model_view(intake_setup):
    store,session,grant,_=intake_setup
    correct={"objective":"报告","constraints":["仅提供资料"],"gaps":[],"criteria":[{"statement":"报告符合来源",
        "check":{"path":"report.txt","criterion":{"kind":"semantic_review","rubric":["符合来源"],"source_ids":["progress"]}}}]}
    wrong=json.loads(json.dumps(correct));wrong["criteria"][0]["check"]=wrong["criteria"][0]["check"]["criterion"]
    wrong["criteria"][0]["check"]["PRIVATE_FIELD_KEY"]="PRIVATE_FIELD_VALUE"
    first=json.dumps(wrong,ensure_ascii=False);seen=[]
    class Model:
        def invoke(self,payload):
            seen.append(payload)
            if len(seen)==1:return message(first)
            feedback=json.loads(payload[-1].content)["correction"]["diagnostic"]
            locations={tuple(issue["location"]):issue["code"] for issue in feedback["issues"]}
            assert locations[("criteria",0,"check","path")]=="missing"
            assert locations[("criteria",0,"check","criterion")]=="missing"
            assert "PRIVATE_FIELD" not in json.dumps(feedback)
            assert json.loads(payload[-1].content)["correction"]["previous_response"]==first
            return message(json.dumps(correct,ensure_ascii=False))
    body=CreateIntakeAttemptRequest(client_request_id="diagnosed",expected_version=session.version,preauth_id=grant.id,
        model_key="m27",proposal_recovery="one_correction",sources=(SourceRef(source_id="progress",location="progress.txt",excerpt="已完成一阶段"),))
    ticket=create_attempt(store,session.session_id,body,actor="owner")
    result=run_attempt(store,ticket.attempt_id,model_factory=lambda _:Model())
    assert result.status=="recorded" and result.draft_id and len(seen)==2
    assert store.get_draft(result.draft_id).result.proposal.required_checks[0].path=="report.txt"


def test_binding_conflict_points_to_both_sources_without_choosing_one(planning_setup):
    client,task,body,grant=planning_setup
    from apcore.tasks.store import TaskStore
    store=TaskStore();body=body.model_copy(update={"proposal_recovery":"one_correction"})
    correct=json.loads(proposal());step=correct["steps"][0]
    step["capability_version"]="v1"
    step["literal_inputs"]={k:v["value"] for k,v in step.pop("inputs").items()};step["output_inputs"]={}
    wrong=json.loads(json.dumps(correct));wrong["steps"][0]["output_inputs"]["content"]={"kind":"step_output","step_id":"read"}
    seen=[]
    class Model:
        def invoke(self,payload):
            seen.append(payload)
            if len(seen)==1:return message(json.dumps(wrong))
            feedback=json.loads(payload[-1].content)["correction"]["diagnostic"]
            paths={tuple(issue["location"]) for issue in feedback["issues"]}
            assert ("steps",0,"literal_inputs","content") in paths
            assert ("steps",0,"output_inputs","content") in paths
            return message(json.dumps(correct))
    ticket,_=create_job(store,task.task_id,body)
    result=run_job(store,ticket.job_id,model_factory=lambda _:Model())
    assert result.status=="proposed" and len(seen)==2


def test_many_actual_schema_errors_have_a_bounded_value_free_feedback():
    from apcore.tasks.proposal_diagnostics import intake_diagnostic
    raw=json.dumps({"objective":"PRIVATE objective","constraints":[],"gaps":[],
        "criteria":[{"statement":"PRIVATE text","check":{}} for _ in range(6)]})
    diagnostic=intake_diagnostic(raw,"invalid interpretation proposal")
    assert len(diagnostic.issues)==8
    assert all(issue.code=="missing" and len(issue.location)<=16 for issue in diagnostic.issues)
    assert "PRIVATE" not in diagnostic.model_dump_json()
    assert all(issue.location[:1]==("criteria",) for issue in diagnostic.issues)


def test_json_syntax_feedback_has_coordinates_without_parser_input_text():
    from apcore.tasks.proposal_diagnostics import intake_diagnostic
    diagnostic=intake_diagnostic('PRIVATE malformed input',"invalid interpretation proposal")
    assert diagnostic.issues[0].code=="invalid_json"
    assert diagnostic.issues[0].line==1 and diagnostic.issues[0].column==1
    assert "PRIVATE" not in diagnostic.model_dump_json()


def test_projected_reference_error_keeps_its_step_and_input_location():
    from apcore.capabilities import default_registry
    from apcore.tasks.proposal_diagnostics import planning_diagnostic
    data=json.loads(proposal());step=data["steps"][0]
    step["literal_inputs"]={"path":"report.txt"};step.pop("inputs")
    step["output_inputs"]={"content":{"kind":"step_output","step_id":"read","pointer":[-1]}}
    diagnostic=planning_diagnostic(json.dumps(data),"invalid_planning_schema",default_registry())
    assert diagnostic.issues[0].location==("steps",0,"output_inputs","content","pointer")
    assert diagnostic.issues[0].code=="constraint"
