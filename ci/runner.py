"""流水线执行器：把若干阶段依次跑完，汇总成一个结论。

每个阶段自己判定通过与否，跑完就出结论。执行器只负责三件事：
按顺序调起来、把结论记下来、最后给出总判定和退出码。

退出码
------
0  全部通过（被跳过的阶段只有在本地模式下才允许出现）
1  有阶段失败
2  流水线本身跑不起来（配置错、目录不存在这类）
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

from .config import CIConfig

STATUS_PASS = "pass"
STATUS_FAIL = "fail"
STATUS_SKIP = "skip"

_STATUS_MARK = {STATUS_PASS: "通过", STATUS_FAIL: "失败", STATUS_SKIP: "跳过"}


@dataclass
class StageResult:
    """一个阶段的结论。"""

    name: str
    status: str
    summary: str = ""
    details: list[str] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def failed(self) -> bool:
        return self.status == STATUS_FAIL

    @property
    def skipped(self) -> bool:
        return self.status == STATUS_SKIP

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "status": self.status,
            "summary": self.summary,
            "details": list(self.details),
            "seconds": round(self.seconds, 2),
        }


class Stage:
    """流水线阶段。

    子类实现 :meth:`run`，返回 :class:`StageResult`。阶段自己不抛异常去表达
    "没过"——用返回值说，过与没过在汇总时才分得清。
    """

    name: str = ""
    title: str = ""

    def run(self, config: CIConfig) -> StageResult:  # pragma: no cover - 抽象
        raise NotImplementedError

    def describe(self) -> str:
        return self.title or self.name


def _print(line: str = "") -> None:
    print(line, flush=True)


class Runner:
    """按顺序执行阶段并汇总结论。"""

    def __init__(self, config: CIConfig, stages: Sequence[Stage]) -> None:
        self.config = config
        self.stages = list(stages)
        self.results: list[StageResult] = []

    # -- 阶段筛选 ---------------------------------------------------------
    def _selected(self) -> list[Stage]:
        wanted = set(self.config.selected_stages)
        if not wanted:
            return list(self.stages)
        picked = [s for s in self.stages if s.name in wanted]
        known = {s.name for s in self.stages}
        unknown = sorted(wanted - known)
        if unknown:
            raise ValueError(f"没有这些阶段：{', '.join(unknown)}")
        return picked

    # -- 执行 -------------------------------------------------------------
    def run(self) -> int:
        stages = self._selected()
        _print("=" * 72)
        _print("One Agent 持续集成流水线")
        _print(f"模式：{self.config.mode}    仓库：{self.config.repo_root}")
        _print(f"阶段：{', '.join(s.name for s in stages)}")
        _print("=" * 72)

        for stage in stages:
            _print()
            _print(f"▶ {stage.describe()}  [{stage.name}]")
            started = time.monotonic()
            try:
                result = stage.run(self.config)
            except Exception as exc:  # noqa: BLE001 - 阶段崩了也算这一阶段没过
                result = StageResult(
                    name=stage.name,
                    status=STATUS_FAIL,
                    summary=f"阶段自身出错：{type(exc).__name__}: {exc}",
                )
            result.seconds = time.monotonic() - started
            self.results.append(result)

            for line in result.details:
                _print(f"    {line}")
            mark = _STATUS_MARK.get(result.status, result.status)
            _print(
                f"  {mark}（{result.seconds:.1f} 秒）"
                + (f" — {result.summary}" if result.summary else "")
            )

            if result.failed and self.config.fail_fast:
                _print()
                _print("按要求在第一个失败处停下。")
                break

        return self._report()

    # -- 汇总 -------------------------------------------------------------
    def _report(self) -> int:
        failed = [r for r in self.results if r.failed]
        skipped = [r for r in self.results if r.skipped]

        _print()
        _print("=" * 72)
        for result in self.results:
            mark = _STATUS_MARK.get(result.status, result.status)
            _print(f"  {mark:<4} {result.name:<16} {result.summary}")
        _print("-" * 72)

        if skipped and self.config.strict:
            # 托管模式：没跑起来等于没通过
            _print(
                f"托管运行器口径：{len(skipped)} 个阶段被跳过，按失败计。"
            )
            _print("=" * 72)
            self._write_report(failed + skipped)
            self._write_step_summary()
            return 1

        if failed:
            _print(f"结论：不通过（{len(failed)} 个阶段失败）。")
            _print("=" * 72)
            self._write_report(failed)
            self._write_step_summary()
            return 1

        note = f"，{len(skipped)} 个阶段跳过" if skipped else ""
        _print(f"结论：通过{note}。")
        _print("=" * 72)
        self._write_report([])
        self._write_step_summary()
        return 0

    def _write_report(self, problems: list[StageResult]) -> None:
        path = self.config.json_report
        if path is None:
            return
        payload = {
            "mode": self.config.mode,
            "repo_root": str(self.config.repo_root),
            "results": [r.as_dict() for r in self.results],
            "failed": [r.name for r in problems],
        }
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _write_step_summary(self) -> None:
        """把结论写进作业摘要（GitHub Actions 页面上的那一栏）。

        为什么要有这条：作业产物（artifact）的存储额度是账号层面的配额，
        额度用尽时上传会失败——那是配额问题，不是门禁结论。结论必须另有一条
        不受配额影响的通道，否则会出现"六项检查全过、作业却红了"这种
        自相矛盾的局面。本机跑时没有这个环境变量，什么都不做。
        """
        target = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
        if not target:
            return
        failed = {r.name for r in self.results if r.failed}
        skipped = {r.name for r in self.results if r.skipped}
        lines = [
            "### 持续集成门禁结论",
            "",
            f"模式：{self.config.mode}｜阶段数：{len(self.results)}",
            "",
            "| 阶段 | 结论 | 耗时（秒） | 说明 |",
            "|---|---|---|---|",
        ]
        for result in self.results:
            mark = _STATUS_MARK.get(result.status, result.status)
            lines.append(
                f"| {result.name} | {mark} | {result.seconds:.1f} | {result.summary} |"
            )
        lines.append("")
        if failed:
            lines.append(f"**不通过**：{len(failed)} 个阶段失败。")
        elif skipped:
            lines.append(f"**通过**（{len(skipped)} 个阶段跳过）。")
        else:
            lines.append("**通过**：全部阶段通过。")
        lines.append("")
        try:
            with open(target, "a", encoding="utf-8") as stream:
                stream.write("\n".join(lines))
        except OSError:
            # 摘要写不进去不该让流水线崩——结论在日志和 JSON 报告里都有。
            pass


def build_stages() -> list[Stage]:
    """按固定顺序装好全部阶段。"""
    from .stages import doc_registry, dast, privacy_scan, sast, secret_scan, unit_tests

    return [
        doc_registry.DocRegistryStage(),
        secret_scan.SecretScanStage(),
        privacy_scan.PrivacyScanStage(),
        sast.SastStage(),
        unit_tests.UnitTestStage(),
        dast.DastStage(),
    ]


def run_pipeline(
    config: CIConfig,
    stage_factory: Callable[[], Sequence[Stage]] | None = None,
) -> int:
    """跑完整条流水线，返回退出码。"""
    stages = stage_factory() if stage_factory else build_stages()
    return Runner(config, stages).run()
