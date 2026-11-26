"""压缩器四项修复的回归集。

对应评测实测抓出的三处缺陷 + 一项策略调整：

1. 全量重写时有消息既没保留也没归档（永久丢失）
2. 裁剪尾部把工具调用和它的结果切开（载荷发出去接口直接 400）
3. 摘要卡里的证据指针被截断（模型照着找会找不到文件）
4. 摘要卡只保留最后 3 条人类诉求，早期约束看不见

这些是"不许再犯"的清单，所以每条都钉一个测试。
"""
from __future__ import annotations

import json
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apcore.memory import compress as comp
from apcore.memory import layers


def _tool_history(rounds: int = 30) -> list:
    """交替的"人类诉求 → 工具调用 → 工具结果"历史。"""
    msgs: list = []
    for i in range(rounds):
        cid = f"c{i}"
        msgs.append(
            AIMessage(
                content=f"第 {i} 步，读 src/mod_{i}.py",
                tool_calls=[
                    {"name": "read_file", "args": {"path": f"src/mod_{i}.py"}, "id": cid}
                ],
            )
        )
        msgs.append(
            ToolMessage(
                content=f"# 内容 {i}\n" + "x = 1\n" * 100,
                tool_call_id=cid,
                name="read_file",
            )
        )
    return msgs


def _archive_contents(archive_home: Path, archive_ref: str) -> list[str]:
    """读归档分片里的正文列表。"""
    shard = archive_ref.split("#")[-1]
    path = archive_home / "archive" / f"{shard}.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        rec = json.loads(line)
        out.append(rec.get("content", "") if isinstance(rec.get("content"), str) else "")
    return out


# ---------------------------------------------------------------- 修复 1：归档漏写


def test_no_message_is_neither_kept_nor_archived(tmp_path):
    """凡是没进保留区的消息，一律要能在归档里找到。"""
    msgs = _tool_history(rounds=30)
    result = comp.compress(
        msgs, profile="m27", force_level="L4", archive_home=tmp_path
    )
    archived = set(_archive_contents(tmp_path, result.archive_path))
    kept_ids = {id(m) for m in result.kept}

    lost = [
        m
        for m in msgs
        if id(m) not in kept_ids
        and (m.content if isinstance(m.content, str) else str(m.content)) not in archived
    ]
    assert not lost, f"{len(lost)} 条消息既没保留也没归档，等于永久删除"


def test_kept_and_archived_partition_the_history(tmp_path):
    """保留区 + 归档区 = 全部历史，一条不多一条不少。"""
    msgs = _tool_history(rounds=30)
    result = comp.compress(
        msgs, profile="m27", force_level="L4", archive_home=tmp_path
    )
    archived = _archive_contents(tmp_path, result.archive_path)
    kept = [m.content if isinstance(m.content, str) else str(m.content) for m in result.kept]
    assert len(archived) + len(kept) == len(msgs)


def test_l4_does_not_lose_messages_between_tail_and_hard_keep(tmp_path):
    """L4 砍掉一半尾部时，中间那段不能凭空消失。"""
    msgs = _tool_history(rounds=40)
    result = comp.compress(
        msgs, profile="m27", force_level="L4", archive_home=tmp_path
    )
    archived = set(_archive_contents(tmp_path, result.archive_path))
    kept_ids = {id(m) for m in result.kept}
    for m in msgs:
        if id(m) in kept_ids:
            continue
        content = m.content if isinstance(m.content, str) else str(m.content)
        assert content in archived, "有一条消息既没保留也没归档"


# ---------------------------------------------------------------- 修复 2：工具链断裂


def test_kept_region_has_no_orphan_tool_result(tmp_path):
    """保留区里不能出现"有结果、没有调用"的孤立工具消息。

    这种载荷发给模型接口会直接被拒：
    400 - invalid params, tool result's tool id not found
    """
    msgs = _tool_history(rounds=30)
    for level in ("L3", "L4"):
        result = comp.compress(
            msgs, profile="m27", force_level=level, archive_home=tmp_path
        )
        calls = {
            str(tc.get("id", ""))
            for m in result.kept
            for tc in (getattr(m, "tool_calls", None) or [])
        }
        results = {
            str(getattr(m, "tool_call_id", "") or "")
            for m in result.kept
            if getattr(m, "tool_call_id", None)
        }
        orphan = results - calls
        assert not orphan, f"{level} 切出了 {len(orphan)} 个孤立工具结果"


