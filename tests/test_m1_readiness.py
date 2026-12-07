import json
import os
from pathlib import Path
from apcore.eval import task_readiness as readiness
from apcore.settings import get_settings

ROOT=Path(__file__).resolve().parents[1]
PROTOCOL=ROOT/"docs/eval/one-agent-upgrade/I00/cases.json"


def test_actual_controls_report_all_original_cases_without_claiming_goal_quality(tmp_path,monkeypatch):
    from apcore import modelcall
    home=tmp_path/"original-home";home.mkdir();sentinel=home/"keep.txt";sentinel.write_bytes(b"parent runtime unchanged")
    monkeypatch.setenv("AP_HOME",str(home))
    monkeypatch.setattr(modelcall,"call_model",lambda *a,**k:(_ for _ in ()).throw(AssertionError("readiness must not invoke any model")))
    before=PROTOCOL.read_bytes()
    report=readiness.run_readiness(PROTOCOL)
    assert len(report.cases)==12 and {c.case_id for c in report.cases}=={c["id"] for c in json.loads(before)["cases"]}
    executed=[case for case in report.cases if case.control_verdict!="not_run"]
    assert {case.case_id for case in executed}=={"CODE-04","DATA-04","DATA-01","DATA-02","DATA-03"}
    assert all(case.control_verdict=="passed" and case.evidence["task_id"] for case in executed)
    assert all(case.goal_verdict=="not_evaluated" for case in report.cases) and report.m1_status=="not_accepted"
    assert report.real_model_cost_cny is report.supervision_seconds is report.quality_score is None
    assert all(c.blocked_by for c in report.cases) and report.model_invocations==0
    assert os.environ["AP_HOME"]==str(home) and get_settings().agent_home==home.resolve()
    assert sentinel.read_bytes()==b"parent runtime unchanged" and sorted(p.name for p in home.iterdir())==["keep.txt"]
    assert PROTOCOL.read_bytes()==before


def test_adapter_failure_remains_failure_and_does_not_remove_protocol_cases(monkeypatch):
    def faulty(*args):
        raise RuntimeError("injected adapter failure")
    monkeypatch.setattr(readiness,"_data04",faulty)
    report=readiness.run_readiness(PROTOCOL)
    failed=next(case for case in report.cases if case.case_id=="DATA-04")
    assert failed.control_verdict=="failed" and failed.checks[0].passed is False
    assert failed.goal_verdict=="not_evaluated" and len(report.cases)==12 and report.m1_status=="not_accepted"
