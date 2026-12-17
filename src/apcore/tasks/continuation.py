"""One persistent owner for the next domain operation, using existing execution controls."""
from datetime import timedelta
import json
from pathlib import Path
from uuid import uuid4

from .. import budget, cancel, preauth, projects
from ..capabilities import default_registry
from ..settings import get_settings
from .models import ExecutionConfig, Run, RunStatus, Task
from .store import Conflict, NotFound, TaskStore
from .continuation_models import TaskContinuation, CreateContinuationRequest, ContinuationCommand, relative_path


SUPPORTED = {"read_file@v1", "write_file@v1", "read_file_chunk@v1", "summarize_sales_csv@v1"}

#: 离线演练的计划写的是它自己的占位文件（one-agent-dry-plan-*.txt）。
#: 演练不是真交付，占位文件不按"允许写哪些文件"卡——真跑的时候照旧卡。
REHEARSAL_PREFIX = "one-agent-dry-plan-"


def _within_scope(item, tool: str, path: str) -> bool:
    """这次文件操作在不在推进配置允许的范围内。

    **读回自己写出的产物算在范围内**（契约 v30 第 30.1 节）：
    计划里很常见的一步是"写完再读回来核对"。如果产物本身不在可读范围里，
    整件事就会停在"等你处理"——而这一类卡住**本来不需要人做任何决定**，
    人点一下"恢复"也只会再撞同一堵墙。
    读的范围因此包含"这次被允许写的那些文件"：不扩大任何文件的可写面。

    """
    if tool == "write_file":
        allowed = item.policy.write_paths
    else:
        allowed = tuple(item.policy.read_paths) + tuple(item.policy.write_paths)
    if path in allowed:
        return True
    return bool(item.policy.dry and path.startswith(REHEARSAL_PREFIX))


def _context(store):
    if store.path != get_settings().task_db_path.resolve():
        raise ValueError("continuation store is outside current tenant context")


def _put(store, conn, item):
    conn.execute("INSERT INTO records VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                 (item.continuation_id, "TaskContinuation", item.task_id, item.model_dump_json()))
    conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                 (item.task_id,item.continuation_id,"continuation."+item.reason_code,item.updated_at.isoformat()))


def _update(store, conn, item, **changes):
    if all(getattr(item,key) == value for key,value in changes.items()):
        return item
    updated = TaskContinuation.model_validate({**item.model_dump(), **changes,
        "version":item.version+1,"updated_at":store._now()})
    _put(store,conn,updated)
    return updated


def get_continuation(store, identity):
    _context(store)
    with store._connection() as conn:
        return store._get(conn,identity,TaskContinuation)


def list_continuations(store, task_id):
    _context(store)
    with store._connection() as conn:
        store._get(conn,task_id,Task)
        return tuple(TaskContinuation.model_validate_json(r[0]) for r in conn.execute(
            "SELECT data FROM records WHERE kind='TaskContinuation' AND task_id=? ORDER BY rowid DESC LIMIT 50",(task_id,)))


def _guard(store,item):
    try:return _guard_facts(store,item)
    except NotFound:return "owned_work_unavailable"
    except (Conflict,ValueError,OSError):return "continuation_control_unavailable"


