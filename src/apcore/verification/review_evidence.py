"""Only stored independent review facts may become semantic delivery evidence."""
import hashlib
import json
from pathlib import Path

from ..criteria import SemanticReview,criterion_inputs
from ..execution.file_access import FileAccessDenied
from ..tasks.store import Conflict
from .artifacts import CheckResult
from .evidence import SemanticEvidenceRef
from .semantic_input import load_review_input
from .semantic_models import ReviewJob


def _matching_job(store, inputs, workspace):
    with store._connection() as conn:
        rows = conn.execute("SELECT data FROM records WHERE kind='ReviewJob' AND task_id=? "
            "AND json_extract(data,'$.revision_id')=? AND json_extract(data,'$.criterion_id')=? "
            "AND json_extract(data,'$.material_digest')=?",(inputs.task_id,inputs.revision_id,
                inputs.method.id,inputs.material_digest())).fetchall()
    jobs = [ReviewJob.model_validate_json(row[0]) for row in rows]
    jobs = [job for job in jobs if Path(job.workspace).resolve() == workspace.resolve()]
    real = [job for job in jobs if not job.dry]
    if real:
        jobs = real  # A real pending/unknown judgment cannot fall back to rehearsal.
    if len(jobs) > 1:
        raise Conflict("review material has ambiguous job evidence")
    if not jobs or jobs[0].status != "reviewed":
        return None
    return jobs[0]


def semantic_check(store, run_id, workspace, artifact, criterion) -> CheckResult:
    def result(verdict, detail, evidence=None):
        return CheckResult(criterion_id=criterion.id,artifact_id=artifact.artifact_id,artifact_digest=artifact.digest,
            checker_version="semantic-provided-materials-v1" if evidence else "semantic-review-unavailable-v1",
            verdict=verdict,detail=detail,semantic_evidence=evidence)
    try:
        root, inputs = load_review_input(store,run_id,criterion.id)
        if root != workspace.resolve() or inputs.method != criterion:
            return result("unknown","semantic method or workspace does not match the task revision")
        if (inputs.artifact.path,inputs.artifact.digest,inputs.artifact.size_bytes) != (
                artifact.path,artifact.digest,artifact.size_bytes):
            return result("stale","artifact changed while independent evidence was selected")
        job = _matching_job(store,inputs,root)
    except FileAccessDenied:
        raise
    except (Conflict,OSError,ValueError):
        return result("unknown","actual semantic review material could not be established")
    if job is None:
        return result("unknown","version-bound independent semantic review has not been provided")
    reference = SemanticEvidenceRef(job_id=job.job_id,attempt_id=job.attempts[-1].attempt_id,
        input_manifest_digest=job.input_manifest_digest,material_digest=job.material_digest)
    findings = "; ".join(f"{item.rubric_id}={item.verdict}: {item.reason}" for item in job.result.items)
    return result(job.verdict,"independent judgment of provided material; external source authenticity not verified; "
                  + findings,reference)


def verification_basis(store, run):
    revision = store.get_revision(run.revision_id)
    methods = [item for item in revision.required_checks if isinstance(item.criterion,SemanticReview)]
    # A fresh verification must bind every target, including deterministic
    # targets in a mixed review. Historical request keys remain immutable.
    from .automatic import _state_reason, _workspace, _action_reason
    from .artifacts import capture
    task = store.get_task(run.task_id)
    reason = _state_reason(run,task)
    root = None
    try:
        if reason is None:
            root,reason = _workspace(run,task)
        if reason is None:
            reason = _action_reason(store,run.run_id)
    except (OSError,ValueError):
        reason = "control_unavailable"
    material = {"current_revision_id":task.current_revision_id,
        "workspace":str(root) if root is not None else None,"reason":reason,"targets":[]}
    for requirement in sorted(revision.required_checks,key=lambda item:item.criterion.id):
        target = {"method":requirement.model_dump(mode="json")}
        if root is not None and reason is None:
            try:
                artifact = capture(root,requirement.path)
                target.update(path=artifact.path,digest=artifact.digest,size_bytes=artifact.size_bytes)
                for source_path,_ in criterion_inputs(requirement.criterion):
                    source=capture(root,source_path)
                    target.setdefault("inputs",[]).append({"path":source.path,"digest":source.digest,"size_bytes":source.size_bytes})
            except FileAccessDenied:
                target["unavailable"] = "file_path_denied"
            except (OSError,ValueError):
                target["unavailable"] = "artifact_unavailable"
        material["targets"].append(target)
    parts, jobs = [], []
    for item in sorted(methods,key=lambda item:item.criterion.id):
        part = {"criterion_id":item.criterion.id}
        try:
            root, inputs = load_review_input(store,run.run_id,item.criterion.id)
            part.update(workspace=str(root),material_digest=inputs.material_digest())
            job = _matching_job(store,inputs,root)
            if job is not None:
                part.update(job_id=job.job_id,attempt_id=job.attempts[-1].attempt_id,
                            result=job.result.model_dump(mode="json"))
                jobs.append(job.job_id)
        except FileAccessDenied:
            part["unavailable"] = "file_path_denied"
        except (Conflict,OSError,ValueError):
            part["unavailable"] = "review_input_unavailable"
        parts.append(part)
    from .code_evidence import verification_parts
    code_parts=verification_parts(store,run)
    basis_material={"material":material,"reviews":parts}
    if code_parts:basis_material["isolated_checks"]=code_parts
    key = hashlib.sha256(json.dumps(basis_material,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return ("semantic-v1:" if methods else "material-v1:")+key, tuple(jobs)
