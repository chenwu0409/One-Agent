"""SQLite checkpointer 宿主。

设计约束（与项目红线一致）：
1. 状态落盘是"持久化事实"，磁盘上的 SQLite 才是真相，对话只是视图；
2. 换后端只有一个开关（settings.ap_state_backend），图代码不感知存储细节；
3. 线程安全：HTTP 侧会把图跑在后台线程里，同一个连接会被多线程共用，
   所以连接用 check_same_thread=False，并配一把可重入锁串行化写入。

表结构由 langgraph-checkpoint-sqlite 维护（checkpoints / writes），
本模块只负责"谁来开这个库、有哪些运维动作（列表 / 删线程 / 快照 / 回放）"。
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver

from ..settings import get_settings

_LOCK = threading.RLock()
_STORES: dict[tuple[str, str], "CheckpointStore"] = {}

# 取"最新一条"时先取几条候选再按时间挑。
# 理由：checkpoint_id 是时间有序的（uuid6），但时间戳精确到微秒，
# 同一毫秒内可能落了好几条，取几条候选按时间排序才与旧口径（按 ts 排序）一致。
_LATEST_CANDIDATES = 4

# 补一条按"会话 + 落库顺序"排的索引。
#
# 主键是 (thread_id, checkpoint_ns, checkpoint_id)：按 checkpoint_id 排序
# 用不上它——SQLite 只能把该 thread 的历史行全部读出来再排序。一场长会话
# 的历史有几百条，每条都存了整段对话（单条可达 1MB），于是"取最新一条"
# 要读几百 MB、几秒钟，界面就一直转圈。
#
# checkpoint_id 由 uuid6 生成，本身按时间递增，所以这条索引既让排序走索引，
# "取到的还是最新那条"的结论也不变。
_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_checkpoints_thread_cid "
    "ON checkpoints(thread_id, checkpoint_id)"
)


class LockedSqliteSaver(SqliteSaver):
    """给 SQLite saver 加一把可重入锁。

    HTTP 侧会把图跑在后台线程里，多个任务可能共用同一个连接。
    sqlite3 的连接级操作虽然有 GIL 兜底，但事务边界仍可能交叉，
    这里显式串行化写入，保证 checkpoint 落库是原子的。
    """

    def __init__(self, conn: sqlite3.Connection, serde=None) -> None:
        super().__init__(conn, serde=serde)
        self.io_lock = threading.RLock()

    def put(self, config, checkpoint, metadata, new_versions=None):
        with self.io_lock:
            return super().put(config, checkpoint, metadata, new_versions)

    def put_writes(self, config, writes, task_id, task_path=""):
        with self.io_lock:
            return super().put_writes(config, writes, task_id, task_path)

    def get_tuple(self, config):
        with self.io_lock:
            return super().get_tuple(config)

    def list(self, config, *args, **kwargs):
        with self.io_lock:
            return list(super().list(config, *args, **kwargs))

    def delete_thread(self, thread_id):
        with self.io_lock:
            return super().delete_thread(thread_id)


class CheckpointStore:
    """持有一个 checkpointer 实例，并提供运维视角的查询能力。"""

    def __init__(self, db_path: Path | str | None = None, backend: str | None = None) -> None:
        settings = get_settings()
        self.backend = (backend or settings.ap_state_backend or "sqlite").strip().lower()
        self.db_path = Path(db_path).expanduser() if db_path else settings.state_db_path
        self._lock = threading.RLock()
        self._saver: BaseCheckpointSaver | None = None
        self._conn: sqlite3.Connection | None = None
        self._read_conn: sqlite3.Connection | None = None

    # ---------------------------------------------------------------- 生命周期

    @property
    def saver(self) -> BaseCheckpointSaver:
        """惰性创建 saver。memory 后端用于单测隔离，sqlite 后端用于真实运行。"""
        if self._saver is None:
            with self._lock:
                if self._saver is None:
                    self._saver = self._build()
        return self._saver

    def _build(self) -> BaseCheckpointSaver:
        if self.backend == "memory":
            return MemorySaver()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        # WAL：读写不互相阻塞，崩溃后也能恢复到最后一个已提交事务
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=5000")
        saver = LockedSqliteSaver(conn)
        saver.setup()
        self._conn = conn
        self._ensure_indexes(conn)
        return saver

    def _ensure_indexes(self, conn: sqlite3.Connection | None = None) -> None:
        """补齐查询要用的索引（幂等，重复调用无副作用）。

        建索引要扫一遍表，库大时不是一瞬间的事；所以只在开库时做一次，
        建好之后这条语句就是空操作。
        """
        target = conn
        owns = False
        if target is None:
            try:
                target = sqlite3.connect(self.db_path)
                target.execute("PRAGMA busy_timeout=5000")
                owns = True
            except sqlite3.Error:
                return
        try:
            target.execute(_INDEX_SQL)
            target.commit()
        except sqlite3.Error:
            # 建不出来不算故障：查询退回到旧口径（慢，但不会错）。
            pass
        finally:
            if owns:
                try:
                    target.close()
                except sqlite3.Error:
                    pass

    def close(self) -> None:
        with self._lock:
            if self._read_conn is not None:
                self._read_conn.close()
                self._read_conn = None
            if self._conn is not None:
                self._conn.close()
                self._conn = None
            self._saver = None

    @property
    def read_conn(self) -> sqlite3.Connection | None:
        """专用于查询的独立连接。

        写库走 saver 那条连接，查询走这条：两边不共用连接，
        查询就不会插进写的事务里，也不会让读把写堵住。
        库文件还不存在时返回 None（调用方走通用退路）。
        """
        if self.backend != "sqlite":
            return None
        with self._lock:
            if self._read_conn is None:
                if not Path(self.db_path).exists():
                    return None
                try:
                    conn = sqlite3.connect(self.db_path, check_same_thread=False)
                except sqlite3.Error:
                    return None
                conn.execute("PRAGMA busy_timeout=5000")
                self._read_conn = conn
                # 只读进程也要有这条索引（否则查询退回到"全表排序"的慢口径）。
                self._ensure_indexes(conn)
            return self._read_conn

    # ---------------------------------------------------------------- 查询动作

    # -- 读库的小工具 ------------------------------------------------------

    def _decode(self, type_: Any, blob: Any) -> dict[str, Any]:
        """解一条 checkpoint。**解不了就当没有这一条**，不当成错误。

        库里偶尔会有类型不明的行（写坏了、类型列是空的）。
        一条坏行不该把整页查询带崩——崩了就是控制台整页空白。
        """
        if not type_ or blob is None:
            return {}
        try:
            data = self.saver.serde.loads_typed((type_, blob))
        except Exception:  # noqa: BLE001 解不了就跳过这一行
            return {}
        return data if isinstance(data, dict) else {}

    def _tuple(
        self,
        thread_id: str,
        ns: str,
        cid: str,
        parent: str | None,
        data: dict[str, Any],
        metadata: Any,
    ) -> Any:
        """按 langgraph 的形状拼一条 checkpoint 记录。"""
        from langgraph.checkpoint.base import CheckpointTuple

        try:
            meta = json.loads(metadata) if isinstance(metadata, (bytes, str)) else {}
        except ValueError:
            meta = {}
        if not isinstance(meta, dict):
            meta = {}
        parent_config = (
            {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": ns,
                    "checkpoint_id": parent,
                }
            }
            if parent
            else None
        )
        return CheckpointTuple(
            {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": ns,
                    "checkpoint_id": cid,
                }
            },
            data,
            meta,
            parent_config,
            None,
        )

    def checkpoints(self, thread_id: str, limit: int | None = None) -> list[Any]:
        """取一个 thread 的全部 checkpoint，按时间正序（最早在前）。"""
        if self.backend == "sqlite":
            try:
                return self._checkpoints_sql(thread_id, limit)
            except sqlite3.Error:
                pass
        cfg = {"configurable": {"thread_id": thread_id}}
        items = list(self.saver.list(cfg, limit=limit))
        items.sort(key=lambda t: (t.checkpoint.get("ts", ""), t.checkpoint.get("id", "")))
        return items

    def _checkpoints_sql(self, thread_id: str, limit: int | None) -> list[Any]:
        conn = self.read_conn
        if conn is None:
            raise sqlite3.OperationalError("状态库还没建好")
        sql = (
            "select checkpoint_ns, checkpoint_id, parent_checkpoint_id, type, checkpoint, metadata "
            "from checkpoints where thread_id = ? order by checkpoint_id desc"
        )
        params: tuple[Any, ...] = (thread_id,)
        if limit is not None:
            sql += " limit ?"
            params = (thread_id, int(limit))
        rows = conn.execute(sql, params).fetchall()
        items: list[Any] = []
        for ns, cid, parent, type_, blob, metadata in rows:
            data = self._decode(type_, blob)
            if not data:
                continue
            items.append(self._tuple(thread_id, ns, cid, parent, data, metadata))
        items.sort(key=lambda t: (t.checkpoint.get("ts", ""), t.checkpoint.get("id", "")))
        return items

    def latest(self, thread_id: str) -> Any | None:
        """取一个 thread 最新的一条 checkpoint。

        只取几条最新候选（不是全部历史）再按时间挑。
        旧口径是把整个 thread 的 checkpoint 全解一遍，长对话几百条时
        一次查询要好几秒，还占着写库的锁——控制台每 0.6 秒轮询一次，
        足以把整个服务堵住。
        """
        if self.backend == "sqlite":
            try:
                return self._latest_sql(thread_id)
            except sqlite3.Error:
                pass
        cfg = {"configurable": {"thread_id": thread_id}}
        try:
            items = list(self.saver.list(cfg, limit=_LATEST_CANDIDATES))
        except Exception:  # noqa: BLE001 读不出来就报"没有"，不当成服务故障
            return None
        if not items:
            return None
        items.sort(key=lambda t: (t.checkpoint.get("ts", ""), t.checkpoint.get("id", "")))
        return items[-1]

    def _latest_sql(self, thread_id: str) -> Any | None:
        conn = self.read_conn
        if conn is None:
            raise sqlite3.OperationalError("状态库还没建好")
        rows = conn.execute(
            "select checkpoint_ns, checkpoint_id, parent_checkpoint_id, type, checkpoint, metadata "
            "from checkpoints where thread_id = ? order by checkpoint_id desc limit ?",
            (thread_id, _LATEST_CANDIDATES),
        ).fetchall()
        best: tuple[tuple[str, str], Any] | None = None
        for ns, cid, parent, type_, blob, metadata in rows:
            data = self._decode(type_, blob)
            if not data:
                continue
            key = (str(data.get("ts", "")), str(data.get("id", "") or cid))
            if best is None or key > best[0]:
                best = (key, self._tuple(thread_id, ns, cid, parent, data, metadata))
        return best[1] if best else None

    def has_thread(self, thread_id: str) -> bool:
        return self.latest(thread_id) is not None

    def list_threads(self) -> list[dict[str, Any]]:
        """列出所有 thread 及其 checkpoint 数量与最近活动时间。

        每个 thread 只解最新那一条 checkpoint，其余用 SQL 聚合。
        旧口径是把整个库的 checkpoint 全解一遍（几千条、几十 MB），
        控制台每 8 秒轮询一次，等于持续把服务按住。
        """
        if self.backend == "sqlite":
            try:
                return self._list_threads_sql()
            except sqlite3.Error:
                pass
            except Exception:  # noqa: BLE001 一条坏行不该让整页查询失败
                pass
        return self._list_threads_generic()

    def _list_threads_sql(self) -> list[dict[str, Any]]:
        conn = self.read_conn
        if conn is None:
            raise sqlite3.OperationalError("状态库还没建好")
        counts = conn.execute(
            "select thread_id, count(*) from checkpoints group by thread_id"
        ).fetchall()
        rows: list[dict[str, Any]] = []
        for tid, count in counts:
            candidates = conn.execute(
                "select checkpoint_id, type, checkpoint from checkpoints "
                "where thread_id = ? order by checkpoint_id desc limit ?",
                (tid, _LATEST_CANDIDATES),
            ).fetchall()
            last_ts = ""
            last_id = ""
            for cid, type_, blob in candidates:
                data = self._decode(type_, blob)
                if not data:
                    continue
                ts = str(data.get("ts", ""))
                if ts >= last_ts:
                    last_ts = ts
                    last_id = str(data.get("id", "") or cid)
            rows.append(
                {
                    "thread_id": str(tid),
                    "checkpoints": int(count),
                    "last_ts": last_ts,
                    "last_checkpoint_id": last_id,
                }
            )
        return sorted(rows, key=lambda b: b["last_ts"], reverse=True)

    def _list_threads_generic(self) -> list[dict[str, Any]]:
        buckets: dict[str, dict[str, Any]] = {}
        for tup in self.saver.list(None):
            tid = (tup.config or {}).get("configurable", {}).get("thread_id", "unknown")
            bucket = buckets.setdefault(
                tid, {"thread_id": tid, "checkpoints": 0, "last_ts": "", "last_checkpoint_id": ""}
            )
            bucket["checkpoints"] += 1
            ts = str(tup.checkpoint.get("ts", ""))
            if ts >= bucket["last_ts"]:
                bucket["last_ts"] = ts
                bucket["last_checkpoint_id"] = str(tup.checkpoint.get("id", ""))
        return sorted(buckets.values(), key=lambda b: b["last_ts"], reverse=True)

    def delete_thread(self, thread_id: str) -> None:
        """删除一个 thread 的全部 checkpoint（人工清理用）。"""
        self.saver.delete_thread(thread_id)

    def prune_thread(self, thread_id: str, keep: int = 50) -> int:
        """只保留该 thread 最近的 keep 个 checkpoint，删掉更旧的（含其 writes）。

        保留最老那条的父节点，避免断链与 pending writes 丢失。
        keep<=0 表示不清理。返回被删除的 checkpoint 数量。
        """
        if keep <= 0 or self.backend != "sqlite":
            return 0
        with self._lock:
            conn = self._conn
            if conn is None:
                return 0
            rows = conn.execute(
                "select checkpoint_id, parent_checkpoint_id from checkpoints "
                "where thread_id = ? order by checkpoint_id desc",
                (thread_id,),
            ).fetchall()
            if len(rows) <= keep:
                return 0
            keep_ids = [r[0] for r in rows[:keep]]
            parent = rows[keep - 1][1]
            if parent and parent not in keep_ids:
                keep_ids.append(parent)
            placeholders = ",".join("?" * len(keep_ids))
            deleted = conn.execute(
                f"delete from checkpoints where thread_id = ? and checkpoint_id not in ({placeholders})",
                [thread_id, *keep_ids],
            ).rowcount
            conn.execute(
                f"delete from writes where thread_id = ? and checkpoint_id not in ({placeholders})",
                [thread_id, *keep_ids],
            )
            conn.commit()
            return deleted

    def prune_all(self, keep: int = 50) -> dict[str, int]:
        """对所有 thread 执行清理，返回 {thread_id: 删除条数}。"""
        result: dict[str, int] = {}
        for row in self.list_threads():
            n = self.prune_thread(row["thread_id"], keep)
            if n:
                result[row["thread_id"]] = n
        return result


def get_store(
    db_path: Path | str | None = None, backend: str | None = None
) -> CheckpointStore:
    """按 (backend, db 路径) 复用同一个 store，避免重复开连接。"""
    settings = get_settings()
    resolved_backend = (backend or settings.ap_state_backend or "sqlite").strip().lower()
    resolved_path = str(Path(db_path).expanduser()) if db_path else str(settings.state_db_path)
    key = (resolved_backend, resolved_path)
    with _LOCK:
        store = _STORES.get(key)
        if store is None:
            store = CheckpointStore(Path(resolved_path), resolved_backend)
            _STORES[key] = store
        return store
