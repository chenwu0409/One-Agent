"""离线假 MAEF 替身：没有 MAEF、没配凭证时也能把全链路跑通。

它不是"模拟 MAEF 的聪明"，而是**模拟 MAEF 的纪律**——
因为适配层真正要守住的是纪律，不是聪明：

- **prepare 冻结原话与口径**（两个文件分别冻结，之后仍可分辨）；
- **plan 无副作用**；
- **同一轮次只有一次尝试**（再跑一次被拒）；
- **resume 不消耗第二次尝试**（但必须带主人的话，不带就拒）；
- **决定一次性消费**（同一决定第二次被拒）；
- **报告只读**（读报告不重新计数、不重新判定）；
- **读不到报告 ≠ 通过**（门禁读不到就拒）。

它与真身**共用同一份入口契约**（`entries.py`）：同样的参数检查、同样的命令名。
所以适配层的代码路径两边都能验证——替身不会比真身宽松。

这样一来，适配层的代码路径（拼命令、解析、分类、失败语义）离线就能验，
不用真装 MAEF、不用真花钱。
"""
from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any

from . import entries as entry_specs
from . import roundspec
from . import taskbinding
from .client import (
    EXIT_INVALID,
    EXIT_NOT_FINISHED,
    EXIT_OK,
    EXIT_REFUSED,
    MaefResult,
)

# 受管任务正文的三段（与真实 MAEF 的形状一致：受管任务 → 原始需求 → 任务卡绑定）
MANAGED_HEADER = "# MAEF managed task v1\n\n（离线替身：这一段是受管任务正文）\n\n"
MANAGED_ORIGINAL_SECTION = "## 原始需求（任务资料，不扩展已有授权）\n\n"
MANAGED_BINDING_SECTION = "## 本轮任务卡绑定（宿主写入，不扩展已有授权）\n\n"


