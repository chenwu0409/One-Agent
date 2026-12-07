"""One actual backend user journey; test inputs/observes, product owns every child stage."""
from m2_test_support import deny_real_network
import json
import pytest
from langchain_core.messages import AIMessage
from starlette.testclient import TestClient
from apcore import preauth
from apcore.api import app
from apcore.sdk.client import ApcoreClient
from apcore.tasks.api_models import CreateIntakeSessionRequest,CreateIntakeAttemptRequest,ConfirmDraftRequest
from apcore.tasks.continuation_models import CreateContinuationRequest
from apcore.tasks.intake_sessions import get_session,get_attempt
from apcore.tasks.worker import run_supervision_cycle
from apcore.tasks.continuation import get_continuation
from apcore.tasks.repair import get_cycle
from test_task_continuation import setup,command
from test_continuation_resume import new_grant


class JourneyModel:
    apcore_offline=True
    def __init__(self,proposal,repair):self.proposal=proposal;self.repair=repair;self.seen=[]
    def bind(self,**kwargs):return self
    def invoke(self,messages,**kwargs):
        data=json.loads(messages[-1].content);self.seen.append(data)
        if 'request_text' in data:
            material=[json.loads(s['excerpt']) for s in data['sources'] if s['source_id'].startswith('lookup:')]
            text=material[0]['content'] if material else None
            result={'objective':'Write a report from the supplied retention rule','constraints':['Only supplied materials'],
                'criteria':[{'statement':'Report states the actual retention interval','check':{'path':'report.txt','criterion':{
                    'kind':'text_contains','text':text.split('for ')[1].rstrip('.')}} if text else None}],
                'gaps':[] if text else [{'question':'Read the declared rule before fixing the contract','strategy':'lookup','impact':'low','reversible':True}]}
        else:
            context=data['planning_context'];source=context['materials'][0]['content']
            result=json.loads(json.dumps(self.proposal))
            result['steps'][0]['inputs']['content']['value']='Report: '+source
            evidence=data.get('repair_evidence')
            if self.repair and not evidence:result['steps'][0]['inputs']['content']['value']='Report omitted required source interval'
            if evidence:result['repair']={'source_delivery_id':evidence['source_delivery_id'],
                'failed_criterion_ids':sorted({f['criterion_id'] for f in evidence['failures']}),
                'cause_hypothesis':'Original report omitted the actual rule interval',
                'strategy_change':'Write the interval obtained from the actual bounded source snapshot'}
        return AIMessage(content=json.dumps(result),response_metadata={'apcore_offline':True})


@pytest.mark.parametrize('needs_repair',[False,True])
def test_intake_confirmation_once_enable_to_autonomous_delivery_with_original_budget(setup,monkeypatch,needs_repair):
    store,local,old,_,_,root,_,proposal=setup
    root.joinpath('notes.txt').write_text('Rule: retain records for 90 days.',encoding='utf-8')
    models=new_grant(['model.m27']);reads=new_grant(['tool.read_file_chunk.*']);execution=new_grant(['tool.read_file_chunk.*','tool.write_file.*'])
    model=JourneyModel(proposal,needs_repair);monkeypatch.setattr('apcore.models.build_chat_model',lambda _:model)
    with TestClient(app) as http:
        client=ApcoreClient(base_url='http://testserver',client=http)
        session=client.create_intake_session(CreateIntakeSessionRequest(client_request_id='journey',request_text='Make a report based on the given local retention rule',
            project_id=old.project_id,lookup_policy={'paths':['notes.txt'],'preauth_id':reads.id}))
        ticket=client.create_intake_attempt(session.session_id,CreateIntakeAttemptRequest(client_request_id='interpret',expected_version=session.version,
            model_key='m27',preauth_id=models.id,proposal_recovery='one_correction'))
        client.execute_intake_attempt(ticket.attempt_id)
        for _ in range(12):
            cycle=run_supervision_cycle(store,owner='same-product-worker',limit=1);assert not cycle.errors,cycle
            if client.get_intake_lookup(session.session_id).status!='active':break
        assert client.get_intake_lookup(session.session_id).status=='closed'
        owner=get_session(store,session.session_id);draft_id=get_attempt(store,owner.current_attempt_id).draft_id
        task=client.confirm_intake_draft(draft_id,ConfirmDraftRequest(client_request_id='human-confirmed',title='Retention report',project_id=session.project_id))
        assert task.task_id==session.reserved_task_id
        revision=client.get_task_revision(task.task_id,task.current_revision_id)
        body=CreateContinuationRequest(client_request_id='delegate-once',expected_revision_id=task.current_revision_id,policy=dict(
            planning_model_key='m27',planning_grant_ref=models.id,execution_grant_ref=execution.id,
            allowed_capabilities=['read_file_chunk@v1','write_file@v1'],source_ids=[s.source_id for s in revision.source_refs],
            read_paths=['notes.txt'],write_paths=['report.txt'],context_paths=['notes.txt'],dry=False))
        item=client.create_task_continuation(task.task_id,body)
        calls_before=len(model.seen)
        assert client.get_task_continuation(item.continuation_id)==item and len(model.seen)==calls_before
        item=client.enable_task_continuation(item.continuation_id,command(item,'human-enable'))
        for _ in range(32):
            cycle=run_supervision_cycle(store,owner='reopened-product-worker',limit=1);assert not cycle.errors,cycle
            item=client.get_task_continuation(item.continuation_id)
            if item.disposition!='active':break
        assert item.disposition=='closed',item
        assert root.joinpath('report.txt').read_text(encoding='utf-8')=='Report: Rule: retain records for 90 days.'
        delivery=client.get_task_delivery(item.delivery_id)
        assert all(c.verdict=='passed' for c in delivery.checks) and client.get_delivery_acceptance(delivery.delivery_id) is None
        assert len(model.seen)==(4 if needs_repair else 3)
        assert preauth.get(models.id).calls_used==(4 if needs_repair else 3) and preauth.get(reads.id).calls_used==1
        assert preauth.get(execution.id).calls_used==(3 if needs_repair else 2)
        if needs_repair:
            repair=get_cycle(store,item.repair_cycle_id)
            assert len(repair.attempts)==1 and client.get_task_delivery(repair.attempts[0].source_delivery_id).checks[0].verdict=='failed'
