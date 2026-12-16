"""经验候选的验证、发布与撤回（M4 段 2 的 M4-T06，段 3 的 M4-T07）。

这是 ``propose``／``evaluate``／``publish``／``revoke`` 四个操作的**唯一实现**：

- ``propose``：段 1 的搬运入口（来源只取产品已记录的事实），这里只做统一入口；
- ``evaluate``：在**新任务**上验证一次，把读数落成只追加的验证记录；
- ``publish``：把人批准留档、验证读数指针与反例条数一起落成发布事件；
- ``revoke``：把一条**已发布的经验**收回来，落成只追加的撤回事件；
- ``record_adoption``：把"本次任务采用了哪条经验"落成产品自己的引用记录。

八条纪律：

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
6. **撤回也要人批准，批准即生效。** 撤回是人做的决定（所有者 2026-12-09 裁决）：
   缺批准直接拒撤；**批准之后撤回立刻生效**，没有"已批准但仍在用"的空窗，
   也不拆成"先停用后补批"的两步。
7. **撤回只针对被指明的那一条。** 不连带撤回别的经验——范围相近的同伙照旧可用。
8. **撤回只追加，历史不抹。** 撤回前的引用记录、验证读数、发布事件一概保留；
   撤回后的新任务不再采用它，但撤回前用过它的事实仍然查得到。

落库位置：任务库 ``records`` 表，新增四个种类——
``KnowledgeValidation``（验证读数）、``KnowledgePublication``（发布事件）、
``KnowledgeRevocation``（撤回事件）、``KnowledgeAdoption``（采用／引用记录），
**不改既有表结构**；四者都只追加，既有行一个字节都不改。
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
from .trials import (
    TRIAL_KIND,
    USE_KIND,
    KnowledgeTrial,
    KnowledgeUse,
    TrialRefused,
    UseRefused,
    statement_digest,
)

#: 验证读数在任务库 records 表里的种类（新增，不改既有表结构）。
VALIDATION_KIND = "KnowledgeValidation"

#: 发布事件在任务库 records 表里的种类（新增，不改既有表结构）。
PUBLICATION_KIND = "KnowledgePublication"

#: 撤回事件在任务库 records 表里的种类（新增，不改既有表结构）。
REVOCATION_KIND = "KnowledgeRevocation"

#: 采用／引用记录在任务库 records 表里的种类（新增，不改既有表结构）。
ADOPTION_KIND = "KnowledgeAdoption"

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


class Revocation(Record):
    """一条经验被撤回的记录（撤回事件）。

    撤回事件只追加，带齐三样东西：

    - ``approval``：人批准留档（批准人／批准时间／依据）——**撤回也要人批准**
      （所有者 2026-12-09 裁决），缺批准直接拒撤；
    - ``reason``：因为什么反例撤回；
    - ``counterexample_ref``：反例的证据指针（可空，但留痕要能定位到反例）。

    ``replaces`` 用来表达"误撤回"：撤回本身是收权动作、不可回退，
    误撤回以**追加一条撤回撤销记录**（本条的 ``replaces`` 指向误撤那次）表达，
    参照既有约束撤销的 ``replaces`` 语义。旧候选保持"已撤回"、历史可查；
    要重新用这条经验，走**新版本候选**重新提出、验证、发布。

    它**没有任何权限字段**：撤回是收权，不改授权策略。
    """

    revocation_id: str = Field(min_length=1)
    candidate_id: str = Field(min_length=1)
    #: 归属任务（撤回事件归属于候选所在的任务）。
    task_id: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    version: int = Field(ge=1, strict=True)
    #: 本次撤回取代了哪一次撤回（误撤回的撤销记录才填；空=这是第一次撤回）。
    replaces: str = ""
    #: 反例的证据指针（撤回的原因在哪条记录里）。
    counterexample_ref: str = ""
    approval: CandidateApproval
    at: datetime
    actor: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class Adoption(Record):
    """一次"本次任务采用了哪条经验"的记录（引用记录）。

    这是产品自己写下的采用事实，**不是模型的自述**：它记在任务库 ``records`` 表里，
    撤回后依然保留——撤回前的引用历史因此仍然查得到（撤回只追加，不抹历史）。

    撤回之后的新任务不再采用这条经验：产品的可选集合里就没有它了，
    ``record_adoption`` 也会拒收——不是靠"约定大家别用"，是产品侧真的不给用。
    """

    adoption_id: str = Field(min_length=1)
    candidate_id: str = Field(min_length=1)
    #: 采用这次经验的任务与运行。
    task_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    #: 采用时这条经验的版本（历史引用各自带着当时的版本）。
    version: int = Field(ge=1, strict=True)
    at: datetime
    actor: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class PublicationRefused(ValueError):
    """发布被拒：缺人批准、缺通过的新任务验证，或状态不允许发布。"""


class RevocationRefused(ValueError):
    """撤回被拒：缺人批准、候选不在可撤回的状态，或目标不存在。"""


class AdoptionRefused(ValueError):
    """采用被拒：这条经验已撤回、范围不适用或没有发布过。"""


class KnowledgeRegistry:
    """经验候选的提出、验证、发布与撤回。"""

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

        已经"已评估"的候选**可以再试一次**：只追加读数，不再改状态
        （一条候选可能被试很多次，每次都要有自己的读数）。
        """
        current = self._ledger.current(candidate_id)
        if current is None:
            raise LookupError(f"candidate not found: {candidate_id}")
        if current.state not in {"proposed", "evaluated"}:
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
        if current.state == "evaluated":
            # 已经评估过：这次读数照旧留档，状态不再变（一条候选可以试很多次）。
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

    # -- 撤回 ---------------------------------------------------------------

    def revoke(self, candidate_id: str, *, actor: str, reason: str,
               approval: CandidateApproval | None,
               counterexample_ref: str = "", replaces: str = "") -> Revocation:
        """撤回一条已发布的经验；或者撤销一次误撤回。

        四道门，缺一不可（``replaces`` 为空时）：

        1. 候选必须处在**已发布**（没有发布过的东西无从撤回）；
        2. 必须带**人批准留档**（批准人／批准时间／依据）——缺批准直接拒撤
           （所有者 2026-12-09 裁决：发布与撤回都要人批准）；
        3. 撤回**只针对被指明的那一条**，不连带撤回别的经验；
        4. 撤回事件与候选的"已撤回"记录在**同一次写事务**里落库：
           批准之后**即刻生效**，不留"已批准但仍在用"的空窗。

        ``replaces`` 不为空时是**撤销一次误撤回**：此时候选已经在"已撤回"，
        本次只追加一条取代旧撤回的撤回事件，不动候选状态。
        撤回是收权动作，旧撤回被取代后这条经验重新可用——
        候选状态里"已撤回"仍如实留着（事实经过不改写），可用性看生效的撤回。
        """
        current = self._ledger.current(candidate_id)
        if current is None:
            raise LookupError(f"candidate not found: {candidate_id}")
        if approval is None:
            raise RevocationRefused("revoking requires a human approval record")
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason required")

        if replaces:
            # 撤销一次误撤回：旧撤回必须存在，且候选确实处在"已撤回"。
            if current.state != "withdrawn":
                raise RevocationRefused(f"nothing to undo, candidate is {current.state}")
            if not any(item.revocation_id == replaces for item in self.revocations(candidate_id)):
                raise RevocationRefused(f"no such revocation to replace: {replaces}")
        else:
            if current.state == "published":
                pass
            elif current.state == "withdrawn" and not self.is_revoked(candidate_id):
                # 之前的撤回被撤销过（误撤回），经验重新可用：现在可以再撤一次，
                # 候选状态已经是"已撤回"，不需要再追加一条状态记录。
                pass
            else:
                raise RevocationRefused(
                    f"only a published candidate can be revoked: {current.state}")

        revocation = Revocation(
            revocation_id=self._next_revocation_id(candidate_id),
            candidate_id=candidate_id,
            task_id=current.task_id,
            scope=current.scope,
            version=current.version,
            replaces=replaces,
            counterexample_ref=counterexample_ref,
            approval=approval,
            at=datetime.now(timezone.utc),
            actor=actor,
            reason=reason,
        )
        if replaces or current.state == "withdrawn":
            # 撤销一次误撤回：不动候选状态，只追加一条撤回事件。
            # （候选状态里"已撤回"仍如实留着；可用性看生效的撤回。）
            with self._store._connection(write=True) as conn:
                self._insert_revocation(conn, revocation)
            return revocation

        record = self._ledger.plan_transition(
            candidate_id,
            "withdrawn",
            actor=actor,
            reason=reason,
            approval=approval,
        )
        with self._store._connection(write=True) as conn:
            self._insert_revocation(conn, revocation)
            self._ledger.append_in(conn, record)
        return revocation

    # -- 采用 ---------------------------------------------------------------

    def record_adoption(self, candidate_id: str, *, task_id: str, run_id: str,
                        scope: str, actor: str, reason: str) -> Adoption:
        """记一条"本次任务采用了这条经验"的引用记录。

        这是产品自己写下的采用事实（不是模型的自述）。三道门：

        1. 这条经验得**发布过**；
        2. 它**不能处在生效的撤回下**——撤回之后的新任务不再采用它；
        3. 采用的任务必须在它的**适用范围之内**——范围外不误用。

        引用记录只追加：撤回前的历史引用永远查得到。
        """
        current = self._ledger.current(candidate_id)
        if current is None:
            raise LookupError(f"candidate not found: {candidate_id}")
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason required")
        if not self.publications_for(candidate_id):
            raise AdoptionRefused(f"candidate was never published: {candidate_id}")
        if self.is_revoked(candidate_id):
            raise AdoptionRefused(f"candidate is revoked: {candidate_id}")
        if not scope_matches(current.scope, scope):
            raise AdoptionRefused(
                f"candidate scope {current.scope} does not cover {scope}")
        adoption = Adoption(
            adoption_id=self._next_adoption_id(candidate_id),
            candidate_id=candidate_id,
            task_id=task_id,
            run_id=run_id,
            scope=current.scope,
            version=current.version,
            at=datetime.now(timezone.utc),
            actor=actor,
            reason=reason,
        )
        return self._append_adoption(adoption)

    # -- 试用 ---------------------------------------------------------------

    def register_trial(self, candidate_id: str, *, task_id: str, actor: str,
                       reason: str) -> KnowledgeTrial:
        """把一条**未发布**的候选交给某个新任务试用（登记一次试用）。

        五道门，缺一不可：

        1. 候选得存在，且**没有处在生效的撤回之下**——撤回即刻生效，
           撤回之后不再有新的试用；
        2. 候选得处在"已提出／已评估"——**已发布**的经验不需要再试用，
           它已经是能力目录里的东西；
        3. 试用任务得存在；
        4. 试用任务**不得等于候选的归属任务**——拿提出它的那批材料自己复问，
           读数没有意义；
        5. 试用任务的项目得在候选的**适用范围之内**——范围外不试。
        """
        current = self._ledger.current(candidate_id)
        if current is None:
            raise LookupError(f"candidate not found: {candidate_id}")
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason required")
        if self.is_revoked(candidate_id):
            raise TrialRefused(f"candidate is revoked: {candidate_id}")
        if current.state not in {"proposed", "evaluated"}:
            raise TrialRefused(f"only an unpublished candidate can be tried: {current.state}")
        try:
            self._store.get_task(task_id)
        except NotFound as exc:
            raise TrialRefused(f"task not found: {task_id}") from exc
        if task_id == current.task_id:
            raise TrialRefused("a candidate must be tried on a new task, not its own task")
        scope = self._task_scope(task_id)
        if not scope:
            raise TrialRefused("the trial task has no project scope")
        if not scope_matches(current.scope, scope):
            raise TrialRefused(
                f"candidate scope {current.scope} does not cover {scope}")
        trial = KnowledgeTrial(
            trial_id=self._next_trial_id(candidate_id),
            candidate_id=candidate_id,
            task_id=task_id,
            scope=scope,
            version=current.version,
            statement=current.statement,
            statement_digest=statement_digest(current.statement),
            at=datetime.now(timezone.utc),
            actor=actor,
            reason=reason,
        )
        return self._append_trial(trial)

    def record_use(self, candidate_id: str, *, task_id: str, run_id: str,
                   actor: str, reason: str) -> KnowledgeUse:
        """记一条"这次任务真的用上了这条候选的建议"的事实。

        三道门：

        1. 这次任务得**登记过试用**——没登记就不许用（试用是显式指派的）；
        2. 候选不能处在生效的撤回之下；
        3. 同一候选在同一次运行里只记一条（重复动手不重复计数）。
        """
        current = self._ledger.current(candidate_id)
        if current is None:
            raise LookupError(f"candidate not found: {candidate_id}")
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason required")
        trials = [item for item in self.trials_for(candidate_id) if item.task_id == task_id]
        if not trials:
            raise UseRefused(f"task {task_id} has no registered trial: {candidate_id}")
        if self.is_revoked(candidate_id):
            raise UseRefused(f"candidate is revoked: {candidate_id}")
        existing = [item for item in self.uses_for(candidate_id) if item.run_id == run_id]
        if existing:
            return existing[0]
        trial = trials[-1]
        use = KnowledgeUse(
            use_id=self._next_use_id(candidate_id),
            candidate_id=candidate_id,
            trial_id=trial.trial_id,
            task_id=task_id,
            run_id=run_id,
            scope=trial.scope,
            version=trial.version,
            statement=trial.statement,
            statement_digest=trial.statement_digest,
            at=datetime.now(timezone.utc),
            actor=actor,
            reason=reason,
        )
        return self._append_use(use)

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

    def revocations(self, candidate_id: str) -> tuple[Revocation, ...]:
        """一条候选的全部撤回事件，按发生顺序。"""
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? AND id LIKE ? ORDER BY id",
                                (REVOCATION_KIND, f"{candidate_id}:%")).fetchall()
        items = [Revocation.model_validate_json(row[0]) for row in rows]
        return tuple(sorted(items, key=lambda item: (item.at, item.revocation_id)))

    def effective_revocations(self, candidate_id: str) -> tuple[Revocation, ...]:
        """**当前生效**的撤回事件。

        误撤回以追加一条取代旧撤回的事件表达（``replaces``），被取代的那条
        不再生效——与既有约束撤销的 ``replaces`` 语义一致。既有行一个字节都不改。

        判定规则：只有"本身是撤回"（``replaces`` 为空）且**没有被后来的一次
        撤回撤销**的事件才算生效。撤销记录自己不是一次撤回。
        """
        items = self.revocations(candidate_id)
        cancelled = {item.replaces for item in items if item.replaces}
        return tuple(item for item in items
                     if not item.replaces and item.revocation_id not in cancelled)

    def is_revoked(self, candidate_id: str) -> bool:
        """这条经验现在是否处在生效的撤回之下（撤回后新任务不再采用它）。"""
        return bool(self.effective_revocations(candidate_id))

    def adoptions(self, candidate_id: str) -> tuple[Adoption, ...]:
        """一条候选的全部引用记录（"这次任务采用了它"），按发生顺序。"""
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? AND id LIKE ? ORDER BY id",
                                (ADOPTION_KIND, f"{candidate_id}:%")).fetchall()
        items = [Adoption.model_validate_json(row[0]) for row in rows]
        return tuple(sorted(items, key=lambda item: (item.at, item.adoption_id)))

    def trials_for(self, candidate_id: str) -> tuple[KnowledgeTrial, ...]:
        with self._store._connection() as conn:
            rows = conn.execute(
                "SELECT data FROM records WHERE kind=? AND id LIKE ? ORDER BY id",
                (TRIAL_KIND, f"{candidate_id}:%")).fetchall()
        items = [KnowledgeTrial.model_validate_json(row[0]) for row in rows]
        return tuple(sorted(items, key=lambda item: (item.at, item.trial_id)))

    def trials_for_task(self, task_id: str) -> tuple[KnowledgeTrial, ...]:
        with self._store._connection() as conn:
            rows = conn.execute(
                "SELECT data FROM records WHERE kind=? ORDER BY id", (TRIAL_KIND,)).fetchall()
        items = [KnowledgeTrial.model_validate_json(row[0]) for row in rows]
        return tuple(sorted((item for item in items if item.task_id == task_id),
                            key=lambda item: (item.at, item.trial_id)))

    def uses_for(self, candidate_id: str) -> tuple[KnowledgeUse, ...]:
        with self._store._connection() as conn:
            rows = conn.execute(
                "SELECT data FROM records WHERE kind=? AND id LIKE ? ORDER BY id",
                (USE_KIND, f"{candidate_id}:%")).fetchall()
        items = [KnowledgeUse.model_validate_json(row[0]) for row in rows]
        return tuple(sorted(items, key=lambda item: (item.at, item.use_id)))

    def uses_for_run(self, run_id: str) -> tuple[KnowledgeUse, ...]:
        with self._store._connection() as conn:
            rows = conn.execute(
                "SELECT data FROM records WHERE kind=? ORDER BY id", (USE_KIND,)).fetchall()
        items = [KnowledgeUse.model_validate_json(row[0]) for row in rows]
        return tuple(sorted((item for item in items if item.run_id == run_id),
                            key=lambda item: (item.at, item.use_id)))

    def available_candidates(self, scope: str) -> tuple[CandidateRecord, ...]:
        """某个范围内**现在可用**的候选（发布过、没被撤回、在适用范围内）。

        这是新任务选经验时的读入口：撤回之后这条经验不在集合里了，
        所以新任务不会采用它——不是靠约定，是产品侧的集合本身不含它。

        可用性看**生效的撤回**，不看候选状态里的最后一条：一次误撤回被
        追加的撤回撤销事件取代之后，这条经验重新可用，而候选状态里
        "曾被撤回"仍如实留着——事实经过不改写，当下的可用性另算。
        """
        out = []
        for candidate in self._ledger.list_all():
            if not self.publications_for(candidate.candidate_id):
                continue
            if self.is_revoked(candidate.candidate_id):
                continue
            if not scope_matches(candidate.scope, scope):
                continue
            out.append(candidate)
        return tuple(out)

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

    def _next_revocation_id(self, candidate_id: str) -> str:
        """下一条撤回事件的标识：``<候选号>:r<序号>``（四位）。"""
        with self._store._connection() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM records WHERE kind=? AND id LIKE ?",
                (REVOCATION_KIND, f"{candidate_id}:%")).fetchone()[0]
        return f"{candidate_id}:r{count + 1:04d}"

    def _next_adoption_id(self, candidate_id: str) -> str:
        """下一条引用记录的标识：``<候选号>:a<序号>``（四位）。"""
        with self._store._connection() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM records WHERE kind=? AND id LIKE ?",
                (ADOPTION_KIND, f"{candidate_id}:%")).fetchone()[0]
        return f"{candidate_id}:a{count + 1:04d}"

    def _next_trial_id(self, candidate_id: str) -> str:
        """下一条试用登记的标识：``<候选号>:t<序号>``（四位）。"""
        with self._store._connection() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM records WHERE kind=? AND id LIKE ?",
                (TRIAL_KIND, f"{candidate_id}:%")).fetchone()[0]
        return f"{candidate_id}:t{count + 1:04d}"

    def _next_use_id(self, candidate_id: str) -> str:
        """下一条采用事实的标识：``<候选号>:u<序号>``（四位）。"""
        with self._store._connection() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM records WHERE kind=? AND id LIKE ?",
                (USE_KIND, f"{candidate_id}:%")).fetchone()[0]
        return f"{candidate_id}:u{count + 1:04d}"

    def _task_scope(self, task_id: str) -> str:
        """任务的适用范围：任务所属项目的标识（与能力目录同一把尺子）。"""
        from ..capabilities import task_scope

        try:
            return task_scope(self._store, task_id)
        except Exception:  # noqa: BLE001 读不到任务就是没有范围
            return ""

    def _append_trial(self, trial: KnowledgeTrial) -> KnowledgeTrial:
        """追加一条试用登记（只追加；同标识不同内容报冲突）。"""
        row_id = trial.trial_id
        payload = trial.model_dump_json()
        with self._store._connection(write=True) as conn:
            row = conn.execute("SELECT data FROM records WHERE id=?", (row_id,)).fetchone()
            if row is not None:
                if row[0] != payload:
                    raise KnowledgeConflict(
                        f"trial record already exists with different content: {row_id}")
                return trial
            conn.execute("INSERT INTO records(id,kind,task_id,data) VALUES (?,?,?,?)",
                         (row_id, TRIAL_KIND, trial.task_id, payload))
        return trial

    def _append_use(self, use: KnowledgeUse) -> KnowledgeUse:
        """追加一条采用事实（只追加；同标识不同内容报冲突）。"""
        row_id = use.use_id
        payload = use.model_dump_json()
        with self._store._connection(write=True) as conn:
            row = conn.execute("SELECT data FROM records WHERE id=?", (row_id,)).fetchone()
            if row is not None:
                if row[0] != payload:
                    raise KnowledgeConflict(
                        f"use record already exists with different content: {row_id}")
                return use
            conn.execute("INSERT INTO records(id,kind,task_id,data) VALUES (?,?,?,?)",
                         (row_id, USE_KIND, use.task_id, payload))
        return use

    def _append_adoption(self, adoption: Adoption) -> Adoption:
        """追加一条引用记录（只追加；同标识不同内容报冲突）。"""
        row_id = adoption.adoption_id
        payload = adoption.model_dump_json()
        with self._store._connection(write=True) as conn:
            row = conn.execute("SELECT data FROM records WHERE id=?", (row_id,)).fetchone()
            if row is not None:
                if row[0] != payload:
                    raise KnowledgeConflict(
                        f"adoption record already exists with different content: {row_id}")
                return adoption
            conn.execute("INSERT INTO records(id,kind,task_id,data) VALUES (?,?,?,?)",
                         (row_id, ADOPTION_KIND, adoption.task_id, payload))
        return adoption

    @staticmethod
    def _insert_revocation(conn, revocation: Revocation) -> None:
        """追加一条撤回事件（只追加；同标识不同内容报冲突）。"""
        payload = revocation.model_dump_json()
        row = conn.execute("SELECT data FROM records WHERE id=?", (revocation.revocation_id,)).fetchone()
        if row is not None:
            if row[0] != payload:
                raise KnowledgeConflict(
                    f"revocation record already exists with different content: {revocation.revocation_id}")
            return
        conn.execute("INSERT INTO records(id,kind,task_id,data) VALUES (?,?,?,?)",
                     (revocation.revocation_id, REVOCATION_KIND, revocation.task_id, payload))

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
    "ADOPTION_KIND", "Adoption", "AdoptionRefused", "KnowledgeRegistry",
    "PUBLICATION_KIND", "Publication", "PublicationRefused", "REVOCATION_KIND",
    "Revocation", "RevocationRefused", "TRIAL_KIND", "TrialRefused", "USE_KIND",
    "UseRefused", "VALIDATION_KIND", "Validation", "Verdict",
]
