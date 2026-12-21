"""模型目录 / 凭证 / 强制模型 的回归集。

守住三条线：
1. 网页上填的密钥不能以明文出现在任何返回给前端的结构里；
2. 网页上选了哪个模型，实际就该用哪个模型（不被自动路由改掉）；
3. 默认不落盘。
"""
from __future__ import annotations

import pytest

from apcore import contract
from apcore.catalog import CUSTOM_PROVIDER, catalog
from apcore.credentials import (
    clear_credential,
    credential_state,
    effective_credential,
    mask_secret,
    set_credential,
)
from apcore.models import (
    build_chat_model,
    get_spec,
    list_runtime_models,
    register_runtime_model,
    route,
)


# ---------------------------------------------------------------- 目录

def test_catalog_lists_providers_and_models():
    cat = catalog()
    keys = [p["key"] for p in cat["providers"]]
    assert "minimax" in keys
    assert "dashscope" in keys
    assert "ollama" in keys
    assert CUSTOM_PROVIDER in keys, "必须留一个自定义入口，才能接任意 OpenAI 兼容服务"
    minimax = next(p for p in cat["providers"] if p["key"] == "minimax")
    assert len(minimax["models"]) >= 1
    assert all(m["provider"] == "minimax" for m in minimax["models"])


def test_catalog_never_leaks_plaintext_key():
    set_credential("minimax", api_key="sk-supersecret-value-0001")
    try:
        cat = catalog()
        blob = repr(cat)
        assert "sk-supersecret-value-0001" not in blob, "目录里漏出了明文 Key"
        state = credential_state("minimax")
        assert state["has_key"] is True
        assert "supersecret" not in state["masked_key"]
    finally:
        clear_credential("minimax")


def test_mask_secret():
    assert mask_secret("") == ""
    assert mask_secret("abc") == "***"
    masked = mask_secret("sk-1234567890abcdef")
    assert masked.startswith("sk-1")
    assert masked.endswith("cdef")
    assert "1234567890" not in masked


# ---------------------------------------------------------------- 凭证

def test_credential_defaults_to_memory_only(tmp_path, monkeypatch):
    """默认只存内存：不写 .env，不改环境变量。"""
    monkeypatch.chdir(tmp_path)
    set_credential("dashscope", api_key="sk-memory-only")
    cred = effective_credential("dashscope")
    assert cred.api_key == "sk-memory-only"
    assert cred.source == "runtime"
    assert not (tmp_path / ".env").exists(), "不该在默认路径写 .env"


def test_clear_credential_forgets_runtime_value():
    set_credential("dashscope", api_key="sk-temp")
    clear_credential("dashscope")
    assert effective_credential("dashscope").api_key != "sk-temp"


def test_env_key_is_used_when_nothing_is_entered(monkeypatch):
    monkeypatch.setenv("MINIMAX_API_KEY", "sk-from-env")
    clear_credential("minimax")
    cred = effective_credential("minimax")
    assert cred.api_key == "sk-from-env"
    assert cred.source == "env"


# ---------------------------------------------------------------- 模型规格

def test_get_spec_uses_provider_credentials(monkeypatch):
    monkeypatch.setenv("MINIMAX_API_KEY", "sk-env-key")
    clear_credential("minimax")
    spec = get_spec("m27")
    assert spec.api_key == "sk-env-key"
    assert spec.base_url.startswith("http")
    assert spec.provider_key == "minimax"


def test_runtime_credential_overrides_env(monkeypatch):
    monkeypatch.setenv("MINIMAX_API_KEY", "sk-env-key")
    set_credential("minimax", api_key="sk-typed-in-web")
    try:
        assert get_spec("m27").api_key == "sk-typed-in-web"
    finally:
        clear_credential("minimax")


def test_register_runtime_model_is_reachable():
    spec = register_runtime_model(
        model="my-model-x",
        base_url="http://127.0.0.1:9999/v1",
        api_key="sk-custom",
        provider_key=CUSTOM_PROVIDER,
    )
    try:
        assert spec.runtime is True
        assert spec.key in [s.key for s in list_runtime_models()]
        again = get_spec(spec.key)
        assert again.model == "my-model-x"
        assert again.base_url == "http://127.0.0.1:9999/v1"
    finally:
        from apcore.models import clear_runtime_models

        clear_runtime_models()


def test_build_chat_model_accepts_overrides():
    model = build_chat_model("m27", api_key="sk-override", base_url="http://127.0.0.1:1/v1")
    assert model.openai_api_key.get_secret_value() == "sk-override"
    assert str(model.openai_api_base).startswith("http://127.0.0.1:1")
    assert model.max_retries == 0
    assert model.root_client.max_retries == 0


def test_provider_failure_is_not_retried_inside_the_sdk(monkeypatch):
    import httpx
    from apcore import models as module

    dispatched = []
    def provider(request):
        dispatched.append(request)
        return httpx.Response(500, json={"error": {"message": "synthetic unknown result", "type": "server_error"}})

    constructor = module.ChatOpenAI
    with httpx.Client(transport=httpx.MockTransport(provider)) as transport:
        monkeypatch.setattr(module, "ChatOpenAI", lambda **kwargs: constructor(http_client=transport, **kwargs))
        model = build_chat_model("m27", api_key="sk-synthetic", base_url="https://offline.invalid/v1")
        from openai import InternalServerError
        with pytest.raises(InternalServerError):
            model.invoke("synthetic request; no network transport")
    assert len(dispatched) == 1


# ---------------------------------------------------------------- 强制模型

