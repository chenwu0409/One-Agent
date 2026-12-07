"""Durable one-dispatch independent code checks; unknown never starts another process."""
import hashlib
import json
from uuid import uuid4
from .. import budget,cancel,preauth
from ..execution import isolated_checks as transport
from ..settings import get_settings
from ..tasks.models import Task,Run,RunStatus
from ..tasks.store import Conflict,NotFound
from .code_input import load_code_input
from .code_models import (CodeCheckTicket,CodeCheckJob,StoredCodeCheckJob,CodeCheckOutput,
    CodeCheckSummary,digest_json)


def _context(store):
    if store.path!=get_settings().task_db_path.resolve():
        raise ValueError("isolated check store is outside current tenant context")


def _get(conn,job_id):
    row=conn.execute("SELECT data FROM records WHERE id=? AND kind='CodeCheckJob'",(job_id,)).fetchone()
    if row is None:raise NotFound(job_id)
    return StoredCodeCheckJob.model_validate_json(row[0])


def _stored(store,job_id):
    _context(store)
    with store._connection() as conn:return _get(conn,job_id)


def get_code_job(store,job_id):
    return _stored(store,job_id).public()


def list_code_jobs(store,run_id):
    _context(store);run=store.get_run(run_id)
    with store._connection() as conn:
        rows=conn.execute("SELECT data FROM records WHERE kind='CodeCheckJob' AND task_id=? AND json_extract(data,'$.run_id')=? ORDER BY rowid DESC LIMIT 50",(run.task_id,run_id)).fetchall()
    return tuple(StoredCodeCheckJob.model_validate_json(row[0]).public() for row in rows)


def _put(store,conn,job):
    conn.execute("INSERT INTO records VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
        (job.job_id,"CodeCheckJob",job.task_id,job.model_dump_json()))
    conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
        (job.task_id,job.job_id,"code_check."+job.status,job.updated_at.isoformat()))


def _update(store,job,**changes):
    return StoredCodeCheckJob.model_validate({**job.model_dump(),**changes,"version":job.version+1,"updated_at":store._now()})


def authorization_scope(job):
    if job.authorization is not None:return job.authorization.action()
    return '.'.join(('check','isolated',job.task_id,job.revision_id,job.input_manifest_digest))


def _grant(job):
    grant=preauth.get(job.preauth_id)
    if (grant is None or not grant.active or not any(preauth.scope_matches(scope,authorization_scope(job)) for scope in grant.scope) or
            (job.authorization is not None and job.authorization.scope.grant_scope() not in grant.scope)):
        raise Conflict("isolated check requires effective explicit authorization")


def _current(store,job,*,observation=False):
    inputs=load_code_input(store,job.run_id,job.criterion_id)
    if inputs.manifest_digest()!=job.input_manifest_digest:
        raise Conflict("isolated check material changed")
    with store._connection() as conn:
        _transaction_current(store,conn,job,observation=observation)


def _transaction_current(store,conn,job,*,allow_unattached=False,observation=False):
    from .check_dispatch import owned_binding
    owned_binding(store,conn,job,allow_unattached=allow_unattached,observation=observation)
    task=store._get(conn,job.task_id,Task);run=store._get(conn,job.run_id,Run)
    if (task.current_revision_id!=job.revision_id or run.status!=RunStatus.ENDED or
        cancel.stop_requested(job.task_id) or cancel.stop_requested(job.run_id)):
        raise Conflict("isolated check requirements or execution changed")


def create_code_job(store,run_id,request):
    return _create_code_job(store,run_id,request)


