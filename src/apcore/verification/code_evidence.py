"""Only owned, actual, settled isolated-check responses may verify a delivery."""
import hashlib
from pathlib import Path
from ..code_check_contracts import IsolatedProjectCheck,CodeEvidenceRef
from ..execution import isolated_checks as transport
from ..execution.file_access import FileAccessDenied
from ..tasks.store import Conflict
from .artifacts import CheckResult,ArtifactSnapshot
from .code_input import load_code_input
from .code_models import StoredCodeCheckJob,CodeCheckOutput,CodeCheckSummary,digest_json
from .code_jobs import _reservation_proof


def matching_job(store,inputs):
    with store._connection() as conn:
        rows=conn.execute("SELECT data FROM records WHERE kind='CodeCheckJob' AND task_id=? AND json_extract(data,'$.run_id')=? AND json_extract(data,'$.criterion_id')=?",(inputs.task_id,inputs.run_id,inputs.method.id)).fetchall()
    jobs=[StoredCodeCheckJob.model_validate_json(row[0]) for row in rows]
    jobs=[job for job in jobs if job.input_manifest_digest==inputs.manifest_digest()]
    if len(jobs)>1:raise Conflict("isolated material has ambiguous check evidence")
    return jobs[0] if jobs else None


def valid_response(job):
    if job.status!='checked' or job.worker_result is None or job.result is None or not job.response_digest or not _reservation_proof(job):
        return False
    capture=transport.read_capture(job.job_id)
    if (capture is None or capture.launcher_exit_code!=0 or capture.wrapper_timed_out or capture.transport_error is not None or
        capture.runner_digest!=job.runner_digest or capture.input_digest!=digest_json(job.inputs.worker_payload()) or
        hashlib.sha256(transport.response_path(job.job_id).read_bytes()).hexdigest()!=job.response_digest):return False
    result=CodeCheckOutput.model_validate_json(capture.stdout)
    return result==job.worker_result and CodeCheckSummary.from_output(result)==job.result


def code_check(store,run_id,workspace,artifact,criterion):
    def result(verdict,detail,job=None):
        reference=CodeEvidenceRef(job_id=job.job_id,input_manifest_digest=job.input_manifest_digest,
            result_digest=job.result.result_digest,checker_version=job.profile+'@'+job.runner_digest) if job else None
        return CheckResult(criterion_id=criterion.id,artifact_id=artifact.artifact_id,artifact_digest=artifact.digest,
            checker_version='isolated-project-v1' if reference else 'isolated-check-unavailable-v1',
            verdict=verdict,detail=detail,code_evidence=reference,
            input_artifacts=tuple(file.artifact for file in (*job.inputs.support_files,*job.inputs.preserved_files)) if job else ())
    try:
        from .artifacts import capture
        if criterion.allowed_write_paths:
            from .automatic import _action_reason
            if _action_reason(store,run_id) is not None:
                return result('unknown','actual write scope requires known action receipts')
            import json
            for action in store.run_actions(run_id):
                if action.tool!='write_file':continue
                receipt=json.loads(Path(action.receipt_ref).read_bytes())
                files=receipt.get('files',[])
                if not files:return result('unknown','write scope has no actual file receipt')
                if any(ArtifactSnapshot.model_validate(item).path not in criterion.allowed_write_paths for item in files):
                    return CheckResult(criterion_id=criterion.id,artifact_id=artifact.artifact_id,artifact_digest=artifact.digest,
                        checker_version='write-scope-v1',verdict='failed',detail='actual task write exceeded its declared file scope')
        protected=tuple(capture(workspace,item.path) for item in criterion.preserved_files)
        if any(actual.digest!=expected.expected_digest for actual,expected in zip(protected,criterion.preserved_files)):
            return CheckResult(criterion_id=criterion.id,artifact_id=artifact.artifact_id,artifact_digest=artifact.digest,
                checker_version='protected-files-v1',verdict='failed',detail='a file declared unchanged differs from its required version',input_artifacts=protected)
        inputs=load_code_input(store,run_id,criterion.id)
        if inputs.workspace!=str(workspace.resolve()) or inputs.method!=criterion:
            return result('unknown','isolated check method or workspace differs from current task')
        actual=inputs.target.artifact
        if (actual.path,actual.digest,actual.size_bytes)!=(artifact.path,artifact.digest,artifact.size_bytes):
            return result('stale','artifact changed while isolated evidence was selected')
        job=matching_job(store,inputs)
        if job is None or not valid_response(job):
            return result('unknown','separately authorized version-bound isolated check is not available')
        detail='independent isolated '+job.profile+'; tests='+str(job.result.tests_run)+'; '+ '; '.join(
            item.name+'='+('passed' if item.passed else 'failed')+': '+item.detail for item in job.result.observations)
        return result(job.result.verdict,detail,job)
    except FileAccessDenied:raise
    except (OSError,ValueError):return result('unknown','actual isolated check evidence could not be established')


def verification_parts(store,run):
    parts=[]
    for requirement in store.get_revision(run.revision_id).required_checks:
        if not isinstance(requirement.criterion,IsolatedProjectCheck):continue
        part={'criterion_id':requirement.criterion.id}
        try:
            inputs=load_code_input(store,run.run_id,requirement.criterion.id)
            part['input_manifest_digest']=inputs.manifest_digest()
            job=matching_job(store,inputs)
            if job is not None:
                part.update(job_id=job.job_id,status=job.status,version=job.version,
                    result_digest=job.result.result_digest if job.result else None,
                    actual_response_valid=valid_response(job) if job.status=='checked' else False)
        except FileAccessDenied:part['unavailable']='file_path_denied'
        except (OSError,ValueError):part['unavailable']='isolated_check_evidence_unavailable'
        parts.append(part)
    return parts
