"""Advance original independent checks for either initial or repaired work."""
from typing import Literal
from pydantic import model_validator

from ..records import Record
from ..criteria import SemanticReview
from ..verification.automatic import AutomaticVerification, get_automatic_verification, verify_predefined_delivery


class CheckProgress(Record):
    status: Literal["pending","recorded","needs_decision"]
    reason_code: str
    verification: AutomaticVerification | None = None

    @model_validator(mode="after")
    def actual_result(self):
        if self.status=="recorded" and (self.verification is None or self.verification.status!="recorded"):
            raise ValueError("recorded checks require original verification facts")
        return self


def advance_checks(store,item,run,*,model_factory=None):
    code_progress=_advance_code_checks(store,item,run)
    if code_progress is not None:return code_progress
    semantic_ids=tuple(req.criterion.id for req in store.get_revision(item.revision_id).required_checks
                       if isinstance(req.criterion,SemanticReview))
    if semantic_ids and item.effective_policy().review is not None:
        from ..verification import automation
        if item.review_automation_id is None:
            from ..verification.automation_models import CreateReviewAutomationRequest
            from .continuation_models import TaskContinuation
            from .continuation import _fence,_update
            binding=item.effective_policy().review
            request=CreateReviewAutomationRequest(client_request_id="continuation:"+item.continuation_id,
                expected_revision_id=item.revision_id,criterion_ids=semantic_ids,model_key=binding.model_key,
                preauth_id=binding.preauth_id,dry=item.policy.dry,max_model_calls=binding.max_model_calls)
            config=automation._prepare_automation(store,item.task_id,request,actor=item.actor,continuation_id=item.continuation_id)
            with store._connection(write=True) as conn:
                current=store._get(conn,item.continuation_id,TaskContinuation)
                _fence(store,current,item)
                config=automation._commit_automation(store,conn,item.task_id,request,config)
                if config.continuation_id!=item.continuation_id:
                    from .store import Conflict
                    raise Conflict("review_continuation_scope_changed")
                _update(store,conn,current,review_automation_id=config.automation_id,reason_code="review_configured")
            return CheckProgress(status="pending",reason_code="review_configured")
        config=automation.advance_automation(store,item.review_automation_id,model_factory=model_factory)
        if config.status!="active":
            return CheckProgress(status="needs_decision",reason_code=config.reason_code,
                                 verification=get_automatic_verification(store,run.run_id))
        known=get_automatic_verification(store,run.run_id)
        if known is None or known.status!="recorded" or known.verdict not in {"passed","failed"}:
            return CheckProgress(status="pending",reason_code="review_observed",verification=known)
    result=verify_predefined_delivery(store,run.run_id)
    return CheckProgress(status="recorded" if result.status=="recorded" else "needs_decision",
                         reason_code=result.reason_code,verification=result)


def _advance_code_checks(store,item,run):
    from ..code_check_contracts import IsolatedProjectCheck
    from ..verification import code_jobs,code_evidence
    from ..verification.code_input import load_code_input
    from ..verification.code_models import CreateCodeCheckRequest
    requirements=[req for req in store.get_revision(item.revision_id).required_checks
                  if isinstance(req.criterion,IsolatedProjectCheck)]
    if requirements and item.policy.dry:
        return CheckProgress(status="needs_decision",reason_code="isolated_checks_require_real_execution")
    for requirement in requirements:
        binding=next((binding for binding in item.effective_policy().code_checks if binding.scope.criterion_id==requirement.criterion.id),None)
        if binding is None:
            return CheckProgress(status="needs_decision",reason_code="code_check_binding_missing")
        for identity in item.code_check_job_ids:
            existing=code_jobs.get_code_job(store,identity)
            if (existing.run_id,existing.criterion_id)==(run.run_id,requirement.criterion.id) and existing.status in {"running","unknown"}:
                observed=code_jobs.run_code_job(store,identity)
                if observed.status!="checked":
                    return CheckProgress(status="needs_decision",reason_code="code_check_reconciliation_required")
                return CheckProgress(status="pending",reason_code="code_check_observed")
        inputs=load_code_input(store,run.run_id,requirement.criterion.id)
        job=code_evidence.matching_job(store,inputs)
        if job is None:
            code_jobs._create_code_job(store,run.run_id,CreateCodeCheckRequest(
                client_request_id="continuation-check:"+item.continuation_id+":"+inputs.manifest_digest(),
                expected_revision_id=item.revision_id,criterion_id=requirement.criterion.id,preauth_id=binding.preauth_id),
                continuation_id=item.continuation_id)
            return CheckProgress(status="pending",reason_code="code_check_configured")
        if job.job_id not in item.code_check_job_ids or job.continuation_id!=item.continuation_id:
            return CheckProgress(status="needs_decision",reason_code="code_check_ownership_changed")
        if job.status=="checked":continue
        if job.status=="queued":
            result=code_jobs.run_code_job(store,job.job_id)
            return CheckProgress(status="pending" if result.status=="checked" else "needs_decision",
                reason_code="code_check_observed" if result.status=="checked" else "code_check_reconciliation_required")
        return CheckProgress(status="needs_decision",reason_code="code_check_stopped")
    return None
