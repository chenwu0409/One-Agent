"""阶段一：开发文档清单检查。

这个仓库把"当前生效的文档是哪几份"当作硬约束：根规范里有一张登记表，
每份文档的编号和版本号都要对得上，改了文档不改登记表就不算改完。
这一步跑的是仓库自带的检查脚本（它不导入产品代码，只看文档本身）。

失败就是登记表和实际文档对不上，直接让流水线红。
"""

from __future__ import annotations

from pathlib import Path

from ..config import CIConfig
from ..runner import Stage, StageResult
from . import _util


class DocRegistryStage(Stage):
    name = "doc-registry"
    title = "开发文档清单检查"

    def run(self, config: CIConfig) -> StageResult:
        script = Path(config.repo_root) / "scripts" / "check_development_docs.py"
        if not script.is_file():
            return StageResult(
                name=self.name,
                status="fail",
                summary=f"找不到检查脚本：{script}",
            )

        proc = _util.run(
            [_util.python_exe(), str(script), "--root", str(config.repo_root)],
            cwd=Path(config.repo_root),
            timeout=300,
        )
        details = _util.tail(proc.stdout + "\n" + proc.stderr, 40)
        if proc.returncode == 0:
            return StageResult(
                name=self.name,
                status="pass",
                summary="文档登记表与实际文档一致",
                details=details,
            )
        return StageResult(
            name=self.name,
            status="fail",
            summary=f"文档登记表对不上（退出码 {proc.returncode}）",
            details=details,
        )
