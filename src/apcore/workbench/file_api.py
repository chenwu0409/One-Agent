"""Bounded project file preview and explicit one-file write proposals."""
from __future__ import annotations

import base64
import binascii
import difflib
import hashlib
import io
import json
import os
import re
import uuid
from pathlib import Path, PurePosixPath

from pydantic import Field

from .. import contract, projects, service
from ..execution.file_access import FileAccessDenied, check_project_path
from ..records import Record
from ..tenancy import Identity, require_scope, tenant_home
from .project_api import _visible_project

MAX_TEXT_BYTES = 256 * 1024

#: 附件落在项目里的哪个子目录（主人挑的、粘贴的文件都放这儿）。
ATTACHMENT_DIR = "附件"
#: 单个附件最大多少字节（10 MB：够放文档、表格、图，再大就该走资料库了）。
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024


class FileItem(Record):
    name: str
    relative_path: str
    kind: str
    size_bytes: int | None = None
    #: 这个文件在磁盘上的**完整路径**（本机服务才给；远端身份一律空）。
    #:
    #: 用途：界面悬停浮窗里给主人看"这个文件到底在哪儿"（契约 v36 第 36.2 条）。
    #: 模型那边仍然只拿项目内相对路径——模型不需要、也不该知道磁盘布局。
    absolute_path: str = ""


class FileList(Record):
    project_id: str
    relative_path: str
    items: tuple[FileItem, ...]


class FilePreview(Record):
    """预览一个文件：正文、是什么类型、必要时带图。

    **为什么多这几个字段**：所有者 2026-12-14 反馈"点正文里的 PDF 链接，右侧打不开"——
    以前这里只认 UTF-8 文本，PDF／Word／图片一律回"看不了"。
    现在按文件类型给不同的东西：文本给正文，文档抽正文（抽不出就说抽不出），
    图片给 data URL（界面直接摆图）。
    """

    project_id: str
    relative_path: str
    content: str
    digest: str
    #: text（文本）｜document（PDF／Word 等文档）｜image（图片）。
    kind: str = "text"
    #: 图片时给 data URL（界面直接贴）。
    data_url: str = ""
    #: 补充说明（例如"这份 PDF 没抽出文字，可能是扫描件"）。
    note: str = ""
    #: PDF 页数（读不出来就是 0）。
    pages: int = 0
    size_bytes: int = 0


class ImagePreview(Record):
    """一张图片（附件缩略图用）：给的是 data URL，界面直接就能贴。"""

    project_id: str
    relative_path: str
    mime: str
    size_bytes: int
    data_url: str


class ImportAttachment(Record):
    """把主人挑的（或粘贴的）文件放进项目目录。"""

    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1)


class AttachmentImported(Record):
    project_id: str
    relative_path: str
    size_bytes: int
    #: 收进来之后它在磁盘上的**完整路径**（只给本机身份）。
    #: 界面悬停浮窗里给主人看（契约 v36 第 36.2 条）。
    absolute_path: str = ""


class ProposeFileWrite(Record):
    client_request_id: str = Field(min_length=1, max_length=200)
    relative_path: str = Field(min_length=1, max_length=500)
    content: str = Field(max_length=MAX_TEXT_BYTES)
    expected_digest: str = Field(pattern=r"^(?:[0-9a-f]{64})?$")


class FileWriteProposal(Record):
    proposal_id: str
    project_id: str
    relative_path: str
    expected_digest: str
    new_digest: str
    diff: str
    status: str


class FileWriteReceipt(Record):
    proposal_id: str
    project_id: str
    relative_path: str
    digest: str
    status: str


def _root(project_id: str, identity: Identity) -> Path:
    require_scope(identity, contract.SCOPE_READ)
    project = _visible_project(project_id, identity)
    if not project.root:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "项目未绑定本地目录")
    if not identity.local:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "本地目录只能经同机服务访问")
    root = Path(project.root).resolve()
    if not root.is_dir():
        raise service.ServiceError(contract.ERROR_CONFLICT, "项目目录不可用")
    return root