def _guard_facts(store, item):
    task = store.get_task(item.task_id)
    if task.current_revision_id != item.revision_id:
        return "requirements_changed"
    from .change_impact import unresolved_actions
    with store._connection() as conn:
        if unresolved_actions(conn,item.task_id,item.revision_id):return "prior_revision_actions_unresolved"
    if cancel.stop_requested(item.task_id):
        return "stop_requested"
    project = projects.get_project(item.project_id)
    if project is None:
        return "project_unavailable"
    from ..workbench.artifacts import workspace_state

    state = workspace_state(project)
    if state is None:
        return "project_unavailable"
    root = state.path
    if not state.degraded and root.resolve() != Path(item.workspace).resolve():
        # 项目目录还在、只是换了位置 → 这属于"前提变了"，要人重新确认。
        # 但如果项目登记的目录**已经不在盘上**（`degraded`），那不是人的决定问题，
        # 是环境问题：产物落回默认目录照常做（所有者 2026-12-17 裁决二：不卡住）。
        return "project_workspace_changed"
    from .ownership import owned_work
    with store._connection() as conn:
        owned_runs,owned_jobs=owned_work(conn,item)
        for row in conn.execute("SELECT data FROM records WHERE kind='Run' AND task_id=?",(item.task_id,)):
            other=Run.model_validate_json(row[0])
            if other.revision_id==item.revision_id and other.run_id not in owned_runs and other.status not in {RunStatus.ENDED,RunStatus.FAILED,RunStatus.STOPPED}:
                return "task_has_unowned_work"
        for job_id,raw in conn.execute("SELECT job_id,data FROM planning_jobs WHERE task_id=?",(item.task_id,)):
            if job_id not in owned_jobs and json.loads(raw).get("revision_id")==item.revision_id and json.loads(raw)["status"]=="running":
                return "task_has_unowned_work"
    with store._connection() as conn:
        for kind,owned,terminal in (("ReviewAutomation",item.review_automation_id,{"stopped"}),
                                    ("RepairCycle",item.repair_cycle_id,{"canceled","verified"})):
            for other_id,raw in conn.execute("SELECT id,data FROM records WHERE kind=? AND task_id=?",(kind,item.task_id)):
                data=json.loads(raw)
                if data.get("revision_id")==item.revision_id and other_id!=owned and data.get("status") not in terminal:
                    return "task_has_unowned_work"
    with store._connection() as conn:
        review_ids=set()
        if item.review_automation_id:
            from ..verification.automation_models import ReviewAutomation
            review_ids=set(store._get(conn,item.review_automation_id,ReviewAutomation).owned_job_ids)
        for kind in ("ReviewJob","CodeCheckJob"):
            for identity,raw in conn.execute("SELECT id,data FROM records WHERE kind=? AND task_id=?",(kind,item.task_id)):
                data=json.loads(raw)
                if data.get("revision_id")!=item.revision_id:
                    continue
                owned=(kind=="ReviewJob" and identity in review_ids and data.get("automation_id")==item.review_automation_id) or (
                    kind=="CodeCheckJob" and identity in item.code_check_job_ids and data.get("continuation_id")==item.continuation_id)
                unresolved=data.get("status") in {"queued","running","unknown"} or (
                    kind=="ReviewJob" and data.get("status")=="reviewed" and data.get("verdict") not in {"passed","failed"})
                if not owned and unresolved:
                    return "task_has_unowned_work"
    from ..verification.check_dispatch import validate_binding
    for binding in item.effective_policy().code_checks:
        if (binding.scope.task_id,binding.scope.revision_id,binding.scope.project_id)!=(item.task_id,item.revision_id,item.project_id):
            return "code_check_binding_scope_changed"
        try:validate_binding(store,binding)
        except (Conflict,ValueError,OSError):return "code_check_binding_unavailable"
    review=item.effective_policy().review
    if review is not None:
        approval=preauth.get(review.preauth_id)
        if approval is None or not approval.active or not any(preauth.scope_matches(scope,"model."+review.model_key) for scope in approval.scope):
            return "review_authorization_unavailable"
    revision = store.get_revision(item.revision_id)
    if set(item.policy.source_ids) != {s.source_id for s in revision.source_refs}:
        return "source_disclosure_mismatch"
    if not revision.required_checks:
        return "verification_methods_missing"
    if item.policy.editable_context_paths:
        for identity in owned_runs:
            problem=store.get_run(identity).problem
            if problem is not None and problem.code=="write_version_changed":return "write_version_changed"
    if item.context_snapshot_id:
        from .planning_context import load_context
        try:
            load_context(store,item)
        except (Conflict,ValueError,OSError):
            return "planning_context_stale"
    for ref in (item.effective_policy().planning_grant_ref,item.effective_policy().execution_grant_ref):
        grant = preauth.get(ref)
        if grant is None or not grant.active:
            return "authorization_unavailable"
    grant = preauth.get(item.effective_policy().planning_grant_ref)
    if not any(preauth.scope_matches(scope,"model."+item.policy.planning_model_key) for scope in grant.scope):
        return "planning_authorization_mismatch"
    if not budget.check(item.task_id).get("allowed"):
        return "task_budget_exhausted"
    return None


