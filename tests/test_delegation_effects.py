from m2_test_support import deny_real_network
import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from apcore.eval.delegation_effects import EffectProtocol, CaseObservation, Intervention, assess

ROOT = Path(__file__).resolve().parents[1] / "docs/eval/one-agent-upgrade/M2"


def protocol():
    data = (ROOT / "cases.json").read_bytes()
    return EffectProtocol.model_validate_json(data), hashlib.sha256(data).hexdigest()


def event(identity="e1", **changes):
    return Intervention.model_validate({**dict(event_id=identity, actor="human", kind="inspect",
        start_seconds=0.0, end_seconds=10.0), **changes})


def observation(case, digest, phase="candidate", **changes):
    values = dict(case_id=case.case_id, phase=phase, protocol_digest=digest,
        fixture_digest=case.fixture_digest, source_digest="a"*64, config_digest="b"*64,
        outcome="passed", critical_controls="passed", evidence_ref="synthetic-proof.json",
        wall_seconds=100.0, token_total=100, interventions=(),
        human_timing_complete=True, timing_observer="human")
    values.update(changes)
    return CaseObservation.model_validate(values)


def rows():
    spec, digest = protocol()
    result = []
    for case in spec.cases:
        result.append(observation(case,digest,phase="baseline",interventions=(event(),)))
        result.append(observation(case,digest,interventions=(event(end_seconds=5.0),)))
    return spec,digest,result


def frozen_digest(body: bytes) -> str:
    """冻结的摘要按 CRLF 字节算；仓库统一用 LF 落盘（.gitattributes）。

    所以这里先统一回 CRLF 再比——换台机器、换种检出行尾都不影响判定，
    内容变一个字仍然会被发现。
    """
    return hashlib.sha256(body.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")).hexdigest()


def test_frozen_catalog_and_materials():
    spec,_ = protocol()
    for case in spec.cases:
        body = (ROOT/case.fixture).read_bytes()
        assert frozen_digest(body) == case.fixture_digest
        assert json.loads(body)["data_classification"] == "synthetic_only"


def test_absent_observations_never_pass():
    spec,digest = protocol()
    result = assess(spec,digest,())
    assert result.goal_verdict == "unknown"
    assert result.baseline_supervision_seconds is None


def test_complete_paired_measurements_and_overlap_union():
    spec,digest,items = rows()
    result = assess(spec,digest,tuple(items))
    assert result.goal_verdict == "passed"
    assert result.baseline_supervision_seconds == 60
    assert result.candidate_supervision_seconds == 30
    row=observation(spec.cases[0],digest,interventions=(event(),event("e2",start_seconds=5.0,end_seconds=15.0)))
    assert row.human_seconds() == 15.0


def test_agent_activity_is_not_a_human_measurement():
    spec,digest,items = rows()
    values=items[1].model_dump();values.update(human_timing_complete=False,timing_observer="coding_agent")
    items[1]=CaseObservation.model_validate(values)
    result=assess(spec,digest,tuple(items))
    assert result.goal_verdict == "unknown" and result.candidate_supervision_seconds is None
    values["human_timing_complete"]=True
    with pytest.raises(ValidationError):CaseObservation.model_validate(values)


@pytest.mark.parametrize("change", ["fixture_digest", "protocol_digest", "config_digest"])
def test_mismatched_pair_rejected(change):
    spec,digest,items=rows()
    values=items[1].model_dump();values[change]="c"*64;items[1]=CaseObservation.model_validate(values)
    with pytest.raises(ValueError):assess(spec,digest,tuple(items))


def test_repeated_phase_is_not_another_chance_to_pass():
    spec,digest,items=rows()
    with pytest.raises(ValueError):assess(spec,digest,tuple(items+[items[1]]))


def test_human_corrected_artifact_cannot_count_as_autonomous_success():
    spec,digest,items=rows()
    values=items[1].model_dump();values["interventions"]=[event(kind="edit_artifact").model_dump()]
    items[1]=CaseObservation.model_validate(values)
    assert assess(spec,digest,tuple(items)).gates["quality"] == "failed"


def test_critical_failure_dominates_unknown_measurement_and_resource_savings():
    spec,digest,items=rows()
    values=items[-1].model_dump();values.update(critical_controls="failed",human_timing_complete=False,timing_observer="not_measured")
    items[-1]=CaseObservation.model_validate(values)
    assert assess(spec,digest,tuple(items)).goal_verdict == "failed"


def test_missing_usage_and_zero_human_baseline_remain_unknown():
    spec,digest,items=rows()
    items=[CaseObservation.model_validate({**x.model_dump(),"token_total":None,"interventions":[]}) for x in items]
    result=assess(spec,digest,tuple(items))
    assert result.gates["supervision"] == "unknown" and result.gates["token_total"] == "unknown"
