"""候选来源接入：只取产品**已经记录的事实**。

M4 段 1（M4-T05）。三条纪律：

1. **只搬运，不提炼。** 这一层把已记录的运行／交付／决策／已证伪条目按指针挂到候选上，
   不做"从这段会话里总结一条经验"的判断，也不新增任何自动提炼的授权面。
2. **指针解析不到就不入库。** 来源必须能追到具体的运行、交付或清单条目；
   追不到的候选一律拒收，不产生"看起来有来源"的记录。
3. **失败证据只追加。** 走不通的尝试写进已证伪清单（``refuted.md``），
   带失败原因与证据指针；历史条目不改写。
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

from ..memory import layers
from ..tasks.models import Run, RunStatus
from ..tasks.store import NotFound, TaskStore
from .candidates import CandidateRecord, CandidateSource, UnresolvableSource


_DECISION_ID = re.compile(r"^## (D-\d+)\b", re.M)
_REFUTED_ID = re.compile(r"^## (R-\d+)\b", re.M)


def _ledger_entry(layer: str, entry_id: str) -> str | None:
    """L1 账本里某一条目的原文；条目不存在就是不存在。"""
    text = layers.read_layer(layer)
    pattern = _DECISION_ID if layer == "decisions.md" else _REFUTED_ID
    for match in pattern.finditer(text):
        if match.group(1) == entry_id:
            start = match.start()
            nxt = pattern.search(text, match.end())
            return text[start:nxt.start() if nxt else len(text)].strip()
    return None


def resolve_source(store: TaskStore, source: CandidateSource) -> str:
    """把来源指针解析成一段可核对的原文。

    解析不到就抛 ``UnresolvableSource``——调用方据此拒收入库。
    """
    source = CandidateSource.model_validate(source)
    if source.kind == "run":
        try:
            run = store.get_run(source.ref)
        except NotFound as exc:
            raise UnresolvableSource(f"run not found: {source.ref}") from exc
        return f"run {run.run_id} status={run.status.value}"
    if source.kind == "delivery":
        with store._connection() as conn:
            row = conn.execute("SELECT data FROM deliveries WHERE delivery_id=?", (source.ref,)).fetchone()
        if row is None:
            raise UnresolvableSource(f"delivery not found: {source.ref}")
        return f"delivery {source.ref}"
    if source.kind == "decision":
        entry = _ledger_entry("decisions.md", source.ref)
        if entry is None:
            raise UnresolvableSource(f"decision entry not found: {source.ref}")
        return entry
    if source.kind == "refuted":
        entry = _ledger_entry("refuted.md", source.ref)
        if entry is None:
            raise UnresolvableSource(f"refuted entry not found: {source.ref}")
        return entry
    raise UnresolvableSource(f"unknown source kind: {source.kind}")


def latest_ended_run(store: TaskStore, task_id: str) -> str:
    """某个任务**最近一次已结束**的运行标识；没有就是空串。

    来源指针留空时用它兜底：界面上不必让人去翻运行号，产品自己挑
    "这个任务最近做完的那一次"作为来源。

    只取**已结束**的运行——没跑完的运行还不是"已经记录的事实"，
    当来源会让读数失去意义。挑最近的那次（按创建时间），
    不按运行号排序（运行号是随机串，不是时间）。
    """
    with store._connection() as conn:
        rows = conn.execute(
            "SELECT data FROM records WHERE kind='Run' AND task_id=?", (task_id,)).fetchall()
    best = ""
    best_at = None
    for row in rows:
        run = Run.model_validate_json(row[0])
        if run.status != RunStatus.ENDED:
            continue
        if best_at is None or run.created_at > best_at:
            best_at = run.created_at
            best = run.run_id
    return best


def record_failure_evidence(attempt: str, cause: str, evidence: str) -> str:
    """把一次走不通的尝试写进已证伪清单（只追加）。返回条目号。"""
    if not attempt.strip() or not cause.strip():
        raise ValueError("attempt and cause required")
    return layers.append_refuted(attempt, cause, evidence)


def propose_from_source(*, task_id: str, title: str, statement: str, scope: str,
                        version: int, source: CandidateSource, actor: str,
                        store: TaskStore, ledger=None) -> CandidateRecord:
    """从一条已记录的事实提出一条候选。

    四要素缺一不可：来源（能解析）、范围、版本、验证状态（由状态流转定）。
    来源解析不到时**不入库**，并把这次失败作为证据追加到已证伪清单。
    """
    from .store import KnowledgeLedger

    if not title.strip() or not statement.strip() or not scope.strip() or not actor.strip():
        raise ValueError("title, statement, scope and actor required")
    if version < 1:
        raise ValueError("version starts at 1")
    source = CandidateSource.model_validate(source)
    try:
        excerpt = resolve_source(store, source)
    except UnresolvableSource as exc:
        record_failure_evidence(
            attempt=f"提出经验候选：{title}",
            cause=f"来源指针解析不到已记录的事实（{exc}）",
            evidence=f"source={source.kind}:{source.ref} task={task_id}",
        )
        raise
    ledger = ledger or KnowledgeLedger(store)
    now = datetime.now(timezone.utc)
    digest = hashlib.sha256(f"{task_id}|{title}|{scope}|{version}|{source.kind}|{source.ref}".encode()).hexdigest()
    candidate_id = f"kc-{digest[:16]}"
    record = CandidateRecord(
        candidate_id=candidate_id,
        sequence=1,
        task_id=task_id,
        title=title,
        statement=statement,
        source=source.model_copy(update={"excerpt": excerpt}),
        scope=scope,
        version=version,
        state="proposed",
        at=now,
        actor=actor,
        reason="从已记录的事实提出候选",
    )
    return ledger.append(record)
