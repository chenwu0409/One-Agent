"""HTTP 入口：给前端、调度器、CI 调用。

生产环境要补的三件事：鉴权、租户隔离、任务队列。这里只给最小可用面。
"""
from __future__ import annotations

import threading
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from langchain_core.messages import AIMessage
from pydantic import BaseModel, Field

from .graph import build_graph
from .models import METER, budget_summary
from .settings import ensure_home

app = FastAPI(title="Agent Platform", version="0.1.0")

_RUNS: dict[str, dict[str, Any]] = {}
_LOCK = threading.Lock()


class RunRequest(BaseModel):
    task: str = Field(min_length=1)
    thread_id: str | None = None
    profile: str | None = None
    dry: bool = False  # 用离线假模型跑，不联网不花钱，用于演示与自检


class RunResponse(BaseModel):
    thread_id: str
    status: str
    answer: str | None = None


def _invoke(thread_id: str, req: RunRequest) -> None:
    try:
        factory = None
        if req.dry:
            from .fake import fake_factory

            factory = fake_factory()
        graph = build_graph(thread_id=thread_id, profile=req.profile, model_factory=factory)
        cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}
        from langchain_core.messages import HumanMessage

        state = graph.invoke(
            {"messages": [HumanMessage(content=req.task)], "task": req.task}, config=cfg
        )
        messages = state.get("messages", [])
        text = [
            m.content
            for m in messages
            if isinstance(m, AIMessage) and not getattr(m, "tool_calls", None)
        ]
        with _LOCK:
            _RUNS[thread_id].update({"status": "done", "answer": text[-1] if text else None})
    except Exception as exc:  # noqa: BLE001
        with _LOCK:
            _RUNS[thread_id].update({"status": "failed", "answer": str(exc)})


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "budget": budget_summary(),
        "home": str(ensure_home()),
        "usage": METER.snapshot(),
    }


@app.post("/runs", response_model=RunResponse)
def create_run(req: RunRequest) -> RunResponse:
    thread_id = req.thread_id or f"api-{uuid.uuid4().hex[:10]}"
    with _LOCK:
        if thread_id in _RUNS and _RUNS[thread_id]["status"] == "running":
            raise HTTPException(status_code=409, detail="该 thread 已在运行")
        _RUNS[thread_id] = {"status": "running", "answer": None}
    threading.Thread(target=_invoke, args=(thread_id, req), daemon=True).start()
    return RunResponse(thread_id=thread_id, status="running")


@app.get("/runs/{thread_id}", response_model=RunResponse)
def get_run(thread_id: str) -> RunResponse:
    with _LOCK:
        rec = _RUNS.get(thread_id)
    if not rec:
        raise HTTPException(status_code=404, detail="thread 不存在")
    return RunResponse(thread_id=thread_id, status=rec["status"], answer=rec["answer"])


@app.get("/usage")
def usage() -> dict[str, Any]:
    return METER.snapshot()


@app.get("/threads")
def list_threads() -> dict[str, Any]:
    """列出所有持久化 thread（状态落在 SQLite，重启不丢）。"""
    from .checkpoint.store import get_store

    store = get_store()
    return {"backend": store.backend, "db": str(store.db_path), "threads": store.list_threads()}


@app.get("/threads/{thread_id}/replay")
def replay_thread(thread_id: str, limit: int = 0) -> dict[str, Any]:
    """回放某个 thread 的 checkpoint 时间线。"""
    from .checkpoint.replay import replay_timeline

    return replay_timeline(thread_id, limit=limit or None)


# ---------------------------------------------------------------- 控制台页面

@app.get("/", response_class=HTMLResponse)
def console() -> HTMLResponse:
    """Agent 控制台：能看见对话、线程列表与回放时间线。"""
    from .webui import console_page

    return HTMLResponse(console_page())


@app.get("/api/console/threads")
def console_threads() -> dict[str, Any]:
    from .checkpoint.store import get_store

    store = get_store()
    return {"backend": store.backend, "db": str(store.db_path), "threads": store.list_threads()}


@app.get("/api/console/state/{thread_id}")
def console_state(thread_id: str) -> dict[str, Any]:
    from .webui import thread_view

    return thread_view(thread_id)


@app.get("/api/console/stream/{thread_id}")
def console_stream(thread_id: str) -> StreamingResponse:
    """SSE：持续推送状态变化与 trace 事件。"""
    from .webui import stream_thread

    return StreamingResponse(
        stream_thread(thread_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