def _target(root: Path, raw: str, *, write: bool = False) -> tuple[Path, str]:
    name = str(raw or "").replace("\\", "/")
    relative = PurePosixPath(name)
    if relative.is_absolute() or ":" in name or any(part in ("..", "") for part in relative.parts):
        raise service.ServiceError(contract.ERROR_INVALID, "路径必须是项目内相对路径")
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise service.ServiceError(contract.ERROR_FORBIDDEN, "符号链接不可用于项目文件操作")
    target = cursor.resolve()
    if not target.is_relative_to(root):
        raise service.ServiceError(contract.ERROR_FORBIDDEN, "路径超出项目目录")
    try:
        check_project_path(target, write=write)
    except FileAccessDenied as exc:
        raise service.ServiceError(contract.ERROR_FORBIDDEN, exc.reason_code) from exc
    return target, str(relative) if name else ""


def list_files(project_id: str, identity: Identity, relative_path: str = "") -> FileList:
    root = _root(project_id, identity)
    folder, rel = _target(root, relative_path)
    if not folder.is_dir():
        raise service.ServiceError(contract.ERROR_NOT_FOUND, "目录不存在")
    items: list[FileItem] = []
    for entry in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
        if entry.is_symlink():
            continue
        try:
            check_project_path(entry)
        except FileAccessDenied:
            continue
        if not entry.is_dir() and not entry.is_file():
            continue
        item_path = f"{rel}/{entry.name}" if rel else entry.name
        items.append(FileItem(
            name=entry.name, relative_path=item_path,
            kind="directory" if entry.is_dir() else "file",
            size_bytes=None if entry.is_dir() else entry.stat().st_size,
            # 完整路径只给本机身份（远端身份看不到本机磁盘布局）。
            absolute_path=str(entry) if identity.local and not entry.is_dir() else "",
        ))
    return FileList(project_id=project_id, relative_path=rel, items=tuple(items))


def _read_text(path: Path) -> tuple[str, str]:
    if not path.exists():
        return "", ""
    if not path.is_file() or path.stat().st_size > MAX_TEXT_BYTES:
        raise service.ServiceError(contract.ERROR_INVALID, "仅支持不超过 256 KB 的文本文件")
    content = path.read_bytes()
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise service.ServiceError(contract.ERROR_INVALID, "仅支持 UTF-8 文本文件") from exc
    return text, hashlib.sha256(content).hexdigest()


#: 预览时一份文档最大多少字节（20 MB 够看，再大就该走别的方式了）。
MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
#: 预览时一张图最大多少字节（8 MB）。
MAX_PREVIEW_IMAGE_BYTES = 8 * 1024 * 1024
#: 预览正文最多给多少字（再长界面也看不完，截断并说明）。
MAX_PREVIEW_CHARS = 200_000

#: 图片后缀 → MIME（缩略图与预览共用）。
_IMAGE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}


def _preview_target(root: Path, raw: str) -> tuple[Path, str]:
    """预览用的路径解析：**项目内的绝对路径**也认。

    所有者 2026-12-14 的原话是"我上传了一个 pdf，点击正文的 pdf 链接，右侧打不开"——
    正文里摆的往往是绝对路径（`F:\\项目\\附件\\简历.pdf`）。这里把绝对路径换算成
    项目内相对路径：落在项目目录里就认，落在外面一律拒（项目边界不能破）。
    """
    name = str(raw or "").strip()
    if not name:
        raise service.ServiceError(contract.ERROR_INVALID, "路径必须是项目内相对路径")
    looks_absolute = bool(re.match(r"^[A-Za-z]:[\\/]", name)) or name.startswith("\\\\")
    if looks_absolute:
        try:
            resolved = Path(name).resolve()
        except OSError as exc:
            raise service.ServiceError(contract.ERROR_INVALID, "路径不合法") from exc
        if not resolved.is_relative_to(root):
            raise service.ServiceError(contract.ERROR_FORBIDDEN, "这个文件不在当前项目目录里")
        relative = resolved.relative_to(root).as_posix()
        if not relative:
            raise service.ServiceError(contract.ERROR_INVALID, "路径必须是项目内相对路径")
        # 绝对路径这一条同样要走一遍控制路径检查（.env、运行状态那些不许碰）。
        try:
            check_project_path(resolved, write=False)
        except FileAccessDenied as exc:
            raise service.ServiceError(contract.ERROR_FORBIDDEN, exc.reason_code) from exc
        return resolved, relative
    return _target(root, name)


