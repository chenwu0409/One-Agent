"""Fixed profile contracts must reject unsafe/mismatched inputs before dispatch."""
import pytest
from pydantic import TypeAdapter, ValidationError
from apcore.code_check_contracts import BoundCheckFile, IsolatedProjectCheck
from apcore.criteria import Criterion


@pytest.mark.parametrize("path", ["../private", "/etc/passwd", "C:/secret", "a/../secret", "a:stream", " "])
def test_check_support_cannot_escape_project(path):
    with pytest.raises(ValidationError):
        BoundCheckFile(path=path, expected_digest="a"*64)


@pytest.mark.parametrize("profile,count,valid", [("discount-cents-v1",0,True),("discount-cents-v1",1,False),("login-brand-v1",0,False),("login-brand-v1",1,True),("login-brand-v1",2,False)])
def test_fixed_profile_requires_its_actual_input_shape(profile,count,valid):
    data=dict(id="criterion-1",profile=profile,support_files=[dict(path=f"brand-{n}.json",expected_digest="a"*64) for n in range(count)])
    from jsonschema import Draft202012Validator
    assert Draft202012Validator(IsolatedProjectCheck.model_json_schema()).is_valid(data)==valid
    if valid:
        assert IsolatedProjectCheck.model_validate(data).profile==profile
    else:
        with pytest.raises(ValidationError):IsolatedProjectCheck.model_validate(data)


def test_isolated_method_is_available_through_the_unique_requirement_type():
    method=IsolatedProjectCheck(id="criterion-1",profile="discount-cents-v1")
    assert TypeAdapter(Criterion).validate_python(method.model_dump(mode="json"))==method


def test_declaring_a_code_check_never_executes_it_or_defaults_to_passed(tmp_path):
    from apcore.verification.artifacts import capture, check
    target=tmp_path/"discount.py"
    target.write_text("raise RuntimeError('must not execute from plain artifact checking')",encoding="utf-8")
    method=IsolatedProjectCheck(id="criterion-1",profile="discount-cents-v1")
    result=check(tmp_path,capture(tmp_path,"discount.py"),method)
    assert result.verdict=="unknown" and result.checker_version=="isolated-check-unavailable-v1"


@pytest.mark.parametrize("change", ["unknown_profile","absolute","traversal","invalid_base64","unknown_field","duplicate_path"])
def test_worker_validates_untrusted_payload_before_creating_processes(change):
    from apcore.execution.isolated_worker import validate_payload
    payload={"protocol":"isolated-check-v1","profile":"discount-cents-v1","target":{"path":"discount.py","content_b64":"eD0x"},"support_files":[]}
    if change=="unknown_profile":payload["profile"]="shell"
    elif change=="absolute":payload["target"]["path"]="/etc/passwd"
    elif change=="traversal":payload["target"]["path"]="../secret"
    elif change=="invalid_base64":payload["target"]["content_b64"]="!!!"
    elif change=="unknown_field":payload["command"]="arbitrary"
    else:payload["support_files"]=[payload["target"].copy()]
    with pytest.raises(ValueError):validate_payload(payload)


def test_runner_disabled_by_default_never_starts_a_process(monkeypatch):
    from apcore.execution import isolated_checks as transport
    monkeypatch.delenv("AP_ISOLATED_CHECKS_DISTRO",raising=False)
    monkeypatch.delenv("AP_ISOLATED_CHECKS_RUNNER_SHA256",raising=False)
    monkeypatch.setattr(transport.subprocess,"run",lambda *a,**k:pytest.fail("unconfigured check started a process"))
    with pytest.raises(transport.RunnerUnavailable):transport.verify_runner(transport.worker_digest())


@pytest.mark.parametrize("identity",["../other","a/b","C:secret"," ","A"*32])
def test_private_response_file_cannot_select_other_objects(identity):
    from apcore.execution.isolated_checks import response_path
    with pytest.raises(ValueError):response_path(identity)


def test_frozen_code_bytes_cannot_misrepresent_the_version():
    from apcore.verification.code_models import FrozenCodeFile
    with pytest.raises(ValidationError):
        FrozenCodeFile(artifact={"artifact_id":"actual","path":"discount.py","digest":"a"*64,"size_bytes":3},content_b64="eD0x")


def test_authored_login_regression_is_explicit_and_nontrivial():
    from apcore.code_check_contracts import IsolatedProjectCheck
    from apcore.criteria import criterion_inputs
    from apcore.execution.isolated_worker import regression_cases
    method=IsolatedProjectCheck(id="criterion-1",profile="login-brand-regression-v1",support_files=[dict(path="brand.json",expected_digest="a"*64)],regression_test_path="tests/login.json")
    assert criterion_inputs(method)==(("brand.json","a"*64),("tests/login.json",None))
    with pytest.raises(ValueError):IsolatedProjectCheck(id="criterion-1",profile="login-brand-regression-v1",support_files=method.support_files)
    with pytest.raises(ValueError):IsolatedProjectCheck(id="criterion-1",profile="login-brand-v1",support_files=method.support_files,regression_test_path="tests/login.json")
    expected="rgb(0, 102, 204)"
    case={"selector":"#login-submit","property":"backgroundColor","equals":expected}
    assert regression_cases({"cases":[case]},expected)==[case]
    for invalid in ({"cases":[]},{"cases":[{**case,"equals":"red"}]},{"cases":[{**case,"script":"return true"}]},{"cases":[case,case]}):
        with pytest.raises(ValueError):regression_cases(invalid,expected)
