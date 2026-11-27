"""压缩保真度评测集。

用途：量化"压缩历史之后，关键约束有没有被摘丢"。
这一层只负责**测量**，不修改压缩策略——策略改动是另一次独立决策。

模块分工：
- spec.py    数据结构与判定口径
- redact.py  脱敏（真实轨迹入库前必须过一遍）
- intake.py  够格判据（什么样的真实对话值得进评测集）
- cases.py   合成样本生成 + 真实轨迹样本存取
- judge.py   判定：信息还在不在
- runner.py  执行
- report.py  报告输出
"""
from __future__ import annotations

from .cases import (
    ExportReport,
    export_real_cases,
    load_all_cases,
    load_real_cases,
    save_real_case,
    synthetic_cases,
)
from .intake import IntakeThresholds, IntakeVerdict, assess_intake
from .judge import judge_case, normalize
from .report import render_json, render_markdown, write_report
from .runner import run_case, run_eval
from .spec import (
    KIND_CONSTITUTION,
    KIND_EVIDENCE,
    KIND_INTENT,
    KIND_LEDGER,
    KIND_PROMOTE,
    CaseResult,
    EvalCase,
    EvalReport,
    FactOutcome,
    KeyFact,
)

__all__ = [
    "CaseResult",
    "EvalCase",
    "EvalReport",
    "ExportReport",
    "FactOutcome",
    "IntakeThresholds",
    "IntakeVerdict",
    "KeyFact",
    "KIND_CONSTITUTION",
    "KIND_EVIDENCE",
    "KIND_INTENT",
    "KIND_LEDGER",
    "KIND_PROMOTE",
    "assess_intake",
    "export_real_cases",
    "judge_case",
    "load_all_cases",
    "load_real_cases",
    "normalize",
    "render_json",
    "render_markdown",
    "run_case",
    "run_eval",
    "save_real_case",
    "synthetic_cases",
    "write_report",
]
