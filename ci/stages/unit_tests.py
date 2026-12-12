"""阶段五：回归测试。

跑的是经过实测的那一组测试文件：覆盖鉴权与租户隔离、对外契约、令牌、
租户治理、脱敏规则、开发文档清单、工作台多身份、SDK、运维、评测、
沙箱、模型、流水线自身与本地门禁这十四块。

为什么不跑全量：全量两千多项、单次五十多分钟，而且有几组是真连外部
服务的长跑用例——把它挂在 PR 门禁上，门禁就永远等不到结论。跑全量的
命令在 :data:`FULL_SUITE_COMMAND` 里，发布前照那条跑。

选用哪一组由 ``CI_TEST_SELECTION`` 决定：``scoped``（默认，门禁用）或
``full``（全量）。
"""

from __future__ import annotations

import os
from pathlib import Path

from ..config import CIConfig
from ..runner import Stage, StageResult
from . import _util

# 门禁默认跑的这一组（实测：223 项，约 1.5 分钟）
SCOPED_TESTS: tuple[str, ...] = (
    "tests/test_api_tenancy.py",
    "tests/test_contract.py",
    "tests/test_tokens.py",
    "tests/test_tenant_admin.py",
    "tests/test_eval_redact.py",
    "tests/test_development_docs.py",
    "tests/test_workbench_multi_identity.py",
    "tests/test_desktop_release.py",
    "tests/test_sdk.py",
    "tests/test_ops.py",
    "tests/test_eval.py",
    "tests/test_sandbox.py",
    "tests/test_models.py",
    "tests/test_ci_pipeline.py",
    "tests/test_ci_gate.py",
)

FULL_SUITE_COMMAND = "python -m pytest -q"

SELECTION_ENV = "CI_TEST_SELECTION"


class UnitTestStage(Stage):
    name = "tests"
    title = "回归测试"

    def run(self, config: CIConfig) -> StageResult:
        root = Path(config.repo_root)
        selection = (os.environ.get(SELECTION_ENV) or "scoped").strip().lower()
        details: list[str] = []

        if selection in {"full", "all"}:
            targets: list[str] = []
            details.append("选用范围：全量（会跑很久，门禁上不建议）")
        elif selection in {"scoped", "gate", ""}:
            targets = list(SCOPED_TESTS)
            details.append(
                f"选用范围：门禁组（{len(targets)} 个测试文件，实测约 1.5 分钟）"
            )
        else:
            return StageResult(
                name=self.name,
                status="fail",
                summary=f"{SELECTION_ENV} 认不出来：{selection!r}（可用：scoped / full）",
                details=details,
            )

        missing = [t for t in targets if not (root / t).is_file()]
        if missing:
            return StageResult(
                name=self.name,
                status="fail",
                summary="选用的测试文件不存在",
                details=[f"  缺少：{m}" for m in missing],
            )

        argv = [_util.python_exe(), "-m", "pytest", "-q", *targets]
        proc = _util.run(argv, cwd=root, timeout=config.stage_timeout_s)
        output = (proc.stdout or "") + "\n" + (proc.stderr or "")
        details.extend(_util.tail(output, 40))

        if proc.returncode == 0:
            return StageResult(
                name=self.name,
                status="pass",
                summary="回归测试全部通过",
                details=details,
            )
        return StageResult(
            name=self.name,
            status="fail",
            summary=f"回归测试未通过（退出码 {proc.returncode}）",
            details=details,
        )
