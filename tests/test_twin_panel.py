"""数字分身面板的回归：网页上发起的轮次要真能走完批准这一关。

背景（真实发生过的事）：网页上「批准」「续跑」两个按钮点了没反应——
它们用的是 `window.prompt`，而有些浏览器环境根本不提供 prompt()，
按钮静默失败，看起来像"这一格坏了"。

还有一处更深的：MAEF 的批准检查要求**批准记录带上这一轮列出的风险**。
原来这一层压根没把风险清单传下去，于是网页上发起的轮次永远过不了这一关
（MAEF 报 MAEFRUN-APR-003），而界面只把英文原文透出来，主人看不懂。

所以这里守住四件事：

1. 页面里不再有 `window.prompt`（批准与续跑都有页面内的输入框）；
2. 页面能收"本轮接受的风险"并随发起请求发出去；
3. 轮次输入缺风险清单时**如实报缺**（不拿占位值凑）；
4. 批准记录带上的是**这一轮列出的风险**（读冻结下来的轮次配置，不另存一份）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from apcore.adapters.maef import offline_env
from apcore.adapters.maef.portal import MaefPortal, MaefSubmitRequest
from apcore.adapters.maef.roundinputs import RoundInputs

CONSOLE_HTML = Path(__file__).resolve().parents[1] / "src" / "apcore" / "static" / "console.html"


def _console() -> str:
    return CONSOLE_HTML.read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# 1. 页面里不再用原生对话框
# --------------------------------------------------------------------------


def test_console_does_not_use_window_prompt():
    """批准/续跑不许再靠 window.prompt（有些环境直接不支持）。"""
    html = _console()
    assert "window.prompt" not in html, "页面里还有 window.prompt，按钮会点了没反应"
    assert re.search(r"\bprompt\s*\(", html) is None, "页面里还有裸 prompt(...) 调用"


def test_console_has_owner_words_fields():
    """页面里要有主人的原话文件与答案来源的输入框（批准用）。"""
    html = _console()
    assert 'id="twin-words-file"' in html
    assert 'id="twin-answer-source"' in html
    assert 'id="twin-resume-note"' in html


# --------------------------------------------------------------------------
# 2. 页面能收"本轮接受的风险"
# --------------------------------------------------------------------------


def test_console_has_accepted_risks_field():
    html = _console()
    assert 'id="twin-accepted-risks"' in html
    assert "accepted_risks" in html, "发起请求要带上风险清单"


# --------------------------------------------------------------------------
# 3. 缺风险清单时如实报缺
# --------------------------------------------------------------------------


def test_round_inputs_report_missing_accepted_risks():
    """风险清单是主人那边的事实：缺了要说得清楚缺什么。"""
    inputs = RoundInputs(
        profile="p.json",
        run_id="r1",
        project_dir=".",
        task_ref="T-1",
        provider="minimax",
        model="m",
        instance_port=1234,
        core_port=1235,
        native_binary="a.bin",
        instruction_file="a.md",
        choice_source="主人这次说的",
    )
    problems = inputs.validate()
    assert any("accepted_risks" in p for p in problems), problems

    inputs.accepted_risks = ["risk-a"]
    assert not any("accepted_risks" in p for p in inputs.validate()), inputs.validate()


# --------------------------------------------------------------------------
# 4. 批准记录带上这一轮列出的风险
# --------------------------------------------------------------------------


@pytest.fixture()
def portal(tmp_path, monkeypatch):
    """隔离实例：这一轮的数据落在临时目录里。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AP_MAEF_OFFLINE", "1")
    from apcore.settings import get_settings

    get_settings.cache_clear()
    offline_env.reset_fake_state()
    yield MaefPortal.for_tenant("default")
    get_settings.cache_clear()


def _submit(portal, root: Path, **extra):
    body = offline_env.submit_body(root, **extra)
    result = portal.submit(MaefSubmitRequest(**body))
    assert result.outcome == "ok", result.problems or result.reason
    return result


def test_approval_record_carries_round_risks(portal, tmp_path):
    """批准记录里的风险清单，要与这一轮列出的风险一致。"""
    root = tmp_path / "maef"
    root.mkdir()
    result = _submit(portal, root)

    words = offline_env.owner_words(root)
    approved = portal.approval(
        result.round_key,
        owner_words_file=str(words),
        answer_source="主人 2026-11-28 的当场批准",
    )
    assert approved.outcome == "ok", approved.problems or approved.reason

    approval_file = Path(approved.detail["approval_path"])
    record = json.loads(approval_file.read_text(encoding="utf-8"))
    assert record["accepted_risks"], "批准记录没带风险清单，MAEF 那一关过不去"

    # 批准记录里的风险，必须就是这一轮轮次配置里列出的那些（不能是另一份）
    handle = portal.handles.get(result.round_key)
    spec = json.loads(Path(handle.spec_path).read_text(encoding="utf-8"))
    assert record["accepted_risks"] == spec["accepted_risks"]
    assert record["accepted_risks"], "这一轮本来就没写风险，批准记录也不该有"


def test_approval_refuses_when_round_names_no_risks(portal, tmp_path):
    """这一轮没写明主人接受哪些风险时，如实拒（不编一份风险出来）。"""
    from apcore.adapters.maef.roundinputs import RoundInputError

    root = tmp_path / "maef"
    root.mkdir()
    body = offline_env.submit_body(root)
    body["accepted_risks"] = []
    with pytest.raises(RoundInputError) as exc:
        portal.submit(MaefSubmitRequest(**body))
    assert "accepted_risks" in str(exc.value), str(exc.value)


def test_refusal_details_reach_the_owner():
    """MAEF 拒一轮时给的是明细，门面要原样带到（不能只剩一句"被拒绝"）。"""
    from apcore.adapters.maef.client import MaefResult
    from apcore.adapters.maef.portal import MaefPortal

    result = MaefResult(
        outcome="refused",
        exit_code=3,
        data={
            "ok": False,
            "problems": [
                "the materials of the round are missing: plan.md",
                "an approved verification command writes into the verification root",
            ],
        },
    )
    problems = MaefPortal._action_problems(result)
    assert "the materials of the round are missing: plan.md" in problems
    assert "an approved verification command writes into the verification root" in problems
    assert "被拒绝" in problems  # 一句总结也不丢
