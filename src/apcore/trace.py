"""观测层：把每一步写成 JSONL，便于复盘、审计和回归测试。

这是公司级与个人玩具的分界线之一：出问题必须能查，不能靠重跑。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .settings import ensure_home, get_settings


class TraceWriter:
    def __init__(self, thread_id: str) -> None:
        self.thread_id = thread_id
        self.enabled = get_settings().trace_enabled
        self.path: Path | None = None
        if self.enabled:
            folder = ensure_home() / "trace"
            folder.mkdir(parents=True, exist_ok=True)
            self.path = folder / f"{thread_id}.jsonl"

    def write(self, event: str, **fields: Any) -> None:
        if not self.path:
            return
        record = {
            "ts": f"{datetime.now():%Y-%m-%dT%H:%M:%S}",
            "thread_id": self.thread_id,
            "event": event,
            **fields,
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
