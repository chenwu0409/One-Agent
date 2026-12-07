from m2_test_support import deny_real_network
from datetime import datetime,timedelta,timezone
import json

import pytest
from langchain_core.messages import AIMessage

from apcore import preauth
from apcore.criteria import ArtifactRequirement,SemanticReview
from apcore.tasks.api_models import CreateTaskRequest
from apcore.tasks.continuation import create_continuation,enable_continuation,get_continuation,stop_continuation
from apcore.tasks.continuation_models import CreateContinuationRequest
from apcore.tasks.models import RevisionSpec,SourceRef
from apcore.tasks.repair import get_cycle,advance_cycle
from apcore.tasks.store import TaskStore
from apcore.tasks.worker import run_supervision_cycle
from apcore.verification.delivery import get_delivery
from test_task_continuation import setup,command,advance


class LoopModel:
    apcore_offline=True
    def __init__(self,proposal,*,semantic=False,always_fail=False,outside=False):
        self.proposal=proposal;self.semantic=semantic;self.always_fail=always_fail;self.outside=outside
        self.cursor=0;self.plans=[];self.reviews=[];self.repairs=0
    def bind(self,**kwargs):return self
    def invoke(self,messages,**kwargs):
        data=json.loads(messages[-1].content);self.cursor+=1
        if "artifact_text" in data:
            self.reviews.append(data)
            passed="30.50" in data["artifact_text"]
            body={"items":[{"rubric_id":"rubric-1","verdict":"passed" if passed else "failed",
                "reason":"Actual report compared with supplied source", "citations":[
                    {"document_id":"artifact","quote":data["artifact_text"]},
                    {"document_id":"source:ledger","quote":"30.50"}]}]}
        else:
            self.plans.append(data);body=json.loads(json.dumps(self.proposal))
            evidence=data.get("repair_evidence")
            if evidence:
                self.repairs+=1
                body["repair"]={"source_delivery_id":evidence["source_delivery_id"],
                    "failed_criterion_ids":sorted({x["criterion_id"] for x in evidence["failures"]}),
                    "cause_hypothesis":"The generated report conflicts with the unchanged requirement",
                    "strategy_change":"Change actual report content, preserve the acceptance method"}
                content=("Total is 30.50." if self.semantic else "verified-content")
                if self.always_fail:content=(f"Total is {31+self.repairs}.50." if self.semantic else f"wrong-{self.repairs}")
                body["steps"][0]["inputs"]["content"]["value"]=content
                if self.outside:
                    extra=json.loads(json.dumps(body["steps"][0]));extra.update(id="outside",depends_on=["write"])
                    extra["inputs"]["path"]["value"]="outside.txt";body["steps"].append(extra)
            else:body["steps"][0]["inputs"]["content"]["value"]="Total is 31.50." if self.semantic else "wrong-0"
        return AIMessage(content=json.dumps(body),response_metadata={"apcore_offline":True})