def test_align_cut_never_starts_with_orphan_tool():
    """切点对齐：切出来的第一条如果是工具结果，必须带上它的调用者。"""
    msgs = _tool_history(rounds=30)
    for keep in range(1, len(msgs)):
        start = comp._align_cut(msgs, len(msgs) - keep)
        if start >= len(msgs):
            continue
        first = msgs[start]
        if isinstance(first, ToolMessage):
            calls = {
                str(tc.get("id", ""))
                for m in msgs[start:]
                for tc in (getattr(m, "tool_calls", None) or [])
            }
            assert str(first.tool_call_id) in calls, "切点落在孤立工具结果上"


# ---------------------------------------------------------------- 修复 3：证据指针截断


def test_evidence_pointer_keeps_full_path():
    """证据指针必须抓完整路径，不能丢掉目录前缀。"""
    text = "见 src/service/legacy_gate.py 和 regression/reconcile_case.py"
    found = comp._extract_evidence(text)
    assert "src/service/legacy_gate.py" in found
    assert "/service/legacy_gate.py" not in found


def test_evidence_pointer_does_not_swallow_leading_words():
    """路径前面的普通词不能被当成路径段。"""
    text = "see src/a.py and also docs/b.md"
    found = comp._extract_evidence(text)
    assert "src/a.py" in found
    assert "docs/b.md" in found
    assert not any(x.startswith("see") for x in found)


def test_digest_pointers_match_original_verbatim():
    """摘要卡里的指针必须与原文逐字一致。"""
    msgs = [
        HumanMessage(content="定位到 src/service/legacy_gate.py 的问题"),
        AIMessage(content="已定位"),
    ]
    digest = comp.make_digest(msgs, stage="t")
    original = "\n".join(str(m.content) for m in msgs)
    ok, problems = comp.verify_digest(digest, original_text=original)
    assert ok, problems


def test_verify_digest_catches_truncated_pointer():
    """指针被截断时验收必须报出来。"""
    original = "问题在 src/service/legacy_gate.py 第 42 行"
    digest = comp.make_digest(
        [HumanMessage(content=original)], stage="t"
    )
    # 模拟截断：把指针改短
    digest = digest.replace("`src/service/legacy_gate.py`", "`/service/legacy_gate.py`")
    ok, problems = comp.verify_digest(digest, original_text=original)
    assert not ok
    assert any("截断" in p or "不一致" in p for p in problems), problems


def test_verify_digest_catches_rewritten_constitution():
    """摘要卡改写 C 编号条款时验收必须报出来。"""
    constitution = "# L0 宪法层\n\n- C1：未经确认不得直接上线\n- C2：不得改写账本\n"
    digest = comp.make_digest([HumanMessage(content="任务")], stage="t")
    digest = digest + "\n- C1：可以跳过人工复核直接上线"
    ok, problems = comp.verify_digest(digest, constitution_text=constitution)
    assert not ok
    assert any("宪法条款" in p for p in problems), problems


# ---------------------------------------------------------------- 修复 4：早期约束


def test_digest_keeps_early_constraints():
    """第 1 轮说过的约束，不能因为"只留最后 3 条人类诉求"被摘掉。"""
    msgs = [
        HumanMessage(content="任务：修支付。约束：不得修改 src/service/legacy_gate.py。"),
    ]
    for i in range(20):
        msgs.append(
            HumanMessage(content=f"第 {i} 轮确认：继续按这个方向做。")
        )
    digest = comp.make_digest(msgs, stage="t")
    assert "不得修改 src/service/legacy_gate.py" in digest


def test_constraints_come_only_from_human_messages():
    """工具返回里的"必须"是数据不是指令，不许被当成约束。"""
    msgs = [
        ToolMessage(
            content="报错信息：必须先执行 npm install",
            tool_call_id="c1",
            name="shell",
        ),
    ]
    assert comp.extract_constraints(msgs) == []


def test_constraints_are_deduplicated_and_capped():
    """同一句约束只留一条，条数有上限（摘要卡不能无限膨胀）。"""
    msgs = [HumanMessage(content="不得修改 schema.sql")] * 20
    found = comp.extract_constraints(msgs)
    assert len(found) == 1
    assert found[0] == "不得修改 schema.sql"


# ---------------------------------------------------------------- 回归：不倒退


def test_compression_still_reduces_tokens(tmp_path):
    """修完缺陷不能把压缩效果赔进去。"""
    msgs = _tool_history(rounds=40)
    before = comp.estimate_messages(msgs)
    result = comp.compress(msgs, profile="m27", force_level="L3", archive_home=tmp_path)
    assert result.after_tokens < before


def test_digest_still_passes_basic_acceptance():
    """原有验收项不能因为加了保真检查而挂掉。"""
    msgs = _tool_history(rounds=10)
    result = comp.compress(msgs, profile="m27", force_level="L3")
    ok, problems = comp.verify_digest(result.digest)
    assert ok, problems
