"""Disposable loopback backend for Electron UI smoke checks; no model calls."""
from __future__ import annotations

import asyncio
import base64
import dataclasses
import os
import sys
import tempfile
import uuid
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from apcore import contract, preauth, tenancy  # noqa: E402
from apcore.api import app  # noqa: E402
from apcore.tenancy import DefaultAuthorization, Tenant, TokenSpec  # noqa: E402


def seed_files(home: Path) -> Path:
    """备好一个绑了目录的项目：里面有一个可改写的文件、一份可交付的报告、两张图。"""
    folder = home / "带目录项目"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "清单.txt").write_text("原始内容\n", encoding="utf-8")
    (folder / "验收报告.md").write_text("# 验收报告\n\n本轮已完成核对。\n", encoding="utf-8")
    # 一张真图（1×1 的 PNG）：附件缩略图"点得开大图、删得掉"这条要拿真图验。
    (folder / "样张.png").write_bytes(base64.b64decode(_PNG_1X1))
    # 一张"手机照片"大小的图（好几 MB）：**大图也要有缩略图**——
    # 这条是所有者 2026-12-15 实测反馈的补修，得在验收里真的过一遍。
    _write_big_photo(folder / "大图.jpg")
    return folder


def _write_big_photo(target: Path) -> None:
    """写一张好几 MB 的照片（主人手机拍的那种大小）。"""
    from PIL import Image

    width, height = 3000, 2200
    image = Image.new("RGB", (width, height))
    pixels = image.load()
    for y in range(0, height, 7):
        for x in range(0, width, 7):
            pixels[x, y] = ((x * 7 + y * 13) % 256, (x * 3) % 256, (y * 5) % 256)
    image.save(target, format="JPEG", quality=95)


#: 1×1 的 PNG（最省事的一张真图）。
_PNG_1X1 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def seed_upload(identity) -> None:
    """一份已登记资料：供"详情 → 撤回 → 回执"这条流程被真实驱动。"""
    from datetime import datetime, timezone

    from apcore.workbench import uploads

    uploads.create_upload(
        identity, filename="客户材料.csv", content="项目,金额\nA,10\n".encode("utf-8"),
        consent=uploads.UploadConsent(consented_by="客户法务", basis="客户邮件",
                                       scope="本次复核",
                                       consented_at=datetime.now(timezone.utc)))


def build_delivered_task(identity, project_id: str, *, key: str, title: str):
    """建一条"已交付"的任务：建任务 → 建运行 → 走状态流转到结束 → 建交付。

    走的是后台真实写入路径（不直接改表），因此界面看到的是后台事实。
    运行本身不派发动作、不发模型请求。
    """
    from apcore.criteria import TextContains
    from apcore.tasks import service as tasks
    from apcore.tasks.api_models import CreateRunRequest, CreateTaskRequest
    from apcore.tasks.models import RevisionSpec, RunStatus
    from apcore.verification.delivery import CreateDeliveryRequest, DeliverySpec

    spec = RevisionSpec(request_text=f"{title}的原话", objective=title,
                         criteria=("报告已生成",), constraints=("只用本机文件",))
    task = tasks.create_task(
        CreateTaskRequest(client_request_id=f"seed-task-{key}", title=title,
                          spec=spec, project_id=project_id),
        identity)
    run = tasks.create_run(
        task.task_id,
        CreateRunRequest(client_request_id=f"seed-run-{key}",
                         revision_id=task.current_revision_id),
        identity)
    with tasks._store(identity, contract.SCOPE_RUN) as store:
        store.claim_run(run.run_id, "smoke-fixture", 120)
        current = store.get_run(run.run_id)
        store.transition(run.run_id, current.version, RunStatus.ENDED)
    tasks.create_delivery(
        run.run_id,
        CreateDeliveryRequest(
            client_request_id=f"seed-delivery-{key}",
            specs=(DeliverySpec(path="验收报告.md",
                                 criteria=(TextContains(id="criterion-1", text="已完成"),)),)),
        identity)
    return task, run


def seed_task_facts(identity, project_id: str) -> tuple[str, str]:
    """备好三类任务事实：一条**已交付**（供交付核对与验收）、一条**等待决定**
    （供待决定与停止运行）、一条**复核已交付**（供经验在新任务上验证）。

    这些记录都通过真实的后台写入路径落库（建任务 → 建运行 → 走状态流转），
    不直接改表，因此界面看到的是后台事实，不是画出来的假数据。
    运行本身不派发动作、不发模型请求。
    """
    from apcore.criteria import TextContains
    from apcore.tasks import service as tasks
    from apcore.tasks.api_models import CreateRunRequest, CreateTaskRequest
    from apcore.tasks.models import RevisionSpec, RunProblem, RunStatus
    from apcore.verification.delivery import CreateDeliveryRequest, DeliverySpec

    delivery_task, delivery_run = build_delivered_task(
        identity, project_id, key="delivery", title="交付验收任务")

    check_task, check_run = build_delivered_task(
        identity, project_id, key="check", title="复核验收任务")

    decision_spec = RevisionSpec(request_text="核对一份待确认的口径", objective="等有权的人给一个结论",
                                  criteria=("结论已给出",), constraints=())
    decision_task = tasks.create_task(
        CreateTaskRequest(client_request_id="seed-task-decision", title="等待决定任务",
                          spec=decision_spec, project_id=project_id),
        identity)
    decision_run = tasks.create_run(
        decision_task.task_id,
        CreateRunRequest(client_request_id="seed-run-decision",
                         revision_id=decision_task.current_revision_id),
        identity)
    with tasks._store(identity, contract.SCOPE_RUN) as store:
        lease = store.claim_run(decision_run.run_id, "smoke-fixture", 120)
        store.block_run(lease, RunStatus.WAITING_DECISION,
                        RunProblem(code="business_decision_required"))
    return delivery_task.task_id, delivery_run.run_id, check_task.task_id, check_run.run_id


