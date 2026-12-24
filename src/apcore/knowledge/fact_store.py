"""客户事实、引用记录与业务线归集的**只追加落库与读取**。

落点是任务库的 ``records`` 表（新增三个 kind：``KnowledgeFact``／``FactReference``／
``KnowledgeBusinessLine``），**不改既有表结构、不做迁移**。

租户隔离是物理的：任务库路径由当前租户决定（``settings.task_db_path``
→ ``state_dir`` → ``tenant_home``），换个租户就读不到别的租户的事实。

三条纪律：

1. **只追加**：事实每次状态变化占一行（行号 ``<事实号>:<序号>``），
   **既有行一个字节都不改**，当前状态＝序号最大的那一行。
2. **同一标识同一内容是幂等的**，不同内容报冲突——账本不允许覆盖。
3. **改版不覆盖历史**：新版本追加新行，旧版仍在，
   所以「某次交付引用的是哪一版」查得到。
"""
from __future__ import annotations

from .facts import (
    BUSINESS_LINE_KIND,
    FACT_KIND,
    REFERENCE_KIND,
    BusinessLine,
    FactConflict,
    FactReference,
    KnowledgeFact,
)


class FactLedger:
    """客户事实与业务线归集的只追加账本。"""

    def __init__(self, store):
        self._store = store

    # -- 事实 ---------------------------------------------------------------

    def append_fact(self, record: KnowledgeFact) -> KnowledgeFact:
        """追加一条事实记录；同一标识同一内容幂等，不同内容报冲突。"""
        record = KnowledgeFact.model_validate(record)
        row_id = f"{record.fact_id}:{record.sequence:04d}"
        payload = record.model_dump_json()
        with self._store._connection(write=True) as conn:
            row = conn.execute("SELECT data FROM records WHERE id=?", (row_id,)).fetchone()
            if row is not None:
                if row[0] != payload:
                    raise FactConflict(f"fact record already exists with different content: {row_id}")
                return record
            conn.execute("INSERT INTO records(id,kind,task_id,data) VALUES (?,?,?,?)",
                         (row_id, FACT_KIND, "", payload))
        return record

    def fact_history(self, fact_id: str) -> tuple[KnowledgeFact, ...]:
        """一条事实的全部历史（按序号递增）。"""
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? AND id LIKE ? ORDER BY id",
                                (FACT_KIND, f"{fact_id}:%")).fetchall()
        return tuple(KnowledgeFact.model_validate_json(row[0]) for row in rows)

    def current_fact(self, fact_id: str) -> KnowledgeFact | None:
        """一条事实的当前形态；没有就是没有。"""
        items = self.fact_history(fact_id)
        return items[-1] if items else None

    def list_facts(self) -> tuple[KnowledgeFact, ...]:
        """本租户里全部事实的当前形态（每个事实一条，取最新）。"""
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? ORDER BY id",
                                (FACT_KIND,)).fetchall()
        items = [KnowledgeFact.model_validate_json(row[0]) for row in rows]
        return tuple(_latest_each(items, "fact_id"))

    # -- 引用记录 -----------------------------------------------------------

    def append_reference(self, record: FactReference) -> FactReference:
        """追加一条引用记录；同一引用号同一内容幂等，不同内容报冲突。"""
        record = FactReference.model_validate(record)
        with self._store._connection(write=True) as conn:
            row = conn.execute("SELECT data FROM records WHERE id=?", (record.reference_id,)).fetchone()
            payload = record.model_dump_json()
            if row is not None:
                if row[0] != payload:
                    raise FactConflict(f"reference already exists with different content: {record.reference_id}")
                return record
            conn.execute("INSERT INTO records(id,kind,task_id,data) VALUES (?,?,?,?)",
                         (record.reference_id, REFERENCE_KIND, record.task_id, payload))
        return record

    def references_for(self, fact_id: str) -> tuple[FactReference, ...]:
        """某条事实被引用的历史（按时间递增）。"""
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? AND id LIKE ? ORDER BY id",
                                (REFERENCE_KIND, f"fr-{fact_id}:%")).fetchall()
        return tuple(FactReference.model_validate_json(row[0]) for row in rows)

    def list_references(self) -> tuple[FactReference, ...]:
        """本租户里全部引用记录。"""
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? ORDER BY id",
                                (REFERENCE_KIND,)).fetchall()
        return tuple(FactReference.model_validate_json(row[0]) for row in rows)

    # -- 业务线 -------------------------------------------------------------

    def append_business_line(self, record: BusinessLine) -> BusinessLine:
        """追加一条业务线记录（项目集合每变一次占一行）。"""
        record = BusinessLine.model_validate(record)
        row_id = f"{record.business_line_id}:{record.sequence:04d}"
        payload = record.model_dump_json()
        with self._store._connection(write=True) as conn:
            row = conn.execute("SELECT data FROM records WHERE id=?", (row_id,)).fetchone()
            if row is not None:
                if row[0] != payload:
                    raise FactConflict(f"business line record already exists with different content: {row_id}")
                return record
            conn.execute("INSERT INTO records(id,kind,task_id,data) VALUES (?,?,?,?)",
                         (row_id, BUSINESS_LINE_KIND, "", payload))
        return record

    def business_line_history(self, business_line_id: str) -> tuple[BusinessLine, ...]:
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? AND id LIKE ? ORDER BY id",
                                (BUSINESS_LINE_KIND, f"{business_line_id}:%")).fetchall()
        return tuple(BusinessLine.model_validate_json(row[0]) for row in rows)

    def current_business_line(self, business_line_id: str) -> BusinessLine | None:
        items = self.business_line_history(business_line_id)
        return items[-1] if items else None

    def list_business_lines(self) -> tuple[BusinessLine, ...]:
        with self._store._connection() as conn:
            rows = conn.execute("SELECT data FROM records WHERE kind=? ORDER BY id",
                                (BUSINESS_LINE_KIND,)).fetchall()
        items = [BusinessLine.model_validate_json(row[0]) for row in rows]
        return tuple(_latest_each(items, "business_line_id"))


def _latest_each(items: list, key: str) -> list:
    latest: dict[str, object] = {}
    for item in items:
        latest[getattr(item, key)] = item
    return sorted(latest.values(), key=lambda item: getattr(item, key))


__all__ = ["FactLedger"]
