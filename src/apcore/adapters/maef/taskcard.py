"""任务确认卡：主人先看清这一轮要做什么，点头才执行。

## 为什么要有这一层

数字分身那套入口要主人自己准备一堆东西：常设授权档、任务卡、两个端口、
原生运行时、指令文件、模型路线……第一眼根本不知道"我要干的这件事"
到底被翻译成了什么。

这一层把它收成**一张卡**：

- **要做什么**：主人的原话（逐字）与补齐清单（含依据）；
- **在哪里做**：工作目录、任务卡；
- **缺什么**：这一轮的宿主输入缺哪几项（缺就如实说缺，不拿占位值凑）；
- **将要执行哪些动作**：提交 → 批准 → 跑（每一步对应一个授权动作名）。

主人点头（= 当场批准）之后才真的执行。执行走三步硬门：

```
准备（本地，不碰 MAEF） → 确认（当场批准） → 执行（提交 → 批准 → 跑）
```

**准备这一步一个字节都不发出去**：它只落盘主人的原话、把缺项列清楚。
真的跑起来是"确认"那一步的事（提交 → 生成批准记录 → 跑一次尝试）。

**助手不代签**：批准记录绑的是主人自己的原话（落盘成 `owner-words.md`），
批准范围也是主人点头时给的那一份。
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from . import guard as guard_mod
from . import handles as handle_mod
from . import roundinputs as inputs_mod
from .portal import MaefGapSpec, MaefOwnerApproval, MaefPortal, MaefSubmitRequest

# 确认卡的状态（人话）
CARD_PREPARED = "prepared"  # 卡片已备好，等主人点头
CARD_RUNNING = "running"  # 已确认，正在执行
CARD_DONE = "done"  # 跑完了，等主人验收
CARD_REFUSED = "refused"  # 被拒（本地就拒，或 MAEF 明确拒了）
CARD_UNKNOWN = "unknown"  # 读不到：保留现场

# 确认一次要走的三步（每一步是一个授权动作名）
CARD_ACTIONS = (
    guard_mod.ACTION_SUBMIT,
    guard_mod.ACTION_APPROVAL,
    guard_mod.ACTION_RUN,
)


class MaefTaskPrepareRequest(BaseModel):
    """准备一张任务确认卡。

    宿主输入（常设授权档、任务卡、端口、运行时、指令文件、模型路线…）
    都是**主人那边的事实**：缺一项就如实报缺，不能拿占位值凑——
    凑出来的轮次跑的是另一个目标。
    """

    request_text: str = Field(min_length=1)
    gaps: list[MaefGapSpec] = Field(default_factory=list)
    # 凭哪份预授权（留空 = 由主人这次点头当场批准）
    preauth_id: str = ""
    # 这次点头的来源（"谁说的、何时说的"——批准记录要绑它）
    answer_source: str = ""
    # --- 宿主输入（可留空：留空就从 config/maef.yaml 读）---
    profile: str = ""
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
    budget: int = 0
    choice_source: str = ""
    accepted_risks: list[str] = Field(default_factory=list)
    accepted_dependency_exception: str = ""


class MaefTaskConfirmRequest(BaseModel):
    """确认执行时，主人在卡上补填的宿主输入。

    空值不算"填了"（按配置走）。缺哪几项，卡上会先列出来。
    """

    inputs: dict[str, Any] = Field(default_factory=dict)


@dataclass
class TaskCard:
    """一张任务确认卡（落盘，跨进程还在）。"""

    task_id: str
    request_text: str
    gaps: list[dict[str, str]] = field(default_factory=list)
    created_at: str = ""
    state: str = CARD_PREPARED
    outcome: str = ""
    reason: str = ""
    problems: list[str] = field(default_factory=list)
    # 这一轮还缺哪些宿主输入（缺 = 不能执行）
    missing_inputs: list[str] = field(default_factory=list)
    # 缺的是哪几个字段（页面照着它摆输入框；主人在卡上补填）
    missing_fields: list[str] = field(default_factory=list)
    # 这一轮的宿主输入（回显给主人看）
    host_inputs: dict[str, Any] = field(default_factory=dict)
    # 主人的原话落盘在哪（批准记录要绑它）
    owner_words_path: str = ""
    answer_source: str = ""
    preauth_id: str = ""
    # 执行之后才有
    round_key: str = ""
    run_id: str = ""
    evidence_path: str = ""
    report_pointer: str = ""
    accepted: bool = False
    accepted_at: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "request_text": self.request_text,
            "gaps": list(self.gaps),
            "created_at": self.created_at,
            "state": self.state,
            "outcome": self.outcome,
            "reason": self.reason,
            "problems": list(self.problems),
            "missing_inputs": list(self.missing_inputs),
            "missing_fields": list(self.missing_fields),
            "host_inputs": dict(self.host_inputs),
            "owner_words_path": self.owner_words_path,
            "answer_source": self.answer_source,
            "preauth_id": self.preauth_id,
            "round_key": self.round_key,
            "run_id": self.run_id,
            "evidence_path": self.evidence_path,
            "report_pointer": self.report_pointer,
            "accepted": self.accepted,
            "accepted_at": self.accepted_at,
            # 将要执行的动作（授权动作名 + 人话说明）
            "actions": [
                {"name": name, "label": guard_mod.ACTIONS.get(name, name)}
                for name in CARD_ACTIONS
            ],
        }


# --------------------------------------------------------------------------
# 落盘（卡片要跨进程还在）
# --------------------------------------------------------------------------


def cards_dir(home: Path | str) -> Path:
    return Path(home) / "state" / "maef" / "tasks"


def save_card(home: Path | str, card: TaskCard) -> TaskCard:
    path = cards_dir(home) / f"{card.task_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(card.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return card


def load_card(home: Path | str, task_id: str) -> TaskCard | None:
    path = cards_dir(home) / f"{str(task_id)}.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(data, dict):
        return None
    card = TaskCard(
        task_id=str(data.get("task_id", "")),
        request_text=str(data.get("request_text", "")),
        gaps=list(data.get("gaps") or []),
        created_at=str(data.get("created_at", "")),
        state=str(data.get("state", CARD_PREPARED)),
        outcome=str(data.get("outcome", "")),
        reason=str(data.get("reason", "")),
        problems=list(data.get("problems") or []),
        missing_inputs=list(data.get("missing_inputs") or []),
        missing_fields=list(data.get("missing_fields") or []),
        host_inputs=dict(data.get("host_inputs") or {}),
        owner_words_path=str(data.get("owner_words_path", "")),
        answer_source=str(data.get("answer_source", "")),
        preauth_id=str(data.get("preauth_id", "")),
        round_key=str(data.get("round_key", "")),
        run_id=str(data.get("run_id", "")),
        evidence_path=str(data.get("evidence_path", "")),
        report_pointer=str(data.get("report_pointer", "")),
        accepted=bool(data.get("accepted", False)),
        accepted_at=str(data.get("accepted_at", "")),
    )
    return card


def list_cards(home: Path | str) -> list[TaskCard]:
    """列出卡片（新的在前）。"""
    out: list[TaskCard] = []
    directory = cards_dir(home)
    if not directory.exists():
        return out
    for path in directory.glob("*.json"):
        card = load_card(home, path.stem)
        if card is not None:
            out.append(card)
    out.sort(key=lambda c: c.created_at, reverse=True)
    return out


# --------------------------------------------------------------------------
# 准备：落盘原话 + 列清缺项（一个字节都不发出去）
# --------------------------------------------------------------------------


def missing_fields(inputs: inputs_mod.RoundInputs) -> list[str]:
    """这一轮还缺哪几个宿主输入（**字段名**，页面照着它摆输入框）。

    轮次号不算缺——它按材料摘要自动生成，不是主人要填的东西。
    """
    out: list[str] = []
    for name in inputs_mod.REQUIRED_FIELDS:
        if name == "run_id":
            continue
        if getattr(inputs, name, None) in (None, "", 0):
            out.append(name)
    if not str(inputs.choice_source or "").strip():
        out.append("choice_source")
    if not [str(x).strip() for x in (inputs.accepted_risks or []) if str(x).strip()]:
        out.append("accepted_risks")
    return out


def _overrides(req: MaefTaskPrepareRequest) -> dict[str, Any]:
    """请求里填的宿主输入（空值不算"没给"）。"""
    data = req.model_dump()
    skip = {"request_text", "gaps", "preauth_id", "answer_source"}
    return {k: v for k, v in data.items() if k not in skip and v not in (None, "", 0)}


def owner_words_path(home: Path | str, task_id: str) -> Path:
    return Path(home) / "state" / "maef" / "owner-words" / f"{task_id}.md"


def prepare(home: Path | str, req: MaefTaskPrepareRequest) -> TaskCard:
    """准备一张确认卡（**不执行**，不发任何请求给 MAEF）。

    这一步只做两件事：
    1. 把主人的原话**逐字**落盘（批准记录要绑它，助手不代签）；
    2. 把这一轮还缺的宿主输入列清楚（缺就如实说缺）。
    """
    task_id = uuid.uuid4().hex[:12]
    words = owner_words_path(home, task_id)
    words.parent.mkdir(parents=True, exist_ok=True)
    words.write_text(str(req.request_text), encoding="utf-8")

    inputs = inputs_mod.from_config(_overrides(req))
    # 轮次号例外：它按材料摘要自动生成（同一份材料永远是同一个轮次号），
    # 所以不算"缺"——缺了它由门面包上补，不是主人要填的东西。
    problems = [p for p in inputs.validate() if "run_id" not in p]
    card = TaskCard(
        task_id=task_id,
        request_text=str(req.request_text),
        gaps=[g.model_dump() for g in req.gaps],
        created_at=datetime.now().isoformat(timespec="seconds"),
        state=CARD_PREPARED,
        missing_inputs=problems,
        missing_fields=missing_fields(inputs),
        host_inputs=inputs.as_dict(),
        owner_words_path=str(words),
        answer_source=str(req.answer_source or ""),
        preauth_id=str(req.preauth_id or ""),
    )
    return save_card(home, card)


# --------------------------------------------------------------------------
# 确认：主人点头之后才执行
# --------------------------------------------------------------------------


def _coerce_inputs(raw: dict[str, Any]) -> dict[str, Any]:
    """把页面上填的字符串转成这一轮输入要的类型。

    页面上的输入框一律是文本：端口是数字，风险清单是逗号分隔的一行。
    这里按字段名转，转不了就原样留着（让校验去报错，不静默吞掉）。
    """
    out: dict[str, Any] = {}
    for key, value in (raw or {}).items():
        if value in (None, ""):
            continue
        if isinstance(value, (list, tuple)):
            # 本来就是清单（不是页面填的）——原样留着。
            out[key] = [str(x).strip() for x in value if str(x).strip()]
            continue
        text = str(value).strip()
        if key in ("instance_port", "core_port"):
            try:
                out[key] = int(text)
                continue
            except ValueError:
                out[key] = text
                continue
        if key == "accepted_risks":
            out[key] = [x.strip() for x in text.split(",") if x.strip()]
            continue
        out[key] = text
    return out


def _owner_approval(card: TaskCard) -> guard_mod.OwnerApproval:
    """主人这次点头的凭据（当场批准）。

    范围只给这一轮真的要走的三个动作——不多给。
    """
    return guard_mod.OwnerApproval(
        words=card.request_text,
        source=card.answer_source or f"控制台确认 {datetime.now().isoformat(timespec='seconds')}",
        scope=list(CARD_ACTIONS),
        decided_at=datetime.now().isoformat(timespec="seconds"),
    )


def _owner_approval_request(card: TaskCard) -> MaefOwnerApproval:
    """同一份点头凭据（发起请求那边要的是门面自己的那一份）。"""
    approval = _owner_approval(card)
    return MaefOwnerApproval(
        words=approval.words,
        source=approval.source,
        scope=list(approval.scope),
        decided_at=approval.decided_at,
    )


def confirm(
    home: Path | str,
    portal: MaefPortal,
    card: TaskCard,
    inputs: dict[str, Any] | None = None,
) -> TaskCard:
    """主人点头 → 执行（提交 → 生成批准记录 → 跑一次尝试）。

    三道硬门：
    - 输入不齐 → **本地就拒**，一个字节都不发出去；
    - 提交被拒 → 不批准、不跑，如实呈报理由；
    - 批准不成 → 不跑（没有批准记录不许跑）。

    `inputs`：主人在卡上补填的宿主输入（空值不算"填了"）。
    """
    card.state = CARD_RUNNING
    card.problems = []
    card.outcome = ""
    card.reason = ""

    # 卡上补填的输入：并进宿主输入，重新核一遍还缺不缺。
    if inputs:
        merged = dict(card.host_inputs)
        merged.update(_coerce_inputs(inputs))
        card.host_inputs = merged
        resolved = inputs_mod.from_config(merged)
        card.missing_inputs = [
            p for p in resolved.validate() if "run_id" not in p
        ]
        card.missing_fields = missing_fields(resolved)

    # ① 输入不齐：本地就拒（不发请求）
    if card.missing_inputs:
        card.state = CARD_REFUSED
        card.outcome = "refused"
        card.problems = list(card.missing_inputs)
        card.reason = "这一轮的输入还没齐，补齐了再执行。"
        return save_card(home, card)

    approval = _owner_approval(card)
    submit_req = MaefSubmitRequest(
        request_text=card.request_text,
        gaps=[MaefGapSpec(**g) for g in card.gaps],
        preauth_id=card.preauth_id,
        owner_approval=_owner_approval_request(card),
        **_submit_fields(card.host_inputs),
    )

    # ② 提交（冻结材料）：被拒就不往下走
    submitted = portal.submit(submit_req)
    card.round_key = submitted.round_key
    card.run_id = submitted.run_id
    if submitted.outcome != "ok":
        card.state = CARD_REFUSED
        card.outcome = submitted.outcome
        card.reason = submitted.reason
        card.problems = list(submitted.problems)
        return save_card(home, card)

    # ③ 生成批准记录（绑定主人的原话）
    approved = portal.approval(
        card.round_key,
        owner_words_file=card.owner_words_path,
        answer_source=card.answer_source or "控制台确认",
        preauth_id=card.preauth_id,
        owner_approval=approval,
    )
    if approved.outcome != "ok":
        card.state = CARD_REFUSED
        card.outcome = approved.outcome
        card.reason = approved.reason
        card.problems = list(approved.problems)
        return save_card(home, card)

    # ④ 跑一次尝试（同一轮次只有一次）
    ran = portal.run(card.round_key, owner_approval=approval)
    card.outcome = ran.outcome
    card.reason = ran.reason
    card.problems = list(ran.problems)
    if ran.outcome == "ok":
        card.state = CARD_DONE if ran.state == handle_mod.STATE_DONE else CARD_RUNNING
    else:
        card.state = CARD_REFUSED

    # ⑤ 读证据指针（读不到就是读不到，不编）
    try:
        status = portal.status(card.round_key)
        detail = status.detail or {}
        card.evidence_path = str(detail.get("evidence_path") or "")
    except Exception:  # noqa: BLE001 - 读证据失败不影响执行结论
        card.evidence_path = ""
    try:
        handle = portal.handles.get(card.round_key)
        if handle is not None:
            card.evidence_path = card.evidence_path or str(handle.evidence_path or "")
            card.report_pointer = str(handle.report_pointer or "")
    except Exception:  # noqa: BLE001 - 读台账失败不影响执行结论
        pass
    return save_card(home, card)


def _submit_fields(host_inputs: dict[str, Any]) -> dict[str, Any]:
    """把卡上的宿主输入还原成发起请求的字段（只取认识的那些）。"""
    allowed = set(MaefSubmitRequest.model_fields)
    return {k: v for k, v in (host_inputs or {}).items() if k in allowed and v not in (None, "", 0)}


def accept(home: Path | str, card: TaskCard) -> TaskCard:
    """主人验收：跑完了，主人点头才算完。"""
    if card.state != CARD_DONE:
        card.problems = ["这一轮还没跑完，现在还不能验收。"]
        return card
    card.accepted = True
    card.accepted_at = datetime.now().isoformat(timespec="seconds")
    return save_card(home, card)
