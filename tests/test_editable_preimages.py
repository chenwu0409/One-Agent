"""Real editable project files and original gateway; synthetic Planner only."""
from m2_test_support import deny_real_network
import json,hashlib,os,subprocess,sys
import pytest
from langchain_core.messages import AIMessage
from apcore import preauth
from apcore.tasks.continuation import get_continuation,stop_continuation
from apcore.tasks.continuation_models import CreateContinuationRequest
from apcore.tasks.planning_context import load_context
from apcore.tasks.planning_jobs import get_job
from apcore.tasks.models import RunStatus
from apcore.tasks.proposal_attempts import _attempts
from test_task_continuation import setup,advance,command
from test_continuation_resume import new_grant,finish


class EditableModel:
    apcore_offline=True
    def __init__(self,proposal,dynamic=False,premature=False):self.proposal=proposal;self.dynamic=dynamic;self.premature=premature;self.seen=[]
    def bind(self,**kwargs):return self
    def invoke(self,messages,**kwargs):
        payload=json.loads(messages[-1].content);self.seen.append(payload)
        context=payload.get('planning_context')
        chunks=context['materials'] if context else []
        if self.dynamic and (not chunks or (not chunks[-1]['eof'] and not self.premature)):
            result={'kind':'needs_context','reason':'Need the complete actual editable preimage',
                'reads':[dict(kind='text',path='report.txt',start_char=chunks[-1]['next_char'] if chunks else 0,max_chars=8000)]}
        else:
            proposal=json.loads(json.dumps(self.proposal))
            proposal['steps'][0]['inputs']['content']['value']='verified-content\n'+''.join(c['content'] for c in chunks)+'\nAppended factual result'
            result={'kind':'plan','plan':proposal} if self.dynamic else proposal
        return AIMessage(content=json.dumps(result),response_metadata={'apcore_offline':True})


def edit_setup(setup,monkeypatch,*,text='Original protected footnotes',dynamic=False,premature=False):
    store,local,task,body,old,root,_,proposal=setup
    root.joinpath('report.txt').write_text(text,encoding='utf-8')
    grant=new_grant()
    values=body.model_dump();values['policy'].update(read_paths=['report.txt'],editable_context_paths=['report.txt'],
        allowed_capabilities=['read_file_chunk@v1','write_file@v1'],planning_grant_ref=grant.id,execution_grant_ref=grant.id,
        context_strategy='on_demand' if dynamic else 'fixed')
    item=local.create_task_continuation(task.task_id,CreateContinuationRequest.model_validate(values))
    item=local.enable_task_continuation(item.continuation_id,command(item,'enable'))
    model=EditableModel(proposal,dynamic,premature);monkeypatch.setattr('apcore.models.build_chat_model',lambda _:model)
    return store,local,task,item,grant,root,model


def test_actual_edit_uses_full_preimage_and_keeps_it_as_historical_fact_after_delivery(setup,monkeypatch):
    state=edit_setup(setup,monkeypatch)
    store,local,task,item,grant,root,model=state
    final=finish(store,item)
    assert final.disposition=='closed',final
    assert root.joinpath('report.txt').read_text(encoding='utf-8')=='verified-content\nOriginal protected footnotes\nAppended factual result'
    snapshot=load_context(store,final)
    assert snapshot.editable_paths==('report.txt',) and snapshot.chunks[0].content=='Original protected footnotes'
    assert model.seen[0]['planning_context']['editable_preimage_paths']==['report.txt']
    assert len(model.seen)==1 and preauth.get(grant.id).calls_used==3
    assert local.get_delivery_acceptance(final.delivery_id) is None


def test_dynamic_complete_ranges_allow_edit_without_changing_public_write_schema(setup,monkeypatch):
    from apcore.tools import write_file
    state=edit_setup(setup,monkeypatch,text='x'*12000+'Original final footer',dynamic=True)
    store,local,task,item,grant,root,model=state
    final=finish(store,item)
    assert final.disposition=='closed',final
    assert len(model.seen)==3 and len(final.context_run_ids)==2
    assert len(load_context(store,final).chunks)==2 and 'Original final footer' in root.joinpath('report.txt').read_text(encoding='utf-8')
    assert set(write_file.args_schema.model_fields)=={'path','content','purpose'}
    assert preauth.get(grant.id).calls_used==6


def test_incomplete_fixed_preimage_refuses_plan_without_overwriting_unknown_tail(setup,monkeypatch):
    text='x'*12000+'Unknown protected tail'
    state=edit_setup(setup,monkeypatch,text=text)
    store,local,task,item,grant,root,model=state
    final=finish(store,item)
    assert final.disposition=='needs_decision' and final.reason_code=='editable_context_incomplete',final
    assert not final.run_id and root.joinpath('report.txt').read_text(encoding='utf-8')==text
    assert len(model.seen)==1 and preauth.get(grant.id).calls_used==2


