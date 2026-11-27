"""对外统一 SDK。

    from apcore.sdk import ApcoreClient, LocalClient

- `ApcoreClient`：HTTP 客户端（跨进程 / 跨机器）；
- `LocalClient`：进程内客户端（免网络，测试与嵌入用）。

两个客户端说同一套话：底下是同一份契约（`apcore.contract`）、
同一套业务语义（`apcore.service`）。

错误是类型化的（`NotFoundError` / `NeedsApprovalError` …），
事件是统一的 `Event` 结构，请求响应是类型化模型。
"""
from __future__ import annotations

from ..contract import (
    CONTRACT_VERSION,
    ApprovalDecisionRequest,
    ApprovalItemView,
    ApprovalView,
    CredentialRequest,
    CredentialState,
    ErrorResponse,
    Event,
    ModelTestRequest,
    ProjectCreateRequest,
    ProjectView,
    RunRequest,
    RunResponse,
    ThreadState,
    ThreadSummary,
    UsageView,
)
from .client import (
    DEFAULT_BASE_URL,
    READONLY_TOOLS,
    ApcoreClient,
    BaseClient,
    LocalClient,
    approve_all,
    auto_approve_readonly,
)
from .errors import (
    ApcoreError,
    ConflictError,
    InvalidRequestError,
    NeedsApprovalError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    UnauthenticatedError,
    UpstreamError,
    error_from_response,
)
from .events import EventCollector, iter_sse_events, parse_sse_block

__all__ = [
    "CONTRACT_VERSION",
    "DEFAULT_BASE_URL",
    "READONLY_TOOLS",
    "ApcoreClient",
    "ApcoreError",
    "ApprovalDecisionRequest",
    "ApprovalItemView",
    "ApprovalView",
    "BaseClient",
    "ConflictError",
    "CredentialRequest",
    "CredentialState",
    "ErrorResponse",
    "Event",
    "EventCollector",
    "InvalidRequestError",
    "LocalClient",
    "ModelTestRequest",
    "NeedsApprovalError",
    "NotFoundError",
    "PermissionDeniedError",
    "ProjectCreateRequest",
    "ProjectView",
    "RateLimitedError",
    "RunRequest",
    "RunResponse",
    "ThreadState",
    "ThreadSummary",
    "UnauthenticatedError",
    "UpstreamError",
    "UsageView",
    "approve_all",
    "auto_approve_readonly",
    "error_from_response",
    "iter_sse_events",
    "parse_sse_block",
]