def preview_file(project_id: str, relative_path: str, identity: Identity) -> FilePreview:
    """预览项目里的一个文件：文本给正文，PDF／Word 抽正文，图片给图。"""
    from .. import document_text

    root = _root(project_id, identity)
    target, rel = _preview_target(root, relative_path)
    if not rel or not target.is_file():
        raise service.ServiceError(contract.ERROR_NOT_FOUND, "文件不存在")
    size = target.stat().st_size
    suffix = target.suffix.lower()
    # ① 图片：直接给 data URL，界面摆图。
    mime = _IMAGE_MIME.get(suffix, "")
    if mime:
        if size > MAX_PREVIEW_IMAGE_BYTES:
            raise service.ServiceError(contract.ERROR_INVALID, "图片太大，右侧面板摆不下")
        payload = base64.b64encode(target.read_bytes()).decode("ascii")
        return FilePreview(
            project_id=project_id, relative_path=rel, content="",
            digest=hashlib.sha256(target.read_bytes()).hexdigest(),
            kind="image", data_url=f"data:{mime};base64,{payload}",
            note="", size_bytes=size,
        )
    # ② 文档：PDF／Word 抽正文；抽不出就如实说抽不出（不拿乱码充数）。
    if suffix in (".pdf", ".docx"):
        if size > MAX_DOCUMENT_BYTES:
            raise service.ServiceError(contract.ERROR_INVALID, "这份文档太大，右侧面板读不了")
        try:
            kind_label, text = document_text.extract(target)
        except Exception as exc:  # noqa: BLE001 解不出来就说清楚，不把异常甩给界面
            raise service.ServiceError(
                contract.ERROR_INVALID, f"这份文档没能读出来：{type(exc).__name__}: {exc}"
            ) from exc
        text = (text or "").strip()
        note = ""
        pages = 0
        if suffix == ".pdf":
            pages = document_text.pdf_pages(target)
        if not text:
            note = "这份文档里没有抽出文字（可能是扫描件或纯图片）。"
        if len(text) > MAX_PREVIEW_CHARS:
            text = text[:MAX_PREVIEW_CHARS]
            note = (note + " " if note else "") + "（内容太长，只显示前面一部分）"
        return FilePreview(
            project_id=project_id, relative_path=rel, content=text,
            digest=hashlib.sha256(target.read_bytes()).hexdigest(),
            kind="document", note=note, pages=pages, size_bytes=size,
        )
    # ③ 文本：按 UTF-8 读；二进制（老 doc、xlsx 之类）说清楚读不了。
    if size > MAX_TEXT_BYTES:
        raise service.ServiceError(contract.ERROR_INVALID, "仅支持不超过 256 KB 的文本文件")
    content = target.read_bytes()
    if b"\x00" in content[:4096]:
        if suffix == ".doc":
            raise service.ServiceError(
                contract.ERROR_INVALID, "这是老版 Word（.doc）文件，本机读不了；请另存为 .docx 或 PDF。"
            )
        raise service.ServiceError(
            contract.ERROR_INVALID, "这是二进制文件，右侧面板只显示文本、PDF、Word 与图片。"
        )
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise service.ServiceError(contract.ERROR_INVALID, "仅支持 UTF-8 文本文件") from exc
    return FilePreview(
        project_id=project_id, relative_path=rel, content=text,
        digest=hashlib.sha256(content).hexdigest(), kind="text", size_bytes=size,
    )


