"""MAEF 适配层回归集：拼命令、分类结果、纪律不许弱化。

这里跑的是**离线假 MAEF 替身**——不装 MAEF、不花钱也能把适配层的代码路径验完。

要守住的东西：
- 退出码分类对：0/1/2/3 各归各位；
- **1 与 3 是合法结果**，不得触发重试；
- stderr 的噪音不当失败；
- 纪律不许弱化：一次尝试、resume 不消耗第二次、决定一次性消费、
  报告只读、读不到报告 ≠ 通过；
- 原话与口径是**两份来源**，prepare 之后仍可分辨。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from apcore.adapters.maef import (
    EXIT_INVALID,
    EXIT_NOT_FINISHED,
    EXIT_OK,
    EXIT_REFUSED,
    FakeMaef,
    MaefClient,
    MaefError,
)
from apcore.adapters.maef.client import (
    OUTCOME_ERROR,
    OUTCOME_INVALID,
    OUTCOME_NOT_FINISHED,
    OUTCOME_OK,
    OUTCOME_REFUSED,
    _classify,
    _parse_stdout,
)


@pytest.fixture
def materials(tmp_path):
    """一份原话 + 一份口径（两个文件，这是需求保真的落点）。"""
    request = tmp_path / "request.md"
    request.write_text("把登录页的按钮颜色改成品牌色，并补一条回归测试。", encoding="utf-8")
    spec = tmp_path / "spec.md"
    spec.write_text(
        "# 管理口径\n"
        "【补齐】登录页路径：src/web/login.tsx（依据：项目目录结构）\n"
        "【补齐】验收条件：按钮主色等于品牌色变量 --brand-primary（依据：设计规范）\n",
        encoding="utf-8",
    )
    approval = tmp_path / "approval.json"
    approval.write_text(json.dumps({"approved": True}), encoding="utf-8")
    return request, spec, approval


def test_exit_codes_are_classified():
    assert _classify(EXIT_OK, {}) == OUTCOME_OK
    assert _classify(EXIT_NOT_FINISHED, {}) == OUTCOME_NOT_FINISHED
    assert _classify(EXIT_INVALID, {}) == OUTCOME_INVALID
    assert _classify(EXIT_REFUSED, {}) == OUTCOME_REFUSED
    assert _classify(9, {}) == OUTCOME_ERROR


def test_not_finished_and_refused_are_legal_results():
    """1 与 3 都是合法结果：要如实呈报，不能当成"要重试"。"""
    assert _classify(EXIT_NOT_FINISHED, {}) in ("not_finished", "refused")
    assert _classify(EXIT_REFUSED, {}) == OUTCOME_REFUSED


def test_stdout_json_is_parsed():
    assert _parse_stdout('{"ok": true, "run_id": "r1"}')["run_id"] == "r1"
    # 不是 JSON 时不当作失败——MAEF 有些命令给文本渲染
    assert _parse_stdout("plain text")["text"] == "plain text"
    assert _parse_stdout("") == {}


def test_stderr_noise_is_ignored():
    """stderr 上的 Node 实验性警告不是失败信号。"""

    class _T:
        def run(self, argv, timeout):
            return EXIT_OK, '{"ok": true}', "ExperimentalWarning: SQLite is experimental"

    client = MaefClient(transport=_T())
    result = client.call("work-loop", "plan")
    assert result.ok
    assert "ExperimentalWarning" in result.stderr


def test_missing_cli_path_is_an_explicit_error():
    """没配 CLI 路径要明确报错，不能静默失败。"""
    from apcore.adapters.maef.client import ProcessTransport

    transport = ProcessTransport(cli_path="")
    with pytest.raises(MaefError) as exc:
        transport.run(["work-loop", "plan"], 1.0)
    assert "AP_MAEF_CLI" in str(exc.value)


def test_timeout_is_an_error_not_a_silent_pass():
    """超时要明确报出来——但**不重试**。"""

    class _Timeout:
        def run(self, argv, timeout):
            raise MaefError("MAEF 调用超时（1 秒）")

    client = MaefClient(transport=_Timeout())
    with pytest.raises(MaefError):
        client.call("work-loop", "run")


def test_client_never_retries():
    """同一个入口只调一次——重发等于把一次尝试变成两次。"""
    calls: list[list[str]] = []

    class _Counting:
        def run(self, argv, timeout):
            calls.append(list(argv))
            return EXIT_REFUSED, '{"ok": false, "reason": "拒绝"}', ""

    client = MaefClient(transport=_Counting())
    result = client.run(spec_file="s.md", approval_file="a.json")
    assert result.refused
    assert len(calls) == 1, f"调了 {len(calls)} 次，不该重试"


def test_fake_runs_a_full_round(materials):
    """替身上跑通一轮：prepare → plan → run → report → 门禁。"""
    request, spec, approval = materials
    fake = FakeMaef()

    p = fake.prepare(spec_file=spec, request_file=request)
    assert p.ok, p.reason
    assert p.data["package_digest"]

    pl = fake.plan(spec_file=spec, approval_file=approval)
    assert pl.ok
    assert pl.data["attempt_ledger"]["used"] == 0, "plan 之前不该已经用掉尝试"

    r = fake.run(spec_file=spec, approval_file=approval)
    assert r.ok, r.reason
    run_id = r.data["run_id"]

    rep = fake.report(spec_file=spec)
    assert rep.ok
    assert rep.data["run_id"] == run_id

    gate = fake.build_gate(project=tmp_project(), run_id=run_id)
    assert gate.ok, gate.reason
    assert gate.data["failed_gates"] == []


def tmp_project() -> Path:
    return Path(".")


def test_request_and_spec_stay_two_sources(materials):
    """需求保真：原话与口径冻结后仍是两份来源，可分辨。"""
    request, spec, _ = materials
    fake = FakeMaef()
    result = fake.prepare(spec_file=spec, request_file=request)
    assert result.ok
    frozen = fake.frozen_materials()
    key = result.data["package_digest"]
    assert key in frozen
    assert frozen[key]["request"] == request.read_text(encoding="utf-8")
    assert frozen[key]["spec"] == spec.read_text(encoding="utf-8")
    # 原话没有被改写
    assert "把登录页的按钮颜色改成品牌色" in frozen[key]["request"]
    # 补齐在另一个文件里，且标注了
    assert "【补齐】" in frozen[key]["spec"]


def test_one_attempt_per_round(materials):
    """同一轮次只有一次尝试——第二次被拒。"""
    request, spec, approval = materials
    fake = FakeMaef()
    fake.prepare(spec_file=spec, request_file=request)
    first = fake.run(spec_file=spec, approval_file=approval)
    assert first.ok
    second = fake.run(spec_file=spec, approval_file=approval)
    assert second.refused, "第二次竟然跑成了"
    assert "尝试" in second.reason


def test_resume_does_not_consume_a_second_attempt(materials):
    """resume 不消耗第二次尝试，但必须带主人的话。"""
    request, spec, approval = materials
    fake = FakeMaef()
    fake.prepare(spec_file=spec, request_file=request)
    fake.run(spec_file=spec, approval_file=approval)

    # 没带主人的话：本地就拦下，请求根本没发出去
    no_note = fake.resume(spec_file=spec, approval_file=approval, note="")
    assert no_note.outcome == OUTCOME_INVALID, "没带主人的话竟然发出去了"
    assert not no_note.called, "没带主人的话竟然真的调了 MAEF"

    ok = fake.resume(spec_file=spec, approval_file=approval, note="先改颜色，测试后补")
    assert ok.ok, ok.reason
    assert ok.data["mode"] == "resume"
    # 尝试仍然只有一次
    again = fake.run(spec_file=spec, approval_file=approval)
    assert again.refused, "resume 之后竟然还能再跑一次"


def test_decision_is_consumed_once(materials):
    """决定一次性消费：同一决定第二次被拒。"""
    request, spec, _ = materials
    fake = FakeMaef()
    fake.prepare(spec_file=spec, request_file=request)
    first = fake.build_control_resume(spec_file=spec, decision="decision-1")
    assert first.ok
    second = fake.build_control_resume(spec_file=spec, decision="decision-1")
    assert second.refused, "决定竟然被消费了两次"


def test_report_is_read_only(materials):
    """报告只读：读报告不重新计数、不重新判定。"""
    request, spec, approval = materials
    fake = FakeMaef()
    fake.prepare(spec_file=spec, request_file=request)
    fake.run(spec_file=spec, approval_file=approval)
    first = fake.report(spec_file=spec)
    second = fake.report(spec_file=spec)
    assert first.data["attempt_used"] == second.data["attempt_used"] == True
    assert first.data["resumes"] == second.data["resumes"], "读报告改动了状态"


def test_missing_report_is_not_a_pass(materials):
    """读不到报告 ≠ 通过。"""
    request, spec, _ = materials
    fake = FakeMaef()
    fake.prepare(spec_file=spec, request_file=request)
    gate = fake.build_gate(project=Path("."), run_id="run-nope")
    assert gate.refused, "读不到报告竟然判通过了"
    assert "读不到" in gate.reason


def test_decision_draft_never_overwrites(materials, tmp_path):
    """决定草案绝不覆盖已存在的文件。"""
    request, spec, _ = materials
    fake = FakeMaef()
    fake.prepare(spec_file=spec, request_file=request)
    out = tmp_path / "decision.json"
    out.write_text("原内容", encoding="utf-8")
    result = fake.build_control_decision_draft(spec_file=spec, out_file=out)
    assert result.refused
    assert out.read_text(encoding="utf-8") == "原内容", "已存在的文件被覆盖了"


def test_refused_and_not_finished_are_reported_as_is(materials):
    """被拒与没跑完如实呈报——不重试、不新建轮次。"""
    request, spec, approval = materials
    fake = FakeMaef(refuse_next="run")
    fake.prepare(spec_file=spec, request_file=request)
    refused = fake.run(spec_file=spec, approval_file=approval)
    assert refused.refused
    assert refused.legal, "被拒是合法结果"
    assert "演练" in refused.reason

    fake2 = FakeMaef(fail_next="run")
    fake2.prepare(spec_file=spec, request_file=request)
    not_finished = fake2.run(spec_file=spec, approval_file=approval)
    assert not_finished.outcome == OUTCOME_NOT_FINISHED
    assert not_finished.legal, "没跑完是合法结果"


def test_result_as_dict_is_readable(materials):
    request, spec, approval = materials
    fake = FakeMaef()
    fake.prepare(spec_file=spec, request_file=request)
    result = fake.run(spec_file=spec, approval_file=approval)
    data = result.as_dict()
    assert data["ok"] is True
    assert data["outcome"] == "ok"
    assert "reason" in data and data["reason"]


def test_core_does_not_import_the_adapter():
    """核心不认识领域：核心模块不得 import 适配层。

    反向依赖会把领域概念漏进核心，泛化就变成口号。
    """
    from apcore.core_boundary import offenders

    bad = offenders()
    assert not bad, "核心运行时里有对适配层的依赖：" + "; ".join(bad)


def test_core_boundary_covers_the_runtime_not_the_seams():
    """边界检查看的是核心运行时，不是接缝面。

    CLI / HTTP / 控制台 / 自检本来就要把各领域能力露给人看，
    它们 import 适配层是对的——但核心运行时不能。
    """
    from apcore.core_boundary import core_runtime_files

    names = {p.name for p in core_runtime_files()}
    assert "graph.py" in names, "核心运行时清单漏了主图"
    assert "service.py" in names, "核心运行时清单漏了服务层"
    assert "cli.py" not in names, "CLI 是接缝面，不该被当成核心运行时"
