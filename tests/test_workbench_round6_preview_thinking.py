"""第六轮实测反馈的落地回归（契约 v33 第三十三节）。

三件事各有各的判据：

1. **思考过程只印一遍**（第 33.6 条）：一条消息里的思考段，
   展开「做了什么」时只出现一次（以前同一段被数了两遍）。
2. **正文里的文件链接点得开**（第 33.5 条）：PDF／Word／图片都能在右侧面板里看；
   项目内的绝对路径也算数（正文里摆的常常是绝对路径）。
3. **右侧面板能同时开多个窗口**（第 33.4 条）：每一格单独关；面板本身是收起／展开。
"""
from __future__ import annotations

import pytest

from apcore import contract, projects
from apcore.service import ServiceError
from apcore.tenancy import Identity
from apcore.workbench import file_api, process_view


# ---------------------------------------------------------------- 1. 思考只印一遍


def test_a_closed_thinking_block_is_counted_once():
    """闭合的思考块只出一段——以前同一段会印两遍（所有者 2026-12-14 反馈）。"""
    message = {"type": "ai", "content": "<think>先想清楚再答。</think>\n\n答案在这里。"}
    actions = process_view.actions_of(message)
    thinking = [item for item in actions if item["kind"] == "thinking"]
    assert len(thinking) == 1, actions
    assert thinking[0]["detail"] == "先想清楚再答。"


def test_an_unclosed_thinking_block_is_still_shown():
    """模型被截断时没闭合的思考块照样要显示（这一条不能被上面的修复误伤）。"""
    message = {"type": "ai", "content": "<think>还没想完就被截断了"}
    actions = process_view.actions_of(message)
    thinking = [item for item in actions if item["kind"] == "thinking"]
    assert len(thinking) == 1, actions
    assert "还没想完" in thinking[0]["detail"]


def test_two_thinking_blocks_are_two_entries():
    """两段不同的思考就是两段，不多不少。"""
    message = {"type": "ai", "content": "<think>第一段</think>中间<think>第二段</think>"}
    actions = process_view.actions_of(message)
    thinking = [item for item in actions if item["kind"] == "thinking"]
    assert len(thinking) == 2, actions


# ---------------------------------------------------------------- 2. 文件链接点得开


@pytest.fixture()
def project_env(tmp_path, monkeypatch):
    from apcore.settings import get_settings

    monkeypatch.setenv("AP_HOME", str(tmp_path / "agent-home"))
    get_settings.cache_clear()
    folder = tmp_path / "my-project"
    (folder / "附件").mkdir(parents=True)
    (folder / "notes.txt").write_text("纯文本正文\n", encoding="utf-8")
    (folder / "附件" / "sample.pdf").write_bytes(_minimal_pdf("Hello One Agent"))
    (folder / "附件" / "shot.png").write_bytes(_tiny_png())
    project = projects.create_project(name="我的项目", root=str(folder), owner="alice")
    alice = Identity(tenant_id="default", principal="alice",
                     scopes=frozenset((contract.SCOPE_READ, contract.SCOPE_RUN)), local=True)
    yield project, folder, alice
    get_settings.cache_clear()


def test_preview_reads_plain_text(project_env):
    """文本文件：正文原样给出来。"""
    project, _folder, alice = project_env
    preview = file_api.preview_file(project.id, "notes.txt", alice)
    assert preview.kind == "text"
    assert preview.content.strip() == "纯文本正文"


def test_preview_extracts_pdf_text(project_env):
    """PDF：把正文抽出来（不再回"这是二进制文件"）。"""
    pytest.importorskip("pypdf")
    project, _folder, alice = project_env
    preview = file_api.preview_file(project.id, "附件/sample.pdf", alice)
    assert preview.kind == "document"
    assert "Hello One Agent" in preview.content
    assert preview.pages == 1


def test_preview_gives_an_image_as_data_url(project_env):
    """图片：给 data URL，界面直接摆图。"""
    project, _folder, alice = project_env
    preview = file_api.preview_file(project.id, "附件/shot.png", alice)
    assert preview.kind == "image"
    assert preview.data_url.startswith("data:image/png;base64,")


def test_preview_accepts_an_absolute_path_inside_the_project(project_env):
    """正文里摆的常常是绝对路径：项目内的绝对路径也要能打开。"""
    pytest.importorskip("pypdf")
    project, folder, alice = project_env
    absolute = str(folder / "附件" / "sample.pdf")
    preview = file_api.preview_file(project.id, absolute, alice)
    assert preview.kind == "document"
    assert preview.relative_path == "附件/sample.pdf"
    assert "Hello One Agent" in preview.content


def test_preview_refuses_a_path_outside_the_project(project_env, tmp_path):
    """项目外的绝对路径照样拒（项目边界不能破）。"""
    project, _folder, alice = project_env
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(_minimal_pdf("secret"))
    with pytest.raises(ServiceError):
        file_api.preview_file(project.id, str(outside), alice)


def test_preview_says_so_when_a_pdf_has_no_text_layer(project_env):
    """扫件式 PDF 抽不出文字：如实说，不拿乱码充数。"""
    pytest.importorskip("pypdf")
    project, folder, alice = project_env
    (folder / "附件" / "blank.pdf").write_bytes(_minimal_pdf(""))
    preview = file_api.preview_file(project.id, "附件/blank.pdf", alice)
    assert preview.kind == "document"
    assert preview.note, "抽不出文字时必须说明原因"


# ---------------------------------------------------------------- 3. 面板多窗口（前端口径）


def test_the_preview_panel_state_keeps_several_windows():
    """面板的状态是"一串窗口"，不是"一个窗口"（前端口径由 typecheck 兜住，这里留档）。"""
    source = (
        __import__("pathlib").Path(__file__).resolve().parents[1]
        / "desktop" / "ui" / "src" / "store" / "workbench.ts"
    ).read_text(encoding="utf-8")
    assert "previewPanes: PreviewPane[]" in source
    assert "closePreviewPane(id: string)" in source
    assert "togglePreviewCollapsed()" in source


# ---------------------------------------------------------------- 样本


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


def _tiny_png() -> bytes:
    """一张 1×1 的 PNG（够验"图片给 data URL"这条路）。"""
    import base64

    return base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