def create_continuation(store, task_id, request: CreateContinuationRequest, *, actor):
    _context(store)
    if not actor.strip():
        raise ValueError("authenticated actor required")
    payload = request.model_dump_json(exclude={"client_request_id"})
    operation = "continuation.create:"+task_id
    with store._connection() as conn:
        replay=store._replay(conn,operation,request.client_request_id,payload,TaskContinuation)
    if replay is not None:
        return replay
    from ..models import get_spec
    try:
        get_spec(request.policy.planning_model_key)
    except KeyError as exc:
        raise ValueError("continuation model is not registered") from exc
    if not set(request.policy.allowed_capabilities) <= (SUPPORTED & default_registry().keys()):
        raise ValueError("unsupported continuation capability")
    task = store.get_task(task_id)
    from ..verification.check_dispatch import validate_binding
    for binding in request.policy.code_checks:
        if (binding.scope.task_id,binding.scope.revision_id,binding.scope.project_id)!=(task_id,request.expected_revision_id,task.project_id):
            raise ValueError("code check binding belongs to different task scope")
        validate_binding(store,binding)
    project = projects.get_project(task.project_id) if task.project_id else None
    if project is None:
        raise Conflict("project_directory_unavailable")
    # 任务的工作目录＝产物落点：绑了目录用项目目录，没绑目录用用户目录下的
    # 默认产物目录（按项目区分）。项目登记的目录已经不在盘上时**也落默认目录**
    # 并照常推进（所有者 2026-12-17 裁决二：没绑目录不卡住），
    # 但绝不退到程序当前所在目录（2026-12-16 口径）。
    from ..workbench.artifacts import workspace_for

    workspace = workspace_for(project)
    if not workspace:
        raise Conflict("project_directory_unavailable")
    with store._connection(write=True) as conn:
        replay = store._replay(conn,operation,request.client_request_id,payload,TaskContinuation)
        if replay is not None:
            return replay
        task = store._get(conn,task_id,Task)
        if task.current_revision_id != request.expected_revision_id:
            raise Conflict("continuation requirements changed")
        rows = conn.execute("SELECT data FROM records WHERE kind='TaskContinuation' AND task_id=?",(task_id,)).fetchall()
        for row in rows:
            old = TaskContinuation.model_validate_json(row[0])
            if old.revision_id == request.expected_revision_id and old.policy.dry == request.policy.dry:
                if old.policy != request.policy:
                    raise Conflict("revision already has a different continuation configuration")
                store._remember(conn,operation,request.client_request_id,payload,old)
                return old
        now=store._now()
        item=TaskContinuation(continuation_id=uuid4().hex,task_id=task_id,revision_id=task.current_revision_id,
            project_id=project.id,workspace=str(Path(workspace).resolve()),actor=actor,created_at=now,updated_at=now,
            version=1,policy=request.policy,enabled=False,disposition="active",reason_code="configured")
        from .planning_context import context_sources
        context_sources(store,item)  # Validate disclosure against the immutable method; no file read.
        _put(store,conn,item)
        store._remember(conn,operation,request.client_request_id,payload,item)
        return item


def _command(store, identity, request, operation, update, *, return_replay=False):
    _context(store)
    payload=request.model_dump_json(exclude={"client_request_id"})
    with store._connection(write=True) as conn:
        replay=store._replay(conn,operation+identity,request.client_request_id,payload,TaskContinuation)
        if replay is not None:
            return (replay,True) if return_replay else replay
        item=store._get(conn,identity,TaskContinuation)
        if item.version != request.expected_version:
            raise Conflict("continuation version changed")
        result=update(conn,item)
        store._remember(conn,operation+identity,request.client_request_id,payload,result)
        return (result,False) if return_replay else result


def enable_continuation(store, identity, request: ContinuationCommand):
    def update(conn,item):
        if item.disposition != "active":
            raise Conflict("enable cannot reset a stopped or blocked continuation")
        reason=_guard(store,item)
        if reason:
            return _update(store,conn,item,disposition="needs_decision",reason_code=reason)
        return _update(store,conn,item,enabled=True,enabled_at=item.enabled_at or store._now(),reason_code="enabled")
    return _command(store,identity,request,"continuation.enable:",update)


