"""Transactional authority to create work for a managed task revision."""
from .continuation_models import TaskContinuation
from .store import Conflict


def assert_revision_owner(conn, task_id, revision_id, continuation_id=None):
    parents=[TaskContinuation.model_validate_json(row[0]) for row in conn.execute(
        "SELECT data FROM records WHERE kind='TaskContinuation' AND task_id=?",(task_id,))]
    parents=[p for p in parents if p.revision_id==revision_id]
    if continuation_id is not None:
        parent=next((p for p in parents if p.continuation_id==continuation_id),None)
        if parent is None or not parent.enabled or parent.disposition!="active":
            raise Conflict("continuation is not eligible to create revision work")
        return
    if any(p.enabled_at is not None or p.enabled or p.lease_token>0 for p in parents):
        raise Conflict("revision_is_managed_by_continuation")


def owned_work(conn,parent):
    runs={*parent.context_run_ids}
    jobs=set(parent.planning_job_ids)
    if parent.run_id:runs.add(parent.run_id)
    if parent.planning_job_id:jobs.add(parent.planning_job_id)
    if parent.repair_cycle_id:
        from .repair import RepairCycle
        row=conn.execute("SELECT data FROM records WHERE kind='RepairCycle' AND id=?",(parent.repair_cycle_id,)).fetchone()
        if row is None:raise Conflict("repair ownership is unavailable")
        cycle=RepairCycle.model_validate_json(row[0])
        if (cycle.continuation_id,cycle.task_id,cycle.revision_id)!=(parent.continuation_id,parent.task_id,parent.revision_id):
            raise Conflict("repair continuation ownership changed")
        jobs.update(a.planning_job_id for a in cycle.attempts)
        runs.update(a.run_id for a in cycle.attempts if a.run_id)
    return runs,jobs


def find_owner_in(connection,kind,identity):
    if kind=="planning":
        row=connection.execute("SELECT task_id FROM planning_jobs WHERE job_id=?",(identity,)).fetchone()
    else:
        row=connection.execute("SELECT task_id FROM records WHERE kind='Run' AND id=?",(identity,)).fetchone()
    if row is None:return None
    matches=[]
    for raw in connection.execute("SELECT data FROM records WHERE kind='TaskContinuation' AND task_id=?",(row[0],)):
        parent=TaskContinuation.model_validate_json(raw[0]);runs,jobs=owned_work(connection,parent)
        if identity in (jobs if kind=="planning" else runs):matches.append(parent)
    if len(matches)>1:raise Conflict("ambiguous continuation ownership")
    return matches[0] if matches else None


def find_owner(store,kind,identity,*,conn=None):
    if conn is not None:return find_owner_in(conn,kind,identity)
    with store._connection() as connection:return find_owner_in(connection,kind,identity)


def effective_owned_grant(conn,run):
    parent=find_owner_in(conn,"run",run.run_id)
    if parent is None:return None
    if not parent.enabled or parent.disposition!="active":
        raise Conflict("owned_run_requires_active_continuation")
    return parent.effective_policy().execution_grant_ref
