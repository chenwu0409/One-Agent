"""决定一次性消费 + 失败不重试的回归集。

阶段 7 的完成判据：
- **决定只消费一次**：同一个决定第二次提 → 本地就拒，请求一个字节都不发；
- **键跟内容走**：改过内容的决定算新决定（跟 MAEF 同一口径）；
- **失败不重试**：失败/被拒/超时也是"发过了"，不许再发一次；
- **不新建轮次**：续跑走原轮次，不另起一轮；
- **只记"发过什么"**：台账里没有结论、没有审批。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from apcore.adapters.maef import FakeMaef
from apcore.adapters.maef.client import MaefClient
from apcore.adapters.maef.ledger import (
    DisciplineGuard,
    Ledger,
    content_key,
)


@pytest.fixture
def ledger(tmp_path):
    return Ledger(path=tmp_path / "ledger.json")


@pytest.fixture
def workdir(tmp_path):
    """一轮真实的替身材料（备料 → 冻结 → 批准）。

    替身按真实 MAEF 的契约校验：没有冻结过材料的一轮**跑不了**，
    所以这里不能拿一份 Markdown 冒充轮次配置。
    """
    import maefenv

    fake = FakeMaef()
    info = maefenv.prepared(fake, tmp_path)
    d = tmp_path / "round"
    d.mkdir(parents=True, exist_ok=True)
    # 冻结出来的轮次配置（JSON）原样放一份在这里
    (d / "spec.md").write_text(
        Path(info["spec_file"]).read_text(encoding="utf-8"), encoding="utf-8"
    )
    (d / "approval.md").write_text(
        Path(info["approval_file"]).read_text(encoding="utf-8"), encoding="utf-8"
    )
    return d


def _guard(tmp_path, client=None):
    return DisciplineGuard(client or FakeMaef(), Ledger(path=tmp_path / "ledger.json"))


# -- 决定一次性消费 --------------------------------------------------------


def test_same_decision_is_refused_the_second_time(ledger, workdir):
    """同一个决定只能消费一次。"""
    guard = DisciplineGuard(FakeMaef(), ledger)
    first = guard.build_control_resume(
        spec_file=workdir / "spec.md", decision="dec-001"
    )
    assert first.ok, first.reason

    second = guard.build_control_resume(
        spec_file=workdir / "spec.md", decision="dec-001"
    )
    assert second.refused
    assert not second.called, "第二次竟然真的发出去了"
    assert "已经消费过" in second.reason


def test_refused_second_time_does_not_call_maef(ledger, workdir):
    """第二次提决定：MAEF 一次都不该被调到。"""
    fake = FakeMaef()
    guard = DisciplineGuard(fake, ledger)
    guard.build_control_resume(spec_file=workdir / "spec.md", decision="dec-001")
    calls_before = len(fake.calls)
    guard.build_control_resume(spec_file=workdir / "spec.md", decision="dec-001")
    assert len(fake.calls) == calls_before


def test_ledger_survives_a_new_process(ledger, workdir, tmp_path):
    """决定已消费这件事要跨进程记住（台账落盘）。"""
    guard = DisciplineGuard(FakeMaef(), ledger)
    guard.build_control_resume(spec_file=workdir / "spec.md", decision="dec-002")

    reloaded = Ledger(path=ledger.path)
    assert reloaded.decision_consumed("dec-002")


def test_ledger_is_per_tenant(tmp_path, monkeypatch):
    """台账按租户分开：A 消费过的决定，B 还能用。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    try:
        a = Ledger.for_tenant("default")
        b = Ledger.for_tenant("other")
        a.consume_decision("dec-x")
        assert a.decision_consumed("dec-x")
        assert not b.decision_consumed("dec-x")
    finally:
        get_settings.cache_clear()


def test_decision_key_follows_content_not_filename(tmp_path):
    """键跟内容走：改过内容的决定算新决定。"""
    a = tmp_path / "dec.txt"
    a.write_text("原决定", encoding="utf-8")
    first = content_key(a)
    a.write_text("改过的决定", encoding="utf-8")
    assert content_key(a) != first


def test_changed_content_is_a_new_decision(ledger, workdir, tmp_path):
    """同名不同内容 → 不算消费过同一个决定。"""
    decision = tmp_path / "dec.txt"
    decision.write_text("原决定", encoding="utf-8")
    guard = DisciplineGuard(FakeMaef(), ledger)
    first = guard.build_control_resume(
        spec_file=workdir / "spec.md", decision=str(decision)
    )
    assert first.ok

    decision.write_text("改过的决定", encoding="utf-8")
    second = guard.build_control_resume(
        spec_file=workdir / "spec.md", decision=str(decision)
    )
    assert second.ok, second.reason


def test_local_refusal_is_not_a_consumption(ledger, workdir):
    """本地拦下的请求不算"消费"（根本没发出去）。"""
    fake = FakeMaef()
    guard = DisciplineGuard(fake, ledger)
    # 故意给个禁止的参数 → 本地就拒，没发出去
    result = guard.build_control_resume(
        spec_file=workdir / "spec.md",
        decision="dec-003",
        approvals_dir=tmp_path_like(),
    )
    assert not result.called
    assert not ledger.decision_consumed("dec-003")