def stop_continuation(store, identity, request: ContinuationCommand):
    def update(conn,item):
        if item.disposition in {"closed","stopped"}:
            return item
        # Marking the owner is atomic; actual entry gates consult this marker.
        if item.code_check_job_ids:
            from ..verification.code_jobs import _stop_code_job
            for job_id in item.code_check_job_ids:_stop_code_job(store,conn,job_id)
        if item.repair_cycle_id:
            from .repair import _stop_cycle
            _stop_cycle(store,conn,item.repair_cycle_id)
        if item.review_automation_id:
            from ..verification.automation import _stop_automation
            _stop_automation(store,conn,item.review_automation_id)
        from .planning_jobs import _get as get_job, _event
        if item.planning_job_id:
            job=get_job(conn,item.planning_job_id)
            if job.status == "running":
                job=job.model_copy(update={"status":"canceled","detail":"owner_stopped","finished_at":store._now()})
                conn.execute("UPDATE planning_jobs SET data=? WHERE job_id=?",(job.model_dump_json(),job.job_id))
                _event(store,conn,job,"planning.canceled")
        for run_id in (*item.context_run_ids,*((item.run_id,) if item.run_id else ())):
            run=store._get(conn,run_id,Run)
            if run.status not in {RunStatus.ENDED,RunStatus.FAILED,RunStatus.STOPPED}:
                store._put(conn,run.model_copy(update={"status":RunStatus.STOPPED,"version":run.version+1}),"run.stopped")
        return _update(store,conn,item,enabled=False,disposition="stopped",reason_code="stop_requested",
                       lease_owner=None,lease_expires_at=None)
    return _command(store,identity,request,"continuation.stop:",update)


def assert_owned_dispatch(store, kind, identity, *, tool=None, args=None, preauth_id=None, conn=None, observation=False):
    """Gate original public entry points too; no new owner means no legacy behavior change."""
    def check(connection):
        from .ownership import find_owner,owned_work
        item=find_owner(store,kind,identity,conn=connection)
        if item is None:return
        if observation:
            if kind!="planning" or not item.enabled or item.disposition not in {"active","needs_decision"}:
                raise Conflict("planning_parent_does_not_allow_factual_admission")
            project=projects.get_project(item.project_id)
            from ..workbench.artifacts import workspace_state
            state=workspace_state(project)
            root=state.path if state is not None else None
            if (store._get(connection,item.task_id,Task).current_revision_id!=item.revision_id or
                    cancel.stop_requested(item.task_id) or root is None or
                    (not state.degraded and root.resolve()!=Path(item.workspace).resolve())):
                raise Conflict("planning_observation_scope_changed")
        else:
            if not item.enabled or item.disposition != "active":
                raise Conflict("continuation is stopped or requires a decision")
            reason=_guard(store,item)
            if reason:raise Conflict(reason)
        if kind=="planning":
            configs=[TaskContinuation.model_validate_json(r[0]) for r in connection.execute(
                "SELECT data FROM records WHERE kind='TaskContinuation' AND task_id=?",(item.task_id,))]
            from .planning_jobs import _get as get_job
            jobs={}
            for config in configs:
                for job_id in owned_work(connection,config)[1]:
                    job=get_job(connection,job_id)
                    if (job.task_id,job.revision_id,job.model_key)!=(config.task_id,config.revision_id,config.policy.planning_model_key):
                        raise Conflict("planning_authorization_scope_changed")
                    decisions={entry.decision_id:entry for entry in config.resume_decisions}
                    for ref in job.authorization_decision_ids:
                        entry=decisions.get(ref)
                        if entry is None or job_id not in entry.rebound_planning_job_ids or entry.grants.planning_grant_ref is None:
                            raise Conflict("planning_authorization_history_unavailable")
                    if job.authorization_decision_ids and job.preauth_id!=decisions[job.authorization_decision_ids[-1]].grants.planning_grant_ref:
                        raise Conflict("planning_authorization_scope_changed")
                    jobs[job_id]=job
            used=sum(job.dispatch_claimed for job in jobs.values())
            job=jobs[identity]
            if job.status=="running" and job.preauth_id!=item.effective_policy().planning_grant_ref:
                raise Conflict("planning_authorization_scope_changed")
            ceiling=min(config.policy.max_plan_generations for config in configs)
            if used>ceiling or (not job.dispatch_claimed and used>=ceiling):
                raise Conflict("planning_generation_limit")
        if tool is not None:
            if tool+"@v1" not in item.policy.allowed_capabilities:
                raise Conflict("continuation capability is outside approved scope")
            if preauth_id != item.effective_policy().execution_grant_ref:
                raise Conflict("continuation execution grant changed")
            path=relative_path(args.get("path", ""))
            if not _within_scope(item, tool, path):
                raise Conflict("continuation file is outside approved scope")
    if conn is not None:
        return check(conn)
    with store._connection() as connection:
        return check(connection)


