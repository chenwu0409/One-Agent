"""执行句柄与对账的回归集。

阶段 8 的完成判据：
- **句柄持久化**：轮次引用落盘，换进程还在；
- **超时先查原轮次**：超时/重启之后走原来那一轮，不新建轮次；
- **未知保留现场**：状态读不到就说未知，不判定成功也不判定失败；
- **只存引用**：台账里没有结论、没有报告正文。
"""
from __future__ import annotations

import pytest

from apcore.adapters.maef import FakeMaef
from apcore.adapters.maef.client import MaefClient
from apcore.adapters.maef.handles import (
    OBS_DONE,
    OBS_REFUSED,
    OBS_UNKNOWN,
    HandleLedger,
    Reconciler,
    record_run_result,
)


@pytest.fixture
def handles(tmp_path):
    return HandleLedger(path=tmp_path / "handles.json")


@pytest.fixture
def workdir(tmp_path):
    """一轮真实的替身材料（备料 → 冻结 → 批准）。

    替身按真实 MAEF 的契约校验：没冻结过材料的一轮跑不了，
    所以这里不能拿一份 Markdown 冒充轮次配置。
    """
    import maefenv
    from pathlib import Path

    fake = FakeMaef()
    info = maefenv.prepared(fake, tmp_path)
    d = tmp_path / "round"
    d.mkdir(parents=True, exist_ok=True)
    (d / "spec.md").write_text(
        Path(info["spec_file"]).read_text(encoding="utf-8"), encoding="utf-8"
    )
    (d / "approval.md").write_text(
        Path(info["approval_file"]).read_text(encoding="utf-8"), encoding="utf-8"
    )
    return d


# -- 句柄持久化 -----------------------------------------------------------


def test_handle_is_remembered(handles):
    """记住一个轮次引用。"""
    handle = handles.observe("round-1", run_id="run-abc", package_digest="pkg-1")
    assert handle.run_id == "run-abc"
    assert handle.package_digest == "pkg-1"


def test_handle_survives_a_new_process(handles):
    """句柄落盘：换进程还在。"""
    handles.observe("round-1", run_id="run-abc")
    reloaded = HandleLedger(path=handles.path)
    found = reloaded.get("round-1")
    assert found is not None
    assert found.run_id == "run-abc"


def test_handle_can_be_found_by_run_id(handles):
    """按 MAEF 的轮次号找得到句柄。"""
    handles.observe("round-1", run_id="run-abc")
    found = handles.find_by_run_id("run-abc")
    assert found is not None
    assert found.round_key == "round-1"


def test_unknown_round_has_no_handle(handles):
    """没有就是没有，不凭空造。"""
    assert handles.get("round-x") is None
    assert handles.find_by_run_id("run-x") is None


