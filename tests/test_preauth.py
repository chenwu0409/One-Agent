"""预授权登记的回归（阶段 10）。

这一组用例守的是四条纪律：

1. **身份 ≠ 授权**：登记一份授权要四项齐全（范围/期限/预算/来源），缺一项就拒；
2. **超范围本地拒**：动作超出授权范围时**请求根本不发出去**，如实呈报理由；
3. **到期即失效**：过了期限不认，不自动续期；
4. **撤销立刻生效**：撤销之后马上不认。

另外守一条边界：**核心不认识领域名**——动作名（`maef.submit` 之类）对核心
只是不透明字符串，核心只管"范围匹配 + 期限 + 预算"。
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta

import pytest


@pytest.fixture()
def preauth_env(tmp_path, monkeypatch):
    """把台账落到临时目录，不碰主人真实的 .agent/。"""
    from apcore.settings import get_settings

    home = tmp_path / "home"
    monkeypatch.setenv("AP_HOME", str(home))
    get_settings.cache_clear()
    yield home
    get_settings.cache_clear()


TOMORROW = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
YESTERDAY = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")


# -- 登记：四项缺一不可 ---------------------------------------------------


def test_register_requires_scope(preauth_env):
    from apcore import preauth

    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.register(
            scope=[], expires_at=TOMORROW, source="主人原话", max_calls=3
        )
    assert "缺范围" in str(exc.value)


def test_register_requires_deadline(preauth_env):
    from apcore import preauth

    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.register(scope=["maef.submit"], expires_at="", source="主人原话", max_calls=3)
    assert "缺期限" in str(exc.value)


def test_register_requires_source(preauth_env):
    from apcore import preauth

    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.register(scope=["maef.submit"], expires_at=TOMORROW, source="", max_calls=3)
    assert "缺来源" in str(exc.value)


def test_register_requires_a_budget(preauth_env):
    """不限预算的授权等于没有预算——不给登记。"""
    from apcore import preauth

    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.register(
            scope=["maef.submit"],
            expires_at=TOMORROW,
            source="主人原话",
            max_calls=0,
            max_cost_cny=0,
        )
    assert "缺预算" in str(exc.value)


def test_register_rejects_an_unreadable_deadline(preauth_env):
    from apcore import preauth

    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.register(
            scope=["maef.submit"],
            expires_at="下周三",
            source="主人原话",
            max_calls=3,
        )
    assert "期限看不懂" in str(exc.value)


def test_registered_content_can_be_read_back(preauth_env):
    """登记的每一项都记得住——事后要能对账。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"],
        expires_at=TOMORROW,
        source="主人原话",
        max_calls=3,
        max_cost_cny=2.5,
        granted_by="主人",
        note="本轮演示",
    )
    assert item.id
    again = preauth.get(item.id)
    assert again is not None
    assert again.scope == ["maef.submit"]
    assert again.expires_at == TOMORROW
    assert again.source == "主人原话"
    assert again.max_calls == 3
    assert again.max_cost_cny == 2.5
    assert again.granted_by == "主人"
    assert again.note == "本轮演示"
    assert again.active is True


def test_the_ledger_survives_a_new_process(preauth_env):
    """台账落盘，跨进程还在。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )
    path = preauth.ledger_path()
    assert path.exists()
    assert path.name == "preauth.json"
    # 重新读一遍（相当于新进程）
    assert preauth.get(item.id) is not None


# -- 范围匹配 -------------------------------------------------------------


def test_scope_matching_rules():
    from apcore import preauth

    assert preauth.scope_matches("*", "anything.at.all")
    assert preauth.scope_matches("maef.*", "maef.submit")
    assert preauth.scope_matches("maef.submit", "maef.submit")
    # 不做前缀猜测："看起来像"不放行
    assert not preauth.scope_matches("maef.submit", "maef.run")
    assert not preauth.scope_matches("maef.submit", "maef.submit.x")
    assert not preauth.scope_matches("maef.submit", "other.submit")
    assert not preauth.scope_matches("", "maef.submit")
    assert not preauth.scope_matches("maef.submit", "")


def test_the_core_does_not_know_domain_names(preauth_env):
    """核心不认识领域名：动作名对核心是不透明字符串。"""
    from apcore import preauth

    item = preauth.register(
        scope=["whatever.you.like"],
        expires_at=TOMORROW,
        source="主人原话",
        max_calls=3,
    )
    decision = preauth.check("whatever.you.like", preauth_id=item.id)
    assert decision.allowed is True
    # 核心源码里没有 MAEF 的专有名词
    import inspect

    source = inspect.getsource(preauth)
    assert "maef" not in source.lower()


# -- 超范围本地拒 ---------------------------------------------------------


def test_an_action_out_of_scope_is_refused(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )
    decision = preauth.check("maef.run", preauth_id=item.id)
    assert decision.allowed is False
    assert "范围" in decision.reason


def test_a_refusal_says_which_item_failed(preauth_env):
    """拒绝的理由要说人话：主人要能一眼看出哪一项不满足。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )
    decision = preauth.check("maef.run", preauth_id=item.id)
    assert item.id in decision.reason
    assert "maef.submit" in decision.reason


