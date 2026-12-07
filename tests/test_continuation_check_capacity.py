from m2_test_support import deny_real_network
import json
import pytest
from apcore.tasks.check_capacity import assert_check_capacity
from apcore.tasks.store import Conflict
from test_task_continuation import setup,command
from test_continuation_code_checks import code_state,drive


def queued(setup,monkeypatch):
    state=code_state(setup,monkeypatch)
    item=drive(state,stop_when=lambda value:bool(value.code_check_job_ids))
    assert len(item.code_check_job_ids)==1
    return state,item


def test_missing_owned_check_record_cannot_be_counted_as_zero(setup,monkeypatch):
    state,item=queued(setup,monkeypatch);store=state[0]
    with store._connection(write=True) as conn:
        conn.execute("DELETE FROM records WHERE id=?",(item.code_check_job_ids[0],))
    with store._connection() as conn:
        with pytest.raises(Conflict,match="check_ownership_unavailable"):
            assert_check_capacity(store,conn,item.task_id)
    assert not state[-1]
    observed=state[1].advance_task_continuation(item.continuation_id,command(item,"observe-missing"))
    assert observed.disposition=="needs_decision" and observed.reason_code=="owned_work_unavailable"
    assert observed.code_check_job_ids==item.code_check_job_ids and not state[-1]


def test_invalid_dispatch_flag_cannot_be_interpreted_as_no_usage(setup,monkeypatch):
    state,item=queued(setup,monkeypatch);store=state[0]
    with store._connection(write=True) as conn:
        row=conn.execute("SELECT data FROM records WHERE id=?",(item.code_check_job_ids[0],)).fetchone()
        data=json.loads(row[0]);data["dispatch_claimed"]=None
        conn.execute("UPDATE records SET data=? WHERE id=?",(json.dumps(data),item.code_check_job_ids[0]))
    with store._connection() as conn:
        with pytest.raises(Conflict,match="check_ownership_invalid"):
            assert_check_capacity(store,conn,item.task_id)
    assert not state[-1]