def seed_candidate(identity, task_id: str, run_id: str,
                   validation_task_id: str, validation_run_id: str) -> None:
    """备好一条经验候选，并让它在**另一个任务**上验证通过。

    来源指向已记录的那次运行（指针解析不到就不入库）；
    验证跑在**新任务**上，结论由产品从那次运行的交付检查算出来——
    不采信调用方自报"验证通过"。
    """
    from apcore.knowledge.candidates import CandidateSource
    from apcore.knowledge.registry import KnowledgeRegistry
    from apcore.knowledge.sources import propose_from_source
    from apcore.knowledge.store import KnowledgeLedger
    from apcore.tasks import service as tasks

    with tasks._store(identity, contract.SCOPE_RUN) as store:
        propose_from_source(
            task_id=task_id, title="验收任务先看差异再写回",
            statement="先核对差异再写回，可以避免覆盖客户原文。",
            scope="交付类任务", version=1,
            source=CandidateSource(kind="run", ref=run_id),
            actor=identity.principal, store=store)
        ledger = KnowledgeLedger(store)
        registry = KnowledgeRegistry(store, ledger)
        candidate_id = ledger.list_all()[-1].candidate_id
        registry.evaluate(
            candidate_id, actor=identity.principal, reason="在另一任务上复核一次",
            validation_task_id=validation_task_id, validation_run_id=validation_run_id)


def seed_decision_task(identity) -> str:
    """备好一条**不挂项目**的等待决定任务。

    客户侧"待我决定"清单按当前项目过滤，这条任务因此不会混进客户那条
    "停止后回到空态"的证据；它专供带"人批准"权限的身份走
    "给出结论 → 按新要求重做 → 放行"这条链。
    """
    from apcore.tasks import service as tasks
    from apcore.tasks.api_models import CreateRunRequest, CreateTaskRequest
    from apcore.tasks.models import RevisionSpec, RunProblem, RunStatus

    spec = RevisionSpec(request_text="请确认按哪个价目核对", objective="等有权的人给一个结论",
                        criteria=("结论已给出",), constraints=())
    task = tasks.create_task(
        CreateTaskRequest(client_request_id="seed-task-conclusion", title="结论验证任务",
                          spec=spec, project_id=None),
        identity)
    run = tasks.create_run(
        task.task_id,
        CreateRunRequest(client_request_id="seed-run-conclusion",
                         revision_id=task.current_revision_id),
        identity)
    with tasks._store(identity, contract.SCOPE_RUN) as store:
        lease = store.claim_run(run.run_id, "smoke-fixture", 120)
        store.block_run(lease, RunStatus.WAITING_DECISION,
                        RunProblem(code="business_decision_required"))
    return task.task_id


def seed_pending_approval_conversation(identity, project) -> str:
    """备好一条**停在待批**的会话：界面要能看到并用掉可批入口。

    这条是"可批入口"的证据材料：会话里最后一条是带【待批】的助手消息，
    后台有一条真实待批记录（走审批落盘那条路径，不手工改表），
    界面因此会出现可批卡片；批完那条记录就没有了。
    """
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langgraph.checkpoint.base import empty_checkpoint

    from apcore import approvals, projects
    from apcore.checkpoint.store import get_store
    from apcore.runcfg import build as build_credentials

    conversation = projects.create_conversation(
        project_id=project.id, owner=identity.principal, title="待批会话",
        client_request_id="seed-conv-approval", tenant_id="smoke")
    conversation_id = conversation["conversation_id"]
    # 中间那条**带 Markdown 记号**（粗体、表格）：界面要把它排成看得懂的正文，
    # 而不是把 `**` 和 `|` 原样摆出来。
    #
    # 另外带一条"调过工具"的消息与它的结果：界面上要能展开看到
    # 「Agent 做了什么」（契约 v25 第 25.3 节）。
    messages = [
        HumanMessage(content="帮我查一下广州今天的天气。"),
        AIMessage(content="", tool_calls=[{
            "name": "http_fetch",
            "args": {"url": "https://api.open-meteo.com/v1/forecast"},
            "id": "call-seed-weather",
        }]),
        ToolMessage(content="广州：多云，18℃", name="http_fetch",
                    tool_call_id="call-seed-weather", status="success"),
        AIMessage(content=(
            "我先自己查了一下实时天气。\n\n"
            "**重点**：下午有雷阵雨，出门记得带伞。\n\n"
            "| 时段 | 天气 |\n| --- | --- |\n| 上午 | 阴 |\n| 下午 | 雷阵雨 |")),
        AIMessage(content="要点列在上面了，等你拍板要不要继续取数。【待批】"),
    ]
    checkpoint = empty_checkpoint()
    checkpoint["channel_values"] = {
        "messages": messages,
        # 运行凭据：续跑要能按原来的条件还原同一套工具（同一轮次不换条件）。
        "run_credentials": build_credentials(tools=True, tool_set="readonly_network"),
        # 载荷报告：这一轮真正送进模型的那份上下文有多大。
        # 界面据此画上下文水位线（契约 v39 第三十九节）——不写这一项就看不到水位线。
        "payload_report": {
            "total_tokens": 58800,
            "raw_total_tokens": 52100,
            "tools_tokens": 900,
            "history_tokens": 41000,
            "over_soft": False,
            "over_hard": False,
            "notes": [],
        },
    }
    checkpoint["channel_versions"] = {"messages": "1", "run_credentials": "1"}
    checkpoint["versions_seen"] = {}
    # 检查点编号必须是合法 UUID：图读状态时按十六进制解析它，写个自造编号会直接崩。
    checkpoint["id"] = str(uuid.uuid4())
    config = {"configurable": {"thread_id": conversation_id, "checkpoint_ns": ""}}
    store = get_store()
    store.saver.put(config, checkpoint, {}, {"messages": "1"})
    approvals.create(conversation_id, [approvals.ApprovalItem(
        call_id="call-seed-1", tool="http_fetch",
        args={"url": "https://api.open-meteo.com/v1/forecast"},
        summary="联网取数：实时天气", reason="只读取回网页内容，不改任何状态")])
    return conversation_id