def _validate_plan(item, plan):
    from .planning import LiteralInput
    for step in plan.steps:
        if step.capability+"@"+step.capability_version not in item.policy.allowed_capabilities:
            raise Conflict("plan_capability_scope_changed")
        binding=step.inputs.get("path")
        if not isinstance(binding,LiteralInput) or not isinstance(binding.value,str):
            raise Conflict("dynamic_file_path_requires_decision")
        path=relative_path(binding.value)
        if not _within_scope(item, step.capability, path):
            raise Conflict("plan_file_scope_changed")


def _stage(store, item, *, owner, model_factory=None):
    from .planning_jobs import _create_job, get_job, run_job
    from .api_models import CreatePlanningJobRequest
    if item.repair_cycle_id is not None:
        return _repair_stage(store,item,owner=owner,model_factory=model_factory)
    if item.policy.context_strategy=="fixed" and (item.policy.context_paths or item.policy.csv_context_criterion_ids or item.policy.editable_context_paths) and not item.context_snapshot_id:
        from .planning_context import advance_context
        return advance_context(store,item,owner=owner)
    if item.planning_job_id is None:
        with store._connection(write=True) as conn:
            current=store._get(conn,item.continuation_id,TaskContinuation)
            _fence(store,current,item)
            ticket,_=_create_job(store,conn,item.task_id,CreatePlanningJobRequest(
                client_request_id="continuation:"+item.continuation_id,expected_revision_id=item.revision_id,
                model_key=item.policy.planning_model_key,preauth_id=item.effective_policy().planning_grant_ref,dry=item.policy.dry),continuation_id=item.continuation_id)
            _update(store,conn,current,planning_job_id=ticket.job_id,reason_code="planning_configured",
                **({"planning_job_ids":(*current.planning_job_ids,ticket.job_id)} if item.policy.context_strategy=="on_demand" else {}))
        return {}
    job=get_job(store,item.planning_job_id)
    if job.status=="needs_context":
        from .planning_context_requests import advance_requested_context
        return advance_requested_context(store,item,job,owner=owner)
    if job.status=="running":
        from ..models import get_spec
        try:
            get_spec(item.policy.planning_model_key)
        except KeyError:
            return {"disposition":"needs_decision","reason_code":"planning_model_unavailable"}
        assert_owned_dispatch(store,"planning",job.job_id)
        updated=run_job(store,job.job_id,model_factory=model_factory)
        if updated.status=="running":
            return {"disposition":"needs_decision","reason_code":
                "planning_result_pending" if updated.dispatch_claimed else "planning_not_dispatched"}
        if updated.status=="needs_context":return {"reason_code":"planning_context_requested"}
        if updated.status!="proposed":
            return {"disposition":"needs_decision","reason_code":updated.detail if updated.detail.startswith(("context_request_","editable_")) else "planning_unavailable"}
        return {"reason_code":"planning_observed"}
    if job.status!="proposed":
        return {"disposition":"needs_decision","reason_code":"planning_unavailable"}
    if item.run_id is None:
        plan=store.get_plan(job.plan_id)
        _validate_plan(item,plan)
        with store._connection(write=True) as conn:
            current=store._get(conn,item.continuation_id,TaskContinuation)
            _fence(store,current,item)
            run=store._create_run(conn,item.task_id,item.revision_id,"plan-v1",
                                 client_request_id="continuation:"+item.continuation_id,plan_id=plan.plan_id,continuation_id=item.continuation_id)
            store._configure_run(conn,run.run_id,ExecutionConfig(model_key="none",preauth_id=item.effective_policy().execution_grant_ref,
                workspace=item.workspace,dry=item.policy.dry,tool_names=tuple(sorted({s.capability for s in plan.steps}))))
            _update(store,conn,current,run_id=run.run_id,reason_code="execution_configured")
        return {}
    run=store.get_run(item.run_id)
    if run.status!=RunStatus.ENDED:
        from .supervision import supervise_once
        observed=supervise_once(store,run.run_id,owner=owner)
        if observed.decision in {"replan","needs_decision","stopped","unsupported","reconcile"}:
            return {"disposition":"needs_decision","reason_code":observed.reason_code}
        return {"reason_code":"execution_observed"}
    from .continuation_checks import advance_checks
    progress=advance_checks(store,item,run,model_factory=model_factory)
    if progress.status=="pending":
        return {"reason_code":progress.reason_code}
    if progress.status=="needs_decision":
        return {"disposition":"needs_decision","reason_code":progress.reason_code,
                "delivery_id":progress.verification.delivery_id if progress.verification else None}
    result=progress.verification
    if result.verdict=="passed":
        return {"enabled":False,"disposition":"closed","reason_code":"delivery_recorded","delivery_id":result.delivery_id}
    if result.verdict=="failed" and item.policy.max_repair_rounds>0:
        from .repair import _prepare_cycle,_commit_cycle,RepairCycle
        from .api_models import CreateRepairCycleRequest
        request=CreateRepairCycleRequest(client_request_id="continuation:"+item.continuation_id,
            model_key=item.policy.planning_model_key,planning_preauth_id=item.effective_policy().planning_grant_ref,dry=item.policy.dry)
        source,policy=_prepare_cycle(store,run.run_id,request,continuation_id=item.continuation_id)
        with store._connection(write=True) as conn:
            current=store._get(conn,item.continuation_id,TaskContinuation)
            _fence(store,current,item)
            ticket=_commit_cycle(store,conn,run.run_id,request,source,policy,continuation_id=item.continuation_id)
            cycle=store._get(conn,ticket.cycle_id,RepairCycle)
            if cycle.continuation_id!=item.continuation_id:
                raise Conflict("repair continuation ownership changed")
            _update(store,conn,current,repair_cycle_id=ticket.cycle_id,delivery_id=result.delivery_id,reason_code="repair_configured")
        return {}
    return {"disposition":"needs_decision","reason_code":"independent_verification_required","delivery_id":result.delivery_id}


