"""材料：原话与补齐分开，冻结之后仍然可分辨。

**真实 MAEF 的契约（2026-11-27 只读核对源码并实跑确认）**：

| 输入 | MAEF 要什么 | 我们给什么 |
|---|---|---|
| `work-loop package --spec?` | 不存在这个入口 | 轮次配置**草案**由 MAEF 自己从常设授权档生成 |
| `work-loop prepare --spec <draft>` | **JSON 轮次配置**（`readRoundSpec()` 按 `schemas/round-spec.schema.json` 校验） | MAEF `package` 写出来的草案路径 |
| `work-loop prepare --request <file>` | **原话文本文件** | 我们写的 `owner-request.md` |

上一版的错：把一份 Markdown 当 `--spec` 交上去，真实 MAEF 直接拒
（`{"ok":false,"problem":"prepare_refused"}`，退出码 3）。本版不再自己造轮次配置。

这一层做四件事：

1. **分开**：原话与补齐是两个段落，标注清楚，冻结之后仍可分辨；
2. **只许补事实**：补齐必须有**依据**。没有依据的"补"就是替主人做方向决定——
   不许补，直接拒；
3. **不静默覆盖**：既有材料内容不同就报错，不偷偷改写；
4. **可核验**：冻结之后读的是 **MAEF 写出来的文件**（受管任务正文、受管配置、
   冻结的轮次配置），不是我们提交前的文件。

**为什么不许补方向**：Agent 一旦能"补方向"，它就替主人做了技术决定，
MAEF 那边的主人会看不见。所以这条在**提交前**就拦，不靠提示词叮嘱。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import roundspec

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

# 原话段落的标题
ORIGINAL_HEADING = "## 原始需求（逐字，未改写）"
# 补齐段落的标题
GAP_HEADING = "## 补齐说明（One Agent 整理，不是主人的原话；每条都有依据）"

# 受管任务正文的标题（MAEF 自己写的，我们只用来核对我们那份是不是在里面）
MANAGED_ORIGINAL_HEADING = "原始需求"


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
        """一条补齐在材料里的样子（一段，标注清楚）。"""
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
        """原话文件的内容。

        **原话逐字**，一个字符都不改；补齐在另一个段落里，标着
        「One Agent 整理，不是主人的原话」，每条带依据。
        """
        lines = [ORIGINAL_HEADING, "", str(self.request), "", GAP_HEADING, ""]
        if self.request_source:
            lines.insert(3, f"（原话来源：{self.request_source}）")
            lines.insert(4, "")
        if not self.gaps:
            lines.append("（没有补齐：按原话执行）")
        for index, gap in enumerate(self.gaps, start=1):
            lines.append(f"{GAP_MARK} {index}. 缺的是：{gap.missing}")
            lines.append(f"{GAP_MARK}    补的是：{gap.filled}")
            lines.append(f"{GAP_MARK}    依据：{gap.basis}（类别：{gap.kind}）")
        return "\n".join(lines) + "\n"

    def original_text(self) -> str:
        """原话本身（逐字，不含任何标注）。"""
        return str(self.request)

    # -- 落盘与回读 -------------------------------------------------------

    def write(self, directory: Path | str) -> dict[str, Path]:
        """写成原话文件（`owner-request.md`）。

        **既有材料不得静默覆盖**：文件已经存在且内容不同 → 报错；
        内容相同 → 原样复用（重跑同一份材料是幂等的）。
        """
        target = Path(directory)
        target.mkdir(parents=True, exist_ok=True)
        request_path = target / "owner-request.md"
        content = self.render_request()
        if request_path.exists():
            existing = request_path.read_text(encoding="utf-8")
            if existing != content:
                raise MaterialError(
                    f"既有材料内容不同，不覆盖：{request_path}。"
                    "材料变了就是另一轮，不能在原处改写。"
                )
        else:
            request_path.write_text(content, encoding="utf-8")
        return {"request": request_path}

    def read_back(self, directory: Path | str) -> dict[str, Any]:
        """把我们写下去的原话文件读回来核对。

        原话逐字一致？补齐一条不少、一条不乱？
        """
        target = Path(directory)
        request_path = target / "owner-request.md"
        problems: list[str] = []
        if not request_path.exists():
            return {"ok": False, "problems": ["原话文件不在"]}

        request_text = request_path.read_text(encoding="utf-8")
        expected = self.render_request()
        if request_text != expected:
            problems.append("原话文件与提交前不一致（材料被改写了）")

        blocks = parse_gaps(request_text)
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
            "request_verbatim": str(self.request) in request_text,
            "gap_count": len(blocks),
        }


# --------------------------------------------------------------------------
# 冻结之后的核验（读的是 MAEF 写出来的文件）
# --------------------------------------------------------------------------


def _normalize_lines(text: Any) -> str:
    """把一段正文按"行"归一（换行写法统一，行尾空白去掉）。

    用来回答"这是不是同一段话"，而不是"是不是同一串字节"。
    """
    raw = "" if text is None else str(text)
    lines = [line.rstrip() for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(lines).strip()


def verify_frozen(
    *,
    spec_file: Path | str,
    materials: Materials,
    package_digest: str,
    task_ref: str = "",
) -> dict[str, Any]:
    """核验 MAEF 冻结出来的那一份材料。

    **读的是 MAEF 写的文件**：受管任务正文、受管配置、冻结的轮次配置。
    不是把我们提交前的文件读一遍就报「保真通过」。

    核四件事：
    1. 冻结的轮次配置符合真实 MAEF 的契约（`roundspec` 校验）；
    2. 受管任务正文里有我们的原话，**逐字**；
    3. 补齐在受管任务正文里仍然带着标注（没被改写成原话）；
    4. 受管配置的任务正文与冻结文件一致，且绑定的是我们要求的那张任务卡。
    """
    problems: list[str] = []
    spec_path = Path(spec_file)
    spec, spec_problems = roundspec.load_round_spec(spec_path)
    problems += spec_problems

    materials_block = spec.get("materials") if spec else None
    task_input_path = ""
    config_path = ""
    if isinstance(materials_block, dict):
        task_input_path = str(materials_block.get("task_input") or "")
        config_path = str(materials_block.get("config") or "")

    task_text = ""
    if not task_input_path or not Path(task_input_path).exists():
        problems.append(f"冻结的受管任务正文不在：{task_input_path}")
    else:
        task_text = Path(task_input_path).read_text(encoding="utf-8")
        original = materials.original_text()
        if original and original not in task_text:
            problems.append("冻结的受管任务正文里找不到原话（原话被改写了）")
        blocks = parse_gaps(task_text)
        if len(blocks) != len(materials.gaps):
            problems.append(
                f"冻结后的补齐条数不对：提交 {len(materials.gaps)} 条，"
                f"冻结后 {len(blocks)} 条"
            )
        for index, gap in enumerate(materials.gaps):
            if index >= len(blocks):
                problems.append(f"第 {index + 1} 条补齐在冻结后不见了")
                continue
            block = blocks[index]
            if gap.filled not in block:
                problems.append(f"第 {index + 1} 条补齐的内容在冻结后对不上")
            if gap.basis not in block:
                problems.append(f"第 {index + 1} 条补齐的依据在冻结后对不上")

    config: dict[str, Any] = {}
    if not config_path or not Path(config_path).exists():
        problems.append(f"冻结的受管配置不在：{config_path}")
    else:
        try:
            config = json.loads(Path(config_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f"冻结的受管配置读不了：{exc}")
            config = {}
    if config:
        # 比的是**同一份正文**，不是同一串字节：真实 MAEF 在受管任务正文文件
        # 与受管配置里写的是同一段话，但两处的换行写法不同
        # （文件里是 `\n`，配置里是 `\r\n`）。逐字比字节会把真的那一轮
        # 判成"不一致"——那是我们的核验太苛，不是 MAEF 改写了正文。
        if task_text and _normalize_lines(config.get("task_input")) != _normalize_lines(
            task_text
        ):
            problems.append("受管配置里的任务正文与冻结的正文不一致")
        bound_task = str(config.get("task_ref") or "")
        if task_ref and bound_task != task_ref:
            problems.append(
                f"轮次绑定的任务卡不对：要的是 {task_ref}，冻结出来的是 {bound_task}"
            )
        card = config.get("task_card")
        if task_ref and isinstance(card, dict) and str(card.get("id") or "") != task_ref:
            problems.append("受管配置里的任务卡与要求的任务卡不一致")
        if not config.get("acceptance_ac_ids"):
            problems.append("冻结的轮次没有验收条目（任务卡没绑上）")

    if not str(package_digest or "").strip():
        problems.append("MAEF 没有给出冻结材料的摘要")

    return {
        "ok": not problems,
        "problems": problems,
        "package_digest": str(package_digest or ""),
        "spec_file": str(spec_path),
        "task_input_path": task_input_path,
        "config_path": config_path,
        "task_ref": str(config.get("task_ref") or ""),
        "acceptance_ac_ids": list(config.get("acceptance_ac_ids") or []),
        "original_verbatim": bool(task_text) and materials.original_text() in task_text,
        "gap_count": len(parse_gaps(task_text)) if task_text else 0,
    }


# --------------------------------------------------------------------------
# 解析
# --------------------------------------------------------------------------


def parse_gaps(text: str) -> list[str]:
    """从一段材料正文里把每条补齐切出来（靠标注前缀分辨，不靠猜）。"""
    blocks: list[str] = []
    current: list[str] = []
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped.startswith(GAP_MARK) and "缺的是：" in stripped:
            if current:
                blocks.append("\n".join(current))
            current = [stripped]
        elif current:
            current.append(stripped)
    if current:
        blocks.append("\n".join(current))
    return blocks


def gap_entries(text: str) -> list[dict[str, str]]:
    """把材料正文里的补齐解析成结构化条目（缺什么/补什么/依据/类别）。"""
    out: list[dict[str, str]] = []
    for block in parse_gaps(text):
        item = {"kind": "", "missing": "", "filled": "", "basis": ""}
        for line in block.splitlines():
            body = line.strip()
            if body.startswith(GAP_MARK):
                body = body[len(GAP_MARK) :].strip()
            if body[:1].isdigit() and "." in body[:4]:
                body = body.split(".", 1)[1].strip()
            if body.startswith("缺的是："):
                item["missing"] = body[len("缺的是：") :].strip()
            elif body.startswith("补的是："):
                item["filled"] = body[len("补的是：") :].strip()
            elif body.startswith("依据："):
                rest = body[len("依据：") :].strip()
                if rest.endswith("）") and "（类别：" in rest:
                    item["kind"] = rest.split("（类别：", 1)[1].rstrip("）").strip()
                    rest = rest.split("（类别：", 1)[0].strip()
                item["basis"] = rest
        out.append(item)
    return out


def digest(text: str) -> str:
    """材料摘要（跟着内容走）。"""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------------
# 构造
# --------------------------------------------------------------------------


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