def seed_question_conversation(identity, project) -> str:
    """备好一条**一次问好几件事**的会话：提问卡片的证据材料（契约 v31 第 31.2 条）。

    Agent 的这一条回复里带两个问句——界面要按「N / M 个问题」把问题一个一个摆出来，
    而不是把两段话糊成一张卡。
    """
    from langchain_core.messages import AIMessage, HumanMessage
    from langgraph.checkpoint.base import empty_checkpoint

    from apcore import projects
    from apcore.checkpoint.store import get_store

    conversation = projects.create_conversation(
        project_id=project.id, owner=identity.principal, title="提问会话",
        client_request_id="seed-conv-question", tenant_id="smoke")
    conversation_id = conversation["conversation_id"]
    messages = [
        HumanMessage(content="帮我把这次的验收口径定下来。"),
        AIMessage(content=(
            "动手之前有两件事要你拍板。\n\n"
            "第一，这次核对覆盖哪个时间范围？\n\n"
            "第二，验收清单放到哪个目录下？\n\n"
            "你定完这两条我就开工。【待批】")),
    ]
    checkpoint = empty_checkpoint()
    checkpoint["channel_values"] = {"messages": messages}
    checkpoint["channel_versions"] = {"messages": "1"}
    checkpoint["versions_seen"] = {}
    checkpoint["id"] = str(uuid.uuid4())
    config = {"configurable": {"thread_id": conversation_id, "checkpoint_ns": ""}}
    store = get_store()
    store.saver.put(config, checkpoint, {}, {"messages": "1"})
    return conversation_id


def seed_running_conversation(identity, project) -> str:
    """备好一条**正在做**的会话：这一轮只有动作，正文还没出来。

    这是「正在做什么」实时块的证据材料（契约 v26 第 26.1 节）：
    最后一条助手消息只有工具调用、没有正文——正是"模型刚发起工具、
    结果还没回来"那一刻的样子。界面上那块实时块应当出现，且默认收起。
    """
    from langchain_core.messages import AIMessage, HumanMessage
    from langgraph.checkpoint.base import empty_checkpoint

    from apcore import projects
    from apcore.checkpoint.store import get_store
    from apcore.runcfg import build as build_credentials

    conversation = projects.create_conversation(
        project_id=project.id, owner=identity.principal, title="进行中会话",
        client_request_id="seed-conv-running", tenant_id="smoke")
    conversation_id = conversation["conversation_id"]
    messages = [
        HumanMessage(content="把项目里的说明读一遍。"),
        # 还没有正文：只有工具调用——这一轮"正在做什么"。
        AIMessage(content="", tool_calls=[{
            "name": "read_file",
            "args": {"path": "说明.md"},
            "id": "call-seed-live-1",
        }]),
    ]
    checkpoint = empty_checkpoint()
    checkpoint["channel_values"] = {
        "messages": messages,
        "run_credentials": build_credentials(tools=True, tool_set="project"),
    }
    checkpoint["channel_versions"] = {"messages": "1", "run_credentials": "1"}
    checkpoint["versions_seen"] = {}
    checkpoint["id"] = str(uuid.uuid4())
    config = {"configurable": {"thread_id": conversation_id, "checkpoint_ns": ""}}
    store = get_store()
    store.saver.put(config, checkpoint, {}, {"messages": "1"})
    return conversation_id


