"""搜索结果页的 XML 解析：带实体声明的内容一律不解析。

为什么盯这一条：搜索结果页是**外部返回的内容**，它理论上可以带
`<!DOCTYPE … <!ENTITY …>` 这种声明。实体展开能把内存吃光（"实体膨胀"），
所以解析之前先看有没有这类声明，有就如实说"不解析"，不当数据用。
"""
from __future__ import annotations

import urllib.request

from apcore import tools


class _FakeResponse:
    """一个假的 HTTP 响应：够 tools.web_search 用就行。"""

    def __init__(self, payload: bytes) -> None:
        self._payload = payload
        self.status = 200
        self.headers = {"Content-Type": "application/rss+xml"}

    def read(self, size: int = -1) -> bytes:
        if size and size > 0:
            return self._payload[:size]
        return self._payload

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *_exc: object) -> bool:
        return False


def test_search_refuses_xml_with_entity_declarations(monkeypatch):
    payload = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<!DOCTYPE rss [<!ENTITY boom "AAAAAAAAAA">]>'
        "<rss><channel><item><title>&boom;</title>"
        "<link>https://example.com/a</link>"
        "<description>这条不该被解析出来</description>"
        "</item></channel></rss>"
    ).encode("utf-8")

    def fake_urlopen(request, timeout=None):  # noqa: ANN001, ANN202 测试替身
        return _FakeResponse(payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    out = tools.web_search.func(query="测试", max_results=3)
    assert "实体声明" in out, out
    assert "这条不该被解析出来" not in out, out


def test_search_still_reads_ordinary_results(monkeypatch):
    payload = (
        '<?xml version="1.0" encoding="utf-8"?>'
        "<rss><channel><item><title>标题甲</title>"
        "<link>https://example.com/a</link>"
        "<description>摘要甲</description>"
        "</item></channel></rss>"
    ).encode("utf-8")

    def fake_urlopen(request, timeout=None):  # noqa: ANN001, ANN202 测试替身
        return _FakeResponse(payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    out = tools.web_search.func(query="测试", max_results=3)
    assert "标题甲" in out, out
    assert "https://example.com/a" in out, out
