from m2_test_support import deny_real_network
import json,os,subprocess,sys
from pathlib import Path
import pytest
from langchain_core.messages import AIMessage
from starlette.testclient import TestClient
from apcore import preauth
from apcore.api import app
from apcore.tasks.continuation import get_continuation,stop_continuation
from apcore.tasks.continuation_models import CreateContinuationRequest
from apcore.tasks.planning_jobs import get_job,run_job
from apcore.tasks.planning_context import load_context
from apcore.tasks.planning_context_requests import PlanningContextRequest
from apcore.tasks.proposal_attempts import _attempts
from test_task_continuation import setup,advance,command
from test_continuation_resume import new_grant,finish


class ContextModel:
    apcore_offline=True
    def __init__(self,proposal,mode="normal"):self.proposal=proposal;self.mode=mode;self.seen=[]
    def bind(self,**kwargs):return self
    def invoke(self,messages,**kwargs):
        payload=json.loads(messages[-1].content);self.seen.append(payload)
        if self.mode=="unknown":raise RuntimeError("Synthetic unresolved provider response")
        context=payload.get("planning_context")
        if context is None:
            result={"kind":"needs_context","reason":"Need actual disclosed material before proposing a report",
                "reads":[{"kind":"text","path":"secret.txt" if self.mode=="outside" else "notes.txt","start_char":0,"max_chars":4000}]}
        elif self.mode=="repeat" or not context["materials"][-1]["eof"]:
            result={"kind":"needs_context","reason":"Need the new remaining text range",
                "reads":[{"kind":"text","path":"notes.txt","start_char":0 if self.mode=="repeat" else context["materials"][-1]["next_char"],"max_chars":8000}]}
        else:
            proposal=json.loads(json.dumps(self.proposal))
            proposal["steps"][0]["inputs"]["content"]["value"]="verified-content:"+"".join(part["content"] for part in context["materials"])
            result={"kind":"plan","plan":proposal}
        return AIMessage(content=json.dumps(result),response_metadata={"apcore_offline":True})


def dynamic_setup(setup,monkeypatch,*,text="Actual bounded source decision",mode="normal",max_plans=3):
    store,local,task,body,_,root,_,proposal=setup
    root.joinpath("notes.txt").write_text(text,encoding="utf-8")
    root.joinpath("secret.txt").write_text("Unapproved disclosure canary",encoding="utf-8")
    grant=new_grant()
    values=body.model_dump();values["policy"].update(context_strategy="on_demand",context_paths=["notes.txt"],
        read_paths=["notes.txt","secret.txt"],allowed_capabilities=["read_file_chunk@v1","write_file@v1"],
        planning_grant_ref=grant.id,execution_grant_ref=grant.id,max_plan_generations=max_plans)
    request=CreateContinuationRequest.model_validate(values)
    with TestClient(app) as http:
        response=http.post(f"/v3/tasks/{task.task_id}/continuations",json=request.model_dump(mode="json"))
        assert response.status_code==201,response.text
        item=local.get_task_continuation(response.json()["continuation_id"])
    item=local.enable_task_continuation(item.continuation_id,command(item,"enable"))
    model=ContextModel(proposal,mode);monkeypatch.setattr("apcore.models.build_chat_model",lambda _:model)
    return store,local,task,item,grant,root,model


def test_three_original_jobs_complete_two_real_context_rounds_and_delivery(setup,monkeypatch):
    text="x"*8500+"Actual final decision v3"
    store,local,task,item,grant,root,model=dynamic_setup(setup,monkeypatch,text=text)
    final=finish(store,item);assert final.disposition=="closed",final
    assert root.joinpath("report.txt").read_text(encoding="utf-8")=="verified-content:"+text
    assert len(model.seen)==3 and len(final.planning_job_ids)==3 and len(final.context_request_ids)==2
    assert len(final.context_run_ids)==2 and len(load_context(store,final).chunks)==2
    assert all(len(store.run_actions(identity))==1 for identity in final.context_run_ids)
    jobs=[get_job(store,identity) for identity in final.planning_job_ids]
    assert [job.status for job in jobs]==["needs_context","needs_context","proposed"]
    assert jobs[0].plan_id is None and jobs[1].plan_id is None and jobs[2].plan_id
    assert jobs[0].context_snapshot_id is None and jobs[1].context_snapshot_id!=jobs[2].context_snapshot_id
    with store._connection() as conn:
        first,second,last=[_attempts(conn,job)[0] for job in jobs]
    assert first.schema_version==second.schema_version==3 and first.context_request_id==jobs[0].context_request_id
    assert last.schema_version==2 and last.plan_id==jobs[-1].plan_id and last.context_request_id is None
    assert first.status==second.status==last.status=="admitted" and preauth.get(grant.id).calls_used==6
    assert model.seen[0].get("planning_context") is None and model.seen[0]["context_disclosure"]["text_paths"]==["notes.txt"]
    assert "Unapproved disclosure canary" not in json.dumps(model.seen)
    assert local.get_task_delivery(final.delivery_id).checks[0].verdict=="passed"
    assert local.get_delivery_acceptance(final.delivery_id) is None