def test_no_preauth_means_no_permission(preauth_env):
    from apcore import preauth

    decision = preauth.check("maef.submit")
    assert decision.allowed is False
    assert "预授权" in decision.reason


# -- 到期与撤销 -----------------------------------------------------------


def test_an_expired_preauth_is_refused(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=YESTERDAY, source="主人原话", max_calls=3
    )
    assert item.expired is True
    decision = preauth.check("maef.submit", preauth_id=item.id)
    assert decision.allowed is False
    assert "过期" in decision.reason


def test_revoking_takes_effect_immediately(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )
    assert preauth.check("maef.submit", preauth_id=item.id).allowed is True
    revoked = preauth.revoke(item.id, reason="主人说不用了")
    assert revoked.revoked is True
    assert revoked.revoked_reason == "主人说不用了"
    decision = preauth.check("maef.submit", preauth_id=item.id)
    assert decision.allowed is False
    assert "撤销" in decision.reason


def test_revoking_an_unknown_preauth_is_reported(preauth_env):
    from apcore import preauth

    with pytest.raises(preauth.PreAuthError):
        preauth.revoke("PA-99")


def test_revoked_items_are_hidden_by_default(preauth_env):
    """默认只给还有效的；但失效的也要能查（事后对账）。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )
    preauth.revoke(item.id)
    assert preauth.list_preauths() == []
    assert len(preauth.list_preauths(include_revoked=True)) == 1


# -- 预算 -----------------------------------------------------------------


def test_the_call_budget_runs_out(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=2
    )
    preauth.record_use(item.id, calls=1)
    assert preauth.check("maef.submit", preauth_id=item.id).allowed is True
    preauth.record_use(item.id, calls=1)
    decision = preauth.check("maef.submit", preauth_id=item.id)
    assert decision.allowed is False
    assert "次数" in decision.reason


def test_the_cost_budget_runs_out(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"],
        expires_at=TOMORROW,
        source="主人原话",
        max_cost_cny=1.0,
    )
    decision = preauth.check("maef.submit", preauth_id=item.id, cost_cny=2.0)
    assert decision.allowed is False
    assert "预算" in decision.reason


def test_calls_left_is_reported(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )
    preauth.record_use(item.id, calls=1)
    assert preauth.get(item.id).calls_left == 2


# -- 门面层：超范围时请求根本不发出去 -------------------------------------


def test_the_portal_refuses_out_of_scope_without_calling_maef(preauth_env, monkeypatch):
    """超范围 → 本地拒，请求一个字节都不发。"""
    from apcore.adapters.maef.portal import MaefPortal, MaefSubmitRequest
    from apcore import preauth

    item = preauth.register(
        scope=["maef.report"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )

    called = {"count": 0}
    portal = MaefPortal.for_tenant(offline=True)

    class Spy:
        def __getattr__(self, name):
            def _spy(*args, **kwargs):
                called["count"] += 1
                raise AssertionError("请求不该发出去")

            return _spy

    portal.client = Spy()
    result = portal.submit(
        MaefSubmitRequest(request_text="把登录页按钮改成品牌色。", preauth_id=item.id)
    )
    assert result.outcome == "refused"
    assert "范围" in result.reason
    assert called["count"] == 0, "超范围时请求发出去了一次"


def test_a_preauth_in_scope_is_consumed_once(preauth_env):
    """凭授权发起的，用掉一次就记一次。"""
    from apcore.adapters.maef.portal import MaefPortal, MaefSubmitRequest
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=2
    )
    portal = MaefPortal.for_tenant(offline=True)
    result = portal.submit(
        MaefSubmitRequest(request_text="把登录页按钮改成品牌色。", preauth_id=item.id)
    )
    assert result.outcome == "ok", result
    assert preauth.get(item.id).calls_used == 1


def test_without_a_preauth_the_usual_path_still_works(preauth_env):
    """预授权是可选的一条道：不给就走当场身份授权那道道。"""
    from apcore.adapters.maef.portal import MaefPortal, MaefSubmitRequest

    portal = MaefPortal.for_tenant(offline=True)
    result = portal.submit(MaefSubmitRequest(request_text="把登录页按钮改成品牌色。"))
    assert result.outcome == "ok", result


# -- 服务层与出口 ---------------------------------------------------------


def test_service_layer_requires_four_items(preauth_env):
    from apcore import service
    from apcore.contract import PreAuthRequest
    from apcore.tenancy import Identity

    identity = Identity(
        tenant_id="default", principal="tester", scopes=frozenset(service.contract.SCOPES)
    )
    with pytest.raises(service.ServiceError) as exc:
        service.register_preauth(
            PreAuthRequest(scope=[], expires_at="", source=""), identity
        )
    assert "缺范围" in str(exc.value)


def test_service_layer_lists_and_revokes(preauth_env):
    from apcore import service
    from apcore.contract import PreAuthRequest
    from apcore.tenancy import Identity

    identity = Identity(
        tenant_id="default", principal="tester", scopes=frozenset(service.contract.SCOPES)
    )
    item = service.register_preauth(
        PreAuthRequest(
            scope=["maef.submit"],
            expires_at=TOMORROW,
            source="主人原话",
            max_calls=2,
        ),
        identity,
    )
    assert item.active is True
    listed = service.list_preauths(identity)
    assert [x.id for x in listed] == [item.id]
    revoked = service.revoke_preauth(item.id, identity, reason="不用了")
    assert revoked.revoked is True
    assert service.list_preauths(identity) == []
    assert len(service.list_preauths(identity, include_all=True)) == 1


def test_http_interface_exposes_the_ledger(preauth_env):
    from starlette.testclient import TestClient

    from apcore.api import app

    with TestClient(app) as tc:
        created = tc.post(
            "/v1/preauths",
            json={
                "scope": ["maef.submit"],
                "expires_at": TOMORROW,
                "source": "主人原话",
                "max_calls": 2,
            },
        )
        assert created.status_code == 200, created.text
        item = created.json()
        assert item["active"] is True

        listed = tc.get("/v1/preauths").json()["items"]
        assert any(x["id"] == item["id"] for x in listed)

        checked = tc.post(
            "/v1/preauths/check",
            params={"action": "maef.run", "preauth_id": item["id"]},
        )
        assert checked.json()["allowed"] is False

        revoked = tc.post(f"/v1/preauths/{item['id']}/revoke")
        assert revoked.json()["revoked"] is True


def test_sdk_two_implementations_agree(preauth_env):
    from apcore.sdk.client import ApcoreClient, LocalClient

    local = LocalClient()
    item = local.preauth_register(
        scope=["maef.submit"],
        expires_at=TOMORROW,
        source="主人原话",
        max_calls=2,
    )
    assert item.active is True
    assert len(local.preauth_list()) == 1
    assert local.preauth_check("maef.submit", preauth_id=item.id)["allowed"] is True
    assert local.preauth_check("maef.run", preauth_id=item.id)["allowed"] is False
    assert local.preauth_revoke(item.id).revoked is True
    assert local.preauth_list() == []

    # 走网络的实现说的是同一套话
    assert hasattr(ApcoreClient, "preauth_register")
    assert hasattr(ApcoreClient, "preauth_list")
    assert hasattr(ApcoreClient, "preauth_revoke")
    assert hasattr(ApcoreClient, "preauth_check")


def test_the_console_has_a_preauth_panel(preauth_env):
    from apcore.webui import client_js, console_page

    html = console_page()
    js = client_js()
    assert 'id="tab-preauth"' in html and 'id="panel-preauth"' in html
    for method in (
        "preauthList",
        "preauthRegister",
        "preauthRevoke",
        "preauthCheck",
    ):
        assert method in js, f"薄客户端缺方法 {method}"
    assert "fetch(" not in html, "页面自己拼 URL 了"


# -- 边界 -----------------------------------------------------------------


def test_no_new_permission_scope_was_added():
    """不新增权限档：登记沿用 approve，看沿用 read。"""
    from apcore import contract

    assert len(contract.SCOPES) == 8, contract.SCOPES
    assert "manage_preauth" not in contract.SCOPES
    assert "preauth" not in contract.SCOPES


def test_the_core_does_not_import_the_adapter_layer():
    """核心运行时不得 import 适配层——预授权是核心模块，方向不能反。"""
    from apcore.core_boundary import offenders

    assert offenders() == [], offenders()
