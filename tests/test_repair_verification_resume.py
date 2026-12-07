from datetime import datetime,timedelta,timezone
import json

import pytest
from langchain_core.messages import AIMessage

from apcore import preauth
from apcore.criteria import ArtifactRequirement,CsvSum,SemanticReview
from apcore.fake import ScriptedChatModel
from apcore.tasks.api_models import CreateRepairCycleRequest,ResumeRepairCycleRequest
from apcore.tasks.models import RevisionSpec
from apcore.tasks.repair import create_cycle,advance_cycle,resume_cycle,stop_cycle,get_cycle
from apcore.tasks.store import Conflict,TaskStore
from apcore.verification.automatic import verify_predefined_delivery,get_automatic_verification
from apcore.verification.delivery import get_delivery
from apcore.verification.review_jobs import create_review_job,run_review_job
from apcore.verification.semantic_models import CreateReviewJobRequest
from test_automatic_verification import factory
from test_repair_planning import repaired_plan


def paused(factory):
    checks = (ArtifactRequirement(path="sales.csv",criterion=CsvSum(id="criterion-1",column="amount",expected="30.50")),
        ArtifactRequirement(path="sales.csv",criterion=SemanticReview(id="criterion-2",rubric=("Assess this provided CSV",))))
    store,client,task,run,root,tools = factory(content="amount\n10.00\n22.50\n",checks=checks)
    initial = verify_predefined_delivery(store,run.run_id)
    assert initial.verdict == "failed"
    models = preauth.register(scope=["model.m27"],max_calls=10,source="synthetic repair and review",
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
    ticket = create_cycle(store,run.run_id,CreateRepairCycleRequest(client_request_id="cycle",
        model_key="m27",planning_preauth_id=models.id,dry=True))
    proposal = repaired_plan(get_delivery(store,initial.delivery_id))
    model = lambda _:ScriptedChatModel(script=[AIMessage(content=proposal.model_dump_json())])
    advance_cycle(store,ticket.cycle_id,owner="test",model_factory=model)
    advance_cycle(store,ticket.cycle_id,owner="test",model_factory=model)
    waiting = advance_cycle(store,ticket.cycle_id,owner="test",model_factory=model)
    assert waiting.status == "needs_decision" and waiting.reason_code == "verification_unavailable"
    assert waiting.blocked_phase == "executing" and len(waiting.attempts) == 1
    return store,client,task,root,tools,models,waiting


def publish_review(case, verdict="passed"):
    store,_,task,_,_,models,cycle = case
    request = CreateReviewJobRequest(client_request_id="review",expected_revision_id=task.current_revision_id,
        criterion_id="criterion-2",model_key="m27",preauth_id=models.id)
    ticket = create_review_job(store,cycle.current_run_id,request)
    proposal = {"items":[{"rubric_id":"rubric-1","verdict":verdict,
        "reason":"Synthetic independent reading of the actual repaired CSV",
        "citations":[{"document_id":"artifact","quote":"20.50"}]}]}
    model = ScriptedChatModel(script=[AIMessage(content=json.dumps(proposal))])
    job = run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    assert job.verdict == verdict
    return verify_predefined_delivery(store,cycle.current_run_id)


def request(cycle,key="resume"):
    return ResumeRepairCycleRequest(client_request_id=key,expected_version=cycle.version)


def test_late_independent_proof_rejoins_same_run_and_round_without_rerunning_work(factory):
    case = paused(factory)
    store,_,_,_,tools,models,cycle = case
    unknown = get_automatic_verification(store,cycle.current_run_id)
    before = store.get_run(cycle.current_run_id)
    with pytest.raises(Conflict):
        resume_cycle(store,cycle.cycle_id,request(cycle))
    proof = publish_review(case)
    assert proof.verdict == "passed" and store.get_run(cycle.current_run_id) == before
    resumed = resume_cycle(store,cycle.cycle_id,request(cycle))
    assert resumed.status == "executing" and resumed.attempts == cycle.attempts
    assert resumed.policy == cycle.policy and resumed.execution_config == cycle.execution_config
    verified = advance_cycle(store,cycle.cycle_id,owner="test",model_factory=lambda _:pytest.fail("must not invoke"))
    assert verified.status == "verified" and len(verified.attempts) == 1
    assert verified.attempts[0].result_delivery_id == proof.delivery_id
    assert preauth.get(tools.id).calls_used == 2 and preauth.get(models.id).calls_used == 2
    assert get_delivery(store,unknown.delivery_id).checks[1].verdict == "unknown"


@pytest.mark.parametrize("change",["file","requirements","receipt"])
def test_changed_material_requirements_or_execution_receipt_rejects_proof(factory,change):
    case = paused(factory)
    store,_,task,root,_,_,cycle = case
    publish_review(case)
    if change == "file":
        (root / "sales.csv").write_text("amount\n999\n",encoding="utf-8")
    elif change == "requirements":
        store.revise(task.task_id,task.current_revision_id,RevisionSpec(request_text="changed",objective="changed",criteria=("new goal",)))
    else:
        action = store.run_actions(cycle.current_run_id)[0]
        from pathlib import Path
        Path(action.receipt_ref).write_text("broken synthetic receipt",encoding="utf-8")
    with pytest.raises(Conflict):
        resume_cycle(store,cycle.cycle_id,request(cycle))
    assert get_cycle(store,cycle.cycle_id).status == "needs_decision"


def test_new_failed_review_continues_only_within_original_round_limit(factory):
    case = paused(factory)
    store,_,_,_,_,models,cycle = case
    result = publish_review(case,"failed")
    assert result.verdict == "failed"
    resume_cycle(store,cycle.cycle_id,request(cycle))
    active = advance_cycle(store,cycle.cycle_id,owner="test",model_factory=lambda _:pytest.fail("not planning yet"))
    assert active.status == "active" and active.reason_code == "verification_failed"
    assert active.attempts[-1].status == "failed" and len(active.attempts) == 1
    assert active.policy.max_rounds == cycle.policy.max_rounds == 2
    assert preauth.get(models.id).calls_used == 2


def test_resume_response_replay_does_not_revive_stopped_cycle(factory):
    case = paused(factory)
    store,_,_,_,_,_,cycle = case
    publish_review(case)
    body = request(cycle)
    resumed = resume_cycle(store,cycle.cycle_id,body)
    stop_cycle(store,cycle.cycle_id)
    assert resume_cycle(store,cycle.cycle_id,body) == resumed
    assert get_cycle(store,cycle.cycle_id).status == "canceled"
