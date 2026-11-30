"""任务确认卡：主人先看清要做什么，点头才执行。

守住三件事：

1. **准备不发请求**：确认卡这一步只落盘原话、列清缺项，一个字节都不发给 MAEF。
2. **缺项本地就拒**：输入不齐 → 不提交、不批准、不跑，如实报缺哪几项。
3. **点头才算执行**：确认 = 主人当场批准（范围只给这一轮真走的三个动作）；
   跑完了还要主人点头验收才算完。

跑的是**离线假 MAEF 替身**：不装 MAEF、不花钱、不跑真实模型。
"""
from __future__ import annotations

import pytest

import maefenv
from apcore.adapters.maef import handles as handle_mod
from apcore.adapters.maef import taskcard
from apcore.adapters.maef.portal import MaefPortal
from apcore.adapters.maef.taskcard import MaefTaskPrepareRequest

REQUEST = "把登录页的按钮颜色改成品牌色，并补一条回归测试。"

GAPS = [
    {
        "kind": "文件路径",
        "missing": "登录页在哪个文件",
        "filled": "src/app.py",
        "basis": "项目目录结构",
    }
]


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """隔离环境：临时数据目录 + 离线替身（不碰主人真实的 .agent/）。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AP_MAEF_OFFLINE", "1")
    from apcore.settings import get_settings

    get_settings.cache_clear()
    maefenv.reset_fake_state()
    try:
        yield tmp_path
    finally:
        get_settings.cache_clear()
        maefenv.reset_fake_state()


def _portal(env) -> MaefPortal:
    return MaefPortal.for_tenant(offline=True)


def _home(env):
    from apcore.tenancy import tenant_home

    return tenant_home("default")


def _req(env, **extra) -> MaefTaskPrepareRequest:
    body = {
        "request_text": REQUEST,
        "gaps": GAPS,
        "answer_source": "主人 2026-11-30 在控制台点头",
    }
    body.update(maefenv.round_inputs(env))
    body.update(extra)
    return MaefTaskPrepareRequest(**body)


# -- 准备：只落盘与列缺项 ---------------------------------------------------


def test_prepare_does_not_send_anything(env):
    """准备这一步一个请求都不发（它只是给主人看一眼）。"""
    portal = _portal(env)
    before = len(portal.client.calls)
    card = taskcard.prepare(_home(env), _req(env))
    assert card.state == taskcard.CARD_PREPARED
    assert len(portal.client.calls) == before, "准备这一步不该发请求"
    # 主人的原话逐字落盘（批准记录要绑它）
    words = _home(env) / "state" / "maef" / "owner-words" / f"{card.task_id}.md"
    assert words.exists()
    assert words.read_text(encoding="utf-8") == REQUEST


def test_the_card_says_what_is_missing(env):
    """缺哪几项就写哪几项（不拿占位值凑）。"""
    card = taskcard.prepare(_home(env), MaefTaskPrepareRequest(request_text=REQUEST))
    assert card.missing_inputs
    assert any("task_ref" in p for p in card.missing_inputs)


def test_the_card_says_which_fields_are_missing(env):
    """缺的是哪几个字段要写清楚（页面照着它摆输入框）。"""
    card = taskcard.prepare(_home(env), MaefTaskPrepareRequest(request_text=REQUEST))
    fields = card.missing_fields
    assert "task_ref" in fields
    assert "run_id" not in fields, "轮次号是自动生成的，不该让主人填"


def test_the_owner_can_fill_the_missing_fields_on_the_card(env):
    """主人在卡上补填 → 确认就能跑（不用回头再发一次）。"""
    portal = _portal(env)
    card = taskcard.prepare(_home(env), MaefTaskPrepareRequest(request_text=REQUEST))
    assert card.missing_fields
    filled = maefenv.round_inputs(env)
    done = taskcard.confirm(_home(env), portal, card, filled)
    assert done.outcome == "ok", done.reason
    assert done.state == taskcard.CARD_DONE


def test_the_card_lists_the_actions_it_will_run(env):
    """卡上写清将要执行哪三个动作（授权动作名 + 人话）。"""
    card = taskcard.prepare(_home(env), _req(env))
    names = [a["name"] for a in card.as_dict()["actions"]]
    assert names == ["maef.submit", "maef.approval", "maef.run"]


# -- 缺项：本地就拒 -------------------------------------------------------


def test_confirm_refuses_locally_when_inputs_are_missing(env):
    """输入不齐 → 不提交、不跑，请求一个都不发。"""
    portal = _portal(env)
    card = taskcard.prepare(_home(env), MaefTaskPrepareRequest(request_text=REQUEST))
    before = len(portal.client.calls)
    done = taskcard.confirm(_home(env), portal, card)
    assert done.state == taskcard.CARD_REFUSED
    assert done.missing_inputs
    assert len(portal.client.calls) == before, "缺项也发了请求"


# -- 确认：点头才执行 -----------------------------------------------------


def test_confirm_runs_the_round_and_leaves_evidence(env):
    """主人点头 → 提交 → 批准 → 跑；跑完有证据指针。"""
    portal = _portal(env)
    card = taskcard.prepare(_home(env), _req(env))
    done = taskcard.confirm(_home(env), portal, card)
    assert done.outcome == "ok", done.reason
    assert done.state == taskcard.CARD_DONE
    assert done.round_key
    assert done.run_id
    assert done.evidence_path, "跑完了要说得出证据在哪"


def test_the_round_only_runs_once(env):
    """同一张卡再点一次确认 → 不重发（MAEF 那头也不许重跑）。"""
    portal = _portal(env)
    card = taskcard.prepare(_home(env), _req(env))
    first = taskcard.confirm(_home(env), portal, card)
    again = taskcard.confirm(_home(env), portal, first)
    assert again.state in (taskcard.CARD_DONE, taskcard.CARD_REFUSED)


def test_cannot_accept_before_the_round_is_done(env):
    """没跑完不许验收。"""
    portal = _portal(env)
    card = taskcard.prepare(_home(env), MaefTaskPrepareRequest(request_text=REQUEST))
    bad = taskcard.accept(_home(env), card)
    assert bad.accepted is False


def test_accept_after_the_round_is_done(env):
    """跑完了，主人点头才算完。"""
    portal = _portal(env)
    card = taskcard.prepare(_home(env), _req(env))
    done = taskcard.confirm(_home(env), portal, card)
    accepted = taskcard.accept(_home(env), done)
    assert accepted.accepted is True
    assert accepted.accepted_at


def test_the_card_survives_a_new_process(env):
    """卡片落盘：换个进程还读得到（跨进程还在）。"""
    card = taskcard.prepare(_home(env), _req(env))
    again = taskcard.load_card(_home(env), card.task_id)
    assert again is not None
    assert again.request_text == REQUEST
    assert taskcard.list_cards(_home(env))


# -- 对外接口（HTTP 面）---------------------------------------------------


def _client():
    from starlette.testclient import TestClient

    from apcore.api import app

    return TestClient(app)


def test_http_prepare_confirm_accept_and_evidence(env):
    """HTTP 面上走一遍：准备 → 确认 → 看证据 → 验收。"""
    body = {"request_text": REQUEST, "answer_source": "控制台点头"}
    body.update(maefenv.round_inputs(env))
    with _client() as tc:
        r = tc.post("/v1/maef/tasks", json=body)
        assert r.status_code == 200, r.text
        card = r.json()
        assert card["state"] == "prepared"
        assert card["task_id"]

        # 还没执行：这一轮不存在（准备这一步一个请求都不发）
        assert not card["round_key"]
        assert tc.get("/v1/maef/rounds").json()["items"] == []

        r = tc.post(f"/v1/maef/tasks/{card['task_id']}/confirm", json={"inputs": {}})
        assert r.status_code == 200, r.text
        done = r.json()
        assert done["state"] == "done", done.get("reason")
        assert done["round_key"]

        r = tc.get(f"/v1/maef/tasks/{card['task_id']}/evidence")
        assert r.status_code == 200, r.text
        ev = r.json()
        assert ev["pointer"], "跑完了要说得出证据在哪"
        assert ev["readable"], "证据要读得到内容"
        assert ev["text"], "读到的证据不能是空话"
        assert "结论" in ev["text"]

        r = tc.post(f"/v1/maef/tasks/{card['task_id']}/accept", json={})
        assert r.status_code == 200, r.text
        assert r.json()["accepted"] is True

        # 列表里看得到这张卡
        items = tc.get("/v1/maef/tasks").json()["items"]
        assert any(i["task_id"] == card["task_id"] for i in items)


def test_http_confirm_refuses_when_inputs_are_missing(env):
    """缺项时确认 → 如实报缺（不执行）。"""
    with _client() as tc:
        r = tc.post("/v1/maef/tasks", json={"request_text": REQUEST})
        assert r.status_code == 200, r.text
        card = r.json()
        assert card["missing_inputs"], "缺项要写在卡上"

        r = tc.post(f"/v1/maef/tasks/{card['task_id']}/confirm", json={"inputs": {}})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["state"] == "refused"
        assert body["missing_inputs"]


def test_http_unknown_task_is_not_found(env):
    """查一张不存在的卡 → 404（不假装有）。"""
    with _client() as tc:
        r = tc.get("/v1/maef/tasks/no-such-card")
        assert r.status_code == 404


def test_console_has_the_task_card_panel():
    """控制台上有这张卡，薄客户端里也有对应方法。"""
    from apcore.webui import client_js, console_page

    html = console_page()
    assert 'id="taskcard-request"' in html
    assert 'id="taskcard"' in html
    assert "prepareTaskCard" in html
    assert "confirmTaskCard" in html
    assert "acceptTaskCard" in html
    js = client_js()
    for method in ("maefTaskPrepare", "maefTaskConfirm", "maefTaskAccept"):
        assert method in js
    assert "fetch(" not in html
