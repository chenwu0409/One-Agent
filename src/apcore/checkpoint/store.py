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
        return saver

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None
            self._saver = None

    # ---------------------------------------------------------------- 查询动作

    def checkpoints(self, thread_id: str, limit: int | None = None) -> list[Any]:
        """取一个 thread 的全部 checkpoint，按时间正序（最早在前）。"""
        cfg = {"configurable": {"thread_id": thread_id}}
        items = list(self.saver.list(cfg, limit=limit))
        items.sort(key=lambda t: (t.checkpoint.get("ts", ""), t.checkpoint.get("id", "")))
        return items

    def latest(self, thread_id: str) -> Any | None:
        items = self.checkpoints(thread_id)
        return items[-1] if items else None

    def has_thread(self, thread_id: str) -> bool:
        return self.latest(thread_id) is not None

    def list_threads(self) -> list[dict[str, Any]]:
        """列出所有 thread 及其 checkpoint 数量与最近活动时间。"""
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
