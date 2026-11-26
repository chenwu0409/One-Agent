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
    model: str | None = None  # 钉死模型键（网页上选的），不给就按载荷自动路由
    tools: bool = True  # 是否允许 Agent 调工具；纯聊天关掉


class RunResponse(BaseModel):
    thread_id: str
    status: str
    answer: str | None = None


class CredentialRequest(BaseModel):
    provider: str = Field(min_length=1)
    api_key: str | None = None
    base_url: str | None = None
    persist: bool = False  # 勾了才写进 .env，默认只存内存


class ModelTestRequest(BaseModel):
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    api_key: str | None = None
    base_url: str | None = None


def _invoke(thread_id: str, req: RunRequest) -> None:
    try:
        factory = None
        if req.dry:
            from .fake import fake_factory

            factory = fake_factory()
        graph = build_graph(
            thread_id=thread_id,
            profile=req.profile,
            model_factory=factory,
            force_model=req.model,
            tools_enabled=req.tools,
        )
        cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}
        from langchain_core.messages import HumanMessage

        state = graph.invoke(
            {"messages": [HumanMessage(content=req.task)], "task": req.task}, config=cfg
        )
        if state.get("__interrupt__"):
            # 挂在等人审批上：工具还没跑过，任务没结束。
            from .approvals import pending

            items = pending(thread_id)
            with _LOCK:
                _RUNS[thread_id].update(
                    {
                        "status": "waiting_approval",
                        "answer": None,
                        "approvals": [
                            {
                                "id": r.id,
                                "thread_id": r.thread_id,
                                "items": [
                                    {
                                        "call_id": i.call_id,
                                        "tool": i.tool,
                                        "summary": i.summary,
                                        "reason": i.reason,
                                    }
                                    for i in r.items
                                ],
                            }
                            for r in items
                        ],
                    }
                )
            return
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


# ---------------------------------------------------------------- 人工审批


