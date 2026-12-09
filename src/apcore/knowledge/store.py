"""经验候选的只追加落库与读取。

落点是任务库的 ``records`` 表（``kind='KnowledgeCandidate'``），
不改既有表结构——候选是新增的种类，与运行、合并证据走同一张表。
每条候选状态变化占一行，行的主键是 ``<候选号>:<序号>``：
**既有行一个字节都不改**，当前状态＝序号最大的那一行。

租户隔离是物理的：任务库路径由当前租户决定（``settings.task_db_path``
→ ``state_dir`` → ``tenant_home``），换个租户就读不到别的租户的候选。
同租户内再按适用范围过滤（见 ``scope_matches``）。
"""
from __future__ import annotations

from datetime import datetime, timezone

from ..tasks.store import TaskStore
from .candidates import (
    CANDIDATE_KIND,
    STATES_REQUIRING_APPROVAL,
    CandidateApproval,
    CandidateRecord,
    KnowledgeConflict,
    check_transition,
    scope_matches,
)


class KnowledgeLedger:
    """经验候选的只追加账本。"""

    def __init__(self, store: TaskStore):
        self._store = store

    # -- 写入 ---------------------------------------------------------------

    def append(self, record: CandidateRecord) -> CandidateRecord:
        """追加一条候选记录；同一标识同一内容是幂等的，不同内容报冲突。"""
        record = CandidateRecord.model_validate(record)
        row_id = f"{record.candidate_id}:{record.sequence:04d}"
        payload = record.model_dump_json()
        with self._store._connection(write=True) as conn:
            row = conn.execute("SELECT data FROM records WHERE id=?", (row_id,)).fetchone()
            if row is not None:
                if row[0] != payload:
                    raise KnowledgeConflict(f"candidate record already exists with different content: {row_id}")
                return record
            conn.execute("INSERT INTO records(id,kind,task_id,data) VALUES (?,?,?,?)",
                         (row_id, CANDIDATE_KIND, record.task_id, payload))
        return record

    def plan_transition(self, candidate_id: str, to_state: str, *, actor: str, reason: str,
                        approval: CandidateApproval | None = None, verification_ref: str | None = None,
                        validation_task_id: str | None = None) -> CandidateRecord:
        """**只算不写**：算出下一条候选记录长什么样，并过一遍三道门。

        门在这里过，不在落库时过——所以调用方可以先拿着这条记录，
        把它和别的记录放进**同一个写事务**里落库，不留半截状态。
        """
        current = self.current(candidate_id)
        if current is None:
            raise LookupError(f"candidate not found: {candidate_id}")
        check_transition(current.state, to_state, approval=approval, verification_ref=verification_ref)
        return CandidateRecord(
            candidate_id=candidate_id,
            sequence=current.sequence + 1,
            task_id=current.task_id,
            title=current.title,
            statement=current.statement,
            source=current.source,
            scope=current.scope,
            version=current.version,
            state=to_state,
            at=now(),
            actor=actor,
            reason=reason,
            approval=approval,
            verification_ref=verification_ref,
            validation_task_id=validation_task_id,
        )

    def transition(self, candidate_id: str, to_state: str, *, actor: str, reason: str,
                   approval: CandidateApproval | None = None, verification_ref: str | None = None,
                   validation_task_id: str | None = None) -> CandidateRecord:
        """把候选推进到下一个状态：**只追加一条新记录**，不改旧记录。

        三道不可绕过的门：

        1. 状态流转必须在允许的流转表里（已撤回是终点）。
        2. 进入"已发布""已撤回"必须带人批准留档（所有者 2026-12-09 裁决）。
        3. 进入"已评估""已发布"必须带验证指针（验证在哪一次任务上做的）。
        """
        record = self.plan_transition(
            candidate_id, to_state, actor=actor, reason=reason, approval=approval,
            verification_ref=verification_ref, validation_task_id=validation_task_id)
        return self.append(record)

    def append_in(self, conn, record: CandidateRecord) -> CandidateRecord:
        """在调用方给定的事务里追加一条候选记录（只追加）。

        与 :meth:`append` 同一套冲突规则：同一标识同一内容幂等，
        不同内容报冲突。区别只在于事务由调用方掌握——
        发布事件与候选的"已发布"记录要落在同一次写里，不能分两次。
        """
        record = CandidateRecord.model_validate(record)
        row_id = f"{record.candidate_id}:{record.sequence:04d}"
        payload = record.model_dump_json()
        row = conn.execute("SELECT data FROM records WHERE id=?", (row_id,)).fetchone()
        if row is not None:
            if row[0] != payload:
                raise KnowledgeConflict(f"candidate record already exists with different content: {row_id}")
            return record
        conn.execute("INSERT INTO records(id,kind,task_id,data) VALUES (?,?,?,?)",
                     (row_id, CANDIDATE_KIND, record.task_id, payload))
        return record

    # -- 读取 ---------------------------------------------------------------

    def history(self, candidate_id: str) -> tuple[CandidateRecord, ...]:
        """一条候选的全部历史，按序号递增。"""
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? AND id LIKE ? ORDER BY id",
                                (CANDIDATE_KIND, f"{candidate_id}:%")).fetchall()
        return tuple(CandidateRecord.model_validate_json(row[0]) for row in rows)

    def current(self, candidate_id: str) -> CandidateRecord | None:
        """一条候选的当前形态；没有就是没有。"""
        items = self.history(candidate_id)
        return items[-1] if items else None

    def list_for_task(self, task_id: str) -> tuple[CandidateRecord, ...]:
        """某个任务下的候选当前形态（每个候选一条，取最新）。"""
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? AND task_id=? ORDER BY id",
                                (CANDIDATE_KIND, task_id)).fetchall()
        items = [CandidateRecord.model_validate_json(row[0]) for row in rows]
        return tuple(_latest_each(items))

    def list_in_scope(self, scope: str) -> tuple[CandidateRecord, ...]:
        """某个适用范围下可用的候选当前形态（范围更宽的候选也适用）。"""
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? ORDER BY id",
                                (CANDIDATE_KIND,)).fetchall()
        items = [CandidateRecord.model_validate_json(row[0]) for row in rows]
        return tuple(item for item in _latest_each(items) if scope_matches(item.scope, scope))

    def list_all(self) -> tuple[CandidateRecord, ...]:
        """本租户里全部候选的当前形态（每个候选一条，取最新）。"""
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? ORDER BY id",
                                (CANDIDATE_KIND,)).fetchall()
        items = [CandidateRecord.model_validate_json(row[0]) for row in rows]
        return tuple(_latest_each(items))


def _latest_each(items: list[CandidateRecord]) -> list[CandidateRecord]:
    latest: dict[str, CandidateRecord] = {}
    for item in items:
        latest[item.candidate_id] = item
    return sorted(latest.values(), key=lambda item: (item.candidate_id, item.sequence))


def now() -> datetime:
    return datetime.now(timezone.utc)


__all__ = ["KnowledgeLedger", "now"]
