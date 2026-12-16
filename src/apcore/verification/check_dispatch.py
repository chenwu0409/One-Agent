"""Explicit scope for future isolated-check manifests, sharing one parent grant."""
from typing import Literal

from pydantic import Field,field_validator,model_validator

from .. import preauth,projects
from ..records import Record
from ..code_check_contracts import CheckProfile,IsolatedProjectCheck,relative_check_path
from ..criteria import ArtifactRequirement
from ..settings import get_settings
from ..tasks.store import Conflict

def digest_json(value):
    from .code_models import digest_json as canonical_digest
    return canonical_digest(value)


class CodeCheckScope(Record):
    task_id: str = Field(min_length=1)
    revision_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    criterion_id: str = Field(min_length=1)
    method_kind: Literal["isolated_project_check"] = "isolated_project_check"
    profile: CheckProfile
    requirement_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    runner_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    artifact_paths: tuple[str,...] = Field(min_length=1,max_length=40)

    @field_validator("artifact_paths")
    @classmethod
    def explicit_files(cls,values):
        paths=tuple(relative_check_path(value) for value in values)
        if len(set(paths))!=len(paths):
            raise ValueError("check scope requires distinct file paths")
        return tuple(sorted(paths))

    def digest(self):
        return digest_json(self.model_dump(mode="json"))

    def action_prefix(self):
        return ".".join(("check","bound","isolated",self.task_id,self.revision_id,self.digest()))

    def grant_scope(self):
        return self.action_prefix()+".*"


class CheckDispatchScopePreview(Record):
    scope: CodeCheckScope
    authorization_scope: str

    @model_validator(mode="after")
    def exact_scope(self):
        if self.authorization_scope!=self.scope.grant_scope():
            raise ValueError("scope preview must show the exact bounded authorization")
        return self


class CheckDispatchBinding(Record):
    scope: CodeCheckScope
    preauth_id: str = Field(min_length=1,pattern=r".*\S.*")
    max_dispatches: int = Field(ge=1,le=20,strict=True)


class DerivedCodeCheckAuthorization(Record):
    continuation_id: str = Field(min_length=1)
    scope: CodeCheckScope
    input_manifest_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    def action(self):
        return self.scope.action_prefix()+"."+self.input_manifest_digest


def get_check_dispatch_scope(store,task_id,criterion_id,*,revision_id=None):
    """Read authoritative definitions; never read candidate code or dispatch a check."""
    if store.path!=get_settings().task_db_path.resolve():
        raise ValueError("check binding store is outside current tenant context")
    from ..execution import isolated_checks
    task=store.get_task(task_id)
    if revision_id is not None and task.current_revision_id!=revision_id:
        raise Conflict("check_binding_requirements_changed")
    project=projects.get_project(task.project_id) if task.project_id else None
    from ..workbench.artifacts import workspace_root
    if workspace_root(project) is None:
        raise Conflict("check_binding_project_unavailable")
    revision=store.get_revision(task.current_revision_id)
    requirement=next((item for item in revision.required_checks if item.criterion.id==criterion_id),None)
    if requirement is None or not isinstance(requirement.criterion,IsolatedProjectCheck):
        raise Conflict("check_binding_method_unavailable")
    method=requirement.criterion
    paths=[requirement.path,*[file.path for file in method.support_files],*[file.path for file in method.preserved_files]]
    if method.regression_test_path:paths.append(method.regression_test_path)
    return CodeCheckScope(task_id=task_id,revision_id=revision.revision_id,project_id=project.id,
        criterion_id=criterion_id,profile=method.profile,artifact_paths=tuple(paths),
        requirement_digest=digest_json(requirement.model_dump(mode="json")),runner_digest=isolated_checks.worker_digest())


def validate_binding(store,binding):
    current=get_check_dispatch_scope(store,binding.scope.task_id,binding.scope.criterion_id,revision_id=binding.scope.revision_id)
    if binding.scope!=current:
        raise Conflict("check_binding_scope_changed")
    grant=preauth.get(binding.preauth_id)
    if grant is None or not grant.active or binding.scope.grant_scope() not in grant.scope:
        raise Conflict("check_binding_requires_explicit_bounded_authorization")