class ApprovalRequest(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    call_ids: list[str] | None = None  # 只针对某几笔；不给则整条一个结论


@app.get("/api/approvals")
def list_approvals(thread_id: str | None = None) -> dict[str, Any]:
    """列出等待人工批准的清单。"""
    from .approvals import pending

    items = pending(thread_id)
    return {
        "items": [
            {
                "id": r.id,
                "thread_id": r.thread_id,
                "created_at": r.created_at,
                "items": [
                    {
                        "call_id": i.call_id,
                        "tool": i.tool,
                        "summary": i.summary,
                        "reason": i.reason,
                        "grant": i.grant,
                        "decision": i.decision,
                    }
                    for i in r.items
                ],
            }
            for r in items
        ]
    }


@app.post("/api/approvals/{approval_id}")
def decide_approval(approval_id: str, req: ApprovalRequest) -> dict[str, Any]:
    """给一条申请下结论（批准 / 拒绝）。"""
    from .approvals import decide, find

    if find(approval_id) is None:
        raise HTTPException(status_code=404, detail="申请不存在")
    updated = decide(approval_id, req.decision, only=req.call_ids)
    if updated is None:
        raise HTTPException(status_code=404, detail="申请不存在")
    return {"id": updated.id, "thread_id": updated.thread_id, "decision": req.decision}


@app.post("/runs/{thread_id}/resume")
def resume_run(thread_id: str) -> dict[str, Any]:
    """批完从断点继续跑。"""
    from .approvals import PendingApprovalError
    from .graph import resume_task

    try:
        state = resume_task(thread_id)
    except PendingApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    messages = state.get("messages", [])
    text = [
        m.content
        for m in messages
        if isinstance(m, AIMessage) and not getattr(m, "tool_calls", None)
    ]
    status = "waiting_approval" if state.get("__interrupt__") else "done"
    with _LOCK:
        _RUNS[thread_id] = {"status": status, "answer": text[-1] if text else None}
    return {"thread_id": thread_id, "status": status, "answer": text[-1] if text else None}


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

    def run_status(tid: str) -> str | None:
        """这个对话当前有没有正在跑的任务。

        挂在等人审批上也算"没结束"：工具还没跑过，任务还在等。
        """
        from .approvals import pending

        if pending(tid):
            return "waiting_approval"
        with _LOCK:
            rec = _RUNS.get(tid)
        return rec["status"] if rec else None

    return StreamingResponse(
        stream_thread(thread_id, run_status=run_status),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------- 模型与凭证

@app.get("/api/models")
def api_models() -> dict[str, Any]:
    """服务来源 / 模型目录，供网页渲染下拉框。"""
    from .catalog import catalog

    return catalog()


@app.post("/api/credentials")
def api_set_credential(req: CredentialRequest) -> dict[str, Any]:
    """登记接入信息（API Key / base_url）。

    默认只存内存：进程重启即失效，不落盘、不进日志、不进状态库。
    勾了 persist 才写进 .env（.env 已被版本管理忽略）。
    """
    from .credentials import persist_to_env, set_credential

    try:
        set_credential(req.provider, api_key=req.api_key, base_url=req.base_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    persisted = ""
    if req.persist:
        if not req.api_key:
            raise HTTPException(status_code=400, detail="勾了记住，但没有填 API Key")
        persisted = persist_to_env(
            req.provider, api_key=req.api_key, base_url=req.base_url
        )

    from .credentials import credential_state

    state = credential_state(req.provider)
    state["persisted_to"] = persisted
    return state


@app.delete("/api/credentials/{provider}")
def api_clear_credential(provider: str) -> dict[str, Any]:
    """忘掉网页上填的接入信息（只清内存态）。"""
    from .credentials import clear_credential, credential_state

    clear_credential(provider)
    return credential_state(provider)


@app.post("/api/models/custom")
def api_register_custom_model(req: ModelTestRequest) -> dict[str, Any]:
    """登记一个网页上临时添加的自定义模型。

    走 OpenAI 兼容协议：填服务地址 + 模型名 + 密钥即可，不必改配置文件。
    模型只活在本次进程内存里，进程重启就没了（配置文件里的正式模型不受影响）。
    """
    from .catalog import CUSTOM_PROVIDER
    from .credentials import effective_credential, set_credential
    from .models import register_runtime_model

    provider = req.provider or CUSTOM_PROVIDER
    cred = effective_credential(provider)
    base_url = (req.base_url or cred.base_url or "").strip()
    api_key = (req.api_key if req.api_key is not None else cred.api_key) or ""
    if not base_url:
        raise HTTPException(status_code=400, detail="缺少服务地址（base_url）")
    if not req.model:
        raise HTTPException(status_code=400, detail="缺少模型名")

    if req.api_key is not None or req.base_url is not None:
        set_credential(provider, api_key=req.api_key, base_url=req.base_url)

    spec = register_runtime_model(
        model=req.model,
        base_url=base_url,
        api_key=api_key,
        provider_key=provider,
    )
    return {
        "key": spec.key,
        "model": spec.model,
        "base_url": spec.base_url,
        "provider": provider,
        "runtime": True,
    }


@app.post("/api/models/test")
def api_test_model(req: ModelTestRequest) -> dict[str, Any]:
    """连通性测试：验证"地址 + 密钥 + 模型名"三件事是否真的通。

    不经过主图、不写记忆、不烧预算；不保存任何东西（保存走 /api/credentials）。
    """
    from .credentials import effective_credential
    from .models import test_connection
    from .settings import providers_config

    provider_cfg = providers_config().get(req.provider, {})
    cred = effective_credential(req.provider)
    base_url = (req.base_url or cred.base_url or provider_cfg.get("default_base_url") or "").strip()
    api_key = (req.api_key if req.api_key is not None else cred.api_key) or ""

    if not base_url:
        return {"ok": False, "latency_ms": 0, "reply": "", "error": "缺少服务地址（base_url）"}
    if provider_cfg.get("needs_key", True) and not api_key:
        return {"ok": False, "latency_ms": 0, "reply": "", "error": "缺少 API Key"}

    result = test_connection(
        model=req.model, base_url=base_url, api_key=api_key
    )
    result["base_url"] = base_url
    result["model"] = req.model
    return result
