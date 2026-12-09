"""经验候选的验证与发布（M4 段 2，M4-T06）。

这是 ``propose``／``evaluate``／``publish`` 三个操作的**唯一实现**：

- ``propose``：段 1 的搬运入口（来源只取产品已记录的事实），这里只做统一入口；
- ``evaluate``：在**新任务**上验证一次，把读数落成只追加的验证记录；
- ``publish``：把人批准留档、验证读数指针与反例条数一起落成发布事件。

五条纪律：

1. **验证必须发生在新任务上。** 不能用提出时的同一批材料复问：
   验证任务必须不同于候选的归属任务，验证运行也必须不同于候选的来源运行。
2. **读数只看终态产物，不采信自评。** 验证结论由产品自己从**已结束的运行**
   的交付检查结果算出来；调用方不能自己声明"验证通过"。
3. **发布的依据要能读到反例。** 被否定的验证尝试（结论为失败的那些）
   逐条留在验证记录里，发布事件带上它们的条数与指针；**没有通过的新任务验证就不存在发布**。
4. **发布要人批准。** 批准留档（批准人／批准时间／依据）随发布事件落库；
   缺批准直接拒发。
5. **发布不扩张权限。** 发布记录里没有任何权限字段——它只声明
   "这条经验在什么范围内可用"，能被用到的权限仍走既有授权网关。

落库位置：任务库 ``records`` 表，新增两个种类——
``KnowledgeValidation``（验证读数）与 ``KnowledgePublication``（发布事件），
**不改既有表结构**；两者都只追加，既有行一个字节都不改。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import Field

from ..records import Record
from ..tasks.models import RunStatus
from ..tasks.store import NotFound, TaskStore
from .candidates import (
    CandidateApproval,
    CandidateRecord,
    KnowledgeConflict,
    check_transition,
    scope_matches,
)
from .store import KnowledgeLedger

#: 验证读数在任务库 records 表里的种类（新增，不改既有表结构）。
VALIDATION_KIND = "KnowledgeValidation"

#: 发布事件在任务库 records 表里的种类（新增，不改既有表结构）。
PUBLICATION_KIND = "KnowledgePublication"

#: 验证结论的三种取值。缺测是 ``unknown``，不冒充通过。
Verdict = Literal["passed", "failed", "unknown"]


class Validation(Record):
    """一次新任务上的验证读数。

    结论 ``verdict`` 是**产品算出来的**，不是调用方声明的：它来自该次运行
    已结束的交付检查结果（``passed``／``failed``），没有交付证据或运行未结束时是
    ``unknown``。缺测就是 ``unknown``，不写"通过"。
    """

    validation_id: str = Field(min_length=1)
    candidate_id: str = Field(min_length=1)
    #: 验证所在的任务——必须不同于候选的归属任务（"新任务"）。
    task_id: str = Field(min_length=1)
    #: 验证那次的运行。
    run_id: str = Field(min_length=1)
    verdict: Verdict
    detail: str = Field(min_length=1)
    #: 读数的证据指针（交付／检查记录）。
    evidence_ref: str = ""
    #: 该次运行实际检查的判据编号。
    checked_criteria: tuple[str, ...] = ()
    at: datetime
    actor: str = Field(min_length=1)


class Publication(Record):
    """一条经验被发布的记录（发布事件）。

    发布事件只追加。它带齐三样东西：

    - ``validation_ref``：新任务验证读数的指针（非空）；
    - ``rejected_attempts`` 与 ``rejected_attempt_refs``：被否定的验证尝试
      的条数与指针——**反例要读得到**；
    - ``approval``：人批准留档（批准人／批准时间／依据）。

    它**没有任何权限字段**：发布只声明"这条经验在什么范围内可用"，
    真正的授权仍走既有授权网关。
    """

    publication_id: str = Field(min_length=1)
    candidate_id: str = Field(min_length=1)
    #: 归属任务（发布事件归属于候选所在的任务）。
    task_id: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    version: int = Field(ge=1, strict=True)
    #: 新任务验证读数指针（非空）。
    validation_ref: str = Field(min_length=1)
    validation_task_id: str = Field(min_length=1)
    validation_run_id: str = Field(min_length=1)
    #: 被否定的验证尝试条数（明确记 0 也是已知值）。
    rejected_attempts: int = Field(ge=0, strict=True)
    #: 被否定的验证尝试的指针（条数与指针条数一致）。
    rejected_attempt_refs: tuple[str, ...] = ()
    approval: CandidateApproval
    at: datetime
    actor: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class PublicationRefused(ValueError):
    """发布被拒：缺人批准、缺通过的新任务验证，或状态不允许发布。"""


class KnowledgeRegistry:
    """经验候选的提出、验证与发布。"""

    def __init__(self, store: TaskStore, ledger: KnowledgeLedger | None = None):
        self._store = store
        self._ledger = ledger or KnowledgeLedger(store)

    # -- 提出 ---------------------------------------------------------------

    def propose(self, **kwargs) -> CandidateRecord:
        """从一条已记录的事实提出候选（段 1 的搬运入口）。"""
        from .sources import propose_from_source

        kwargs.setdefault("store", self._store)
        kwargs.setdefault("ledger", self._ledger)
        return propose_from_source(**kwargs)

    # -- 验证 ---------------------------------------------------------------

    def evaluate(self, candidate_id: str, *, actor: str, reason: str,
                 validation_task_id: str, validation_run_id: str) -> Validation:
        """在新任务上验证这条候选，落一条验证读数。

        验证通过时候选进入"已评估"；验证未通过或缺测时**候选留在"已提出"**，
        但这次尝试作为**被否定的尝试**留在验证记录里——反例要读得到。
        """
        current = self._ledger.current(candidate_id)
        if current is None:
            raise LookupError(f"candidate not found: {candidate_id}")
        if current.state != "proposed":
            raise ValueError(f"only a proposed candidate can be evaluated: {current.state}")
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason required")
        if validation_task_id == current.task_id:
            raise ValueError("validation must happen on a new task, not the candidate's own task")
        if current.source.kind == "run" and validation_run_id == current.source.ref:
            raise ValueError("validation must not reuse the candidate's source run")

        verdict, detail, evidence, criteria = self._measure(validation_task_id, validation_run_id)
        validation = self._append_validation(Validation(
            validation_id=self._next_validation_id(candidate_id),
            candidate_id=candidate_id,
            task_id=validation_task_id,
            run_id=validation_run_id,
            verdict=verdict,
            detail=detail,
            evidence_ref=evidence,
            checked_criteria=criteria,
            at=datetime.now(timezone.utc),
            actor=actor,
        ))
        if verdict != "passed":
            return validation
        self._ledger.transition(
            candidate_id,
            "evaluated",
            actor=actor,
            reason=reason,
            verification_ref=validation.validation_id,
            validation_task_id=validation_task_id,
        )
        return validation

    # -- 发布 ---------------------------------------------------------------

    def publish(self, candidate_id: str, *, actor: str, reason: str,
                approval: CandidateApproval | None) -> Publication:
        """把一条已评估的候选发布出去。

        四道门，缺一不可：

        1. 候选必须处在"已评估"（发布是评估之后的事）；
        2. 必须带**人批准留档**（批准人／批准时间／依据）；
        3. 必须有**通过的新任务验证**，且验证任务不同于候选的归属任务；
        4. 发布事件与候选的"已发布"记录在**同一次写事务**里落库，不留半截状态。
        """
        current = self._ledger.current(candidate_id)
        if current is None:
            raise LookupError(f"candidate not found: {candidate_id}")
        if current.state != "evaluated":
            raise PublicationRefused(f"candidate is not evaluated: {current.state}")
        if approval is None:
            raise PublicationRefused("publishing requires a human approval record")
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason required")

        validations = self.validations(candidate_id)
        passed = [item for item in validations
                  if item.verdict == "passed" and item.task_id != current.task_id]
        if not passed:
            raise PublicationRefused("publishing requires a passed new-task validation")
        latest = passed[-1]
        rejected = [item for item in validations if item.verdict == "failed"]

        publication = Publication(
            publication_id=f"{candidate_id}:p0001",
            candidate_id=candidate_id,
            task_id=current.task_id,
            scope=current.scope,
            version=current.version,
            validation_ref=latest.validation_id,
            validation_task_id=latest.task_id,
            validation_run_id=latest.run_id,
            rejected_attempts=len(rejected),
            rejected_attempt_refs=tuple(item.validation_id for item in rejected),
            approval=approval,
            at=datetime.now(timezone.utc),
            actor=actor,
            reason=reason,
        )
        record = self._ledger.plan_transition(
            candidate_id,
            "published",
            actor=actor,
            reason=reason,
            approval=approval,
            verification_ref=latest.validation_id,
            validation_task_id=latest.task_id,
        )
        with self._store._connection(write=True) as conn:
            self._insert_publication(conn, publication)
            self._ledger.append_in(conn, record)
        return publication

    # -- 读取 ---------------------------------------------------------------

    def validations(self, candidate_id: str) -> tuple[Validation, ...]:
        """一条候选的全部验证读数，按发生顺序。"""
        with self._store._connection() as conn:
            rows = conn.execute(
                "SELECT data FROM records WHERE kind=? AND id LIKE ? ORDER BY id",
                (VALIDATION_KIND, f"{candidate_id}:%")).fetchall()
        items = [Validation.model_validate_json(row[0]) for row in rows]
        return tuple(sorted(items, key=lambda item: (item.at, item.validation_id)))

    def publications_for(self, candidate_id: str) -> tuple[Publication, ...]:
        """一条候选的全部发布事件。"""
        with self._store._connection() as conn:
            rows = conn.execute(
                "SELECT data FROM records WHERE kind=? AND id LIKE ? ORDER BY id",
                (PUBLICATION_KIND, f"{candidate_id}:%")).fetchall()
        return tuple(Publication.model_validate_json(row[0]) for row in rows)

    def publications_in_scope(self, scope: str) -> tuple[Publication, ...]:
        """某个范围内可读到的发布事件（范围更宽的发布也适用）。"""
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? ORDER BY id",
                                (PUBLICATION_KIND,)).fetchall()
        items = [Publication.model_validate_json(row[0]) for row in rows]
        return tuple(item for item in items if scope_matches(item.scope, scope))

    # -- 内部 ---------------------------------------------------------------

    def _measure(self, task_id: str, run_id: str) -> tuple[Verdict, str, str, tuple[str, ...]]:
        """从产品自己的产物算出这次验证的结论。

        只看终态：运行必须已结束；结论来自该次运行的交付检查结果。
        没有交付证据、检查未通过或运行没结束时是 ``unknown``（缺测记未知）。
        """
        from ..verification.delivery import list_deliveries

        try:
            run = self._store.get_run(run_id)
        except NotFound:
            return "unknown", f"验证运行不存在：{run_id}", "", ()
        if run.task_id != task_id:
            return "unknown", f"运行 {run_id} 不属于任务 {task_id}", "", ()
        if run.status != RunStatus.ENDED:
            return "unknown", f"运行 {run_id} 尚未结束（{run.status.value}）", "", ()
        deliveries = list_deliveries(self._store, run_id)
        if not deliveries:
            return "unknown", f"运行 {run_id} 没有交付证据", "", ()
        checks = [check for delivery in deliveries for check in delivery.checks]
        if not checks:
            return "unknown", f"运行 {run_id} 的交付没有检查结论", "", ()
        criteria = tuple(check.criterion_id for check in checks)
        failed = [check for check in checks if check.verdict == "failed"]
        if failed:
            names = "、".join(check.criterion_id for check in failed)
            return "failed", f"交付检查未通过：{names}", deliveries[0].delivery_id, criteria
        undecided = [check for check in checks if check.verdict in {"unknown", "stale"}]
        if undecided:
            names = "、".join(check.criterion_id for check in undecided)
            return "unknown", f"交付检查缺测：{names}", deliveries[0].delivery_id, criteria
        return "passed", f"交付检查全部通过（{len(checks)} 项）", deliveries[0].delivery_id, criteria

    def _next_validation_id(self, candidate_id: str) -> str:
        """下一条验证读数的标识：``<候选号>:v<序号>``（四位）。"""
        with self._store._connection() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM records WHERE kind=? AND id LIKE ?",
                (VALIDATION_KIND, f"{candidate_id}:%")).fetchone()[0]
        return f"{candidate_id}:v{count + 1:04d}"

    def _append_validation(self, validation: Validation) -> Validation:
        """追加一条验证读数（只追加；同标识不同内容报冲突）。"""
        row_id = validation.validation_id
        payload = validation.model_dump_json()
        with self._store._connection(write=True) as conn:
            row = conn.execute("SELECT data FROM records WHERE id=?", (row_id,)).fetchone()
            if row is not None:
                if row[0] != payload:
                    raise KnowledgeConflict(f"validation record already exists with different content: {row_id}")
                return validation
            conn.execute("INSERT INTO records(id,kind,task_id,data) VALUES (?,?,?,?)",
                         (row_id, VALIDATION_KIND, validation.task_id, payload))
        return validation

    @staticmethod
    def _insert_publication(conn, publication: Publication) -> None:
        """追加一条发布事件（只追加；同标识不同内容报冲突）。"""
        payload = publication.model_dump_json()
        row = conn.execute("SELECT data FROM records WHERE id=?", (publication.publication_id,)).fetchone()
        if row is not None:
            if row[0] != payload:
                raise KnowledgeConflict(
                    f"publication record already exists with different content: {publication.publication_id}")
            return
        conn.execute("INSERT INTO records(id,kind,task_id,data) VALUES (?,?,?,?)",
                     (publication.publication_id, PUBLICATION_KIND, publication.task_id, payload))


__all__ = [
    "KnowledgeRegistry", "Publication", "PublicationRefused", "PUBLICATION_KIND",
    "VALIDATION_KIND", "Validation", "Verdict",
]
