"""MAEF 入口契约：每个入口能传什么、不能做什么、失败意味着什么。

这一份是**适配层与 MAEF 之间的约定书**。方案第 4.1 节的表格在这里落成代码：
每个入口都写清楚三件事——

1. **能传什么**：调用方（Agent 侧）可以给哪些参数；
2. **不能做什么**：调用方**不许**做的事，由适配层**在本地拦住**，不靠调用方自觉；
3. **失败语义**：这一步失败意味着什么、该怎么呈报。

为什么把"不能做什么"写成代码而不是文档：
`--approvals-dir` 这类参数 MAEF 自己会拒（退出码 2），但适配层**不该把请求发出去**
才被拒——发出去就等于把"主人的批准来源"交给了一个不该碰的东西。
本地拦下来，报清楚原因，一次调用都不发。

参数口径来自 `docs/plans/2026-11-27-MAEF调用面备忘.md`（阶段 0 只读核对 MAEF CLI 源码
与本机实跑的结果）与 `packages/maef-cli/src/cli.ts` 现状。**不得凭本文臆造参数。**

失败语义分三类（与退出码口径对齐）：

- `legal`：**合法结果**（被拒 / 这一轮没跑完）——如实呈报，**不得重试**；
- `gap`：材料不齐 / 取不到——呈报缺口，等人补齐；
- `stop`：现场保留，不判定成功也不判定失败，等下一次对账。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# 失败语义三类
FAIL_LEGAL = "legal"  # 合法结果：如实呈报，不重试
FAIL_GAP = "gap"  # 缺口：呈报缺口，等人补齐
FAIL_STOP = "stop"  # 停止：保留现场，不判定成败


@dataclass(frozen=True)
class Entry:
    """一个 MAEF 入口的契约。"""

    key: str
    command: tuple[str, ...]
    # 参数名 → 命令行开关（名字用下划线，命令行用连字符）
    args: dict[str, str]
    required: tuple[str, ...] = ()
    # 至少要给一个的参数组（互斥或至少其一）
    one_of: tuple[tuple[str, ...], ...] = ()
    # 互斥的参数组（不能同时给）
    exclusive: tuple[tuple[str, ...], ...] = ()
    # 成组的互斥（每组内部可以同时给，但组与组之间不能同时出现）
    # 例：--role-models 与 --provider/--model 是两组，给一组就不能给另一组
    exclusive_bundles: tuple[tuple[str, ...], ...] = ()
    # 明确禁止的参数（本地拦住，不发出去）
    forbidden: tuple[str, ...] = ()
    # 布尔开关（给 True 时只写开关名，不带值）
    flags: tuple[str, ...] = ()
    # 可以重复给的参数（每项一次开关一个值；MAEF 按出现顺序读）
    multi: tuple[str, ...] = ()
    # 固定带上的参数（值固定，不给调用方选）
    fixed: dict[str, str] = field(default_factory=dict)
    # 输出形态：json / text
    output: str = "json"
    # 调用方能传什么 / 不能做什么 / 失败语义
    can_pass: str = ""
    cannot_do: str = ""
    failure: str = ""
    failure_kind: str = FAIL_LEGAL
    # 继承的 MAEF 纪律（这条入口上具体是哪几条）
    disciplines: tuple[str, ...] = ()

    @property
    def flag_names(self) -> tuple[str, ...]:
        return tuple(self.args.values())


def _flag(name: str) -> str:
    return "--" + name.replace("_", "-")


# 四条纪律（继承自 MAEF，适配层只能继承不能削弱）
D_TARGET_BOUND = "目标在创建时绑定"
D_DECISION_ONCE = "决定一次性消费"
D_REPORT_READONLY = "报告只读"
D_NO_RESEND = "轮次不可重发"


ENTRIES: dict[str, Entry] = {
    # -- 轮次的五个入口 --------------------------------------------------
    "package": Entry(
        key="package",
        command=("work-loop", "package"),
        args={
            "profile": _flag("profile"),
            "run_id": _flag("run-id"),
            "project_dir": _flag("project-dir"),
            "native_binary": _flag("native-binary"),
            "instruction_file": _flag("instruction-file"),
            "provider": _flag("provider"),
            "model": _flag("model"),
            "instance_port": _flag("instance-port"),
            "core_port": _flag("core-port"),
            "task_ref": _flag("task-ref"),
            "runtime_root": _flag("runtime-root"),
            "install_root": _flag("install-root"),
            "project_ref": _flag("project-ref"),
            "budget": _flag("budget"),
            "accepted_risks": _flag("accepted-risks"),
            "accepted_dependency_exception": _flag("accepted-dependency-exception"),
        },
        required=(
            "profile",
            "run_id",
            "project_dir",
            "native_binary",
            "instruction_file",
            "provider",
            "model",
            "instance_port",
            "core_port",
            "task_ref",
        ),
        multi=("read_only_write", "vendor_call_target", "exclude_command"),
        can_pass="常设授权档、轮次号、项目目录、原生运行时、指令文件、模型路线、"
        "两个端口、任务卡",
        cannot_do="不得自己编造授权档与任务卡；--task-ref 必填，"
        "没有任务卡的轮次跑的是别的目标",
        failure="材料不齐 → 呈报缺口（不重跑）",
        failure_kind=FAIL_GAP,
        disciplines=(D_TARGET_BOUND,),
    ),
    "prepare": Entry(
        key="prepare",
        command=("work-loop", "prepare"),
        args={
            "spec": _flag("spec"),
            "request": _flag("request"),
            "provider": _flag("provider"),
            "model": _flag("model"),
            "role_models": _flag("role-models"),
            "choice_source": _flag("choice-source"),
        },
        required=("spec", "request"),
        exclusive_bundles=(("role_models",), ("provider", "model")),
        flags=("remember_model",),
        can_pass="**JSON 轮次配置草案**（MAEF package 写的）、**原话文本文件**、"
        "可选的模型选择与选择来源",
        cannot_do="不得改写原话、不得夹带执行指令；"
        "--role-models 与 --provider/--model 不能同时给；"
        "模型选择必须写来源（--choice-source）",
        failure="材料不齐 → 补齐请求（不重跑）",
        failure_kind=FAIL_GAP,
        disciplines=(D_TARGET_BOUND,),
    ),
    "approval": Entry(
        key="approval",
        command=("work-loop", "approval"),
        args={
            "spec": _flag("spec"),
            "owner_words": _flag("owner-words"),
            "answer_source": _flag("answer-source"),
            "out": _flag("out"),
            "owner_decision": _flag("owner-decision"),
            "accepted_risks": _flag("accepted-risks"),
            "accepted_dependency_exception": _flag("accepted-dependency-exception"),
        },
        required=("spec", "owner_words", "answer_source", "out"),
        can_pass="冻结的轮次配置、**主人的原话文件**、答案的来源、记录落盘位置",
        cannot_do="不得由助手代签主人的批准；不得覆盖已存在的记录",
        failure="批准记录写不出来 → 呈报（不重跑）",
        failure_kind=FAIL_GAP,
        disciplines=(D_TARGET_BOUND,),
    ),
    "plan": Entry(
        key="plan",
        command=("work-loop", "plan"),
        args={"spec": _flag("spec"), "approval": _flag("approval")},
        required=("spec", "approval"),
        can_pass="材料引用",
        cannot_do="不得指定实现细节",
        failure="计划失败 → 呈报",
        failure_kind=FAIL_LEGAL,
        disciplines=(D_TARGET_BOUND, D_NO_RESEND),
    ),
    "run": Entry(
        key="run",
        command=("work-loop", "run"),
        args={"spec": _flag("spec"), "approval": _flag("approval")},
        required=("spec", "approval"),
        can_pass="材料引用",
        cannot_do="不得自行重发（同一轮次只有一次尝试）",
        failure="失败 / 被拒 → **合法结果**，如实呈报，不重试",
        failure_kind=FAIL_LEGAL,
        disciplines=(D_TARGET_BOUND, D_NO_RESEND),
    ),
    "resume": Entry(
        key="resume",
        command=("work-loop", "resume"),
        args={
            "spec": _flag("spec"),
            "approval": _flag("approval"),
            "note": _flag("note"),
            "budget_grant": _flag("budget-grant"),
            "release": _flag("release"),
        },
        required=("spec", "approval", "note"),
        can_pass="原轮次标识 ＋ 主人的话（必填）＋ 可选 --budget-grant / --release",
        cannot_do="不得新建轮次替代；不带主人的话不许续跑",
        failure="不可恢复 → 保留现场并呈报",
        failure_kind=FAIL_STOP,
        disciplines=(D_TARGET_BOUND, D_NO_RESEND),
    ),
    # -- 读类入口 --------------------------------------------------------
    "report": Entry(
        key="report",
        command=("work-loop", "report"),
        args={"spec": _flag("spec"), "run_id": _flag("run-id")},
        required=("spec",),
        fixed={"format": "json"},
        can_pass="轮次标识",
        cannot_do="不得改写结论",
        failure="读取失败 → 呈报",
        failure_kind=FAIL_LEGAL,
        disciplines=(D_REPORT_READONLY,),
    ),
    "report_digest": Entry(
        key="report_digest",
        command=("work-loop", "report-digest"),
        args={
            "spec": _flag("spec"),
            "run_id": _flag("run-id"),
            "out_dir": _flag("out-dir"),
            "summary_cap": _flag("summary-cap"),
        },
        required=("spec",),
        fixed={"format": "json"},
        can_pass="轮次标识",
        cannot_do="不得当作最终结论（最终结论看门禁）",
        failure="读取失败 → 呈报",
        failure_kind=FAIL_LEGAL,
        disciplines=(D_REPORT_READONLY,),
    ),
    "evidence": Entry(
        key="evidence",
        command=("work-loop", "evidence"),
        args={"spec": _flag("spec")},
        required=("spec",),
        fixed={"format": "json"},
        can_pass="轮次标识",
        cannot_do="不得改写证据",
        failure="读取失败 → 呈报",
        failure_kind=FAIL_LEGAL,
        disciplines=(D_REPORT_READONLY,),
    ),
    "status": Entry(
        key="status",
        command=("work-loop", "status"),
        args={"run_id": _flag("run-id"), "run_dir": _flag("run-dir")},
        required=("run_id",),
        fixed={"format": "json"},
        can_pass="轮次标识",
        cannot_do="不得改写状态",
        failure="读取失败 → 呈报",
        failure_kind=FAIL_LEGAL,
        disciplines=(D_REPORT_READONLY,),
    ),
    "budget_status": Entry(
        key="budget_status",
        command=("work-loop", "budget-status"),
        args={"run_id": _flag("run-id"), "run_dir": _flag("run-dir")},
        required=("run_id",),
        can_pass="轮次标识",
        cannot_do="不得改写账",
        failure="读取失败 → 呈报",
        failure_kind=FAIL_LEGAL,
        disciplines=(D_REPORT_READONLY,),
    ),
    # -- 工程事实与接续 --------------------------------------------------
    "build_context": Entry(
        key="build_context",
        command=("build-context",),
        args={
            "project": _flag("project"),
            "task": _flag("task"),
            "ac": _flag("ac"),
            "session": _flag("session"),
        },
        required=("project",),
        one_of=(("task", "ac"),),
        can_pass="任务 / 验收条目引用",
        cannot_do="不得当作无限上下文（每条事实都带来源与版本）",
        failure="取不到 → 呈报缺口",
        failure_kind=FAIL_GAP,
        disciplines=(),
    ),
    "build_handoff": Entry(
        key="build_handoff",
        command=("build-handoff",),
        args={
            "project": _flag("project"),
            "task": _flag("task"),
            "spec": _flag("spec"),
            "out": _flag("out"),
            "session": _flag("session"),
        },
        required=("project",),
        can_pass="轮次标识 / 任务标识",
        cannot_do="不得改写工程事实",
        failure="取不到 → 呈报缺口",
        failure_kind=FAIL_GAP,
        disciplines=(),
    ),
    "build_gate": Entry(
        key="build_gate",
        command=("build-gate",),
        args={
            "project": _flag("project"),
            "run_id": _flag("run-id"),
        },
        required=("project",),
        flags=("full",),
        can_pass="项目 / 轮次标识",
        cannot_do="不得当作「通过」的默认前提（读不到 ≠ 通过）",
        failure="读不到 → 呈报",
        failure_kind=FAIL_LEGAL,
        disciplines=(D_REPORT_READONLY,),
    ),
    # -- 控制面 ----------------------------------------------------------
    "build_control_report": Entry(
        key="build_control_report",
        command=("build-control", "report"),
        args={
            "spec": _flag("spec"),
            "previous_fingerprint": _flag("previous-fingerprint"),
        },
        required=("spec",),
        forbidden=("approvals_dir",),
        can_pass="操作名 ＋ 上一轮的指纹",
        cannot_do="不得指向别的轮次；**不得指定决定来源**（--approvals-dir 本地就拦）",
        failure="读不到 → 呈报",
        failure_kind=FAIL_LEGAL,
        disciplines=(D_TARGET_BOUND, D_REPORT_READONLY),
    ),
    "build_control_resume": Entry(
        key="build_control_resume",
        command=("build-control", "resume"),
        args={
            "spec": _flag("spec"),
            "decision": _flag("decision"),
            "approval": _flag("approval"),
        },
        required=("spec", "decision"),
        forbidden=("approvals_dir",),
        can_pass="操作名 ＋ 决定引用",
        cannot_do="不得指向别的轮次；不得指定决定来源",
        failure="决定已消费 → 明确报「已消费」",
        failure_kind=FAIL_LEGAL,
        disciplines=(D_TARGET_BOUND, D_DECISION_ONCE),
    ),
    "build_control_decision_draft": Entry(
        key="build_control_decision_draft",
        command=("build-control", "decision-draft"),
        args={"spec": _flag("spec"), "out": _flag("out")},
        required=("spec", "out"),
        forbidden=("approvals_dir",),
        can_pass="操作名 ＋ 草案落盘位置",
        cannot_do="不得覆盖已存在的文件；不得指定决定来源",
        failure="文件已存在 → 拒（不覆盖）",
        failure_kind=FAIL_LEGAL,
        disciplines=(D_TARGET_BOUND,),
    ),
}


def entry(key: str) -> Entry:
    """取某个入口的契约。"""
    if key not in ENTRIES:
        raise KeyError(f"没有这个 MAEF 入口：{key}")
    return ENTRIES[key]


def list_entries() -> list[Entry]:
    """全部入口契约（按注册顺序）。"""
    return list(ENTRIES.values())


def check(key: str, values: dict[str, Any]) -> list[str]:
    """按契约检查一次调用，返回问题清单（空 = 合规）。

    这一步在**本地**做：不合规就不发请求，不让 MAEF 去拒一个我们本来就不该发的请求。
    """
    spec = entry(key)
    problems: list[str] = []

    for name in spec.forbidden:
        if values.get(name):
            problems.append(
                f"{name} 是这个入口不许传的东西：{spec.cannot_do or '禁止'}。"
                f"（请求没有发出去）"
            )

    for name in spec.required:
        value = values.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            problems.append(f"必填参数缺了：{name}")

    for group in spec.one_of:
        given = [n for n in group if values.get(n) not in (None, "", False)]
        if not given:
            problems.append("这几个参数至少要有一个：" + " / ".join(group))

    for group in spec.exclusive:
        given = [n for n in group if values.get(n) not in (None, "", False)]
        if len(given) > 1:
            problems.append("这几个参数不能同时给：" + " / ".join(group))

    for index, bundle in enumerate(spec.exclusive_bundles):
        if not any(values.get(n) not in (None, "", False) for n in bundle):
            continue
        for other in spec.exclusive_bundles[index + 1 :]:
            if any(values.get(n) not in (None, "", False) for n in other):
                problems.append(
                    "这几个参数不能同时给："
                    + " / ".join(bundle)
                    + " 与 "
                    + " / ".join(other)
                )

    unknown = [
        name
        for name in values
        if values.get(name) not in (None, "", False)
        and name not in spec.args
        and name not in spec.flags
        and name not in spec.fixed
        and name not in spec.multi
    ]
    if unknown:
        problems.append("这个入口没有这些参数：" + "、".join(sorted(unknown)))

    return problems


def build_argv(key: str, values: dict[str, Any]) -> list[str]:
    """按契约拼出命令行参数（不含命令名本身）。"""
    spec = entry(key)
    argv: list[str] = []
    for name, flag in spec.args.items():
        value = values.get(name)
        if value in (None, "", False):
            continue
        argv += [flag, str(value)]
    for name in spec.multi:
        value = values.get(name)
        if value in (None, "", False):
            continue
        items = value if isinstance(value, (list, tuple)) else [value]
        for item in items:
            if item in (None, "", False):
                continue
            argv += [spec.args.get(name, _flag(name)), str(item)]
    for name in spec.flags:
        if values.get(name):
            argv.append(spec.args.get(name, _flag(name)))
    for name, value in spec.fixed.items():
        argv += [spec.args.get(name, _flag(name)), str(value)]
    return argv


def describe_all() -> list[dict[str, Any]]:
    """全部入口的说明（按注册顺序）。"""
    return [describe(key) for key in ENTRIES]


def describe(key: str) -> dict[str, Any]:
    """一句人话的入口说明（给人看：控制台、文档、自检都用它）。"""
    spec = entry(key)
    return {
        "key": spec.key,
        "command": "maef " + " ".join(spec.command),
        "can_pass": spec.can_pass,
        "cannot_do": spec.cannot_do,
        "failure": spec.failure,
        "failure_kind": spec.failure_kind,
        "disciplines": list(spec.disciplines),
        "required": list(spec.required),
        "forbidden": list(spec.forbidden),
    }