def seed_preview_conversation(identity, project, folder: Path) -> str:
    """备好一条"点了能看"的会话：正文里放着**落盘路径**与**公开网址**。

    这是右侧预览面板的证据材料（契约 v29 第 29.3 节）：
    点路径 → 面板里看到那份文件的内容；点网址 → 面板里看到网页正文。
    """
    from langchain_core.messages import AIMessage, HumanMessage
    from langgraph.checkpoint.base import empty_checkpoint

    from apcore import projects
    from apcore.checkpoint.store import get_store

    target = folder / "验收报告.md"
    conversation = projects.create_conversation(
        project_id=project.id, owner=identity.principal, title="预览会话",
        client_request_id="seed-conv-preview", tenant_id="smoke")
    conversation_id = conversation["conversation_id"]
    messages = [
        HumanMessage(content="把上一轮的核对结果给我，我要能点开看。"),
        AIMessage(content=(
            "核对结果已经落盘，路径在这里：\n\n"
            f"{target}\n\n"
            "公开来源页在这里：\n\n"
            "https://example.com/\n\n"
            "点上面任意一个，右侧面板里直接看内容。")),
        # 最后一条是短句：界面**最后一条**回复会逐字揭示，
        # 长回复放前面一条，路径与网址才是普通正文（能点）。
        AIMessage(content="以上。"),
    ]
    checkpoint = empty_checkpoint()
    checkpoint["channel_values"] = {"messages": messages}
    checkpoint["channel_versions"] = {"messages": "1"}
    checkpoint["versions_seen"] = {}
    checkpoint["id"] = str(uuid.uuid4())
    config = {"configurable": {"thread_id": conversation_id, "checkpoint_ns": ""}}
    store = get_store()
    store.saver.put(config, checkpoint, {}, {"messages": "1"})
    return conversation_id


def seed_write_diff_conversation(identity, project, folder: Path) -> str:
    """备好一条**改文件前停着**的会话：改文件前给 diff 预览的证据材料（契约 v41 第四十一节）。

    这条会话里，Agent 申请改一个**已经存在**的文件：
    待批卡片上要能直接看见**改了哪几行**（删掉的旧行、加上的新行），
    而不是只有一句「写入文件：核对报告.md」。
    """
    from langchain_core.messages import AIMessage, HumanMessage
    from langgraph.checkpoint.base import empty_checkpoint

    from apcore import approvals, projects
    from apcore.checkpoint.store import get_store

    # 那个文件**真的在盘上**，且内容与模型要写的不一样——
    # 这样差异里既有删掉的旧行，也有加上的新行。
    (folder / "核对报告.md").write_text(
        "# 核对报告\n\n原始内容：清单还差两项没核。\n", encoding="utf-8")

    conversation = projects.create_conversation(
        project_id=project.id, owner=identity.principal, title="待批改文件会话",
        client_request_id="seed-conv-approval-diff", tenant_id="smoke")
    conversation_id = conversation["conversation_id"]
    messages = [
        HumanMessage(content="把核对报告补完吧。"),
        AIMessage(content="报告里那两项我核完了，要改文件——先给你看改了什么。【待批】"),
    ]
    checkpoint = empty_checkpoint()
    checkpoint["channel_values"] = {"messages": messages}
    checkpoint["channel_versions"] = {"messages": "1"}
    checkpoint["versions_seen"] = {}
    checkpoint["id"] = str(uuid.uuid4())
    config = {"configurable": {"thread_id": conversation_id, "checkpoint_ns": ""}}
    store = get_store()
    store.saver.put(config, checkpoint, {}, {"messages": "1"})
    approvals.create(conversation_id, [approvals.ApprovalItem(
        call_id="call-seed-diff", tool="write_file",
        args={
            "path": "核对报告.md",
            "content": "# 核对报告\n\n核对完成：清单两项已补齐，并附上逐条记录。\n",
        },
        summary="写入文件：核对报告.md", reason="改文件前先问一声：这一份要不要这么改")])
    return conversation_id


