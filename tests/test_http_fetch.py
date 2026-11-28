"""联网取数（http_fetch）回归集。

守三件事：
1. 网关不再把网址里的查询参数（`?format=`）当成高危命令误拒；
2. 真正的高危命令仍然照拒；
3. http_fetch 本身只读取回内容，接口报错时错误说明要带回给模型。

不连外网：起一个本机 http.server 当被测接口。
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from apcore import sandbox, tools


# ---------------------------------------------------------------- 本机假接口


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802  BaseHTTPRequestHandler 的约定
        if self.path.startswith("/ok"):
            body = json.dumps({"city": "广州", "temp": 21.3}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path.startswith("/bad"):
            body = b'{"error":true,"reason":"Invalid timezone"}'
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path.startswith("/big"):
            body = ("x" * 5000).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def log_message(self, *args):  # noqa: D102  别刷测试输出
        return


@pytest.fixture(scope="module")
def local_server():
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally:
        srv.shutdown()
        srv.server_close()


# ---------------------------------------------------------------- 拦截口径


def test_url_with_format_param_is_not_denied():
    """网址里的 `?format=%l` 是查询参数，不是"格式化磁盘"命令。"""
    d = sandbox.classify(
        "run_shell",
        {"command": 'curl -s "https://wttr.in/Guangzhou?format=%l"'},
    )
    assert d.action != sandbox.DENY, d.reason


def test_real_format_command_is_still_denied():
    """真要格式化磁盘的，仍然直拒。"""
    d = sandbox.classify("run_shell", {"command": "format c:"})
    assert d.action == sandbox.DENY


def test_rm_rf_is_still_denied():
    d = sandbox.classify("run_shell", {"command": "rm -rf build"})
    assert d.action == sandbox.DENY


def test_tool_layer_does_not_block_url_with_format_param():
    """工具层兜底也只认整词：网址里带 format 参数不该被拦。"""
    out = tools.run_shell.invoke(
        {"command": 'curl -s -m 5 "https://wttr.in/Guangzhou?format=%l"'}
    )
    assert "命令被拦截" not in str(out), out


def test_tool_layer_still_blocks_format_command():
    out = tools.run_shell.invoke({"command": "format c:"})
    assert "命令被拦截" in str(out)


def test_run_shell_hints_windows_syntax():
    """用 bash 写法失败时，要告诉模型这台机器是 Windows 的 cmd。"""
    out = str(
        tools.run_shell.invoke(
            {"command": 'this_command_does_not_exist ; echo "EXIT=$?"'}
        )
    )
    assert "分隔符" in out or "Windows" in out, out
    assert "http_fetch" in out, out


# ---------------------------------------------------------------- http_fetch


def test_http_fetch_is_allowed_by_policy():
    """只读取回内容，不用等人批。"""
    d = sandbox.classify("http_fetch", {"url": "https://example.com/a"})
    assert d.action == sandbox.ALLOW


def test_http_fetch_gets_content(local_server):
    out = str(tools.http_fetch.invoke({"url": f"{local_server}/ok"}))
    assert "HTTP 200" in out
    assert "广州" in out


def test_http_fetch_keeps_error_body(local_server):
    """接口自己报的错也要带回来——那句话才是有用的信息。"""
    out = str(tools.http_fetch.invoke({"url": f"{local_server}/bad"}))
    assert "HTTP 400" in out
    assert "Invalid timezone" in out


def test_http_fetch_rejects_non_http_scheme():
    out = str(tools.http_fetch.invoke({"url": "file:///C:/Windows/win.ini"}))
    assert "只支持" in out


def test_http_fetch_rejects_empty_url():
    out = str(tools.http_fetch.invoke({"url": "  "}))
    assert "不能空" in out


def test_http_fetch_spills_long_content(local_server, tmp_path, monkeypatch):
    """内容太长要落盘，并明说不能从预览推断完整。"""
    monkeypatch.setattr("apcore.tools._spill", lambda name, text: str(tmp_path / name))
    out = str(tools.http_fetch.invoke({"url": f"{local_server}/big", "max_chars": 500}))
    assert "落盘" in out
    assert "不能从预览推断" in out


def test_http_fetch_is_bound_to_model():
    names = {getattr(t, "name", "") for t in tools.all_tools()}
    assert "http_fetch" in names