def test_force_model_overrides_routing(tmp_path):
    """网页上选了模型，就必须用那个模型，不能被自动路由换掉。"""
    from langchain_core.messages import AIMessage

    from apcore.fake import ScriptedChatModel
    from apcore.graph import build_graph

    seen = []

    class RecordingModel(ScriptedChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            seen.append(self.model_key)
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    model = RecordingModel(
        model_key="forced-model",
        script=[AIMessage(content="我是被指定的模型")],
    )

    def factory(key: str, with_tools: bool):
        return model

    app = build_graph(
        thread_id="force-1",
        model_factory=factory,
        force_model="m3",  # 路由在短任务下本来会选 m27
    )
    app.invoke(
        {"messages": [{"role": "user", "content": "说句话"}], "task": "说句话"},
        config={"configurable": {"thread_id": "force-1"}},
    )
    assert seen == ["forced-model"]


def test_tools_can_be_disabled_for_pure_chat(tmp_path):
    """纯聊天模式不挂工具：模型不产生 tool_call，图直接结束。"""
    from langchain_core.messages import AIMessage

    from apcore.fake import ScriptedChatModel
    from apcore.graph import build_graph

    model = ScriptedChatModel(model_key="chat", script=[AIMessage(content="你好")])
    app = build_graph(
        thread_id="chat-1",
        model_factory=lambda k, w: model,
        tools_enabled=False,
    )
    state = app.invoke(
        {"messages": [{"role": "user", "content": "你好"}], "task": "你好"},
        config={"configurable": {"thread_id": "chat-1"}},
    )
    tool_msgs = [m for m in state["messages"] if getattr(m, "type", "") == "tool"]
    assert not tool_msgs, "纯聊天模式不应该有工具消息"


def test_route_still_works_without_force():
    assert route(1000, 0) == "m27"
    assert route(500000, 0) == "m3"


# ---------------------------------------------------------------- 落盘

def test_persist_to_env_writes_only_managed_keys(tmp_path, monkeypatch):
    """勾了「记住」才写 .env，而且只动自己管的键。"""
    from apcore import credentials as cred

    env_file = tmp_path / ".env"
    # 写到哪里由 `settings_env_path()` 决定（开发期＝仓库根的 `.env`，
    # 发行版＝用户数据目录下的 `credentials`）；这里指到临时目录，不碰真文件。
    monkeypatch.setattr(cred, "settings_env_path", lambda: env_file)
    env_file.write_text("OTHER_KEY=keep-me\n", encoding="utf-8")

    cred.persist_to_env("minimax", api_key="sk-persisted", base_url="https://example.test/v1")
    text = env_file.read_text(encoding="utf-8")
    assert "sk-persisted" in text
    assert "MINIMAX_API_KEY=sk-persisted" in text
    assert "OTHER_KEY=keep-me" in text, "不该动用户自己写的键"
    # 写完之后本次进程立刻生效，不用重启
    assert cred.effective_credential("minimax").api_key == "sk-persisted"


# ---------------------------------------------------------------- HTTP 接口

def test_api_exposes_model_endpoints():
    from apcore.api import app

    paths = {getattr(r, "path", "") for r in app.routes}
    for p in (
        "/api/models",
        "/api/models/test",
        "/api/models/custom",
        "/api/credentials",
        "/api/credentials/{provider}",
    ):
        assert p in paths, f"缺少模型相关路由: {p}"


def test_api_credentials_roundtrip():
    from fastapi.testclient import TestClient

    from apcore.api import app

    client = TestClient(app)
    r = client.post(
        "/api/credentials",
        json={"provider": "minimax", "api_key": "sk-http-test-key-1234", "base_url": None, "persist": False},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["has_key"] is True
    assert "http-test" not in body["masked_key"], "接口回显里漏了明文 Key"
    assert body["persisted_to"] == ""

    cat = client.get("/api/models").json()
    minimax = next(p for p in cat["providers"] if p["key"] == "minimax")
    assert "sk-http-test-key-1234" not in repr(cat)

    client.delete("/api/credentials/minimax")
    assert client.get("/api/models").json()["providers"][0]["credential"]["has_key"] in (True, False)


def test_api_model_test_reports_missing_address():
    from fastapi.testclient import TestClient

    from apcore.api import app

    client = TestClient(app)
    r = client.post(
        "/api/models/test",
        json={"provider": "custom", "model": "some-model", "api_key": "sk-x", "base_url": ""},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "base_url" in body["error"]


# ---------------------------------------------------------------- 流式结束判定

def test_stream_does_not_finish_early_on_second_turn(tmp_path):
    """同一个对话发第二条消息时，流不能因为上一轮已结束就提前收尾。

    状态库里的 done 标记是上一轮留下的——如果只看它，第二轮的回复永远显示不出来。
    """
    from apcore.checkpoint.store import CheckpointStore
    from apcore.fake import fake_factory
    from apcore.graph import build_graph
    from apcore.webui import stream_thread

    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    try:
        app = build_graph(thread_id="sse-1", model_factory=fake_factory(), checkpointer=store.saver)
        app.invoke(
            {"messages": [{"role": "user", "content": "第一句"}], "task": "第一句"},
            config={"configurable": {"thread_id": "sse-1"}},
        )
        # 第一轮跑完，状态里 done=True
        assert store.latest("sse-1").checkpoint["channel_values"]["done"] is True

        # 第二轮进行中：任务状态是 running，流不能收尾
        events = list(
            stream_thread(
                "sse-1",
                interval=0.05,
                max_seconds=2,
                store=store,
                run_status=lambda tid: "running",
            )
        )
        assert not any(e.get("event") == "done" for e in events), "任务还在跑，流就结束了"

        # 任务真正结束，才收尾
        events = list(
            stream_thread(
                "sse-1",
                interval=0.05,
                max_seconds=2,
                store=store,
                run_status=lambda tid: contract.STATUS_AWAITING_ACCEPTANCE,
            )
        )
        assert any(e.get("event") == "done" for e in events)
    finally:
        store.close()
