"""Scope preparation and derivation only; no project code or network is executed."""
from m2_test_support import deny_real_network
from datetime import datetime,timedelta,timezone
import pytest
from apcore import preauth
from apcore.tasks.store import Conflict
from apcore.verification.check_dispatch import (CheckDispatchBinding,DerivedCodeCheckAuthorization,
    get_check_dispatch_scope,validate_binding,derive_authorization)
from apcore.verification.code_input import load_code_input
from test_code_check_jobs import code_case


def binding_for(case,*,scope=None,calls=2):
    store,client,task,run,root,old_grant,request=case
    scope=scope or get_check_dispatch_scope(store,task.task_id,"criterion-1")
    grant=preauth.register(scope=[scope.grant_scope()],max_calls=calls,source="Explicit synthetic fixed-profile scope",
        expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat())
    return CheckDispatchBinding(scope=scope,preauth_id=grant.id,max_dispatches=calls),grant


def test_scope_preview_does_not_require_generated_code_or_dispatch(code_case):
    store,client,task,run,root,old_grant,request=code_case
    first=get_check_dispatch_scope(store,task.task_id,"criterion-1")
    root.joinpath("discount.py").unlink()
    assert get_check_dispatch_scope(store,task.task_id,"criterion-1")==first
    assert first.artifact_paths==("discount.py",) and first.profile=="discount-cents-v1"
    assert preauth.get(old_grant.id).calls_used==0
    from apcore.verification.code_jobs import list_code_jobs
    assert not list_code_jobs(store,run.run_id)


@pytest.mark.parametrize("field,value",[("profile","login-brand-v1"),("project_id","other-project"),
    ("runner_digest","0"*64),("requirement_digest","0"*64),("artifact_paths",("other.py",))])
def test_binding_cannot_change_frozen_method_or_file_scope(code_case,field,value):
    store,client,task,run,root,old_grant,request=code_case
    actual=get_check_dispatch_scope(store,task.task_id,"criterion-1")
    changed=actual.model_copy(update={field:value})
    binding,grant=binding_for(code_case,scope=changed)
    with pytest.raises(Conflict,match="check_binding_scope_changed"):
        validate_binding(store,binding)
    assert preauth.get(grant.id).calls_used==0


def test_generic_check_grant_cannot_substitute_for_explicit_binding(code_case):
    store,client,task,run,root,old_grant,request=code_case
    scope=get_check_dispatch_scope(store,task.task_id,"criterion-1")
    with pytest.raises(Conflict,match="check_binding_requires_explicit_bounded_authorization"):
        validate_binding(store,CheckDispatchBinding(scope=scope,preauth_id=old_grant.id,max_dispatches=1))
    with pytest.raises(Conflict,match="requirements_changed"):
        get_check_dispatch_scope(store,task.task_id,"criterion-1",revision_id="another-version")


def test_new_manifests_derive_concrete_actions_using_only_parent_allowance(code_case):
    store,client,task,run,root,old_grant,request=code_case
    binding,grant=binding_for(code_case)
    validate_binding(store,binding)
    before=len(preauth.list_preauths())
    first=derive_authorization(binding,"synthetic-parent",load_code_input(store,run.run_id,"criterion-1"))
    root.joinpath("discount.py").write_text("def discounted_total(a,p): return '1.00'\n",encoding="utf-8")
    second=derive_authorization(binding,"synthetic-parent",load_code_input(store,run.run_id,"criterion-1"))
    assert first.action()!=second.action() and first.scope==second.scope==binding.scope
    assert first.action().startswith(binding.scope.action_prefix()+".")
    assert DerivedCodeCheckAuthorization.model_validate_json(first.model_dump_json())==first
    assert len(preauth.list_preauths())==before
    reservations=[preauth.reserve(item.action(),preauth_id=grant.id,calls=1) for item in (first,second)]
    assert preauth.get(grant.id).calls_reserved==2
    with pytest.raises(preauth.PreAuthError):
        preauth.reserve(second.action(),preauth_id=grant.id,calls=1)
    for reservation in reservations:preauth.release(reservation.id,note="synthetic reservation only, no dispatch")


def test_parent_revocation_stops_new_concrete_reservation(code_case):
    store,client,task,run,root,old_grant,request=code_case
    binding,grant=binding_for(code_case)
    actual=derive_authorization(binding,"synthetic-parent",load_code_input(store,run.run_id,"criterion-1"))
    preauth.revoke(grant.id)
    with pytest.raises(Conflict,match="bounded_authorization"):
        validate_binding(store,binding)
    with pytest.raises(preauth.PreAuthError):preauth.reserve(actual.action(),preauth_id=grant.id,calls=1)
    assert preauth.get(grant.id).calls_used==0
