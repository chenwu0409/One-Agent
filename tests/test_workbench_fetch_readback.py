"""读回落盘正文 / 抽正文 / 叫停口径。

实测出来的毛病（2026-12-12）：
- 查"广州马拉松路线图"时，`http_fetch` 取回 8 万字符的页面，只回一段预览，
  正文在 archive 目录里——但只读联网工具集**没有读回落盘文件的手段**。
  模型拿不到正文，就一轮轮换代理重试（r.jina.ai 超时、allorigins、bing rss…），
  一条消息烧掉二十来万 token，界面一直转、就是不出结果。
- 主人叫停那一轮，run 变成 `failed`，答复是 `answer="'__end__'"`——
  条件边映射表里没登记 END，LangGraph 查表抛 `KeyError('__end__')`。

这几条测试盯住修好的三处：
1. `read_fetched` 能把落盘正文按段读回来；
2. `read_fetched` 只许读 archive 目录里的落盘文件（越界就拒）；
3. `http_fetch` 对网页抽正文（不是把整页标签丢给模型）；
4. 条件边登记了 END（叫停不再变成"执行失败"）。
"""
from __future__ import annotations

import pytest

from apcore import tools


# ---------------------------------------------------------------- 读回落盘


@pytest.fixture()
def _home(tmp_path, monkeypatch):
    """测试不碰真实的 .agent 目录。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_read_fetched_reads_the_spilled_body_back(_home):
    """落盘的正文能按段读回来——这是模型拿到长网页正文的唯一途径。"""
    from apcore.settings import ensure_home

    folder = ensure_home() / "archive"
    folder.mkdir(parents=True, exist_ok=True)
    body = "起点天河体育中心，终点海心沙星光大道。" * 500
    (folder / "http-test01.txt").write_text(body, encoding="utf-8")

    out = str(tools.read_fetched.invoke({"path": "http-test01.txt", "max_chars": 4000}))
    assert "起点天河体育中心" in out
    assert "还有" in out, "没说清还有多少字符没读，模型就不知道要不要接着读"
    assert "start_char=" in out


def test_read_fetched_can_continue_from_an_offset(_home):
    """续读：接着上一次的 start_char 往后取。"""
    from apcore.settings import ensure_home

    folder = ensure_home() / "archive"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "http-test02.txt").write_text("A" * 1000 + "TAIL", encoding="utf-8")

    out = str(tools.read_fetched.invoke(
        {"path": "http-test02.txt", "start_char": 1000, "max_chars": 4000}
    ))
    assert "TAIL" in out


def test_read_fetched_refuses_paths_outside_the_archive(_home):
    """只许读自己落盘的文件：项目文件、配置、凭证都不归它。"""
    out = str(tools.read_fetched.invoke({"path": "README.md"}))
    assert "只许读取回时落盘的文件" in out


def test_read_fetched_refuses_absolute_paths_outside_the_archive(_home, tmp_path):
    """绝对路径也拦得住（不能拿它当通用读文件工具用）。"""
    secret = tmp_path / "secret.txt"
    secret.write_text("凭证内容", encoding="utf-8")
    out = str(tools.read_fetched.invoke({"path": str(secret)}))
    assert "只许读取回时落盘的文件" in out
    assert "凭证内容" not in out


def test_read_fetched_is_in_the_readonly_network_tool_set():
    """只读联网这一套里必须有它，否则模型照样拿不到正文。"""
    names = {getattr(t, "name", "") for t in tools.tool_set(tools.TOOL_SET_READONLY_NETWORK)}
    assert "read_fetched" in names


def test_read_fetched_is_allowed_by_policy():
    """只读取回，不改任何状态，不用等人批。"""
    from apcore import sandbox

    d = sandbox.classify("read_fetched", {"path": "http-abc.txt"})
    assert d.action == sandbox.ALLOW, d.reason


# ---------------------------------------------------------------- 抽正文


def test_http_fetch_extracts_the_page_body():
    """网页要抽正文：模型要的是那几千字，不是一整页标签。"""
    html = (
        "<html><head><script>var x=1;</script><style>p{color:red}</style></head>"
        "<body><h1>2026广州马拉松</h1>"
        "<p>赛事起点设在<em>天河体育中心</em>，终点设在海心沙星光大道。</p>"
        "<script>tracker()</script></body></html>"
    )
    text = tools._html_to_text(html)
    assert "2026广州马拉松" in text
    assert "终点设在海心沙星光大道" in text
    assert "var x=1" not in text, "脚本内容不该混进正文"
    assert "color:red" not in text, "样式内容不该混进正文"
    assert "<" not in text, "正文里不该还留着标签"


def test_http_fetch_tells_the_model_to_read_the_body_back(monkeypatch, tmp_path):
    """过长落盘时要说清：正文已经取回来了，用 read_fetched 读回来，别换网址重试。"""
    monkeypatch.setattr("apcore.tools._spill", lambda name, text: str(tmp_path / name))
    calls: list = []

    class _Resp:
        status = 200
        headers = {"Content-Type": "text/html"}

        def read(self, _n):  # noqa: ANN001
            return ("<html><body>" + "正文内容" * 3000 + "</body></html>").encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *exc):  # noqa: ANN002
            return False

    def fake_urlopen(req, timeout=None):  # noqa: ANN001,ANN002
        calls.append(req)
        return _Resp()

    import urllib.request as urllib_request

    monkeypatch.setattr(urllib_request, "urlopen", fake_urlopen)
    out = str(tools.http_fetch.invoke(
        {"url": "https://example.com/marathon", "max_chars": 500}
    ))
    assert "落盘" in out
    assert "read_fetched" in out, "没告诉模型怎么把正文读回来"
    assert "不要因为" in out or "不要换" in out, "没劝住模型反复换网址重试"


# ---------------------------------------------------------------- 叫停口径


def test_conditional_edges_register_end():
    """条件边必须登记 END：主人叫停时 after_tools 返回 END，
    映射表里没有这一项，LangGraph 查表就抛 KeyError('__end__')，
    于是"叫停"被记成"执行失败"，答复还变成一句 '__end__'。
    """
    from apcore import graph

    captured: dict = {}
    original = graph.StateGraph.add_conditional_edges

    def spy(self, source, path, path_map=None, **kwargs):  # noqa: ANN001,ANN003
        captured.setdefault(source, path_map)
        return original(self, source, path, path_map=path_map, **kwargs)

    graph.StateGraph.add_conditional_edges = spy
    try:
        graph.build_graph(thread_id="conv-stop", conversation=True)
    finally:
        graph.StateGraph.add_conditional_edges = original

    for source in ("tools", "continue", "segment"):
        mapping = captured.get(source) or {}
        assert graph.END in mapping, (
            "条件边 %s 没登记 END，叫停会变成执行失败" % source
        )


def test_stopping_a_run_does_not_report_a_key_error(tmp_path, monkeypatch):
    """真叫停一次：这一轮结束成"已停止"，不是"执行失败"。"""
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, ChatResult

    from apcore.checkpoint.store import CheckpointStore
    from apcore.graph import run_task

    class _ToolModel(BaseChatModel):
        """一直要调工具的模型（给叫停留出时机）。"""

        apcore_offline: bool = True

        @property
        def _llm_type(self) -> str:
            return "tool-model"

        def bind_tools(self, tools, **kwargs):  # noqa: ANN001,ANN201
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001
            return ChatResult(generations=[ChatGeneration(message=AIMessage(
                content="查一下",
                tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "c1"}],
            ))])

    monkeypatch.setattr(
        "apcore.cancel.stop_requested",
        lambda thread_id: True,
    )
    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        state = run_task(
            "查一下",
            thread_id="conv-stop2",
            force_model="m27",
            model_factory=lambda key, with_tools: _ToolModel(),
            checkpointer=scratch.saver,
            snapshot=False,
            conversation=True,
        )
    finally:
        scratch.close()
    assert "__end__" not in str(state.get("error") or ""), state.get("error")
