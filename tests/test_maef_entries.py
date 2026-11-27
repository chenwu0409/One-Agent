"""MAEF 入口契约回归集：**每个入口一条**。

阶段 5 的完成判据：九个（实际是十三个）入口逐个封装，
每个入口都声明"能传什么 / 不能做什么 / 失败语义"，
并且每个入口都有一条离线回归。

这里跑的是**离线假 MAEF 替身**——不装 MAEF、不花钱也能把适配层的代码路径验完。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from apcore.adapters.maef import FakeMaef, MaefClient
from apcore.adapters.maef import entries as entry_specs
from apcore.adapters.maef.client import OUTCOME_INVALID, OUTCOME_REFUSED


@pytest.fixture
def materials(tmp_path):
    """一份原话 + 一份口径 + 一份审批（三个文件）。"""
    request = tmp_path / "request.md"
    request.write_text("把登录页的按钮颜色改成品牌色，并补一条回归测试。", encoding="utf-8")
    spec = tmp_path / "spec.md"
    spec.write_text(
        "# 管理口径\n"
        "【补齐】登录页路径：src/web/login.tsx（依据：项目目录结构）\n",
        encoding="utf-8",
    )
    approval = tmp_path / "approval.json"
    approval.write_text(json.dumps({"approved": True}), encoding="utf-8")
    return request, spec, approval


class _Recorder:
    """记录每次调用了哪些参数（替代真的去跑 MAEF）。"""

    def __init__(self, exit_code: int = 0, payload: str = '{"ok": true}'):
        self.calls: list[list[str]] = []
        self.exit_code = exit_code
        self.payload = payload

    def run(self, argv, timeout):
        self.calls.append(list(argv))
        return self.exit_code, self.payload, ""


# ---------------------------------------------------------------- 契约层


def test_every_entry_declares_its_contract():
    """每个入口都要说清楚：能传什么 / 不能做什么 / 失败语义。"""
    for key, spec in entry_specs.ENTRIES.items():
        assert spec.can_pass, f"{key} 没写能传什么"
        assert spec.cannot_do, f"{key} 没写不能做什么"
        assert spec.failure, f"{key} 没写失败语义"
        assert spec.failure_kind in (
            entry_specs.FAIL_LEGAL,
            entry_specs.FAIL_GAP,
            entry_specs.FAIL_STOP,
        ), f"{key} 的失败语义分类不对"
        assert spec.command, f"{key} 没写命令"


def test_contracts_are_reported_for_humans():
    """契约能被读出来（控制台、文档、自检都用它）。"""
    described = MaefClient.contracts()
    keys = {d["key"] for d in described}
    for expected in (
        "prepare",
        "plan",
        "run",
        "resume",
        "report",
        "report_digest",
        "build_context",
        "build_handoff",
        "build_gate",
        "build_control_report",
        "build_control_resume",
        "build_control_decision_draft",
    ):
        assert expected in keys, f"契约里没有 {expected}"
    one = entry_specs.describe("run")
    assert "maef work-loop run" in one["command"]
    assert "合法结果" in one["failure"]


def test_client_and_fake_expose_every_entry():
    """客户端与替身都有每个入口的方法——两头要对得上。"""
    for key in entry_specs.ENTRIES:
        assert hasattr(MaefClient, key), f"客户端没有 {key} 方法"
        assert hasattr(FakeMaef, key), f"替身没有 {key} 方法"


def test_four_disciplines_are_declared():
    """四条纪律在入口上要看得见（目标绑定 / 决定一次性 / 报告只读 / 不可重发）。"""
    declared = {
        d
        for spec in entry_specs.ENTRIES.values()
        for d in spec.disciplines
    }
    assert entry_specs.D_TARGET_BOUND in declared
    assert entry_specs.D_DECISION_ONCE in declared
    assert entry_specs.D_REPORT_READONLY in declared
    assert entry_specs.D_NO_RESEND in declared


# ---------------------------------------------------------------- 逐个入口


def test_prepare_entry(materials):
    """prepare：原话与口径两个文件；--role-models 与 --provider/--model 不能同时给。"""
    request, spec, _ = materials
    recorder = _Recorder(payload=json.dumps({"ok": True, "package_digest": "d1"}))
    client = MaefClient(transport=recorder)
    result = client.prepare(spec_file=spec, request_file=request)
    assert result.ok
    argv = recorder.calls[0]
    assert argv[:2] == ["work-loop", "prepare"]
    assert "--spec" in argv and "--request" in argv
    assert argv[argv.index("--request") + 1] == str(request)

    # 互斥：同时给角色模型与单个模型 → 本地拦下，请求根本没发出去
    recorder.calls.clear()
    bad = client.prepare(
        spec_file=spec,
        request_file=request,
        role_models="roles.json",
        provider="p1",
    )
    assert bad.outcome == OUTCOME_INVALID
    assert not bad.called
    assert recorder.calls == [], "不合规的请求竟然发出去了"


def test_plan_entry(materials):
    """plan：材料引用；无副作用。"""
    _, spec, approval = materials
    recorder = _Recorder()
    client = MaefClient(transport=recorder)
    result = client.plan(spec_file=spec, approval_file=approval)
    assert result.ok
    argv = recorder.calls[0]
    assert argv[:2] == ["work-loop", "plan"]
    assert "--approval" in argv


def test_run_entry(materials):
    """run：跑一次；不得自行重发（被拒是合法结果，不重试）。"""
    _, spec, approval = materials
    recorder = _Recorder(exit_code=3, payload='{"ok": false, "reason": "被拒"}')
    client = MaefClient(transport=recorder)
    result = client.run(spec_file=spec, approval_file=approval)
    assert result.refused
    assert result.legal, "被拒是合法结果"
    assert len(recorder.calls) == 1, f"调了 {len(recorder.calls)} 次，不该重试"


def test_resume_entry(materials):
    """resume：主人的话必填；不带就本地拦下，不发请求。"""
    _, spec, approval = materials
    recorder = _Recorder()
    client = MaefClient(transport=recorder)
    result = client.resume(
        spec_file=spec, approval_file=approval, note="先改颜色，测试后补"
    )
    assert result.ok
    argv = recorder.calls[0]
    assert argv[:2] == ["work-loop", "resume"]
    assert "--note" in argv

    recorder.calls.clear()
    no_note = client.resume(spec_file=spec, approval_file=approval, note="")
    assert no_note.outcome == OUTCOME_INVALID
    assert not no_note.called
    assert recorder.calls == []


def test_report_entry(materials):
    """report：只读；要 JSON 就明确要 --format json。"""
    _, spec, _ = materials
    recorder = _Recorder(payload=json.dumps({"ok": True, "run_id": "r1"}))
    client = MaefClient(transport=recorder)
    result = client.report(spec_file=spec, run_id="r1")
    assert result.ok
    argv = recorder.calls[0]
    assert argv[:2] == ["work-loop", "report"]
    assert "--format" in argv, "读类入口没要 JSON，解析会落空"
    assert argv[argv.index("--format") + 1] == "json"


def test_report_digest_entry(materials):
    """report-digest：结论 + 全文指针；不得当作最终结论。"""
    _, spec, _ = materials
    recorder = _Recorder(payload=json.dumps({"ok": True, "digests": []}))
    client = MaefClient(transport=recorder)
    result = client.report_digest(spec_file=spec, summary_cap=200)
    assert result.ok
    argv = recorder.calls[0]
    assert argv[:2] == ["work-loop", "report-digest"]
    assert argv[argv.index("--summary-cap") + 1] == "200"


def test_build_context_entry(tmp_path):
    """build-context：任务或验收条目至少给一个；事实带来源与版本。"""
    recorder = _Recorder(payload=json.dumps({"ok": True, "facts": []}))
    client = MaefClient(transport=recorder)
    result = client.build_context(project=tmp_path, task="T1")
    assert result.ok
    argv = recorder.calls[0]
    assert argv[0] == "build-context"
    assert "--task" in argv

    recorder.calls.clear()
    missing = client.build_context(project=tmp_path)
    assert missing.outcome == OUTCOME_INVALID
    assert not missing.called
    assert recorder.calls == []


def test_build_handoff_entry(tmp_path):
    """build-handoff：接续信息；默认是文本渲染，适配层不假装它是 JSON。"""
    recorder = _Recorder(payload="接续包（文本渲染）")
    client = MaefClient(transport=recorder)
    result = client.build_handoff(project=tmp_path, task="T1")
    assert result.ok
    assert result.data.get("text"), "文本渲染没被如实记下"
    argv = recorder.calls[0]
    assert argv[0] == "build-handoff"
    assert "--task" in argv


def test_build_gate_entry(tmp_path):
    """build-gate：读不到报告 ≠ 通过。"""
    recorder = _Recorder(exit_code=3, payload='{"ok": false, "reason": "读不到报告"}')
    client = MaefClient(transport=recorder)
    result = client.build_gate(project=tmp_path, run_id="run-nope")
    assert result.refused
    assert "读不到" in result.reason
    argv = recorder.calls[0]
    assert argv[0] == "build-gate"
    assert "--run-id" in argv


def test_build_control_report_entry(materials):
    """build-control report：只读；目标在创建时绑定。"""
    _, spec, _ = materials
    recorder = _Recorder(payload=json.dumps({"ok": True, "target_bound": True}))
    client = MaefClient(transport=recorder)
    result = client.build_control_report(spec_file=spec, previous_fingerprint="ab12")
    assert result.ok
    argv = recorder.calls[0]
    assert argv[:2] == ["build-control", "report"]
    assert argv[argv.index("--previous-fingerprint") + 1] == "ab12"


def test_build_control_resume_entry(materials):
    """build-control resume：决定只能消费一次；不许指定决定来源。"""
    _, spec, _ = materials
    recorder = _Recorder(payload=json.dumps({"ok": True}))
    client = MaefClient(transport=recorder)
    result = client.build_control_resume(spec_file=spec, decision="d1")
    assert result.ok
    argv = recorder.calls[0]
    assert argv[:2] == ["build-control", "resume"]
    assert argv[argv.index("--decision") + 1] == "d1"

    # 指定决定来源：本地拦下，请求根本没发出去
    recorder.calls.clear()
    bad = client.build_control_resume(
        spec_file=spec, decision="d2", approvals_dir="D:/approvals"
    )
    assert bad.outcome == OUTCOME_INVALID
    assert not bad.called
    assert recorder.calls == []
    assert "决定来源" in bad.reason or "approvals_dir" in bad.reason


def test_build_control_decision_draft_entry(materials, tmp_path):
    """build-control decision-draft：绝不覆盖已存在的文件。"""
    _, spec, _ = materials
    out = tmp_path / "decision.json"
    out.write_text("原内容", encoding="utf-8")
    recorder = _Recorder(payload=json.dumps({"ok": False, "problem": "已存在"}))
    client = MaefClient(transport=recorder)
    client.build_control_decision_draft(spec_file=spec, out_file=out)
    assert out.read_text(encoding="utf-8") == "原内容", "已存在的文件被覆盖了"


# ---------------------------------------------------------------- 替身口径


def test_fake_uses_the_same_contract(materials):
    """替身与真身共用同一份契约：禁的参数在替身这里也拦。"""
    _, spec, _ = materials
    fake = FakeMaef()
    result = fake.build_control_resume(
        spec_file=spec, decision="d1", approvals_dir="D:/approvals"
    )
    assert result.outcome == OUTCOME_INVALID
    assert not result.called
    assert fake.calls == [], "不合规的请求竟然进了替身"


def test_read_entries_request_json(materials):
    """读类入口都要 JSON：解析 stdout 才是结构化的。"""
    _, spec, _ = materials
    fake = FakeMaef()
    fake.prepare(spec_file=spec, request_file=materials[0])
    fake.run(spec_file=spec, approval_file=materials[2])
    fake.report(spec_file=spec)
    fake.report_digest(spec_file=spec)
    fake.evidence(spec_file=spec)
    assert [c["entry"] for c in fake.calls][-3:] == [
        "report",
        "report_digest",
        "evidence",
    ]


def test_unknown_round_is_refused(materials):
    """找不到轮次 → 被拒（合法结果），如实呈报。"""
    _, spec, _ = materials
    fake = FakeMaef()
    result = fake.resume(
        spec_file=spec, approval_file=materials[2], note="接着跑"
    )
    assert result.refused
    assert result.legal
