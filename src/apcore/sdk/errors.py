"""对外 SDK 的类型化错误。

为什么要类型化：接入方最怕的不是"报错了"，而是"报错报得五花八门，
还得自己去猜是不是要重试"。这里把契约里的错误码一对一映射成异常类型，
用法上直接 `except NotFoundError:` 就行。

    try:
        client.run_and_wait("做点什么")
    except NeedsApprovalError:
        ...        # 有人工审批没走完
    except NotFoundError:
        ...        # 东西不存在（或不属于你——服务端不区分，避免泄露存在性）
    except ApcoreError as exc:
        print(exc.code, exc.message)
"""
from __future__ import annotations

from typing import Any

from .. import contract


class ApcoreError(RuntimeError):
    """所有 SDK 错误的基类。"""

    code = contract.ERROR_UPSTREAM

    def __init__(self, message: str = "", *, code: str | None = None, status: int = 0):
        self.code = code or self.__class__.code
        self.message = message or self.code
        self.status = status
        super().__init__(self.message)

    def __str__(self) -> str:  # pragma: no cover - 展示用
        return f"[{self.code}] {self.message}"

    def as_dict(self) -> dict[str, Any]:
        return {"error": self.code, "message": self.message, "status": self.status}


class UnauthenticatedError(ApcoreError):
    """没带令牌 / 令牌不对 / 该租户必须鉴权。"""

    code = contract.ERROR_UNAUTHENTICATED


class PermissionDeniedError(ApcoreError):
    """令牌有效，但没有这个权限。"""

    code = contract.ERROR_FORBIDDEN


class NotFoundError(ApcoreError):
    """不存在，或不属于你（服务端一律 404，不区分）。"""

    code = contract.ERROR_NOT_FOUND


class ConflictError(ApcoreError):
    """状态冲突（比如任务已在运行）。"""

    code = contract.ERROR_CONFLICT


class NeedsApprovalError(ApcoreError):
    """还有事项等着人批，任务没跑完。"""

    code = contract.ERROR_NEEDS_APPROVAL


class InvalidRequestError(ApcoreError):
    """参数不对。"""

    code = contract.ERROR_INVALID


class UpstreamError(ApcoreError):
    """模型或外部服务出错。"""

    code = contract.ERROR_UPSTREAM


class RateLimitedError(ApcoreError):
    """花费超上限，本轮不再调用模型（稍后再来，或调高上限）。"""

    code = contract.ERROR_RATE_LIMITED


_CODE_TO_ERROR: dict[str, type[ApcoreError]] = {
    contract.ERROR_UNAUTHENTICATED: UnauthenticatedError,
    contract.ERROR_FORBIDDEN: PermissionDeniedError,
    contract.ERROR_NOT_FOUND: NotFoundError,
    contract.ERROR_CONFLICT: ConflictError,
    contract.ERROR_NEEDS_APPROVAL: NeedsApprovalError,
    contract.ERROR_INVALID: InvalidRequestError,
    contract.ERROR_UPSTREAM: UpstreamError,
    contract.ERROR_RATE_LIMITED: RateLimitedError,
}


def error_from_response(status: int, body: Any) -> ApcoreError:
    """把服务端的错误响应变成对应异常。"""
    code = ""
    message = ""
    if isinstance(body, dict):
        code = str(body.get("error", "") or "")
        message = str(body.get("message", "") or "")
    if not code:
        # 没有契约错误体（老接口或网关截断）→ 按状态码兜底
        code = {
            401: contract.ERROR_UNAUTHENTICATED,
            403: contract.ERROR_FORBIDDEN,
            404: contract.ERROR_NOT_FOUND,
            409: contract.ERROR_CONFLICT,
            400: contract.ERROR_INVALID,
            429: contract.ERROR_RATE_LIMITED,
            502: contract.ERROR_UPSTREAM,
        }.get(status, contract.ERROR_UPSTREAM)
    if not message:
        message = f"请求失败（HTTP {status}）"
    cls = _CODE_TO_ERROR.get(code, UpstreamError)
    return cls(message, code=code, status=status)
