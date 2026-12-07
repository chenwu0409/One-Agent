"""Bounded, version-bound text ranges; a range is evidence, never task completion."""
import hashlib
import os
from pathlib import Path
from typing import Literal
from pydantic import Field, model_validator
from ..records import Record
from .file_access import check_project_path

MAX_TEXT_BYTES = 8 * 1024 * 1024


class ReadFileChunkRequest(Record):
    path: str = Field(min_length=1,max_length=2000,pattern=r".*\S.*")
    start_char: int = Field(default=0,ge=0,strict=True)
    max_chars: int = Field(default=4000,ge=1,le=8000,strict=True)
    expected_digest: str | None = Field(default=None,pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def bind_later_ranges(self):
        if self.start_char and self.expected_digest is None:
            raise ValueError("nonzero text offsets require the original full-file digest")
        return self


class TextChunk(Record):
    schema_version: Literal[1] = 1
    path: str = Field(min_length=1)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    total_bytes: int = Field(ge=0,le=MAX_TEXT_BYTES,strict=True)
    total_chars: int = Field(ge=0,strict=True)
    start_char: int = Field(ge=0,strict=True)
    next_char: int = Field(ge=0,strict=True)
    content: str = Field(max_length=8000)
    eof: bool = Field(strict=True)

    @model_validator(mode="after")
    def actual_range(self):
        if (not self.start_char <= self.next_char <= self.total_chars or
                len(self.content) != self.next_char-self.start_char or self.eof != (self.next_char==self.total_chars)):
            raise ValueError("text chunk bounds do not match its actual content")
        return self


def read_text_chunk(workspace: Path, path: Path, request: ReadFileChunkRequest) -> TextChunk:
    workspace = workspace.resolve()
    target = path.resolve()
    if workspace not in target.parents:
        raise ValueError("text chunk must be a file inside the project")
    target = check_project_path(target)
    if not target.is_file():
        raise ValueError("text chunk requires an existing regular file")
    def identity(stat):
        return stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns
    with target.open("rb") as source:
        before = os.fstat(source.fileno())
        if before.st_size > MAX_TEXT_BYTES:
            raise ValueError("text chunk file exceeds the bounded complete-read limit")
        raw = source.read(MAX_TEXT_BYTES+1)
        after = os.fstat(source.fileno())
    if (len(raw)>MAX_TEXT_BYTES or identity(before)!=identity(after) or
            identity(after)!=identity(target.stat())):
        raise ValueError("text file changed while its version was read")
    text = raw.decode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    if request.expected_digest is not None and request.expected_digest != digest:
        raise ValueError("text file version changed; begin again with its current digest")
    if request.start_char > len(text):
        raise ValueError("text offset is beyond the current file")
    end = min(len(text),request.start_char+request.max_chars)
    return TextChunk(path=target.relative_to(workspace).as_posix(),digest=digest,total_bytes=len(raw),
        total_chars=len(text),start_char=request.start_char,next_char=end,content=text[request.start_char:end],eof=end==len(text))
