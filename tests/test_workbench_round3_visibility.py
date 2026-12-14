"""第三轮实测反馈的落地回归（契约 v30 第三十节）。

四件事各有各的判据：

1. **读回自己写出的产物不再判越界**（第 30.1 条）：一次推进里写出去的文件，
   紧接着读回来核对，算在范围内——否则推进会停在"等你处理"，而这一类卡住
   本来不需要人做任何决定。
2. **卡点能自助恢复**（第 30.1 条）：`plan_file_scope_changed` 进了可自助恢复的清单，
   点「恢复这次推进」不会被后台拒。
3. **中文不再乱码**（第 30.3 条）：子进程输出先按 UTF-8 解，解不出来再按本机编码兜底；
   图像库读不了中文路径这件事，用 `stage_file` 复制一份纯英文名的副本绕开。
4. **用时与模型**（第 30.6 条）：这两个数只在**产生那条回复的那一刻**盖在消息自己身上，
   量不到就不显示，也不拿别的数凑。
"""
from __future__ import annotations

from types import SimpleNamespace

from langchain_core.messages import AIMessage

from apcore import tools, webui
from apcore.graph import _stamp_reply
from apcore.tasks import continuation, continuation_resume


# ---------------------------------------------------------------- 1. 读范围并入写范围


class _Policy:
    def __init__(self, read_paths=(), write_paths=(), dry: bool = False):
        self.read_paths = tuple(read_paths)
        self.write_paths = tuple(write_paths)
        self.dry = dry


def _item(*, read_paths=(), write_paths=()):
    return SimpleNamespace(policy=_Policy(read_paths=read_paths, write_paths=write_paths))


def test_read_back_of_own_write_is_in_scope():
    """读回这次推进自己写出来的文件：在范围内。"""
    item = _item(read_paths=("index.html",), write_paths=("index.html", "交付-报告.md"))
    assert continuation._within_scope(item, "read_file", "index.html")
    assert continuation._within_scope(item, "read_file", "交付-报告.md")


def test_read_outside_scope_is_still_outside_scope():
    """别人的文件照旧要另行授权——读范围只是**并入**了写范围，没有整体放开。"""
    item = _item(read_paths=("index.html",), write_paths=("交付-报告.md",))
    assert not continuation._within_scope(item, "read_file", "别人的文件.md")
    assert not continuation._within_scope(item, "write_file", "index.html")


# ---------------------------------------------------------------- 2. 卡点可自助恢复


def test_plan_file_scope_changed_can_be_resumed_by_itself():
    """点「恢复这次推进」要被后台认：原因码得在可自助恢复的清单里。"""
    assert "plan_file_scope_changed" in continuation_resume.RESOLVABLE


# ---------------------------------------------------------------- 3. 中文编码与暂存副本


def test_chinese_output_is_decoded_not_mojibake():
    """Windows 命令解释器按本机编码页输出：中文不能变成乱码。"""
    text = "广州今天多云，18 度"
    assert tools._decode_output(text.encode("utf-8")) == text
    assert tools._decode_output(text.encode("gbk")) == text
    assert tools._decode_output(None) == ""


def test_stage_file_copies_to_an_ascii_name(tmp_path, monkeypatch):
    """中文名文件复制成纯英文名的副本：图像库在 Windows 上只认这种路径。"""
    root = tmp_path / "项目"
    root.mkdir()
    source = root / "验收截图.png"
    source.write_bytes(b"\x89PNG\r\n\x1a\n")
    monkeypatch.setattr(tools, "_root", lambda: root)

    out = str(tools.stage_file.invoke({"path": "验收截图.png"}))
    staged = root / ".scratch" / "staged"
    copies = list(staged.glob("*.png")) if staged.exists() else []
    assert copies, out
    assert copies[0].name.isascii(), copies[0].name
    assert copies[0].read_bytes() == source.read_bytes()
    # 原文件不动。
    assert source.read_bytes() == b"\x89PNG\r\n\x1a\n"


def test_stage_file_says_no_copy_for_ascii_names(tmp_path, monkeypatch):
    """本来就是纯英文名的，不必复制——如实说清。"""
    root = tmp_path / "项目"
    root.mkdir()
    (root / "report.md").write_text("内容", encoding="utf-8")
    monkeypatch.setattr(tools, "_root", lambda: root)
    out = str(tools.stage_file.invoke({"path": "report.md"}))
    assert "report.md" in out
    assert not (root / ".scratch").exists()


# ---------------------------------------------------------------- 4. 用时与模型


def test_reply_carries_elapsed_and_model():
    """用时与模型盖在消息自己身上：随检查点落盘，重启后还在。"""
    message = AIMessage(content="答复")
    _stamp_reply(message, elapsed_seconds=2.5, model_key="m27")
    meta = message.response_metadata
    assert meta["apcore_elapsed_seconds"] == 2.5
    assert meta["apcore_model"]

    view = webui._message_view(message)
    assert view["elapsed_seconds"] == 2.5
    assert view["model"] == meta["apcore_model"]


def test_no_elapsed_means_no_number():
    """量不到就不显示，也不拿别的数凑。"""
    message = AIMessage(content="答复")
    view = webui._message_view(message)
    assert view["elapsed_seconds"] == 0.0
    assert view["model"] == ""
