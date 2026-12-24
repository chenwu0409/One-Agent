"""Step attempts share the task transaction and fencing checks."""
from uuid import uuid4

from .models import Run, RunLease, StepAttempt
from .store import Conflict, TaskStore


def begin_step(store: TaskStore, lease: RunLease, step_id: str) -> StepAttempt:
    with store._connection(write=True) as conn:
        run = store._validate_lease(conn, lease)
        if run.plan_id is None:
            raise Conflict("step requires a bound plan")
        row = conn.execute("SELECT data FROM plans WHERE plan_id=?", (run.plan_id,)).fetchone()
        from .planning import ValidatedPlan
        plan = ValidatedPlan.model_validate_json(row[0])
        if step_id not in {step.id for step in plan.steps}:
            raise ValueError("step is not in bound plan")
        row = conn.execute("SELECT data FROM step_attempts WHERE run_id=? AND step_id=? AND token=?",
                           (run.run_id, step_id, lease.token)).fetchone()
        if row:
            return StepAttempt.model_validate_json(row[0])
        attempt = StepAttempt(attempt_id=uuid4().hex, run_id=run.run_id, plan_id=run.plan_id,
            step_id=step_id, owner=lease.owner, lease_token=lease.token, created_at=store._now(), status="running")
        conn.execute("INSERT INTO step_attempts VALUES (?,?,?,?,?)",
                     (attempt.attempt_id, run.run_id, step_id, lease.token, attempt.model_dump_json()))
        _event(conn, run, attempt, store._now())
        return attempt


def finish_step(store: TaskStore, lease: RunLease, attempt_id: str, status: str, *,
                action_id: str | None = None, reason_code: str | None = None, reused: bool = False) -> StepAttempt:
    if status not in ("succeeded", "skipped", "blocked"):
        raise ValueError("explicit terminal step outcome required")
    with store._connection(write=True) as conn:
        run = store._validate_lease(conn, lease)
        row = conn.execute("SELECT data FROM step_attempts WHERE attempt_id=?", (attempt_id,)).fetchone()
        if row is None:
            raise Conflict("step attempt is unavailable")
        attempt = StepAttempt.model_validate_json(row[0])
        if (attempt.run_id, attempt.owner, attempt.lease_token) != (lease.run_id, lease.owner, lease.token):
            raise Conflict("step attempt is not owned by current lease")
        digest = None
        if status == "succeeded":
            if not action_id:
                raise ValueError("step success requires a real action")
            action = store._get_action(conn, action_id)
            # 这一步的动作钥匙可以是它自己的，也可以是**参数纠正之后**的那一把
            # （`plan:<plan>:<step>:c<n>`）——纠正出来的结果也是这一步的结果。
            prefix = "plan:" + run.plan_id + ":" + attempt.step_id
            corrected = (action.operation_key.startswith(prefix + ":c")
                         and action.operation_key[len(prefix) + 2:].isdigit())
            if (action.run_id != run.run_id or action.state != "succeeded" or not action.receipt_digest
                    or (action.operation_key != prefix and not corrected)):
                raise Conflict("step success does not match actual action")
            digest = action.receipt_digest
        elif action_id is not None:
            raise ValueError("non-success step cannot claim a successful action")
        updated = StepAttempt.model_validate({**attempt.model_dump(), "status": status, "action_id": action_id,
            "receipt_digest": digest, "reason_code": reason_code, "reused": reused})
        if attempt.status != "running":
            if attempt == updated:
                return attempt
            raise Conflict("step outcome is immutable")
        conn.execute("UPDATE step_attempts SET data=? WHERE attempt_id=?", (updated.model_dump_json(), attempt_id))
        _event(conn, run, updated, store._now())
        return updated


def _event(conn, run, attempt, timestamp):
    conn.execute("INSERT INTO events(task_id,object_id,kind,created_at) VALUES (?,?,?,?)",
                 (run.task_id, attempt.attempt_id, "step." + attempt.status, timestamp.isoformat()))


def latest_steps(store: TaskStore, run_id: str) -> tuple[StepAttempt, ...]:
    from .planning import ValidatedPlan
    with store._connection() as conn:
        run = store._get(conn, run_id, Run)
        if run.plan_id is None:
            return ()
        row = conn.execute("SELECT data FROM plans WHERE plan_id=?", (run.plan_id,)).fetchone()
        plan = ValidatedPlan.model_validate_json(row[0])
        rows = conn.execute("SELECT data FROM step_attempts WHERE run_id=? ORDER BY token", (run_id,)).fetchall()
        latest = {}
        for row in rows:
            attempt = StepAttempt.model_validate_json(row[0])
            latest[attempt.step_id] = attempt
        return tuple(latest[step.id] for step in plan.steps if step.id in latest)
