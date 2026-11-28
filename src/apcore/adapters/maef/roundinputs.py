"""一轮真实 MAEF 运行需要的输入（宿主给的那一份）。

真实链路（2026-11-27 源码核对 ＋ 实跑确认）：

```
work-loop package  --profile <常设授权档> --run-id --project-dir --native-binary
                    --instruction-file --provider --model --instance-port --core-port
                    --task-ref <任务卡> [--runtime-root] [--install-root] [--budget]
                    [--project-ref] [--accepted-dependency-exception]
      ↓ 产出草案轮次配置 materials/spec/round-spec.json
work-loop prepare  --spec <草案> --request <原话文件> --provider --model --choice-source
      ↓ 产出冻结材料 materials/managed/{task-input.md, work-loop.config.json, round-spec.json, opencode.json}
work-loop approval --spec <冻结的> --owner-words <文件> --answer-source <文本> --out <文件>
work-loop plan     --spec <冻结的> --approval <文件>
work-loop run      --spec <冻结的> --approval <文件>
```

**这些输入不是 One Agent 能编出来的**：常设授权档、任务卡、原生运行时、
指令文件、模型路线都是**主人那边的事实**。缺一项就得如实说缺，
不能拿占位值凑——凑出来的轮次跑的是另一个目标。

所以这一层做两件事：

1. 把这些输入**收成一份结构**（`RoundInputs`），缺项在提交前就报出来；
2. 从 `config/maef.yaml` 的 `maef.round:` 读默认值，允许请求时逐项覆盖。

**一个真实链路的坑**：`accepted_dependency_exception` 在契约里是必填且
**不能为空**（`minLength: 1`）。`package` 不给这个参数时会写成空串，
于是 `prepare` 读轮次配置直接拒（`prepare_refused`）。所以这一层默认带上
一个**如实的**取值（"none"＝本轮不接受任何依赖例外），而不是留空。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# 缺一项就报这一条
REQUIRED_FIELDS = (
    "profile",
    "run_id",
    "project_dir",
    "task_ref",
    "provider",
    "model",
    "instance_port",
    "core_port",
    "native_binary",
    "instruction_file",
)


class RoundInputError(ValueError):
    """一轮运行的输入不齐（缺项、写法不对、路径不存在）。"""


@dataclass
class RoundInputs:
    """一轮真实运行需要的宿主输入。"""

    profile: str = ""
    run_id: str = ""
    project_dir: str = ""
    task_ref: str = ""
    provider: str = ""
    model: str = ""
    instance_port: int = 0
    core_port: int = 0
    native_binary: str = ""
    instruction_file: str = ""
    runtime_root: str = ""
    install_root: str = ""
    project_ref: str = ""
    budget: int = 16
    # 本轮接受的依赖例外。契约要求它非空；"none"＝本轮不接受任何依赖例外。
    accepted_dependency_exception: str = "none"
    # 本轮主人接受的风险（风险名清单）。
    # MAEF 的批准检查要求：批准记录里的风险清单与**这一轮列出的风险完全一致**，
    # 所以这份清单在备料时写进轮次配置，批准时原样带上——两处必须是同一份。
    accepted_risks: list[str] = field(default_factory=list)
    # 模型选择的来源（MAEF 要求它非空：没有来源的模型选择等于没选）
    choice_source: str = ""
    # 只读收窄与厂商调用目标（`role:rule` / `role:n`）
    read_only_write: list[str] = field(default_factory=list)
    vendor_call_targets: list[str] = field(default_factory=list)
    exclude_commands: list[str] = field(default_factory=list)

    # -- 检查 -------------------------------------------------------------

    def validate(self) -> list[str]:
        """问题清单（空 = 齐了）。缺项要说清楚缺哪一个。"""
        problems: list[str] = []
        for name in REQUIRED_FIELDS:
            value = getattr(self, name)
            if value in (None, "", 0):
                problems.append(f"缺这一轮运行的输入：{name}")
        for name in ("instance_port", "core_port"):
            port = getattr(self, name)
            if port and not (1024 <= int(port) <= 65535):
                problems.append(f"{name} 必须在 1024-65535 之间")
        if (
            self.instance_port
            and self.instance_port == self.core_port
        ):
            problems.append("实例端口与 Core 端口不能相同")
        if self.budget is not None and int(self.budget) < 1:
            problems.append("预算次数至少是 1")
        if not str(self.choice_source or "").strip():
            problems.append(
                "缺模型选择的来源（choice_source）：MAEF 要求模型选择写明来源，"
                "没有来源的模型选择等于没选"
            )
        if not [str(x).strip() for x in (self.accepted_risks or []) if str(x).strip()]:
            problems.append(
                "缺这一轮接受的风险清单（accepted_risks）：MAEF 要求批准记录"
                "带上这一轮列出的风险，不写清楚主人接受了哪些风险，这一轮批不了"
            )
        for label, path in (
            ("常设授权档", self.profile),
            ("原生运行时", self.native_binary),
            ("指令文件", self.instruction_file),
        ):
            if path and not Path(path).exists():
                problems.append(f"{label}不存在：{path}")
        if self.project_dir and not Path(self.project_dir).is_dir():
            problems.append(f"项目目录不存在：{self.project_dir}")
        return problems

    def require_valid(self) -> None:
        problems = self.validate()
        if problems:
            raise RoundInputError("；".join(problems))

    def as_dict(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "run_id": self.run_id,
            "project_dir": self.project_dir,
            "task_ref": self.task_ref,
            "provider": self.provider,
            "model": self.model,
            "instance_port": self.instance_port,
            "core_port": self.core_port,
            "native_binary": self.native_binary,
            "instruction_file": self.instruction_file,
            "runtime_root": self.runtime_root,
            "install_root": self.install_root,
            "project_ref": self.project_ref,
            "budget": self.budget,
            "accepted_dependency_exception": self.accepted_dependency_exception,
            "accepted_risks": list(self.accepted_risks),
            "choice_source": self.choice_source,
            "read_only_write": list(self.read_only_write),
            "vendor_call_targets": list(self.vendor_call_targets),
            "exclude_commands": list(self.exclude_commands),
        }


def from_config(overrides: dict[str, Any] | None = None) -> RoundInputs:
    """从 `config/maef.yaml` 的 `maef.round:` 读默认输入，再逐项覆盖。

    **空值不覆盖**：请求里没填的项（空串 / 0 / None）算"没给"，
    仍然用配置里的值——不能让一个空字段把配置顶掉。
    """
    try:
        from ...settings import load_maef_config

        cfg = load_maef_config() or {}
    except Exception:  # noqa: BLE001 - 配置读不到就当没配
        cfg = {}
    section = dict((cfg.get("maef") or {}).get("round") or {})
    clean_overrides = {
        k: v for k, v in (overrides or {}).items() if v not in (None, "", 0)
    }
    section.update(clean_overrides)
    known = {f.name for f in RoundInputs.__dataclass_fields__.values()}  # type: ignore[attr-defined]
    clean = {k: v for k, v in section.items() if k in known}
    inputs = RoundInputs(**clean)
    return inputs
