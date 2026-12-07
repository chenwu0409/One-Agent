"""Interpretation adapter; recovery mechanics live in proposal_runtime, never in a second loop."""
from . import proposal_runtime as runtime
from .intake import _intake_payload,_admit_interpretation_response
from .store import Conflict

PROTOCOL="intake-v4/admission-v1"


def _state(store,owner_id,conn=None):
    from .intake_sessions import _attempt,_session
    if conn is None:
        with store._connection() as conn:return _state(store,owner_id,conn)
    attempt=_attempt(conn,owner_id)
    return _session(conn,attempt.session_id),attempt


def _owner(session,attempt):
    if attempt.proposal_recovery=="one_correction" and attempt.source_session_version is None:
        raise Conflict("original interpretation input version is unavailable")
    return runtime.ProposalOwner(kind="intake",owner_id=attempt.attempt_id,task_id=session.reserved_task_id,
        revision_id=None,input_version=session.session_id+":"+str(attempt.source_session_version),model_key=attempt.model_key,
        preauth_id=attempt.preauth_id,dry=attempt.dry,proposal_recovery=attempt.proposal_recovery,
        dispatch_claimed=attempt.dispatch_claimed,
        status={"pending":"ready","recorded":"admitted"}.get(attempt.status,attempt.status))


class IntakeAdapter:
    def read(self,store,owner_id,conn=None):
        return _owner(*_state(store,owner_id,conn))

    def context(self,store,owner):
        session,attempt=_state(store,owner.owner_id)
        if (attempt.status not in {"pending","running"} or session.current_attempt_id!=attempt.attempt_id
                or session.confirmed_task_id is not None or session.version!=attempt.source_session_version):
            raise Conflict("interpretation is no longer current")
        from .intake_lookup import assert_interpretation
        assert_interpretation(store,session,attempt)
        if len({s.source_id for s in attempt.sources})!=len(attempt.sources):
            raise Conflict("interpretation source identities are inconsistent")
        return runtime.make_context(_intake_payload(session.request_text,attempt.sources,attempt.clarifications),PROTOCOL,owner.model_key)

    def claim(self,store,conn,owner):
        from .intake_sessions import _event
        session,attempt=_state(store,owner.owner_id,conn)
        if (attempt.status!="pending" or attempt.dispatch_claimed or session.current_attempt_id!=attempt.attempt_id
                or session.confirmed_task_id is not None):
            raise Conflict("interpretation dispatch claim changed")
        attempt=attempt.model_copy(update={"status":"running","dispatch_claimed":True,"detail":"dispatch_claimed"})
        conn.execute("UPDATE intake_attempts SET data=? WHERE attempt_id=?",(attempt.model_dump_json(),attempt.attempt_id))
        _event(store,conn,session,attempt.attempt_id,"intake.dispatch_claimed")
        return _owner(session,attempt)

    def finish(self,store,owner,detail):
        from .intake_sessions import _finish
        _finish(store,owner.owner_id,None,failure_detail=detail)

    def admit(self,store,owner,raw,active):
        from .intake_sessions import _finish
        active()
        session,attempt=_state(store,owner.owner_id)
        result=_admit_interpretation_response(session.request_text,attempt.sources,raw)
        if result.proposal is None:
            if result.detail in runtime.INVALID:
                from .proposal_diagnostics import intake_diagnostic
                return intake_diagnostic(raw,result.detail)
            return result.detail
        # A valid question/lookup is a valid proposal, not a failure to retry away.
        active()
        _finish(store,owner.owner_id,result)
        return None

    def model(self,store,owner):
        from .intake_sessions import _offline_model
        from ..models import build_chat_model
        return _offline_model(*_state(store,owner.owner_id)) if owner.dry else build_chat_model(owner.model_key)

    def legacy(self,store,conn,owner):
        # Old claimed interpretation without durable response has no provable retry.
        return None


def run_recoverable_attempt(store,attempt_id,*,model_factory=None):
    from .intake_sessions import get_attempt
    runtime.advance_proposal(store,attempt_id,IntakeAdapter(),model_factory=model_factory)
    return get_attempt(store,attempt_id)
