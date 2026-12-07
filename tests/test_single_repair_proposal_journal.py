"""Single-call repair proposals retain diagnostics without gaining a retry."""
import hashlib
import pytest
from langchain_core.messages import AIMessage
from apcore.fake import ScriptedChatModel
from apcore.tasks.planning_jobs import create_job,run_job,reconcile_job
from apcore.tasks.proposal_attempts import _attempts
from test_repair_planning import factory,failed_case,repaired_plan

@pytest.mark.parametrize("valid",[False,True])
def test_single_repair_keeps_actual_response_and_one_dispatch(factory,valid):
 store,client,task,run,root,tools,grant,failed,request=failed_case(factory)
 raw=repaired_plan(failed).model_dump_json() if valid else "invalid private response"
 model=ScriptedChatModel(script=[AIMessage(content=raw,usage_metadata={"input_tokens":5,"output_tokens":5,"total_tokens":10})])
 ticket,_=create_job(store,task.task_id,request)
 job=run_job(store,ticket.job_id,model_factory=lambda _:model)
 with store._connection() as conn:history=_attempts(conn,job)
 assert len(history)==1
 assert history[0].response_text==raw and history[0].response_digest==hashlib.sha256(raw.encode()).hexdigest()
 assert history[0].status==("admitted" if valid else "invalid")
 assert job.status==("proposed" if valid else "unknown")
 if not valid:
  assert history[0].diagnostic.code=="invalid_planning_json"
  assert raw not in job.model_dump_json()
 assert model.cursor==1
 assert reconcile_job(store,job.job_id)==job
 assert run_job(store,job.job_id,model_factory=lambda _:pytest.fail("single repair must not redispatch"))==job
 assert model.cursor==1
 assert "proposal_recovery" not in job.model_dump(mode="json")


def test_single_received_response_resumes_without_model(factory,monkeypatch):
 from apcore.tasks.proposal_attempts import PlanningAdapter
 store,client,task,run,root,tools,grant,failed,request=failed_case(factory)
 model=ScriptedChatModel(script=[AIMessage(content=repaired_plan(failed).model_dump_json(),usage_metadata={"input_tokens":5,"output_tokens":5,"total_tokens":10})])
 ticket,_=create_job(store,task.task_id,request)
 class Crash(BaseException):pass
 with monkeypatch.context() as patch:
  patch.setattr(PlanningAdapter,"admit",lambda *args:(_ for _ in ()).throw(Crash()))
  with pytest.raises(Crash):run_job(store,ticket.job_id,model_factory=lambda _:model)
 with store._connection() as conn:
  from apcore.tasks.planning_jobs import get_job
  assert _attempts(conn,get_job(store,ticket.job_id))[0].status=="received"
 restored=reconcile_job(type(store)(),ticket.job_id)
 assert restored.status=="proposed" and model.cursor==1


def test_reconcile_never_dispatches_a_ready_single_attempt(factory):
 from apcore import preauth
 from apcore.tasks.proposal_attempts import PlanningAdapter,_owner
 from apcore.tasks import proposal_runtime as runtime
 store,client,task,run,root,tools,grant,failed,request=failed_case(factory)
 ticket,job=create_job(store,task.task_id,request)
 context=PlanningAdapter().context(store,_owner(job))
 claimed=job.model_copy(update={"dispatch_claimed":True})
 with store._connection(write=True) as conn:
  conn.execute("UPDATE planning_jobs SET data=? WHERE job_id=?",(claimed.model_dump_json(),job.job_id))
  runtime._put(store,conn,runtime._ready(store,_owner(claimed),1,context))
 result=reconcile_job(store,job.job_id)
 assert result.status=="running" and preauth.get(grant.id).calls_used==0
