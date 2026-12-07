"""MAEF 客户端：进程外调用 MAEF 的固定入口。

这一层只做四件事，别的都不做：

1. **拼命令**：按备忘里的命令名与参数拼 argv（不臆造参数）；
2. **跑进程**：仅发行包 `bin/maef.cmd`；本期真实传输只开放查询，超时不重试；
3. **解析输出**：只解析 stdout 的 JSON；**stderr 一律忽略**
   （Node 的 SQLite 实验性警告打在那里，它不是失败信号）；
4. **分类结果**：按退出码分类，**1 与 3 都是合法结果**，如实呈报。

**绝不自行重试**——被拒/失败是合法结果，重发等于把一次尝试变成两次，
违反 MAEF"同一轮次只有一次尝试"的纪律。

传输方式（transport）抽出来是为了让**离线假 MAEF 替身**能顶上来：
真身是进程外 CLI，替身是进程内的状态机，两者产出同样的结构，
适配层的代码路径两边都能验证。
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

# MAEF 的退出码统一口径（见调用面备忘）
EXIT_OK = 0  # 成功
EXIT_NOT_FINISHED = 1  # 这一轮没跑完——合法结果
EXIT_INVALID = 2  # 用法错（参数不对）——这是适配层自己的 bug
EXIT_REFUSED = 3  # 拒绝 / 没读到——合法结果

# 结果分类
OUTCOME_OK = "ok"
OUTCOME_NOT_FINISHED = "not_finished"
OUTCOME_REFUSED = "refused"
OUTCOME_INVALID = "invalid"
OUTCOME_TIMEOUT = "timeout"
OUTCOME_ERROR = "error"

# 分类到"是不是合法结果"。1 与 3 都是合法结果，要如实呈报。
LEGAL_OUTCOMES = (OUTCOME_OK, OUTCOME_NOT_FINISHED, OUTCOME_REFUSED)


class MaefError(RuntimeError):
    """调用 MAEF 失败（用法错、超时、进程起不来等）。

    **被拒与没跑完不走这里**——那两个是合法结果，用返回值表达。
    """

    def __init__(self,message,*,code="maef_error",called: bool | None = None):
        self.called=called
        self.code=code
        super().__init__(message)


@dataclass
class MaefResult:
    """一次 MAEF 调用的结果。"""

    outcome: str
    exit_code: int
    data: dict[str, Any] = field(default_factory=dict)
    stderr: str = ""
    duration_s: float = 0.0
    argv: list[str] = field(default_factory=list)
    # 这一次是不是真的调到了 MAEF。
    # 本地按契约拦下（参数不合规、禁止的参数）时为 False——
    # 那说明请求**根本没发出去**，不该算一次尝试。
    called: bool = True

    @property
    def ok(self) -> bool:
        return self.outcome == OUTCOME_OK

    @property
    def legal(self) -> bool:
        """是不是合法结果（该如实呈报，而不是重试）。"""
        return self.outcome in LEGAL_OUTCOMES

    @property
    def refused(self) -> bool:
        return self.outcome == OUTCOME_REFUSED

    @property
    def reason(self) -> str:
        """一句人话：这一轮结果意味着什么。"""
        reason = str(self.data.get("reason") or "").strip()
        if reason:
            return reason
        return {
            OUTCOME_OK: "调用成功（不表示轮次完成或验收通过）",
            OUTCOME_NOT_FINISHED: "这一轮没跑完",
            OUTCOME_REFUSED: "被拒绝",
            OUTCOME_INVALID: "用法不对（适配层的问题）",
            OUTCOME_TIMEOUT: "调用超时",
            OUTCOME_ERROR: "调用出错",
        }.get(self.outcome, "未知结果")

    def as_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "exit_code": self.exit_code,
            "ok": self.ok,
            "legal": self.legal,
            "called": self.called,
            "reason": self.reason,
            "data": dict(self.data),
            "duration_s": round(self.duration_s, 3),
        }


class MaefTransport(Protocol):
    """传输方式：跑一条命令，回报退出码与两个流。"""

    def run(self, argv: list[str], timeout: float) -> tuple[int, str, str]: ...


@dataclass
class ProcessTransport:
    """真身：进程外跑 MAEF CLI。"""

    node: str = "node"
    cli_path: Path | str = ""
    cwd: Path | str | None = None

    runtime_root: Path | str | None = None
    workspace: Path | str | None = None
    release_tag: str | None = None

    def run(self, argv: list[str], timeout: float) -> tuple[int, str, str]:
        from .release import inspect_release,run_query,ReleaseError
        from ...settings import get_settings
        try:
            identity=inspect_release(self.cli_path,self.release_tag)
            settings=get_settings()
            return run_query(identity,argv,timeout,node=self.node,cwd=self.cwd,
                runtime_root=self.runtime_root or settings.tenant_home/"maef-release-query",
                workspace=self.workspace or settings.project_root)
        except ReleaseError as exc:
            raise MaefError(str(exc),code=exc.code,called=False if exc.code not in {"release_timeout_unknown","release_process_unavailable"} else None) from exc


class MaefClient:
    """MAEF 的固定入口客户端。

    用法：先 `prepare` 冻结材料，再 `plan` 检查，再 `run` 跑一次，
    要接着跑就 `resume`（带主人的话），之后 `report` / `report-digest` 读结论。

    纪律（继承自 MAEF，不许弱化）：
    - 目标在创建时绑定：调用方只能报操作名与决定引用；
    - 决定一次性消费；
    - 报告只读；
    - 轮次不可重发：同一轮次只有一次尝试，**本客户端绝不自行重试**。
    """

    def __init__(
        self,
        transport: MaefTransport | None = None,
        *,
        timeout: float | None = None,
    ):
        cfg = _maef_settings()
        if transport is None:
            transport = ProcessTransport(
                node=str(cfg.get("node", "node") or "node"),
                cli_path=_cli_path_from_env(),
                release_tag=cfg.get("release_tag") or None,
                runtime_root=cfg.get("query_runtime_root") or None,
                workspace=cfg.get("query_workspace") or None,
            )
        self.transport: MaefTransport = transport
        self.timeout = float(
            timeout if timeout is not None else (cfg.get("timeout_seconds", 1800) or 1800)
        )

    # -- 底层调用 ---------------------------------------------------------

    def call(self, *args: str, timeout: float | None = None) -> MaefResult:
        """调一个 MAEF 入口。**只调一次，绝不重试。**"""
        argv = [str(a) for a in args]
        limit = float(timeout if timeout is not None else self.timeout)
        started = time.monotonic()
        try:
            code, stdout, stderr = self.transport.run(argv, limit)
        except MaefError as exc:
            if exc.called is not False:
                raise
            return MaefResult(outcome=OUTCOME_INVALID,exit_code=EXIT_INVALID,
                data={"ok":False,"reason":str(exc),"problem":exc.code},called=False,
                duration_s=time.monotonic()-started,argv=argv)
        elapsed = time.monotonic() - started
        data = _parse_stdout(stdout)
        outcome = _classify(code, data)
        return MaefResult(
            outcome=outcome,
            exit_code=code,
            data=data,
            stderr=stderr,
            duration_s=elapsed,
            argv=argv,
        )

    # -- 入口（每个入口的契约见 entries.py） ------------------------------

    def _invoke(self, key: str, values: dict[str, Any]) -> MaefResult:
        """按契约调一个入口：先本地校验，再发一次请求。

        - **本地不合规就不发**：禁止的参数、缺必填、互斥冲突——请求根本没出去，
          所以这**不算一次尝试**（`called=False`）；
        - **只发一次**：绝不重试。被拒与没跑完是合法结果，如实呈报。
        """
        from . import entries as entry_specs

        problems = entry_specs.check(key, values)
        if problems:
            return MaefResult(
                outcome=OUTCOME_INVALID,
                exit_code=EXIT_INVALID,
                data={
                    "ok": False,
                    "reason": "这个请求不合规，没有发出去：" + "；".join(problems),
                    "problems": problems,
                    "entry": key,
                },
                called=False,
            )
        spec = entry_specs.entry(key)
        argv = [*spec.command, *entry_specs.build_argv(key, values)]
        return self.call(*argv)

    def prepare(
        self,
        *,
        spec_file: Path | str,
        request_file: Path | str,
        role_models: Path | str | None = None,
        provider: str | None = None,
        model: str | None = None,
        choice_source: str | None = None,
        remember_model: bool = False,
    ) -> MaefResult:
        """冻结材料：原话（--request）＋ **JSON 轮次配置**（--spec）。

        两个文件都是真实 MAEF 的契约：
        - `--spec`：**JSON 轮次配置草案**（MAEF `package` 写出来的那一份），
          MAEF 按 `schemas/round-spec.schema.json` 校验它；给 Markdown 会被拒；
        - `--request`：**原话文本文件**，逐字落盘，MAEF 把它包进受管任务正文。

        `--role-models` 与 `--provider/--model` 不能同时给（MAEF 自己会拒，
        适配层提前拦下，不发请求）。模型选择必须写来源（`--choice-source`），
        否则 MAEF 判「模型没选」。
        """
        return self._invoke(
            "prepare",
            {
                "spec": spec_file,
                "request": request_file,
                "role_models": role_models,
                "provider": provider,
                "model": model,
                "choice_source": choice_source,
                "remember_model": remember_model,
            },
        )

    def package(
        self,
        *,
        profile: Path | str,
        run_id: str,
        project_dir: Path | str,
        native_binary: Path | str,
        instruction_file: Path | str,
        provider: str,
        model: str,
        instance_port: int,
        core_port: int,
        task_ref: str,
        runtime_root: Path | str | None = None,
        install_root: Path | str | None = None,
        project_ref: str | None = None,
        budget: int | None = None,
        accepted_risks: list[str] | None = None,
        accepted_dependency_exception: str | None = None,
        read_only_write: list[str] | None = None,
        vendor_call_target: list[str] | None = None,
        exclude_command: list[str] | None = None,
    ) -> MaefResult:
        """备料：让 MAEF 按**常设授权档**生成这一轮的草案（轮次配置 ＋ 受管配置）。

        这一步不做模型调用、不读凭证、不启动进程；它只把主人的授权档、
        任务卡与运行时事实落成一份可核对的材料。

        **任务卡必填**（`--task-ref`）：MAEF 那边没有默认卡，
        默认卡是另一个目标的卡，跑它就是做另一个目标的事。
        """
        return self._invoke(
            "package",
            {
                "profile": profile,
                "run_id": run_id,
                "project_dir": project_dir,
                "native_binary": native_binary,
                "instruction_file": instruction_file,
                "provider": provider,
                "model": model,
                "instance_port": instance_port,
                "core_port": core_port,
                "task_ref": task_ref,
                "runtime_root": runtime_root,
                "install_root": install_root,
                "project_ref": project_ref,
                "budget": budget,
                "accepted_risks": (
                    ",".join(accepted_risks) if accepted_risks else None
                ),
                "accepted_dependency_exception": accepted_dependency_exception,
                "read_only_write": read_only_write,
                "vendor_call_target": vendor_call_target,
                "exclude_command": exclude_command,
            },
        )

    def approval(
        self,
        *,
        spec_file: Path | str,
        owner_words_file: Path | str,
        answer_source: str,
        out_file: Path | str,
        owner_decision: str | None = None,
        accepted_risks: list[str] | None = None,
        accepted_dependency_exception: str | None = None,
    ) -> MaefResult:
        """生成批准记录：绑定**冻结的**轮次配置与**主人的原话**。

        批准记录**永远不由助手代签**：主人的话是文件，答案是来源。
        """
        return self._invoke(
            "approval",
            {
                "spec": spec_file,
                "owner_words": owner_words_file,
                "answer_source": answer_source,
                "out": out_file,
                "owner_decision": owner_decision,
                "accepted_risks": (
                    ",".join(accepted_risks) if accepted_risks else None
                ),
                "accepted_dependency_exception": accepted_dependency_exception,
            },
        )

    def plan(
        self, *, spec_file: Path | str, approval_file: Path | str
    ) -> MaefResult:
        """检查该轮次（无副作用：不启动进程、不开端口、不读凭证、不写文件）。"""
        return self._invoke(
            "plan", {"spec": spec_file, "approval": approval_file}
        )

    def run(
        self, *, spec_file: Path | str, approval_file: Path | str
    ) -> MaefResult:
        """跑**一次**尝试。被拒/失败是合法结果，如实呈报，不重发。"""
        return self._invoke(
            "run", {"spec": spec_file, "approval": approval_file}
        )

    def resume(
        self,
        *,
        spec_file: Path | str,
        approval_file: Path | str,
        note: str,
        budget_grant: Path | str | None = None,
        release: str | None = None,
    ) -> MaefResult:
        """把主人的话交回**同一轮次**（不消耗第二次尝试）。

        `note` 必填——不带主人的话，MAEF 会拒（MAEFRUN-RSM-001）；
        适配层提前拦下，不发请求。
        """
        return self._invoke(
            "resume",
            {
                "spec": spec_file,
                "approval": approval_file,
                "note": note,
                "budget_grant": budget_grant,
                "release": release,
            },
        )

    # -- 读类入口 ---------------------------------------------------------

    def report(
        self, *, spec_file: Path | str, run_id: str | None = None
    ) -> MaefResult:
        """读这一轮的结果（只读，不重新计数、不重新判定）。"""
        return self._invoke("report", {"spec": spec_file, "run_id": run_id})

    def report_digest(
        self,
        *,
        spec_file: Path | str,
        run_id: str | None = None,
        out_dir: Path | str | None = None,
        summary_cap: int | None = None,
    ) -> MaefResult:
        """读报告摘要（结论 + 全文指针；全文仍在台账里）。"""
        return self._invoke(
            "report_digest",
            {
                "spec": spec_file,
                "run_id": run_id,
                "out_dir": out_dir,
                "summary_cap": summary_cap,
            },
        )

    def evidence(self, *, spec_file: Path | str) -> MaefResult:
        """证据：角色声称的 vs 运行时记录的。"""
        return self._invoke("evidence", {"spec": spec_file})

    def status(self, *, run_id: str, run_dir: Path | str | None = None) -> MaefResult:
        """这一轮现在什么状态。"""
        return self._invoke("status", {"run_id": run_id, "run_dir": run_dir})

    def budget_status(
        self, *, run_id: str, run_dir: Path | str | None = None
    ) -> MaefResult:
        """这一轮的预算。"""
        return self._invoke("budget_status", {"run_id": run_id, "run_dir": run_dir})

    # -- 工程事实与接续 ---------------------------------------------------

    def build_context(
        self,
        *,
        project: Path | str,
        task: str | None = None,
        ac: str | None = None,
        session: str | None = None,
    ) -> MaefResult:
        """按任务取工程事实（每条事实带来源与版本）。

        `--task` 与 `--ac` 至少要给一个——不给就取不到任何东西，
        适配层提前拦下（MAEF 也会退 2）。
        """
        return self._invoke(
            "build_context",
            {"project": project, "task": task, "ac": ac, "session": session},
        )

    def build_handoff(
        self,
        *,
        project: Path | str,
        task: str | None = None,
        spec: Path | str | None = None,
        out_file: Path | str | None = None,
        session: str | None = None,
    ) -> MaefResult:
        """取接续信息。

        注意：MAEF 的 `build-handoff` **默认给的是文本渲染**，不是 JSON；
        给了 `--out` 才会把接续包写进文件、stdout 给一份 JSON 摘要。
        适配层不假装它是 JSON：解析不出来就如实记成文本。
        """
        return self._invoke(
            "build_handoff",
            {
                "project": project,
                "task": task,
                "spec": spec,
                "out": out_file,
                "session": session,
            },
        )

    def build_gate(
        self, *, project: Path | str, run_id: str | None = None, full: bool = False
    ) -> MaefResult:
        """门禁：结论、失败的门、完整性标记、证据路径。

        **读不到报告 ≠ 通过**（退出码 3）。这一条不能糊弄。
        """
        return self._invoke(
            "build_gate",
            {"project": project, "run_id": run_id, "full": full},
        )

    # -- 控制面 -----------------------------------------------------------

    def build_control_report(
        self, *, spec_file: Path | str, previous_fingerprint: str | None = None
    ) -> MaefResult:
        """控制面只读报告（目标在创建时绑定，报告只读）。"""
        return self._invoke(
            "build_control_report",
            {"spec": spec_file, "previous_fingerprint": previous_fingerprint},
        )

    def build_control_resume(
        self,
        *,
        spec_file: Path | str,
        decision: str,
        approval: Path | str | None = None,
        approvals_dir: Path | str | None = None,
    ) -> MaefResult:
        """带决定引用继续原轮次（决定跨进程只能消费一次）。

        **不得指向别的轮次**——目标在创建时已绑定。
        **不得指定决定来源**——`approvals_dir` 本地就拦下，请求根本不发出去。
        """
        return self._invoke(
            "build_control_resume",
            {
                "spec": spec_file,
                "decision": decision,
                "approval": approval,
                "approvals_dir": approvals_dir,
            },
        )

    def build_control_decision_draft(
        self, *, spec_file: Path | str, out_file: Path | str
    ) -> MaefResult:
        """生成决定草案（绝不覆盖已存在的文件）。"""
        return self._invoke(
            "build_control_decision_draft",
            {"spec": spec_file, "out": out_file},
        )

    # -- 契约查询 ---------------------------------------------------------

    @staticmethod
    def contracts() -> list[dict[str, Any]]:
        """全部入口的契约（能传什么 / 不能做什么 / 失败语义）。"""
        from . import entries as entry_specs

        return [entry_specs.describe(key) for key in entry_specs.ENTRIES]


# --------------------------------------------------------------------------
# 内部工具
# --------------------------------------------------------------------------


def _maef_settings() -> dict[str, Any]:
    """MAEF 适配层配置（读不到就当空）。"""
    try:
        from ...settings import load_maef_config

        cfg = load_maef_config() or {}
        return dict(cfg.get("maef") or {})
    except Exception:  # noqa: BLE001  配置读不到就当没配
        return {}


def _cli_path_from_env() -> str:
    """MAEF CLI 路径（环境变量优先，配置文件次之）。"""
    import os

    env = os.environ.get("AP_MAEF_CLI", "").strip()
    if env:
        return env
    return str(_maef_settings().get("cli_path", "") or "")


def _parse_stdout(stdout: str) -> dict[str, Any]:
    """解析 stdout 的 JSON。

    stdout 不是合法 JSON 时**不当作失败**——MAEF 有些命令给的是文本渲染。
    这时把原文放进 `text` 字段，让上层自己判断。
    """
    raw = (stdout or "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {"text": raw}
    if isinstance(parsed, dict):
        return parsed
    return {"data": parsed}


def _classify(exit_code: int, data: dict[str, Any]) -> str:
    """按退出码分类结果。"""
    if exit_code == EXIT_OK:
        # MAEF 的拒绝有时也走 0（payload 里带 refused）——照它的说法来
        if data.get("refused") is True:
            return OUTCOME_REFUSED
        return OUTCOME_OK
    if exit_code == EXIT_NOT_FINISHED:
        return OUTCOME_NOT_FINISHED
    if exit_code == EXIT_INVALID:
        return OUTCOME_INVALID
    if exit_code == EXIT_REFUSED:
        return OUTCOME_REFUSED
    return OUTCOME_ERROR