def _create_code_job(store,run_id,request,*,continuation_id=None):
    _context(store);operation="create_code_check:"+run_id
    payload=json.dumps(request.model_dump(mode="json",exclude={"client_request_id"}),sort_keys=True)
    with store._connection() as conn:
        previous=store._replay(conn,operation,request.client_request_id,payload,CodeCheckTicket)
        if previous is not None:return previous
    inputs=load_code_input(store,run_id,request.criterion_id)
    if inputs.revision_id!=request.expected_revision_id:raise Conflict("isolated check requirements changed")
    authorization=None
    if continuation_id is not None:
        from ..tasks.continuation import get_continuation
        from .check_dispatch import validate_binding,derive_authorization
        parent=get_continuation(store,continuation_id)
        binding=next((item for item in parent.effective_policy().code_checks if item.scope.criterion_id==request.criterion_id),None)
        if binding is None or request.preauth_id!=binding.preauth_id:
            raise Conflict("code_check_binding_missing")
        validate_binding(store,binding)
        authorization=derive_authorization(binding,continuation_id,inputs)
    job=StoredCodeCheckJob(continuation_id=continuation_id,authorization=authorization,
        job_id=uuid4().hex,task_id=inputs.task_id,revision_id=inputs.revision_id,
        run_id=run_id,criterion_id=inputs.method.id,profile=inputs.method.profile,
        version=1,input_manifest_digest=inputs.manifest_digest(),runner_digest=transport.worker_digest(),
        preauth_id=request.preauth_id,status="queued",detail="configured",inputs=inputs,
        created_at=store._now(),updated_at=store._now())
    _grant(job)
    with store._connection(write=True) as conn:
        previous=store._replay(conn,operation,request.client_request_id,payload,CodeCheckTicket)
        if previous is not None:return previous
        _transaction_current(store,conn,job,allow_unattached=continuation_id is not None)
        rows=conn.execute("SELECT data FROM records WHERE kind='CodeCheckJob' AND task_id=? AND json_extract(data,'$.run_id')=?",(job.task_id,run_id)).fetchall()
        for row in rows:
            old=StoredCodeCheckJob.model_validate_json(row[0])
            if old.input_manifest_digest==job.input_manifest_digest:
                if (old.runner_digest,old.preauth_id,old.authorization)!=(job.runner_digest,job.preauth_id,job.authorization):
                    raise Conflict("same check input already has fixed configuration; use original job")
                ticket=CodeCheckTicket.model_validate(old.model_dump(include=set(CodeCheckTicket.model_fields)))
                store._remember(conn,operation,request.client_request_id,payload,ticket)
                return ticket
        _put(store,conn,job)
        if continuation_id is not None:
            from ..tasks.continuation_models import TaskContinuation
            from ..tasks.continuation import _update as update_parent
            parent=store._get(conn,continuation_id,TaskContinuation)
            update_parent(store,conn,parent,code_check_job_ids=(*parent.code_check_job_ids,job.job_id),reason_code="code_check_configured")
        ticket=CodeCheckTicket.model_validate(job.model_dump(include=set(CodeCheckTicket.model_fields)))
        store._remember(conn,operation,request.client_request_id,payload,ticket)
        return ticket


def _finish_unknown(store,job_id,detail):
    with store._connection(write=True) as conn:
        job=_get(conn,job_id)
        if job.status in {"checked","canceled"}:return job.public()
        job=_update(store,job,status="unknown",detail=detail,finished_at=store._now())
        _put(store,conn,job);return job.public()


def _finish_not_dispatched(store,job_id,detail):
    from .code_models import CodeNonDispatchEvent
    with store._connection(write=True) as conn:
        job=_get(conn,job_id)
        if job.status in {"checked","canceled"}:return job.public()
        event=CodeNonDispatchEvent(job_version=job.version,preauth_id=job.preauth_id,
            dispatch_claimed=job.dispatch_claimed,reservation_id=job.reservation_id,
            authorization_scope=authorization_scope(job),input_manifest_digest=job.input_manifest_digest,
            reason=detail,created_at=store._now())
        updated=_update(store,job,status="unknown",detail=detail,finished_at=store._now(),
            non_dispatch_events=(*job.non_dispatch_events,event))
        _put(store,conn,updated);return updated.public()


def can_resume_not_dispatched(job):
    """An explicit server proof and released reservation are both required."""
    if (job.status!="unknown" or job.cancel_requested or not job.non_dispatch_events or
            any(event.resumed_decision_id is not None for event in job.non_dispatch_events) or
            job.result is not None or job.worker_result is not None or job.response_digest is not None or
            transport.response_path(job.job_id).exists()):return False
    event=job.non_dispatch_events[-1]
    if (event.preauth_id,event.dispatch_claimed,event.reservation_id,event.authorization_scope,event.input_manifest_digest,event.reason)!=(
            job.preauth_id,job.dispatch_claimed,job.reservation_id,authorization_scope(job),job.input_manifest_digest,job.detail):return False
    if event.reservation_id is None:return True
    grant=preauth.get(event.preauth_id)
    return grant is not None and any(entry.get("id")==event.reservation_id and entry.get("preauth_id")==event.preauth_id and
        entry.get("action")==event.authorization_scope and entry.get("state")==preauth.RELEASED and
        entry.get("outcome")==preauth.OUTCOME_REFUSED for entry in grant.reservations)


