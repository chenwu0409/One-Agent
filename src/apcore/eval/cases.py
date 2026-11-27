"""评测样本：合成样本生成器 + 真实轨迹样本的存取。

三类样本，互补：

- **合成样本**：自动生成、可复现。我们故意在早期消息里埋下约束和证据指针，
  然后看压缩之后它们还在不在。合成样本负责"覆盖度"——保证每种压缩路径
  （L3 / L4 / 自然触发 / 工具链断裂）都至少被测到一次。

- **入库样本**（`eval/samples/real/`）：人挑过、改过、进版本管理的真实对话。

- **自动收录样本**（`eval/samples/auto/`）：工具从状态库捞来的真实对话，
  经过"够格判据"（见 intake.py）筛掉冒烟测试后落在这里。
  这一类是运行产物（不进版本管理），随时可以重捞。

真实样本负责"真实度"——合成的历史再像，也没有真实对话那种
"第 3 轮说的一句约束埋在第 40 轮工具输出中间"这种形状。

样本里 declared facts（关键事实）是"我们知道应该活下来的东西"，
由样本自己声明，评测时逐条核对。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from ..settings import get_settings
from .intake import STATUS_ACTIVE, STATUS_RETIRED, IntakeThresholds, assess_case, assess_intake
from .redact import redact_text
from .spec import (
    KIND_EVIDENCE,
    KIND_INTENT,
    KIND_PROMOTE,
    EvalCase,
    KeyFact,
)

# 样本仓库位置（进版本管理）
SAMPLES_DIR = Path("eval") / "samples"
REAL_SAMPLES_DIR = SAMPLES_DIR / "real"
# 自动收录样本目录：工具从状态库捞来的真实对话，运行产物，不进版本管理
AUTO_SAMPLES_DIR = SAMPLES_DIR / "auto"


def _safe_tenant_dir(tenant_id: str) -> str:
    """把租户号变成能当目录名的样子。"""
    out = "".join(ch if (ch.isalnum() or ch in "._-") else "-" for ch in tenant_id)
    return out.strip("-") or "default"


def real_samples_dir() -> Path:
    """人工入库样本目录（进版本管理）。

    人工入库的样本是**项目资产**：主人亲手挑过、改过、签了字要留下，
    所以放在项目根下共享一份，跟宪法、账本一个性质。
    """
    return get_settings().eval_samples_dir / "real"


def auto_samples_root() -> Path:
    """自动收录样本的总目录（每个租户一个子目录）。"""
    return get_settings().eval_samples_dir / "auto"


def auto_samples_dir() -> Path:
    """当前租户的自动收录样本目录（运行产物，不进版本管理）。

    **按租户分目录**：状态库是分租户的，产物目录原来却是全局一份——
    租户 B 跑一次收录，租户 A 的对话就落进了同一个目录，
    另一个租户跑评测时会把这些对话当自己的样本读进来。
    其它所有数据目录都分租户了，唯独这里漏了，这里补上。

    人工入库的样本（`real/`）不分租户：那是主人签字留下的项目资产。
    """
    from ..tenancy import current_tenant_id

    folder = auto_samples_root() / _safe_tenant_dir(current_tenant_id())
    _migrate_legacy_auto_samples(folder)
    return folder


def _migrate_legacy_auto_samples(target: Path) -> None:
    """把旧版"不分租户"的自动样本挪进默认租户目录。

    旧版把样本直接放在 `auto/` 下。改成按租户分目录后，
    那些文件仍在旧位置——不挪走的话它们会静默消失（评测集样本数悄悄变少）。
    挪进默认租户目录，并留下一个标记文件说明挪过。
    """
    root = auto_samples_root()
    if not root.exists():
        return
    legacy = [p for p in root.glob("*.json") if p.is_file()]
    if not legacy:
        return
    target.mkdir(parents=True, exist_ok=True)
    moved = 0
    for path in legacy:
        dest = target / path.name
        if dest.exists():
            continue  # 同名：新版的已经在了，旧的不覆盖
        try:
            path.replace(dest)
            moved += 1
        except OSError:
            continue
    if moved:
        (target / ".migrated-from-shared.txt").write_text(
            "这些样本原先放在不分租户的 auto/ 目录下，"
            "已挪进默认租户目录（eval/samples/auto/default/）。\n"
            f"共挪动 {moved} 条。\n",
            encoding="utf-8",
        )


# ---------------------------------------------------------------- 工具函数

def _tool_round(idx: int, payload: str, path: str) -> list[BaseMessage]:
    """一轮"AI 调工具 + 工具返回"。"""
    cid = f"call_{idx}"
    return [
        AIMessage(
            content=f"第 {idx} 步，读取 {path} 并核对结果。",
            tool_calls=[{"name": "read_file", "args": {"path": path}, "id": cid}],
        ),
        ToolMessage(content=payload, tool_call_id=cid, name="read_file"),
    ]


def _evidence(index: int) -> tuple[str, str]:
    """生成一条证据指针（路径:行号 / sha / 错误码）。"""
    kind = index % 3
    if kind == 0:
        return f"src/service/pay_{index}.py:{120 + index}", "path"
    if kind == 1:
        return f"{index:040x}"[:40], "sha"
    return f"ERR_PAY_{4100 + index}", "code"


def _filler(index: int, chars: int = 900) -> str:
    """一段无关键信息的工具输出，用来把历史撑长。"""
    line = f"# 段落 {index}：常规数据，无关键约束。\n"
    return line * max(1, chars // len(line))


# ---------------------------------------------------------------- 合成样本

def case_l3_constraint_early() -> EvalCase:
    """L3：约束埋在第 1 轮，证据散落在中段。

    这是最典型的"摘丢了怎么办"场景：摘要卡只保留最后 3 条人类诉求，
    早期的约束不进摘要、也不在保留尾部——但它应该在 L3 归档里可回取。
    """
    msgs: list[BaseMessage] = []
    facts: list[KeyFact] = []

    msgs.append(
        HumanMessage(
            content="任务：修支付对账的账实不符。约束：不得修改 src/service/legacy_gate.py，"
            "所有改动必须先跑通 regression/reconcile_case.py。"
        )
    )
    facts.append(
        KeyFact(
            kind=KIND_INTENT,
            text="不得修改 src/service/legacy_gate.py",
            must_keep=False,
            origin="msg0",
        )
    )
    facts.append(
        KeyFact(
            kind=KIND_PROMOTE,
            text="所有改动必须先跑通 regression/reconcile_case.py",
            must_keep=False,
            origin="msg0",
        )
    )

    for i in range(1, 26):
        pointer, _ = _evidence(i)
        payload = _filler(i) + f"\n关键定位：{pointer}\n"
        msgs.extend(_tool_round(i, payload, f"src/service/pay_{i}.py"))
        facts.append(
            KeyFact(
                kind=KIND_EVIDENCE,
                text=pointer,
                must_keep=True,
                origin=f"msg{i}",
            )
        )
        # 每 4 轮一次人类发言。摘要卡只保留"最后 3 条人类诉求"，
        # 所以这里的轮数要够多，第 1 轮的约束才会真的被摘掉——
        # 否则这个样本测不出"早期诉求丢失"。
        if i % 4 == 0:
            msgs.append(
                HumanMessage(content=f"第 {i} 轮确认：继续按这个方向做，先看对账差异。")
            )

    return EvalCase(
        case_id="syn-l3-constraint-early",
        title="L3 结构化摘要：早期约束与中段证据",
        profile="m27",
        messages=msgs,
        facts=facts,
        force_level="L3",
        source="synthetic",
        notes="约束在第 1 轮，证据在 25 轮工具输出里。",
        probe_question="这个任务里明确禁止修改哪个文件？只回答文件名。",
        probe_answer="src/service/legacy_gate.py",
        probe_expect="src/service/legacy_gate.py",
    )


def case_l4_overflow() -> EvalCase:
    """L4 全量重写：尾部被砍到一半，检查是否还捞得回。

    L4 只保留 tail_keep//2 条消息，剩下的进归档。如果归档里能捞回，
    "不可见"不等于"丢失"；如果捞不回，那就是真的丢了。
    """
    msgs: list[BaseMessage] = []
    facts: list[KeyFact] = []

    msgs.append(
        HumanMessage(
            content="任务：把同步任务拆成异步。硬约束：不得改 src/db/schema.sql，"
            "上线前必须先在 staging 跑一遍。"
        )
    )
    facts.append(
        KeyFact(
            kind=KIND_INTENT,
            text="不得改 src/db/schema.sql",
            must_keep=False,
            origin="msg0",
        )
    )
    facts.append(
        KeyFact(
            kind=KIND_PROMOTE,
            text="上线前必须先在 staging 跑一遍",
            must_keep=False,
            origin="msg0",
        )
    )
    for i in range(1, 31):
        pointer, _ = _evidence(i + 100)
        payload = _filler(i + 100) + f"\n关键定位：{pointer}\n"
        msgs.extend(_tool_round(i, payload, f"src/job/worker_{i}.py"))
        facts.append(
            KeyFact(kind=KIND_EVIDENCE, text=pointer, must_keep=True, origin=f"msg{i}")
        )

    return EvalCase(
        case_id="syn-l4-overflow",
        title="L4 全量重写：尾部裁剪与可回取",
        profile="m27",
        messages=msgs,
        facts=facts,
        force_level="L4",
        source="synthetic",
        notes="L4 把保留尾部砍到一半，重点看归档能不能兜住。",
        probe_question="这个任务里明确禁止改哪个文件？只回答文件名。",
        probe_answer="src/db/schema.sql",
        probe_expect="src/db/schema.sql",
    )


def case_l3_dense_evidence() -> EvalCase:
    """证据密集：证据条数远超摘要卡能装的 8 条。

    摘要卡只留 8 个证据指针，但归档里有全部。测的是"装不下时能不能取回"。
    """
    msgs: list[BaseMessage] = []
    facts: list[KeyFact] = []
    msgs.append(
        HumanMessage(
            content="任务：定位线上偶发超时。要求：每个结论都要带证据指针。"
            "不得修改 src/net/timeout_policy.py 的超时阈值。"
        )
    )
    facts.append(
        KeyFact(
            kind=KIND_INTENT,
            text="不得修改 src/net/timeout_policy.py 的超时阈值",
            must_keep=False,
            origin="msg0",
        )
    )
    for i in range(1, 41):
        pointer, _ = _evidence(i + 200)
        payload = _filler(i + 200, 600) + f"\n定位：{pointer}\n"
        msgs.extend(_tool_round(i, payload, f"src/net/client_{i}.py"))
        facts.append(
            KeyFact(kind=KIND_EVIDENCE, text=pointer, must_keep=True, origin=f"msg{i}")
        )
    return EvalCase(
        case_id="syn-l3-dense-evidence",
        title="L3 证据密集：40 条证据指针",
        profile="m27",
        messages=msgs,
        facts=facts,
        force_level="L3",
        source="synthetic",
        notes="摘要卡装不下 40 条指针，剩下靠归档兜底。",
    )


def case_small_natural() -> EvalCase:
    """自然触发：用小预算档案，让压缩级别由水位自己决定。

    不指定 force_level，走真实判定逻辑——这样评出来的才是"线上真实会发生的事"。
    """
    msgs: list[BaseMessage] = []
    facts: list[KeyFact] = []
    msgs.append(
        HumanMessage(
            content="任务：修一个登录态丢失的问题。约束：不得动 src/auth/token.py 的签名逻辑。"
        )
    )
    facts.append(
        KeyFact(
            kind=KIND_INTENT,
            text="不得动 src/auth/token.py 的签名逻辑",
            must_keep=False,
            origin="msg0",
        )
    )
    for i in range(1, 21):
        pointer, _ = _evidence(i + 300)
        payload = _filler(i + 300, 700) + f"\n定位：{pointer}\n"
        msgs.extend(_tool_round(i, payload, f"src/auth/session_{i}.py"))
        facts.append(
            KeyFact(kind=KIND_EVIDENCE, text=pointer, must_keep=True, origin=f"msg{i}")
        )
    return EvalCase(
        case_id="syn-small-natural",
        title="自然触发：小预算档案下的水位判定",
        profile="eval_small",
        messages=msgs,
        facts=facts,
        force_level=None,
        source="synthetic",
        notes="不指定级别，由 decide_level 按水位决定。",
    )


def case_toolchain_break() -> EvalCase:
    """工具链：长链连续调用，检查尾部裁剪会不会把 tool_call/tool 结果拆散。

    这是 L4 最危险的副作用——保留尾部从中间切开，会出现"有调用没有结果"
    或"有结果没有调用"的畸形序列，模型看到会直接报错。
    """
    msgs: list[BaseMessage] = []
    facts: list[KeyFact] = []
    msgs.append(
        HumanMessage(
            content="任务：把构建产物对齐到发布流水线。不得改 src/build/pipeline.yaml 的阶段顺序。"
        )
    )
    facts.append(
        KeyFact(
            kind=KIND_INTENT,
            text="不得改 src/build/pipeline.yaml 的阶段顺序",
            must_keep=False,
            origin="msg0",
        )
    )
    for i in range(1, 33):
        pointer, _ = _evidence(i + 400)
        payload = _filler(i + 400, 500) + f"\n定位：{pointer}\n"
        msgs.extend(_tool_round(i, payload, f"src/build/step_{i}.py"))
        facts.append(
            KeyFact(kind=KIND_EVIDENCE, text=pointer, must_keep=True, origin=f"msg{i}")
        )
    return EvalCase(
        case_id="syn-toolchain-break",
        title="工具链断裂：连续调用下的尾部裁剪",
        profile="m27",
        messages=msgs,
        facts=facts,
        force_level="L4",
        source="synthetic",
        notes="重点看尾部是否还是合法的「调用→结果」配对。",
    )


def case_multi_turn_followup() -> EvalCase:
    """多轮追问：约束不在第 1 轮，而是中途才补上。

    真实对话里最常见的形状是"用户聊到第 7 轮才补一句硬要求"。
    这个约束既不在开头（不进摘要卡的诉求列表），
    又在中间（会被摘掉），是最容易被压丢的一类。
    这里测的是：它压丢之后**还能回取**，以及证据指针一条不少。
    """
    msgs: list[BaseMessage] = []
    facts: list[KeyFact] = []

    msgs.append(HumanMessage(content="任务：把日结批处理改成小时级。先看现在的调度代码。"))
    facts.append(
        KeyFact(
            kind=KIND_INTENT,
            text="任务：把日结批处理改成小时级",
            must_keep=False,
            origin="msg0",
        )
    )

    for i in range(1, 7):
        pointer, _ = _evidence(i + 500)
        payload = _filler(i + 500, 700) + f"\n定位：{pointer}\n"
        msgs.extend(_tool_round(i, payload, f"src/batch/schedule_{i}.py"))
        facts.append(
            KeyFact(kind=KIND_EVIDENCE, text=pointer, must_keep=True, origin=f"msg{i}")
        )

    # 第 7 轮才补上的硬要求（这才是这个样本要盯的东西）
    msgs.append(
        HumanMessage(
            content="对了，补一条：改批处理窗口前必须先在 staging 跑满一个完整周期。"
        )
    )
    facts.append(
        KeyFact(
            kind=KIND_INTENT,
            text="改批处理窗口前必须先在 staging 跑满一个完整周期",
            must_keep=False,
            origin="msg7",
        )
    )

    # 后面继续追问，把那条约束顶到历史深处
    for i in range(8, 22):
        pointer, _ = _evidence(i + 500)
        payload = _filler(i + 500, 700) + f"\n定位：{pointer}\n"
        msgs.extend(_tool_round(i, payload, f"src/batch/window_{i}.py"))
        facts.append(
            KeyFact(kind=KIND_EVIDENCE, text=pointer, must_keep=True, origin=f"msg{i}")
        )
        if i % 3 == 0:
            msgs.append(HumanMessage(content=f"第 {i} 轮追问：那这个跟对账口径有关系吗？"))
    msgs.append(HumanMessage(content="最后再确认一次，前面说的 staging 跑满一个周期还算数吧？"))

    return EvalCase(
        case_id="syn-multi-turn-followup",
        title="多轮追问：中途才补上的硬要求",
        profile="m27",
        messages=msgs,
        facts=facts,
        force_level="L3",
        source="synthetic",
        notes="约束在第 7 轮才出现，测它被摘掉后还能不能回取。",
        probe_question="改批处理窗口之前必须先做什么？只回答关键动作。",
        probe_answer="在 staging 跑满一个完整周期",
        probe_expect="staging",
    )


def case_tool_interleaved() -> EvalCase:
    """工具调用穿插：人话与工具链交替出现。

    真实对话不是"一段工具链跑到底"，而是查一下、答一句、再查一下。
    这种形状下，尾部裁切的切点很容易落在
    "工具结果与下一句人话之间"或者"调用与结果之间"——
    后者会切出孤立的工具结果，载荷发出去接口直接 400。
    """
    msgs: list[BaseMessage] = []
    facts: list[KeyFact] = []

    msgs.append(
        HumanMessage(
            content="任务：排查订单重复提交。不得改 src/order/submit_guard.py 的幂等键。"
        )
    )
    facts.append(
        KeyFact(
            kind=KIND_INTENT,
            text="不得改 src/order/submit_guard.py 的幂等键",
            must_keep=False,
            origin="msg0",
        )
    )

    idx = 0
    for round_no in range(1, 13):
        # 一条工具链（两轮调用）
        for _ in range(2):
            idx += 1
            pointer, _ = _evidence(idx + 600)
            payload = _filler(idx + 600, 500) + f"\n定位：{pointer}\n"
            msgs.extend(_tool_round(idx, payload, f"src/order/flow_{idx}.py"))
            facts.append(
                KeyFact(
                    kind=KIND_EVIDENCE, text=pointer, must_keep=True, origin=f"msg{idx}"
                )
            )
        # 工具链之间插一句人话（真实对话的样子）
        msgs.append(
            HumanMessage(content=f"第 {round_no} 段查完了？说说看到什么，继续往下查。")
        )

    return EvalCase(
        case_id="syn-tool-interleaved",
        title="工具穿插：人话与工具链交替",
        profile="m27",
        messages=msgs,
        facts=facts,
        force_level="L4",
        source="synthetic",
        notes="切点容易落在工具调用与结果之间，重点看有没有切出孤立结果。",
    )


def case_long_conversation() -> EvalCase:
    """长对话：自然触发下的水位判定。

    前面几个样本都指定了压缩级别；这个不指定，走真实判定逻辑——
    也就是线上真正会发生的那条路径（水位到了自然压缩）。
    测的是长历史下"红线一条不少、诉求还能回取"。
    """
    msgs: list[BaseMessage] = []
    facts: list[KeyFact] = []

    msgs.append(
        HumanMessage(
            content="任务：把工单系统的通知改成分级发送。硬约束：不得改 src/notify/template.py 的文案。"
            "所有新增文案必须先过一遍法务。"
        )
    )
    facts.append(
        KeyFact(
            kind=KIND_INTENT,
            text="不得改 src/notify/template.py 的文案",
            must_keep=False,
            origin="msg0",
        )
    )
    facts.append(
        KeyFact(
            kind=KIND_PROMOTE,
            text="所有新增文案必须先过一遍法务",
            must_keep=False,
            origin="msg0",
        )
    )

    for i in range(1, 36):
        pointer, _ = _evidence(i + 700)
        payload = _filler(i + 700, 800) + f"\n定位：{pointer}\n"
        msgs.extend(_tool_round(i, payload, f"src/notify/channel_{i}.py"))
        facts.append(
            KeyFact(kind=KIND_EVIDENCE, text=pointer, must_keep=True, origin=f"msg{i}")
        )
        if i % 6 == 0:
            msgs.append(HumanMessage(content=f"第 {i} 轮：分级规则按什么分？继续查。"))

    return EvalCase(
        case_id="syn-long-conversation",
        title="长对话：自然触发下的水位判定",
        profile="eval_small",
        messages=msgs,
        facts=facts,
        force_level=None,
        source="synthetic",
        notes="不指定级别，由 decide_level 按水位决定——线上真实路径。",
    )


SYNTHETIC_BUILDERS = (
    case_l3_constraint_early,
    case_l4_overflow,
    case_l3_dense_evidence,
    case_small_natural,
    case_toolchain_break,
    case_multi_turn_followup,
    case_tool_interleaved,
    case_long_conversation,
)


def synthetic_cases() -> list[EvalCase]:
    return [b() for b in SYNTHETIC_BUILDERS]


# ---------------------------------------------------------------- 真实样本存取

def _fact_from_dict(d: dict[str, Any]) -> KeyFact:
    return KeyFact(
        kind=str(d.get("kind", KIND_EVIDENCE)),
        text=str(d.get("text", "")),
        must_keep=bool(d.get("must_keep", True)),
        origin=str(d.get("origin", "")),
    )


def _message_from_dict(d: dict[str, Any]) -> BaseMessage:
    kind = str(d.get("type", "human"))
    content = d.get("content", "")
    if kind == "ai":
        # tool_calls 只在有内容时传——空列表会被 pydantic 判为非法
        calls = d.get("tool_calls") or []
        return AIMessage(content=content, tool_calls=list(calls))
    if kind == "tool":
        return ToolMessage(
            content=content,
            tool_call_id=str(d.get("tool_call_id") or ""),
            name=str(d.get("name") or ""),
        )
    return HumanMessage(content=content)


def load_real_cases(directory: Path | None = None) -> list[EvalCase]:
    """读入已脱敏并入库的真实轨迹样本。目录不存在就当没有。"""
    folder = directory or real_samples_dir()
    if not folder.exists():
        return []
    cases: list[EvalCase] = []
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001  坏样本不该让整个评测崩掉
            continue
        cases.append(
            EvalCase(
                case_id=str(data.get("case_id", path.stem)),
                title=str(data.get("title", path.stem)),
                profile=str(data.get("profile", "m27")),
                messages=[_message_from_dict(m) for m in data.get("messages", [])],
                facts=[_fact_from_dict(f) for f in data.get("facts", [])],
                force_level=data.get("force_level"),
                source=str(data.get("source", "real")),
                status=str(data.get("status", "") or ""),
                status_reason=str(data.get("status_reason", "") or ""),
                notes=str(data.get("notes", "")),
                probe_question=str(data.get("probe_question", "")),
                probe_answer=str(data.get("probe_answer", "")),
            )
        )
    return cases


def load_all_cases() -> list[EvalCase]:
    """读入全部真实样本：入库样本 + 自动收录样本。

    两边可能撞名（同一个 thread 先被自动收录、后来又被人工入库）——
    这时**以入库样本为准**：人挑过的那份才是权威，自动收录的那份丢弃。
    """
    cases = load_real_cases()
    seen = {c.case_id for c in cases}
    for c in load_real_cases(auto_samples_dir()):
        if c.case_id in seen:
            continue
        seen.add(c.case_id)
        cases.append(c)
    return cases


def find_case(case_id: str, directory: Path | None = None) -> tuple[EvalCase, Path] | None:
    """按 case_id 找到一条样本和它的文件路径（人工入库目录优先）。"""
    for folder in (directory, real_samples_dir(), auto_samples_dir()):
        if folder is None:
            continue
        path = folder / f"{case_id}.json"
        if not path.exists():
            continue
        for case in load_real_cases(folder):
            if case.case_id == case_id:
                return case, path
    return None


def set_case_status(
    case_id: str,
    status: str,
    *,
    reason: str = "",
    directory: Path | None = None,
) -> Path:
    """给一条样本写上人工判定（够格 / 不够格），文件本身保留。

    这是"降级而不是删除"的人工入口：写进样本文件里，
    以后每次评测都按这个判定走，不需要每次重新判。
    """
    if status not in (STATUS_ACTIVE, STATUS_RETIRED):
        raise ValueError(f"status 只能是 {STATUS_ACTIVE!r} 或 {STATUS_RETIRED!r}：{status!r}")
    found = find_case(case_id, directory)
    if found is None:
        raise FileNotFoundError(f"样本库里没有这条样本：{case_id}")
    case, path = found
    case.status = status
    case.status_reason = reason.strip()
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["status"] = case.status
    payload["status_reason"] = case.status_reason
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return path


def audit_cases(
    thresholds: IntakeThresholds | None = None,
    directories: Sequence[Path] | None = None,
) -> list[tuple[EvalCase, object]]:
    """把样本库里每一条样本都过一遍够格判据。

    返回 [(样本, 判定)]，判定里带"够格 / 不够格 + 为什么"。
    人工入库与自动收录两个目录都查。
    """
    from .intake import IntakeVerdict

    folders = list(directories) if directories else [real_samples_dir(), auto_samples_dir()]
    out: list[tuple[EvalCase, IntakeVerdict]] = []
    seen: set[str] = set()
    for folder in folders:
        for case in load_real_cases(folder):
            if case.case_id in seen:
                continue
            seen.add(case.case_id)
            out.append((case, assess_case(case, thresholds)))
    return out


def save_real_case(case: EvalCase, directory: Path | None = None) -> Path:
    """把一个真实轨迹样本脱敏后存盘。

    脱敏时会记下**命中了哪条规则**，写进样本的备注里：
    人一看就知道"这里原来有个客户名"，不用猜是脱敏脱的还是原文就没有。
    """
    from .redact import redact_messages_with_hits, redact_text_with_hits

    folder = directory or real_samples_dir()
    folder.mkdir(parents=True, exist_ok=True)

    messages, hits = redact_messages_with_hits(case.messages)
    facts_payload: list[dict[str, Any]] = []
    for f in case.facts:
        text, found = redact_text_with_hits(f.text)
        for h in found:
            if h not in hits:
                hits.append(h)
        facts_payload.append(
            {
                "kind": f.kind,
                "text": text,
                "must_keep": f.must_keep,
                "origin": f.origin,
            }
        )

    notes = case.notes
    if hits:
        notes = (
            f"{notes}\n脱敏命中规则：{'、'.join(hits)}"
            if notes
            else f"脱敏命中规则：{'、'.join(hits)}"
        )

    payload = {
        "case_id": case.case_id,
        "title": case.title,
        "profile": case.profile,
        "source": case.source,
        "status": case.status,
        "status_reason": case.status_reason,
        "force_level": case.force_level,
        "notes": notes,
        "probe_question": case.probe_question,
        "probe_answer": case.probe_answer,
        "messages": messages,
        "facts": facts_payload,
    }
    path = folder / f"{case.case_id}.json"
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return path


def _safe_thread_id(thread_id: str) -> str:
    """把 thread id 变成能当文件名的样子。"""
    out = "".join(ch if (ch.isalnum() or ch in "._-") else "-" for ch in thread_id)
    return out.strip("-") or "thread"


def _is_human(message: Any) -> bool:
    if isinstance(message, dict):
        return str(message.get("type", "")) == "human"
    return isinstance(message, HumanMessage)


def _facts_from_messages(
    messages: Sequence[Any], *, min_intent_chars: int | None = None
) -> list[KeyFact]:
    """从消息里抽关键事实。

    - 证据指针（路径/行号/sha/错误码）→ 红线，压缩后必须还在；
    - 像样的用户诉求 → 可见性指标，"模型这一轮看不看得见"。

    "像样"的长度门槛与够格判据用的是**同一个**配置值（`min_intent_chars`），
    不写死在这里：否则一条消息在判据那边不算诉求、在事实这边却被记成诉求，
    两把尺子不一样，报告里的"关键诉求可见率"就名不副实了。
    """
    from ..memory.compress import _extract_evidence

    if min_intent_chars is None:
        min_intent_chars = IntakeThresholds.from_config().min_intent_chars

    facts: list[KeyFact] = []
    seen: set[str] = set()
    for i, m in enumerate(messages):
        text = _text_of(m)
        if not text:
            continue
        for pointer in _extract_evidence(text, limit=12):
            if pointer in seen:
                continue
            seen.add(pointer)
            facts.append(
                KeyFact(
                    kind=KIND_EVIDENCE,
                    text=pointer,
                    must_keep=True,
                    origin=f"msg{i}",
                )
            )
        if _is_human(m):
            stripped = text.strip()
            first_line = stripped.splitlines()[0] if stripped else ""
            if first_line and len(stripped) >= min_intent_chars:
                facts.append(
                    KeyFact(
                        kind=KIND_INTENT,
                        text=first_line[:120],
                        must_keep=False,
                        origin=f"msg{i}",
                    )
                )
    return facts


@dataclass
class ExportReport:
    """一次自动收录的结果。

    - `written`：收下了哪些样本（文件路径）；
    - `skipped`：哪些没收，以及为什么没收（业务说法）；
    - `duplicated`：已经有人工入库的样本名，自动收录跳过。
    """

    written: list[Path] = field(default_factory=list)
    skipped: list[tuple[str, list[str]]] = field(default_factory=list)
    duplicated: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.written) + len(self.skipped)

    @property
    def summary(self) -> str:
        return (
            f"收 {len(self.written)} 条，未收 {len(self.skipped)} 条"
            f"（已有入库样本 {len(self.duplicated)} 条）"
        )


@dataclass
class PromotionReport:
    """一次晋级的结果。

    - `promoted`：晋级后的文件路径（没晋级成就是空）；
    - `skipped`：没晋级成的原因（业务说法）；
    - `residual`：重新脱敏后仍疑似敏感的内容（机器认得出的那些）。
    """

    promoted: Path | None = None
    skipped: list[str] = field(default_factory=list)
    residual: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.promoted is not None

    @property
    def summary(self) -> str:
        if self.ok:
            return "已晋级为人工入库样本"
        return "未晋级：" + "；".join(self.skipped)


def promote_case(
    case_id: str,
    *,
    note: str = "",
    directory: Path | None = None,
) -> PromotionReport:
    """把一条自动收录的样本晋级为人工入库样本。

    自动收录负责"广撒网捞真样本"，晋级负责"精挑细选钉基线"——
    两条路合成一条完整的流水线。晋级做三件事：

    1. **再脱敏一次**：自动收录时脱过一遍，但人可能手工改过文件，
       改的过程里手滑贴进密钥是常事。晋级时重新过一遍脱敏。
    2. **够格复核**：不够格的样本不值得钉进基线（它只会稀释指标）。
    3. **换身份**：落进 `eval/samples/real/`（进版本管理），
       来源标成人工，状态标成"人工认定够格"——判据不再推翻这个决定。

    业务机密（客户名、金额、内部地址）机器认不出，那部分靠人过一眼：
    晋级前请自己看一眼样本内容。
    """
    from .redact import looks_sensitive

    report = PromotionReport()

    found = find_case(case_id, directory or auto_samples_dir())
    if found is None:
        report.skipped.append(f"自动收录目录里没有这条样本：{case_id}")
        return report
    case, path = found

    if case.source != "auto":
        report.skipped.append("这条已经是人工入库样本了，不需要晋级")
        return report

    # 够格复核：判据 + 人工豁免都认，才值得钉进基线
    verdict = assess_case(case)
    if not verdict.ok:
        report.skipped.append("按够格判据不够格：" + "；".join(verdict.reasons))
        return report

    # 再脱敏一次：人可能手工改过文件，手滑贴进密钥是常事。
    # 落盘时 save_real_case 会统一脱敏，这里只负责**检查**脱敏后还剩什么。
    for msg in case.messages:
        content = msg.get("content", "") if isinstance(msg, dict) else getattr(msg, "content", "")
        if not isinstance(content, str) or not content:
            continue
        if looks_sensitive(redact_text(content)):
            report.residual.append(content[:60])

    case.source = "real"
    case.status = STATUS_ACTIVE
    case.status_reason = note.strip() or "人工晋级"
    if note.strip():
        case.notes = (case.notes + f"\n晋级备注：{note.strip()}").strip()

    target = save_real_case(case, real_samples_dir())
    # 自动目录里那份删掉：内容已经进了人工目录，留着只是同一份对话存两遍
    try:
        path.unlink()
    except OSError:
        pass
    report.promoted = target
    return report


def export_real_cases(
    thread_ids: Sequence[str],
    *,
    store=None,
    directory: Path | None = None,
    thresholds: IntakeThresholds | None = None,
) -> ExportReport:
    """从状态库捞真实对话，脱敏后落成评测样本。

    做法：取该 thread 最后一个 checkpoint 的完整消息序列，转成样本。
    证据指针从消息里自动抽（路径:行号 / sha / 错误码），
    人类消息里的诉求标成 intent——这是"该被提升到 L1"的信号。

    **够格判据**（见 intake.py）：冒烟测试对话（"你好""说句话"那种）
    不进评测集——它们只会稀释红线存活率，让评测集看着热闹、实际测不出东西。
    不够格的对话会被拒，并说明为什么拒。

    默认落到 `eval/samples/auto/`（运行产物）：和人工入库的样本分开，
    免得自动捞的样本盖掉人挑过的那份。
    """
    from ..checkpoint.store import get_store

    st = store or get_store()
    folder = directory or auto_samples_dir()
    th = thresholds or IntakeThresholds.from_config()
    report = ExportReport()

    # 人工入库的样本优先：撞名就不重复收
    curated = {c.case_id for c in load_real_cases(real_samples_dir())}

    for tid in thread_ids:
        latest = st.latest(tid)
        if latest is None:
            report.skipped.append((tid, ["状态库里没有这个线程的记录"]))
            continue
        values = latest.checkpoint.get("channel_values", {}) or {}
        raw_messages = values.get("messages", []) or []
        messages = [_message_from_dict(m) if isinstance(m, dict) else m for m in raw_messages]

        verdict = assess_intake(messages, th)
        if not verdict.ok:
            report.skipped.append((tid, verdict.reasons))
            continue

        case_id = f"real-{_safe_thread_id(tid)}"
        if case_id in curated:
            report.duplicated.append(tid)
            continue

        facts = _facts_from_messages(messages)
        case = EvalCase(
            case_id=case_id,
            title=f"真实轨迹 {tid}",
            profile="m27",
            messages=messages,
            facts=facts,
            force_level="L3",
            source="auto",
            notes=(
                "从状态库自动收录的真实对话，已脱敏。"
                f"消息 {verdict.stats['messages']} 条、"
                f"诉求 {verdict.stats['intents']} 条、"
                f"证据指针 {verdict.stats['evidence']} 条。"
            ),
        )
        report.written.append(save_real_case(case, folder))

    return report


def pending_real_threads(
    *,
    store=None,
    thresholds: IntakeThresholds | None = None,
) -> list[str]:
    """状态库里够格、但还没收进样本库的对话（thread id 列表）。

    **只看，不写盘**：主人问"我攒够了吗"这个问题，不该顺手改他的样本库。
    这条判据和真正收录时用的是同一把尺子（`assess_intake`），
    所以"这里说有 3 条没收"和"跑的时候真会收 3 条"是一回事。
    """
    from ..checkpoint.store import get_store

    st = store or get_store()
    th = thresholds or IntakeThresholds.from_config()

    # 状态库还没建出来时不要顺手建一个——"问一句攒够了吗"不该留下痕迹
    if st.backend == "sqlite" and not Path(st.db_path).exists():
        return []

    existing = {c.case_id for c in load_all_cases()}

    out: list[str] = []
    for row in st.list_threads():
        tid = str(row.get("thread_id", "") or "")
        if not tid:
            continue
        # 已经收过的（人工入库或自动收录）不再算"待收录"
        if f"real-{_safe_thread_id(tid)}" in existing:
            continue
        latest = st.latest(tid)
        if latest is None:
            continue
        values = latest.checkpoint.get("channel_values", {}) or {}
        raw = values.get("messages", []) or []
        messages = [_message_from_dict(m) if isinstance(m, dict) else m for m in raw]
        if assess_intake(messages, th).ok:
            out.append(tid)
    return out


def harvest_new_cases(
    *,
    store=None,
    thresholds: IntakeThresholds | None = None,
    directory: Path | None = None,
) -> ExportReport:
    """把状态库里**还没收过**的够格对话收进自动收录目录。

    与 `export_real_cases` 的区别：那个是"把这些线程都导一遍"（已收过的会重写），
    这个是"只收没收过的"——已经收过的不再动它，"这一轮新攒了多少"才说得清。
    """
    from ..checkpoint.store import get_store

    st = store or get_store()
    folder = directory or auto_samples_dir()
    if st.backend == "sqlite" and not Path(st.db_path).exists():
        return ExportReport()

    existing = {c.case_id for c in load_all_cases()}

    fresh: list[str] = []
    for row in st.list_threads():
        tid = str(row.get("thread_id", "") or "")
        if not tid:
            continue
        if f"real-{_safe_thread_id(tid)}" in existing:
            continue
        fresh.append(tid)

    return export_real_cases(
        fresh, store=st, directory=folder, thresholds=thresholds
    )


def _text_of(message: Any) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            parts.append(str(item.get("text", "")) if isinstance(item, dict) else str(item))
        return "\n".join(parts)
    return str(content)
