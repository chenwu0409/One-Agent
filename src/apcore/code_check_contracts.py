"""Unique revision-bound contracts for fixed isolated code-check profiles."""
from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal
from pydantic import ConfigDict, Field, field_validator, model_validator
from .records import Record


def relative_check_path(value: str) -> str:
    path = PurePosixPath(value.replace("\\", "/"))
    if not value.strip() or not path.parts or path.is_absolute() or PureWindowsPath(value).drive or ".." in path.parts or any(":" in part for part in path.parts):
        raise ValueError("isolated check files must be relative project paths")
    return path.as_posix()


class BoundCheckFile(Record):
    path: str = Field(min_length=1)
    expected_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    _relative = field_validator("path")(relative_check_path)


CheckProfile = Literal["discount-cents-v1", "login-brand-v1", "login-brand-regression-v1", "discount-fixed85-v1", "login-brand-primary-regression-v1"]


class IsolatedProjectCheck(Record):
    """Fixed independent Python behavior or rendered brand-style check, requiring separate authorization."""
    model_config = ConfigDict(json_schema_extra={"allOf": [
        {"if": {"properties": {"profile": {"const": "login-brand-v1"}}, "required": ["profile"]},
         "then": {"properties": {"support_files": {"minItems": 1, "maxItems": 1}}, "required": ["support_files"]}},
        {"if": {"properties": {"profile": {"enum": ["discount-cents-v1", "discount-fixed85-v1"]}}, "required": ["profile"]},
         "then": {"properties": {"support_files": {"maxItems": 0}}}},
        {"if": {"properties": {"profile": {"enum": ["login-brand-regression-v1", "login-brand-primary-regression-v1"]}}, "required": ["profile"]},
         "then": {"properties": {"support_files": {"minItems": 1, "maxItems": 1}, "regression_test_path": {"type": "string"}}, "required": ["support_files", "regression_test_path"]},
         "else": {"properties": {"regression_test_path": {"type": "null"}}}},
    ]})
    id: str = Field(min_length=1)
    kind: Literal["isolated_project_check"] = "isolated_project_check"
    profile: CheckProfile
    support_files: tuple[BoundCheckFile, ...] = Field(default=(), max_length=4)
    regression_test_path: str | None = Field(default=None, exclude_if=lambda value: value is None)
    preserved_files: tuple[BoundCheckFile, ...] = Field(default=(), max_length=32, exclude_if=lambda value: not value)
    allowed_write_paths: tuple[str, ...] = Field(default=(), max_length=32, exclude_if=lambda value: not value)

    @field_validator("allowed_write_paths")
    @classmethod
    def write_paths(cls, values):
        paths=tuple(relative_check_path(value) for value in values)
        if len(set(paths))!=len(paths):raise ValueError("duplicate allowed write path")
        return paths

    @field_validator("regression_test_path")
    @classmethod
    def relative_regression(cls, value):
        return relative_check_path(value) if value is not None else None

    @model_validator(mode="after")
    def profile_inputs(self):
        if len({item.path for item in self.support_files}) != len(self.support_files):
            raise ValueError("duplicate isolated check support file")
        if (self.profile.startswith("login-brand") and len(self.support_files) != 1) or (self.profile in {"discount-cents-v1","discount-fixed85-v1"} and self.support_files):
            raise ValueError("profile requires its declared independent inputs")
        if (self.profile in {"login-brand-regression-v1","login-brand-primary-regression-v1"}) != (self.regression_test_path is not None):
            raise ValueError("authored regression path belongs only to its explicit profile")
        if self.regression_test_path in {item.path for item in self.support_files}:
            raise ValueError("regression cannot replace the fixed brand specification")
        paths=[item.path for item in self.preserved_files]
        if len(set(paths))!=len(paths) or set(paths) & ({item.path for item in self.support_files} | ({self.regression_test_path} if self.regression_test_path else set())):
            raise ValueError("preserved files must be distinct from other check inputs")
        if self.allowed_write_paths and (set(paths)&set(self.allowed_write_paths) or (self.regression_test_path and self.regression_test_path not in self.allowed_write_paths)):
            raise ValueError("allowed writes conflict with protected or regression files")
        return self


class CodeEvidenceRef(Record):
    job_id: str = Field(min_length=1)
    input_manifest_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    result_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    checker_version: str = Field(min_length=1)