def seed_file_tree_conversation(identity, project, folder: Path) -> str:
    """备好一条**碰过文件**的会话：会话文件树的证据材料（契约 v40 第四十节）。

    这条会话里有三处来源：
    - 主人上传的附件（清单.txt、验收报告.md）；
    - Agent 读过的文件（子目录/明细.md）；
    - Agent 写过的文件（核对结论.md；写完就删的 临时草稿.md 留着"已删除"那条）。

    路径都用**项目内相对路径**——后台据此把绝对路径换算成相对路径，
    跨项目的路径一律不露。
    """
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langgraph.checkpoint.base import empty_checkpoint

    from apcore import projects
    from apcore.checkpoint.store import get_store

    # 写过的那个文件真的落在这里：文件树里它应当显示"还在"。
    (folder / "核对结论.md").write_text("# 核对结论\n\n清单与报告已逐项核对。\n", encoding="utf-8")
    # 子目录里的一份明细：文件树要能摆出**目录**这一层。
    (folder / "子目录").mkdir(parents=True, exist_ok=True)
    (folder / "子目录" / "明细.md").write_text("# 明细\n\n逐条核对记录。\n", encoding="utf-8")
    # 一个**已经被删掉**的文件：它确实被写过、随后被删了。
    # 文件树里仍然留着它，标「已删除」——它仍然被这次会话碰过。
    draft = folder / "临时草稿.md"
    draft.write_text("# 临时草稿\n\n写完就删了。\n", encoding="utf-8")
    draft.unlink()

    conversation = projects.create_conversation(
        project_id=project.id, owner=identity.principal, title="文件会话",
        client_request_id="seed-conv-files", tenant_id="smoke")
    conversation_id = conversation["conversation_id"]
    messages = [
        # 主人上传的附件：随断点落盘，文件树据此把"上传"这一类聚起来。
        HumanMessage(content="把清单和报告核对一下。",
                     additional_kwargs={"attachments": ["清单.txt", "验收报告.md"]}),
        # Agent 发起过的文件动作：读过的、写过的。
        AIMessage(content="", tool_calls=[
            {"name": "read_file", "args": {"path": "子目录/明细.md"}, "id": "call-seed-read"},
            {"name": "write_file", "args": {"path": "核对结论.md"}, "id": "call-seed-write"},
            {"name": "write_file", "args": {"path": "临时草稿.md"}, "id": "call-seed-draft"},
        ]),
        ToolMessage(content="明细共 5 行。", name="read_file",
                    tool_call_id="call-seed-read", status="success"),
        ToolMessage(content="已写入 核对结论.md", name="write_file",
                    tool_call_id="call-seed-write", status="success"),
        ToolMessage(content="已写入 临时草稿.md", name="write_file",
                    tool_call_id="call-seed-draft", status="success"),
        AIMessage(content="核对完了，结论写在核对结论.md 里。"),
    ]
    checkpoint = empty_checkpoint()
    checkpoint["channel_values"] = {"messages": messages}
    checkpoint["channel_versions"] = {"messages": "1"}
    checkpoint["versions_seen"] = {}
    checkpoint["id"] = str(uuid.uuid4())
    config = {"configurable": {"thread_id": conversation_id, "checkpoint_ns": ""}}
    store = get_store()
    store.saver.put(config, checkpoint, {}, {"messages": "1"})
    return conversation_id


def _register_live_delegate(
    conversation_id: str,
    call: str,
    thread: str,
    role: str,
    objective: str,
    task_id: str,
) -> None:
    """在登记表里登记一次**真的还在跑**的委派。

    为什么种子要登记（契约 v66 第六十五节）：界面判"还在跑"看的不是
    会话里那条占位回执，而是**登记表里这次委派还挂着没有**。
    种子只写会话消息、不登记 → 这一趟会被判成「没有回音」，
    那样验的就不是"在跑"，而是"失联"了。

    这里登记一条**不结束**的委派（`finished` 留空）——它就一直"在跑"。
    """
    from time import monotonic

    from apcore.subagents import registry as subagent_registry

    entry = subagent_registry.Dispatch(
        parent=conversation_id, thread=thread, call=call, role=role,
        task=task_id, objective=objective, started=monotonic(),
    )
    with subagent_registry._lock:
        subagent_registry._calls[(conversation_id, call)] = entry
        subagent_registry._sessions[(conversation_id, thread)] = entry


def seed_progress_conversation(identity, project, folder: Path) -> str:
    """备好一条**报过清单、派过子任务**的会话（契约 v42 第四十二节）。

    界面要能看见两样东西：

    - **Agent 自己列的待办清单**：三条，三种状态各一条
      （已完成／进行中／待办）——条目要能一条条换状态；
    - **派出去的子任务**：角色、目标、结论、状态都读得出。

    待办清单是真的走过一遍工具那条路写的（``apcore.todos.set_items``），
    子任务回执是会话里真实发生过的委派动作——不是界面上摆出来的假数据。
    """
    import json

    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langgraph.checkpoint.base import empty_checkpoint

    from apcore import projects, todos
    from apcore.checkpoint.store import get_store

    conversation = projects.create_conversation(
        project_id=project.id, owner=identity.principal, title="进度会话",
        client_request_id="seed-conv-progress", tenant_id="smoke")
    conversation_id = conversation["conversation_id"]
    receipt = json.dumps({
        "task_id": "T1",
        "role": "coder",
        "status": "done",
        "summary": "把核对那一段改完了，改了 核对结论.md",
        "evidence": ["核对结论.md:12"],
        "open_issues": [],
        "artifacts": ["核对结论.md"],
        "tokens_used": 1200,
        "sub_thread": "sub-progress-T1",
    }, ensure_ascii=False)
    # 同一轮里**已经收工**的第二个子 Agent（契约 v65 第六十四节）：
    # 收工了的子 Agent 不该再停在用户输入框左上角。
    receipt2 = json.dumps({
        "task_id": "T3",
        "role": "reviewer",
        "status": "done",
        "summary": "复核完了，改了 复核意见.md",
        "evidence": ["复核意见.md:5"],
        "open_issues": [],
        "artifacts": ["复核意见.md"],
        "tokens_used": 800,
        "sub_thread": "sub-progress-T3",
    }, ensure_ascii=False)
    messages = [
        HumanMessage(content="把清单核一遍，顺手把结论写出来。"),
        AIMessage(content="我先把清单列出来。", tool_calls=[
            {"name": "delegate_task", "id": "call-seed-delegate",
             "args": {"role": "coder", "objective": "把核对那一段改完", "task_id": "T1"}},
        ]),
        ToolMessage(content=receipt, name="delegate_task",
                    tool_call_id="call-seed-delegate", status="success"),
        AIMessage(content="清单核完了，结论写在 核对结论.md。"),
        # **还有一个子 Agent 在跑**（契约 v63 第六十二节）：
        # 派出去没回结果的，后台说「进行中」——输入框左上角那块提示就该在。
        # 同一轮里**另一个已经收工**的子 Agent（契约 v65 第六十四节）：
        # 它不该再留在输入框左上角，只在左栏会话清单的子项里查得到。
        HumanMessage(content="再帮我看看回归跑得怎么样。"),
        AIMessage(content="我派两个去：一个跑回归，一个复核。", tool_calls=[
            {"name": "delegate_task", "id": "call-seed-delegate-2",
             "args": {"role": "tester", "objective": "把回归跑一遍", "task_id": "T2"}},
            {"name": "delegate_task", "id": "call-seed-delegate-2b",
             "args": {"role": "reviewer", "objective": "复核回归结论", "task_id": "T3"}},
        ]),
        ToolMessage(content=receipt2, name="delegate_task",
                    tool_call_id="call-seed-delegate-2b", status="success"),
    ]
    # 那个"还在跑"的子 Agent 得在**登记表**里挂着（契约 v66 第六十五节）：
    # 界面判"还在跑"看的是登记表，不看会话里那条占位回执。
    _register_live_delegate(
        conversation_id, "call-seed-delegate-2", "sub-progress-T2",
        "tester", "把回归跑一遍", "T2",
    )
    checkpoint = empty_checkpoint()
    checkpoint["channel_values"] = {"messages": messages}
    checkpoint["channel_versions"] = {"messages": "1"}
    checkpoint["versions_seen"] = {}
    checkpoint["id"] = str(uuid.uuid4())
    config = {"configurable": {"thread_id": conversation_id, "checkpoint_ns": ""}}
    store = get_store()
    store.saver.put(config, checkpoint, {}, {"messages": "1"})
    # 待办清单：走工具那条路写（落在租户自己的状态目录里）。
    todos.set_items(conversation_id, [
        {"title": "逐条核对清单", "status": "done"},
        {"title": "改核对结论那一段", "status": "doing"},
        {"title": "补一条回归", "status": "pending"},
    ])
    return conversation_id


