import json
from langchain_core.messages import AIMessage
from apcore import preauth
from apcore.criteria import ArtifactRequirement,CsvSum,SemanticReview
from apcore.fake import ScriptedChatModel
from apcore.tasks.api_models import CreateRepairCycleRequest
from apcore.tasks.repair import create_cycle,get_cycle
from apcore.tasks.worker import run_supervision_cycle
from apcore.tasks import planning_jobs
from apcore.verification import review_jobs
from apcore.verification.automation import create_automation,get_automation
from apcore.verification.automation_models import CreateReviewAutomationRequest
from apcore.verification.automatic import get_automatic_verification
from apcore.verification.delivery import get_delivery
from test_automatic_verification import factory
from test_repair_planning import repaired_plan
from test_semantic_review_jobs import grant
from test_semantic_review_input import material


def judgment(quote,verdict):
    return AIMessage(content=json.dumps({"items":[{"rubric_id":"rubric-1","verdict":verdict,
        "reason":"Compare actual CSV to the fixed requirement", "citations":[{"document_id":"artifact","quote":quote}]}]}))


def test_explicit_worker_completes_failed_material_repair_reassessment_without_per_run_configuration(factory,monkeypatch):
    checks=(ArtifactRequirement(path="sales.csv",criterion=CsvSum(id="criterion-1",column="amount",expected="30.50")),
        ArtifactRequirement(path="sales.csv",criterion=SemanticReview(id="criterion-2",rubric=("Assess CSV amounts",))))
    store,_,task,run,root,tools=factory(content="amount\n10.00\n22.50\n",checks=checks)
    approval=grant()
    config=create_automation(store,task.task_id,CreateReviewAutomationRequest(client_request_id="one-config",
        expected_revision_id=task.current_revision_id,criterion_ids=("criterion-2",),model_key="m27",
        preauth_id=approval.id,max_model_calls=2),actor="owner")
    reviews=ScriptedChatModel(script=[judgment("22.50","failed"),judgment("20.50","passed")])
    monkeypatch.setattr(review_jobs,"build_chat_model",lambda _:reviews)
    first=run_supervision_cycle(store,owner="worker")
    assert not first.errors and first.review_automations==1 and reviews.cursor==1
    failure=get_automatic_verification(store,run.run_id)
    assert failure.verdict=="failed"
    cycle=create_cycle(store,run.run_id,CreateRepairCycleRequest(client_request_id="repair",model_key="m27",
        planning_preauth_id=approval.id,dry=True))
    planners=[]
    def plan_model(store,job):
        model=ScriptedChatModel(script=[AIMessage(content=repaired_plan(get_delivery(store,job.repair_delivery_id)).model_dump_json())])
        planners.append(model)
        return model
    monkeypatch.setattr(planning_jobs,"_offline_model",plan_model)
    for _ in range(8):
        report=run_supervision_cycle(store,owner="worker")
        assert not report.errors
        if get_cycle(store,cycle.cycle_id).status=="verified":
            break
    done=get_cycle(store,cycle.cycle_id)
    assert done.status=="verified" and len(done.attempts)==1
    assert done.current_run_id!=run.run_id
    assert root.joinpath("sales.csv").read_text(encoding="utf-8")=="amount\n10.00\n20.50\n"
    final=get_automatic_verification(store,done.current_run_id)
    assert final.verdict=="passed" and get_delivery(store,failure.delivery_id).checks[1].verdict=="failed"
    assert reviews.cursor==2 and len(planners)==1 and planners[0].cursor==1
    assert preauth.get(approval.id).calls_used==3 and preauth.get(tools.id).calls_used==2
    config=get_automation(store,config.automation_id)
    assert len(config.owned_job_ids)==2 and config.max_model_calls==2
    with store._connection() as conn:
        assert conn.execute("SELECT count(*) FROM delivery_acceptances").fetchone()[0]==0
    for _ in range(2):
        assert not run_supervision_cycle(store,owner="restarted-worker").errors
    assert reviews.cursor==2 and preauth.get(tools.id).calls_used==2


def test_idle_older_configs_cannot_starve_later_tasks_and_cursor_survives_reopen(material,monkeypatch):
    from apcore.tasks.store import TaskStore
    from apcore.tasks.models import RunStatus
    from test_semantic_review_jobs import response
    store,original,_,_,_,spec=material
    configs=[]
    approval=grant()
    for n in range(4):
        task=store.create_task("queued-review-"+str(n),spec,project_id=original.project_id)
        run=store.create_run(task.task_id,task.current_revision_id,"test")
        store.finish_run(store.claim_run(run.run_id,"test",60),RunStatus.ENDED)
        configs.append(create_automation(store,task.task_id,CreateReviewAutomationRequest(client_request_id="config",
            expected_revision_id=task.current_revision_id,criterion_ids=("criterion-1",),model_key="m27",
            preauth_id=approval.id,max_model_calls=1),actor="owner"))
    model=ScriptedChatModel(script=[response()])
    monkeypatch.setattr(review_jobs,"build_chat_model",lambda _:model)
    for n in range(4):
        observed=run_supervision_cycle(TaskStore(),owner="new-process-identity-"+str(n),limit=1)
        assert not observed.errors and observed.review_automations==1
    assert model.cursor==4
    assert all(get_automation(store,c.automation_id).reason_code=="verification_passed" for c in configs)
    before=[get_automation(store,c.automation_id) for c in configs]
    for n in range(4):
        assert not run_supervision_cycle(TaskStore(),owner="next-scan",limit=1).errors
    assert model.cursor==4 and [get_automation(store,c.automation_id) for c in configs]==before
