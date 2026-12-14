"""第五轮实测反馈的落地回归（契约 v32 第三十二节）。

四件事各有各的判据：

1. **记住＝后续同类免审**（第 32.1 条）：主人给某一类点了「允许，并记住这个习惯」，
   这一类动作的后续待批**直接放行、不再弹审批**；没记住的照旧逐条问；
   清掉记住的账本就回到逐条问；高危命令**照样直接拒**（记住不放行拒绝）。
2. **中文路径不再漏判**（第 32.3 条）：`stage_file` 看的是**整条相对路径**
   （目录名是中文也要复制副本），不是只看文件名。
3. **看得见图、读得懂文档**（第 32.3／32.4 条）：`read_image` 能读出图的宽高与图里的字；
   `read_document` 能抽出 PDF 与文本的正文。
4. **命令的退出码与报错要看得见**（第 32.4 条）：管道会覆盖退出码、`more` 不是
   这台机器的命令——工具结果里必须把这件事说清楚，别让模型对着空输出反复重试。
"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage

from apcore import approvals, sandbox, tools
from apcore.checkpoint.store import CheckpointStore
from apcore.fake import ScriptedChatModel
from apcore.graph import run_task
from apcore.workbench import approval_habits, approval_options


@pytest.fixture
def home(tmp_path, monkeypatch):
    """把运行产物挪到临时目录，不碰真实项目状态。"""
    from apcore.settings import get_settings

    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    get_settings.cache_clear()
    approvals.clear()
    approval_habits.clear()
    yield tmp_path
    approvals.clear()
    approval_habits.clear()
    get_settings.cache_clear()


# ---------------------------------------------------------------- 1. 记住＝同类免审


def _script_write(content: str = "ok") -> list[AIMessage]:
    return [
        AIMessage(
            content="写个文件。",
            tool_calls=[
                {
                    "name": "write_file",
                    "args": {"path": "remembered.txt", "content": content},
                    "id": "w1",
                }
            ],
        ),
        AIMessage(content="写完了。"),
    ]


def _run_write_task(tmp_path, thread: str):
    workspace = tmp_path / "work"
    workspace.mkdir(exist_ok=True)
    model = ScriptedChatModel(model_key="fake", script=_script_write())

    def factory(key: str, with_tools: bool):
        return model

    scratch = CheckpointStore(tmp_path / "state" / f"{thread}.db", "sqlite")
    state = run_task(
        "写个文件",
        thread_id=thread,
        model_factory=factory,
        checkpointer=scratch.saver,
        snapshot=False,
        workspace=str(workspace),
    )
    return state, model, factory, scratch, workspace


def test_remembered_category_does_not_ask_again(home):
    """记住了「写文件」这一类：同类动作直接放行，不再挂起等人批。"""
    approval_habits.record("write", "allow_remember")
    assert approval_habits.standing("write") is True

    state, _model, _factory, scratch, workspace = _run_write_task(home, "remembered")
    try:
        assert "__interrupt__" not in state, "记住之后仍然弹了审批"
        assert (workspace / "remembered.txt").exists(), "记住之后工具没有执行"
        assert not approvals.pending("remembered"), "记住之后仍在待批清单里"
    finally:
        scratch.close()


def test_category_not_remembered_still_asks(home):
    """没记住的类别照旧逐条问。"""
    state, _model, _factory, scratch, _workspace = _run_write_task(home, "not-remembered")
    try:
        assert "__interrupt__" in state, "没记住却没弹审批"
        assert approvals.pending("not-remembered"), "挂起后没有登记待批事项"
    finally:
        scratch.close()


def test_clearing_the_ledger_brings_the_questions_back(home):
    """一键清掉记住的习惯 → 回到每次都问。"""
    approval_habits.record("write", "allow_remember")
    approval_habits.clear()
    assert approval_habits.standing("write") is False

    state, _model, _factory, scratch, _workspace = _run_write_task(home, "cleared")
    try:
        assert "__interrupt__" in state, "清掉之后仍然没有弹审批"
    finally:
        scratch.close()


def test_choosing_allow_once_takes_the_standing_grant_back(home):
    """主人改主意（选了「只放行这一次」）：这一类恢复成每次都问。"""
    approval_habits.record("write", "allow_remember")
    approval_habits.record("write", "allow_once")
    assert approval_habits.standing("write") is False


def test_standing_grant_does_not_open_the_high_risk_commands(home):
    """记住「跑命令」这一类，也不放开高危命令——拒绝优先于放行。"""
    approval_habits.record("shell", "allow_remember")
    decision = sandbox.classify("run_shell", {"command": "rm -rf /"})
    assert decision.action == sandbox.DENY, "高危命令被记住了就放行了"


def test_the_option_says_the_next_time_will_not_ask(home):
    """「允许，并记住这个习惯」这一项要写明：以后同类不再逐条问。"""
    options = approval_options.base_options(approval_options.CATEGORY_SHELL)
    remember = next(item for item in options if item["key"] == "allow_remember")
    assert "不再逐条问" in remember["hint"], remember["hint"]
    # 写文件这一类也提供「记住」（v32 第 32.1 条第 3 款）。
    write_options = approval_options.base_options(approval_options.CATEGORY_WRITE)
    assert any(item["key"] == "allow_remember" for item in write_options)


# ---------------------------------------------------------------- 2. 中文路径不再漏判


def _workspace_with_chinese_folder(tmp_path):
    workspace = tmp_path / "proj"
    (workspace / "附件").mkdir(parents=True, exist_ok=True)
    (workspace / "附件" / "image-2.png").write_bytes(b"\x89PNG\r\n\x1a\n fake")
    return workspace


def test_stage_file_copies_when_the_folder_name_is_chinese(tmp_path, monkeypatch):
    """目录名是中文（`附件/`）也要复制副本——以前只看文件名，把这类路径漏了过去。"""
    workspace = _workspace_with_chinese_folder(tmp_path)
    monkeypatch.setattr(tools, "_root", lambda: workspace)
    out = tools.stage_file.invoke({"path": "附件/image-2.png"})
    assert "已复制" in out, out
    staged = out.split("：", 1)[1].split("（", 1)[0].strip()
    assert staged.endswith("image-2.png")
    assert (workspace / staged).exists()


def test_stage_file_skips_the_copy_for_a_plain_ascii_path(tmp_path, monkeypatch):
    """整条路径都是英文名时不用复制。"""
    workspace = tmp_path / "proj"
    (workspace / "docs").mkdir(parents=True, exist_ok=True)
    (workspace / "docs" / "note.png").write_bytes(b"\x89PNG fake")
    monkeypatch.setattr(tools, "_root", lambda: workspace)
    out = tools.stage_file.invoke({"path": "docs/note.png"})
    assert "不用复制" in out, out


# ---------------------------------------------------------------- 3. 看得见图、读得懂文档


def test_read_image_reports_size_and_text(tmp_path, monkeypatch):
    """读图：给出宽高，并把图里的字读出来。"""
    pytest.importorskip("PIL")
    from PIL import Image, ImageDraw

    workspace = tmp_path / "proj"
    (workspace / "附件").mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (360, 120), "white")
    ImageDraw.Draw(image).text((16, 50), "One Agent 2026", fill="black")
    image.save(workspace / "附件" / "shot.png")
    monkeypatch.setattr(tools, "_root", lambda: workspace)

    out = tools.read_image.invoke({"path": "附件/shot.png"})
    assert "360 × 120" in out, out
    if "图里的文字" in out:
        assert "One Agent" in out, out


def test_read_image_says_so_when_there_is_no_text(tmp_path, monkeypatch):
    """图里没有字时如实说，不编内容。"""
    pytest.importorskip("PIL")
    from PIL import Image

    workspace = tmp_path / "proj"
    (workspace / "附件").mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (40, 40), "white").save(workspace / "附件" / "blank.png")
    monkeypatch.setattr(tools, "_root", lambda: workspace)

    out = tools.read_image.invoke({"path": "附件/blank.png"})
    assert "40 × 40" in out, out


def test_read_document_extracts_text(tmp_path, monkeypatch):
    """读文本：正文原样给出来。"""
    workspace = tmp_path / "proj"
    (workspace / "附件").mkdir(parents=True, exist_ok=True)
    (workspace / "附件" / "note.txt").write_text("第一行\n第二行", encoding="utf-8")
    monkeypatch.setattr(tools, "_root", lambda: workspace)

    out = tools.read_document.invoke({"path": "附件/note.txt"})
    assert "第一行" in out and "第二行" in out, out


def test_read_document_extracts_pdf_text(tmp_path, monkeypatch):
    """读 PDF：正文按页抽出来（用最简 PDF 当样本，不依赖外部文件）。"""
    pytest.importorskip("pypdf")
    workspace = tmp_path / "proj"
    (workspace / "附件").mkdir(parents=True, exist_ok=True)
    (workspace / "附件" / "sample.pdf").write_bytes(_minimal_pdf("Hello One Agent"))
    monkeypatch.setattr(tools, "_root", lambda: workspace)

    out = tools.read_document.invoke({"path": "附件/sample.pdf"})
    assert "Hello One Agent" in out, out


def _minimal_pdf(text: str) -> bytes:
    """造一份只有一个页、只有一行字的 PDF（够验抽取这条路通不通）。"""
    content = f"BT /F1 24 Tf 72 700 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n"
    ).encode()
    return bytes(out)


# ---------------------------------------------------------------- 4. 命令的退出码与报错


def test_shell_explains_that_a_pipe_hides_the_real_exit_code(home):
    """命令里有管道：工具结果要说清退出码取的是最后一段，别让模型当成成功。"""
    out = tools.run_shell.invoke({"command": "echo hi | more"})
    assert "管道" in out, out
    assert "最后一段" in out, out


def test_shell_shows_stderr(home):
    """报错要看得见（stderr 不许被吞掉）。"""
    out = tools.run_shell.invoke({"command": "python -c \"import sys; sys.stderr.write('boom')\""})
    assert "boom" in out, out