def seed_finished_conversation(identity, project, folder: Path) -> str:
    """备好一条**子 Agent 全都干完了**的会话（契约 v63 第六十二节）。

    所有者 2026-12-20 说：「派出子Agent，会停留在用户输入框的上方，即便任务已经结束。
    用户和 One Agent 某次会话结束，子Agent 也已完成任务，就应该不继续停留在输入框上方。」

    所以这条会话是**收工后的样子**：子 Agent 派过、也干完了。
    界面要能看见两样东西：

    - **输入框上方没有那块提示**（这一轮收工了，它就该收走）；
    - **但子 Agent 的结果还在**——抽屉里「本次会话的子 Agent」列得到，点开还看得见结论。
    """
    import json

    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langgraph.checkpoint.base import empty_checkpoint

    from apcore import projects
    from apcore.checkpoint.store import get_store

    conversation = projects.create_conversation(
        project_id=project.id, owner=identity.principal, title="收工了的会话",
        client_request_id="seed-conv-finished", tenant_id="smoke")
    conversation_id = conversation["conversation_id"]
    receipt = json.dumps({
        "task_id": "T9",
        "role": "researcher",
        "status": "done",
        "summary": "查完了，结论在 调研结论.md",
        "evidence": ["调研结论.md:3"],
        "open_issues": [],
        "artifacts": ["调研结论.md"],
        "tokens_used": 900,
        "sub_thread": "sub-finished-T9",
    }, ensure_ascii=False)
    # 另一个**失联**的子 Agent（契约 v66 第六十五节）：
    # 派出去过、会话里留着占位回执，但登记表里查不到它（等于服务重启过）。
    # 这种不许再显示「进行中」——界面要说「没有回音」，别让人干等。
    lost_receipt = json.dumps({
        "task_id": "T10",
        "role": "writer",
        "status": "running",
        "summary": "已派出，后台运行中（这次后台执行在当前服务进程内；服务重启后它不会自动继续）",
        "sub_thread": "sub-finished-T10",
    }, ensure_ascii=False)
    messages = [
        HumanMessage(content="帮我查一下现状。"),
        AIMessage(content="我派一个去查。", tool_calls=[
            {"name": "delegate_task", "id": "call-seed-delegate-done",
             "args": {"role": "researcher", "objective": "把现状查清楚", "task_id": "T9"}},
        ]),
        ToolMessage(content=receipt, name="delegate_task",
                    tool_call_id="call-seed-delegate-done", status="success"),
        AIMessage(content="查完了，结论在 调研结论.md。"),
        # 派了第二个就**失联**了：会话里只有占位回执，登记表里查不到它。
        HumanMessage(content="再帮我写一份文档。"),
        AIMessage(content="我派个写手去写。", tool_calls=[
            {"name": "delegate_task", "id": "call-seed-delegate-lost",
             "args": {"role": "writer", "objective": "把结论写成文档", "task_id": "T10"}},
        ]),
        ToolMessage(content=lost_receipt, name="delegate_task",
                    tool_call_id="call-seed-delegate-lost", status="success"),
    ]
    checkpoint = empty_checkpoint()
    checkpoint["channel_values"] = {"messages": messages}
    checkpoint["channel_versions"] = {"messages": "1"}
    checkpoint["versions_seen"] = {}
    checkpoint["id"] = str(uuid.uuid4())
    config = {"configurable": {"thread_id": conversation_id, "checkpoint_ns": ""}}
    store = get_store()
    store.saver.put(config, checkpoint, {}, {"messages": "1"})
    return conversation_id


