"""人工审批：模型请求做危险动作时，先问人。

为什么用 LangGraph 的 interrupt：
审批必须发生在**动手之前**。如果先执行再问，那就不是审批了。
LangGraph 的 interrupt 能在节点中间挂起，把状态存进 checkpoint，
等人给了答复再从挂起处继续——工具还没调用过，天然满足"先问后做"。

答复从哪来：
- 交互式场景（`ap run`）：CLI 读一行 y/n，直接喂回图里。
- 无人值守场景：待批清单落盘到 `.agent/state/approvals.json`，
  人可以用 `ap approve` 命令事后批；批完 `ap resume` 从断点继续。

挂起清单本身也是审计材料：批了什么、谁批的，都留在 approvals.json 与 trace 里。
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

STATE_FILE = "approvals.json"

APPROVE = "approve"
REJECT = "reject"


class PendingApprovalError(RuntimeError):
    """还有等待人工批准的事项。

    恢复执行时抛出：宁可继续挂着等答复，也不能默认当成"没批就拒绝"——
    那会把人还没看过的高危动作直接判死。
    """

    def __init__(self, requests: Sequence["PendingApproval"]):
        self.requests = list(requests)
        ids = "、".join(r.id for r in self.requests)
        super().__init__(f"还有等待人工批准的事项: {ids}")


@dataclass
class ApprovalItem:
    """待批清单里的一项（对应一次工具调用）。"""

    call_id: str
    tool: str
    args: dict[str, Any]
    summary: str
    reason: str
    grant: str = ""
    decision: str = ""  # approve / reject，空 = 还没批

    def as_dict(self) -> dict[str, Any]:
        return {
            "call_id": self.call_id,
            "tool": self.tool,
            "args": self.args,
            "summary": self.summary,
            "reason": self.reason,
            "grant": self.grant,
            "decision": self.decision,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ApprovalItem":
        return cls(
            call_id=str(data.get("call_id", "")),
            tool=str(data.get("tool", "")),
            args=dict(data.get("args") or {}),
            summary=str(data.get("summary", "")),
            reason=str(data.get("reason", "")),
            grant=str(data.get("grant", "")),
            decision=str(data.get("decision", "")),
        )


@dataclass
class PendingApproval:
    """一条待批请求（一轮里所有需要审批的调用合成一条）。"""

    id: str
    thread_id: str
    items: list[ApprovalItem] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    decided_at: str = ""
    consumed: bool = False  # 结论已被用掉（工具已执行过）
    # 归属租户：待批清单按租户各存一份（多租户隔离），
    # 这里再记一份归属，便于审计时看得出这条批准是谁的。
    tenant: str = ""

    @property
    def decided(self) -> bool:
        return all(i.decision for i in self.items) if self.items else True

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "thread_id": self.thread_id,
            "items": [i.as_dict() for i in self.items],
            "created_at": self.created_at,
            "decided_at": self.decided_at,
            "consumed": self.consumed,
            "tenant": self.tenant,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PendingApproval":
        return cls(
            id=str(data.get("id", "")),
            thread_id=str(data.get("thread_id", "")),
            items=[ApprovalItem.from_dict(x) for x in (data.get("items") or []) if isinstance(x, dict)],
            created_at=str(data.get("created_at", "")),
            decided_at=str(data.get("decided_at", "")),
            consumed=bool(data.get("consumed", False)),
            tenant=str(data.get("tenant", "")),
        )


def state_path() -> Path:
    from .settings import ensure_home

    return ensure_home() / "state" / STATE_FILE


def _load() -> list[dict[str, Any]]:
    path = state_path()
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    if isinstance(raw, dict):
        raw = raw.get("items", [])
    return [x for x in raw if isinstance(x, dict)]


def _save(items: list[dict[str, Any]]) -> None:
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"items": items}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def request_id(thread_id: str, items: Sequence[ApprovalItem]) -> str:
    """按内容算一个稳定的编号。

    稳定性很重要：图挂起后会重跑一遍节点（LangGraph 的 interrupt 语义），
    编号不变就不会在待批清单里堆出重复条目。
    """
    parts = [thread_id]
    for item in items:
        parts.append(f"{item.call_id}:{item.tool}:{json.dumps(item.args, ensure_ascii=False, sort_keys=True)}")
    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:10]
    return f"ap-{digest}"


def create(
    thread_id: str,
    items: Sequence[ApprovalItem],
) -> PendingApproval:
    """登记一条待批请求。

    同一批内容已存在就复用——图挂起后会重跑一遍节点，编号不变才不会
    在清单里堆出重复条目。但**已经用掉的结论不重复用**：批过一次的动作
    再次出现时，要重新批一次。
    """
    base = request_id(thread_id, items)
    existing = _load()
    for data in existing:
        if data.get("id") == base:
            record = PendingApproval.from_dict(data)
            if not record.consumed:
                return record
    # 同一批内容此前已用掉 → 开一条新申请（编号加后缀），重新等人批
    rid = base
    suffix = 2
    used = {str(x.get("id", "")) for x in existing}
    while rid in used:
        rid = f"{base}-{suffix}"
        suffix += 1
    req = PendingApproval(id=rid, thread_id=thread_id, items=list(items))
    # 记下归属租户：清单按租户各存一份，这里再留一份归属便于审计
    from .tenancy import current_tenant_id

    req.tenant = current_tenant_id()
    existing.append(req.as_dict())
    _save(existing)
    return req


def mark_consumed(approval_id: str) -> None:
    """标记结论已被用掉（工具已经按这个结论执行过）。"""
    items = _load()
    for data in items:
        if data.get("id") != approval_id:
            continue
        req = PendingApproval.from_dict(data)
        req.consumed = True
        _replace(items, req)
        return


def pending(thread_id: str | None = None) -> list[PendingApproval]:
    """还没批完的请求（可按 thread 过滤）。"""
    out: list[PendingApproval] = []
    for data in _load():
        item = PendingApproval.from_dict(data)
        if item.decided:
            continue
        if thread_id and item.thread_id != thread_id:
            continue
        out.append(item)
    return out


def latest(thread_id: str) -> PendingApproval | None:
    """该 thread 最近一条**还没被用掉**的申请（不管批没批）。

    恢复挂起时用这条：批过就带结论，没批就当"未批准"。
    已经执行过的那条不算——它的一次授权只用一次。
    """
    found: PendingApproval | None = None
    for data in _load():
        item = PendingApproval.from_dict(data)
        if item.thread_id != thread_id or item.consumed:
            continue
        if found is None or item.created_at >= found.created_at:
            found = item
    return found


def find(approval_id: str) -> PendingApproval | None:
    """查一条请求（含已批的）。"""
    for data in _load():
        if data.get("id") == approval_id:
            return PendingApproval.from_dict(data)
    return None


def decide(
    approval_id: str,
    decision: str,
    *,
    only: Sequence[str] | None = None,
) -> PendingApproval | None:
    """给一条请求下结论。

    decision：approve / reject。
    only：只针对指定的 call_id；不给则整条请求的每一项都按同一个结论处理。
    """
    if decision not in (APPROVE, REJECT):
        raise ValueError(f"未知的审批结论：{decision}")
    items = _load()
    for data in items:
        if data.get("id") != approval_id:
            continue
        req = PendingApproval.from_dict(data)
        for item in req.items:
            if only is not None and item.call_id not in only:
                continue
            item.decision = decision
        req.decided_at = datetime.now().isoformat(timespec="seconds")
        _replace(items, req)
        return req
    return None


def _replace(items: list[dict[str, Any]], req: PendingApproval) -> None:
    for idx, data in enumerate(items):
        if data.get("id") == req.id:
            items[idx] = req.as_dict()
            break
    _save(items)


def remove(approval_id: str) -> bool:
    """删掉一条申请（自检清理、误登记收拾用）。"""
    items = _load()
    kept = [x for x in items if x.get("id") != approval_id]
    if len(kept) == len(items):
        return False
    _save(kept)
    return True


def clear() -> None:
    """清空待批清单（测试与手工收拾用）。"""
    _save([])


def new_id() -> str:
    """随机编号（手工补录场景用）。"""
    return f"ap-{uuid.uuid4().hex[:8]}"