def _repair_stage(store,item,*,owner,model_factory=None):
    from .repair import get_cycle,advance_cycle
    from .continuation_checks import advance_checks
    cycle=get_cycle(store,item.repair_cycle_id)
    if cycle.status=="needs_decision" and cycle.reason_code=="execution_requires_decision" and item.resume_decisions and item.resume_decisions[-1].resumed_repair_cycle_id==cycle.cycle_id:
        run=store.get_run(cycle.current_run_id)
        if run.status!=RunStatus.ENDED:
            from .supervision import supervise_once
            observed=supervise_once(store,run.run_id,owner=owner)
            if observed.decision in {"needs_decision","replan","stopped","unsupported","reconcile"}:
                return {"disposition":"needs_decision","reason_code":observed.reason_code}
            return {"reason_code":"repair_recovery_observed"}
        from .repair import resume_cycle
        from .api_models import ResumeRepairCycleRequest
        resume_cycle(store,cycle.cycle_id,ResumeRepairCycleRequest(client_request_id="parent-decision:"+item.resume_decisions[-1].decision_id,expected_version=cycle.version))
        return {"reason_code":"repair_resumed_after_decision"}
    if cycle.status=="needs_decision" and cycle.reason_code=="verification_unavailable":
        run=store.get_run(cycle.current_run_id)
        if run.status!=RunStatus.ENDED or (item.effective_policy().review is None and not item.effective_policy().code_checks):
            return {"disposition":"needs_decision","reason_code":cycle.reason_code}
        progress=advance_checks(store,item,run,model_factory=model_factory)
        if progress.status=="needs_decision":
            return {"disposition":"needs_decision","reason_code":progress.reason_code}
        if progress.status=="recorded" and progress.verification.verdict in {"passed","failed"}:
            from .repair import resume_cycle
            from .api_models import ResumeRepairCycleRequest
            current=get_cycle(store,cycle.cycle_id)
            if current.status=="needs_decision":
                resume_cycle(store,current.cycle_id,ResumeRepairCycleRequest(
                    client_request_id="continuation-check:"+progress.verification.verification_id,expected_version=current.version))
        # Reuse the original Cycle's known-verification resumption, without another call.
        return {"reason_code":"repair_verification_observed"}
    if cycle.status not in {"verified","needs_decision","canceled"}:
        cycle=advance_cycle(store,cycle.cycle_id,owner=owner,model_factory=model_factory)
    if cycle.status=="verified":
        from ..verification.automatic import verify_predefined_delivery
        actual=verify_predefined_delivery(store,cycle.current_run_id)
        if actual.status=="recorded" and actual.verdict=="passed":
            return {"enabled":False,"disposition":"closed","reason_code":"delivery_recorded","delivery_id":actual.delivery_id}
        return {"disposition":"needs_decision","reason_code":"repair_evidence_unavailable"}
    if cycle.status=="needs_decision":
        if cycle.reason_code=="verification_unavailable" and (item.effective_policy().review is not None or item.effective_policy().code_checks):
            return {"reason_code":"repair_awaiting_verification"}
        return {"disposition":"needs_decision","reason_code":cycle.reason_code}
    if cycle.status=="canceled":
        return {"disposition":"needs_decision","reason_code":"repair_stopped"}
    return {"reason_code":"repair_observed"}


