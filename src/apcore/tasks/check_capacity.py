"""One transactional cumulative dispatch qualification for owned independent checks."""
from .continuation_models import TaskContinuation
from .store import Conflict


def assert_check_capacity(store,conn,task_id,*,claimed=False):
    from ..verification.automation_models import ReviewAutomation
    from ..verification.semantic_models import ReviewJob
    from ..verification.code_models import StoredCodeCheckJob

    def load(identity,kind,model):
        row=conn.execute("SELECT kind,data FROM records WHERE id=?",(identity,)).fetchone()
        if row is None:raise Conflict("check_ownership_unavailable")
        if row[0]!=kind:raise Conflict("check_ownership_invalid")
        try:return model.model_validate_json(row[1])
        except ValueError as exc:raise Conflict("check_ownership_invalid") from exc

    parents=[load(row[0],"TaskContinuation",TaskContinuation) for row in conn.execute(
        "SELECT id FROM records WHERE kind='TaskContinuation' AND task_id=?",(task_id,))]
    if not parents:return
    used=0;seen=set()
    for parent in parents:
        if parent.review_automation_id:
            config=load(parent.review_automation_id,"ReviewAutomation",ReviewAutomation)
            if (config.continuation_id,config.task_id,config.revision_id)!=(parent.continuation_id,task_id,parent.revision_id):
                raise Conflict("check_ownership_invalid")
            for identity in config.owned_job_ids:
                job=load(identity,"ReviewJob",ReviewJob)
                if identity in seen or (job.automation_id,job.task_id,job.revision_id)!=(config.automation_id,task_id,parent.revision_id):
                    raise Conflict("check_ownership_invalid")
                if job.dispatch_claimed and not job.attempts:raise Conflict("check_ownership_invalid")
                seen.add(identity)
                used+=sum(attempt.dispatch_state!="not_dispatched" for attempt in job.attempts)
        for identity in parent.code_check_job_ids:
            job=load(identity,"CodeCheckJob",StoredCodeCheckJob)
            if identity in seen or (job.continuation_id,job.task_id,job.revision_id)!=(parent.continuation_id,task_id,parent.revision_id):
                raise Conflict("check_ownership_invalid")
            if job.authorization is None or not any(binding.scope==job.authorization.scope and binding.preauth_id==job.preauth_id for binding in parent.effective_policy().code_checks):
                raise Conflict("check_ownership_invalid")
            seen.add(identity)
            used+=job.has_dispatch_qualification
    ceiling=min(parent.policy.max_check_dispatches for parent in parents)
    if used>ceiling or (not claimed and used>=ceiling):
        raise Conflict("continuation_check_call_limit")
