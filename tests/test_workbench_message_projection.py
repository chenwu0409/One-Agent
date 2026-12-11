"""对外正文与约束提升都不许把产品自己的内部过程当成用户的话。

真实模型实测（2026-12-11）暴露了两处：
- 对话页把模型的思考块整段显示给客户；
- 产品拼在消息上的"【原话（逐字，不得改写）】"被当成用户立的规矩写进了约束台账。
"""
from __future__ import annotations

from langchain_core.messages import HumanMessage

from apcore import contract
from apcore.memory import promote as promote_mod
from apcore.tenancy import Identity
from apcore.workbench import views
from apcore.workbench.project_api import message_body


def _identity(*scopes: str) -> Identity:
    return Identity(tenant_id="t", principal="p", scopes=frozenset(scopes))


def test_customer_view_drops_the_model_thinking_block():
    raw = "<think>We need three points, each &lt;=20 chars.</think>\n\n1. 访谈背景与基本信息\n2. 核心观点"
    text = views.customer_message_text(raw)
    assert "We need" not in text
    assert "think" not in text
    assert text.startswith("1. 访谈背景与基本信息")


def test_customer_view_drops_an_unclosed_thinking_block():
    assert views.customer_message_text("<think>还没想完就被截断了") == ""


def test_customer_view_keeps_only_the_owner_words():
    raw = ("【原话（逐字，不得改写）】\n我要一份访谈纪要\n\n"
           "【补齐（事实性缺口，依据已标注）】\n1. 缺的是：范围\n   补的是：本次复核\n   依据：客户邮件")
    assert views.customer_message_text(raw) == "我要一份访谈纪要"


def test_customer_view_leaves_ordinary_text_untouched():
    assert views.customer_message_text("请用三点说明纪要应该包含什么。") == "请用三点说明纪要应该包含什么。"


def test_constraint_promotion_ignores_the_pipeline_marker():
    messages = [HumanMessage(content="【原话（逐字，不得改写）】\n以后改动前必须先跑回归测试。")]
    texts = [candidate.text for candidate in promote_mod.scan_messages(messages)]
    assert texts, "用户真正立的那条规矩必须被认出来"
    assert all("不得改写" not in text for text in texts), "产品自己拼的标记不能当约束"
    assert any("必须先跑回归测试" in text for text in texts)


def test_constraint_promotion_ignores_the_gap_block():
    messages = [HumanMessage(content=(
        "【原话（逐字，不得改写）】\n整理一份纪要\n\n"
        "【补齐（事实性缺口，依据已标注）】\n1. 缺的是：范围\n   补的是：不得超出本次复核"))]
    texts = [candidate.text for candidate in promote_mod.scan_messages(messages)]
    assert texts == []


def test_customer_body_is_projected_but_internal_body_is_not():
    """客户拿裁剪后的正文；带"人批准"权限的内部主体拿完整原文（内部视图不变）。"""
    raw = "<think>先想三点</think>\n\n1. 访谈背景\n2. 核心观点"
    customer = _identity(contract.SCOPE_READ, contract.SCOPE_RUN)
    approver = _identity(contract.SCOPE_READ, contract.SCOPE_RUN, contract.SCOPE_APPROVE)
    assert "think" not in message_body(raw, customer)
    assert "1. 访谈背景" in message_body(raw, customer)
    assert message_body(raw, approver) == raw
