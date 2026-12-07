"""Frozen M2 business inputs cannot be certified with incompatible M1 profiles."""
import base64
import pytest
from pydantic import ValidationError
from apcore.code_check_contracts import IsolatedProjectCheck
from apcore.execution.isolated_worker import validate_payload


@pytest.mark.parametrize("profile,support",[("discount-fixed85-v1",[]),("login-brand-primary-regression-v1",["brand.json","cases.json"])])
def test_new_fixed_profiles_validate_exact_input_and_schema(profile,support):
    from jsonschema import Draft202012Validator
    data={"id":"criterion-1","profile":profile}
    if support:data.update(support_files=[{"path":support[0],"expected_digest":"a"*64}],regression_test_path=support[1])
    method=IsolatedProjectCheck.model_validate(data)
    assert Draft202012Validator(IsolatedProjectCheck.model_json_schema()).is_valid(data)
    encode=lambda p:{"path":p,"content_b64":base64.b64encode(b"synthetic").decode()}
    payload={"protocol":"isolated-check-v1","profile":profile,"target":encode("target.txt"),"support_files":[encode(p) for p in support]}
    assert len(validate_payload(payload))==1+len(support)
    payload["support_files"].append(encode("extra.txt"))
    with pytest.raises(ValueError):validate_payload(payload)


def test_standalone_worker_and_public_profile_type_agree():
    from typing import get_args
    from apcore.code_check_contracts import CheckProfile
    from apcore.execution.isolated_worker import PROFILES
    assert set(PROFILES)==set(get_args(CheckProfile))
