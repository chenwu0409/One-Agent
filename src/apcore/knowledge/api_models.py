"""经验知识层对外接口的请求形状（M4 段 5／M4-T10）。

两个操作入口（发布批准、撤回）都要求**人批准留档**：
批准人／批准时间／依据三要素缺一不可——接口不代替人做判断。

留档里的 ``approver`` 是**业务记录**（谁批的），不是授权依据：
授权依据永远是服务端拿到的身份与权限范围（`approve`）。
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class HumanApprovalRequest(BaseModel):
    """人批准留档（两个操作入口共用）。"""

    approver: str = Field(min_length=1)
    approved_at: datetime
    basis: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class PublishApprovalRequest(HumanApprovalRequest):
    """发布批准的请求体。"""


class RevokeApprovalRequest(HumanApprovalRequest):
    """撤回的请求体。

    ``counterexample_ref`` 是反例的证据指针（可空，但留痕要能定位到反例）；
    ``replaces`` 是"撤销一次误撤回"时才填的旧撤回号。
    """

    counterexample_ref: str = ""
    replaces: str = ""


__all__ = ["HumanApprovalRequest", "PublishApprovalRequest", "RevokeApprovalRequest"]
