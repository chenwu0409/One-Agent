"""压缩质量判定：这次压缩到底算不算有收益。

为什么要有这一层：
压缩的"量"（省了多少 token）不等于"值"。压掉一堆工具噪音，省得多但没价值；
压掉一条用户明确约束，省得少却是净亏。所以收益要按"量 × 质"算，不能只看压缩率。

质怎么判：全部用运行时就有的信号，不额外调用模型（都是本地字符串比对，毫秒级）：

- **红线级**：证据指针被改写或被截断、宪法条款被改写、用户明确约束丢失
  → 这次压缩有害：收益按 0 计，并且**不采用**（不挂摘要卡、不截断历史，
  原始内容仍在归档里可回溯，任务继续往下跑）。
- **一般级**：摘要卡结构缺项、摘要过短
  → 仍然采用，但收益打折（系数 0.5）。
- **合格**：系数 1。

同一把尺子同时给运行时决策和离线评测用（compress.verify_digest 转到这里），
避免线上判一套、评测判另一套，很快漂移。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# 质量系数：一次压缩的"值"就是它的量的这个倍数
FACTOR_OK = 1.0
FACTOR_DEGRADED = 0.5
FACTOR_REJECTED = 0.0

# 判定结论
VERDICT_OK = "ok"
VERDICT_DEGRADED = "degraded"
VERDICT_REJECTED = "rejected"

# 宪法条款行："- C3 …"。摘要卡里改写了就要判红线。
_CLAUSE_RE = re.compile(r"^-\s*C\d+")


@dataclass
class Assessment:
    """一次压缩的质量判定结果。"""

    verdict: str = VERDICT_OK
    factor: float = FACTOR_OK
    problems: list[str] = field(default_factory=list)
    red_lines: list[str] = field(default_factory=list)

    @property
    def rejected(self) -> bool:
        """这次压缩有害，不该采用。"""
        return self.verdict == VERDICT_REJECTED

    @property
    def degraded(self) -> bool:
        """能用，但收益要打折。"""
        return self.verdict == VERDICT_DEGRADED

    def as_dict(self) -> dict[str, object]:
        return {
            "verdict": self.verdict,
            "factor": self.factor,
            "problems": list(self.problems),
            "red_lines": list(self.red_lines),
        }


def assess(
    digest: str,
    *,
    original_text: str = "",
    constitution_text: str = "",
    constraints: tuple[str, ...] | list[str] = (),
) -> Assessment:
    """判定一份摘要卡的质量。

    original_text：被摘要的原文。给了就检查"证据指针必须与原文逐字一致"。
    constitution_text：宪法原文。给了就检查"摘要卡没改写 C 编号条款"。
    constraints：被摘要掉的那一段里，用户明确说过的约束句。
        给了就检查"这些约束还留在摘要卡里"——它们是最容易被模型违反的东西。
    """
    from .compress import digest_pointers, pointer_is_truncated

    problems: list[str] = []
    red_lines: list[str] = []

    # —— 一般级：摘要卡结构与体量 ——
    if "constitution.md" not in digest:
        problems.append("摘要未指向宪法层，约束可能丢失")
    if "decisions.md" not in digest:
        problems.append("摘要未指向决策日志")
    if "refuted.md" not in digest:
        problems.append("摘要未指向已证伪清单")
    if "原文分片" not in digest:
        problems.append("摘要未标注原文分片，无法回溯")
    if len(digest) < 200:
        problems.append("摘要过短，可能丢失阶段结论")

    # —— 红线级 1：证据指针必须与原文逐字一致 ——
    # 改写过的指针（行号错一位、路径被截断）比没有指针更危险——
    # 模型会拿着错的路径去找文件，找不到还以为文件不存在。
    if original_text:
        for pointer in digest_pointers(digest):
            if pointer not in original_text:
                red_lines.append(f"摘要卡的证据指针与原文不一致: {pointer}")
            elif pointer_is_truncated(pointer, original_text):
                red_lines.append(f"摘要卡的证据指针被截断: {pointer}")

    # —— 红线级 2：宪法条款不许改写 ——
    if constitution_text:
        original_clauses = {
            line.strip()
            for line in constitution_text.splitlines()
            if _CLAUSE_RE.match(line.strip())
        }
        for line in digest.splitlines():
            s = line.strip()
            if not _CLAUSE_RE.match(s):
                continue
            if s not in original_clauses:
                red_lines.append(f"摘要卡改写了宪法条款: {s}")

    # —— 红线级 3：用户明确约束必须还在摘要卡里 ——
    for item in constraints:
        if item and item not in digest:
            red_lines.append(f"摘要卡丢失用户明确约束: {item[:40]}")

    problems.extend(red_lines)
    if red_lines:
        return Assessment(VERDICT_REJECTED, FACTOR_REJECTED, problems, red_lines)
    if problems:
        return Assessment(VERDICT_DEGRADED, FACTOR_DEGRADED, problems, [])
    return Assessment(VERDICT_OK, FACTOR_OK, [], [])