def test_external_edit_at_actual_native_write_conflicts_without_overwrite_or_retry(setup,monkeypatch):
    from apcore.execution import conditional_writes
    state=edit_setup(setup,monkeypatch)
    store,local,task,item,grant,root,model=state
    original=conditional_writes.write_if_guarded;calls=[]
    def external_change(target,content):
        calls.append(str(target));target.write_bytes(b'External editor owns this newer version')
        return original(target,content)
    monkeypatch.setattr(conditional_writes,'write_if_guarded',external_change)
    final=finish(store,item)
    assert final.disposition=='needs_decision',final
    assert root.joinpath('report.txt').read_bytes()==b'External editor owns this newer version'
    run=store.get_run(final.run_id)
    assert run.status==RunStatus.WAITING_DECISION and run.problem.code=='write_version_changed'
    assert store.run_actions(run.run_id)[0].state=='failed' and len(calls)==1 and len(model.seen)==1
    from apcore.tasks.worker import run_supervision_cycle
    for _ in range(2):run_supervision_cycle(store,owner='no-blind-edit-retry',limit=1)
    assert len(calls)==1 and len(model.seen)==1 and final.delivery_id is None


def test_external_edit_after_native_write_is_unknown_not_a_claimed_own_version(setup,monkeypatch):
    from apcore.execution import conditional_writes
    state=edit_setup(setup,monkeypatch)
    store,local,task,item,grant,root,model=state
    original=conditional_writes.write_if_guarded
    def after_write(target,content):
        result=original(target,content)
        target.write_bytes(b'External change after actual write before receipt')
        return result
    monkeypatch.setattr(conditional_writes,'write_if_guarded',after_write)
    final=finish(store,item)
    assert final.disposition=='needs_decision' and final.delivery_id is None,final
    assert store.run_actions(final.run_id)[0].state=='unknown'
    assert root.joinpath('report.txt').read_bytes()==b'External change after actual write before receipt'
    assert len(model.seen)==1


def test_new_process_executes_same_preimage_bound_run_without_new_model_or_read(setup,monkeypatch):
    state=edit_setup(setup,monkeypatch)
    store,local,task,item,grant,root,model=state
    for n in range(6):item=advance(store,item,model,str(n))
    assert item.run_id and store.get_run(item.run_id).status==RunStatus.QUEUED
    assert len(model.seen)==1 and preauth.get(grant.id).calls_used==2
    code="""
import socket,sys
from apcore.tasks.worker import run_supervision_cycle
from apcore.tasks.store import TaskStore
from apcore.tasks.continuation import get_continuation
def denied(*args,**kwargs):raise AssertionError('No network/provider in protected Run resume')
socket.socket=denied
for _ in range(4):
    cycle=run_supervision_cycle(TaskStore(),owner='new-preimage-process',limit=1);assert not cycle.errors,cycle
item=get_continuation(TaskStore(),sys.argv[1]);assert item.disposition=='closed',item
"""
    completed=subprocess.run([sys.executable,'-c',code,item.continuation_id],capture_output=True,text=True,timeout=90,env=dict(os.environ))
    assert completed.returncode==0,completed.stderr
    final=get_continuation(store,item.continuation_id)
    assert final.run_id==item.run_id and len(model.seen)==1 and preauth.get(grant.id).calls_used==3
    assert load_context(store,final).chunks[0].content=='Original protected footnotes'


def test_failed_edited_code_repairs_through_original_cycle_and_new_current_version(setup,monkeypatch):
    from test_continuation_code_checks import code_state,drive
    from apcore.tasks.repair import get_cycle
    state=code_state(setup,monkeypatch,editable=True)
    store,local,task,item,planning,checks,root,model,calls=state
    final=drive(state)
    assert final.disposition=='closed',final
    cycle=get_cycle(store,final.repair_cycle_id)
    assert cycle.status=='verified' and len(cycle.attempts)==1 and len(calls)==2 and len(model.plans)==2
    snapshot=load_context(store,final)
    assert "return '1.00'" in snapshot.chunks[0].content
    assert "ROUND_HALF_UP" in root.joinpath('discount.py').read_text(encoding='utf-8')
    assert model.plans[1]['planning_context']['editable_preimage_paths']==['discount.py']
    assert "return '0.00'" in json.dumps(model.plans[1]['repair_evidence']['prior_plan'])
    assert local.get_task_delivery(cycle.attempts[0].source_delivery_id).checks[0].verdict=='failed'
    assert preauth.get(planning.id).calls_used==5 and preauth.get(checks.id).calls_used==2
