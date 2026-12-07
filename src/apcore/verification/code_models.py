"""Frozen inputs and separate public/private isolated-check records."""
import base64
import hashlib
import json
from datetime import datetime
from typing import Literal
from pydantic import Field, model_validator
from ..records import Record
from .check_dispatch import DerivedCodeCheckAuthorization,derive_authorization,CheckDispatchBinding
from ..code_check_contracts import IsolatedProjectCheck,CheckProfile
from .artifacts import ArtifactSnapshot


def digest_json(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()


class FrozenCodeFile(Record):
    artifact: ArtifactSnapshot
    content_b64: str = Field(max_length=1400000)

    @model_validator(mode="after")
    def actual_bytes(self):
        raw=base64.b64decode(self.content_b64,validate=True)
        if len(raw)!=self.artifact.size_bytes or hashlib.sha256(raw).hexdigest()!=self.artifact.digest:
            raise ValueError("frozen code bytes differ from their artifact version")
        return self


class FrozenCheckInput(Record):
    task_id: str
    revision_id: str
    run_id: str
    workspace: str
    method: IsolatedProjectCheck
    target: FrozenCodeFile
    support_files: tuple[FrozenCodeFile,...] = ()
    preserved_files: tuple[FrozenCodeFile,...] = Field(default=(), exclude_if=lambda value: not value)

    @model_validator(mode="after")
    def declared_inputs(self):
        actual={file.artifact.path:file.artifact.digest for file in self.support_files}
        expected={file.path:file.expected_digest for file in self.method.support_files}
        regression = self.method.regression_test_path
        if regression:
            if regression not in actual:
                raise ValueError("actual authored regression test is missing")
            expected[regression] = actual[regression]
        if actual!=expected or len(actual)!=len(self.support_files) or self.target.artifact.path in actual:
            raise ValueError("isolated input does not match independent check sources")
        protected={file.artifact.path:file.artifact.digest for file in self.preserved_files}
        if (protected!={file.path:file.expected_digest for file in self.method.preserved_files} or
            len(protected)!=len(self.preserved_files) or set(protected)&(set(actual)|{self.target.artifact.path})):
            raise ValueError("preserved file versions differ from task scope")
        if sum(file.artifact.size_bytes for file in (self.target,*self.support_files,*self.preserved_files))>1048576:
            raise ValueError("isolated input exceeds its byte limit")
        return self

    def worker_payload(self):
        def file(item):return {"path":item.artifact.path,"content_b64":item.content_b64}
        return {"protocol":"isolated-check-v1","profile":self.method.profile,"target":file(self.target),
                "support_files":[file(item) for item in self.support_files]}

    def manifest_digest(self):
        # Observation UUIDs do not change the identity of identical actual material.
        def file(item):return item.artifact.model_dump(exclude={"artifact_id"})
        material={"task_id":self.task_id,"revision_id":self.revision_id,"run_id":self.run_id,
            "workspace":self.workspace,"method":self.method.model_dump(mode="json"),
            "target":file(self.target),"support_files":[file(item) for item in self.support_files]}
        if self.preserved_files:material["preserved_files"]=[file(item) for item in self.preserved_files]
        return digest_json(material)


class CodeObservation(Record):
    name: str = Field(min_length=1,max_length=200)
    passed: bool = Field(strict=True)
    detail: str = Field(max_length=2400)


class CodeResourceLimits(Record):
    memory_bytes: Literal[1073741824]
    pids: Literal[128]
    cpu: Literal["100000 100000"]
    timeout_seconds: Literal[60]
    locked: bool = Field(strict=True)

    @model_validator(mode="after")
    def policy_owned_by_trusted_runtime(self):
        if not self.locked:raise ValueError("isolated resource limits must not be mutable by tested code")
        return self


class CodeCheckOutput(Record):
    status: Literal["checked","unknown","canceled"]
    verdict: Literal["passed","failed","unknown"]
    reason: str = Field(min_length=1,max_length=200)
    tests_run: int = Field(ge=0,le=5,strict=True)
    failed_count: int = Field(ge=0,le=5,strict=True)
    observations: tuple[CodeObservation,...] = Field(max_length=5)
    stdout: str = Field(max_length=65536)
    stderr: str = Field(max_length=65536)
    exit_code: int = Field(strict=True)
    screenshot_b64: str | None = Field(max_length=2800000)
    browser_version: str | None = Field(max_length=100)
    memory_events: str = Field(max_length=4096)
    limits: CodeResourceLimits
    cleanup_confirmed: bool = Field(strict=True)
    profile: CheckProfile
    protocol: Literal["isolated-check-v1"]
    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    runner_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def actual_results(self):
        if self.tests_run!=len(self.observations) or self.failed_count!=sum(not item.passed for item in self.observations):
            raise ValueError("check counts differ from actual observations")
        if (self.status=="checked")!=(self.verdict in {"passed","failed"}):
            raise ValueError("definite isolated checks require a checked response")
        if self.status in {"checked","canceled"} and not self.cleanup_confirmed:
            raise ValueError("check completion requires actual process cleanup confirmation")
        if self.status=="checked":
            if self.tests_run!=({"discount-cents-v1":5,"login-brand-v1":1,"login-brand-regression-v1":2,"discount-fixed85-v1":5,"login-brand-primary-regression-v1":2}[self.profile]):
                raise ValueError("profile did not perform every required check")
            if (self.verdict=="passed")!=(self.failed_count==0):
                raise ValueError("failed observations cannot become passed")
            if self.profile.startswith("login-brand") and (not self.screenshot_b64 or not self.browser_version):
                raise ValueError("rendered style requires actual screenshot and browser version")
        if self.screenshot_b64 is not None:
            raw=base64.b64decode(self.screenshot_b64,validate=True)
            if not 8<=len(raw)<=2097152 or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("invalid screenshot evidence")
        return self


class CodeCheckSummary(Record):
    verdict: Literal["passed","failed","unknown"]
    reason: str
    tests_run: int
    failed_count: int
    observations: tuple[CodeObservation,...]
    result_digest: str
    stdout_digest: str
    stderr_digest: str
    screenshot_digest: str | None
    browser_version: str | None
    runner_digest: str

    @classmethod
    def from_output(cls, output):
        image=base64.b64decode(output.screenshot_b64) if output.screenshot_b64 else None
        return cls(verdict=output.verdict,reason=output.reason,tests_run=output.tests_run,
            failed_count=output.failed_count,observations=output.observations,
            result_digest=digest_json(output.model_dump(mode="json")),
            stdout_digest=hashlib.sha256(output.stdout.encode()).hexdigest(),
            stderr_digest=hashlib.sha256(output.stderr.encode()).hexdigest(),
            screenshot_digest=hashlib.sha256(image).hexdigest() if image else None,
            browser_version=output.browser_version,runner_digest=output.runner_digest)


class CreateCodeCheckRequest(Record):
    client_request_id: str = Field(min_length=1,max_length=200,pattern=r".*\S.*")
    expected_revision_id: str = Field(min_length=1)
    criterion_id: str = Field(min_length=1)
    preauth_id: str = Field(min_length=1)


class CodeCheckActionRequest(Record):
    pass


class CodeCheckTicket(Record):
    job_id: str
    task_id: str
    revision_id: str
    run_id: str
    criterion_id: str


class CodeNonDispatchEvent(Record):
    job_version: int = Field(ge=1,strict=True)
    preauth_id: str
    dispatch_claimed: bool = Field(strict=True)
    reservation_id: str | None
    authorization_scope: str
    input_manifest_digest: str
    reason: Literal["isolated_runner_unavailable","isolated_check_not_dispatched"]
    created_at: datetime
    resumed_decision_id: str | None = None


class CodeCheckJob(CodeCheckTicket):
    non_dispatch_events: tuple[CodeNonDispatchEvent,...] = Field(default=(),max_length=2,exclude_if=lambda value:not value)
    authorization_decision_ids: tuple[str,...] = Field(default=(),exclude_if=lambda value:not value)
    continuation_id: str | None = Field(default=None,exclude_if=lambda value:value is None)
    version: int = Field(gt=0,strict=True)
    profile: CheckProfile
    input_manifest_digest: str
    runner_digest: str
    preauth_id: str
    status: Literal["queued","running","checked","unknown","canceled"]
    dispatch_claimed: bool = Field(default=False,strict=True)
    cancel_requested: bool = Field(default=False,strict=True)
    reservation_id: str | None = None
    result: CodeCheckSummary | None = None
    detail: str
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None = None

    @property
    def has_dispatch_qualification(self):
        return self.dispatch_claimed or any(event.dispatch_claimed for event in self.non_dispatch_events)

    @model_validator(mode="after")
    def coherent_status(self):
        if (any(event.job_version>=self.version for event in self.non_dispatch_events) or
                any(event.resumed_decision_id is None for event in self.non_dispatch_events[:-1]) or
                sum(event.resumed_decision_id is not None for event in self.non_dispatch_events)>1):
            raise ValueError("invalid non-dispatch evidence history")
        if len(set(self.authorization_decision_ids))!=len(self.authorization_decision_ids):
            raise ValueError("code authorization decisions must be unique")
        if (self.status in {"queued","running"})!=(self.finished_at is None):
            raise ValueError("check completion time differs from actual status")
        if self.status=="queued" and self.dispatch_claimed:
            raise ValueError("queued check cannot already own execution")
        if self.status=="checked" and (not self.dispatch_claimed or self.result is None or self.result.verdict=="unknown"):
            raise ValueError("checked job requires actual definite result")
        return self


class StoredCodeCheckJob(CodeCheckJob):
    authorization: DerivedCodeCheckAuthorization | None = Field(default=None,exclude_if=lambda value:value is None)
    schema_version: Literal[1] = 1
    inputs: FrozenCheckInput
    worker_result: CodeCheckOutput | None = None
    response_digest: str | None = None

    @model_validator(mode="before")
    @classmethod
    def strict_envelope_version(cls, data):
        if isinstance(data,dict) and "schema_version" in data and (type(data["schema_version"]) is not int or data["schema_version"]!=1):
            raise ValueError("unsupported isolated check record version")
        return data

    @model_validator(mode="after")
    def owned_input(self):
        if self.authorization is not None:
            scope=self.authorization.scope
            binding=CheckDispatchBinding(scope=scope,preauth_id=self.preauth_id,max_dispatches=1)
            if (self.continuation_id!=self.authorization.continuation_id or self.runner_digest!=scope.runner_digest or
                    derive_authorization(binding,self.continuation_id,self.inputs)!=self.authorization):
                raise ValueError("derived isolated-check authorization differs from actual job input")
        elif self.continuation_id is not None:
            raise ValueError("owned isolated check requires explicit derived authorization")
        if (self.task_id,self.revision_id,self.run_id,self.criterion_id,self.profile)!=(
            self.inputs.task_id,self.inputs.revision_id,self.inputs.run_id,self.inputs.method.id,self.inputs.method.profile):
            raise ValueError("isolated job input belongs to another task/check")
        if self.input_manifest_digest!=self.inputs.manifest_digest():
            raise ValueError("isolated job manifest differs from saved input")
        if self.worker_result is not None:
            if self.worker_result.input_digest!=digest_json(self.inputs.worker_payload()) or self.worker_result.runner_digest!=self.runner_digest:
                raise ValueError("worker response does not belong to the frozen execution")
            if self.result!=CodeCheckSummary.from_output(self.worker_result):
                raise ValueError("public check summary differs from actual evidence")
        elif self.result is not None:
            raise ValueError("check summary has no private actual result")
        return self

    def public(self):
        return CodeCheckJob.model_validate(self.model_dump(include=set(CodeCheckJob.model_fields)))


class CodeExecutionCapture(Record):
    distribution: str = Field(min_length=1,max_length=64)
    job_id: str
    runner_digest: str
    input_digest: str
    launcher_exit_code: int | None
    stdout: str = Field(max_length=4194304)
    stderr: str = Field(max_length=65536)
    stop_sent: bool = Field(strict=True)
    wrapper_timed_out: bool = Field(strict=True)
    transport_error: str | None
    received_at: datetime


class CodeCheckLogs(Record):
    job_id: str
    result_digest: str
    stdout: str
    stderr: str
    screenshot_digest: str | None
