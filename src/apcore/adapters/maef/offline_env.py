"""离线跑一轮 MAEF 需要的隔离环境（替身用）。

**全部落在临时目录里**：不碰主人真实的 `.agent/`，不碰真实的 MAEF 数据根，
不读任何凭证，也不跑真实模型。

这里造的是**主人那边的事实**：常设授权档、任务卡、原生运行时、指令文件。
替身与真身读的是同一批东西——替身因此不会比真身宽松。

这一份放在**包里**（不是只放在测试里），因为两处要用同一份事实：

- 自检（`apcore.cli doctor`）——离线把整条链路走一遍；
- 回归集（`tests/maefenv.py`）——HTTP / SDK / 命令行三处出口同语义。

这样自检验的就不是"另一套假材料"，而是回归集验的那一份。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# 一张未关闭、带验收条目的卡
TASK_ID = "B1-S1-CT"
ACCEPTANCE = ("AC-140", "AC-141")


def _write_json(path: Path, data: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def make_project(root: Path, *, task_id: str = TASK_ID) -> Path:
    """一个带账本的项目目录（账本里有这张未关闭的卡）。"""
    project = root / "project"
    _write_json(
        project / ".sop" / "tasks.json",
        {
            "tasks": [
                {
                    "id": task_id,
                    "title": "本轮要做的事",
                    "status": "in_progress",
                    "ac_ids": list(ACCEPTANCE),
                }
            ]
        },
    )
    (project / "src").mkdir(parents=True, exist_ok=True)
    (project / "src" / "app.py").write_text("# 本轮要改的地方\n", encoding="utf-8")
    return project


def make_grant(root: Path) -> Path:
    """常设授权档（替身与真身都按它推导角色面与上限）。

    **字段与真实 MAEF 的常设授权档同一口径**：`ceiling` 是
    `files / commands / network` 三项，角色面是
    `read / write / commands / network`，复核者另外有
    `verification_root`（有写面就必须有）与 `verification_commands`
    （复核者能跑的命令只能从这份清单里来）。
    """
    return _write_json(
        root / "grant" / "standing-grants.json",
        {
            "profile_id": "oneagent-offline-v1",
            "schema_version": "0.1.0",
            "status": "approved",
            "ceiling": {
                "files": ["**"],
                "commands": ["git status", "pytest"],
                "network": [],
            },
            "roles": {
                "orchestrator": {
                    "read": ["."],
                    "write": [],
                    "commands": ["git status"],
                    "network": [],
                },
                "builder": {
                    "read": ["."],
                    "write": ["src"],
                    "commands": ["pytest"],
                    "network": [],
                },
                "guardian": {
                    "read": ["."],
                    "write": ["build/verification"],
                    "commands": ["pytest"],
                    "network": [],
                    "verification_root": "build/verification",
                    "verification_commands": [
                        {"command": "pytest", "output_paths": ["build/verification"]}
                    ],
                },
            },
        },
    )


def make_runtime(root: Path) -> tuple[Path, Path]:
    """原生运行时与指令文件（两个都必须真实存在）。"""
    native = root / "runtime" / "opencode-native.bin"
    native.parent.mkdir(parents=True, exist_ok=True)
    native.write_bytes(b"offline-placeholder")
    instruction = root / "runtime" / "AGENTS.md"
    instruction.write_text("# 本轮的指令\n", encoding="utf-8")
    return native, instruction


def round_inputs(root: Path, *, project: Path | None = None) -> dict[str, Any]:
    """一轮的宿主输入（发起请求时逐项覆盖配置）。"""
    project = project or make_project(root)
    grant = make_grant(root)
    native, instruction = make_runtime(root)
    return {
        "profile": str(grant),
        "project_dir": str(project),
        "task_ref": TASK_ID,
        "provider": "minimax-cn-coding-plan",
        "model": "MiniMax-M2.7-highspeed",
        "instance_port": 41231,
        "core_port": 41232,
        "native_binary": str(native),
        "instruction_file": str(instruction),
        "runtime_root": str(root / "maef-runtime"),
        "budget": 4,
        # 本轮主人接受的风险：MAEF 的批准检查要求批准记录带上这一轮列出的风险
        "accepted_risks": ["offline-fixture-accepted-risk"],
        "choice_source": "测试夹具：主人 2026-11-27 的授权",
    }


def owner_words(root: Path, text: str = "这轮就按我说的做，别扩大范围。") -> Path:
    """主人的原话文件（批准记录要绑它，助手不代签）。"""
    path = root / "owner-words.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def submit_body(
    root: Path,
    request_text: str = "把登录页的按钮颜色改成品牌色，并补一条回归测试。",
    gaps: list[dict[str, str]] | None = None,
    **extra: object,
) -> dict[str, Any]:
    """一次发起的请求体（HTTP / SDK / 命令行三处出口都用它，保证同语义）。"""
    body: dict[str, Any] = {
        "request_text": request_text,
        "gaps": list(gaps or []),
    }
    body.update(round_inputs(root))
    body.update(extra)
    return body


def cli_flags(root: Path) -> list[str]:
    """一次发起的命令行参数（同一份输入的另一种写法）。"""
    inputs = round_inputs(root)
    flags: list[str] = []
    for name, value in inputs.items():
        if isinstance(value, (list, tuple)):
            # 列表要写成逗号分隔：命令行收的是字符串
            flags += [f"--{name.replace('_', '-')}", ",".join(str(v) for v in value)]
        else:
            flags += [f"--{name.replace('_', '-')}", str(value)]
    return flags


# --------------------------------------------------------------------------
# 直接驱动替身：备料 → 冻结 → 批准
# --------------------------------------------------------------------------


def fake_round(
    fake: Any,
    root: Path,
    *,
    request_text: str = "把登录页的按钮颜色改成品牌色，并补一条回归测试。",
    gaps: list[dict[str, str]] | None = None,
    request_source: str = "",
    run_id: str = "oneagent-test-0001",
) -> dict[str, Any]:
    """在替身上跑一遍"备料 → 冻结"，返回冻结出来的那一份。

    真实 MAEF 的链路是 `package`（生成草案轮次配置）→ `prepare`（冻结材料）。
    替身按同一口径实现，所以这里也按同一顺序调。
    """
    from . import materials as mat

    inputs = round_inputs(root)
    request_path = root / "owner-request.md"
    request_path.parent.mkdir(parents=True, exist_ok=True)

    items = mat.build(request_text, gaps or [], request_source=request_source)
    request_path.write_text(items.render_request(), encoding="utf-8")

    package = fake.package(
        profile=inputs["profile"],
        run_id=run_id,
        project_dir=inputs["project_dir"],
        native_binary=inputs["native_binary"],
        instruction_file=inputs["instruction_file"],
        provider=inputs["provider"],
        model=inputs["model"],
        instance_port=inputs["instance_port"],
        core_port=inputs["core_port"],
        task_ref=inputs["task_ref"],
        runtime_root=inputs["runtime_root"],
        budget=inputs["budget"],
        accepted_dependency_exception="none",
        accepted_risks=list(inputs.get("accepted_risks") or []),
    )
    assert package.ok, package.reason
    draft_spec = str(package.data["specFile"])
    frozen = fake.prepare(
        spec_file=draft_spec,
        request_file=request_path,
        provider=inputs["provider"],
        model=inputs["model"],
        choice_source=inputs["choice_source"],
    )
    assert frozen.ok, frozen.reason
    return {
        "draft_spec": draft_spec,
        "spec_file": str(frozen.data["spec_file"]),
        "package_digest": str(frozen.data["package_digest"]),
        "request_file": str(request_path),
        "run_id": run_id,
    }


def approval_for(
    fake: Any,
    root: Path,
    round_info: dict[str, Any],
    *,
    words: str = "这轮就按我说的做，别扩大范围。",
    answer_source: str = "主人 2026-11-27 的当场批准",
) -> Path:
    """在替身上生成一份批准记录（绑定主人的原话）。"""
    words_path = owner_words(root, words)
    out = root / "approval.json"
    result = fake.approval(
        spec_file=round_info["spec_file"],
        owner_words_file=words_path,
        answer_source=answer_source,
        out_file=out,
        accepted_risks=list(round_inputs(root).get("accepted_risks") or []),
    )
    assert result.ok, result.reason
    return out


def prepared(
    fake: Any,
    root: Path,
    *,
    run_id: str = "oneagent-test-0001",
    request_text: str = "把登录页的按钮颜色改成品牌色，并补一条回归测试。",
    gaps: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """备料 → 冻结 → 批准，返回这一轮的三份材料路径。

    替身的状态是进程内共享的，所以**换一个替身实例**也认得这一轮
    （真身是独立服务，谁去问都答得上来）。
    """
    info = fake_round(
        fake, root, run_id=run_id, request_text=request_text, gaps=gaps
    )
    info["approval_file"] = str(approval_for(fake, root, info))
    return info


def reset_fake_state() -> None:
    """把替身的"服务端状态"清空。

    替身的状态是**进程内共享**的（真实 MAEF 是独立服务，谁去问都答得上来）。
    用例之间必须各是各的场景，所以每个用例开始前先清一次。
    """
    from . import fake as fake_mod

    with fake_mod._SHARED_LOCK:
        fake_mod._SHARED_ROUNDS.clear()
        fake_mod._SHARED_FROZEN.clear()
        fake_mod._SHARED_CONSUMED.clear()
