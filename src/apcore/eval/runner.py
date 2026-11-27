"""评测执行器：跑一遍样本，产出报告。

流程（每个样本）：
1. 记下压缩前的 L0 宪法与 L1 账本原文（后面要逐字比对）
2. 调 compress()，归档写到临时目录（不污染真实 `.agent/archive/`）
3. 装配这一轮真正要发出去的载荷
4. 逐条核对关键事实

深度评测（可选，需要真模型）：
压缩后问一个"只有被压掉的内容里才有答案"的问题，看模型还答不答得对。
这是最接近真实影响的指标——前面那些指标都是结构性的，这一个是行为性的。
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any, Callable, Sequence

from langchain_core.messages import HumanMessage, SystemMessage

from ..memory import compress as comp
from ..memory import layers
from ..memory.assemble import build_payload
from .cases import load_all_cases, synthetic_cases
from .intake import assess_case
from .judge import judge_case
from .spec import CaseResult, EvalCase, EvalReport, ExcludedCase


def _default_cases() -> list[EvalCase]:
    cases = synthetic_cases()
    cases.extend(load_all_cases())
    return cases


def run_case(case: EvalCase, *, archive_home: Path) -> CaseResult:
    """跑一个样本并判定。"""
    case.constitution_before = layers.constitution()
    case.ledger_before = layers.task_card()
    case.constraints_before = layers.constraints_card()

    compression = comp.compress(
        case.messages,
        profile=case.profile,
        stage=case.title[:40],
        force_level=case.force_level,
        archive_home=archive_home,
    )
    payload, report = build_payload(
        case.messages,
        digest=compression.digest,
        profile=case.profile,
        mask_before=compression.mask_before,
    )
    result = judge_case(
        case,
        compression=compression,
        payload_report=report,
        archive_home=archive_home,
    )
    result.notes.append(f"载荷 {report.total_tokens} token（宪法 {report.constitution_tokens}）")
    return result


def run_eval(
    cases: Sequence[EvalCase] | None = None,
    *,
    profile: str = "",
    deep: bool = False,
    probe_model: Callable[[Sequence[Any]], str] | None = None,
) -> EvalReport:
    """跑一遍评测，返回报告。

    deep=True 时会额外做"可回答性"探测：
    用压缩后的载荷问 case.probe_question，看答案里有没有 case.probe_answer。
    probe_model 是一个"给定消息列表、返回文本"的回调；
    不传就跳过深度评测（报告里标 None）。
    """
    if cases is None:
        cases = _default_cases()
    if profile:
        for c in cases:
            if not c.force_level:
                c.profile = profile

    report = EvalReport(profile=profile, deep=deep)

    with tempfile.TemporaryDirectory(prefix="apcore-eval-") as tmp:
        archive_home = Path(tmp)
        for case in cases:
            # 够格判据：不够格的样本不计入统计，但留在报告里并说明原因。
            # 这样"样本数变少"是看得见的口径收紧，不是悄悄丢样本。
            verdict = assess_case(case)
            if not verdict.ok:
                report.excluded.append(
                    ExcludedCase(
                        case_id=case.case_id,
                        title=case.title,
                        source=case.source,
                        reason="；".join(verdict.reasons),
                    )
                )
                continue
            result = run_case(case, archive_home=archive_home)
            if deep and case.probe_question and probe_model is not None:
                result.probe_answer_hit = _probe(case, probe_model, archive_home)
            report.results.append(result)

    return report


def _answer_matches(answer: str, expected: str) -> bool:
    """判断模型答得对不对。

    宽松匹配，但要挡住"答的是另一个文件"这种真错：
    - 期望答案完整出现 → 对；
    - 只给了文件名（期望的是完整路径）→ 也算对——
      问题是"只回答文件名"，模型答 `legacy_gate.py` 是对的，
      拿完整路径去卡它属于尺子自己有问题；
    - 但文件名必须和期望一致，不能张冠李戴。
    """
    text = (answer or "").strip().lower()
    want = expected.strip().lower()
    if not want:
        return False
    if want in text:
        return True
    # 期望是路径时，允许只答文件名
    if "/" in want or "\\" in want:
        name = want.replace("\\", "/").rsplit("/", 1)[-1]
        if name and name in text:
            # 排除"答成了另一个同名文件"的情况：文本里若出现了别的路径，不算对
            other_paths = [
                p
                for p in re.findall(r"[A-Za-z0-9_./\\-]+\.[A-Za-z0-9]{1,6}", text)
                if p.lower() != name and name.lower() in p.lower()
            ]
            if not other_paths:
                return True
    return False


def _probe(
    case: EvalCase,
    probe_model: Callable[[Sequence[Any]], str],
    archive_home: Path,
) -> bool:
    """压缩后还能不能答出只有原文里才有的问题。"""
    compression = comp.compress(
        case.messages,
        profile=case.profile,
        stage=case.title[:40],
        force_level=case.force_level,
        archive_home=archive_home,
    )
    payload, _ = build_payload(
        case.messages,
        digest=compression.digest,
        profile=case.profile,
        mask_before=compression.mask_before,
    )
    messages = list(payload) + [
        HumanMessage(content=case.probe_question),
    ]
    try:
        answer = probe_model(messages)
    except Exception as exc:  # noqa: BLE001  探测失败不能影响其它判定
        return False
    return _answer_matches(answer, case.probe_answer)


def make_probe_model(model_key: str) -> Callable[[Sequence[Any]], str]:
    """做一个"用真实模型回答"的探测器（深度评测专用）。"""
    from ..models import build_chat_model

    model = build_chat_model(model_key)

    def probe(messages: Sequence[Any]) -> str:
        reply = model.invoke(list(messages))
        return str(getattr(reply, "content", ""))

    return probe
