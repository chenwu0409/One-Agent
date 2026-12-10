"""Disposable loopback backend for Electron UI smoke checks; no model calls."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from apcore import contract, tenancy  # noqa: E402
from apcore.api import app  # noqa: E402
from apcore.tenancy import Tenant, TokenSpec  # noqa: E402


def seed_files(home: Path) -> Path:
    """备好一个绑了目录的项目：里面有一个可改写的文件、一份可交付的报告。"""
    folder = home / "带目录项目"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "清单.txt").write_text("原始内容\n", encoding="utf-8")
    (folder / "验收报告.md").write_text("# 验收报告\n\n本轮已完成核对。\n", encoding="utf-8")
    return folder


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
        task_id, run_id, check_task_id, check_run_id = seed_task_facts(identity, project.id)
        seed_candidate(identity, task_id, run_id, check_task_id, check_run_id)


def main() -> None:
    os.environ["ONE_AGENT_SMOKE_TOKEN"] = "one-agent-ui-smoke-only"
    # 第二个本地身份：**带"人批准"权限**。知识发布与撤回按设计必须由人批准并留档，
    # 客户侧主体驱动不了（服务端直接拒），因此这条窗口证据要换一个身份来跑。
    os.environ["ONE_AGENT_SMOKE_APPROVER_TOKEN"] = "one-agent-ui-smoke-approver"
    with tempfile.TemporaryDirectory(prefix="one-agent-workbench-smoke-") as temporary:
        home = Path(temporary)
        scopes = (contract.SCOPE_READ, contract.SCOPE_RUN)
        approver_scopes = tuple(contract.SCOPES)
        tenant = Tenant(id="smoke", home=home / "tenant", scopes=scopes,
                        tokens=(TokenSpec(env="ONE_AGENT_SMOKE_TOKEN", principal="smoke-user", scopes=scopes),
                                TokenSpec(env="ONE_AGENT_SMOKE_APPROVER_TOKEN", principal="smoke-admin",
                                          scopes=approver_scopes)),
                        auth_required=True)
        tenancy.load_tenants = lambda: {"smoke": tenant}
        os.environ["AP_HOME"] = str(home / "ap")
        seed(home, scopes)
        uvicorn.run(app, host="127.0.0.1",
                    port=int(os.environ.get("ONE_AGENT_SMOKE_PORT", "8765")), log_level="warning")


if __name__ == "__main__":
    main()