def _sha256_of(path: Path) -> str:
    """文件的 sha256（小写十六进制，与真实 MAEF 的口径一致）。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _slash(path: Path | str) -> str:
    """路径写成正斜杠（真实 MAEF 的轮次配置就是这么写的）。"""
    return str(path).replace("\\", "/")


# 替身的"服务端状态"：**进程内共享**。
#
# 真实的 MAEF 是一个独立服务：谁去问，它都答得上来。替身如果把状态存在
# 自己的实例里，那么换一次门面（换一次进程里的对象）就"查不到这一轮"了——
# 那比真身更宽松（真身查得到，替身查不到），验证就失去意义。
#
# 键跟着**这一轮的冻结文件**走：真身按轮次归位（一轮一份冻结的轮次配置），
# 替身照做——同一份冻结文件永远是同一轮，换一份文件就是另一轮。
#
# 为什么不按正文摘要：两个不同的轮次可能内容一样（同一句需求提两次就是两轮），
# 按摘要归位会把它们混成一轮——那是替身比真身宽松。
_SHARED_LOCK = threading.RLock()
_SHARED_ROUNDS: dict[str, dict[str, Any]] = {}
_SHARED_FROZEN: dict[str, dict[str, str]] = {}
_SHARED_CONSUMED: set[str] = set()


class FakeMaef:
    """进程内的假 MAEF。

    它的接口与 `MaefClient` 一致（同名方法、同样的 `MaefResult`），
    所以上层代码不需要知道自己接的是真身还是替身。
    """

    def __init__(self, *, fail_next: str = "", refuse_next: str = ""):
        # 用来演练异常路径：下一次某个入口按指定方式失败
        self._fail_next = fail_next
        self._refuse_next = refuse_next
        # 轮次状态：spec 摘要 → 轮次记录（**进程内共享**，理由见上面的说明）
        self._rounds = _SHARED_ROUNDS
        # 已消费的决定
        self._consumed_decisions = _SHARED_CONSUMED
        # 冻结的材料：摘要 → {request, spec}
        self._frozen = _SHARED_FROZEN
        self.calls: list[dict[str, Any]] = []

    # -- 内部 -------------------------------------------------------------

    def _digest(self, text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    def _decision_key(self, decision: str) -> str:
        """决定的内容键：文件给内容、别的东西给字符串本身。"""
        from .ledger import content_key

        return content_key(decision)

    def _outcome_override(self, key: str) -> str:
        if self._fail_next == key:
            return "fail"
        if self._refuse_next == key:
            return "refuse"
        return ""

    def _result(
        self,
        key: str,
        data: dict[str, Any],
        *,
        exit_code: int = EXIT_OK,
        outcome: str = "ok",
    ) -> MaefResult:
        return MaefResult(outcome=outcome, exit_code=exit_code, data=data)

    def _guard(self, key: str, values: dict[str, Any]) -> MaefResult | None:
        """按契约检查一次调用；不合规就不往下走（与真身同一口径）。"""
        problems = entry_specs.check(key, values)
        if problems:
            return MaefResult(
                outcome="invalid",
                exit_code=EXIT_INVALID,
                data={
                    "ok": False,
                    "reason": "这个请求不合规，没有发出去：" + "；".join(problems),
                    "problems": problems,
                    "entry": key,
                },
                called=False,
            )
        self.calls.append({"entry": key, "values": dict(values)})
        return None

    def _round_key(self, spec_file: Path | str) -> str:
        """一轮的归位键：**运行目录 + 轮次号**（真身按轮次归位同一口径）。

        真身把一轮放在"运行目录 / 轮次号"下面，所以同一轮在哪问都是同一轮；
        换一个运行目录（另一个项目、另一套临时目录）就是另一轮。

        读不出轮次配置时退回按文件路径归位——那份材料没有冻结过，跑不了。
        """
        spec, _ = roundspec.load_round_spec(spec_file)
        if spec:
            return f"{spec.get('runtime_root', '')}|{spec.get('run_id', '')}"
        try:
            return str(Path(spec_file).resolve())
        except OSError:  # pragma: no cover - 极端路径
            return str(spec_file)

    def _round_for(self, spec_file: Path | str) -> dict[str, Any] | None:
        return self._rounds.get(self._round_key(spec_file))

    # -- 轮次的五个入口 ---------------------------------------------------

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
        """备料：按常设授权档生成草案轮次配置（与真身同一口径）。

        真身从授权档推导角色面与上限；替身也**读授权档**：
        授权档读不了、没有上限或没有三个角色 → 拒（不生成材料）。
        """
        guard = self._guard(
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
                "accepted_risks": accepted_risks,
                "accepted_dependency_exception": accepted_dependency_exception,
                "read_only_write": read_only_write,
                "vendor_call_target": vendor_call_target,
                "exclude_command": exclude_command,
            },
        )
        if guard is not None:
            return guard
        override = self._outcome_override("package")
        if override == "fail":
            return self._result(
                "package",
                {"ok": False, "reason": "备料没跑完（演练用）"},
                exit_code=EXIT_NOT_FINISHED,
                outcome="not_finished",
            )
        if override == "refuse":
            return self._result(
                "package",
                {"ok": False, "refused": True, "reason": "备料被拒绝（演练用）"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )

        profile_path = Path(profile)
        if not profile_path.exists():
            return self._result(
                "package",
                {"ok": False, "reason": f"常设授权档读不了：{profile_path}"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        try:
            grant = json.loads(profile_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return self._result(
                "package",
                {"ok": False, "reason": f"常设授权档不是 JSON：{exc}"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        if not isinstance(grant, dict) or not grant.get("ceiling") or not grant.get("roles"):
            return self._result(
                "package",
                {"ok": False, "reason": "常设授权档没有上限也没有角色"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        grant_roles = grant.get("roles") or {}
        faces: dict[str, dict[str, list[str]]] = {}
        for name in ("orchestrator", "builder", "guardian"):
            role = grant_roles.get(name)
            if not isinstance(role, dict):
                return self._result(
                    "package",
                    {"ok": False, "reason": f"常设授权档没有写角色：{name}"},
                    exit_code=EXIT_REFUSED,
                    outcome="refused",
                )
            faces[name] = {
                "read": [str(x) for x in (role.get("read") or [])],
                "write": [str(x) for x in (role.get("write") or [])],
                "commands": [str(x) for x in (role.get("commands") or [])],
                "network": [],
            }

        binary_path = Path(native_binary)
        instruction = Path(instruction_file)
        if not binary_path.exists() or not instruction.exists():
            return self._result(
                "package",
                {"ok": False, "reason": "运行时或指令文件读不了"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        binary_sha = _sha256_of(binary_path)
        instruction_sha = _sha256_of(instruction)

        project = Path(project_dir).resolve()
        install = Path(install_root).resolve() if install_root else project
        runtime = Path(runtime_root).resolve() if runtime_root else project
        ref = str(project_ref or "project").strip() or "project"
        run = str(run_id).strip()
        trial = runtime / "projects" / ref / "runs" / run
        package_root = trial / "materials"

        config_path = package_root / "config" / "work-loop.config.json"
        instance_config = package_root / "instance-config" / "opencode.json"
        spec_path = package_root / "spec" / "round-spec.json"
        role_models_path = package_root / "role-models.json"
        baseline_path = package_root / "plan" / "baseline-before.json"
        facts_path = package_root / "plan" / "package-facts.json"

        spec = {
            "schema_version": "0.1.0",
            "run_id": run,
            "project_dir": _slash(project),
            "install_root": _slash(install),
            "runtime_root": _slash(runtime),
            "project_ref": ref,
            "instance_port": int(instance_port),
            "core_port": int(core_port),
            "provider": {
                "id": str(provider),
                "model": str(model),
                "credential_env": f"{str(provider).upper().replace('-', '_')}_API_KEY",
                "config_path": _slash(instance_config),
                "native_binary": {"path": str(binary_path), "sha256": binary_sha},
            },
            "limits": {
                "budget": int(budget or 16),
                "wall_clock_ms": 10800000,
                "request_timeout_ms": 600000,
            },
            "materials": {
                "config": _slash(config_path),
                "instance_config": _slash(instance_config),
                "task_input": _slash(package_root / "tasks" / "owner-request.md"),
                "plan": _slash(package_root / "plan" / f"{run}-execution-plan.md"),
            },
            "roles": faces,
            "evidence_dir": _slash(trial / "evidence"),
            "temp_root": _slash(trial),
            "instance_data_dir": _slash(trial / "instance"),
            "attempt_ledger": _slash(trial / "run" / "attempt-ledger" / f"{run}-attempt.json"),
            "instruction_file": {"path": str(instruction), "sha256": instruction_sha},
            "hold_instruction_file": {
                "path": _slash(package_root / "held-instruction-file" / "AGENTS.md")
            },
            "accepted_risks": [str(x) for x in (accepted_risks or [])],
            "accepted_dependency_exception": str(
                accepted_dependency_exception or "none"
            ),
        }

        problems = roundspec.validate_round_spec(spec)
        if problems:
            return self._result(
                "package",
                {
                    "ok": False,
                    "reason": "生成的轮次配置不合契约：" + "；".join(problems),
                    "problems": problems,
                },
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )

        config = {
            "base_url": f"http://127.0.0.1:{int(instance_port)}",
            "password_env": "OPENCODE_PASSWORD",
            "project_dir": spec["project_dir"],
            "state_dir": _slash(trial / "run"),
            "provider_id": str(provider),
            "model_id": str(model),
            "task_ref": str(task_ref),
            "project_ref": ref,
            "provider_config_path": _slash(instance_config),
            "run_dir": _slash(trial / "run"),
            "task_input": "(由 work-loop prepare 冻结的受管任务正文)",
            "scope": {
                "budget": spec["limits"]["budget"],
                "wall_clock_ms": spec["limits"]["wall_clock_ms"],
                "request_timeout_ms": spec["limits"]["request_timeout_ms"],
                "directory": spec["project_dir"],
                "provider_id": str(provider),
                "model_id": str(model),
                "deny_all": False,
                "allowed_instruction_sources": "empty",
                "instruction_sources": [],
                "hold_instruction_file": True,
            },
            "policy": {"files": [], "commands": [], "network": [], "roles": faces},
        }
        role_models = {
            name: {"provider_id": str(provider), "model_id": str(model)}
            for name in ("orchestrator", "builder", "guardian")
        }
        instance = {
            "$schema": "https://opencode.ai/config.json",
            "providers": {
                str(provider): {
                    "name": str(provider),
                    "canonical": str(provider),
                    "env": [spec["provider"]["credential_env"]],
                    "settings": {"apiKey": "{env:" + spec["provider"]["credential_env"] + "}"},
                    "models": {str(model): {}},
                }
            },
        }
        baseline = {"roots": [], "files": {}, "shape": "roots"}
        facts = {
            "run_id": run,
            "profile_id": str(grant.get("profile_id") or ""),
            "profile_file": str(profile_path),
            "project_dir": spec["project_dir"],
            "install_root": spec["install_root"],
            "runtime_root": spec["runtime_root"],
            "project_ref": ref,
            "instance_port": int(instance_port),
            "core_port": int(core_port),
            "budget": spec["limits"]["budget"],
            "provider_id": str(provider),
            "model_id": str(model),
            "credential_env": spec["provider"]["credential_env"],
            "native_binary_sha256": binary_sha,
            "instruction_file_sha256": instruction_sha,
            "roles": {
                name: {k: len(v) for k, v in face.items()} for name, face in faces.items()
            },
            "grant_within": True,
            "grant_differences": [],
            "grant_outside_ceiling": [],
        }

        targets = [spec_path, config_path, instance_config, role_models_path, baseline_path, facts_path]
        existing = [str(p) for p in targets if p.exists()]
        if existing:
            return self._result(
                "package",
                {
                    "ok": False,
                    "reason": f"这一轮的材料已经有了 {len(existing)} 个文件，换一个目录再备料",
                },
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        try:
            for directory in (
                package_root / "spec",
                package_root / "config",
                package_root / "instance-config",
                package_root / "tasks",
                package_root / "plan",
            ):
                directory.mkdir(parents=True, exist_ok=True)
            spec_path.write_text(
                json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            config_path.write_text(
                json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            instance_config.write_text(
                json.dumps(instance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            role_models_path.write_text(
                json.dumps(role_models, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            baseline_path.write_text(
                json.dumps(baseline, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
            )
            facts_path.write_text(
                json.dumps(facts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        except OSError as exc:
            return self._result(
                "package",
                {"ok": False, "reason": f"这一轮的材料写不下去：{exc}"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )

        return self._result(
            "package",
            {
                "ok": True,
                "specFile": str(spec_path),
                "configFile": str(config_path),
                "roleModelsFile": str(role_models_path),
                "baselineFile": str(baseline_path),
                "factsFile": str(facts_path),
                "facts": facts,
            },
        )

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
        """冻结材料：**按真实 MAEF 的契约校验**（不合规就拒，替身不比真身宽松）。

        真身做的事，替身都做：
        - 轮次配置必须是**合法的 JSON 轮次配置**（`readRoundSpec()` 的口径）；
        - 任务卡必须在项目账本里、没关闭、带验收条目；
        - 受管目录已经存在 → 拒（不覆盖既有材料）；
        - 冻结之后产出 `managed/` 下的四份材料，并给出 `spec_file` 与摘要。
        """
        guard = self._guard(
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
        if guard is not None:
            return guard
        override = self._outcome_override("prepare")
        if override == "fail":
            return self._result(
                "prepare",
                {"ok": False, "reason": "冻结材料没跑完（演练用）"},
                exit_code=EXIT_NOT_FINISHED,
                outcome="not_finished",
            )
        if override == "refuse":
            return self._result(
                "prepare",
                {"ok": False, "refused": True, "reason": "材料被拒绝（演练用）"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )

        refused = self._result(
            "prepare",
            {
                "ok": False,
                "problem": "prepare_refused",
                "spec_file": None,
                "package_digest": None,
                "approval_created": False,
            },
            exit_code=EXIT_REFUSED,
            outcome="refused",
        )

        spec, spec_problems = roundspec.load_round_spec(spec_file)
        if spec is None:
            return refused
        request = Path(request_file)
        if not request.exists():
            return self._result(
                "prepare",
                {"ok": False, "reason": f"原话文件不存在：{request}"},
                exit_code=EXIT_INVALID,
                outcome="invalid",
            )
        config_path = Path(str(spec["materials"]["config"]))
        if not config_path.exists():
            return refused
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return refused
        task_ref = str(config.get("task_ref") or "").strip()
        binding, problem, detail = taskbinding.read_task_binding(
            str(spec["project_dir"]), task_ref, install_root=str(spec.get("install_root") or "")
        )
        if binding is None:
            return self._result(
                "prepare",
                {
                    "ok": False,
                    "problem": problem,
                    "detail": detail,
                    "spec_file": None,
                    "package_digest": None,
                    "approval_created": False,
                },
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        if not str(choice_source or "").strip():
            return self._result(
                "prepare",
                {
                    "ok": False,
                    "problem": "model_selection_required",
                    "spec_file": None,
                    "package_digest": None,
                    "approval_created": False,
                },
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )

        request_text = request.read_text(encoding="utf-8")
        task = (
            MANAGED_HEADER
            + MANAGED_ORIGINAL_SECTION
            + request_text
            + "\n\n"
            + MANAGED_BINDING_SECTION
            + taskbinding.binding_text(binding)
            + "\n"
        )
        package_root = config_path.parent.parent
        managed = package_root / "managed"
        if managed.exists():
            return refused
        try:
            managed.mkdir(parents=True)
            task_file = managed / "task-input.md"
            managed_config = managed / "work-loop.config.json"
            prepared_spec = managed / "round-spec.json"
            instance_config = managed / "opencode.json"
            task_file.write_text(task, encoding="utf-8")
            frozen_config = {
                **config,
                "task_input": task,
                "provider_config_path": str(instance_config),
                "task_ref": binding.id,
                "task_card": {
                    "id": binding.id,
                    "title": binding.title,
                    "status": binding.status,
                    "ac_ids": list(binding.card_acceptance),
                },
                "acceptance_ac_ids": list(binding.acceptance),
            }
            managed_config.write_text(
                json.dumps(frozen_config, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            frozen_spec = {
                **spec,
                "materials": {
                    **spec["materials"],
                    "task_input": _slash(task_file),
                    "config": _slash(managed_config),
                    "instance_config": _slash(instance_config),
                },
            }
            prepared_spec.write_text(
                json.dumps(frozen_spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            instance_config.write_text(
                json.dumps({"providers": {}}, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError:
            return refused

        digest = self._digest(task + "\x00" + json.dumps(frozen_spec, sort_keys=True))
        key = self._digest(request_text + "\x00" + str(prepared_spec))
        self._frozen[key] = {
            "request": request_text,
            "spec": json.dumps(frozen_spec, ensure_ascii=False, indent=2),
        }
        # 轮次记录按**这一轮的冻结文件**归位（与真身按轮次归位同一口径）
        self._rounds[self._round_key(prepared_spec)] = {
            "run_id": str(spec["run_id"]),
            "package_digest": digest,
            "attempt_used": False,
            "resumes": 0,
            "decision": "",
        }
        return self._result(
            "prepare",
            {
                "ok": True,
                "problem": None,
                "spec_file": str(prepared_spec),
                "package_digest": digest,
                "approval_created": False,
                "model_selection": {
                    "provider_id": str(provider or spec["provider"]["id"]),
                    "model_id": str(model or spec["provider"]["model"]),
                    "source": str(choice_source),
                    "reused": False,
                    "reuse": "project" if remember_model else "once",
                },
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
        """批准记录：绑定冻结的轮次配置与**主人的原话**。

        助手不代签：主人的话必须是文件，答案必须有来源。记录已存在 → 拒。
        """
        guard = self._guard(
            "approval",
            {
                "spec": spec_file,
                "owner_words": owner_words_file,
                "answer_source": answer_source,
                "out": out_file,
                "owner_decision": owner_decision,
                "accepted_risks": accepted_risks,
                "accepted_dependency_exception": accepted_dependency_exception,
            },
        )
        if guard is not None:
            return guard
        spec, problems = roundspec.load_round_spec(spec_file)
        if spec is None:
            return self._result(
                "approval",
                {"ok": False, "reason": "冻结的轮次配置不合契约：" + "；".join(problems)},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        words_path = Path(owner_words_file)
        if not words_path.exists():
            return self._result(
                "approval",
                {"ok": False, "reason": f"主人的话读不了：{words_path}"},
                exit_code=EXIT_INVALID,
                outcome="invalid",
            )
        words = words_path.read_text(encoding="utf-8")
        if not words.strip():
            return self._result(
                "approval",
                {"ok": False, "reason": "批准记录里没有主人的话"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        if not str(answer_source or "").strip():
            return self._result(
                "approval",
                {"ok": False, "reason": "批准记录没有写答案的来源"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        out = Path(out_file)
        if out.exists():
            return self._result(
                "approval",
                {"ok": False, "reason": f"批准记录已存在，不覆盖：{out}"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        digest = self._digest(json.dumps(spec, sort_keys=True))
        record = {
            "schema": "maef.approval/1",
            "run_id": str(spec["run_id"]),
            "package_digest": digest,
            "spec_file": str(spec_file),
            "owner_words": words,
            "answer_source": str(answer_source),
            "owner_decision": str(owner_decision or ""),
            "accepted_risks": [str(x) for x in (accepted_risks or [])],
            "accepted_dependency_exception": str(
                accepted_dependency_exception or spec.get("accepted_dependency_exception") or "none"
            ),
            "self_signed": False,
        }
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(
                json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        except OSError as exc:
            return self._result(
                "approval",
                {"ok": False, "reason": f"批准记录写不下去：{exc}"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        return self._result(
            "approval",
            {
                "ok": True,
                "problem": None,
                "package_digest": digest,
                "out_file": str(out),
                "scope_facts": {},
            },
        )

    def _managed_problems(self, spec_file: Path | str) -> list[str]:
        """受管材料的一致性（真身 `checkManagedRound()` 的口径）。"""
        spec, problems = roundspec.load_round_spec(spec_file)
        if spec is None:
            return problems
        task_path = Path(str(spec["materials"]["task_input"]))
        config_path = Path(str(spec["materials"]["config"]))
        if not task_path.exists():
            return ["受管任务正文不在"]
        if not config_path.exists():
            return ["受管配置不在"]
        task = task_path.read_text(encoding="utf-8")
        if not task.startswith(MANAGED_HEADER):
            return ["受管任务正文的头不对"]
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return ["受管配置读不了"]
        if str(config.get("task_input") or "") != task:
            return ["受管配置里的任务正文与冻结的正文不一致"]
        return []

    def plan(
        self, *, spec_file: Path | str, approval_file: Path | str
    ) -> MaefResult:
        """检查该轮次：无副作用。"""
        guard = self._guard(
            "plan", {"spec": spec_file, "approval": approval_file}
        )
        if guard is not None:
            return guard
        appr = Path(approval_file)
        if not appr.exists():
            return self._result(
                "plan",
                {"ok": False, "reason": f"审批文件不存在：{appr}"},
                exit_code=EXIT_INVALID,
                outcome="invalid",
            )
        managed_problems = self._managed_problems(spec_file)
        if managed_problems:
            return self._result(
                "plan",
                {
                    "ok": False,
                    "reason": "受管材料不一致：" + "；".join(managed_problems),
                },
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        record = self._round_for(spec_file)
        return self._result(
            "plan",
            {
                "ok": True,
                "run_id": (record or {}).get("run_id", ""),
                "package_digest": (record or {}).get("package_digest", ""),
                "problems": [],
                "missing_materials": [],
                "attempt_ledger": {"used": 0, "reserved": 0},
                "attempt_reserved": False,
                "evidence_dir": "",
                "steps": ["冻结材料", "等待主人批准", "执行一次尝试", "出报告"],
            },
        )

    def run(
        self, *, spec_file: Path | str, approval_file: Path | str
    ) -> MaefResult:
        """跑一次尝试。同一轮次只有一次尝试——第二次被拒。"""
        guard = self._guard(
            "run", {"spec": spec_file, "approval": approval_file}
        )
        if guard is not None:
            return guard
        override = self._outcome_override("run")
        if override == "fail":
            return self._result(
                "run",
                {"ok": False, "reason": "这一轮没跑完（演练用）"},
                exit_code=EXIT_NOT_FINISHED,
                outcome="not_finished",
            )
        if override == "refuse":
            return self._result(
                "run",
                {"ok": False, "refused": True, "reason": "被拒绝（演练用）"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        spec = Path(spec_file)
        key = self._round_key(spec)
        record = self._rounds.get(key)
        if record is None:
            return self._result(
                "run",
                {
                    "ok": False,
                    "refused": True,
                    "reason": "这一轮没有冻结材料，跑不了",
                },
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        if record.get("attempt_used"):
            return self._result(
                "run",
                {
                    "ok": False,
                    "refused": True,
                    "reason": "这一轮次的尝试已经用掉了，不能再跑一次",
                },
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        run_id = record["run_id"]
        record["attempt_used"] = True
        return self._result(
            "run",
            {
                "ok": True,
                "mode": "run",
                "run_id": run_id,
                "package_digest": record.get("package_digest", ""),
                "steps": ["执行一次尝试"],
                "failures": [],
                "violations": [],
            },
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
        """接着原轮次跑：不消耗第二次尝试，但必须带主人的话。"""
        guard = self._guard(
            "resume",
            {
                "spec": spec_file,
                "approval": approval_file,
                "note": note,
                "budget_grant": budget_grant,
                "release": release,
            },
        )
        if guard is not None:
            return guard
        if not str(note or "").strip():
            return self._result(
                "resume",
                {"ok": False, "refused": True, "reason": "必须带主人的话才能续跑"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        spec = Path(spec_file)
        key = self._round_key(spec)
        record = self._rounds.get(key)
        if record is None:
            return self._result(
                "resume",
                {"ok": False, "refused": True, "reason": "找不到这一轮次"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        record["resumes"] = int(record.get("resumes", 0)) + 1
        return self._result(
            "resume",
            {
                "ok": True,
                "mode": "resume",
                "run_id": record["run_id"],
                "package_digest": record.get("package_digest", ""),
                "note": str(note),
                "budget_grant": str(budget_grant or ""),
                "release": str(release or ""),
            },
        )

    # -- 读类入口 ---------------------------------------------------------

    def report(
        self, *, spec_file: Path | str, run_id: str | None = None
    ) -> MaefResult:
        """读这一轮的结果（只读）。"""
        guard = self._guard("report", {"spec": spec_file, "run_id": run_id})
        if guard is not None:
            return guard
        record = self._round_for(spec_file)
        if record is None:
            return self._result(
                "report",
                {"ok": False, "reason": "这一轮还没有跑过"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        return self._result(
            "report",
            {
                "ok": True,
                "run_id": record["run_id"],
                "summary": "离线替身跑完的一轮",
                "conclusion": "通过",
                "attempt_used": True,
                "resumes": record.get("resumes", 0),
            },
        )

    def report_digest(
        self,
        *,
        spec_file: Path | str,
        run_id: str | None = None,
        out_dir: Path | str | None = None,
        summary_cap: int | None = None,
    ) -> MaefResult:
        """报告摘要：结论 + 全文指针。"""
        guard = self._guard(
            "report_digest",
            {
                "spec": spec_file,
                "run_id": run_id,
                "out_dir": out_dir,
                "summary_cap": summary_cap,
            },
        )
        if guard is not None:
            return guard
        record = self._round_for(spec_file)
        if record is None:
            return self._result(
                "report-digest",
                {"ok": False, "reason": "这一轮还没有跑过"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        return self._result(
            "report-digest",
            {
                "ok": True,
                "run_id": record["run_id"],
                "digests": [
                    {
                        "run_id": record["run_id"],
                        "summary": "离线替身跑完的一轮",
                        "full_text_pointer": f"ledger://{record['run_id']}/report",
                    }
                ],
            },
        )

    def evidence(self, *, spec_file: Path | str) -> MaefResult:
        """证据：角色声称的 vs 运行时记录的。"""
        guard = self._guard("evidence", {"spec": spec_file})
        if guard is not None:
            return guard
        record = self._round_for(spec_file)
        return self._result(
            "evidence",
            {
                "ok": True,
                "run_id": (record or {}).get("run_id", ""),
                "claimed": [],
                "recorded": [],
            },
        )

    def status(self, *, run_id: str, run_dir: Path | str | None = None) -> MaefResult:
        """这一轮现在什么状态。"""
        guard = self._guard("status", {"run_id": run_id, "run_dir": run_dir})
        if guard is not None:
            return guard
        for record in self._rounds.values():
            if record["run_id"] == run_id:
                return self._result(
                    "status",
                    {
                        "ok": True,
                        "run_id": run_id,
                        "status": "done" if record.get("attempt_used") else "running",
                        "attempt_used": record.get("attempt_used", False),
                        "resumes": record.get("resumes", 0),
                        "evidence_path": f"ledger://{run_id}/evidence",
                    },
                )
        return self._result(
            "status",
            {"ok": False, "reason": f"找不到轮次：{run_id}"},
            exit_code=EXIT_REFUSED,
            outcome="refused",
        )

    def budget_status(
        self, *, run_id: str, run_dir: Path | str | None = None
    ) -> MaefResult:
        """这一轮的预算。"""
        guard = self._guard(
            "budget_status", {"run_id": run_id, "run_dir": run_dir}
        )
        if guard is not None:
            return guard
        return self._result(
            "budget-status",
            {"ok": True, "run_id": run_id, "cost": 0, "calls": 0},
        )

    # -- 工程事实与接续 ---------------------------------------------------

    def build_context(
        self,
        *,
        project: Path | str,
        task: str | None = None,
        ac: str | None = None,
        session: str | None = None,
    ) -> MaefResult:
        """按任务取工程事实。"""
        guard = self._guard(
            "build_context",
            {"project": project, "task": task, "ac": ac, "session": session},
        )
        if guard is not None:
            return guard
        if not task and not ac:
            return self._result(
                "build-context",
                {"ok": False, "reason": "要指定任务（--task）或验收条目（--ac）"},
                exit_code=EXIT_INVALID,
                outcome="invalid",
            )
        return self._result(
            "build-context",
            {
                "ok": True,
                "task": task or "",
                "ac": ac or "",
                "facts": [
                    {
                        "kind": "task_card",
                        "summary": "离线替身提供的任务卡",
                        "source": "fake-maef",
                        "version": "1",
                    }
                ],
            },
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
        """接续信息。"""
        guard = self._guard(
            "build_handoff",
            {
                "project": project,
                "task": task,
                "spec": spec,
                "out": out_file,
                "session": session,
            },
        )
        if guard is not None:
            return guard
        return self._result(
            "build-handoff",
            {
                "ok": True,
                "task": task or "",
                "handoff": "离线替身提供的接续包",
                "facts": [],
            },
        )

    def build_gate(
        self, *, project: Path | str, run_id: str | None = None, full: bool = False
    ) -> MaefResult:
        """门禁：读不到报告 ≠ 通过。"""
        guard = self._guard(
            "build_gate", {"project": project, "run_id": run_id, "full": full}
        )
        if guard is not None:
            return guard
        if not run_id:
            return self._result(
                "build-gate",
                {"ok": False, "reason": "没有轮次编号，读不到报告"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        found = None
        for record in self._rounds.values():
            if record["run_id"] == run_id:
                found = record
                break
        if found is None:
            return self._result(
                "build-gate",
                {"ok": False, "reason": f"读不到轮次 {run_id} 的报告"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        return self._result(
            "build-gate",
            {
                "ok": True,
                "run_id": run_id,
                "conclusion": "通过",
                "failed_gates": [],
                "integrity": "完整",
                "evidence_path": f"ledger://{run_id}/evidence",
            },
        )

    # -- 控制面 -----------------------------------------------------------

    def build_control_report(
        self, *, spec_file: Path | str, previous_fingerprint: str | None = None
    ) -> MaefResult:
        """控制面只读报告。"""
        guard = self._guard(
            "build_control_report",
            {"spec": spec_file, "previous_fingerprint": previous_fingerprint},
        )
        if guard is not None:
            return guard
        record = self._round_for(spec_file)
        return self._result(
            "build-control:report",
            {
                "ok": True,
                "run_id": (record or {}).get("run_id", ""),
                "target_bound": True,
                "consumed_decisions": sorted(self._consumed_decisions),
            },
        )

    def build_control_resume(
        self,
        *,
        spec_file: Path | str,
        decision: str,
        approval: Path | str | None = None,
        approvals_dir: Path | str | None = None,
    ) -> MaefResult:
        """带决定继续原轮次：决定**只能消费一次**。"""
        guard = self._guard(
            "build_control_resume",
            {
                "spec": spec_file,
                "decision": decision,
                "approval": approval,
                "approvals_dir": approvals_dir,
            },
        )
        if guard is not None:
            return guard
        # 锁跟着决定的**内容**走，不跟文件名走（与 MAEF 同一口径）：
        # 改过内容的决定算新决定，同名不同内容不会互相顶掉。
        key = self._decision_key(str(decision))
        if key in self._consumed_decisions:
            return self._result(
                "build-control:resume",
                {
                    "ok": False,
                    "refused": True,
                    "reason": "这个决定已经被消费过了",
                },
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        self._consumed_decisions.add(key)
        record = self._round_for(spec_file)
        return self._result(
            "build-control:resume",
            {
                "ok": True,
                "run_id": (record or {}).get("run_id", ""),
                "decision": str(decision),
                "consumed": True,
            },
        )

    def build_control_decision_draft(
        self, *, spec_file: Path | str, out_file: Path | str
    ) -> MaefResult:
        """决定草案：绝不覆盖已存在的文件。"""
        guard = self._guard(
            "build_control_decision_draft",
            {"spec": spec_file, "out": out_file},
        )
        if guard is not None:
            return guard
        out = Path(out_file)
        if out.exists():
            return self._result(
                "build-control:decision-draft",
                {"ok": False, "reason": f"文件已存在，不覆盖：{out}"},
                exit_code=EXIT_REFUSED,
                outcome="refused",
            )
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(
                {"decision": "", "note": "离线替身生成的草案", "spec": str(spec_file)},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return self._result(
            "build-control:decision-draft", {"ok": True, "out": str(out)}
        )

    # -- 调试用 -----------------------------------------------------------

    def frozen_materials(self) -> dict[str, dict[str, str]]:
        """冻结下来的材料（自检与回归用）：原话与口径仍是两份。"""
        return dict(self._frozen)