def _fence(store, current, claimed):
    if (not current.enabled or current.disposition!="active" or current.lease_token!=claimed.lease_token
            or current.lease_owner!=claimed.lease_owner or current.lease_expires_at is None
            or current.lease_expires_at<=store._now()):
        raise Conflict("continuation lease changed")
    if store.get_task(current.task_id).current_revision_id!=current.revision_id:
        raise Conflict("continuation requirements changed")


def advance_continuation(store, identity, request: ContinuationCommand, *, owner, model_factory=None):
    if not owner.strip():
        raise ValueError("worker owner required")
    def claim(conn,item):
        if not item.enabled or item.disposition!="active":
            raise Conflict("continuation is not enabled for advancement")
        if item.lease_expires_at is not None and item.lease_expires_at>store._now():
            raise Conflict("continuation already has an active worker")
        reason=_guard(store,item)
        if reason:
            return _update(store,conn,item,disposition="needs_decision",reason_code=reason)
        return _update(store,conn,item,lease_owner=owner,lease_token=item.lease_token+1,
                       lease_expires_at=store._now()+timedelta(seconds=300))
    # Store the claim receipt before starting costly work. A replay only returns it.
    item,replayed=_command(store,identity,request,"continuation.advance:",claim,return_replay=True)
    if replayed:
        return item
    if item.disposition!="active" or not item.enabled:
        return item
    try:
        changes=_stage(store,item,owner=owner,model_factory=model_factory)
    except NotFound:
        changes={"disposition":"needs_decision","reason_code":"owned_work_unavailable"}
    except (Conflict,ValueError,OSError) as exc:
        known={"continuation_check_call_limit","bound_code_check_dispatch_limit","check_ownership_unavailable","check_ownership_invalid","code_check_binding_missing","check_binding_scope_changed","check_binding_requirements_changed","check_binding_requires_explicit_bounded_authorization","plan_capability_scope_changed","dynamic_file_path_requires_decision","plan_file_scope_changed","planning_generation_limit","planning_context_stale","planning_context_invalid","context_read_reconciliation_required","context_reuse_unavailable"}
        reason=str(exc) if str(exc) in known else "stage_reconciliation_required"
        changes={"disposition":"needs_decision","reason_code":reason}
    with store._connection(write=True) as conn:
        current=store._get(conn,identity,TaskContinuation)
        # A stop or newer worker owns the next decision; retain its facts.
        try:
            _fence(store,current,item)
        except Conflict:
            return current
        if changes.get("disposition")=="closed" and current.review_automation_id:
            from ..verification.automation import _stop_automation
            _stop_automation(store,conn,current.review_automation_id,reason_code="continuation_delivered")
        return _update(store,conn,current,**changes,lease_owner=None,lease_expires_at=None)


def resume_continuation(store,identity,request,*,actor):
    from .continuation_resume import resume_continuation as resume
    return resume(store,identity,request,actor=actor)