#: 缩略图最长边（像素）。手机照片动辄几 MB——**原样回给界面既慢又占内存**，
#: 这里等比缩小后再回（主人看到的是"小图"，点开看大图也是这一张，够看）。
MAX_THUMB_SIDE = 1600
#: 缩不了（不是常见图片格式）时，原样回的最大字节数。
MAX_IMAGE_BYTES = 2 * 1024 * 1024


def _thumbnail_data_url(target: Path) -> tuple[str, str]:
    """把图缩成一张能直接摆的小图，回 (mime, base64 数据)。

    **为什么要有这一层**：主人手机拍的照片动辄 4～5 MB，
    先前这条入口对超过 2 MB 的图**直接回"图片太大，摆不了缩略图"**——
    界面取不到就什么也不显示，于是"发了图片却看不到缩略图"。
    真实图片**缩一下就有**，不该被体积挡在门外。
    缩不了（图不是常见格式、坏文件）才退回去，那时才由调用方报错。
    """
    try:
        from PIL import Image
    except Exception:  # noqa: BLE001 没有 Pillow 就退回原样
        return "", ""
    try:
        with Image.open(target) as image:
            image.load()
            width, height = image.size
            longest = max(int(width), int(height))
            if longest > MAX_THUMB_SIDE:
                ratio = MAX_THUMB_SIDE / float(longest)
                image = image.resize(
                    (max(1, int(width * ratio)), max(1, int(height * ratio))),
                    getattr(Image, "LANCZOS", Image.BICUBIC),
                )
            has_alpha = image.mode in ("RGBA", "LA") or (
                image.mode == "P" and "transparency" in image.info
            )
            buffer = io.BytesIO()
            if has_alpha:
                image.convert("RGBA").save(buffer, format="PNG", optimize=True)
                return "image/png", base64.b64encode(buffer.getvalue()).decode("ascii")
            image.convert("RGB").save(buffer, format="JPEG", quality=85)
            return "image/jpeg", base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception as exc:  # noqa: BLE001
        # 解不开就不是能显示的图（坏文件、或浏览器同样显示不了的格式）。
        # **说清原因**，别回一堆看不懂的字节让界面显示成一张破图。
        raise service.ServiceError(
            contract.ERROR_INVALID, "这张图读不出来，摆不了缩略图"
        ) from exc


def preview_image(project_id: str, relative_path: str, identity: Identity) -> ImagePreview:
    """读项目里的一张图，回成 data URL（界面拿它摆缩略图）。

    **为什么走后台而不是桌面主进程直接读文件**：路径必须是**项目内相对路径**，
    这条限制在后台才判得住（绝对路径与 `..` 一律拒绝，见 `_target`）。

    **大图不拒绝、缩了再回**：超过体量的图先等比缩小（`_thumbnail_data_url`），
    缩不了才按"太大"报错——主人发手机照片必须能看到缩略图。
    """
    root = _root(project_id, identity)
    target, rel = _target(root, relative_path)
    if not rel or not target.is_file():
        raise service.ServiceError(contract.ERROR_NOT_FOUND, "文件不存在")
    mime = _IMAGE_MIME.get(target.suffix.lower(), "")
    if not mime:
        raise service.ServiceError(contract.ERROR_INVALID, "这个文件不是图片")
    size = target.stat().st_size
    thumb_mime, payload = _thumbnail_data_url(target)
    if not payload:
        if size > MAX_IMAGE_BYTES:
            raise service.ServiceError(contract.ERROR_INVALID, "这张图读不出来，摆不了缩略图")
        payload = base64.b64encode(target.read_bytes()).decode("ascii")
        thumb_mime = mime
    return ImagePreview(
        project_id=project_id, relative_path=rel, mime=thumb_mime,
        size_bytes=size, data_url=f"data:{thumb_mime};base64,{payload}",
    )