def _reservation_proof(job):
    grant=preauth.get(job.preauth_id)
    if grant is None:return False
    return any(item.get('id')==job.reservation_id and item.get('preauth_id')==job.preauth_id and
        item.get('action')==authorization_scope(job) and item.get('state')==preauth.SETTLED and
        item.get('outcome')=='succeeded' for item in grant.reservations)


def _admit_capture(store,job_id):
    job=_stored(store,job_id)
    if job.status in {"checked","canceled"}:return job.public()
    try:capture=transport.read_capture(job_id)
    except (OSError,ValueError):return _finish_unknown(store,job_id,"saved_isolated_response_invalid")
    if capture is None:return job.public()
    raw_digest=hashlib.sha256(transport.response_path(job_id).read_bytes()).hexdigest()
    if job.response_digest is not None and job.response_digest!=raw_digest:
        raise Conflict("saved isolated response changed")
    result=None;detail="isolated_response_invalid";status="unknown"
    try:
        if (not job.dispatch_claimed or not job.reservation_id or capture.job_id!=job.job_id or
            capture.runner_digest!=job.runner_digest or capture.input_digest!=digest_json(job.inputs.worker_payload()) or
            capture.launcher_exit_code!=0 or capture.wrapper_timed_out or capture.transport_error is not None):
            raise ValueError("isolated dispatch evidence is unresolved")
        result=CodeCheckOutput.model_validate_json(capture.stdout)
        if (result.input_digest!=capture.input_digest or result.runner_digest!=job.runner_digest or result.profile!=job.profile):
            raise ValueError("isolated response belongs to different material or execution")
        status=result.status;detail=result.reason
        if status=="checked":
            try:_current(store,job,observation=True)
            except (Conflict,OSError,ValueError):status="unknown";detail="material_changed_after_dispatch"
    except (ValueError,TypeError):
        result=None;status="unknown"
    # No model/provider service is used by this fixed local adapter. This records
    # known zero provider tokens/fees, not an estimate of hardware or human time.
    if job.reservation_id:
        preauth.settle(job.reservation_id,outcome="succeeded" if result is not None else "unknown",
            actual_cost_cny=0,actual_tokens=0,note="actual local isolated-check response; no provider call")
    if result is not None and not _reservation_proof(job):
        status="unknown";detail="reservation_reconciliation_required"
    with store._connection(write=True) as conn:
        current=_get(conn,job_id)
        if current.status in {"checked","canceled"}:return current.public()
        if current.response_digest not in {None,raw_digest}:raise Conflict("isolated result publication changed")
        if status=="checked":
            try:_transaction_current(store,conn,current,observation=True)
            except Conflict:status="unknown";detail="requirements_changed_after_dispatch"
        summary=CodeCheckSummary.from_output(result) if result is not None else None
        if (current.status,current.detail,current.result,current.worker_result,current.response_digest)==(
                status,detail,summary,result,raw_digest):return current.public()
        updated=_update(store,current,status=status,detail=detail,
            result=summary,worker_result=result,response_digest=raw_digest,finished_at=store._now())
        _put(store,conn,updated);return updated.public()


def _stop_requested(store,job_id):
    job=_stored(store,job_id);grant=preauth.get(job.preauth_id)
    try:
        with store._connection() as conn:
            _transaction_current(store,conn,job)
    except Conflict:
        return True
    return bool(job.cancel_requested or cancel.stop_requested(job.run_id) or cancel.stop_requested(job.task_id) or
        store.get_task(job.task_id).current_revision_id!=job.revision_id or not budget.check(job.task_id).get('allowed') or
        grant is None or not grant.active)


