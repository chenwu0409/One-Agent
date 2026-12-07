"""Fixed WSL transport; no shell, project commands, inherited credentials, or fallback."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from typing import Callable
from ..settings import get_settings
from ..verification.code_models import FrozenCheckInput, CodeExecutionCapture, digest_json


class RunnerUnavailable(RuntimeError):
    """No project execution was attempted."""


def worker_digest():
    return hashlib.sha256(Path(__file__).with_name("isolated_worker.py").read_bytes()).hexdigest()


def _command(expected_digest):
    distro=os.environ.get("AP_ISOLATED_CHECKS_DISTRO","")
    configured=os.environ.get("AP_ISOLATED_CHECKS_RUNNER_SHA256","")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}",distro) or configured!=expected_digest or worker_digest()!=expected_digest:
        raise RunnerUnavailable("isolated runner is not configured for this exact version")
    system=Path(os.environ.get("SystemRoot",r"C:\Windows"))
    executable=system/"System32/wsl.exe"
    if os.name!="nt" or not executable.is_file():
        raise RunnerUnavailable("configured Windows WSL runner is unavailable")
    return [str(executable),"-d",distro,"-u","root","--cd","/","--exec",
            "/usr/bin/python3","-I","/opt/oneagent-checks/"+expected_digest+"/worker.py"]


def _environment():
    # WSL must find Windows system components, but never sees model/API/session variables.
    return {key:os.environ[key] for key in ("SystemRoot","WINDIR","TEMP","TMP","USERPROFILE") if key in os.environ}


def verify_runner(expected_digest):
    command=_command(expected_digest)
    try:
        response=subprocess.run(command+["--identity"],capture_output=True,timeout=20,env=_environment())
        if response.returncode!=0 or len(response.stdout)>4096:
            raise RunnerUnavailable("isolated runner identity unavailable")
        identity=json.loads(response.stdout)
        if (identity.get("runner_digest")!=expected_digest or identity.get("uid")!=1000 or
            identity.get("protocol")!="isolated-check-v1" or identity.get("parent_memory_bytes")!=2147483648 or
            identity.get("parent_pids")!=256 or set(identity.get("profiles",[]))!={"discount-cents-v1","login-brand-v1","login-brand-regression-v1","discount-fixed85-v1","login-brand-primary-regression-v1"}):
            raise RunnerUnavailable("isolated runner identity or resource policy changed")
        return identity
    except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
        raise RunnerUnavailable("isolated runner identity unavailable") from exc


def response_path(job_id):
    if re.fullmatch(r"[0-9a-f]{32}",job_id) is None:
        raise ValueError("invalid isolated check identity")
    return get_settings().task_db_path.resolve().parent/"code-checks"/(job_id+".response.json")


def read_capture(job_id):
    path=response_path(job_id)
    if not path.is_file():return None
    capture=CodeExecutionCapture.model_validate_json(path.read_bytes())
    if capture.job_id!=job_id:raise ValueError("capture belongs to another check")
    return capture


def execute(job_id: str, inputs: FrozenCheckInput, expected_digest: str,
            *, should_stop: Callable[[],bool]) -> CodeExecutionCapture:
    command=_command(expected_digest)
    destination=response_path(job_id)
    if destination.exists():raise RunnerUnavailable("existing response must be reconciled instead of redispatched")
    if should_stop():raise RunnerUnavailable("stop requested before dispatch")
    payload=inputs.worker_payload()
    from .isolated_worker import validate_payload
    validate_payload(payload)
    destination.parent.mkdir(parents=True,exist_ok=True)
    stop_sent=False;timed_out=False;transport_error=None
    with tempfile.TemporaryFile(dir=destination.parent) as stdout,tempfile.TemporaryFile(dir=destination.parent) as stderr:
        # A private spool prevents a full stdout pipe from blocking the cancellation loop.
        try:
            process=subprocess.Popen(command+["--execute"],stdin=subprocess.PIPE,stdout=stdout,stderr=stderr,env=_environment())
        except OSError as exc:raise RunnerUnavailable("isolated process was not started") from exc
        started=time.monotonic();stop_at=None
        try:
            process.stdin.write(json.dumps(payload,separators=(",",":"),ensure_ascii=True).encode()+b"\n")
            process.stdin.flush()
            while process.poll() is None:
                expired=time.monotonic()-started>75
                oversized=os.fstat(stdout.fileno()).st_size>4194304 or os.fstat(stderr.fileno()).st_size>65536
                if not stop_sent and (should_stop() or expired or oversized):
                    try:process.stdin.write(b"STOP\n");process.stdin.flush()
                    except (OSError,BrokenPipeError):pass
                    stop_sent=True;stop_at=time.monotonic()
                if stop_sent and time.monotonic()-stop_at>15:
                    timed_out=True
                    break
                try:process.wait(timeout=0.1)
                except subprocess.TimeoutExpired:pass
        except Exception as exc:
            transport_error=type(exc).__name__
        finally:
            try:process.stdin.close()
            except (OSError,BrokenPipeError):pass
            if process.poll() is None:
                timed_out=True;process.kill();process.wait(timeout=5)
            stdout.seek(0);raw=stdout.read(4194305);stderr.seek(0);errors=stderr.read(65537)
        if len(raw)>4194304 or len(errors)>65536:
            timed_out=True;raw=raw[:4194304];errors=errors[:65536]
        capture=CodeExecutionCapture(job_id=job_id,runner_digest=expected_digest,input_digest=digest_json(payload),distribution=command[2],
            launcher_exit_code=process.returncode,stdout=raw.decode("utf-8",errors="replace"),
            stderr=errors.decode("utf-8",errors="replace"),stop_sent=stop_sent,wrapper_timed_out=timed_out,
            transport_error=transport_error,received_at=datetime.now(timezone.utc))
    # Persist the actual result before parsing/publishing. Reconciliation never starts a new process.
    pending=destination.with_suffix(".pending.json")
    pending.write_text(capture.model_dump_json(),encoding="utf-8")
    os.replace(pending,destination)
    return capture