def derive_authorization(binding,continuation_id,inputs):
    """Narrow a previously validated binding to actual frozen material, without new quota."""
    scope=binding.scope
    requirement=ArtifactRequirement(path=inputs.target.artifact.path,criterion=inputs.method)
    paths=tuple(sorted(file.artifact.path for file in (inputs.target,*inputs.support_files,*inputs.preserved_files)))
    if ((scope.task_id,scope.revision_id,scope.criterion_id,scope.profile)!=(
            inputs.task_id,inputs.revision_id,inputs.method.id,inputs.method.profile) or
            scope.requirement_digest!=digest_json(requirement.model_dump(mode="json")) or paths!=scope.artifact_paths):
        raise Conflict("derived_check_material_outside_binding")
    return DerivedCodeCheckAuthorization(continuation_id=continuation_id,scope=scope,input_manifest_digest=inputs.manifest_digest())


def owned_binding(store,conn,job,*,allow_unattached=False,observation=False):
    from ..tasks.ownership import assert_revision_owner,owned_work
    if job.authorization is None:
        assert_revision_owner(conn,job.task_id,job.revision_id)
        return None
    from ..tasks.continuation_models import TaskContinuation
    from ..tasks.continuation import _guard
    from ..tasks.check_capacity import assert_check_capacity
    parent=store._get(conn,job.continuation_id,TaskContinuation)
    if observation:
        if not parent.enabled or parent.disposition not in {"active","needs_decision"} or job.cancel_requested:
            raise Conflict("code_check_parent_does_not_allow_factual_admission")
    else:assert_revision_owner(conn,job.task_id,job.revision_id,parent.continuation_id)
    if parent.policy.dry:raise Conflict("isolated_checks_require_real_execution")
    if job.run_id not in owned_work(conn,parent)[0] or (not allow_unattached and job.job_id not in parent.code_check_job_ids):
        raise Conflict("code_check_continuation_ownership_changed")
    binding=next((item for item in parent.effective_policy().code_checks if item.scope.criterion_id==job.criterion_id),None)
    if (binding is None or binding.scope!=job.authorization.scope or binding.preauth_id!=job.preauth_id or
            binding.scope.runner_digest!=job.runner_digest or
            derive_authorization(binding,parent.continuation_id,job.inputs)!=job.authorization):
        raise Conflict("code_check_continuation_scope_changed")
    decisions={entry.decision_id:entry for entry in parent.resume_decisions}
    for identity in job.authorization_decision_ids:
        entry=decisions.get(identity)
        if (entry is None or job.job_id not in entry.rebound_code_job_ids or not any(
                change.criterion_id==job.criterion_id for change in entry.grants.code_grants)):
            raise Conflict("code_check_authorization_history_unavailable")
    for event in job.non_dispatch_events:
        if event.resumed_decision_id is not None and (event.resumed_decision_id not in job.authorization_decision_ids or
                event.resumed_decision_id not in decisions or job.job_id not in decisions[event.resumed_decision_id].rebound_code_job_ids):
            raise Conflict("code_check_non_dispatch_history_unavailable")
    if job.authorization_decision_ids:
        entry=decisions[job.authorization_decision_ids[-1]]
        if not any(change.criterion_id==job.criterion_id and change.preauth_id==job.preauth_id for change in entry.grants.code_grants):
            raise Conflict("code_check_authorization_scope_changed")
    if observation:
        if get_check_dispatch_scope(store,job.task_id,job.criterion_id,revision_id=job.revision_id)!=binding.scope:
            raise Conflict("code_check_observation_scope_changed")
        return parent
    validate_binding(store,binding)
    reason=_guard(store,parent)
    if reason:raise Conflict(reason)
    assert_check_capacity(store,conn,job.task_id,claimed=job.has_dispatch_qualification)
    used=0
    for identity in parent.code_check_job_ids:
        row=conn.execute("SELECT data FROM records WHERE kind='CodeCheckJob' AND id=?",(identity,)).fetchone()
        if row is None:raise Conflict("check_ownership_unavailable")
        import json
        data=json.loads(row[0])
        authorization=data.get("authorization")
        if authorization and authorization["scope"]==binding.scope.model_dump(mode="json"):
            from .code_models import StoredCodeCheckJob
            used+=StoredCodeCheckJob.model_validate(data).has_dispatch_qualification
    if used>binding.max_dispatches or (not job.has_dispatch_qualification and used>=binding.max_dispatches):
        raise Conflict("bound_code_check_dispatch_limit")
    return parent
