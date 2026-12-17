"""后台线程出错的回归：这一轮必须落到终态，而不是永远停在「进行中」。

背景（2026-12-17 晚）：合并「一个项目一个工作目录」那一轮把
`_resolve_workspace` 从「一个返回值」改成「三个返回值」，调用处却还按位置取
`workspace[0]`——后台线程当场抛 `IndexError` 死掉，界面一直转圈，
SDK 等到超时。根因不是那个下标本身，而是**后台线程里的错没人接**：
线程死了，这一轮的状态就永远停在「进行中」。

守住一条：**后台线程里出的任何错，都是这一轮的结果**，原样记下来、落到终态。
"""
from __future__ import annotations

import time

import pytest

from apcore import contract
from apcore.sdk import LocalClient


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """把租户数据目录指到临时目录，别碰真实的 .agent/。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    return tmp_path / "home"


def test_background_thread_failure_lands_in_terminal_state(home, monkeypatch):
    """线程里炸了 → 这一轮是「执行失败」，不是一个永远转圈的圈。"""
    from apcore import service

    def _boom(*_args, **_kwargs):
        raise RuntimeError("后台线程炸了")

    monkeypatch.setattr(service, "_invoke", _boom)

    client = LocalClient()
    started = client.run("读一下项目说明", dry=True)

    deadline = time.time() + 20.0
    state = started
    while time.time() < deadline:
        state = client.get_run(started.run_id)
        if contract.is_terminal(state.status):
            break
        time.sleep(0.2)

    assert contract.is_terminal(state.status), (
        f"这一轮没有落到终态（还在 {state.status}）：后台线程出错的回归"
    )
    assert state.status == contract.STATUS_FAILED
    assert "后台线程炸了" in f"{state.detail or ''} {state.answer or ''}"
