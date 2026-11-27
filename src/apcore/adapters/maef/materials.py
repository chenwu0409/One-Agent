"""材料：原话与补齐分开，prepare 之后仍然可分辨。

MAEF 的 `prepare` 要的是**两个文件**：
- `--request`：**主人的原话**，逐字，不润色、不改写、不夹带执行指令；
- `--spec`：**口径**——补齐了什么、补的是什么、依据是什么，每一段都要标出来。

这一层做三件事：

1. **分开**：原话与补齐是两个数据结构，落盘也是两个文件；
2. **只许补事实**：补齐必须有**依据**。没有依据的"补"就是替主人做方向决定——
   不许补，直接拒；
3. **可回读**：提交之后把两个文件读回来核对——原话是不是逐字一致、
   补齐是不是一条不少、一条不乱。

**为什么不许补方向**：Agent 一旦能"补方向"，它就替主人做了技术决定，
MAEF 那边的主人会看不见。所以这条在**提交前**就拦，不靠提示词叮嘱。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# 补齐允许的类别：全是"事实性缺口"，没有一类是方向
FACT_KINDS = (
    "文件路径",
    "事实",
    "来源引用",
    "缺失信息",
    "验收条件",
)

# 口径文件里的标注前缀（回读靠它分辨每一条）
GAP_MARK = "【补齐】"


class MaterialError(ValueError):
    """材料不合规（补齐缺依据、类别不对、原话为空……）。"""


@dataclass
class Gap:
    """一条补齐：缺的是什么、补的是什么、依据是什么。

    `kind` 必须是事实性类别；`basis` 必须有——**没有依据的补齐就是方向，不许补**。
    """

    kind: str
    missing: str
    filled: str
    basis: str

    def validate(self) -> list[str]:
        problems: list[str] = []
        if self.kind not in FACT_KINDS:
            problems.append(
                f"补齐类别「{self.kind}」不是事实性缺口：只允许 "
                + "、".join(FACT_KINDS)
                + "。方向与取舍由主人定，Agent 不许补。"
            )
        if not str(self.missing or "").strip():
            problems.append("补齐要写清楚缺的是什么")
        if not str(self.filled or "").strip():
            problems.append("补齐要写清楚补的是什么")
        if not str(self.basis or "").strip():
            problems.append(
                "补齐要有依据（basis）：没有依据的补齐就是替主人做方向决定，不许补"
            )
        return problems

    def render(self) -> str:
        """一条补齐在口径文件里的样子（一段，标注清楚）。"""
        return (
            f"{GAP_MARK} 缺的是：{self.missing}\n"
            f"{GAP_MARK}    补的是：{self.filled}\n"
            f"{GAP_MARK}    依据：{self.basis}（类别：{self.kind}）"
        )


@dataclass
class Materials:
    """一次提交用的材料：原话（逐字）＋ 补齐清单。"""

    request: str
    gaps: list[Gap] = field(default_factory=list)
    request_source: str = ""  # 原话从哪来（谁说的、什么时候说的）

    # -- 检查 -------------------------------------------------------------

    def validate(self) -> list[str]:
        """材料的问题清单（空 = 合规）。"""
        problems: list[str] = []
        if not str(self.request or "").strip():
            problems.append("原话不能为空")
        for index, gap in enumerate(self.gaps, start=1):
            for problem in gap.validate():
                problems.append(f"第 {index} 条补齐：{problem}")
        return problems

    def require_valid(self) -> None:
        problems = self.validate()
        if problems:
            raise MaterialError("；".join(problems))

    # -- 渲染 -------------------------------------------------------------

    def render_request(self) -> str:
        """原话文件的内容：**逐字**，一个字符都不改。"""
        return str(self.request)

    def render_spec(self) -> str:
        """口径文件的内容：每条补齐都标注清楚（补的是什么、依据是什么）。"""
        lines = ["# 口径（补齐清单）", ""]
        if self.request_source:
            lines.append(f"原话来源：{self.request_source}")
            lines.append("")
        if not self.gaps:
            lines.append("（没有补齐：按原话执行）")
        for index, gap in enumerate(self.gaps, start=1):
            lines.append(f"{GAP_MARK} {index}. 缺的是：{gap.missing}")
            lines.append(f"{GAP_MARK}    补的是：{gap.filled}")
            lines.append(f"{GAP_MARK}    依据：{gap.basis}（类别：{gap.kind}）")
        return "\n".join(lines) + "\n"

    # -- 落盘与回读 -------------------------------------------------------

    def write(self, directory: Path | str) -> dict[str, Path]:
        """写成两个文件（原话一个、口径一个）。"""
        target = Path(directory)
        target.mkdir(parents=True, exist_ok=True)
        request_path = target / "request.md"
        spec_path = target / "spec.md"
        request_path.write_text(self.render_request(), encoding="utf-8")
        spec_path.write_text(self.render_spec(), encoding="utf-8")
        return {"request": request_path, "spec": spec_path}

    def read_back(self, directory: Path | str) -> dict[str, Any]:
        """把两个文件读回来核对：原话逐字一致？补齐一条不少、一条不乱？

        返回核对结果（`ok` 为假时 `problems` 说明差在哪）。
        """
        target = Path(directory)
        request_path = target / "request.md"
        spec_path = target / "spec.md"
        problems: list[str] = []

        if not request_path.exists():
            problems.append("原话文件不在")
        if not spec_path.exists():
            problems.append("口径文件不在")
        if problems:
            return {"ok": False, "problems": problems}

        request_text = request_path.read_text(encoding="utf-8")
        spec_text = spec_path.read_text(encoding="utf-8")

        # 原话必须逐字一致
        if request_text != self.render_request():
            problems.append("原话被改写了（提交后读回来与原话不一致）")

        # 补齐：条数、顺序、每条的"补的是什么 / 依据"都要对得上
        blocks = _parse_spec(spec_text)
        if len(blocks) != len(self.gaps):
            problems.append(
                f"补齐条数不对：提交 {len(self.gaps)} 条，读回来 {len(blocks)} 条"
            )
        for index, gap in enumerate(self.gaps):
            if index >= len(blocks):
                problems.append(f"第 {index + 1} 条补齐不见了")
                continue
            block = blocks[index]
            if gap.filled not in block:
                problems.append(f"第 {index + 1} 条补齐的内容对不上")
            if gap.basis not in block:
                problems.append(f"第 {index + 1} 条补齐的依据对不上")

        return {
            "ok": not problems,
            "problems": problems,
            "request_verbatim": request_text == self.render_request(),
            "gap_count": len(blocks),
        }


def _parse_spec(spec_text: str) -> list[str]:
    """从口径文件里把每条补齐切出来（靠标注前缀分辨，不靠猜）。"""
    blocks: list[str] = []
    current: list[str] = []
    for line in spec_text.splitlines():
        if line.startswith(GAP_MARK) and "缺的是：" in line:
            if current:
                blocks.append("\n".join(current))
            current = [line]
        elif current:
            current.append(line)
    if current:
        blocks.append("\n".join(current))
    return blocks


def build(
    request: str,
    gaps: list[dict[str, Any]] | None = None,
    *,
    request_source: str = "",
) -> Materials:
    """从外部数据（契约 / 表单）构造材料，顺手做一次检查。"""
    items = [
        Gap(
            kind=str(g.get("kind", "")),
            missing=str(g.get("missing", "")),
            filled=str(g.get("filled", "")),
            basis=str(g.get("basis", "")),
        )
        for g in (gaps or [])
    ]
    materials = Materials(request=request, gaps=items, request_source=request_source)
    materials.require_valid()
    return materials


def submit_prepare(
    client: Any,
    materials: Materials,
    directory: Path | str,
) -> dict[str, Any]:
    """把材料落盘、交给 MAEF 冻结、再读回来核对。

    - 材料不合规 → **本地就拒**，不调用 MAEF；
    - MAEF 拒绝或没跑完 → **如实呈报**（合法结果），不重试、不新建轮次；
    - 冻结成功 → 读回来核对：原话逐字一致、补齐一条不少。
    """
    materials.require_valid()
    paths = materials.write(directory)
    result = client.prepare(
        spec_file=paths["spec"],
        request_file=paths["request"],
    )
    payload: dict[str, Any] = {
        "result": result,
        "paths": {k: str(v) for k, v in paths.items()},
        "outcome": result.outcome,
        "reason": result.reason,
        "verified": False,
    }
    if not result.ok:
        return payload
    verification = materials.read_back(directory)
    payload["verification"] = verification
    payload["verified"] = bool(verification.get("ok"))
    return payload