def seed_compact_conversation(identity, project, folder: Path) -> str:
    """备好一条**压过一段**的会话（契约 v44 第四十四节）。

    界面要能看见两样东西：

    - **这段已经压过**：压缩状态摆在那儿（省了多少、是不是手动）；
    - **压过了也能再压**：有新的内容就压得动，没有就照实说"已经压过了"。

    这条会话是**真压过一次**的（走 `apcore.compaction` 那条路），
    不是界面上摆出来的假数据。

    挂在**能批的人**名下：手动压缩只有会话所有者能按（与"改名"同一条纪律），
    而界面验收走到这一段时用的正是这个身份。
    """
    from langchain_core.messages import AIMessage, HumanMessage

    from apcore import compaction, projects
    from apcore.graph import build_graph

    conversation = projects.create_conversation(
        project_id=project.id, owner=identity.principal, title="压过的会话",
        client_request_id="seed-conv-compact", tenant_id="smoke")
    conversation_id = conversation["conversation_id"]
    messages: list = []
    for index in range(24):
        messages.append(HumanMessage(
            content=f"第 {index} 段：请看 核对结论.md 第 {index + 3} 行是怎么写的。"))
        messages.append(AIMessage(
            content=f"第 {index} 段回复：第 {index + 3} 行说的是同一件事，我按它核对了。"))
    app = build_graph(thread_id=conversation_id, tools_enabled=False)
    app.update_state(
        {"configurable": {"thread_id": conversation_id}},
        {"messages": messages, "task": "把核对结论核一遍", "done": True},
        as_node="compress",
    )
    outcome = compaction.compact_thread(conversation_id)
    if not outcome.ok:
        raise RuntimeError(f"压缩证据没备好：{outcome.detail}")
    return conversation_id


def seed(home: Path, scopes: tuple[str, ...]) -> None:
    """备好可见数据：一个绑了目录的项目、一份已登记资料、两条任务事实、一条经验候选。

    都不经过模型，也不写入真实客户数据；目录与资料都在临时目录里，
    进程结束即销毁。
    """
    from apcore import projects
    from apcore.tenancy import Identity

    folder = seed_files(home)
    identity = Identity(tenant_id="smoke", principal="smoke-user", scopes=tuple(scopes))
    with tenancy.tenant_scope("smoke"):
        project = projects.create_project(name="带目录项目", root=str(folder), tenant_id="smoke",
                                          owner="smoke-user", client_request_id="seed-project")
        seed_upload(identity)
        # 会话文件树的证据：一条**碰过文件**的会话（上传的／读过的／写过的）。
        # 挂在**带目录**项目上：后台据此把路径换算成项目内相对路径。
        seed_file_tree_conversation(identity, project, folder)
        task_id, run_id, check_task_id, check_run_id = seed_task_facts(identity, project.id)
        seed_candidate(identity, task_id, run_id, check_task_id, check_run_id)
        seed_decision_task(identity)
        # 待批会话挂在**带"人批准"权限**的主体名下：项目与可见性都按创建者隔离，
        # 客户身份看不见这一条，所以这条证据由能批的人来走。
        approver = Identity(tenant_id="smoke", principal="smoke-admin", scopes=tuple(contract.SCOPES))
        approval_project = projects.create_project(
            name="待批验收项目", root="", tenant_id="smoke", owner=approver.principal,
            allow_unbound=True, client_request_id="seed-project-approval")
        seed_pending_approval_conversation(approver, approval_project)
        # 改文件前给 diff 预览的证据：一条**改文件前停着**的会话。
        # 挂在**带目录**项目上——差异要拿盘上现有的内容当"旧"才算得出来。
        seed_write_diff_conversation(approver, project, folder)
        # 提问卡片的证据：一条一次问好几件事的会话。
        seed_question_conversation(approver, approval_project)
        # 右侧预览面板的证据：一条正文里放着落盘路径与公开网址的会话。
        seed_preview_conversation(approver, approval_project, folder)
        # 「正在做什么」实时块的证据：一条正在做、正文还没出来的会话。
        seed_running_conversation(approver, approval_project)
        # 待办清单与子任务可见的证据：一条**报过清单、派过子任务**的会话。
        seed_progress_conversation(identity, project, folder)
        # 子 Agent **全都干完**的会话（契约 v63 第六十二节）：
        # 输入框上方那块提示要收走，结果仍要查得到。
        seed_finished_conversation(identity, project, folder)
        # 手动压缩的证据：一条**真压过一次**的会话（契约 v44 第四十四节）。
        # 挂在**能批的人**名下——手动压缩只有会话所有者能按。
        seed_compact_conversation(approver, project, folder)


