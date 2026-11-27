r"""轮次配置（RoundSpec）的校验：与真实 MAEF 的 `readRoundSpec()` 同一口径。

**为什么要有这一层**：MAEF 的 `work-loop prepare --spec` 要的是一份
**JSON 轮次配置**（契约见 `schemas/round-spec.schema.json`），不是 Markdown。
上一版 One Agent 自己写了一份 Markdown 当 `--spec` 交上去，真实 MAEF 直接
拒（`prepare_refused`，退出码 3）。所以这里把真实契约抄成代码：

- **JSON Schema 那一半**：必填字段、多余字段、类型、范围、格式；
- **Schema 表达不了的那一半**（MAEF 的 `checkScopeFacts()`）：两个端口不能相同、
  四个现场路径的归属、角色的网络面必须为空、模型选择要与 provider 一致。

抄的是**规则**，不是 MAEF 的代码——MAEF 是只读契约参考，本仓不依赖它的实现。
规则来自 `F:\projects\MAEF\schemas\round-spec.schema.json` 与
`packages/maef-runner/src/round-spec.ts`（2026-11-27 只读核对）。

**这份校验干什么用**：

1. 离线替身按它拒——替身不得比真身宽松；
2. 真实调用之前先本地查一遍——不合规的请求根本不发出去；
3. 冻结之后核验 MAEF 写出来的配置——**读的是 MAEF 写的文件**，不是我们提交前的文件。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

# 契约版本（schema 里的 const）
SCHEMA_VERSION = "0.1.0"

# 必填字段（与 schema 的 required 一致）
REQUIRED_FIELDS = (
    "schema_version",
    "run_id",
    "project_dir",
    "instance_port",
    "core_port",
    "provider",
    "limits",
    "materials",
    "roles",
    "evidence_dir",
    "temp_root",
    "instance_data_dir",
    "attempt_ledger",
    "instruction_file",
    "hold_instruction_file",
    "accepted_risks",
    "accepted_dependency_exception",
)

# 允许出现的字段（schema 的 additionalProperties: false）
ALLOWED_FIELDS = frozenset(
    {
        *REQUIRED_FIELDS,
        "install_root",
        "runtime_root",
        "project_ref",
        "framework_root",
        "read_only_write_faces",
        "reviewer_workspace",
        "write_location_classes",
        "role_models",
    }
)

# 三个角色
ROLE_NAMES = ("orchestrator", "builder", "guardian")

# run_id 的写法
RUN_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
# 项目标识的写法
PROJECT_REF_RE = re.compile(r"^[A-Za-z0-9._-]+$")
# sha256（小写十六进制，64 位）
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

# 写面类别的封闭词表（schema 的 enum）
WRITE_LOCATION_CLASSES = (
    "install_dependencies",
    "shared_read_only_cache",
    "role_specific_writable_cache",
    "build_output",
    "verification_evidence",
)


def _is_str(value: Any) -> bool:
    return isinstance(value, str)


def _is_int(value: Any) -> bool:
    # bool 是 int 的子类，但端口/预算这类字段不接受 true/false
    return isinstance(value, int) and not isinstance(value, bool)


def _nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _str_list(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(item, str) and item != "" for item in value
    )


def _no_extra_keys(obj: dict[str, Any], allowed: set[str], where: str) -> list[str]:
    extra = sorted(set(obj) - allowed)
    if not extra:
        return []
    return [f"{where} 里有契约之外的字段：{'、'.join(extra)}"]


def _is_inside(root: str, target: str) -> bool:
    """`target` 是否**严格**在 `root` 里面（MAEF 的 `isInside`：相等不算在里面）。"""
    try:
        from pathlib import Path as _P

        r = _P(root).resolve()
        t = _P(target).resolve()
    except (OSError, ValueError):  # pragma: no cover - 路径不可解析时不算在里面
        return False
    try:
        t.relative_to(r)
    except ValueError:
        return False
    return str(r).rstrip("\\/").lower() != str(t).rstrip("\\/").lower()


def _validate_provider(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return ["provider 不是对象"]
    problems: list[str] = []
    problems += _no_extra_keys(
        value,
        {"id", "model", "credential_env", "config_path", "native_binary"},
        "provider",
    )
    for name in ("id", "model", "credential_env", "config_path"):
        if not _nonempty_str(value.get(name)):
            problems.append(f"provider.{name} 缺了或不是非空字符串")
    binary = value.get("native_binary")
    if not isinstance(binary, dict):
        problems.append("provider.native_binary 不是对象")
    else:
        problems += _no_extra_keys(binary, {"path", "sha256"}, "provider.native_binary")
        if not _nonempty_str(binary.get("path")):
            problems.append("provider.native_binary.path 缺了或不是非空字符串")
        sha = binary.get("sha256")
        if not isinstance(sha, str) or not SHA256_RE.match(sha):
            problems.append("provider.native_binary.sha256 不是 64 位小写十六进制")
    return problems


def _validate_limits(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return ["limits 不是对象"]
    problems: list[str] = []
    problems += _no_extra_keys(
        value, {"budget", "wall_clock_ms", "request_timeout_ms"}, "limits"
    )
    budget = value.get("budget")
    if not _is_int(budget) or budget < 1:
        problems.append("limits.budget 缺了或不是不小于 1 的整数")
    wall = value.get("wall_clock_ms")
    if not _is_int(wall) or wall < 60000:
        problems.append("limits.wall_clock_ms 缺了或不是不小于 60000 的整数")
    timeout = value.get("request_timeout_ms")
    if not _is_int(timeout) or timeout < 1000:
        problems.append("limits.request_timeout_ms 缺了或不是不小于 1000 的整数")
    return problems


def _validate_materials(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return ["materials 不是对象"]
    problems: list[str] = []
    problems += _no_extra_keys(
        value,
        {"config", "instance_config", "task_input", "plan", "budget_grant"},
        "materials",
    )
    for name in ("config", "instance_config", "task_input", "plan"):
        if not _nonempty_str(value.get(name)):
            problems.append(f"materials.{name} 缺了或不是非空字符串")
    if "budget_grant" in value and not _nonempty_str(value.get("budget_grant")):
        problems.append("materials.budget_grant 不是非空字符串")
    return problems


def _validate_role_face(value: Any, where: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{where} 不是对象"]
    problems: list[str] = []
    problems += _no_extra_keys(
        value, {"read", "write", "commands", "network"}, where
    )
    for name in ("read", "write", "commands"):
        if not _str_list(value.get(name)):
            problems.append(f"{where}.{name} 不是字符串数组")
    network = value.get("network")
    if not isinstance(network, list):
        problems.append(f"{where}.network 不是数组")
    elif len(network) > 0:
        problems.append(f"{where}.network 给了主机，角色的网络面必须为空")
    return problems


def _validate_roles(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return ["roles 不是对象"]
    problems: list[str] = []
    problems += _no_extra_keys(value, set(ROLE_NAMES), "roles")
    for name in ROLE_NAMES:
        if name not in value:
            problems.append(f"roles 少了角色：{name}")
            continue
        problems += _validate_role_face(value[name], f"roles.{name}")
    return problems


def _validate_instruction_file(value: Any, where: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{where} 不是对象"]
    problems: list[str] = []
    problems += _no_extra_keys(value, {"path", "sha256"}, where)
    if not _nonempty_str(value.get("path")):
        problems.append(f"{where}.path 缺了或不是非空字符串")
    sha = value.get("sha256")
    if not isinstance(sha, str) or not SHA256_RE.match(sha):
        problems.append(f"{where}.sha256 不是 64 位小写十六进制")
    return problems


def _validate_role_models(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return ["role_models 不是对象"]
    problems: list[str] = []
    problems += _no_extra_keys(value, set(ROLE_NAMES), "role_models")
    for name in ROLE_NAMES:
        if name not in value:
            problems.append(f"role_models 少了角色：{name}")
            continue
        entry = value[name]
        if not isinstance(entry, dict):
            problems.append(f"role_models.{name} 不是对象")
            continue
        problems += _no_extra_keys(
            entry, {"provider_id", "model_id", "credential_env"}, f"role_models.{name}"
        )
        for key in ("provider_id", "model_id", "credential_env"):
            if not _nonempty_str(entry.get(key)):
                problems.append(f"role_models.{name}.{key} 缺了或不是非空字符串")
    return problems


def _validate_write_location_classes(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return ["write_location_classes 不是对象"]
    problems: list[str] = []
    problems += _no_extra_keys(value, {"classes"}, "write_location_classes")
    classes = value.get("classes")
    if not isinstance(classes, list):
        problems.append("write_location_classes.classes 不是数组")
        return problems
    for entry in classes:
        if not isinstance(entry, dict):
            problems.append("write_location_classes 里有不是对象的条目")
            continue
        problems += _no_extra_keys(
            entry, {"class", "toolchain", "paths", "mode"}, "write_location_classes 里的条目"
        )
        if entry.get("class") not in WRITE_LOCATION_CLASSES:
            problems.append(
                "write_location_classes 里的类别不在封闭词表内："
                f"{entry.get('class')}"
            )
        if not _nonempty_str(entry.get("toolchain")):
            problems.append("write_location_classes 里的条目没有工具链")
        if not _str_list(entry.get("paths")) or not entry.get("paths"):
            problems.append("write_location_classes 里的条目没有路径")
        if "mode" in entry and entry["mode"] not in ("writable", "read_only"):
            problems.append("write_location_classes 里的 mode 只能是 writable 或 read_only")
    return problems


def validate_round_spec(value: Any) -> list[str]:
    """校验一份轮次配置，返回问题清单（空 = 合规）。

    两段：JSON Schema 那一半 + MAEF `checkScopeFacts()` 那一半。
    """
    if not isinstance(value, dict):
        return ["轮次配置不是 JSON 对象"]

    problems: list[str] = []
    problems += _no_extra_keys(value, set(ALLOWED_FIELDS), "轮次配置")

    for name in REQUIRED_FIELDS:
        if name not in value:
            problems.append(f"轮次配置缺了必填字段：{name}")

    if value.get("schema_version") != SCHEMA_VERSION:
        problems.append(f"schema_version 必须是 {SCHEMA_VERSION}")

    run_id = value.get("run_id")
    if not isinstance(run_id, str) or len(run_id) < 6 or not RUN_ID_RE.match(run_id):
        problems.append("run_id 缺了或不合写法（至少 6 位，只能是字母数字与 . _ -）")

    if not _nonempty_str(value.get("project_dir")):
        problems.append("project_dir 缺了或不是非空字符串")
    for name in ("install_root", "runtime_root", "framework_root"):
        if name in value and not _nonempty_str(value.get(name)):
            problems.append(f"{name} 不是非空字符串")
    if "project_ref" in value:
        ref = value.get("project_ref")
        if not _nonempty_str(ref) or not PROJECT_REF_RE.match(str(ref)):
            problems.append("project_ref 缺了或不合写法")

    for name in ("instance_port", "core_port"):
        port = value.get(name)
        if not _is_int(port) or not (1024 <= port <= 65535):
            problems.append(f"{name} 缺了或不在 1024-65535 之间")

    problems += _validate_provider(value.get("provider"))
    problems += _validate_limits(value.get("limits"))
    problems += _validate_materials(value.get("materials"))
    problems += _validate_roles(value.get("roles"))

    for name in (
        "evidence_dir",
        "temp_root",
        "instance_data_dir",
        "attempt_ledger",
    ):
        if not _nonempty_str(value.get(name)):
            problems.append(f"{name} 缺了或不是非空字符串")

    problems += _validate_instruction_file(
        value.get("instruction_file"), "instruction_file"
    )
    hold = value.get("hold_instruction_file")
    if not isinstance(hold, dict):
        problems.append("hold_instruction_file 不是对象")
    else:
        problems += _no_extra_keys(hold, {"path"}, "hold_instruction_file")
        if not _nonempty_str(hold.get("path")):
            problems.append("hold_instruction_file.path 缺了或不是非空字符串")

    risks = value.get("accepted_risks")
    if not isinstance(risks, list) or not _str_list(risks):
        problems.append("accepted_risks 不是字符串数组")
    if not _nonempty_str(value.get("accepted_dependency_exception")):
        problems.append("accepted_dependency_exception 缺了或不是非空字符串")

    if "role_models" in value:
        problems += _validate_role_models(value.get("role_models"))
    if "write_location_classes" in value:
        problems += _validate_write_location_classes(value.get("write_location_classes"))

    problems += _check_scope_facts(value)
    return problems


def _check_scope_facts(spec: dict[str, Any]) -> list[str]:
    """MAEF `checkScopeFacts()` 那一半：Schema 表达不了的规则。"""
    problems: list[str] = []

    instance_port = spec.get("instance_port")
    core_port = spec.get("core_port")
    if _is_int(instance_port) and _is_int(core_port) and instance_port == core_port:
        problems.append(f"实例端口与 Core 端口都是 {instance_port}，两个端口必须不同")

    temp_root = spec.get("temp_root")
    instance_data = spec.get("instance_data_dir")
    ledger = spec.get("attempt_ledger")
    evidence = spec.get("evidence_dir")
    project_dir = spec.get("project_dir")

    if _nonempty_str(temp_root) and _nonempty_str(instance_data):
        if not _is_inside(temp_root, instance_data):
            problems.append("隔离实例的数据不在批准的临时根里面")
    if _nonempty_str(temp_root) and _nonempty_str(ledger):
        if not _is_inside(temp_root, ledger):
            problems.append("尝试台账不在批准的临时根里面")

    runtime_root = spec.get("runtime_root")
    legacy = not (_is_str(runtime_root) and str(runtime_root).strip())
    if legacy:
        framework_root = spec.get("framework_root") or project_dir
        if _nonempty_str(framework_root) and _nonempty_str(evidence):
            if not _is_inside(framework_root, evidence):
                problems.append("轮次的证据目录不在框架目录里面")
    else:
        if _nonempty_str(runtime_root) and _nonempty_str(evidence):
            if not _is_inside(runtime_root, evidence):
                problems.append("轮次的证据目录不在运行数据根里面")
        if _nonempty_str(runtime_root) and _nonempty_str(temp_root):
            if not _is_inside(runtime_root, temp_root):
                problems.append("轮次的临时根不在运行数据根里面")
        install_root = spec.get("install_root")
        for label, path in (
            ("轮次的证据目录", evidence),
            ("轮次的临时根", temp_root),
            ("隔离实例的数据", instance_data),
            ("尝试台账", ledger),
        ):
            if not _nonempty_str(path):
                continue
            if _nonempty_str(install_root) and _is_inside(install_root, path):
                problems.append(f"{label}在只读的安装目录里面")
            if _nonempty_str(project_dir) and _is_inside(project_dir, path):
                problems.append(f"{label}在业务项目目录里面")

    roles = spec.get("roles")
    if isinstance(roles, dict):
        for name in ROLE_NAMES:
            face = roles.get(name)
            if isinstance(face, dict):
                network = face.get("network")
                if isinstance(network, list) and network:
                    problems.append(f"角色 {name} 被授予了主机，角色的网络面必须为空")

    role_models = spec.get("role_models")
    if isinstance(role_models, dict):
        provider = spec.get("provider")
        if isinstance(provider, dict):
            orchestrator = role_models.get("orchestrator")
            if isinstance(orchestrator, dict):
                if (
                    orchestrator.get("provider_id") != provider.get("id")
                    or orchestrator.get("model_id") != provider.get("model")
                    or orchestrator.get("credential_env")
                    != provider.get("credential_env")
                ):
                    problems.append("主要选择与编排者不一致")

    if isinstance(provider := spec.get("provider"), dict):
        if not str(provider.get("credential_env") or "").strip():
            problems.append("轮次的 provider 没有写凭据变量")

    return problems


def load_round_spec(path: Path | str) -> tuple[dict[str, Any] | None, list[str]]:
    """读一份轮次配置并校验。

    返回 `(配置, 问题清单)`：读不了或不是 JSON → `(None, [...])`。
    """
    target = Path(path)
    if not target.exists():
        return None, [f"轮次配置不存在：{target}"]
    try:
        raw = target.read_text(encoding="utf-8")
    except OSError as exc:
        return None, [f"轮次配置读不了：{target}（{exc}）"]
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None, [f"轮次配置不是合法 JSON：{target}"]
    problems = validate_round_spec(parsed)
    if problems:
        return None, problems
    return parsed, []
