"""约束提升的回归集：用户说过的硬约束，不能因为压缩就消失。

保护的不变量：
- 检测只认人话（模型自己的复述不算约束）；
- 硬性措辞入账、偏好类只报告；
- 同一条约束说多少遍，账本里只有一条；
- 台账内容逐字进载荷（每轮都看得见）；
- 撤销是追加一条记录，不是删历史；
- 跨租户不串。
"""
from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage

from apcore.memory import layers
from apcore.memory import promote as promote_mod
from apcore.memory.assemble import build_payload
from apcore.tenancy import tenant_scope


def _msgs(*texts: str) -> list[HumanMessage]:
    return [HumanMessage(content=t) for t in texts]


def test_hard_constraint_is_promoted(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    result = promote_mod.promote(
        _msgs("任务：修缺陷。以后改动前必须先跑回归测试。"), since=0
    )
    assert result.promoted, result.as_dict()
    assert len(layers.active_constraints()) == 1
    entry = layers.active_constraints()[0]
    assert "必须先跑回归" in entry.text
    assert entry.fingerprint


def test_preference_is_reported_not_written(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    result = promote_mod.promote(
        _msgs("以后优先用中文回答问题，这样更清楚。"), since=0
    )
    assert result.preferences, "偏好类没被识别出来"
    assert not result.promoted, "偏好类不该写进台账"
    assert not layers.active_constraints()


def test_model_words_are_not_constraints(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    result = promote_mod.promote(
        [AIMessage(content="以后改动前必须先跑回归测试。")], since=0
    )
    assert not result.promoted, "把模型的话当成了用户授权"


def test_questions_are_not_constraints(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    result = promote_mod.promote(_msgs("要不要先跑回归测试？"), since=0)
    assert not result.promoted, "问句被当成了约束"


def test_duplicate_is_written_once(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    text = "以后改动前必须先跑回归测试。"
    first = promote_mod.promote(_msgs(text), since=0)
    second = promote_mod.promote(_msgs(text), since=0)
    assert first.promoted
    assert not second.promoted, "同一条约束写了两遍"
    assert len(layers.all_constraints()) == 1


def test_dedup_survives_restart(tmp_path, monkeypatch):
    """去重靠账本本身，不靠进程内存。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    promote_mod.promote(_msgs("以后改动前必须先跑回归测试。"), since=0)
    from apcore.settings import get_settings

    get_settings.cache_clear()
    again = promote_mod.promote(_msgs("以后改动前必须先跑回归测试。"), since=0)
    assert not again.promoted, "换了个进程又写了一遍"
    assert len(layers.all_constraints()) == 1


def test_constraints_are_injected_into_payload(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    promote_mod.promote(_msgs("以后改动前必须先跑回归测试。"), since=0)
    payload, report = build_payload([HumanMessage(content="继续")])
    visible = "\n".join(
        m.content if isinstance(m.content, str) else str(m.content) for m in payload
    )
    assert "必须先跑回归" in visible, "约束没进载荷"
    assert report.constraints_tokens > 0, "约束占的 token 没计量"


def test_revoke_appends_record(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    promote_mod.promote(_msgs("以后改动前必须先跑回归测试。"), since=0)
    entry_id = layers.active_constraints()[0].id
    layers.revoke_constraint(entry_id)
    assert not layers.active_constraints(), "撤销后还在生效"
    assert len(layers.all_constraints()) == 2, "撤销应该追加记录，不是删历史"


def test_constraints_do_not_cross_tenants(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    with tenant_scope("default"):
        promote_mod.promote(_msgs("以后改动前必须先跑回归测试。"), since=0)
        assert len(layers.active_constraints()) == 1
    with tenant_scope("other"):
        assert not layers.active_constraints(), "约束串到了别的租户"


def test_ledger_limit_stops_writing(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    result = promote_mod.promote(
        _msgs("禁止改甲文件", "禁止改乙文件", "禁止改丙文件"),
        since=0,
        max_entries=2,
    )
    assert len(result.promoted) == 2
    assert len(layers.active_constraints()) == 2, "超限后还在写"


def test_write_failure_does_not_raise(tmp_path, monkeypatch):
    """写台账失败不能把任务带崩——辅助机制坏了，主流程照跑。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path))

    def boom(*_args, **_kwargs):
        raise OSError("磁盘满了")

    monkeypatch.setattr(layers, "append_constraint", boom)
    result = promote_mod.promote(_msgs("以后改动前必须先跑回归测试。"), since=0)
    assert result.failed
    assert result.error
    assert not result.promoted


def test_self_check_does_not_pollute_ledger(tmp_path, monkeypatch):
    """自检不许污染项目资产。

    压缩质量自检会真的走一遍图的压缩节点，而压缩节点会把用户说过的硬约束
    提升进台账。自检用的假消息如果写进真实台账，账本就被自检污染了。
    """
    from apcore.cli import _doctor_compress_quality

    monkeypatch.setenv("AP_HOME", str(tmp_path))
    promote_mod.promote(_msgs("以后改动前必须先跑回归测试。"), since=0)
    before = [(c.id, c.fingerprint, c.status) for c in layers.all_constraints()]

    assert _doctor_compress_quality(True)

    after = [(c.id, c.fingerprint, c.status) for c in layers.all_constraints()]
    assert after == before, "自检把假消息写进了真实约束台账"
