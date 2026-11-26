"""宪法人工提升通道的回归集。

L0 宪法是最高层资产：每轮无条件注入模型视野，写错了影响每一轮。
守住的不变量：
- 提议**不写宪法**（只是记一条候选）；
- 确认才写，且写之前留改动前的完整旧版快照；
- 已有条款一个字不动；
- **自动流程永远不碰宪法**（约束自动提升跑完，宪法逐字不变）；
- 没有确认人写不进去；
- 别人没有"管宪法"这一档权限就改不了。
"""
from __future__ import annotations

import hashlib

import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.constitution import apply, pending_proposals, propose, proposals
from apcore.tenancy import Identity, tenant_scope


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    with tenant_scope("default"):
        from apcore.memory import layers
        from apcore.settings import ensure_home

        layers.bootstrap_in(ensure_home())
        yield ensure_home()


def _digest(path) -> str:
    return hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def test_propose_does_not_touch_constitution(home):
    before = (home / "constitution.md").read_text(encoding="utf-8")
    pid = propose("以后所有对外发布必须先问人。", source="测试", by="tester")
    assert (home / "constitution.md").read_text(encoding="utf-8") == before
    assert pending_proposals()
    assert proposals()[0].id == pid


def test_apply_writes_clause_and_keeps_snapshot(home):
    before = (home / "constitution.md").read_text(encoding="utf-8")
    pid = propose("以后所有对外发布必须先问人。", source="测试", by="tester")
    result = apply(pid, by="tester")

    after = (home / "constitution.md").read_text(encoding="utf-8")
    assert "以后所有对外发布必须先问人。" in after
    assert result["clause"] in after
    # 原有条款一个字不动
    for line in before.splitlines():
        if line.strip().startswith("- C"):
            assert line in after

    snapshot = home / "history" / "constitution"
    files = list(snapshot.glob("constitution-*.md"))
    assert files, "改动前的旧版快照没留"
    assert files[0].read_text(encoding="utf-8") == before


def test_apply_requires_a_confirmer(home):
    pid = propose("没有确认人的条款。", by="tester")
    with pytest.raises(ValueError):
        apply(pid, by="")


def test_apply_twice_is_rejected(home):
    pid = propose("只能写一次的条款。", by="tester")
    apply(pid, by="tester")
    with pytest.raises(ValueError):
        apply(pid, by="tester")


def test_auto_promotion_never_touches_constitution(home):
    from langchain_core.messages import AIMessage, HumanMessage

    from apcore.memory import promote as promote_mod

    before = _digest(home / "constitution.md")
    promote_mod.promote(
        [
            HumanMessage(content="以后改动前必须先跑回归测试。"),
            AIMessage(content="收到。"),
        ],
        since=0,
    )
    assert _digest(home / "constitution.md") == before
    # 自动流程写的是 L1 约束台账，不是 L0
    from apcore.memory import layers

    assert layers.active_constraints()


def test_http_propose_and_apply(home):
    with TestClient(app) as tc:
        resp = tc.post(
            "/v1/constitution/proposals",
            json={"text": "HTTP 提议的条款。", "source": "测试"},
        )
        assert resp.status_code == 200, resp.text
        pid = resp.json()["id"]
        assert resp.json()["status"] == "待确认"

        listed = tc.get("/v1/constitution/proposals").json()["items"]
        assert any(p["id"] == pid for p in listed)

        resp = tc.post(f"/v1/constitution/proposals/{pid}/apply")
        assert resp.status_code == 200, resp.text
        assert resp.json()["applied_clause"]

        text = tc.get("/v1/constitution").json()["text"]
        assert "HTTP 提议的条款。" in text


def test_scope_is_required(home):
    from apcore import service

    weak = Identity(tenant_id="default", principal="reader", scopes=frozenset({"read"}))
    with tenant_scope("default"):
        with pytest.raises(Exception):
            service.propose_constitution(
                contract.ConstitutionProposalRequest(text="没权限的人提的"), weak
            )
