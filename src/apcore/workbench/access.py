"""Default-deny HTTP surface for personal tokens without human approval scope."""
from __future__ import annotations

import re


def customer_route_allowed(method: str, path: str) -> bool:
    """The workbench client uses only task-level/customer-safe projections.

    This guard is independent of renderer visibility. Existing internal and
    legacy routes remain available to explicitly approved internal identities.
    """
    if method == "GET" and path == "/v1/me":
        return True
    # 模型目录：只读，给输入框下方的选择器用（接入信息只给掩码）。
    # 登记模型、登记密钥这类写入口不在白名单里——那是内部能力。
    if method == "GET" and path == "/v1/models":
        return True
    if path.startswith("/health"):
        return method == "GET"
    if path == "/v3/workbench/projects":
        return method in {"GET", "POST"}
    if path == "/v3/workbench/decisions":
        return method == "GET"
    if re.fullmatch(r"/v3/workbench/tasks/[^/]+/progress", path):
        return method == "GET"
    if re.fullmatch(r"/v3/workbench/tasks/[^/]+/revisions", path):
        return method == "POST"
    # 归档与软删（契约 v46 第四十五节）：主人自己管自己那条任务——
    # 归档＝不摆在日常列表里，删除＝留痕的软删，都只动自己看得见的任务。
    if re.fullmatch(r"/v3/workbench/tasks/[^/]+/archive", path):
        return method == "POST"
    if re.fullmatch(r"/v3/workbench/tasks/[^/]+/unarchive", path):
        return method == "POST"
    if re.fullmatch(r"/v3/workbench/tasks/[^/]+/restore", path):
        return method == "POST"
    if re.fullmatch(r"/v3/workbench/tasks/[^/]+", path):
        return method == "DELETE"
    if re.fullmatch(r"/v3/workbench/tasks/[^/]+/start-requests", path):
        return method in {"GET", "POST"}
    if re.fullmatch(r"/v3/workbench/tasks/[^/]+/decisions", path):
        return method == "GET"
    if re.fullmatch(r"/v3/workbench/deliveries/[^/]+/review", path):
        return method == "GET"
    if re.fullmatch(r"/v3/workbench/deliveries/[^/]+/accept", path):
        return method == "POST"
    if re.fullmatch(r"/v3/workbench/projects/[^/]+", path):
        return method == "GET"
    if re.fullmatch(r"/v3/workbench/projects/[^/]+/conversations", path):
        return method in {"GET", "POST"}
    if re.fullmatch(r"/v3/workbench/projects/[^/]+/files", path):
        return method == "GET"
    if re.fullmatch(r"/v3/workbench/projects/[^/]+/files/preview", path):
        return method == "GET"
    # 附件缩略图（契约 v34 第 34.3 条）：与"预览文件"同一性质——
    # 只读、项目内、项目边界不破；没有它，客户身份连缩略图都看不到。
    if re.fullmatch(r"/v3/workbench/projects/[^/]+/files/image", path):
        return method == "GET"
    # 附件收进项目（契约 v36 第 36.1 条）：主人**自己挑的文件**（从电脑选、直接粘贴）
    # 收进项目的「附件」目录——落点固定在项目内、项目边界不破，与"预览文件"同一性质。
    # 没有它，客户身份连附件都传不上去（后台直接回"此入口只供内部流程使用"）。
    if re.fullmatch(r"/v3/workbench/projects/[^/]+/attachments", path):
        return method == "POST"
    if re.fullmatch(r"/v3/workbench/projects/[^/]+/file-proposals", path):
        return method == "POST"
    if re.fullmatch(r"/v3/workbench/file-proposals/[^/]+", path):
        return method == "GET"
    if re.fullmatch(r"/v3/workbench/file-proposals/[^/]+/apply", path):
        return method == "POST"
    if re.fullmatch(r"/v3/workbench/conversations/[^/]+", path):
        return method == "GET"
    if re.fullmatch(r"/v3/workbench/conversations/[^/]+/messages", path):
        return method in {"GET", "POST"}
    # 会话碰过的文件（契约 v40 第四十节）：只读、项目内相对路径。
    # 客户身份看得到**上传的**与**写过的**（交付物本身）；
    # 「读过」属过程明细，服务端那一层就不给客户（契约 v25 第 25.3 条）。
    if re.fullmatch(r"/v3/workbench/conversations/[^/]+/files", path):
        return method == "GET"
    # 会话里的待办清单（契约 v42 第四十二节）：只读，按会话归属判。
    if re.fullmatch(r"/v3/workbench/conversations/[^/]+/todos", path):
        return method == "GET"
    # 会话里派出去的子任务（契约 v42 第四十二节）：只读，按会话归属判。
    if re.fullmatch(r"/v3/workbench/conversations/[^/]+/subtasks", path):
        return method == "GET"
    # 任务的步骤清单（契约 v42 第四十二节）：只读，按任务归属判。
    if re.fullmatch(r"/v3/workbench/tasks/[^/]+/steps", path):
        return method == "GET"
    # 会话的压缩状态与手动压缩（契约 v44 第四十四节）：
    # 读＝看压过没有；写＝主人自己按一下压一压（只动自己的会话，不动别人的）。
    if re.fullmatch(r"/v3/workbench/conversations/[^/]+/compact", path):
        return method in {"GET", "POST"}
    # 会话状态推送（只读）：界面据此自动刷新，不用手点"刷新回复"。
    if re.fullmatch(r"/v3/workbench/conversations/[^/]+/stream", path):
        return method == "GET"
    if re.fullmatch(r"/v3/workbench/conversations/[^/]+/rename", path):
        return method == "POST"
    # 待批清单与下结论：界面要能显示"这一步要你批"，并把结论给回去。
    # 看得见与批得了是两件事——批要 approve 权限，服务端照旧把关。
    if path == "/v1/approvals":
        return method == "GET"
    if re.fullmatch(r"/v1/approvals/[^/]+", path):
        return method == "POST"
    if path.startswith("/v3/uploads"):
        return method in {"GET", "POST", "DELETE"}
    if path.startswith("/v3/knowledge/"):
        return method == "GET"
    if path == "/v3/capabilities":
        return method == "GET"
    if path == "/v3/tasks":
        return method in {"GET", "POST"}
    if re.fullmatch(r"/v3/tasks/[^/]+", path):
        return method == "GET"
    if re.fullmatch(r"/v3/tasks/[^/]+/runs", path):
        return method == "GET"
    # 推进配置：客户能读自己那条推进走到哪（界面据此显示"这次推进"）。
    if re.fullmatch(r"/v3/tasks/[^/]+/continuations", path):
        return method == "GET"
    # 暂停＝停掉这次推进：与"停掉一次运行"同一性质，客户自己就能按住。
    # 恢复不在这张白名单里——恢复要绑一次人的结论，那是有"人批准"权限的动作。
    if re.fullmatch(r"/v3/continuations/[^/]+/stop", path):
        return method == "POST"
    if re.fullmatch(r"/v3/runs/[^/]+", path):
        return method == "GET"
    if re.fullmatch(r"/v3/runs/[^/]+/stop", path):
        return method == "POST"
    if re.fullmatch(r"/v3/runs/[^/]+/deliveries", path):
        return method == "GET"
    if re.fullmatch(r"/v3/deliveries/[^/]+", path):
        return method == "GET"
    if re.fullmatch(r"/v3/deliveries/[^/]+/acceptance", path):
        return method == "GET"
    if re.fullmatch(r"/v3/deliveries/[^/]+/accept", path):
        return method == "POST"
    if path == "/v3/intake-sessions":
        return method in {"GET", "POST"}
    if re.fullmatch(r"/v3/intake-sessions/[^/]+", path):
        return method == "GET"
    if re.fullmatch(r"/v3/intake-drafts/[^/]+", path):
        return method == "GET"
    if re.fullmatch(r"/v3/intake-drafts/[^/]+/confirm", path):
        return method == "POST"
    return False
