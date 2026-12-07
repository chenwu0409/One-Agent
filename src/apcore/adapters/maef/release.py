"""Release-only, query-only MAEF boundary; never invokes a development CLI."""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
from typing import Literal
from pydantic import Field,JsonValue
from ...records import Record


class ReleaseError(RuntimeError):
    def __init__(self,code,message):
        self.code=code
        super().__init__(message)


class ReleaseIdentity(Record):
    root: str
    entry: str
    tag: str = Field(min_length=1)
    version: str = Field(min_length=1)
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    resources_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    launcher_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def inspect_release(entry,expected_tag=None):
    if not str(entry or "").strip():
        raise ReleaseError("release_entry_required","请设置 AP_MAEF_CLI 指向发行包 bin/maef.cmd")
    path=Path(entry).resolve()
    if path.name.lower()!="maef.cmd" or path.parent.name.lower()!="bin" or not path.is_file():
        raise ReleaseError("release_entry_invalid","MAEF只能使用发行包bin/maef.cmd，不能使用开发仓或包内cli.js")
    root=path.parent.parent
    try:
        version=json.loads((root/"VERSION").read_text(encoding="utf-8-sig"))
        freeze=json.loads((root/"manifest/freeze.json").read_text(encoding="utf-8-sig"))
        resource_raw=(root/"manifest/resources.json").read_bytes()
        resources=json.loads(resource_raw)
        if any(version[key]!=freeze[key] for key in ("tag","version","commit")):
            raise ValueError("release identity mismatch")
        if expected_tag is not None and version["tag"]!=expected_tag:
            raise ValueError("release tag mismatch")
        files={item["path"]:item for item in resources["files"]}
        if len(files)!=len(resources["files"]):
            raise ValueError("duplicate release resources")
        for name in ("tools/maef-runtime/maef-runtime.mjs","packages/maef-cli/dist/cli.js"):
            target=(root/"app"/name).resolve()
            if not target.is_relative_to((root/"app").resolve()):
                raise ValueError("release resource escaped app")
            raw=target.read_bytes();expected=files[name]
            if len(raw)!=expected["bytes"] or hashlib.sha256(raw).hexdigest()!=expected["sha256"]:
                raise ValueError("release resource digest mismatch")
        launcher=path.read_bytes()
        if b"maef-runtime.mjs" not in launcher:
            raise ValueError("release launcher mismatch")
        return ReleaseIdentity(root=str(root),entry=str(path),tag=version["tag"],version=version["version"],
            commit=version["commit"],resources_digest=hashlib.sha256(resource_raw).hexdigest(),
            launcher_digest=hashlib.sha256(launcher).hexdigest())
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise ReleaseError("release_identity_invalid","发行包身份或所用资源校验失败，未派发命令") from exc


def query_command(identity,argv):
    if not isinstance(argv,list) or any(not isinstance(arg,str) for arg in argv):
        raise ReleaseError("release_argument_invalid","发行命令要求字符串参数数组")
    queries={"status","budget-status","report","evidence","requests"}
    if argv!=["help"] and not (len(argv)>=2 and argv[0]=="work-loop" and argv[1] in queries):
        raise ReleaseError("release_command_unavailable","当前发行接缝仅开放帮助和轮次只读查询；执行/续跑/取消尚未开放")
    if any(arg in {"--out","--out-dir","--snapshot","--ledger"} or any(arg.startswith(p+"=") for p in ("--out","--out-dir","--snapshot","--ledger")) for arg in argv):
        raise ReleaseError("release_query_write_denied","只读查询不允许写出参数")
    values=[identity.entry,*argv]
    if any(not isinstance(arg,str) or any(char in arg for char in '\r\n\0"%!^&|<>') for arg in values):
        raise ReleaseError("release_argument_invalid","发行命令参数含不支持的命令解释字符，未派发")
    return '"'+' '.join('"'+arg+'"' for arg in values)+'"'


def run_query(identity,argv,timeout,*,node="node",cwd=None,runtime_root,workspace):
    command=query_command(identity,argv)
    if os.name!="nt":
        raise ReleaseError("release_platform_unsupported","本发行入口仅支持Windows")
    if not math.isfinite(timeout) or timeout<=0:
        raise ReleaseError("release_timeout_invalid","查询超时必须为有限正数")
    root=Path(identity.root).resolve();home=Path(runtime_root).resolve();work=Path(workspace).resolve()
    if (home.is_relative_to(root) or work.is_relative_to(root) or root.is_relative_to(home) or root.is_relative_to(work)
            or home.is_relative_to(work) or work.is_relative_to(home)):
        raise ReleaseError("release_roots_overlap","发行目录、业务工作区和运行数据根必须分离")
    node_path=shutil.which(node)
    if node_path is None or Path(node_path).name.lower() not in {"node","node.exe"}:
        raise ReleaseError("release_node_unavailable","公开发行入口所需Node不可用")
    env={k.upper():v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR","SYSTEMDRIVE","PATH","PATHEXT","TEMP","TMP"}}
    env["PATH"]=str(Path(node_path).parent)+os.pathsep+env.get("PATH",env.get("Path",""))
    env.update(MAEF_HOME=str(home),MAEF_WORKSPACE=str(work),USERPROFILE=str(home/"query-profile"),
        MAEF_OPENCODE_URL="http://127.0.0.1:9",MAEF_OPENCODE_PASSWORD="oneagent-offline-query")
    cmd=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32/cmd.exe"
    try:
        result=subprocess.run('"'+str(cmd)+'" /d /v:off /s /c '+command,executable=str(cmd),cwd=str(cwd or root),env=env,
            capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=min(timeout,30))
    except subprocess.TimeoutExpired as exc:
        raise ReleaseError("release_timeout_unknown","发行查询超时；结果未知，不重试，也不声称后代进程已取消") from exc
    except OSError as exc:
        raise ReleaseError("release_process_unavailable","发行查询进程未能返回可核对结果") from exc
    return result.returncode,result.stdout or "",result.stderr or ""


class ReleaseQueryObservation(Record):
    argv: tuple[str,...]
    exit_code: int = Field(strict=True)
    outcome: Literal["ok","not_finished","invalid","refused","error"]
    data: dict[str,JsonValue]
    stderr: str


class ReleaseProbeReport(Record):
    identity: ReleaseIdentity
    observations: tuple[ReleaseQueryObservation,...]
    runtime_root: str
    release_files_unchanged: bool = Field(strict=True)
    real_round_started: Literal[False] = False
    business_verification: Literal["not_evaluated"] = "not_evaluated"
