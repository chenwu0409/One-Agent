"""上传入口的请求体形状（工作台与多身份包·第一包）。

约定：
- 归属主体（谁）**不能由客户端指定**：服务端从身份推导；
  客户端只能声明"群"（`group_id`）与可选的关联任务。
- 同意凭据（谁同意／依据什么／范围多大）**必须带**，缺一即拒。
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from ..records import Record


class UploadConsentRequest(Record):
    """同意凭据三要素。字段都非空——空的按缺处理，接口直接拒。"""

    consented_by: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    basis: str = Field(min_length=1, max_length=500, pattern=r".*\S.*")
    scope: str = Field(min_length=1, max_length=500, pattern=r".*\S.*")
    consented_at: datetime | None = None


class CreateUploadRequest(Record):
    """上传一份客户材料。"""

    filename: str = Field(min_length=1, max_length=300, pattern=r".*\S.*")
    #: 文件内容（base64）。用 JSON 传是为了让 Electron 与 HTTP SDK 走同一条路。
    content_base64: str = Field(min_length=1)
    content_type: str = Field(default="application/octet-stream", max_length=200)
    consent: UploadConsentRequest
    #: 群（租户内的群）。留空表示不属于任何群。
    group_id: str = Field(default="", max_length=200)
    #: 关联的任务（可空）。
    task_id: str | None = Field(default=None, max_length=64)
    #: 归属项目（可空）。空＝个人草稿；**不是公开开关**（契约 v24 第 24.3 节）。
    project_id: str = Field(default="", max_length=64)


class DeleteUploadRequest(Record):
    """撤回同意（撤回即删）。"""

    reason: str = Field(default="", max_length=500)


class UploadConsentView(Record):
    """同意凭据（业务事实，对外也看得见：谁同意、依据什么、范围多大）。"""

    consented_by: str
    basis: str
    scope: str
    consented_at: datetime


class UploadView(Record):
    """一份上传材料（对外视图）。"""

    upload_id: str
    filename: str
    content_type: str
    size_bytes: int
    tenant_id: str
    owner: str
    company_id: str
    group_id: str = ""
    task_id: str | None = None
    #: 归属项目（空＝个人草稿）。
    project_id: str = ""
    created_at: datetime
    #: 留存到期时间（在线 3 年）。
    retention_until: datetime
    consent: UploadConsentView


class UploadPage(Record):
    items: tuple[UploadView, ...]
    next_cursor: str | None = None


class UploadDeletionView(Record):
    """删除回执：分别记正文与附件的删除数量；同意凭据长期保留。"""

    upload_id: str
    at: datetime
    actor: str
    reason: str
    text_bodies_deleted: int
    attachments_deleted: int
    consent_retained: bool = True


class CreateStartRequest(Record):
    """客户提出启动请求。

    只带"这次请求"与"要做什么"两件事：**授权、预算档、工具名、演练开关
    一律不由客户端给**，服务端从租户默认策略取。
    模型是例外：客户可以在模型目录里指定这次用哪个模型
    （**授权标识仍然不给**；见契约第十三节）。
    """

    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    #: `start`＝按当前要求推进；`redo`＝按人的结论重新安排。
    kind: Literal["start", "redo"] = "start"
    #: `redo` 时必须指明所依据的人的结论。
    decision_id: str | None = Field(default=None, min_length=1, max_length=64)
    #: 这次启动要用哪个模型（模型键）。留空＝沿用任务上钉住的模型；
    #: 给了就以它为准。必须是本租户模型目录里的模型。
    model_key: str | None = Field(default=None, min_length=1, max_length=200)
    #: 这次启动**用什么方式执行**（E2 段 4）：
    #: `plan`＝按计划执行（默认，行为与从前一模一样）；
    #: `agent`＝执行期模型执行（执行期由模型自己读材料、自己写产物）。
    #: 这是**业务上的一个选择**，不是内部开关——但它只决定"怎么执行"，
    #: 授权、预算、工具仍然一律由服务端从租户默认策略取。
    execution_mode: Literal["plan", "agent"] = "plan"


class ReleaseStartRequest(Record):
    """放行（只有带"人批准"权限的主体能提）。"""

    basis: str = Field(min_length=1, max_length=2000, pattern=r".*\S.*")


class RecordHumanDecisionRequest(Record):
    """记录人的结论（只有带"人批准"权限的主体能提）。"""

    client_request_id: str = Field(min_length=1, max_length=200, pattern=r".*\S.*")
    run_id: str = Field(min_length=1, max_length=64)
    question: str = Field(min_length=1, max_length=2000, pattern=r".*\S.*")
    conclusion: str = Field(min_length=1, max_length=4000, pattern=r".*\S.*")
    basis: str = Field(min_length=1, max_length=2000, pattern=r".*\S.*")


__all__ = [
    "CreateUploadRequest", "DeleteUploadRequest", "UploadConsentRequest", "UploadConsentView",
    "UploadDeletionView", "UploadPage", "UploadView",
    "CreateStartRequest", "ReleaseStartRequest", "RecordHumanDecisionRequest",
]