class SlowMarkerMiddleware:
    """把带标记的那条请求**故意拖慢几秒**（只给界面验收用）。

    目的：证明"主人按下发送，自己那句话立刻上屏"——
    后台还在等、还没回话的时候，界面上已经有那句话了（说明那是界面自己先摆的，
    不是等后台转回来才出现的）。

    没有这个拖慢，界面与后台都快，"立刻"就分不出来。
    """

    MARKER = "SLOW_ECHO_PROBE"
    DELAY_SECONDS = 3.0

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        body = b""
        while True:
            message = await receive()
            if message.get("type") == "http.disconnect":
                return
            body += message.get("body", b"")
            if not message.get("more_body", False):
                break
        if self.MARKER.encode() in body:
            await asyncio.sleep(self.DELAY_SECONDS)
        pending = [body]

        async def replay():
            """把刚才读出来的请求体还给应用。

            **注意**：只能还一次。第二次往后必须**继续等真正的 receive()**——
            一旦回一句 "http.disconnect"，Starlette 的流式响应会以为客户端
            断线，**当场把事件流掐掉**（SSE 一条都推不出去，界面就一直
            停在"正在生成"）。
            """
            if pending:
                return {"type": "http.request", "body": pending.pop(), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


def build_control_app(tokens: tuple[TokenSpec, ...], revoked: set[str]) -> Starlette:
    """给一次性后台加一个**仅本机**的吊销入口：把某个令牌从租户里摘掉。

    这不是产品接口，只是让界面验收能在运行中真实地让一个令牌失效
    （客户端随后必然收到 401），从而验证"令牌失效后界面清空旧数据"。
    真正的产品路径是管理员吊销令牌；这里用同样的服务端事实（令牌匹配不上即 401）。
    """
    known = {token.env for token in tokens}

    async def revoke_token(request):
        body = await request.json()
        env = str(body.get("env", ""))
        if env not in known:
            return JSONResponse({"error": "unknown token env"}, status_code=404)
        revoked.add(env)
        return JSONResponse({"revoked": env})

    async def health(request):  # noqa: ARG001
        return JSONResponse({"ok": True, "revoked": sorted(revoked)})

    return Starlette(routes=[Route("/_smoke/revoke-token", revoke_token, methods=["POST"]),
                             Route("/_smoke/health", health, methods=["GET"]),
                             Mount("/", app=SlowMarkerMiddleware(app))])


def main() -> None:
    os.environ["ONE_AGENT_SMOKE_TOKEN"] = "one-agent-ui-smoke-only"
    # 第二个本地身份：**带"人批准"权限**。知识发布与撤回按设计必须由人批准并留档，
    # 客户侧主体驱动不了（服务端直接拒），因此这条窗口证据要换一个身份来跑。
    os.environ["ONE_AGENT_SMOKE_APPROVER_TOKEN"] = "one-agent-ui-smoke-approver"
    # 第三个本地身份：**会被吊销的那一个**。主体与 smoke-user 相同（因此看得到同样的数据），
    # 但令牌一旦被摘掉，服务端就一定回 401——用来验证"令牌失效后界面清空旧数据"。
    os.environ["ONE_AGENT_SMOKE_EXPIRING_TOKEN"] = "one-agent-ui-smoke-expiring"
    revoked: set[str] = set()
    with tempfile.TemporaryDirectory(prefix="one-agent-workbench-smoke-") as temporary:
        home = Path(temporary)
        scopes = (contract.SCOPE_READ, contract.SCOPE_RUN)
        approver_scopes = tuple(contract.SCOPES)
        tokens = (TokenSpec(env="ONE_AGENT_SMOKE_TOKEN", principal="smoke-user", scopes=scopes),
                  TokenSpec(env="ONE_AGENT_SMOKE_APPROVER_TOKEN", principal="smoke-admin",
                            scopes=approver_scopes),
                  TokenSpec(env="ONE_AGENT_SMOKE_EXPIRING_TOKEN", principal="smoke-user",
                            scopes=scopes))
        tenant = Tenant(id="smoke", home=home / "tenant", scopes=scopes, tokens=tokens,
                        auth_required=True,
                        default_authorization=DefaultAuthorization(
                            preauth_id="PA-01", model_key="m27", dry=True))

        def load_tenants() -> dict[str, Tenant]:
            live = tuple(token for token in tokens if token.env not in revoked)
            return {"smoke": dataclasses.replace(tenant, tokens=live)}

        tenancy.load_tenants = load_tenants
        os.environ["AP_HOME"] = str(home / "ap")
        # 租户默认执行授权：客户安全的"启动"入口只认这一份。
        # 演练开关打开（dry=True）——放行后走离线演练计划，不发真实模型请求。
        grant = preauth.register(scope=["model.*"], expires_at="2099-01-01",
                                 source="一次性后台默认授权", max_calls=200,
                                 granted_by="smoke-admin", tenant_id="smoke")
        assert grant.id == "PA-01", grant.id
        seed(home, scopes)
        uvicorn.run(build_control_app(tokens, revoked), host="127.0.0.1",
                    port=int(os.environ.get("ONE_AGENT_SMOKE_PORT", "8765")), log_level="warning")


if __name__ == "__main__":
    main()