#: 文件名里保留的字符（其余换成下划线）。中文、字母、数字、点、下划线、连字符都留。
_SAFE_NAME = re.compile(r"[^0-9A-Za-z一-鿿._\- ]+")


def _safe_filename(raw: str) -> str:
    """把主人挑的文件名收拾干净：只留文件名，不留路径，不留奇怪字符。"""
    name = str(raw or "").replace("\\", "/").split("/")[-1].strip()
    name = _SAFE_NAME.sub("_", name).strip(" .")
    if not name:
        name = "附件.bin"
    return name[:120]


def import_attachment(project_id: str, body: ImportAttachment, identity: Identity) -> AttachmentImported:
    """把电脑上的文件收进项目目录，交给模型按相对路径读。

    **为什么不是把绝对路径给模型**：附件是"指给模型看这个文件"，
    不是"让它去动这台机器上的任何地方"。所以这里只做一件事——
    把内容抄进项目目录里的 ``附件/``，回一个项目内相对路径。

    这是**主人自己的动作**（他挑了这个文件），不是 Agent 擅自写项目，
    所以不走"写文件前要停一次"那道闸门；但落点固定在附件目录，
    名字也由这里收拾过，不会写到项目别处去。
    """
    root = _root(project_id, identity)
    try:
        payload = base64.b64decode(str(body.content_base64 or ""), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise service.ServiceError(contract.ERROR_INVALID, "附件内容不是有效的编码") from exc
    if not payload:
        raise service.ServiceError(contract.ERROR_INVALID, "附件内容为空")
    if len(payload) > MAX_ATTACHMENT_BYTES:
        raise service.ServiceError(contract.ERROR_INVALID, "单个附件不超过 10 MB")

    name = _safe_filename(body.filename)
    folder = root / ATTACHMENT_DIR
    folder.mkdir(parents=True, exist_ok=True)
    # 同一份不收第二遍（契约 v36 第 36.1 条）：按**内容摘要**判重，
    # 不按文件名——改名再传也是同一份。OpenCode 的提示是「此文件已上传」。
    digest = hashlib.sha256(payload).hexdigest()
    for existing in sorted(folder.iterdir()):
        if not existing.is_file() or existing.name.startswith("."):
            continue
        try:
            if existing.stat().st_size != len(payload):
                continue
            if hashlib.sha256(existing.read_bytes()).hexdigest() != digest:
                continue
        except OSError:
            continue
        raise service.ServiceError(contract.ERROR_CONFLICT, "此文件已上传")
    # 同名文件不覆盖：加序号另存一份（主人上一次传的那份还在）。
    candidate = folder / name
    index = 1
    while candidate.exists():
        index += 1
        candidate = folder / f"{Path(name).stem}-{index}{Path(name).suffix}"
    target, rel = _target(root, f"{ATTACHMENT_DIR}/{candidate.name}", write=True)
    target.write_bytes(payload)
    return AttachmentImported(
        project_id=project_id, relative_path=rel, size_bytes=len(payload),
        absolute_path=str(target) if identity.local else "",
    )


def _ledger(identity: Identity) -> Path:
    path = tenant_home(identity.tenant_id) / "state" / "workbench_file_proposals.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _load(path: Path) -> dict:
    if not path.exists():
        return {"proposals": {}, "requests": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def _save(path: Path, data: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def _view(record: dict) -> FileWriteProposal:
    return FileWriteProposal(**{key: record[key] for key in (
        "proposal_id", "project_id", "relative_path", "expected_digest",
        "new_digest", "diff", "status",
    )})


def propose_write(project_id: str, body: ProposeFileWrite, identity: Identity) -> FileWriteProposal:
    require_scope(identity, contract.SCOPE_RUN)
    root = _root(project_id, identity)
    target, rel = _target(root, body.relative_path, write=True)
    if not rel or target.is_dir() or not target.parent.is_dir():
        raise service.ServiceError(contract.ERROR_INVALID, "目标必须是现有目录下的文件")
    old_text, old_digest = _read_text(target)
    if old_digest != body.expected_digest:
        raise service.ServiceError(contract.ERROR_CONFLICT, "文件版本已改变，请重新预览")
    new_digest = hashlib.sha256(body.content.encode("utf-8")).hexdigest()
    diff = "".join(difflib.unified_diff(
        old_text.splitlines(keepends=True), body.content.splitlines(keepends=True),
        fromfile=f"a/{rel}", tofile=f"b/{rel}",
    ))
    path = _ledger(identity)
    with projects._LOCK, projects._FileLock(projects._lock_path(path)):
        data = _load(path)
        request_key = f"{identity.principal}:{body.client_request_id}"
        previous = data["requests"].get(request_key)
        if previous:
            record = data["proposals"].get(previous)
            if record is None or record["project_id"] != project_id or record["relative_path"] != rel or record["expected_digest"] != body.expected_digest or record["new_digest"] != new_digest:
                raise service.ServiceError(contract.ERROR_CONFLICT, "同一请求编号的写入内容已变化")
            return _view(record)
        proposal_id = f"file-{uuid.uuid4().hex}"
        record = {
            "proposal_id": proposal_id, "project_id": project_id,
            "relative_path": rel, "owner": identity.principal,
            "expected_digest": old_digest, "new_digest": new_digest,
            "content": body.content, "diff": diff, "status": "proposed",
        }
        data["proposals"][proposal_id] = record
        data["requests"][request_key] = proposal_id
        _save(path, data)
    return _view(record)


def get_proposal(proposal_id: str, identity: Identity) -> FileWriteProposal:
    require_scope(identity, contract.SCOPE_READ)
    path = _ledger(identity)
    with projects._LOCK, projects._FileLock(projects._lock_path(path)):
        record = _load(path)["proposals"].get(proposal_id)
    if record is None:
        raise service.ServiceError(contract.ERROR_NOT_FOUND, "写入提案不存在")
    _visible_project(record["project_id"], identity)
    from .ownership import require_visible
    require_visible(record["owner"], identity, "写入提案不属于你")
    return _view(record)


def apply_write(proposal_id: str, identity: Identity) -> FileWriteReceipt:
    require_scope(identity, contract.SCOPE_RUN)
    path = _ledger(identity)
    with projects._LOCK, projects._FileLock(projects._lock_path(path)):
        data = _load(path)
        record = data["proposals"].get(proposal_id)
        if record is None:
            raise service.ServiceError(contract.ERROR_NOT_FOUND, "写入提案不存在")
        from .ownership import require_visible
        require_visible(record["owner"], identity, "写入提案不属于你")
        root = _root(record["project_id"], identity)
        target, rel = _target(root, record["relative_path"], write=True)
        if record["status"] == "applied":
            return FileWriteReceipt(
                proposal_id=proposal_id, project_id=record["project_id"],
                relative_path=rel, digest=record["new_digest"], status="applied",
            )
        _, actual_digest = _read_text(target)
        if actual_digest == record["new_digest"]:
            # Crash after filesystem replace, before ledger update.
            record["status"] = "applied"
            _save(path, data)
        elif actual_digest != record["expected_digest"]:
            raise service.ServiceError(contract.ERROR_CONFLICT, "文件版本已改变，未写入")
        else:
            temporary = target.with_name(f".oneagent-{uuid.uuid4().hex}.tmp")
            try:
                with temporary.open("xb") as stream:
                    stream.write(record["content"].encode("utf-8"))
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
            record["status"] = "applied"
            _save(path, data)
    return FileWriteReceipt(
        proposal_id=proposal_id, project_id=record["project_id"],
        relative_path=rel, digest=record["new_digest"], status="applied",
    )