def test_context_request_is_not_a_plan_or_a_delivery(setup,monkeypatch):
    store,local,task,item,grant,root,model=dynamic_setup(setup,monkeypatch)
    for n in range(2):item=advance(store,item,model,str(n))
    job=get_job(store,item.planning_job_id)
    assert job.status=="needs_context" and job.plan_id is None and job.context_request_id
    assert not item.run_id and not item.delivery_id and not item.context_run_ids
    assert local.list_task_plans(task.task_id)==() and preauth.get(grant.id).calls_used==1
    with store._connection() as conn:request=store._get(conn,job.context_request_id,PlanningContextRequest)
    assert request.proposal.reads[0].path=="notes.txt" and not request.read_run_ids


@pytest.mark.parametrize("mode,reason",[("outside","context_request_outside_disclosure"),("repeat","context_request_no_progress")])
def test_invalid_or_repeated_material_request_does_not_dispatch_another_read(setup,monkeypatch,mode,reason):
    store,local,task,item,grant,root,model=dynamic_setup(setup,monkeypatch,mode=mode)
    final=finish(store,item)
    assert final.disposition=="needs_decision" and final.reason_code==reason,final
    assert not root.joinpath("report.txt").exists()
    assert len(final.context_run_ids)==(0 if mode=="outside" else 1)
    assert len(model.seen)==(1 if mode=="outside" else 2)
    assert preauth.get(grant.id).calls_used==(1 if mode=="outside" else 3)


def test_planning_ceiling_remains_across_context_jobs(setup,monkeypatch):
    store,local,task,item,grant,root,model=dynamic_setup(setup,monkeypatch,max_plans=1)
    final=finish(store,item)
    assert final.disposition=="needs_decision" and final.reason_code=="planning_generation_limit",final
    assert len(final.planning_job_ids)==1 and len(final.context_run_ids)==1 and len(model.seen)==1
    assert preauth.get(grant.id).calls_used==2 and not root.joinpath("report.txt").exists()


def test_unknown_model_outcome_never_creates_context_or_repeats_call(setup,monkeypatch):
    store,local,task,item,grant,root,model=dynamic_setup(setup,monkeypatch,mode="unknown")
    final=finish(store,item)
    assert final.disposition=="needs_decision" and not final.context_request_ids and not final.context_run_ids
    for _ in range(2):run_job(store,final.planning_job_id,model_factory=lambda _:model)
    assert len(model.seen)==1 and not root.joinpath("report.txt").exists()


def test_stop_after_request_prevents_any_material_read(setup,monkeypatch):
    store,local,task,item,grant,root,model=dynamic_setup(setup,monkeypatch)
    for n in range(2):item=advance(store,item,model,str(n))
    stopped=stop_continuation(store,item.continuation_id,command(item,"stop"))
    assert stopped.disposition=="stopped" and not stopped.context_run_ids
    assert preauth.get(grant.id).calls_used==1 and len(model.seen)==1
    with store._connection() as conn:request=store._get(conn,item.context_request_ids[0],PlanningContextRequest)
    assert not request.read_run_ids


def test_new_process_seals_completed_context_without_model_or_second_read(setup,monkeypatch):
    store,local,task,item,grant,root,model=dynamic_setup(setup,monkeypatch)
    for n in range(4):item=advance(store,item,model,str(n))
    assert len(item.context_run_ids)==1 and item.context_snapshot_id is None
    code="""
import sys,socket,json
from apcore.tasks.worker import run_supervision_cycle
from apcore.tasks.store import TaskStore
from apcore.sdk.client import LocalClient
def denied(*args,**kwargs):raise AssertionError('No network in resumed context publication')
socket.socket=denied
report=run_supervision_cycle(TaskStore(),owner='new-dynamic-context-process',limit=1)
assert not report.errors,report
item=LocalClient().get_task_continuation(sys.argv[1])
print(json.dumps({'snapshot':item.context_snapshot_id,'reads':item.context_run_ids}))
"""
    completed=subprocess.run([sys.executable,"-c",code,item.continuation_id],capture_output=True,text=True,timeout=90,env=dict(os.environ))
    assert completed.returncode==0,completed.stderr
    observed=json.loads(completed.stdout)
    assert observed["snapshot"] and observed["reads"]==list(item.context_run_ids)
    assert len(model.seen)==1 and preauth.get(grant.id).calls_used==2


def test_request_job_journal_and_parent_publication_roll_back_together(setup,monkeypatch):
    from apcore.tasks import continuation
    store,local,task,item,grant,root,model=dynamic_setup(setup,monkeypatch)
    item=advance(store,item,model,"job")
    original=continuation._update
    def crash(store,conn,parent,**changes):
        if "context_request_ids" in changes:raise OSError("Synthetic publication crash")
        return original(store,conn,parent,**changes)
    monkeypatch.setattr(continuation,"_update",crash)
    observed=run_job(store,item.planning_job_id,model_factory=lambda _:model)
    assert observed.status=="running" and observed.context_request_id is None and len(model.seen)==1
    with store._connection() as conn:
        assert conn.execute("SELECT count(*) FROM records WHERE kind='PlanningContextRequest'").fetchone()[0]==0
        assert _attempts(conn,observed)[0].status=="received"
    assert not get_continuation(store,item.continuation_id).context_request_ids
    monkeypatch.setattr(continuation,"_update",original)
    admitted=run_job(store,item.planning_job_id,model_factory=lambda _:model)
    assert admitted.status=="needs_context" and len(model.seen)==1