def run_code_job(store,job_id):
    job=_stored(store,job_id)
    if job.status in {"checked","canceled"}:return job.public()
    if job.dispatch_claimed:
        return _admit_capture(store,job_id)  # Includes unresolved/running: never a second process.
    if job.status!="queued":return job.public()
    _current(store,job);_grant(job)
    if not budget.check(job.task_id).get('allowed'):raise Conflict("task budget does not allow isolated checking")
    try:transport.verify_runner(job.runner_digest)
    except transport.RunnerUnavailable:return _finish_not_dispatched(store,job_id,"isolated_runner_unavailable")
    with store._connection(write=True) as conn:
        job=_get(conn,job_id)
        if job.status!="queued" or job.dispatch_claimed:return job.public()
        _transaction_current(store,conn,job)
        job=_update(store,job,status="running",dispatch_claimed=True,detail="dispatch_claimed")
        _put(store,conn,job)
    reservation=None
    try:
        reservation=preauth.reserve(authorization_scope(job),preauth_id=job.preauth_id,calls=1)
        with store._connection(write=True) as conn:
            current=_get(conn,job_id)
            if current.status!="running" or current.cancel_requested:raise Conflict("isolated check stopped before dispatch")
            _transaction_current(store,conn,current)
            job=_update(store,current,reservation_id=reservation.id,detail="execution_reserved")
            _put(store,conn,job)
        _current(store,job)
        transport.execute(job.job_id,job.inputs,job.runner_digest,should_stop=lambda:_stop_requested(store,job_id))
    except (transport.RunnerUnavailable,preauth.PreAuthError,Conflict):
        # These gates prove the project process was not started. Unknown external
        # outcomes take the separate branch and never release the reservation.
        if reservation is not None:preauth.release(reservation.id,note="isolated check not dispatched")
        return _finish_not_dispatched(store,job_id,"isolated_check_not_dispatched")
    except Exception:
        if transport.read_capture(job_id) is not None:return _admit_capture(store,job_id)
        if reservation is not None:preauth.settle(reservation.id,outcome="unknown",actual_cost_cny=0,actual_tokens=0)
        return _finish_unknown(store,job_id,"isolated_dispatch_unresolved")
    if not transport.response_path(job_id).is_file():
        if reservation is not None:preauth.settle(reservation.id,outcome="unknown",actual_cost_cny=0,actual_tokens=0)
        return _finish_unknown(store,job_id,"isolated_response_unavailable")
    return _admit_capture(store,job_id)


def _stop_code_job(store,conn,job_id):
    job=_get(conn,job_id)
    if job.status in {"checked","canceled"} or job.cancel_requested:return job.public()
    status="canceled" if not job.dispatch_claimed else "unknown"
    detail="canceled_before_dispatch" if status=="canceled" else "cancellation_requested_outcome_unconfirmed"
    job=_update(store,job,cancel_requested=True,status=status,detail=detail,finished_at=store._now())
    _put(store,conn,job);return job.public()


def stop_code_job(store,job_id):
    _context(store)
    with store._connection(write=True) as conn:
        return _stop_code_job(store,conn,job_id)


def _rebind_unclaimed_job(store,conn,job_id,decision):
    """Only a never-dispatched check can acquire another explicit grant."""
    from ..tasks.continuation_models import TaskContinuation
    from .check_dispatch import validate_binding
    job=_get(conn,job_id)
    parent=store._get(conn,job.continuation_id,TaskContinuation)
    replacement=next((value for value in decision.grants.code_grants if value.criterion_id==job.criterion_id),None)
    if (parent.disposition!="needs_decision" or decision.continuation_id!=parent.continuation_id or
            job_id not in parent.code_check_job_ids or job_id not in decision.rebound_code_job_ids or replacement is None):
        raise Conflict("code_rebind_requires_original_parent_decision")
    recovering=can_resume_not_dispatched(job)
    if not recovering and (job.status!="queued" or job.dispatch_claimed or job.reservation_id or job.response_digest or
            job.worker_result is not None or transport.response_path(job_id).exists()):
        raise Conflict("code_rebind_requires_never_dispatched_job")
    if load_code_input(store,job.run_id,job.criterion_id).manifest_digest()!=job.input_manifest_digest:
        raise Conflict("code_rebind_material_changed")
    binding=next((value for value in parent.effective_policy().code_checks if value.scope.criterion_id==job.criterion_id),None)
    if binding is None or job.authorization is None or job.authorization.scope!=binding.scope:
        raise Conflict("code_rebind_scope_changed")
    validate_binding(store,binding.model_copy(update={"preauth_id":replacement.preauth_id}))
    changes={}
    if recovering:
        event=job.non_dispatch_events[-1].model_copy(update={"resumed_decision_id":decision.decision_id})
        changes=dict(status="queued",dispatch_claimed=False,reservation_id=None,finished_at=None,
            non_dispatch_events=(*job.non_dispatch_events[:-1],event))
    updated=_update(store,job,preauth_id=replacement.preauth_id,
        authorization_decision_ids=(*job.authorization_decision_ids,decision.decision_id),detail="reauthorized_before_dispatch",**changes)
    _grant(updated)
    if not preauth.check(authorization_scope(updated),preauth_id=updated.preauth_id,calls=1).allowed:
        raise Conflict("code_rebind_authorization_unavailable")
    _put(store,conn,updated)
    return updated