def test_handles_are_per_tenant(tmp_path, monkeypatch):
    """句柄按租户分开。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    try:
        a = HandleLedger.for_tenant("default")
        b = HandleLedger.for_tenant("other")
        a.observe("round-1", run_id="run-abc")
        assert a.get("round-1") is not None
        assert b.get("round-1") is None
    finally:
        get_settings.cache_clear()


# -- 超时先查原轮次 -------------------------------------------------------


def test_timeout_goes_back_to_the_same_round(handles, workdir):
    """超时之后：先查原轮次，不新建轮次。"""
    fake = FakeMaef()
    reconciler = Reconciler(fake, handles)

    # 先跑一次，拿到轮次号
    run_result = fake.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert run_result.ok
    run_id = run_result.data["run_id"]
    handles.observe("round-1", run_id=run_id, package_digest="pkg-1")

    plan = reconciler.resume_after_timeout("round-1")
    assert plan["action"] == "reconcile"
    assert plan["run_id"] == run_id
    assert plan["new_round"] is False, "超时不许新建轮次"

    result = reconciler.reconcile("round-1")
    assert result.ok
    assert result.data["observed_status"] == OBS_DONE


def test_timeout_does_not_start_a_new_round(handles, workdir):
    """超时之后 MAEF 不该被多调一次"发起"。"""
    fake = FakeMaef()
    reconciler = Reconciler(fake, handles)
    run_result = fake.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    handles.observe("round-1", run_id=run_result.data["run_id"])

    calls_before = len(fake.calls)
    reconciler.resume_after_timeout("round-1")
    reconciler.reconcile("round-1")
    # 对账只调 status（只读），不调 run / prepare
    entries = [c["entry"] for c in fake.calls[calls_before:]]
    assert entries == ["status"], f"对账不该发起新轮次，却调了：{entries}"


def test_no_handle_means_keep_the_scene(handles):
    """本地没有句柄：保留现场，不新建轮次。"""
    reconciler = Reconciler(FakeMaef(), handles)
    plan = reconciler.resume_after_timeout("round-unknown")
    assert plan["action"] == "keep"
    assert plan["new_round"] is False


def test_reconcile_without_handle_is_unknown(handles):
    """没有句柄就对不了账：如实说未知。"""
    reconciler = Reconciler(FakeMaef(), handles)
    result = reconciler.reconcile("round-unknown")
    assert result.data.get("unknown") is True
    assert result.data["known"] is False


def test_unreadable_status_is_unknown(handles):
    """状态读不到 → 未知，保留现场，不判定成败。"""
    fake = FakeMaef()
    reconciler = Reconciler(fake, handles)
    handles.observe("round-1", run_id="run-not-there")
    result = reconciler.reconcile("round-1")
    assert result.data.get("unknown") is True
    assert "保留现场" in result.data["reason"]
    # 台账里也记成未知
    assert handles.get("round-1").last_status == OBS_UNKNOWN


def test_reconcile_updates_the_ledger(handles, workdir):
    """对账结果记回台账（最后观察状态）。"""
    fake = FakeMaef()
    run_result = fake.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    handles.observe("round-1", run_id=run_result.data["run_id"])
    reconciler = Reconciler(fake, handles)
    result = reconciler.reconcile("round-1")
    assert result.ok
    assert handles.get("round-1").last_status == OBS_DONE


# -- 只存引用 -------------------------------------------------------------


def test_ledger_holds_no_conclusions(handles):
    """句柄台账里只有引用与状态，没有结论、没有报告正文。"""
    handles.observe(
        "round-1",
        run_id="run-abc",
        package_digest="pkg-1",
        evidence_path="ledger://run-abc/evidence",
    )
    raw = handles.get("round-1").as_dict()
    for banned in ("conclusion", "verdict", "summary", "report_text", "output"):
        assert banned not in raw
    assert raw["run_id"] == "run-abc"
    assert raw["evidence_path"] == "ledger://run-abc/evidence"


def test_record_run_result_only_records_refs(handles, workdir):
    """跑完只记引用与状态，不抄结论。"""
    fake = FakeMaef()
    result = fake.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    handle = record_run_result(handles, "round-1", result)
    assert handle.last_status == OBS_DONE
    assert handle.run_id == result.data["run_id"]
    assert "conclusion" not in handle.as_dict()


def test_failed_run_is_recorded_as_legal_result(handles, workdir):
    """失败也是合法结果：台账里如实记，不判定成功。"""
    fake = FakeMaef(refuse_next="run")
    result = fake.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    handle = record_run_result(handles, "round-1", result)
    assert handle.last_status == OBS_REFUSED


def test_reconciler_works_with_the_real_client(tmp_path):
    """真身客户端与替身共用同一套对账逻辑。"""
    seen: list[list[str]] = []

    class _Transport:
        def run(self, argv, timeout):
            seen.append(list(argv))
            return 0, '{"ok": true, "status": "running", "run_id": "run-1"}', ""

    client = MaefClient(transport=_Transport())
    handles = HandleLedger(path=tmp_path / "handles.json")
    handles.observe("round-1", run_id="run-1")
    reconciler = Reconciler(client, handles)
    result = reconciler.reconcile("round-1")
    assert result.ok
    assert result.data["observed_status"] == "running"
    assert len(seen) == 1