def loop_setup(setup,monkeypatch,*,semantic=False,always_fail=False,outside=False,plan_cap=3,context=False):
    store,local,task,request,grant,root,_,proposal=setup
    values=request.model_dump()
    review=None
    if semantic:
        task=local.create_task(CreateTaskRequest(client_request_id="semantic-repair",title="semantic loop",project_id=task.project_id,
            spec=RevisionSpec(request_text="Summarize ledger",objective="Correct summary",criteria=("Match given source",),
                source_refs=(SourceRef(source_id="ledger",location="given excerpt",excerpt="Total: 30.50"),),required_checks=(
                    ArtifactRequirement(path="report.txt",criterion=SemanticReview(id="criterion-1",rubric=("Match ledger",),source_ids=("ledger",))),))))
        values["expected_revision_id"]=task.current_revision_id
        review=preauth.register(scope=["model.m27"],max_calls=10,source="Synthetic repair review",
            expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
        values["policy"].update(source_ids=["ledger"],review={"model_key":"m27","preauth_id":review.id,"max_model_calls":6})
    if context:
        root.joinpath("notes.txt").write_text("Reference: deliver verified-content.",encoding="utf-8")
        grant=preauth.register(scope=["model.m27","tool.read_file_chunk.*","tool.write_file.*"],max_calls=20,source="Synthetic context repair",
            expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
        values["policy"].update(planning_grant_ref=grant.id,execution_grant_ref=grant.id,allowed_capabilities=["read_file_chunk@v1","write_file@v1"],
            read_paths=["notes.txt"],context_paths=["notes.txt"])
    values["policy"]["max_plan_generations"]=plan_cap
    item=create_continuation(store,task.task_id,CreateContinuationRequest.model_validate(values),actor="local")
    item=enable_continuation(store,item.continuation_id,command(item,"enable"))
    model=LoopModel(proposal,semantic=semantic,always_fail=always_fail,outside=outside)
    monkeypatch.setattr("apcore.models.build_chat_model",lambda _:model)
    monkeypatch.setattr("apcore.verification.review_jobs.build_chat_model",lambda _:model)
    return store,local,task,item,grant,review,root,model


def drive(state,limit=30):
    store,local,task,item,grant,review,root,model=state
    for _ in range(limit):
        result=run_supervision_cycle(TaskStore(),owner="loop-worker",limit=1)
        assert not result.errors,result
        item=get_continuation(store,item.continuation_id)
        if item.disposition!="active":break
    return item


def test_rule_failure_repairs_actual_file_in_original_cycle(setup,monkeypatch):
    state=loop_setup(setup,monkeypatch);store,local,task,item,grant,review,root,model=state
    item=drive(state)
    assert item.disposition=="closed",item
    cycle=get_cycle(store,item.repair_cycle_id)
    assert cycle.status=="verified" and len(cycle.attempts)==1
    assert cycle.continuation_id==item.continuation_id and cycle.current_run_id!=item.run_id
    old=get_delivery(store,cycle.attempts[0].source_delivery_id)
    assert old.checks[0].verdict=="failed" and get_delivery(store,item.delivery_id).checks[0].verdict=="passed"
    assert root.joinpath("report.txt").read_text(encoding="utf-8")=="verified-content"
    assert len(model.plans)==2 and not model.reviews and preauth.get(grant.id).calls_used==4
    assert local.get_delivery_acceptance(item.delivery_id) is None


def test_semantic_failure_repair_and_new_independent_review_without_manual_job_steps(setup,monkeypatch):
    state=loop_setup(setup,monkeypatch,semantic=True);store,local,task,item,grant,review,root,model=state
    item=drive(state)
    assert item.disposition=="closed",item
    cycle=get_cycle(store,item.repair_cycle_id)
    assert cycle.status=="verified" and len(cycle.attempts)==1
    assert len(model.plans)==2 and len(model.reviews)==2
    assert model.reviews[0]["artifact_text"]=="Total is 31.50." and model.reviews[1]["artifact_text"]=="Total is 30.50."
    assert get_delivery(store,cycle.attempts[0].source_delivery_id).checks[0].verdict=="failed"
    assert get_delivery(store,item.delivery_id).checks[0].verdict=="passed"
    assert preauth.get(grant.id).calls_used==4 and preauth.get(review.id).calls_used==2


def test_repair_round_limit_keeps_all_actual_failures(setup,monkeypatch):
    state=loop_setup(setup,monkeypatch,always_fail=True);store,local,task,item,grant,review,root,model=state
    item=drive(state)
    assert item.disposition=="needs_decision" and item.reason_code=="repair_attempt_limit",item
    cycle=get_cycle(store,item.repair_cycle_id)
    assert len(cycle.attempts)==2 and all(a.status=="failed" for a in cycle.attempts)
    assert len(model.plans)==3 and preauth.get(grant.id).calls_used==6
    assert all(get_delivery(store,a.source_delivery_id).checks[0].verdict=="failed" for a in cycle.attempts)
    assert root.joinpath("report.txt").read_text(encoding="utf-8")=="wrong-2"


def test_stop_cancels_owned_repair_and_its_original_job_entry(setup,monkeypatch):
    from apcore.tasks.planning_jobs import run_job
    state=loop_setup(setup,monkeypatch);store,local,task,item,grant,review,root,model=state
    for n in range(10):
        item=advance(store,item,model,str(n))
        if item.repair_cycle_id and get_cycle(store,item.repair_cycle_id).status=="planning":break
    cycle=get_cycle(store,item.repair_cycle_id);assert cycle.status=="planning"
    item=stop_continuation(store,item.continuation_id,command(item,"stop"))
    assert advance_cycle(store,cycle.cycle_id,owner="old-worker",model_factory=lambda _:model).status=="canceled"
    assert run_job(store,cycle.attempts[0].planning_job_id,model_factory=lambda _:model).status=="canceled"
    assert len(model.plans)==1 and root.joinpath("report.txt").read_text(encoding="utf-8")=="wrong-0"


def test_repair_plan_is_checked_against_parent_paths_before_any_write(setup,monkeypatch):
    state=loop_setup(setup,monkeypatch,outside=True);store,local,task,item,grant,review,root,model=state
    item=drive(state)
    assert item.disposition=="needs_decision" and item.reason_code=="plan_file_scope_changed",item
    assert not root.joinpath("outside.txt").exists()
    assert root.joinpath("report.txt").read_text(encoding="utf-8")=="wrong-0"
    assert len(model.plans)==2 and preauth.get(grant.id).calls_used==3


def test_repair_uses_the_same_proven_reference_without_re_reading(setup,monkeypatch):
    state=loop_setup(setup,monkeypatch,context=True);store,local,task,item,grant,review,root,model=state
    item=drive(state)
    assert item.disposition=="closed",item
    assert len(model.plans)==2
    assert model.plans[0]["planning_context"]==model.plans[1]["planning_context"]
    assert preauth.get(grant.id).calls_used==5
    assert len(store.run_actions(item.context_run_ids[0]))==1


def test_task_planning_limit_covers_derived_repair_jobs(setup,monkeypatch):
    state=loop_setup(setup,monkeypatch,plan_cap=1);store,local,task,item,grant,review,root,model=state
    item=drive(state)
    assert item.disposition=="needs_decision"
    assert len(model.plans)==1 and preauth.get(grant.id).calls_used==2
    cycle=get_cycle(store,item.repair_cycle_id)
    assert cycle.status=="needs_decision" and len(cycle.attempts)==1