def tmp_path_like():
    return "/tmp/not-allowed"


# -- 失败不重试 -----------------------------------------------------------


def test_second_run_is_refused(ledger, workdir):
    """一轮只发一次尝试：第二次本地就拒。"""
    fake = FakeMaef()
    guard = DisciplineGuard(fake, ledger)
    first = guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert first.ok

    second = guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert second.refused
    assert not second.called


def test_failed_run_is_not_retried(ledger, workdir):
    """失败也是"发过了"：不许重试，如实呈报。"""
    fake = FakeMaef(fail_next="run")
    guard = DisciplineGuard(fake, ledger)
    first = guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert first.outcome == "not_finished"
    assert first.legal, "失败是合法结果，要如实呈报"

    calls_before = len(fake.calls)
    second = guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert second.refused
    assert not second.called
    assert len(fake.calls) == calls_before, "竟然又发了一次"


def test_refused_run_is_not_retried(ledger, workdir):
    """被拒也是"发过了"：不许换个方式再打一次。"""
    fake = FakeMaef(refuse_next="run")
    guard = DisciplineGuard(fake, ledger)
    first = guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert first.refused
    second = guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert second.refused
    assert not second.called


def test_timeout_is_not_retried(ledger, workdir):
    """超时也是"发过了"：不重发（重发等于把一次尝试变成两次）。"""

    class _TimeoutClient:
        def __init__(self):
            self.calls = 0

        def run(self, **_kwargs):
            self.calls += 1
            from apcore.adapters.maef.client import (
                EXIT_NOT_FINISHED,
                OUTCOME_TIMEOUT,
                MaefResult,
            )

            return MaefResult(
                outcome=OUTCOME_TIMEOUT,
                exit_code=EXIT_NOT_FINISHED,
                data={"ok": False, "reason": "调用超时"},
            )

    client = _TimeoutClient()
    guard = DisciplineGuard(client, ledger)
    first = guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert first.outcome == "timeout"
    second = guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert second.refused
    assert not second.called
    assert client.calls == 1


def test_resume_goes_to_the_same_round(ledger, workdir):
    """续跑走原轮次：不新建轮次。"""
    fake = FakeMaef()
    guard = DisciplineGuard(fake, ledger)
    first = guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert first.ok
    result = guard.resume(
        spec_file=workdir / "spec.md",
        approval_file=workdir / "approval.md",
        note="继续做完",
    )
    assert result.ok
    assert result.data["mode"] == "resume"
    # 续跑没有另起一轮：还是同一个轮次号
    assert result.data["run_id"] == first.data["run_id"]


def test_resume_without_the_owners_words_is_refused(ledger, workdir):
    """续跑必须带主人的话——不带就本地拒（不发请求）。"""
    fake = FakeMaef()
    guard = DisciplineGuard(fake, ledger)
    result = guard.resume(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md", note=""
    )
    assert not result.called
    assert fake.calls == []


# -- 台账只记"发过什么" ---------------------------------------------------


def test_ledger_holds_no_conclusions(ledger, workdir):
    """台账里只有引用与摘要，没有结论、没有审批。"""
    guard = DisciplineGuard(FakeMaef(), ledger)
    guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    guard.build_control_resume(spec_file=workdir / "spec.md", decision="dec-010")
    snapshot = ledger.snapshot()
    assert snapshot["decisions_consumed"] == 1
    assert snapshot["attempts"] == 1
    for record in snapshot["records"]:
        assert set(record) <= {"kind", "key", "ref", "round", "note", "entry", "outcome", "detail"}
        for banned in ("conclusion", "verdict", "approved", "summary", "result"):
            assert banned not in record


def test_ledger_write_failure_does_not_crash_the_call(ledger, workdir, monkeypatch):
    """台账写不下去：调用本身的结果照实呈报，不崩。"""
    guard = DisciplineGuard(FakeMaef(), ledger)

    def _boom(*_a, **_k):
        from apcore.adapters.maef.ledger import LedgerError

        raise LedgerError("台账写不下去")

    monkeypatch.setattr(ledger, "_save", _boom)
    result = guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert result.ok, "台账写不下去不该把业务结果也吃掉"


# -- 真身客户端也走同一道护栏 ---------------------------------------------


def test_guard_works_with_the_real_client(tmp_path, workdir):
    """真身客户端与替身共用同一道护栏（这里只验参数拼装没坏）。"""
    from apcore.adapters.maef.client import MaefTransport

    seen: list[list[str]] = []

    class _Transport:
        def run(self, argv, timeout):
            seen.append(list(argv))
            return 0, '{"ok": true, "run_id": "run-1"}', ""

    client = MaefClient(transport=_Transport())
    guard = DisciplineGuard(client, Ledger(path=tmp_path / "ledger.json"))
    first = guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert first.ok
    second = guard.run(
        spec_file=workdir / "spec.md", approval_file=workdir / "approval.md"
    )
    assert second.refused
    assert len(seen) == 1, "真身也不该被调第二次"
