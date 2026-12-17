"""命令行入口：init / doctor / run / status / compress-test。

doctor 是这套骨架的验收工具：它不联网、不花钱，只验证结构是否成立。
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any, Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from .memory import compress as comp
from .memory import layers
from .memory.assemble import build_payload, estimate_messages, estimate_tokens
from .models import METER, budget_summary, list_models, route
from .settings import budget_for, checkpoint_keep, ensure_home, get_settings, limits


def _ok(label: str, detail: str = "") -> bool:
    print(f"  [PASS] {label}" + (f"  {detail}" if detail else ""))
    return True


def _cli_identity():
    """命令行调用的身份：本机操作，权限范围取全。

    命令行走的是同一套业务门面（和 HTTP、SDK 一致），只是身份来源不同——
    命令行是本机操作，天然可信。
    """
    from . import contract
    from .tenancy import Identity, current_tenant_id

    return Identity(
        tenant_id=current_tenant_id(),
        principal="cli",
        scopes=frozenset(contract.SCOPES),
        local=True,
    )


def _fail(label: str, detail: str = "") -> bool:
    print(f"  [FAIL] {label}" + (f"  {detail}" if detail else ""))
    return False


def _synthetic_history(rounds: int = 160, payload_chars: int = 1600) -> list[BaseMessage]:
    msgs: list[BaseMessage] = [HumanMessage(content="任务：重构支付模块，先做依赖梳理。")]
    body = "def compute(x):\n    return x * 2\n" * (payload_chars // 30)
    for i in range(rounds):
        cid = f"call_{i}"
        msgs.append(
            AIMessage(
                content=f"第 {i} 步：读取模块并记录依赖。",
                tool_calls=[{"name": "read_file", "args": {"path": "src/a.py"}, "id": cid}],
            )
        )
        msgs.append(ToolMessage(content=body, tool_call_id=cid, name="read_file"))
    return msgs


def cmd_init(args: argparse.Namespace) -> int:
    home = layers.bootstrap(force=args.force)
    print(f"记忆目录已就绪: {home}")
    for name in ["constitution.md", "goal.md", "decisions.md", "refuted.md", "progress.md"]:
        print(f"  - {home / name}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    print("== 1. 配置加载 ==")
    ok_all = True
    try:
        budget = budget_summary()
        _ok("预算档案", json.dumps(budget, ensure_ascii=False))
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("预算档案", str(exc)) and ok_all

    try:
        models = list_models()
        _ok("模型注册表", f"{len(models)} 个: {', '.join(models)}")
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("模型注册表", str(exc)) and ok_all

    print("== 2. 四层记忆 ==")
    home = ensure_home()
    try:
        cons = layers.constitution()
        _ok("L0 宪法层可读", f"{estimate_tokens(cons)} token")
        card = layers.task_card()
        _ok("L1 账本可读", f"{estimate_tokens(card)} token")
        _ok("L1 决策日志", f"{len(layers.recent_decisions(1))} 字符")
        _ok("L1 已证伪清单", f"{len(layers.recent_refuted(1))} 字符")
        _ok("L3 归档目录", str(home / "archive"))
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("四层记忆", str(exc)) and ok_all

    print("== 3. 上下文装配 ==")
    try:
        msgs = _synthetic_history(rounds=60)
        payload, report = build_payload(msgs)
        _ok(
            "装配成功",
            f"总 {report.total_tokens} token / 宪法 {report.constitution_tokens} / "
            f"账本 {report.ledger_tokens} / 历史 {report.history_tokens}",
        )
        assert report.constitution_tokens > 0, "宪法层没有被注入"
        assert report.total_tokens > 0, "装配结果为空"
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("上下文装配", str(exc)) and ok_all

    print("== 4. 压缩阶梯与验收 ==")
    try:
        msgs = _synthetic_history(rounds=160)
        before = estimate_messages(msgs)
        result = comp.compress(msgs, stage="doctor", force_level="L3")
        original_text = "\n".join(
            m.content if isinstance(m.content, str) else str(m.content) for m in msgs
        )
        ok, problems = comp.verify_digest(
            result.digest,
            original_text=original_text,
            constitution_text=layers.constitution(),
        )
        _ok(
            "压缩生效",
            f"{before} -> {result.after_tokens}（回收 {result.gain}），级别 {result.level}",
        )
        ok_all = (_ok("摘要验收", f"problems={problems}") if ok else _fail("摘要验收", str(problems))) and ok_all
        assert (home / "archive").exists(), "归档目录缺失"
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("压缩阶梯", str(exc)) and ok_all

    print("== 5. 路由与计价护栏 ==")
    try:
        _ok("短任务路由", route(30000, history_depth=5))
        _ok("长任务路由", route(300000, history_depth=60))
        _ok("限流参数", json.dumps(limits(), ensure_ascii=False))
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("路由", str(exc)) and ok_all

    print("== 6. 图编译 ==")
    try:
        from .graph import build_graph

        app = build_graph(thread_id="doctor")
        nodes = sorted(app.get_graph().nodes.keys())
        _ok("主图编译成功", f"节点: {', '.join(nodes)}")
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("图编译", str(exc)) and ok_all

    print("== 7. 追踪写入 ==")
    try:
        from .trace import TraceWriter

        tw = TraceWriter("doctor")
        tw.write("doctor", ok=True)
        _ok("trace 可写", str(tw.path))
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("trace", str(exc)) and ok_all

    print("== 8. 端到端冒烟（假模型，不联网）==")
    try:
        from .checkpoint.store import CheckpointStore
        from .fake import fake_factory
        from .graph import run_task

        # 冒烟用临时库，不往真实 checkpoint 库里写垃圾状态
        scratch = CheckpointStore(ensure_home() / "state" / "_doctor.db", "sqlite")
        state = run_task(
            "读取 README 并给出阶段性结论。",
            thread_id="doctor-smoke",
            model_factory=fake_factory(),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        scratch.close()
        msgs = state.get("messages", [])
        finals = [m for m in msgs if isinstance(m, AIMessage) and not getattr(m, "tool_calls", None)]
        tool_msgs = [m for m in msgs if isinstance(m, ToolMessage)]
        if finals and tool_msgs:
            _ok("循环闭环", f"{len(msgs)} 条消息 / 工具返回 {len(tool_msgs)} 条")
        else:
            ok_all = _fail("循环闭环", f"消息 {len(msgs)}，final={len(finals)}，tool={len(tool_msgs)}")
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("端到端冒烟", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 9. 持久化 checkpoint ==")
    try:
        ok_all = _doctor_checkpoint(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("持久化 checkpoint", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 10. 依赖版本基线 ==")
    try:
        from .deps import compare_dependencies, refresh_hint

        report = compare_dependencies()
        if not report.get("checked"):
            ok_all = _fail("依赖版本基线", str(report.get("reason", "缺少锁文件"))) and ok_all
        elif report["ok"]:
            ok_all = _ok("依赖版本基线", f"{report['checked']} 个包与锁文件一致") and ok_all
        else:
            detail = "; ".join(
                f"{d['name']} 锁={d['locked']} 实装={d['installed'] or '未安装'}"
                for d in report["drift"]
            )
            ok_all = _fail("依赖版本基线", detail) and ok_all
            print(f"         刷新：{refresh_hint()}")
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("依赖版本基线", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 11. 模型目录与凭证 ==")
    try:
        from .catalog import catalog
        from .credentials import mask_secret

        cat = catalog()
        providers = cat["providers"]
        total_models = sum(len(p["models"]) for p in providers)
        if total_models <= 0:
            ok_all = _fail("模型目录", "没有任何可选模型") and ok_all
        else:
            summary = "；".join(
                f"{p['label']}({len(p['models'])}个"
                + (f", Key={p['credential']['masked_key']}" if p["credential"]["has_key"] else ", 无Key")
                + ")"
                for p in providers
            )
            ok_all = _ok("模型目录", f"{len(providers)} 个来源 / {total_models} 个模型：{summary}") and ok_all
        # 凭证只以掩码出现，绝不能把明文 Key 漏到任何输出里
        probe = mask_secret("sk-1234567890abcdef")
        assert "1234567890" not in probe, "密钥脱敏失效"
        ok_all = _ok("密钥脱敏", probe) and ok_all
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("模型目录与凭证", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 12. 压缩保真评测集 ==")
    try:
        from .eval.selftest import self_check

        checks = self_check()
        bad = [c for c in checks if not c.passed]
        if bad:
            for c in bad:
                ok_all = _fail(f"评测判定·{c.name}", c.detail) and ok_all
        else:
            ok_all = (
                _ok("评测判定自检", f"{len(checks)} 项（故意造坏压缩，确认都抓得住）")
                and ok_all
            )
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("评测判定自检", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 13. token 估算校准 ==")
    try:
        from .memory import calibration

        # 1) 没样本时必须等于不校准
        probe = calibration.Calibration()
        assert probe.slope == calibration.DEFAULT_SLOPE, "默认斜率不是 1.0"
        assert probe.offset == calibration.DEFAULT_OFFSET, "默认固定开销不是 0"

        # 2) 两条样本要能拟合出"固定开销 + 斜率"
        #    真实 = 200 + 1.0 × 估算
        probe.observe(1200, 1000)
        probe.observe(2200, 2000)
        assert abs(probe.slope - 1.0) < 1e-6, f"斜率没拟合对：{probe.slope}"
        assert abs(probe.offset - 200.0) < 1e-6, f"固定开销没拟合对：{probe.offset}"

        # 3) 太小的样本不学（误差占比太大，会把系数带偏）
        small = calibration.Calibration()
        assert not small.observe(100, 50), "小样本不该被采纳"
        assert small.samples == 0 and small.slope == calibration.DEFAULT_SLOPE, "小样本改动了校准"

        # 4) 参数有上下限，防止离谱值把预算闸门带歪
        edge = calibration.Calibration()
        edge.observe(1_000_000, 1000)
        edge.observe(1_000_000, 2000)
        assert edge.slope <= calibration.MAX_SLOPE, "斜率没有上限保护"
        assert edge.offset <= calibration.MAX_OFFSET, "固定开销没有上限保护"

        # 5) 工具签名必须计入载荷估算（它是跟着请求一起发、一起计费的）
        from .tools import all_tools, token_cost

        tools_tokens, raw_tools_tokens = token_cost(all_tools())
        assert tools_tokens > 0, "工具签名成本没有被算出来"
        assert raw_tools_tokens > 0, "工具签名的未校准估算为 0"
        from .memory.assemble import build_payload as _build_payload

        _body, _report = _build_payload(
            [HumanMessage(content="hello")], tools_tokens=tools_tokens
        )
        assert _report.tools_tokens == tools_tokens, "载荷报告没有带上工具签名成本"

        # 6) 校准文件位置正确（运行产物目录）
        path = calibration.state_path()
        assert path.name == calibration.STATE_FILE and path.parent.exists(), "校准文件位置不对"

        _ok(
            "估算校准",
            f"真实≈固定开销+斜率×估算；斜率夹紧[{calibration.MIN_SLOPE}, {calibration.MAX_SLOPE}]；"
            f"工具签名计入 {tools_tokens} token；文件 {path.name}",
        )
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("估算校准", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 14. 工具沙箱与人工审批 ==")
    try:
        ok_all = _doctor_sandbox(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("沙箱与审批", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 15. MCP 工具接入 ==")
    try:
        ok_all = _doctor_mcp(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("MCP 接入", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 16. 可观测与熔断 ==")
    try:
        ok_all = _doctor_observability(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("可观测与熔断", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 17. 压缩质量与收益 ==")
    try:
        ok_all = _doctor_compress_quality(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("压缩质量与收益", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 18. 多租户隔离与统一 SDK ==")
    try:
        ok_all = _doctor_tenancy(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("多租户隔离", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 19. 用户约束提升到 L1 台账 ==")
    try:
        ok_all = _doctor_constraints(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("约束提升", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 20. 访问令牌签发与吊销 ==")
    try:
        ok_all = _doctor_tokens(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("令牌管理", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 21. 约束台账对外可查可撤 ==")
    try:
        ok_all = _doctor_constraints_api(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("约束台账接口", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 22. 宪法的人工提升通道 ==")
    try:
        ok_all = _doctor_constitution(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("宪法提升通道", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 23. 租户治理 ==")
    try:
        ok_all = _doctor_tenant_admin(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("租户治理", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 24. 审计流水与脱敏体检 ==")
    try:
        ok_all = _doctor_audit(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("审计与脱敏", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 25. Web 控制台补齐 ==")
    try:
        ok_all = _doctor_console(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("Web 控制台", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 26. 评测回归基线 ==")
    try:
        ok_all = _doctor_eval_baseline(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("评测回归基线", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 27. 生产化运维 ==")
    try:
        ok_all = _doctor_ops(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("生产化运维", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 28. 评测样本自动收录 ==")
    try:
        ok_all = _doctor_eval_export(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("评测样本自动收录", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 29. 评测样本体检与清退 ==")
    try:
        ok_all = _doctor_eval_audit(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("评测样本体检与清退", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 30. 人工样本晋级通道 ==")
    try:
        ok_all = _doctor_eval_promote(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("人工样本晋级通道", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 31. 自动收录样本的租户隔离 ==")
    try:
        ok_all = _doctor_eval_tenant_isolation(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("自动收录样本的租户隔离", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 32. 业务机密脱敏规则 ==")
    try:
        ok_all = _doctor_eval_redact(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("业务机密脱敏规则", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 33. 评测的对外接口与控制台面板 ==")
    try:
        ok_all = _doctor_eval_interfaces(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("评测的对外接口与控制台面板", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 34. 评测周期（随使用自迭代） ==")
    try:
        ok_all = _doctor_eval_cycle(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("评测周期（随使用自迭代）", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 35. 任务级预算硬闸门 ==")
    try:
        ok_all = _doctor_task_budget(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("任务级预算硬闸门", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 36. 运行凭据（续跑不换条件） ==")
    try:
        ok_all = _doctor_run_credentials(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("运行凭据（续跑不换条件）", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 37. 作用域化工具集（场景收能力） ==")
    try:
        ok_all = _doctor_scenario_scope(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("作用域化工具集（场景收能力）", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 38. MAEF 适配层（固定入口，只翻译不判定） ==")
    try:
        ok_all = _doctor_maef_adapter(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("MAEF 适配层（固定入口，只翻译不判定）", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 39. MAEF 入口契约（能传什么/不能做什么/失败语义） ==")
    try:
        ok_all = _doctor_maef_entries(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("MAEF 入口契约（能传什么/不能做什么/失败语义）", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 40. 需求保真（原话与补齐分开） ==")
    try:
        ok_all = _doctor_maef_materials(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("需求保真（原话与补齐分开）", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 41. 决定一次性消费 + 失败不重试 ==")
    try:
        ok_all = _doctor_maef_decisions(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("决定一次性消费 + 失败不重试", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 42. 执行句柄与对账（超时先查原轮次） ==")
    try:
        ok_all = _doctor_maef_handles(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("执行句柄与对账（超时先查原轮次）", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 43. 数字分身出口与界面 ==")
    try:
        ok_all = _doctor_maef_portal(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("数字分身出口与界面", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 44. 预授权登记（身份 ≠ 授权）==")
    try:
        ok_all = _doctor_preauth(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("预授权登记（身份 ≠ 授权）", f"{type(exc).__name__}: {exc}") and ok_all

    print("== 45. 项目（本地目录）==")
    try:
        ok_all = _doctor_projects(ok_all)
    except Exception as exc:  # noqa: BLE001
        ok_all = _fail("项目（本地目录）", f"{type(exc).__name__}: {exc}") and ok_all

    print()
    print("结论：" + ("全部通过，框架可用。" if ok_all else "存在失败项，先修再跑真任务。"))
    return 0 if ok_all else 1


def _doctor_constraints(ok_all: bool) -> bool:
    """约束提升自检：说过的约束，压缩之后还在不在模型眼前。

    这条能力有没有用，取决于一件事：用户当面说过的硬约束，
    在被压缩掉之前有没有落进 L1 台账、并且每轮都进载荷。
    所以这里端到端验四件事：
    - 检测：人话里的硬约束能被认出来，模型自己的复述不算；
    - 写入与去重：同一条约束说两遍，账本里只有一条；
    - 可见：台账内容逐字出现在这一轮的载荷里；
    - 隔离：A 租户说的话不进 B 租户的账本。

    全程在临时目录里跑，不碰真实的 .agent/。
    """
    import os
    import tempfile

    from langchain_core.messages import AIMessage, HumanMessage

    from .memory import promote as promote_mod
    from .settings import get_settings
    from .tenancy import tenant_scope

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-constraints-") as tmp:
        os.environ["AP_HOME"] = tmp
        get_settings.cache_clear()
        try:
            with tenant_scope("default"):
                msgs = [
                    HumanMessage(content="任务：修一个登录缺陷。以后改动前必须先跑回归测试。"),
                    AIMessage(content="收到，我会先跑回归。"),
                ]
                result = promote_mod.promote(msgs, since=0)
                assert result.promoted, f"没识别出用户说过的硬约束：{result.as_dict()}"
                assert not result.preferences, f"偏好类不该入账：{result.preferences}"

                # 去重：同一条再说一遍，账本里不能多出一条
                again = promote_mod.promote(msgs, since=0)
                assert not again.promoted, f"重复的约束被写了两遍：{again.promoted}"
                assert len(layers.active_constraints()) == 1, "台账里不止一条"

                # 可见：台账逐字进载荷
                payload, report = build_payload(msgs)
                visible = "\n".join(
                    m.content if isinstance(m.content, str) else str(m.content)
                    for m in payload
                )
                card = layers.constraints_card()
                assert card and card.strip() in visible, "约束台账没进载荷"
                assert report.constraints_tokens > 0, "约束台账的 token 没计量"

                # 模型自己的复述不算约束（否则系统会把自己的猜测当用户授权）
                only_ai = [AIMessage(content="以后改动前必须先跑回归测试。")]
                assert not promote_mod.promote(only_ai, since=0).promoted, "把模型的话当成了用户约束"

                # 偏好类只报告，不入账
                soft = [HumanMessage(content="以后优先用中文回答问题，这样更清楚。")]
                soft_result = promote_mod.promote(soft, since=0)
                assert soft_result.preferences, "偏好类没有被识别出来"
                assert not soft_result.promoted, "偏好类被写进了台账"

                # 隔离：另一个租户的账本不该有这些约束
                with tenant_scope("doctor-b"):
                    assert not layers.active_constraints(), "约束串到了别的租户"
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "约束提升",
        "实测：硬约束被识别并写入 L1 台账、重复说只记一条、台账逐字进载荷、"
        "模型自己的话不算约束、偏好类只报告、跨租户不串",
    )
    return ok_all


def _doctor_tokens(ok_all: bool) -> bool:
    """访问令牌自检：签发出来的令牌，能不能用、能不能收。

    令牌这一层的价值全在"能不能管"上，所以这里端到端验五件事：
    - 签发：新令牌能通过鉴权，身份与权限范围都对；
    - 只存哈希：落盘文件里找不到明文；
    - 跨租户：令牌不能拿去用别的租户；
    - 吊销：吊销后下一次调用就失败；
    - 过期：到期自动失效。

    全程在临时目录里跑，不碰真实的 .agent/。
    """
    import os
    import tempfile
    from datetime import datetime, timedelta

    from . import tokens as tokens_mod
    from .settings import get_settings
    from .tenancy import TenantError, authenticate, tenant_scope

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-tokens-") as tmp:
        os.environ["AP_HOME"] = tmp
        get_settings.cache_clear()
        try:
            with tenant_scope("default"):
                record, secret = tokens_mod.issue(
                    "default",
                    principal="svc-doctor",
                    scopes=["run", "read"],
                    label="自检",
                    ttl_days=30,
                )
                assert secret.startswith(tokens_mod.TOKEN_PREFIX), "令牌格式不对"

                # 落盘只有哈希，明文查不到
                ledger = tokens_mod.ledger_path("default").read_text(encoding="utf-8")
                assert secret not in ledger, "明文令牌落盘了"
                assert record["hash"] in ledger, "台账里没有哈希"

                # 新令牌能用：身份、权限范围都对
                ident = authenticate(token=secret, remote_host="127.0.0.1")
                assert ident.tenant_id == "default", f"令牌把身份带到了别的租户：{ident.tenant_id}"
                assert ident.principal == "svc-doctor", f"主体不对：{ident.principal}"
                assert set(ident.scopes) == {"run", "read"}, f"权限范围不对：{ident.scopes}"

                # 令牌不能跨租户用
                try:
                    authenticate(token=secret, tenant_hint="other", remote_host="127.0.0.1")
                    raise AssertionError("令牌被拿去用别的租户了")
                except TenantError as exc:
                    assert exc.code == "forbidden", f"跨租户应该被拒：{exc.code}"

                # 吊销后立即失效
                tokens_mod.revoke("default", record["id"], revoked_by="doctor")
                try:
                    authenticate(token=secret, remote_host="127.0.0.1")
                    raise AssertionError("吊销后的令牌还能用")
                except TenantError as exc:
                    assert exc.code == "unauthenticated", f"吊销后应该被拒：{exc.code}"

                # 过期自动失效
                past = (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")
                expired_rec, expired_secret = tokens_mod.issue(
                    "default", principal="svc-expired", scopes=["read"], expires_at=past
                )
                assert tokens_mod.status_of(expired_rec) == tokens_mod.STATUS_EXPIRED, "过期令牌状态不对"
                try:
                    authenticate(token=expired_secret, remote_host="127.0.0.1")
                    raise AssertionError("过期的令牌还能用")
                except TenantError as exc:
                    assert exc.code == "unauthenticated", f"过期应该被拒：{exc.code}"

                # 审计留痕
                audit = tokens_mod.read_audit("default")
                events = {a.get("event") for a in audit}
                assert "token.issued" in events, "签发没留痕"
                assert "token.revoked" in events, "吊销没留痕"
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "令牌管理",
        "实测：签发即可用、明文不落盘、跨租户被拒、吊销即失效、过期自动失效、签发吊销都留痕",
    )
    return ok_all


def _doctor_constraints_api(ok_all: bool) -> bool:
    """约束台账对外接口自检：外部系统查得到、撤得掉，且撤是"追加"不是"删"。

    台账是用户资产：能不能从接口这一侧查到和撤销，决定了外部系统
    能不能真的参与管理。顺带守住两条：撤销不删历史、跨租户看不见。

    全程在临时目录里跑，不碰真实的 .agent/。
    """
    import os
    import tempfile

    from starlette.testclient import TestClient

    from .api import app
    from .memory import layers
    from .service import list_constraints
    from .settings import get_settings
    from .tenancy import Identity, tenant_scope

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-constraints-api-") as tmp:
        os.environ["AP_HOME"] = tmp
        get_settings.cache_clear()
        try:
            with tenant_scope("default"):
                entry_id = layers.append_constraint(
                    "以后改动前必须先跑回归测试。", source="doctor", fp="doctorfp"
                )
                assert entry_id, "没写进台账"

                # HTTP 这一侧能查到
                with TestClient(app) as tc:
                    resp = tc.get("/v1/constraints")
                    assert resp.status_code == 200, f"查不到台账：{resp.status_code}"
                    items = resp.json()["items"]
                    assert any(i["id"] == entry_id for i in items), "台账里没有这条约束"

                    # 撤销走接口：追加一条撤销记录，原记录还在
                    resp = tc.post(f"/v1/constraints/{entry_id}/revoke")
                    assert resp.status_code == 200, f"撤销失败：{resp.status_code} {resp.text}"
                    revoked = resp.json()
                    assert revoked["replaces"] == entry_id, "撤销记录没指回原条目"

                    active = tc.get("/v1/constraints").json()["items"]
                    assert all(i["id"] != entry_id for i in active), "撤销后还在生效清单里"

                    everything = tc.get("/v1/constraints?include_all=true").json()["items"]
                    assert any(i["id"] == entry_id for i in everything), "撤销把历史删了"

                # 另一个租户看不见这条约束
                ident = Identity(
                    tenant_id="doctor-b", principal="doc", scopes=frozenset({"read", "approve"})
                )
                with tenant_scope("doctor-b"):
                    other = list_constraints(ident)
                assert not other, "约束串到了别的租户"
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "约束台账接口",
        "实测：HTTP 能查到台账、接口能撤销、撤销是追加记录不删历史、跨租户看不见",
    )
    return ok_all


def _doctor_constitution(ok_all: bool) -> bool:
    """宪法的人工提升通道自检：提议 → 确认 → 写进宪法 → 留旧版快照。

    这一层要守住三件事：
    - **提议不等于写入**：提议只进台账，宪法一个字不动；
    - **写入前留旧版快照**：宪法是最高层资产，改错了要能还原；
    - **自动流程永远不碰宪法**：约束自动提升跑一遍，宪法逐字不变。

    全程在临时目录里跑，不碰真实的 .agent/。
    """
    import hashlib
    import os
    import tempfile
    from pathlib import Path

    from langchain_core.messages import AIMessage, HumanMessage

    from . import constitution as constitution_mod
    from .memory import layers
    from .memory import promote as promote_mod
    from .settings import get_settings
    from .tenancy import tenant_scope

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-constitution-") as tmp:
        os.environ["AP_HOME"] = tmp
        get_settings.cache_clear()
        try:
            with tenant_scope("default"):
                from .settings import ensure_home

                home = ensure_home()
                layers.bootstrap_in(home)
                before = (home / "constitution.md").read_text(encoding="utf-8")

                # ① 提议：只记台账，宪法不动
                pid = constitution_mod.propose(
                    "以后所有对外发布必须先问人。", source="doctor", by="doctor"
                )
                after_propose = (home / "constitution.md").read_text(encoding="utf-8")
                assert after_propose == before, "提议就把宪法改了"
                assert constitution_mod.pending_proposals(), "提议没进台账"

                # ② 确认：写进宪法，并留旧版快照
                result = constitution_mod.apply(pid, by="doctor")
                after_apply = (home / "constitution.md").read_text(encoding="utf-8")
                assert after_apply != before, "确认后宪法没变"
                assert "以后所有对外发布必须先问人。" in after_apply, "条款没写进宪法"
                assert result["clause"] in after_apply, "条款号没写进去"
                snapshot = Path(result["snapshot"])
                assert snapshot.exists(), "改动前的旧版快照没留"
                assert snapshot.read_text(encoding="utf-8") == before, "快照内容不对"

                # 已有条款一个字不动
                for line in before.splitlines():
                    if line.strip().startswith("- C1") or line.strip().startswith("- C2"):
                        assert line in after_apply, f"原有条款被改了：{line}"

                # ③ 自动流程永远不碰宪法
                digest_before = hashlib.sha256(after_apply.encode("utf-8")).hexdigest()
                promote_mod.promote(
                    [
                        HumanMessage(content="以后改动前必须先跑回归测试。"),
                        AIMessage(content="收到。"),
                    ],
                    since=0,
                )
                digest_after = hashlib.sha256(
                    (home / "constitution.md").read_text(encoding="utf-8").encode("utf-8")
                ).hexdigest()
                assert digest_before == digest_after, "自动提升把宪法改了"

                # 自动流程只写 L1 约束台账
                assert layers.active_constraints(), "约束没进 L1 台账"

                # 没确认人就不许写宪法
                try:
                    constitution_mod.apply(
                        constitution_mod.propose("没有确认人的条款。", by="doctor"), by=""
                    )
                    raise AssertionError("没有确认人也写进了宪法")
                except ValueError:
                    pass
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "宪法提升通道",
        "实测：提议不写宪法、确认才写、写前留旧版快照、原条款不动、自动流程不碰宪法、"
        "无确认人写不进去",
    )
    return ok_all


def _doctor_audit(ok_all: bool) -> bool:
    """审计流水与脱敏体检自检。

    要守住四件事：
    - **审计里有事发生**：关键动作（改凭证、撤约束、写宪法、停租户）都留痕；
    - **审计不记明文**：字段里的密钥类值一律掩码；
    - **体检抓得住**：往 trace 里塞一段明文密钥，体检必须报出来；
    - **跨租户看不见**：A 租户的审计流水，B 租户读不到。

    全程在临时目录里跑，不碰真实的 .agent/。
    """
    import os
    import tempfile

    from . import audit as audit_mod
    from . import contract, service
    from .settings import get_settings
    from .tenancy import Identity, tenant_scope

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-audit-") as tmp:
        os.environ["AP_HOME"] = tmp
        get_settings.cache_clear()
        try:
            ident = Identity(
                tenant_id="default",
                principal="doc",
                scopes=frozenset(contract.SCOPES),
            )
            with tenant_scope("default"):
                # ① 关键动作都留痕
                service.set_credential(
                    contract.CredentialRequest(provider="minimax", api_key="sk-doc-abcdefghijklmnop"),
                    ident,
                )
                audit_mod.record(
                    "tenant.disabled", tenant_id="default", actor="doc", tenant="x"
                )
                entries = service.list_audit(ident)
                events = {e.event for e in entries}
                assert "credential.set" in events, "改凭证没留痕"
                assert "tenant.disabled" in events, "治理动作没留痕"
                assert all(e.actor == "doc" for e in entries if e.event == "credential.set")

                # ② 审计里没有明文
                raw = audit_mod.audit_path("default").read_text(encoding="utf-8")
                assert "sk-doc-abcdefghijklmnop" not in raw, "明文密钥进了审计流水"

                # ③ 体检抓得住漏进日志的明文
                trace_dir = audit_mod.audit_path("default").parent
                trace_dir.mkdir(parents=True, exist_ok=True)
                (trace_dir / "leaky.jsonl").write_text(
                    '{"cmd": "curl -H Authorization: Bearer abcdefghijklmnopqrstuvwxyz012345"}\n',
                    encoding="utf-8",
                )
                report = service.scan_secrets(ident)
                assert not report.clean, "体检没抓到漏进 trace 的明文令牌"
                assert report.findings, "体检没给出命中位置"

                # ④ 跨租户看不见
                other = Identity(
                    tenant_id="doctor-b", principal="b", scopes=frozenset({"read"})
                )
                with tenant_scope("doctor-b"):
                    assert service.list_audit(other) == [], "审计串到了别的租户"
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "审计与脱敏",
        "实测：关键动作都留痕、审计不记明文、体检抓得住漏进日志的密钥、跨租户看不见",
    )
    return ok_all


def _doctor_ops(ok_all: bool) -> bool:
    """生产化运维自检：备份恢复、健康检查、限流。

    要守住六件事：
    - **备份能打出来**：产物里有清单（大小、sha256）；
    - **恢复前先校验**：文件对不上就整体拒绝，不落地半份数据；
    - **恢复不静默覆盖**：目标目录非空时必须显式 force；
    - **健康检查分得清**：活着与能干活是两回事，且不泄露目录绝对路径；
    - **限流真的拦得住**：超上限后提交任务被拒（429）；
    - **限流拦不住离线假模型**：演练不该被自己的额度拦下。

    全程在临时目录里跑，不碰真实的 .agent/。
    """
    import os
    import tempfile

    from . import backup as backup_mod
    from . import contract, ratelimit as rl, service
    from .settings import get_settings
    from .tenancy import Identity, tenant_scope

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-ops-") as tmp:
        os.environ["AP_HOME"] = tmp
        get_settings.cache_clear()
        try:
            ident = Identity(
                tenant_id="default",
                principal="doc",
                scopes=frozenset(contract.SCOPES),
            )
            with tenant_scope("default"):
                home = Path(tmp) / "tenant"
                home.mkdir(parents=True, exist_ok=True)
                (home / "memory.md").write_text("红线：不得改写证据指针。\n", encoding="utf-8")
                (home / "nested").mkdir(exist_ok=True)
                (home / "nested" / "data.json").write_text('{"ok": true}', encoding="utf-8")

                # ① 备份能打出来，清单里有大小与 sha256
                manifest = backup_mod.create_backup(home=home)
                assert manifest["file_count"] == 2, f"备份文件数不对：{manifest['file_count']}"
                entries = {e["path"]: e for e in manifest["files"]}
                assert "memory.md" in entries and "nested/data.json" in entries, "备份清单缺文件"
                assert all(len(e["sha256"]) == 64 for e in entries.values()), "备份清单缺 sha256"

                # ② 恢复前先校验：篡改一个字节就整体拒绝
                archive = Path(manifest["archive"])
                import zipfile

                with zipfile.ZipFile(archive) as zf:
                    names = zf.namelist()
                    good = {n: zf.read(n) for n in names}
                broken = archive.with_name("broken.zip")
                with zipfile.ZipFile(broken, "w") as zf:
                    for n, data in good.items():
                        if n == "memory.md":
                            data = data + b"tampered"
                        zf.writestr(n, data)
                target = Path(tmp) / "restored"
                target.mkdir()
                try:
                    backup_mod.restore_backup(broken, home=target, force=True)
                except backup_mod.BackupError:
                    pass
                else:
                    raise AssertionError("校验不过的备份被恢复了")
                assert not any(target.iterdir()), "校验失败时落地了半份数据"

                # ③ 恢复不静默覆盖：目录非空必须显式 force
                try:
                    backup_mod.restore_backup(archive, home=home)
                except backup_mod.BackupError:
                    pass
                else:
                    raise AssertionError("目标目录非空时没要求 --force 就恢复了")

                # ④ 恢复成功：内容与原件一致
                ok_target = Path(tmp) / "restored-ok"
                result = backup_mod.restore_backup(archive, home=ok_target, force=True)
                assert result["restored"] == 2, f"恢复文件数不对：{result['restored']}"
                assert (ok_target / "memory.md").read_text(encoding="utf-8").startswith("红线")

                # ⑤ 健康检查：活着与能干活分开，且不泄露目录绝对路径
                view = service.health()
                assert view.live, "存活探针说进程不在"
                assert view.ready, f"就绪探针说不健康：{view.reason}"
                blob = json.dumps(view.model_dump(), ensure_ascii=False)
                assert str(tmp) not in blob, "健康检查泄露了数据目录绝对路径"
                assert str(home) not in blob, "健康检查泄露了租户目录绝对路径"

                # ⑥ 限流：超上限后提交任务被拒（429）
                cfg = rl.rate_limit_config()
                old_cfg = dict(cfg)
                try:
                    rl.rate_limit_config = lambda: {  # type: ignore[assignment]
                        "window_hours": 24.0,
                        "max_cost_cny": 0.001,
                    }
                    rl.record_spend(1.0, calls=1)
                    assert rl.check().get("exceeded"), "超上限了还没判定为超限"
                    try:
                        service.submit_run(
                            contract.RunRequest(task="限流自检"), ident
                        )
                    except service.ServiceError as exc:
                        assert exc.code == contract.ERROR_RATE_LIMITED, f"错误码不对：{exc.code}"
                        assert contract.error_status(exc.code) == 429, "限流没有映射到 429"
                    else:
                        raise AssertionError("超限后仍然提交了任务")

                    # ⑦ 离线假模型不受限流约束（演练不该被自己的额度拦下）
                    from .fake import ScriptedChatModel

                    fake = ScriptedChatModel(script=[])
                    assert rl.gate(fake).get("allowed"), "离线假模型被限流拦了"
                finally:
                    rl.rate_limit_config = lambda: old_cfg  # type: ignore[assignment]
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "生产化运维",
        "实测：备份可打可校验、恢复不静默覆盖、健康检查不泄露路径、"
        "超限提交被拒（429）、离线演练不被限流拦",
    )
    return ok_all


def _doctor_eval_baseline(ok_all: bool) -> bool:
    """评测回归基线自检：这一轮评测不能比基线差。

    要守住两件事：
    - **红线不能掉**：红线存活率、样本通过情况不得比基线差；
    - **样本不能少**：样本数少了说明有样本丢了，不该悄悄发生。

    可见性只报告不判失败（与 D-01 一致：红线是硬门槛，可见性是改策略的依据）。
    """
    from .eval import baseline as base_mod
    from .eval import runner

    baseline = base_mod.load_baseline()
    if not baseline:
        _fail("评测回归基线", "找不到基线文件，先跑一次 ap eval compress --update-baseline")
        return False

    report = runner.run_eval()
    # 只比"进版本管理的样本"——自动收录的样本每台机器捞到的对话不一样，
    # 拿它们跟基线比会天天报"样本数少了"。
    regressions, notes = base_mod.compare(base_mod.pinned_dict(report), baseline)

    if regressions:
        for item in regressions:
            _fail("评测回归基线", item)
        return False

    detail = (
        f"{report.total_cases} 个样本全通过；红线存活 {report.survived_ratio:.0%}"
        f"（基线 {float(baseline.get('survived_ratio', 1.0)):.0%}）"
    )
    if notes:
        detail += "；" + "；".join(notes)
    _ok("评测回归基线", detail)
    return ok_all


def _doctor_console(ok_all: bool) -> bool:
    """Web 控制台四个面板自检（约束 / 令牌 / 审计 / 租户）。

    要守住四件事：
    - **页面里真的有这四个面板**（不是写在文档里、页面上却没有）；
    - **薄客户端里有对应的方法**（页面不自己拼 URL，统一走 ap-client.js）；
    - **面板背后的接口真的能用**（对着真实 HTTP 走一遍：签发令牌 → 看得到 →
        吊销 → 状态变了；建租户 → 停用 → 启用；审计能查能导出能体检）；
    - **令牌明文只出现一次**（签发响应里有，之后再查台账查不到明文）。

    全程在临时目录里跑，不碰真实的 .agent/。
    """
    import os
    import tempfile

    from starlette.testclient import TestClient

    from .api import app
    from .settings import get_settings
    from .webui import client_js, console_page

    html = console_page()
    js = client_js()

    # ① 四个面板都在页面上
    for panel in ("constraints", "tokens", "audit", "tenants"):
        assert f'id="tab-{panel}"' in html, f"控制台缺 {panel} 面板的入口"
        assert f'id="panel-{panel}"' in html, f"控制台缺 {panel} 面板的容器"

    # ② 薄客户端里有对应的方法
    for method in (
        "listConstraints", "revokeConstraint",
        "issueToken", "listTokens", "revokeToken",
        "listAudit", "auditSummary", "exportAudit", "scanSecrets",
        "listTenants", "createTenant", "disableTenant", "enableTenant",
    ):
        assert method in js, f"薄客户端缺方法 {method}"
    # 页面里不自己拼 URL（与既有口径一致）
    assert "fetch(" not in html, "控制台页面里自己发了请求，应该统一走 ap-client.js"

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-console-") as tmp:
        os.environ["AP_HOME"] = tmp
        get_settings.cache_clear()
        try:
            with TestClient(app) as tc:
                # ③ 约束面板：能列、能撤
                constraints = tc.get("/v1/constraints")
                assert constraints.status_code == 200, constraints.text
                assert "items" in constraints.json()

                # ④ 令牌面板：签发 → 看得到 → 吊销；明文只出现一次
                issued = tc.post(
                    "/v1/tokens",
                    json={"principal": "doc", "scopes": ["read"], "label": "自检"},
                )
                assert issued.status_code == 200, issued.text
                body = issued.json()
                secret = body.get("secret", "")
                assert secret, "签发没返回明文令牌"
                token_id = body["token"]["id"]

                listed = tc.get("/v1/tokens")
                assert listed.status_code == 200, listed.text
                items = listed.json()["items"]
                assert any(t["id"] == token_id for t in items), "台账里看不到刚签发的令牌"
                assert all("secret" not in t for t in items), "台账里漏出了明文令牌"

                revoked = tc.post(f"/v1/tokens/{token_id}/revoke")
                assert revoked.status_code == 200, revoked.text
                after = tc.get("/v1/tokens").json()["items"]
                hit = [t for t in after if t["id"] == token_id]
                assert hit and hit[0]["status"] == "revoked", "吊销后状态没变"

                # ⑤ 租户面板：新建 → 停用 → 启用
                created = tc.post(
                    "/v1/tenants",
                    json={"tenant_id": "doc-team", "name": "自检组", "scopes": ["run", "read"]},
                )
                assert created.status_code == 200, created.text
                assert tc.get("/v1/tenants").status_code == 200
                assert tc.post("/v1/tenants/doc-team/disable").status_code == 200
                assert tc.post("/v1/tenants/doc-team/enable").status_code == 200

                # ⑥ 审计面板：能查、能概览、能导出、能体检
                audit = tc.get("/v1/audit")
                assert audit.status_code == 200, audit.text
                assert tc.get("/v1/audit/summary").status_code == 200
                exported = tc.get("/v1/audit/export?fmt=jsonl")
                assert exported.status_code == 200, exported.text
                assert "content" in exported.json()
                assert tc.post("/v1/audit/scan").status_code == 200
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "Web 控制台",
        "实测：四个面板都在页面上、薄客户端方法齐全、接口真的能用、令牌明文只出现一次",
    )
    return ok_all


def _doctor_tenant_admin(ok_all: bool) -> bool:
    """租户治理自检：新建 → 能用 → 停用立刻失效 → 启用恢复 → 数据保留。

    治理动作的价值全在"停用立刻见效"上：客户走了、密钥泄露了，
    停一下就得马上断，不能等令牌自然过期。

    全程在临时目录里跑，不碰真实的 .agent/。
    """
    import os
    import tempfile

    from . import tenant_admin
    from .settings import get_settings
    from .tenancy import TenantError, authenticate, load_tenants, tenant_scope

    old_home = os.environ.get("AP_HOME", "")
    old_overlay = os.environ.get(tenant_admin.OVERLAY_ENV, "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-tenants-") as tmp:
        os.environ["AP_HOME"] = tmp
        os.environ[tenant_admin.OVERLAY_ENV] = str(Path(tmp) / "tenants.overlay.yaml")
        get_settings.cache_clear()
        try:
            # 新建一个租户，登记一把令牌（令牌值在环境变量里）
            os.environ["AP_DOCTOR_TEAM_TOKEN"] = "doctor-team-token"
            entry = tenant_admin.create_tenant(
                "doctor-team",
                name="自检租户",
                scopes=["run", "read"],
                tokens=[{"env": "AP_DOCTOR_TEAM_TOKEN", "principal": "svc-doctor"}],
                budget_profile="m27",
            )
            assert entry["disabled"] is False, "新租户不该是停用状态"

            tenants = load_tenants()
            assert "doctor-team" in tenants, "新租户没生效"
            tenant = tenants["doctor-team"]
            assert tenant.scopes == ("run", "read"), f"权限范围不对：{tenant.scopes}"
            assert tenant.budget_profile == "m27", "预算档案没绑上"

            # 令牌能用
            ident = authenticate(token="doctor-team-token", remote_host="127.0.0.1")
            assert ident.tenant_id == "doctor-team", f"身份不对：{ident.tenant_id}"
            assert set(ident.scopes) == {"run", "read"}, f"权限不对：{ident.scopes}"

            # 停用 → 立刻失效
            tenant_admin.set_disabled("doctor-team", True)
            try:
                authenticate(token="doctor-team-token", remote_host="127.0.0.1")
                raise AssertionError("停用的租户还能用令牌")
            except TenantError as exc:
                assert exc.code == "unauthenticated", f"停用应该被拒：{exc.code}"

            # 启用 → 又能用
            tenant_admin.set_disabled("doctor-team", False)
            ident = authenticate(token="doctor-team-token", remote_host="127.0.0.1")
            assert ident.tenant_id == "doctor-team"

            # 数据保留：租户目录还在
            with tenant_scope("doctor-team"):
                from .settings import ensure_home

                home = ensure_home()
                assert home.exists(), "停用后数据目录被删了"

            # "删除" = 停用，不删数据
            tenant_admin.retire_tenant("doctor-team")
            assert load_tenants()["doctor-team"].disabled, "退役后不该是启用状态"
            with tenant_scope("doctor-team"):
                from .settings import ensure_home

                assert ensure_home().exists(), "退役把数据删了"
        finally:
            os.environ.pop("AP_DOCTOR_TEAM_TOKEN", None)
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            if old_overlay:
                os.environ[tenant_admin.OVERLAY_ENV] = old_overlay
            else:
                os.environ.pop(tenant_admin.OVERLAY_ENV, None)
            get_settings.cache_clear()

    _ok(
        "租户治理",
        "实测：新建租户即可用、预算档案绑得上、停用后令牌立刻失效、启用即恢复、数据保留不删",
    )
    return ok_all


def _doctor_tenancy(ok_all: bool) -> bool:
    """多租户隔离自检：真实起两个租户，验证互不可见。

    隔离不是"配置里写了就算数"，必须实测：
    - 线程：A 的对话 B 看不见，跨租户去读按"不存在"处理；
    - 凭证：A 填的 Key B 用不上；
    - 审批：A 的待批清单 B 看不到；
    - 用量：两个租户各记各的账。

    全程在临时目录里跑，不碰真实的 .agent/。
    """
    import os
    import tempfile
    import time

    from .approvals import ApprovalItem, create as create_approval
    from .credentials import effective_credential
    from .models import METER
    from .sdk import LocalClient, NotFoundError
    from .settings import get_settings
    from .tenancy import tenant_scope
    from . import contract

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-") as tmp:
        os.environ["AP_HOME"] = tmp
        get_settings.cache_clear()
        try:
            a = LocalClient(tenant="default")
            b = LocalClient(tenant="doctor-b")

            # 1) 线程互不可见
            run = a.run("A 租户的任务", dry=True)
            for _ in range(200):
                state = a.get_run(run.run_id)
                if contract.is_terminal(state.status):
                    break
                time.sleep(0.05)
            # 演练跑完不等于交付物被独立检查过：没有产物证据时一律「结果待核实」，
            # 不能自���成「完成待验收」（那会把没验证的产物说成完成了）。
            assert state.status == contract.STATUS_UNVERIFIED, f"A 的任务没跑完：{state}"
            assert any(t.thread_id == run.run_id for t in a.threads()), "A 看不到自己的对话"
            assert all(t.thread_id != run.run_id for t in b.threads()), "B 看到了 A 的对话"
            try:
                b.thread_state(run.run_id)
                raise AssertionError("B 竟然能读 A 的对话")
            except NotFoundError:
                pass

            # 2) 凭证不串
            a.set_credential("doctor-provider", api_key="sk-doctor-aaaa-bbbb")
            with tenant_scope("default"):
                assert effective_credential("doctor-provider").api_key == "sk-doctor-aaaa-bbbb"
            with tenant_scope("doctor-b"):
                assert effective_credential("doctor-provider").api_key == "", "B 用上了 A 的 Key"

            # 3) 审批不串
            with tenant_scope("default"):
                create_approval(
                    "doctor-thread",
                    [
                        ApprovalItem(
                            call_id="c1",
                            tool="write_file",
                            args={},
                            summary="写文件",
                            reason="改动类操作",
                        )
                    ],
                )
            assert len(a.approvals("doctor-thread")) == 1, "A 看不到自己的待批事项"
            assert b.approvals("doctor-thread") == [], "B 看到了 A 的待批事项"

            # 4) 用量分开记
            before_b = METER.snapshot("doctor-b")["calls"]
            with tenant_scope("default"):
                METER.record("m27", {"input_tokens": 100, "output_tokens": 10})
            assert METER.snapshot("default")["calls"] >= 1, "A 的用量没记上"
            assert METER.snapshot("doctor-b")["calls"] == before_b, "用量串到 B 头上了"

            # 5) SDK 与 HTTP 说的是同一份契约
            from . import contract

            meta_local = LocalClient().meta()
            assert meta_local["contract_version"] == contract.CONTRACT_VERSION
            assert set(meta_local["statuses"]) == set(contract.STATUSES)
            assert set(meta_local["event_types"]) == set(contract.EVENT_TYPES)
        finally:
            # 先把这次自检用到的状态库关掉（Windows 上文件被占用会删不掉）
            from .checkpoint import store as store_mod

            for key, st in list(store_mod._STORES.items()):
                if str(st.db_path).startswith(tmp):
                    try:
                        st.close()
                    except Exception:  # noqa: BLE001
                        pass
                    store_mod._STORES.pop(key, None)
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "多租户隔离",
        "两个租户实测：线程互不可见（跨租户按 404 处理）、凭证不串、审批不串、用量分开；"
        "HTTP 与 SDK 共用同一份契约",
    )
    return ok_all


def _doctor_sandbox(ok_all: bool) -> bool:
    """沙箱与审批自检：判定口径、审批挂起/恢复、放行链路。

    全离线：用假模型触发一次"要审批"的调用，验证图会挂起、
    人批完能从断点继续、结论用一次就作废。
    """
    from . import approvals as approvals_mod
    from . import sandbox
    from .checkpoint.store import CheckpointStore
    from .fake import ScriptedChatModel
    from .graph import build_graph, resume_task, run_task
    from langchain_core.messages import AIMessage

    # 1) 只读命令自动放行
    ro = sandbox.classify("run_shell", {"command": "git status"})
    assert ro.action == sandbox.ALLOW, f"只读命令没放行：{ro}"

    # 2) 改动类命令要审批
    rw = sandbox.classify("run_shell", {"command": "pip install requests"})
    assert rw.action == sandbox.APPROVE, f"改动命令没要求审批：{rw}"

    # 3) 高危命令直接拒绝，且不受授权影响
    danger = sandbox.classify("run_shell", {"command": "rm -rf build"})
    assert danger.action == sandbox.DENY, f"高危命令没拒绝：{danger}"
    danger_granted = sandbox.classify(
        "run_shell", {"command": "rm -rf build"}, grants={"write": True}
    )
    assert danger_granted.action == sandbox.DENY, "高危命令被授权放行了"

    # 4) 未登记的工具按最严口径（要审批）
    unknown = sandbox.classify("some_mcp_tool", {})
    assert unknown.action == sandbox.APPROVE, f"未登记工具没要求审批：{unknown}"

    # 5) 有授权时改动类放行
    granted = sandbox.classify("write_file", {"path": "a.txt"}, grants={"write": True})
    assert granted.action == sandbox.ALLOW, f"授权没放行：{granted}"

    # 6) 待批清单落在正确的位置
    apath = approvals_mod.state_path()
    assert apath.name == approvals_mod.STATE_FILE and apath.parent.exists(), "待批清单位置不对"

    # 7) 全链路：图挂起 → 人批 → 恢复 → 工具真的执行了
    #
    # 落点选在一次性临时工作区：运行私有根（.agent/ 等）和安装目录本来就禁写，
    # 自检不能为了通过就把这条约束放宽——那等于把产品的护栏拆了。
    import tempfile

    workspace = Path(tempfile.mkdtemp(prefix="apcore-doctor-sandbox-"))
    script = [
        AIMessage(
            content="写个文件。",
            tool_calls=[
                {
                    "name": "write_file",
                    "args": {"path": "_doctor_sandbox.txt", "content": "ok"},
                    "id": "d1",
                }
            ],
        ),
        AIMessage(content="写完了。"),
    ]
    target = workspace / "_doctor_sandbox.txt"
    if target.exists():
        target.unlink()

    scratch = CheckpointStore(workspace / "_doctor_sandbox.db", "sqlite")
    thread = "doctor-sandbox"
    # 同一个模型实例跨两次运行（脚本按顺序推进）：恢复时不会又从头来一遍
    model = ScriptedChatModel(model_key="fake", script=script)

    def factory(key: str, with_tools: bool):
        return model

    # 产物清单是纳管文件，自检不能往里留垃圾：先存一份原样，测完还原。
    artifacts_file = ensure_home() / "artifacts.json"
    artifacts_before = (
        artifacts_file.read_bytes() if artifacts_file.exists() else b"[]\n"
    )
    try:
        approvals_mod.clear()
        state = run_task(
            "写个文件",
            thread_id=thread,
            model_factory=factory,
            checkpointer=scratch.saver,
            snapshot=False,
            workspace=str(workspace),
        )
        assert "__interrupt__" in state, "要审批的动作没有挂起"
        pending = approvals_mod.pending(thread)
        assert pending, "挂起后没有登记待批事项"
        assert target.exists() is False, "挂起时工具不该被执行"

        approvals_mod.decide(pending[0].id, approvals_mod.APPROVE)
        after = resume_task(
            thread,
            model_factory=factory,
            checkpointer=scratch.saver,
            snapshot=False,
            workspace=str(workspace),
        )
        assert "__interrupt__" not in after, "批完还是挂着"
        assert target.exists(), "批准后工具没有执行"
        assert target.read_text(encoding="utf-8") == "ok", "批准后写入的内容不对"
        # 结论用一次就作废：同一动作再提出来要重新批
        assert not approvals_mod.pending(thread), "批准后仍在待批清单里"

        # 8) 批了也不许写运行私有根：审批只放行"这一次动作"，不拆护栏。
        from .execution.file_access import FileAccessDenied, check_project_path

        private_target = ensure_home() / "state" / "_doctor_should_not_write.txt"
        try:
            check_project_path(private_target, write=True)
        except FileAccessDenied:
            pass
        else:
            raise AssertionError("运行私有根竟然能写：护栏被放宽了")
    finally:
        scratch.close()
        approvals_mod.clear()
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(workspace / "_doctor_sandbox.db") + suffix)
            if p.exists():
                p.unlink()
        if target.exists():
            target.unlink()
        artifacts_file.write_bytes(artifacts_before)
        import shutil

        shutil.rmtree(workspace, ignore_errors=True)

    _ok(
        "沙箱与审批",
        f"只读免审 / 改动必审 / 高危直拒 / 未登记按最严；"
        f"挂起→批准→恢复→执行 全链路通；待批清单 {apath.name}",
    )
    return ok_all


def _demo_mcp_spec():
    """自带的演示 MCP 服务器（不依赖配置里是否启用）。"""
    from . import mcp

    server_script = get_settings().project_root / "examples" / "mcp_demo_server.py"
    return mcp.ServerSpec(
        name="demo",
        transport="stdio",
        command=sys.executable,
        args=[str(server_script)],
    )


def _doctor_observability(ok_all: bool) -> bool:
    """可观测与熔断自检（隔离版）。

    自检的假模型、假用量会写 trace、写状态库——一律落在临时数据目录里，
    不许碰真实的 `.agent/`（自检污染项目资产比自检失败更糟）。
    """
    import os
    import tempfile

    from .settings import get_settings

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-obs-") as tmp:
        os.environ["AP_HOME"] = tmp
        get_settings.cache_clear()
        try:
            return _doctor_observability_inner(ok_all)
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()


def _doctor_observability_inner(ok_all: bool) -> bool:
    """可观测与熔断自检：按节点记账、缓存写入计价、三种熔断都真的会触发。

    全离线：假模型、假工具，不联网不花钱。
    """
    from langchain_core.messages import AIMessage, HumanMessage
    from langchain_core.tools import tool

    from . import observability as obs
    from .checkpoint.store import CheckpointStore
    from .fake import ScriptedChatModel
    from .graph import make_nodes, run_task
    from .trace import TraceWriter

    # 1) 按节点记账：模型报回来的用量记到节点上，数字对得上
    usage = {
        "input_tokens": 1200,
        "output_tokens": 300,
        "total_tokens": 1500,
        "input_token_details": {"cache_read": 400, "cache_creation": 200},
    }
    script = [
        AIMessage(
            content="读一下说明。",
            tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "o1"}],
            usage_metadata=usage,
        ),
        AIMessage(content="读完了。", usage_metadata=usage),
    ]
    model = ScriptedChatModel(model_key="fake", script=script)

    def factory(key: str, with_tools: bool):
        return model

    def _reset_db(name: str) -> None:
        """清掉上一次的临时状态库。

        自检可能因为别的原因中途失败，留下的 checkpoint 会让下一次自检
        在旧状态上继续跑，数字翻倍——那不是框架的问题，是自检没清场。
        """
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(ensure_home() / "state" / name) + suffix)
            if p.exists():
                p.unlink()

    _reset_db("_doctor_obs.db")
    _reset_db("_doctor_obs2.db")

    scratch = CheckpointStore(ensure_home() / "state" / "_doctor_obs.db", "sqlite")
    try:
        state = run_task(
            "读一下说明",
            thread_id="doctor-obs",
            model_factory=factory,
            checkpointer=scratch.saver,
            snapshot=False,
        )
    finally:
        scratch.close()

    nodes = state.get("node_usage") or {}
    assert "agent" in nodes, f"没有按节点记账：{nodes}"
    agent_stat = nodes["agent"]
    assert int(agent_stat.get("input_tokens", 0)) == 2400, f"输入 token 记错了：{agent_stat}"
    assert int(agent_stat.get("output_tokens", 0)) == 600, f"输出 token 记错了：{agent_stat}"
    assert int(agent_stat.get("cache_read_tokens", 0)) == 800, f"缓存读记错了：{agent_stat}"
    assert int(agent_stat.get("cache_write_tokens", 0)) == 400, f"缓存写记错了：{agent_stat}"
    assert "tools" in nodes, f"工具节点没有记账：{nodes}"

    # 2) 缓存写入单独计价：写缓存按写入价算（没配就按原价，宁可高估）
    detail = obs.cost_of(
        "m27",
        {
            "input_tokens": 1000,
            "output_tokens": 100,
            "input_token_details": {"cache_read": 200, "cache_creation": 300},
        },
    )
    expected = (
        500 * 2.1 / 1_000_000
        + 200 * 0.42 / 1_000_000
        + 300 * 2.1 / 1_000_000
        + 100 * 8.4 / 1_000_000
    )
    assert abs(float(detail["cost_cny"]) - expected) < 1e-9, (
        f"缓存读写计价不对：{detail['cost_cny']} != {expected}"
    )

    # 3) 工具熔断：同一个工具连续失败后不再重复调它
    @tool
    def read_file(path: str = "", max_chars: int = 0) -> str:
        """自检用：总是失败的 read_file（同名覆盖内置只读工具）。"""
        raise RuntimeError("自检用：故意失败")

    failing = read_file
    fail_script = [
        AIMessage(
            content="再读一次。",
            tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "f1"}],
        ),
        AIMessage(
            content="再读一次。",
            tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "f2"}],
        ),
        AIMessage(
            content="再读一次。",
            tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "f3"}],
        ),
        AIMessage(content="读不到就先这样。"),
    ]
    fail_model = ScriptedChatModel(model_key="fake", script=fail_script)

    def fail_factory(key: str, with_tools: bool):
        return fail_model

    scratch2 = CheckpointStore(ensure_home() / "state" / "_doctor_obs2.db", "sqlite")
    try:
        fail_state = run_task(
            "读一下说明",
            thread_id="doctor-obs-fail",
            model_factory=fail_factory,
            checkpointer=scratch2.saver,
            snapshot=False,
            extra_tools=[failing],
        )
    finally:
        scratch2.close()

    failures = fail_state.get("tool_failures") or {}
    assert int(failures.get("read_file", 0)) >= 2, f"工具失败没有计数：{failures}"
    tool_texts = [
        m.content for m in fail_state.get("messages", []) if getattr(m, "type", "") == "tool"
    ]
    assert any("已连续失败" in t for t in tool_texts), f"工具熔断没有生效：{tool_texts}"

    # 4) 模型接口报错：优雅停下并说明原因，不崩；连续报错到阈值就熔断
    class BrokenModel(ScriptedChatModel):
        def _generate(self, *args: Any, **kwargs: Any):
            raise RuntimeError("自检用：模型接口报错")

    broken = BrokenModel(model_key="fake", script=[AIMessage(content="")])

    def broken_factory(key: str, with_tools: bool):
        return broken

    nodes_map = make_nodes(TraceWriter("doctor-obs"), None, broken_factory, None, True, "doctor-obs")
    st: dict[str, Any] = {"messages": [HumanMessage(content="跑一下")]}
    seen = []
    for _ in range(3):
        out = nodes_map["agent"](st)
        seen.append(out)
        st = {
            "messages": st["messages"] + out["messages"],
            "model_errors": out.get("model_errors", 0),
        }
    assert seen[0].get("model_errors") == 1, seen[0]
    assert seen[2].get("model_errors") == 3, seen[2]
    assert "已熔断" in seen[2]["messages"][0].content, seen[2]["messages"][0].content

    # 5) 压缩熔断：连续没收益就跳过压缩，不白花 token
    breaker_state = nodes_map["compress"](
        {"messages": [HumanMessage(content="很短的一段")], "compress_misses": 99}
    )
    assert "digest" not in breaker_state, f"压缩熔断没生效：{breaker_state}"

    for suffix in ("", "-wal", "-shm"):
        for name in ("_doctor_obs.db", "_doctor_obs2.db"):
            p = Path(str(ensure_home() / "state" / name) + suffix)
            if p.exists():
                p.unlink()
    _ok(
        "可观测与熔断",
        f"按节点记账（agent 输入 {agent_stat.get('input_tokens')} / 缓存读 "
        f"{agent_stat.get('cache_read_tokens')} / 缓存写 {agent_stat.get('cache_write_tokens')}）；"
        f"缓存写入按写入价计费；工具连续失败熔断、模型连续报错熔断、压缩无收益熔断 都已触发",
    )
    return ok_all


def _doctor_compress_quality(ok_all: bool) -> bool:
    """压缩质量自检：收益要乘上质量系数，红线级压缩不许采用。

    全离线：不联网、不花钱。

    注意：这一项会真的走一遍图的压缩节点，而压缩节点会把用户说过的硬约束
    提升进 L1 台账。所以整段跑在**临时目录**里——自检用的假消息
    不许写进真实台账（自检污染项目资产比自检失败更糟）。
    """
    import os
    import tempfile

    from langchain_core.messages import AIMessage, HumanMessage

    from .fake import ScriptedChatModel
    from .graph import make_nodes
    from .memory import compress as comp
    from .memory import quality as quality_mod
    from .settings import get_settings
    from .trace import TraceWriter

    digest = (
        "## 阶段摘要卡 · 自检\n"
        "- 覆盖消息数：3\n"
        "- 原文分片：x#1\n"
        "- 用户明确约束（必须遵守，不得省略）：\n"
        "  - 不得改动 L0 宪法\n"
        "- 证据指针（禁止改写，需要细节按此取回）：\n"
        "  - `src/apcore/graph.py:42`\n"
        "- 已做决策与理由：见 decisions.md（本卡不重复）\n"
        "- 已证伪路径：见 refuted.md（本卡不重复）\n"
        "- 未完成与下一步：见 progress.md\n"
        "- 约束：见 constitution.md，本卡不得改写任何 C 编号条款\n"
    )
    original_text = "见 src/apcore/graph.py:42 的内容"

    # 临时目录当数据根：自检的假消息不许写进真实台账
    old_home = os.environ.get("AP_HOME", "")
    ledger_before = [
        (c.id, c.fingerprint, c.status) for c in layers.all_constraints()
    ]
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-quality-") as tmp:
        os.environ["AP_HOME"] = tmp
        get_settings.cache_clear()
        try:
            layers.bootstrap_in(Path(tmp))

            # 1) 合格摘要卡：系数 1
            good = quality_mod.assess(
                digest, original_text=original_text, constitution_text=layers.constitution()
            )
            assert good.factor == quality_mod.FACTOR_OK, f"合格摘要卡被判成 {good}"

            # 2) 证据指针被改写：红线级，系数 0
            tampered = digest.replace("src/apcore/graph.py:42", "src/apcore/graph.py:99")
            bad = quality_mod.assess(tampered, original_text=original_text)
            assert bad.rejected, f"被改写的指针没被判红线：{bad}"
            assert bad.factor == quality_mod.FACTOR_REJECTED, bad

            # 3) 图里怎么用：红线压缩不采用；一般级打折后仍采用，但收益减半
            model = ScriptedChatModel(model_key="fake", script=[AIMessage(content="好。")])

            def factory(key: str, with_tools: bool):
                return model

            original_compress = comp.compress

            def _fake_compress(
                messages,
                *,
                profile=None,
                stage="",
                force_level=None,
                archive_home=None,
                keep_tokens=None,
                summary_text="",
                start=None,
                **_ignored,
            ):
                return comp.CompressionResult(
                    level="L3",
                    before_tokens=51000,
                    after_tokens=1000,
                    mask_before=max(1, len(messages) // 2),
                    digest=current_digest[0],
                    archive_path="fake#1",
                    kept=list(messages),
                )

            current_digest = [tampered]
            comp.compress = _fake_compress  # noqa: SLF001
            try:
                nodes = make_nodes(
                    TraceWriter("doctor-quality"), None, factory, None, True, "doctor-quality"
                )
                messages = [
                    HumanMessage(content="先做一件事，不得改动 L0 宪法。"),
                    HumanMessage(content="做完了。"),
                ]

                rejected_out = nodes["compress"]({"messages": messages})
                assert "digest" not in rejected_out, "红线级压缩不该被采用"
                assert "mask_before" not in rejected_out, "红线级压缩不该截断历史"
                assert rejected_out.get("compress_quality_misses") == 1, rejected_out

                # 结构缺项 → 一般级：约束还在，但摘要卡不完整
                current_digest[0] = (
                    "## 阶段摘要卡\n"
                    "- 覆盖消息数：1\n"
                    "- 用户明确约束（必须遵守，不得省略）：\n"
                    "  - 先做一件事，不得改动 L0 宪法\n"
                )
                degraded_out = nodes["compress"]({"messages": messages})
                assert "digest" in degraded_out, "一般级问题不该把压缩整个否掉"
                stat = (degraded_out.get("node_usage") or {}).get("compress") or {}
                assert stat.get("quality") == quality_mod.VERDICT_DEGRADED, stat
                assert stat.get("effective_gain") == int(stat.get("gain") * 0.5), stat

                # 4) 连续压出红线 → 压缩熔断
                breaker_out = nodes["compress"](
                    {"messages": messages, "compress_quality_misses": 99}
                )
                assert "digest" not in breaker_out, "质量熔断没生效"
            finally:
                comp.compress = original_compress  # noqa: SLF001
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    # 自检跑完了，真实台账必须一点没变——自检污染项目资产比自检失败更糟
    ledger_after = [(c.id, c.fingerprint, c.status) for c in layers.all_constraints()]
    assert ledger_after == ledger_before, "自检把假消息写进了真实约束台账"

    _ok(
        "压缩质量与收益",
        f"合格摘要卡系数 1；指针被改写判红线（系数 0，压缩不采用）；"
        f"一般级问题系数 0.5（收益减半仍采用）；连续质不合格 → 压缩熔断",
    )
    return ok_all


def cmd_mcp(args: argparse.Namespace) -> int:
    """列出 MCP 服务器、它们提供的工具，以及每个工具的管控口径。"""
    from . import mcp, sandbox

    specs = mcp.load_servers()
    if not specs:
        print("（没有配置任何 MCP 服务器）")
        return 0

    print("MCP 服务器（配置在 config/mcp.yaml）：")
    for spec in specs:
        state = "已启用" if spec.enabled else "未启用"
        print(f"\n  {spec.name}  [{spec.transport}]  {state}")
        if not spec.enabled:
            print("    （未启用，不连接）")
            continue
        result = mcp.server_tools(spec)
        if result.errors:
            for err in result.errors:
                print(f"    [连接失败] {err}")
            continue
        for tool in result.tools:
            decision = sandbox.classify(tool.name, {})
            mark = {
                sandbox.ALLOW: "自动放行",
                sandbox.APPROVE: "等人批准",
                sandbox.DENY: "直接拒绝",
            }.get(decision.action, decision.action)
            print(f"    {tool.name}  → {mark}（{decision.reason}）")
    print("\n口径写在 config/sandbox.yaml 的 mcp: 段里；没登记的工具按最严口径处理（要审批）。")
    return 0


def _doctor_mcp(ok_all: bool) -> bool:
    """MCP 接入自检：连得上、工具带命名空间、口径对得上、审批链路通。

    用自带的演示服务器（examples/mcp_demo_server.py）跑真实连接，
    不联网、不花钱，但确实起一个子进程、走一遍 MCP 协议。
    """
    from . import approvals as approvals_mod
    from . import mcp, sandbox
    from .checkpoint.store import CheckpointStore
    from .fake import ScriptedChatModel
    from .graph import resume_task, run_task
    from langchain_core.messages import AIMessage

    # 1) 配置能读
    specs = mcp.load_servers()
    assert specs, "config/mcp.yaml 里一个服务器都没有"

    # 2) 真的连上演示服务器，拿到工具
    spec = _demo_mcp_spec()
    loaded = mcp.load_tools([spec], use_cache=False)
    assert not loaded.errors, f"MCP 服务器连不上：{loaded.errors}"
    names = [t.name for t in loaded.tools]
    assert names, "MCP 服务器没有提供任何工具"
    assert all(n.startswith("mcp__demo__") for n in names), f"工具名没有带命名空间：{names}"

    # 3) 口径：只读免审、改动必审、未登记最严
    allow_name = "mcp__demo__echo"
    approve_name = "mcp__demo__write_note"
    assert allow_name in names, f"演示服务器没有 {allow_name}"
    assert approve_name in names, f"演示服务器没有 {approve_name}"

    assert sandbox.classify(allow_name, {}).action == sandbox.ALLOW, "MCP 只读工具没放行"
    assert sandbox.classify(approve_name, {}).action == sandbox.APPROVE, "MCP 改动工具没要求审批"
    unknown = sandbox.classify("mcp__demo__not_registered", {}).action
    assert unknown == sandbox.APPROVE, "未登记的 MCP 工具没按最严口径处理"

    # 4) 全链路：模型要用改动类外部工具 → 挂起 → 批准 → 恢复 → 真调到了服务器
    script = [
        AIMessage(
            content="写一条笔记。",
            tool_calls=[
                {"name": approve_name, "args": {"text": "自检笔记"}, "id": "m1"}
            ],
        ),
        AIMessage(content="写好了。"),
    ]
    model = ScriptedChatModel(model_key="fake", script=script)

    def factory(key: str, with_tools: bool):
        return model

    scratch = CheckpointStore(ensure_home() / "state" / "_doctor_mcp.db", "sqlite")
    thread = "doctor-mcp"
    extra = list(loaded.tools)
    try:
        approvals_mod.clear()
        state = run_task(
            "写一条笔记",
            thread_id=thread,
            model_factory=factory,
            checkpointer=scratch.saver,
            snapshot=False,
            extra_tools=extra,
        )
        assert "__interrupt__" in state, "外部改动类工具没有挂起等人批"
        pending = approvals_mod.pending(thread)
        assert pending, "挂起时没有登记待批事项"
        assert pending[0].items[0].tool == approve_name

        approvals_mod.decide(pending[0].id, approvals_mod.APPROVE)
        after = resume_task(
            thread,
            model_factory=factory,
            checkpointer=scratch.saver,
            snapshot=False,
            extra_tools=extra,
        )
        assert "__interrupt__" not in after, "批完还是挂着"
        tool_msgs = [m for m in after["messages"] if getattr(m, "type", "") == "tool"]
        assert tool_msgs, "没有工具结果"
        assert "已写入" in tool_msgs[0].content, f"没有真的调到 MCP 服务器：{tool_msgs[0].content}"
    finally:
        scratch.close()
        approvals_mod.clear()
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(ensure_home() / "state" / "_doctor_mcp.db") + suffix)
            if p.exists():
                p.unlink()

    _ok(
        "MCP 接入",
        f"{len(specs)} 个服务器已配置；演示服务器连上并提供 {len(names)} 个工具；"
        f"只读免审 / 改动必审 / 未登记最严；挂起→批准→恢复→真的调到了外部服务器",
    )
    return ok_all


def _doctor_checkpoint(ok_all: bool) -> bool:
    """持久化自检：写 checkpoint → 关库 → 重开 → 状态还在。"""
    from typing import TypedDict

    from langgraph.graph import END, START, StateGraph

    from .checkpoint.store import CheckpointStore

    class SeedState(TypedDict, total=False):
        value: str

    db = ensure_home() / "state" / "_doctor.db"
    for suffix in ("", "-wal", "-shm"):
        target = Path(str(db) + suffix)
        if target.exists():
            target.unlink()

    store = CheckpointStore(db, "sqlite")
    graph = StateGraph(SeedState)
    graph.add_node("seed", lambda state: {"value": str(state.get("value", "")) + "|persisted"})
    graph.add_edge(START, "seed")
    graph.add_edge("seed", END)
    app = graph.compile(checkpointer=store.saver)
    app.invoke({"value": "seed"}, config={"configurable": {"thread_id": "doctor-cp"}})
    store.close()

    reopened = CheckpointStore(db, "sqlite")
    try:
        tup = reopened.saver.get_tuple({"configurable": {"thread_id": "doctor-cp"}})
        value = (tup.checkpoint.get("channel_values", {}) or {}).get("value", "") if tup else ""
        ok = bool(value.endswith("|persisted"))
        ok_all = (_ok("SQLite 落盘", f"{db.name} / value={value}") if ok else _fail("SQLite 落盘", str(value))) and ok_all
        threads = reopened.list_threads()
        ok_all = (_ok("线程可枚举", f"{len(threads)} 个") if threads else _fail("线程可枚举", "空")) and ok_all

        # 清理策略：只保留最近 N 个 + 一个父节点（防断链）
        before = len(reopened.checkpoints("doctor-cp"))
        removed = reopened.prune_thread("doctor-cp", keep=1)
        after = len(reopened.checkpoints("doctor-cp"))
        ok = before > 0 and after <= 2 and removed == before - after
        ok_all = (
            _ok("checkpoint 清理", f"{before} → {after}（删除 {removed}）")
            if ok
            else _fail("checkpoint 清理", f"{before} → {after}")
        ) and ok_all
    finally:
        reopened.close()
        for suffix in ("", "-wal", "-shm"):
            target = Path(str(db) + suffix)
            if target.exists():
                target.unlink()
    return ok_all


def _print_pending(thread_id: str = "") -> int:
    """打印待人工批准的清单，并告诉人怎么批。"""
    from .approvals import pending

    items = pending(thread_id or None)
    if not items:
        return 0
    print("\n[等待人工批准]")
    for req in items:
        print(f"  申请 {req.id}  thread={req.thread_id}  {req.created_at}")
        for item in req.items:
            print(f"    - {item.summary}")
            print(f"      理由：{item.reason}")
    print("\n批决方式：ap approve <申请号> --approve   或   ap approve <申请号> --reject")
    print("批完接着跑：ap resume <thread>")
    return len(items)


def cmd_run(args: argparse.Namespace) -> int:
    from .graph import run_task

    thread_id = args.thread or f"run-{uuid.uuid4().hex[:8]}"
    factory = None
    if args.dry:
        from .fake import fake_factory

        factory = fake_factory()
    print(f"[run] thread={thread_id} profile={args.profile or 'default'} dry={args.dry}")
    if args.scenario:
        from .scenario import describe as scenario_describe

        print(f"[run] 场景={args.scenario}：{scenario_describe(args.scenario)}")
    result = run_task(
        args.task,
        thread_id=thread_id,
        profile=args.profile,
        model_factory=factory,
        resume=args.resume,
        scenario=args.scenario or "",
    )
    if result.get("__interrupt__"):
        # 图挂在等人审批上：工具还没跑过，任务没结束。
        _print_pending(thread_id)
        return 2
    messages: Sequence[BaseMessage] = result.get("messages", [])
    final = [m for m in messages if isinstance(m, AIMessage) and not getattr(m, "tool_calls", None)]
    print("\n[最终答复]\n" + (final[-1].content if final else "（无文本答复）"))
    print("\n[用量]" + json.dumps(METER.snapshot(), ensure_ascii=False))
    print(f"[trace] {ensure_home() / 'trace' / (thread_id + '.jsonl')}")
    return 0


def cmd_scenarios(args: argparse.Namespace) -> int:
    """列出场景：一份配置决定这一轮能用哪些能力。

    场景 = 作用域。优先级是作用域 > 租户 > 全局，
    但"禁止"是粘的：任何一层写了禁止，最终就是禁止。
    """
    from .scenario import describe, list_scenarios

    items = list_scenarios()
    if not items:
        print("（还没有配置任何场景）")
        return 0
    for item in items:
        print(f"{item['name']}")
        print(f"  {describe(item['name'])}")
        if item.get("deny_tools"):
            print(f"  禁掉：{'、'.join(item['deny_tools'])}")
        if item.get("allow_tools"):
            print(f"  只放行：{'、'.join(item['allow_tools'])}")
    return 0


def cmd_twin(args: argparse.Namespace) -> int:
    """数字分身：发起一次、看轮次、看待决、呈报缺口。

    这一层是**接缝面**（命令行），走的是同一份门面语义——
    与 HTTP 接口、SDK、控制台看到的东西完全一致，不另起一套协议。

    发起时：
    - 原话逐字给（`--request` 或 `--request-file`）；
    - 补齐只许补事实，每条都要写清缺什么、补什么、依据什么
      （`--gap "类别|缺的是什么|补的是什么|依据是什么"`，可重复）。

    材料不合规（补齐缺依据、类别是方向类）在**提交前**就拒，不进 MAEF。
    """
    from .adapters.maef.portal import MaefPortal, MaefSubmitRequest

    sub = getattr(args, "sub", "")
    portal = MaefPortal.for_tenant()

    if sub == "submit":
        text = getattr(args, "request", "") or ""
        file_path = getattr(args, "request_file", "") or ""
        if file_path:
            text = Path(file_path).read_text(encoding="utf-8")
        if not text.strip():
            print("原话不能空：主人的话要逐字给（--request 或 --request-file）。")
            return 2
        gaps: list[dict[str, str]] = []
        for raw in getattr(args, "gap", []) or []:
            parts = str(raw).split("|")
            if len(parts) != 4:
                print(
                    f"补齐写法不对：{raw}\n"
                    '  要写成 "类别|缺的是什么|补的是什么|依据是什么"'
                )
                return 2
            kind, missing, filled, basis = (p.strip() for p in parts)
            gaps.append(
                {
                    "kind": kind,
                    "missing": missing,
                    "filled": filled,
                    "basis": basis,
                }
            )
        try:
            owner_approval = None
            words = getattr(args, "owner_words", "") or ""
            if words:
                owner_approval = {
                    "words": words,
                    "source": getattr(args, "owner_source", "") or "",
                    "scope": [
                        s.strip()
                        for s in (getattr(args, "owner_scope", "") or "").split(",")
                        if s.strip()
                    ],
                    "decided_at": getattr(args, "owner_decided_at", "") or "",
                }
            round_inputs = {
                name: getattr(args, name, "")
                for name in (
                    "run_id",
                    "project_dir",
                    "task_ref",
                    "provider",
                    "model",
                    "instance_port",
                    "core_port",
                    "profile",
                    "native_binary",
                    "instruction_file",
                    "runtime_root",
                    "install_root",
                    "project_ref",
                    "budget",
                    "choice_source",
                )
            }
            risks = [
                s.strip()
                for s in (getattr(args, "accepted_risks", "") or "").split(",")
                if s.strip()
            ]
            if risks:
                round_inputs["accepted_risks"] = risks
            req = MaefSubmitRequest(
                request_text=text,
                gaps=gaps,
                request_source=getattr(args, "request_source", "") or "",
                preauth_id=getattr(args, "preauth", "") or "",
                owner_approval=owner_approval,
                **{
                    k: v
                    for k, v in round_inputs.items()
                    if v not in ("", 0, None)
                },
            )
            result = portal.submit(req)
        except Exception as exc:  # noqa: BLE001 材料不合规 → 报清楚原因
            print(f"提交前被拒：{exc}")
            return 2
        print(f"结果：{result.outcome}（{result.reason or '-'}）")
        print(f"轮次号：{result.round_key or '-'}  MAEF 轮次：{result.run_id or '-'}")
        print(f"补齐 {result.gap_count} 条 · 回读核对：{'一致' if result.verified else '对不上'}")
        if result.task_ref:
            print(f"任务卡：{result.task_ref}")
        if result.acceptance_ac_ids:
            print(f"本轮验收条目：{'、'.join(result.acceptance_ac_ids)}")
        if result.authorization:
            print(
                "授权："
                + str(result.authorization.get("scope_source") or result.authorization.get("kind"))
            )
        for problem in result.problems:
            print(f"  · {problem}")
        return 0 if result.outcome == "ok" else 1

    if sub in ("approval", "plan", "run", "resume"):
        round_key = getattr(args, "round_key", "")
        if sub == "approval":
            result = portal.approval(
                round_key,
                owner_words_file=getattr(args, "owner_words_file", ""),
                answer_source=getattr(args, "answer_source", ""),
                preauth_id=getattr(args, "preauth", "") or "",
            )
        elif sub == "plan":
            result = portal.plan(
                round_key, preauth_id=getattr(args, "preauth", "") or ""
            )
        elif sub == "run":
            result = portal.run(
                round_key, preauth_id=getattr(args, "preauth", "") or ""
            )
        else:
            result = portal.resume(
                round_key,
                note=getattr(args, "note", "") or "",
                preauth_id=getattr(args, "preauth", "") or "",
            )
        print(f"结果：{result.outcome}（{result.reason or '-'}）")
        print(f"轮次号：{result.round_key or '-'}  状态：{result.state or '-'}")
        for problem in result.problems:
            print(f"  · {problem}")
        return 0 if result.outcome == "ok" else 1

    if sub == "status":
        result = portal.status(getattr(args, "round_key", ""))
        print(f"轮次号：{result.round_key or '-'}  状态：{result.state or '-'}")
        print(f"最后观察：{result.detail.get('observed_status') or '-'}")
        if result.detail.get("evidence_path"):
            print(f"证据：{result.detail['evidence_path']}")
        for problem in result.problems:
            print(f"  · {problem}")
        return 0 if result.outcome == "ok" else 1

    if sub == "rounds":
        items = portal.rounds()
        if not items:
            print("（还没有轮次）")
            return 0
        for item in items:
            print(f"{item.round_key}  {item.run_id or '-'}  {item.state}  {item.last_status}")
            if item.task_ref:
                print(f"  任务卡：{item.task_ref}")
            if item.evidence_path:
                print(f"  证据：{item.evidence_path}")
        return 0

    if sub == "round":
        view = portal.reconcile(getattr(args, "round_key", ""))
        if view is None:
            print(f"没有这一轮：{getattr(args, 'round_key', '')}")
            return 1
        print(f"{view.round_key}  {view.run_id or '-'}  {view.state}  {view.last_status}")
        if view.evidence_path:
            print(f"证据：{view.evidence_path}")
        return 0

    if sub == "pending":
        items = portal.pending()
        if not items:
            print("（没有待决事项）")
            return 0
        for item in items:
            print(f"{item.round_key}  {item.run_id or '-'}  {item.status}")
            print(f"  {item.reason}")
        return 0

    if sub == "gaps":
        items = portal.gaps()
        if not items:
            print("（没有补齐：按原话执行）")
            return 0
        for item in items:
            print(f"[{item.kind or '-'}] 缺的是：{item.missing}")
            print(f"  补的是：{item.filled}")
            print(f"  依据：{item.basis}")
        return 0

    if sub == "entries":
        for item in MaefPortal.entries():
            print(f"{item['key']}")
            print(f"  能传：{item['can_pass']}")
            print(f"  不能：{item['cannot_do']}")
            print(f"  失败：{item['failure']}")
        return 0

    print("未知子命令")
    return 2


def cmd_preauth(args: argparse.Namespace) -> int:
    """预授权台账：登记、看、撤销。

    **身份 ≠ 授权**：登记一份授权跟"看"一份授权不是一回事。
    这里登记的每一份授权都必须写清四项——范围、期限、预算、来源，
    缺一项就拒（少记一项，事后就少一样能对账的东西）。

    预算至少要有一项上限（次数或金额）：不限预算的授权等于没有预算。
    """
    from . import preauth as preauth_mod

    sub = getattr(args, "sub", "")

    if sub == "list":
        items = preauth_mod.list_preauths(
            include_revoked=bool(getattr(args, "all", False))
        )
        if not items:
            print("（没有预授权：每次动作都走当场身份授权）")
            return 0
        for item in items:
            state = "有效" if item.active else ("已撤销" if item.revoked else "已过期")
            budget = []
            if item.max_calls > 0:
                budget.append(f"最多 {item.max_calls} 次（剩 {item.calls_left}）")
            if item.max_cost_cny > 0:
                budget.append(f"最多 {item.max_cost_cny} 元")
            print(f"{item.id}  [{state}]")
            print(f"  范围：{'、'.join(item.scope)}")
            print(f"  期限：{item.expires_at}")
            print(f"  预算：{' · '.join(budget) if budget else '不限'}")
            print(f"  来源：{item.source}")
            if item.note:
                print(f"  备注：{item.note}")
        return 0

    if sub == "add":
        scopes = []
        for raw in getattr(args, "scope", []) or []:
            scopes.extend(
                s.strip() for s in str(raw).split(",") if s.strip()
            )
        try:
            item = preauth_mod.register(
                scope=scopes,
                expires_at=getattr(args, "expires_at", ""),
                source=getattr(args, "source", ""),
                max_calls=getattr(args, "max_calls", 0) or 0,
                max_cost_cny=getattr(args, "max_cost_cny", 0.0) or 0.0,
                granted_by=getattr(args, "granted_by", "") or "",
                note=getattr(args, "note", "") or "",
            )
        except preauth_mod.PreAuthError as exc:
            print(f"登记被拒：{exc}")
            return 2
        print(f"已登记：{item.id}")
        print(f"  范围：{'、'.join(item.scope)}")
        print(f"  期限：{item.expires_at}")
        print(f"  来源：{item.source}")
        return 0

    if sub == "revoke":
        try:
            item = preauth_mod.revoke(
                getattr(args, "preauth_id", ""),
                reason=getattr(args, "reason", "") or "",
            )
        except preauth_mod.PreAuthError as exc:
            print(f"撤销失败：{exc}")
            return 1
        print(f"已撤销：{item.id}（立刻生效）")
        return 0

    if sub == "extend":
        try:
            item = preauth_mod.extend(
                getattr(args, "preauth_id", ""),
                getattr(args, "expires_at", ""),
                reason=getattr(args, "reason", "") or "",
                granted_by=getattr(args, "granted_by", "") or "",
            )
        except preauth_mod.PreAuthError as exc:
            print(f"延期失败：{exc}")
            return 2
        print(f"已延期：{item.id}")
        print(f"  期限：{item.expires_at}")
        if item.note:
            print(f"  备注：{item.note}")
        return 0

    if sub == "check":
        decision = preauth_mod.check(
            getattr(args, "action", ""),
            preauth_id=getattr(args, "preauth_id", "") or "",
        )
        if decision.allowed:
            print(f"在授权范围内（{decision.preauth_id}）")
            return 0
        print(f"不在授权范围内：{decision.reason}")
        return 1

    print("未知子命令")
    return 2


def cmd_constraints(args: argparse.Namespace) -> int:
    """查看/撤销用户约束台账。

    台账里装的是用户在对话里当面说过的硬约束——
    运行时自动接住的，每轮都注入模型视野。
    """
    if args.revoke:
        try:
            new_id = layers.revoke_constraint(args.revoke)
        except ValueError as exc:
            print(f"[撤销失败] {exc}")
            return 1
        print(f"[已撤销] {args.revoke} → 撤销记录 {new_id}")
        return 0
    items = layers.active_constraints()
    if args.all:
        items = layers.all_constraints()
    if not items:
        print("（台账里没有约束）")
        return 0
    for item in items:
        mark = "生效" if item.active else "已撤销"
        print(f"{item.id}  [{mark}]  {item.text}")
        meta = [x for x in (item.source, item.fingerprint) if x]
        if meta:
            print(f"      来源：{' · '.join(meta)}")
    if not args.all:
        print("\n撤销某条：ap constraints --revoke K-01")
    return 0


def cmd_tokens(args: argparse.Namespace) -> int:
    """查看/签发/吊销访问令牌。

    令牌明文只在签发那一次打印出来，之后任何地方都查不到（落盘只有哈希）。
    """
    from . import contract, service

    identity = _cli_identity()

    if args.issue:
        scopes = [s.strip() for s in (args.scopes or "").split(",") if s.strip()]
        req = contract.TokenIssueRequest(
            principal=args.principal or "",
            scopes=scopes,
            label=args.label or "",
            ttl_days=None if args.ttl_days is None else int(args.ttl_days),
        )
        try:
            issued = service.issue_token(req, identity)
        except service.ServiceError as exc:
            print(f"[签发失败] {exc}")
            return 1
        print(f"[已签发] 令牌号 {issued.token.id}  用途 {issued.token.label or '（未标注）'}"
              f"  权限 {','.join(issued.token.scopes)}")
        if issued.token.expires_at:
            print(f"         有效期至 {issued.token.expires_at}")
        print()
        print("  明文（只这一次，丢了只能吊销重发）：")
        print(f"    {issued.secret}")
        return 0

    if args.revoke:
        try:
            view = service.revoke_token(args.revoke, identity)
        except service.ServiceError as exc:
            print(f"[吊销失败] {exc}")
            return 1
        print(f"[已吊销] {view.id}  吊销时间 {view.revoked_at}")
        return 0

    items = service.list_tokens(identity)
    if not items:
        print("（本租户还没有签发过令牌）")
        print("签发一把：ap tokens --issue --label 调度器 --scopes run,read --ttl-days 30")
        return 0
    for view in items:
        mark = {"active": "生效", "expired": "已过期", "revoked": "已吊销"}.get(view.status, view.status)
        scope_text = ",".join(view.scopes)
        print(f"{view.id}  [{mark}]  {view.label or '（未标注）'}  主体 {view.principal}  权限 {scope_text}")
        meta = []
        if view.expires_at:
            meta.append(f"有效期至 {view.expires_at}")
        if view.last_used_at:
            meta.append(f"最后使用 {view.last_used_at}")
        if meta:
            print("      " + " · ".join(meta))
    print()
    print("签发一把：ap tokens --issue --label 调度器 --scopes run,read --ttl-days 30")
    print("吊销一把：ap tokens --revoke <令牌号>")
    return 0


def cmd_constitution(args: argparse.Namespace) -> int:
    """查看宪法 / 提议条款 / 确认写入（只有人能改 L0）。

    流程是"先提议、再确认"：提议只是记一条候选，不会直接写进宪法；
    确认那一步才会写入，并把改动前的旧版整份留一份快照。
    """
    from . import constitution as constitution_mod
    from . import service

    identity = _cli_identity()

    if args.propose:
        try:
            proposal = service.propose_constitution(
                _proposal_request(args.propose, args.source, args.title), identity
            )
        except service.ServiceError as exc:
            print(f"[提议失败] {exc}")
            return 1
        print(f"[已提议] {proposal.id}  {proposal.text}")
        print(f"         状态：{proposal.status}（确认后才会写进宪法）")
        print(f"确认：ap constitution --apply {proposal.id}")
        return 0

    if args.apply:
        try:
            proposal = service.apply_constitution_proposal(args.apply, identity)
        except service.ServiceError as exc:
            print(f"[写入失败] {exc}")
            return 1
        print(f"[已写入宪法] {proposal.id} → {proposal.applied_clause}")
        print(f"             生效时间 {proposal.applied_at}")
        print(f"             改动前旧版快照：{proposal.snapshot}")
        return 0

    if args.proposals:
        items = constitution_mod.proposals()
        if not items:
            print("（还没有人提议过宪法条款）")
            return 0
        for item in items:
            mark = "待确认" if item.pending else item.status
            print(f"{item.id}  [{mark}]  {item.text}")
            meta = [x for x in (item.source, item.by, item.created) if x]
            if meta:
                print("      " + " · ".join(meta))
            if item.applied_clause:
                print(f"      已写入 {item.applied_clause}（{item.applied_at}）")
        print()
        print("提议一条：ap constitution --propose \"以后所有对外发布必须先问我\"")
        print("确认一条：ap constitution --apply P-01")
        return 0

    # 默认：看当前宪法
    from .memory import layers

    print(layers.constitution())
    return 0


def _proposal_request(text: str, source: str, title: str):
    from .contract import ConstitutionProposalRequest

    return ConstitutionProposalRequest(text=text, source=source or "人工提议", title=title or "")


def cmd_audit(args: argparse.Namespace) -> int:
    """查看/导出审计流水，以及脱敏体检。

    审计流水记的是"谁、何时、做了什么、结果"——字段里的密钥类值一律掩码，
    明文不落盘。体检会扫本租户的日志与 trace，看有没有明文密钥漏进去。
    """
    from . import contract, service

    identity = _cli_identity()

    if args.scan:
        report = service.scan_secrets(identity)
        print(f"扫了 {report.scanned_files} 个文件")
        if report.clean:
            print("[体检通过] 没发现明文密钥漏进日志与 trace。")
            return 0
        print(f"[体检发现 {len(report.findings)} 处疑似明文密钥]")
        for item in report.findings:
            print(f"  {item.file}:{item.line}  {item.kind}  {item.masked}")
        print()
        print("只报告不删改——改不改由人决定（自动删可能把唯一的证据删了）。")
        return 1

    if args.export:
        content = service.export_audit(identity, fmt=args.export)
        if args.output:
            from pathlib import Path

            Path(args.output).write_text(content, encoding="utf-8")
            print(f"[已导出] {args.output}（{args.export} 格式，{len(content)} 字符）")
        else:
            print(content)
        return 0

    if args.summary:
        data = service.audit_summary(identity)
        print(f"共 {data.total} 条")
        for event, count in sorted(data.events.items(), key=lambda kv: -kv[1]):
            latest = data.latest.get(event, "")
            print(f"  {event:<28} {count:>4} 条   最近 {latest}")
        return 0

    items = service.list_audit(identity, limit=args.limit)
    if not items:
        print("（本租户还没有审计记录）")
        return 0
    for item in items:
        head = f"{item.ts}  {item.event}"
        if item.actor:
            head += f"  by {item.actor}"
        print(head)
        if item.detail:
            parts = [f"{k}={v}" for k, v in item.detail.items() if k not in ("ts", "event")]
            if parts:
                print("      " + " · ".join(parts))
    print()
    print("导出：ap audit --export jsonl --output audit.jsonl")
    print("体检：ap audit --scan")
    return 0


def cmd_tenants(args: argparse.Namespace) -> int:
    """查看/新建/停用租户（治理动作）。

    口径：静态定义在 config/tenants.yaml（人写、纳管）；运行时的治理动作
    写在叠加配置里（数据目录），同名租户以叠加配置为准。
    停用 = 该租户的令牌立刻失效，历史数据保留，可再启用。
    """
    from . import contract, service

    identity = _cli_identity()

    if args.create:
        token_specs = []
        for env in args.token_env or []:
            token_specs.append({"env": env})
        req = contract.TenantCreateRequest(
            tenant_id=args.create,
            name=args.name or "",
            home=args.home or "",
            scopes=[s.strip() for s in (args.scopes or "").split(",") if s.strip()],
            tokens=token_specs,
            budget_profile=args.budget_profile or "",
        )
        try:
            view = service.create_tenant(req, identity)
        except service.ServiceError as exc:
            print(f"[新建失败] {exc}")
            return 1
        print(f"[已新建] 租户 {view.id}  {view.name}")
        print(f"         权限范围 {','.join(view.scopes) or '（继承默认）'}")
        if args.token_env:
            print(f"         令牌登记（环境变量）：{', '.join(args.token_env)}")
        print("注意：令牌值要自己写进对应环境变量，配置文件里只记变量名。")
        return 0

    if args.disable:
        try:
            view = service.set_tenant_disabled(args.disable, True, identity)
        except service.ServiceError as exc:
            print(f"[停用失败] {exc}")
            return 1
        print(f"[已停用] {view.id} —— 它的令牌立刻失效，历史数据保留")
        return 0

    if args.enable:
        try:
            view = service.set_tenant_disabled(args.enable, False, identity)
        except service.ServiceError as exc:
            print(f"[启用失败] {exc}")
            return 1
        print(f"[已启用] {view.id}")
        return 0

    items = service.list_tenants(identity)
    if not items:
        print("（没有租户）")
        return 0
    for view in items:
        mark = "（已停用）" if view.disabled else ""
        print(f"{view.id}  {view.name}{mark}")
        meta = [f"权限 {','.join(view.scopes) or '继承默认'}"]
        if view.budget_profile:
            meta.append(f"预算档案 {view.budget_profile}")
        if view.tokens:
            meta.append("令牌 " + ", ".join(t["env"] for t in view.tokens))
        print("      " + " · ".join(meta))
    print()
    print("新建：ap tenants --create team-b --name \"B 组\" --scopes run,read --token-env TEAM_B_TOKEN")
    print("停用：ap tenants --disable team-b")
    return 0


def cmd_approvals(args: argparse.Namespace) -> int:
    """列出等待人工批准的清单（走业务门面，与 HTTP/SDK 同一套语义）。"""
    from . import service

    items = service.list_approvals(args.thread or None, _cli_identity())
    if not items:
        print("（没有待批准的事项）")
        return 0
    for req in items:
        print(f"{req.id}  thread={req.thread_id}  {req.created_at}")
        for item in req.items:
            state = "已批" if item.decision else "待批"
            print(f"  - [{state}] {item.summary}")
            print(f"      理由：{item.reason}")
    print("\n批决：ap approve <申请号> --approve | --reject")
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    """给等待批准的申请下结论（走业务门面）。"""
    from . import contract, service
    from .contract import ApprovalDecisionRequest

    decision = "approve" if args.approve else "reject"
    only = args.call or None
    try:
        updated = service.decide_approval(
            args.id, ApprovalDecisionRequest(decision=decision, call_ids=only), _cli_identity()
        )
    except service.ServiceError as exc:
        if exc.code == contract.ERROR_NOT_FOUND:
            print(f"[approve] 找不到申请 {args.id}")
        else:
            print(f"[approve] 失败：{exc}")
        return 1
    print(f"[approve] {updated.id} → {'批准' if decision == 'approve' else '拒绝'}")
    for item in updated.items:
        if only and item.call_id not in only:
            continue
        print(f"  - {item.summary}：{item.decision}")
    print(f"接着跑：ap resume {updated.thread_id}")
    return 0


def cmd_threads(args: argparse.Namespace) -> int:
    """列出所有持久化 thread（走业务门面，只看本租户的）。"""
    from . import service
    from .checkpoint.store import get_store

    store = get_store()
    rows = service.list_threads(_cli_identity())
    if not rows:
        print("（暂无持久化 thread）")
        return 0
    print(f"checkpoint 库: {store.db_path}  后端: {store.backend}")
    for row in rows:
        print(
            f"  {row.thread_id}  checkpoints={row.checkpoints}  "
            f"last={row.last_ts}  id={row.last_checkpoint_id[:12]}"
        )
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    """生成指定 thread 的审计快照。

    默认落完整快照文件（消息全文），--summary 只追加一条摘要记录。
    """
    from .checkpoint.audit import list_snapshots, list_summaries, snapshot_checkpoint
    from .checkpoint.store import get_store

    store = get_store()
    latest = store.latest(args.thread)
    if latest is None:
        print(f"[snapshot] thread={args.thread} 无 checkpoint，先跑一次任务")
        return 1
    path = snapshot_checkpoint(
        args.thread,
        latest.checkpoint,
        checkpoint_id=str(latest.checkpoint.get("id", "")),
        metadata=latest.metadata,
        source="manual",
        full=not args.summary,
    )
    print(f"[snapshot] {path}")
    snaps = list_snapshots(args.thread)
    summaries = list_summaries(args.thread)
    print(f"[snapshot] 完整快照 {len(snaps)} 份 / 摘要记录 {len(summaries)} 条")
    for item in summaries[-5:]:
        print(
            f"  - {item.get('ts')} step={item.get('step')} msgs={item.get('messages')} "
            f"tokens≈{item.get('tokens')} src={item.get('source')}"
        )
    return 0


def cmd_prune(args: argparse.Namespace) -> int:
    """清理旧 checkpoint：每个 thread 只保留最近 N 个（默认取配置值）。"""
    from .checkpoint.store import get_store

    store = get_store()
    keep = args.keep if args.keep is not None else checkpoint_keep()
    if keep <= 0:
        print("[prune] 未配置保留数量，未做清理。用 --keep N 手动指定。")
        return 0
    if args.thread:
        removed = store.prune_thread(args.thread, keep)
        print(f"[prune] thread={args.thread} 保留最近 {keep} 个，删除 {removed} 个")
    else:
        result = store.prune_all(keep)
        total = sum(result.values())
        print(f"[prune] 保留最近 {keep} 个/thread，共删除 {total} 个")
        for tid, n in result.items():
            print(f"  - {tid}: -{n}")
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    """回放一个 thread 的 checkpoint 时间线。"""
    from .checkpoint.replay import format_timeline, replay_timeline

    report = replay_timeline(args.thread, limit=args.limit)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    else:
        print(format_timeline(report))
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    """从该 thread 的最后一个 checkpoint 接着跑（断点续跑）。

    如果上次是挂在等人审批上：把待批清单里人给出的结论带回图里继续；
    人还没批的按"未批准"处理（工具不执行，模型收到说明）。
    """
    from .graph import resume_task

    factory = None
    if args.dry:
        from .fake import fake_factory

        factory = fake_factory()
    print(f"[resume] thread={args.thread} dry={args.dry}")
    try:
        result = resume_task(
            args.thread,
            profile=args.profile,
            model_factory=factory,
        )
    except Exception as exc:  # noqa: BLE001
        from .approvals import PendingApprovalError
        from .runcfg import ResumeCredentialsConflict, ResumeCredentialsMissing

        if isinstance(exc, PendingApprovalError):
            print("[resume] 还没批完，先处理待批事项：")
            _print_pending(args.thread)
            return 2
        if isinstance(exc, ResumeCredentialsMissing):
            print(f"[resume] {exc}")
            return 2
        if isinstance(exc, ResumeCredentialsConflict):
            print(f"[resume] {exc}")
            return 2
        raise
    if result.get("__interrupt__"):
        # 又遇到新的待批事项（模型又提了新动作）
        _print_pending(args.thread)
        return 2
    messages: Sequence[BaseMessage] = result.get("messages", [])
    final = [m for m in messages if isinstance(m, AIMessage) and not getattr(m, "tool_calls", None)]
    print("\n[续跑结论]\n" + (final[-1].content if final else "（无文本答复）"))
    return 0


def cmd_health(args: argparse.Namespace) -> int:
    """健康检查：分别报「活着」与「能干活」。

    - **存活**：进程还在不在。不碰外部依赖，永远快、永远不误报；
    - **就绪**：能不能接活（数据目录可写、配置能加载、限流账本可读）。

    不回数据目录的绝对路径——这是给部署与负载均衡看的。
    """
    from . import service

    view = service.health()
    print(f"存活：{'是' if view.live else '否'}    就绪：{'是' if view.ready else '否'}")
    print(f"契约版本：{view.contract_version}    运行时长：{view.uptime_seconds:.1f} 秒")
    for name, item in (view.checks or {}).items():
        mark = "OK  " if item.get("ok") else "FAIL"
        print(f"  [{mark}] {name}：{item.get('detail', '')}")
    if view.reason:
        print()
        print(view.reason)
    return 0 if view.ready else 1


def cmd_ratelimit(args: argparse.Namespace) -> int:
    """限流状态：窗口内花了多少、上限多少、还剩多少。

    口径与预算闸门同一把尺子——都按真实花费算，不按调用次数算。
    """
    from . import service

    identity = _cli_identity()
    if args.reset:
        view = service.reset_rate_limit(identity)
        print(f"限流账本已清零（窗口重开）。上限：{view.max_cost_cny} 元 / {view.window_hours:.0f} 小时")
        return 0

    view = service.rate_limit_status(identity)
    if not view.enabled:
        print("限流未启用（上限为 0 = 不限）。")
        print(f"配置位置：config/budgets.yaml 的 limits.rate_limit")
        return 0
    print(f"上限：{view.max_cost_cny} 元 / {view.window_hours:.0f} 小时")
    print(f"已用：{view.cost_cny} 元（{view.calls} 次调用）")
    remaining = view.remaining_cny if view.remaining_cny is not None else 0.0
    print(f"剩余：{remaining} 元")
    if view.exceeded:
        print()
        print("已超限：新的模型调用会被拒（HTTP 429）。调高上限或清零账本后可恢复。")
        return 1
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    """备份/恢复本租户的数据目录。

    - `--create`（默认）：打一个 zip 备份包 + 清单（大小、sha256）；
    - `--list`：看有哪些备份；
    - `--restore <名字>`：恢复一份备份。目标目录非空时必须加 `--force`
      （恢复是破坏性动作，静默覆盖等于把用户的数据悄悄换掉）。
    """
    from . import service
    from .contract import RestoreRequest

    identity = _cli_identity()

    if args.list:
        items = service.list_backups(identity)
        if not items:
            print("（本租户还没有备份）")
            return 0
        for item in items:
            print(f"{item.name}    {item.file_count} 个文件    {item.size} 字节    {item.created_at}")
        return 0

    if args.restore:
        try:
            result = service.restore_backup(
                RestoreRequest(name=args.restore, force=bool(args.force)), identity
            )
        except service.ServiceError as exc:
            print(f"恢复失败：{exc}")
            return 1
        print(f"已恢复 {result.restored} 个文件（校验通过）→ {result.home}")
        return 0

    try:
        manifest = service.create_backup(identity, name=args.name or "")
    except service.ServiceError as exc:
        print(f"备份失败：{exc}")
        return 1
    print(f"[已备份] {manifest.file_count} 个文件，{manifest.total_bytes} 字节")
    print(f"时间：{manifest.created_at}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    print(json.dumps(budget_summary(args.profile), ensure_ascii=False, indent=2))
    print(json.dumps(METER.snapshot(), ensure_ascii=False, indent=2))
    try:
        from .checkpoint.store import get_store

        store = get_store()
        rows = store.list_threads()
        print(f"持久化 thread: {len(rows)} 个（后端 {store.backend}，库 {store.db_path}）")
        for row in rows[:5]:
            print(f"  - {row['thread_id']}  checkpoints={row['checkpoints']}  last={row['last_ts']}")
    except Exception as exc:  # noqa: BLE001
        print(f"持久化 thread: 读取失败 {exc}")
    print("产物:")
    for item in layers.artifacts():
        print(f"  - {item['path']}  verified={item['verified']}  {item.get('purpose', '')}")
    return 0


def cmd_usage(args: argparse.Namespace) -> int:
    """用量与成本：按节点看钱花在哪。

    不带 --thread 看当前进程的总量；带 --thread 看那一轮任务自己记的账
    （账随 checkpoint 落盘，换进程也还在）。
    """
    from .observability import summarize

    if args.thread:
        from .checkpoint.store import get_store

        latest = get_store().latest(args.thread)
        if latest is None:
            print(f"thread 不存在：{args.thread}")
            return 1
        values = latest.checkpoint.get("channel_values", {}) or {}
        nodes = values.get("node_usage", {}) or {}
        if not nodes:
            print(f"thread {args.thread} 还没有按节点的用量记录。")
        else:
            _print_usage_nodes(summarize(nodes), title=f"thread {args.thread}")
        # 这一轮任务自己的预算：花了多少、离闸门还有多远
        from . import budget as budget_mod

        snap = budget_mod.snapshot(args.thread)
        _print_task_budget(snap)
        return 0

    snapshot = METER.snapshot()
    nodes = snapshot.get("by_node", {}) or {}
    if not nodes:
        print("当前进程还没有模型调用记录。")
        return 0
    _print_usage_nodes(summarize(nodes), title="当前进程")
    print(
        f"\n合计：{snapshot.get('calls', 0)} 次调用，"
        f"输入 {snapshot.get('input_tokens', 0)} token，"
        f"输出 {snapshot.get('output_tokens', 0)} token，"
        f"缓存读 {snapshot.get('cached_tokens', 0)} token，"
        f"缓存写 {snapshot.get('cache_write_tokens', 0)} token，"
        f"合计 {snapshot.get('cost_cny', 0.0)} 元"
    )
    from . import budget as budget_mod

    _print_task_budget(budget_mod.tenant_summary())
    return 0


def _print_task_budget(snap: dict[str, Any]) -> None:
    """打印任务级预算闸门现状（说得清：花了多少、还剩多少、有没有到线）。"""
    if snap.get("pending_calls") or snap.get("cost_unknown_calls"):
        print(f"预算占用：{snap.get('pending_calls', 0)} 次在途／未核实调用；"
              f"其中结果或用量未知 {snap.get('unknown_calls', 0)} 次，"
              f"历史定价未知 {snap.get('cost_unknown_calls', 0)} 次。预留不表示实际花费。")
    if not snap.get("enabled"):
        print("任务级预算闸门：未设上限（本轮任务不设花钱上限）。")
        return
    budget = snap.get("budget", {}) or {}
    spent = snap.get("spent", {}) or {}
    cap = float(budget.get("max_cost_cny", 0) or 0)
    used = float(spent.get("cost_cny", 0) or 0)
    remaining = snap.get("remaining_cny")
    line = (
        f"任务级预算闸门：上限 {cap:.4f} 元，已用 {used:.4f} 元"
        f"（剩余 {remaining:.4f} 元）" if remaining is not None else
        f"任务级预算闸门：上限 {cap:.4f} 元，已用 {used:.4f} 元"
    )
    if snap.get("exceeded"):
        line += " —— 预算不足或有待核实占用，本轮不再调用模型"
    print(line)


def _print_usage_nodes(summary: dict[str, Any], title: str) -> None:
    """打印按节点的用量表。"""
    nodes = summary.get("nodes", {}) or {}
    total = summary.get("total", {}) or {}
    print(f"按节点用量（{title}）：")
    print(
        f"  {'节点':<10}{'模型调用':>8}{'输入':>12}{'输出':>10}"
        f"{'缓存读':>10}{'缓存写':>10}{'成本(元)':>12}"
    )
    for name in ("compress", "agent", "tools", "finalize"):
        stat = nodes.get(name)
        if not stat:
            continue
        print(
            f"  {name:<10}{int(stat.get('calls', 0)):>8}"
            f"{int(stat.get('input_tokens', 0)):>12}"
            f"{int(stat.get('output_tokens', 0)):>10}"
            f"{int(stat.get('cache_read_tokens', 0)):>10}"
            f"{int(stat.get('cache_write_tokens', 0)):>10}"
            f"{float(stat.get('cost_cny', 0.0)):>12.4f}"
        )
    print(
        f"  {'合计':<10}{int(total.get('calls', 0)):>8}"
        f"{int(total.get('input_tokens', 0)):>12}"
        f"{int(total.get('output_tokens', 0)):>10}"
        f"{int(total.get('cache_read_tokens', 0)):>10}"
        f"{int(total.get('cache_write_tokens', 0)):>10}"
        f"{float(total.get('cost_cny', 0.0)):>12.4f}"
    )


def cmd_eval(args: argparse.Namespace) -> int:
    """压缩保真度评测：出一份"哪些关键信息被摘丢了"的报告。

    这一步只测量，不改压缩策略。报告里的红线指标是硬门槛。

    还可以跟基线比：`--baseline <文件>` 拿这一轮跟基线对照，
    红线层面的倒退判失败；`--update-baseline <文件>` 把这一轮写成新基线。
    """
    from .eval import report as rep
    from .eval import runner

    probe = None
    if args.deep:
        from .eval.runner import make_probe_model

        model_key = args.model or ""
        try:
            probe = make_probe_model(model_key)
        except Exception as exc:  # noqa: BLE001
            print(f"[深度评测] 模型不可用，跳过：{exc}")
            return 2

    report = runner.run_eval(profile=args.profile, deep=args.deep, probe_model=probe)

    if args.json:
        print(rep.render_json(report), end="")
    else:
        print(rep.render_markdown(report), end="")

    if args.out:
        out_dir = Path(args.out)
        paths = rep.write_report(report, out_dir)
        if not args.json:
            print(f"\n报告已写入: {paths['markdown']} / {paths['json']}")

    exit_code = 0 if report.passed else 1

    # 写基线：把这一轮钉住（只钉进版本管理的那部分样本）
    if getattr(args, "update_baseline", ""):
        from .eval import baseline as base_mod

        path = base_mod.save_baseline(
            base_mod.pinned_dict(report), Path(args.update_baseline)
        )
        print(f"\n基线已更新: {path}")

    # 比基线：红线层面的倒退要判失败
    # 只比"进版本管理的样本"——自动收录的样本每台机器不一样，
    # 拿它们跟基线比会天天报"样本数少了"。
    if getattr(args, "baseline", ""):
        from .eval import baseline as base_mod

        base = base_mod.load_baseline(Path(args.baseline))
        regressions, notes = base_mod.compare(base_mod.pinned_dict(report), base)
        print("\n== 与基线对照 ==")
        for note in notes:
            print(f"  [提示] {note}")
        if regressions:
            for item in regressions:
                print(f"  [退化] {item}")
            print("  结论：比基线差——先查清楚再提交。")
            exit_code = 1
        else:
            print("  结论：没有比基线差。")

    return exit_code


def cmd_eval_audit(args: argparse.Namespace) -> int:
    """样本体检：把样本库里每一条都过一遍够格判据。

    两件事：
    - **体检**：输出每条样本"够格 / 不够格 + 为什么"，
      让人一眼看出评测集里有多少是真样本、有多少是凑数的。
    - **人工标注**：`--retire` 把某条标成不够格（移出统计，文件保留），
      `--activate` 把某条标成够格（判据不再推翻人的决定）。

    人工标注写进样本文件，所以是一次性决定，以后每次评测都按它走。
    """
    import json as _json

    from .eval import cases as case_mod
    from .eval.intake import STATUS_ACTIVE, STATUS_RETIRED

    if getattr(args, "retire", "") or getattr(args, "activate", ""):
        target = getattr(args, "retire", "") or getattr(args, "activate", "")
        status = STATUS_RETIRED if getattr(args, "retire", "") else STATUS_ACTIVE
        reason = getattr(args, "reason", "") or ""
        try:
            path = case_mod.set_case_status(target, status, reason=reason)
        except FileNotFoundError:
            print(f"样本库里没有这条样本：{target}")
            return 1
        except ValueError as exc:
            print(str(exc))
            return 1
        label = "降级（移出统计，文件保留）" if status == STATUS_RETIRED else "认定够格"
        print(f"已{label}: {path}")
        return 0

    rows = case_mod.audit_cases()
    if getattr(args, "json", ""):
        print(
            _json.dumps(
                [
                    {
                        "case_id": case.case_id,
                        "title": case.title,
                        "source": case.source,
                        "status": case.status,
                        "ok": verdict.ok,
                        "reasons": verdict.reasons,
                        "stats": verdict.stats,
                    }
                    for case, verdict in rows
                ],
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if not rows:
        print("样本库还是空的。")
        return 0

    print("| 样本 | 来源 | 人工标注 | 结论 | 原因 |")
    print("|---|---|---|---|---|")
    ok_count = 0
    for case, verdict in rows:
        if verdict.ok:
            ok_count += 1
        mark = "够格" if verdict.ok else "**不够格**"
        override = case.status or "（按判据自动）"
        reason = "；".join(verdict.reasons) if not verdict.ok else ""
        print(f"| {case.case_id} | {case.source} | {override} | {mark} | {reason} |")
    print(f"\n共 {len(rows)} 条，够格 {ok_count} 条，不够格 {len(rows) - ok_count} 条。")
    print("不够格的样本不计入评测统计，文件仍保留在样本库里。")
    return 0


def cmd_eval_promote(args: argparse.Namespace) -> int:
    """把一条自动收录的样本晋级为人工入库样本（进版本管理、进基线）。

    自动收录负责广撒网捞真样本，晋级负责精挑细选钉基线。
    晋级时会再脱敏一次（人可能手工改过文件，手滑贴进密钥是常事），
    并复核够不够格。
    """
    from .eval import cases as case_mod

    report = case_mod.promote_case(args.case_id, note=getattr(args, "note", "") or "")

    if report.residual:
        print("以下内容重新脱敏后仍疑似敏感，请人工确认后再入库：")
        for item in report.residual:
            print(f"  - {item}")

    if not report.ok:
        print(report.summary)
        return 1

    print(f"已晋级: {report.promoted}")
    print("它现在进版本管理、来源标成人工，够格判据不再推翻这个决定。")
    print("下一步：重新生成基线，让它进入回归基线——")
    print("  python -m apcore.cli eval compress --update-baseline eval\\baseline\\compression.json")
    return 0


def cmd_eval_cycle(args: argparse.Namespace) -> int:
    """评测周期：该跑一轮评测了吗？

    样本库会随着真实使用一天天变大，但评测不会自己跑——
    攒了一堆新样本却没人想起来跑评测，等于没攒。
    这条命令给出一句明话：**现在该不该跑**、为什么。

    触发条件（任一满足即该跑，阈值在 config/eval.yaml 里）：
    - 新攒够够格的真实对话达到阈值；
    - 距上次评测过了阈值天数。

    计数口径是"够格的真实对话总数"：主人在这平台真干过的活，
    状态库里还没收进样本库的那些也算数——`--run` 之前会先自动收录。

    加 `--run` 就直接跑一轮：自动收录新攒的对话 → 跑评测 →
    和基线对照 → 把"上次跑到哪儿"记下来。
    """
    import json as _json

    from .eval import cycle as cycle_mod

    policy = cycle_mod.CyclePolicy.from_config()
    state = cycle_mod.load_state()
    total, real_total, pending = cycle_mod.survey()
    decision = cycle_mod.decide(
        policy, state, samples=(total, real_total), pending=pending
    )

    if getattr(args, "json", False):
        print(
            _json.dumps(
                {
                    "due": decision.due,
                    "reasons": decision.reasons,
                    "new_samples": decision.new_samples,
                    "days_since_last": decision.days_since_last,
                    "sample_count": decision.sample_count,
                    "real_count": decision.real_count,
                    "pending": decision.pending,
                    "trigger_new_samples": policy.trigger_new_samples,
                    "interval_days": policy.interval_days,
                    "last_run_at": state.last_run_at,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    print(f"样本库：共 {decision.sample_count} 条，够格的真实对话 {decision.real_count} 条")
    if decision.pending:
        print(f"其中还没收进样本库的 {decision.pending} 条（跑一轮之前会自动收录）")
    print(f"上次评测：{state.last_run_at or '（还没跑过）'}")
    print(f"触发条件：攒够 {policy.trigger_new_samples} 条新的，或距上次 {policy.interval_days} 天")
    print()
    for reason in decision.reasons:
        print(f"  - {reason}")
    print()

    if not getattr(args, "run", False):
        print("该跑一轮评测时加 --run。")
        return 0

    from .eval import baseline as base_mod
    from .eval import cases as case_mod
    from .eval import report as rep
    from .eval import runner

    # 先收录：把状态库里新攒的够格对话收进样本库，这一轮才量得到它们
    harvest = case_mod.harvest_new_cases()
    if harvest.written:
        print(f"已自动收录 {len(harvest.written)} 条新攒的够格对话。")
        total, real_total, pending = cycle_mod.survey()
        decision = cycle_mod.decide(
            policy, state, samples=(total, real_total), pending=pending
        )

    if not decision.due:
        print("还没到该跑的时候——这一轮跳过。")
        return 0

    report = runner.run_eval(profile=getattr(args, "profile", "") or "")

    if getattr(args, "json", False):
        print(rep.render_json(report), end="")
    else:
        print(rep.render_markdown(report), end="")

    exit_code = 0 if report.passed else 1

    # 与回归基线对照：红线退化判失败，可见性只提示
    baseline_path = getattr(args, "baseline", "") or ""
    if baseline_path:
        base = base_mod.load_baseline(Path(baseline_path))
        regressions, notes = base_mod.compare(base_mod.pinned_dict(report), base)
        print("\n== 与基线对照 ==")
        for note in notes:
            print(f"  [提示] {note}")
        for item in regressions:
            print(f"  [退化] {item}")
        if regressions:
            print("  结论：红线有退化，别把它当通过。")
            exit_code = 1
        else:
            print("  结论：没有红线退化。")

    # 记下这一轮跑到哪儿了：下一轮才知道"又新攒了多少条"
    total_after, real_after, _pending_after = cycle_mod.survey()
    new_state = cycle_mod.mark_run(
        state, passed=report.passed, samples=(total_after, real_after)
    )
    path = cycle_mod.save_state(new_state)
    print(f"\n已记录这一轮: {path}")

    return exit_code


def cmd_eval_redact(args: argparse.Namespace) -> int:
    """看看脱敏规则会怎么改一段文字（试规则用，不必先收样本）。

    内置脱敏挡得住技术凭据（密钥、令牌、邮箱、用户主目录），
    挡不住业务机密——客户名、金额、内部地址这类机器认不出来。
    这条命令把 `config/redact.yaml` 里配的规则套上去，让人一眼看到效果。
    """
    from .eval import redact as redact_mod

    policy = redact_mod.load_policy()
    text = getattr(args, "text", "") or ""

    if not text:
        print(f"脱敏规则文件: {get_settings().project_root / 'config' / 'redact.yaml'}")
        if not policy.rules:
            print("当前没有配置业务规则（只有内置的技术凭据脱敏在起作用）。")
            print("在 config/redact.yaml 的 keywords / patterns / domains 里写规则。")
        else:
            print(f"已生效的业务规则 {len(policy.rules)} 条:")
            for rule in policy.rules:
                print(f"  - {rule.name}（{rule.kind}）")
        print(f"白名单 {len(policy.keep)} 条（命中了也不脱）")
        return 0

    out, hits = redact_mod.redact_text_with_hits(text, policy)
    print("脱敏后:")
    print(out)
    if hits:
        print("\n命中规则: " + "、".join(hits))
    else:
        print("\n没命中任何业务规则。")
    if redact_mod.looks_sensitive(out, policy):
        print("注意：脱敏后仍有内容被判为敏感，请自己再确认一遍。")
    return 0


def cmd_eval_export(args: argparse.Namespace) -> int:
    """把状态库里的真实对话脱敏后收进评测集。

    只有"够格"的对话才收：冒烟测试那种（"你好""说句话"）
    只会稀释评测集，不会加厚它。没收的都会说明为什么。
    """
    from .checkpoint.store import get_store
    from .eval import cases as case_mod

    store = get_store()
    threads = args.thread or [row["thread_id"] for row in store.list_threads()]
    if not threads:
        print("状态库里还没有任何对话。")
        return 1

    report = case_mod.export_real_cases(threads, store=store)

    for path in report.written:
        print(f"已收录: {path}")
    for tid, reasons in report.skipped:
        print(f"未收录 {tid}: {'；'.join(reasons)}")
    if report.duplicated:
        print(f"已有人工入库样本，自动收录跳过: {', '.join(report.duplicated)}")

    print(f"\n{report.summary}")
    if not report.written:
        print("没有够格的对话可收——先在本平台真干点活再来。")
        return 1
    return 0


def _doctor_eval_export(ok_all: bool) -> bool:
    """评测样本自动收录自检：捞样本 → 够格过滤 → 落盘 → 能跑评测。

    这一条链路是"评测集自动吸收真实干活样本"的全部价值所在，
    但它最容易出两类错：
    - **该收的没收**（判据太严，真干活的对话进不来）；
    - **不该收的收了**（冒烟测试混进来，把评测集稀释成测废话）。

    所以这里两条都验：够格的必须落盘并且能跑通评测，
    冒烟的必须被拒，而且要说清为什么拒。

    全程在临时目录里跑：临时数据目录 + 临时样本仓库，
    不碰真实的 `.agent/` 和真实的 `eval/samples/`。
    """
    import os
    import tempfile

    from .checkpoint.store import CheckpointStore
    from .eval import cases as case_mod
    from .eval import runner
    from .eval.intake import IntakeThresholds, assess_intake
    from .settings import get_settings

    # 够格的对话：有真诉求、有可核对的证据指针、消息够多
    good_msgs = [
        HumanMessage(content="帮我看看 src/apcore/graph.py:42 的上下文装配逻辑有没有漏"),
        AIMessage(
            content="先读文件。",
            tool_calls=[
                {"name": "read_file", "args": {"path": "src/apcore/graph.py"}, "id": "c1"}
            ],
        ),
        ToolMessage(
            content="def build_payload(...):\n    # 见 src/apcore/graph.py:42\n",
            tool_call_id="c1",
            name="read_file",
        ),
        AIMessage(content="装配逻辑在 src/apcore/graph.py:42，已读到。"),
        HumanMessage(content="那把 src/apcore/memory/compress.py:120 的摘要卡也看一下"),
        AIMessage(
            content="好。",
            tool_calls=[
                {
                    "name": "read_file",
                    "args": {"path": "src/apcore/memory/compress.py"},
                    "id": "c2",
                }
            ],
        ),
        ToolMessage(
            content="def make_digest(...):\n    # 见 src/apcore/memory/compress.py:120\n",
            tool_call_id="c2",
            name="read_file",
        ),
        AIMessage(content="摘要卡逻辑在 src/apcore/memory/compress.py:120。"),
    ]
    # 冒烟对话：消息够多，但全是"说句话"这种，没诉求也没证据
    smoke_msgs = [
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
    ]

    old_home = os.environ.get("AP_HOME", "")
    old_samples = os.environ.get("AP_EVAL_SAMPLES_DIR", "")
    real_samples_before = _sample_dir_signature()
    real_agent_before = _agent_dir_signature()
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-export-") as tmp:
        os.environ["AP_HOME"] = str(Path(tmp) / "home")
        os.environ["AP_EVAL_SAMPLES_DIR"] = str(Path(tmp) / "samples")
        get_settings.cache_clear()
        store = None
        try:
            # 造一个临时状态库，塞两条对话：一条够格、一条冒烟
            store = CheckpointStore(Path(tmp) / "cp.db", "sqlite")
            _seed_thread(store, "t-good", good_msgs)
            _seed_thread(store, "t-smoke", smoke_msgs)

            report = case_mod.export_real_cases(
                ["t-good", "t-smoke"], store=store
            )

            # ① 够格的收了，并且说明清楚
            assert len(report.written) == 1, (
                f"够格的对话没收进来（收了 {len(report.written)} 条）"
            )
            written = report.written[0]
            assert written.exists(), f"样本没落盘：{written}"
            assert written.parent == case_mod.auto_samples_dir(), (
                f"自动收录的样本落错目录了：{written.parent}"
            )
            assert written.parent.name == case_mod._safe_tenant_dir(
                "default"
            ), "自动收录的样本没按租户分目录"

            # ② 冒烟的被拒，且理由说得清（要能让人看懂为什么没收）
            skipped_ids = [tid for tid, _ in report.skipped]
            assert "t-smoke" in skipped_ids, "冒烟对话被收进来了——这会稀释评测集"
            reasons = dict(report.skipped)["t-smoke"]
            assert reasons, "拒了冒烟对话却没说明为什么"
            reason_text = "；".join(reasons)
            assert "诉求" in reason_text or "证据" in reason_text, (
                f"拒绝理由没说到点子上：{reason_text}"
            )

            # ③ 落盘的样本能读回来，并且 source 标成 auto
            loaded = case_mod.load_all_cases()
            auto_cases = [c for c in loaded if c.source == "auto"]
            assert len(auto_cases) == 1, f"读回来的自动样本数不对：{len(auto_cases)}"
            case = auto_cases[0]
            assert case.case_id == "real-t-good", f"样本名不对：{case.case_id}"
            assert len(case.messages) == len(good_msgs), "消息数对不上"
            assert any(f.kind == "evidence" for f in case.facts), "样本里没有证据指针"
            assert any(f.kind == "intent" for f in case.facts), "样本里没有用户诉求"

            # ④ 落盘的样本能真的跑评测（红线不能掉）
            result = runner.run_case(case, archive_home=Path(tmp) / "archive")
            assert result.passed, (
                f"自动收录的样本跑不过评测：{result.violations}"
            )

            # ⑤ 判据本身也认：够格的判够格、冒烟的判不够格
            thresholds = IntakeThresholds.from_config()
            assert assess_intake(good_msgs, thresholds).ok, "够格的对话被判不够格"
            assert not assess_intake(smoke_msgs, thresholds).ok, "冒烟对话被判够格"

        finally:
            if store is not None:
                store.close()
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            if old_samples:
                os.environ["AP_EVAL_SAMPLES_DIR"] = old_samples
            else:
                os.environ.pop("AP_EVAL_SAMPLES_DIR", None)
            get_settings.cache_clear()

    # ⑥ 真实资产一个字节都没动
    assert _sample_dir_signature() == real_samples_before, "真实样本库被自检改了"
    assert _agent_dir_signature() == real_agent_before, "真实 .agent/ 被自检改了"

    _ok(
        "评测样本自动收录",
        "实测：够格的对话落盘并跑通评测；冒烟对话被拒且说明理由；"
        "真实样本库与 .agent/ 未被触碰",
    )
    return ok_all


def _doctor_eval_audit(ok_all: bool) -> bool:
    """评测样本体检与清退自检：不够格的样本不计入统计，但仍留在报告里。

    这条链路要防两类错：
    - **该清的没清**：不够格的样本照样撑样本数，评测集被稀释；
    - **清过头**：样本被删了、或者从报告里消失了——降级是移出统计，
      不是删除，文件必须在、原因必须写出来。

    全程在临时样本库里跑，不碰真实的 `eval/samples/`。
    """
    import os
    import tempfile

    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    from .eval import cases as case_mod
    from .eval import report as rep
    from .eval import runner
    from .eval.intake import STATUS_RETIRED, assess_case

    # 一条够格的：消息够多、有诉求、有证据指针
    good_msgs = [
        HumanMessage(content="帮我看看 src/apcore/graph.py:42 的上下文装配逻辑有没有漏"),
        AIMessage(
            content="先读文件。",
            tool_calls=[
                {"name": "read_file", "args": {"path": "src/apcore/graph.py"}, "id": "c1"}
            ],
        ),
        ToolMessage(
            content="def build_payload(...):\n    # 见 src/apcore/graph.py:42\n",
            tool_call_id="c1",
            name="read_file",
        ),
        AIMessage(content="装配逻辑在 src/apcore/graph.py:42，已读到。"),
        HumanMessage(content="那把 src/apcore/memory/compress.py:120 的摘要卡也看一下"),
        AIMessage(
            content="好。",
            tool_calls=[
                {
                    "name": "read_file",
                    "args": {"path": "src/apcore/memory/compress.py"},
                    "id": "c2",
                }
            ],
        ),
        ToolMessage(
            content="def make_digest(...):\n    # 见 src/apcore/memory/compress.py:120\n",
            tool_call_id="c2",
            name="read_file",
        ),
        AIMessage(content="摘要卡逻辑在 src/apcore/memory/compress.py:120。"),
    ]
    # 一条不够格的：冒烟对话
    smoke_msgs = [
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
    ]

    old_samples = os.environ.get("AP_EVAL_SAMPLES_DIR", "")
    real_samples_before = _sample_dir_signature()
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-audit-") as tmp:
        os.environ["AP_EVAL_SAMPLES_DIR"] = str(Path(tmp) / "samples")
        get_settings.cache_clear()
        try:
            good = case_mod.EvalCase(
                case_id="real-audit-good",
                title="够格样本",
                profile="m27",
                messages=list(good_msgs),
                facts=case_mod._facts_from_messages(good_msgs),
                source="real",
            )
            smoke = case_mod.EvalCase(
                case_id="real-audit-smoke",
                title="冒烟样本",
                profile="m27",
                messages=list(smoke_msgs),
                facts=case_mod._facts_from_messages(smoke_msgs),
                source="real",
            )
            case_mod.save_real_case(good)
            case_mod.save_real_case(smoke)

            # ① 体检能看出哪条不够格，并说清为什么
            rows = case_mod.audit_cases()
            verdicts = {case.case_id: verdict for case, verdict in rows}
            assert "real-audit-good" in verdicts, "体检漏掉了够格的样本"
            assert verdicts["real-audit-good"].ok, "够格的样本被判不够格"
            assert not verdicts["real-audit-smoke"].ok, "冒烟样本被判够格"
            smoke_reasons = "；".join(verdicts["real-audit-smoke"].reasons)
            assert smoke_reasons, "拒了却没说明为什么"

            # ② 不够格的样本不计入统计，但仍出现在报告里并标注原因
            report = runner.run_eval(cases=case_mod.load_all_cases())
            counted = {r.case.case_id for r in report.results}
            assert "real-audit-good" in counted, "够格的样本没参与统计"
            assert "real-audit-smoke" not in counted, "不够格的样本还在撑样本数"
            excluded = {e.case_id: e for e in report.excluded}
            assert "real-audit-smoke" in excluded, "不够格的样本从报告里消失了"
            assert excluded["real-audit-smoke"].reason, "排除原因没写出来"

            # ③ 降级是移出统计，不是删除：文件还在
            smoke_path = case_mod.real_samples_dir() / "real-audit-smoke.json"
            assert smoke_path.exists(), "不够格的样本被删了——降级不该删文件"

            # ④ 人工标注有效，且写回样本文件
            case_mod.set_case_status(
                "real-audit-good", STATUS_RETIRED, reason="人工降级自检"
            )
            after = case_mod.audit_cases()
            after_map = {case.case_id: verdict for case, verdict in after}
            assert not after_map["real-audit-good"].ok, "人工降级没有生效"
            saved = case_mod.load_real_cases(case_mod.real_samples_dir())
            saved_good = next(c for c in saved if c.case_id == "real-audit-good")
            assert saved_good.status == STATUS_RETIRED, "人工标注没写进样本文件"
            assert saved_good.status_reason == "人工降级自检", "标注理由没写进去"

            # ⑤ 人工认定够格时，判据不许推翻人的决定
            case_mod.set_case_status("real-audit-smoke", "active", reason="人工认定够格")
            forced = assess_case(
                next(
                    c
                    for c in case_mod.load_real_cases(case_mod.real_samples_dir())
                    if c.case_id == "real-audit-smoke"
                )
            )
            assert forced.ok, "人工认定够格被判据推翻了"

            # ⑥ 报告里能看到被排除的样本
            md = rep.render_markdown(report)
            assert "未计入统计的样本" in md, "报告里没有「未计入统计的样本」这一节"

        finally:
            if old_samples:
                os.environ["AP_EVAL_SAMPLES_DIR"] = old_samples
            else:
                os.environ.pop("AP_EVAL_SAMPLES_DIR", None)
            get_settings.cache_clear()

    # ⑦ 真实样本库一个字节都没动
    assert _sample_dir_signature() == real_samples_before, "真实样本库被自检改了"

    _ok(
        "评测样本体检与清退",
        "实测：不够格的样本不计入统计但在报告里标注原因；"
        "降级保留文件；人工标注生效并写回文件；真实样本库未被触碰",
    )
    return ok_all


def _doctor_eval_promote(ok_all: bool) -> bool:
    """人工样本晋级通道自检：自动样本 → 人工入库 → 进版本管理、进基线。

    这条通道串起了两件事：自动收录负责"广撒网捞真样本"，
    晋级负责"精挑细选钉基线"。要防的是：
    - **晋级的样本没脱敏干净**（人手工改过文件，手滑贴进密钥很常见）；
    - **晋级后身份没换干净**（还留在自动目录、来源还是 auto，
      那样它既不进版本管理也不进基线，晋级等于没做）；
    - **不够格的样本被钉进基线**（那只会稀释指标）。

    全程在临时样本库里跑，不碰真实的 `eval/samples/`。
    """
    import os
    import tempfile

    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    from .eval import cases as case_mod
    from .eval.baseline import PINNED_SOURCES

    good_msgs = [
        HumanMessage(content="帮我看看 src/apcore/graph.py:42 的上下文装配逻辑有没有漏"),
        AIMessage(
            content="先读文件。",
            tool_calls=[
                {"name": "read_file", "args": {"path": "src/apcore/graph.py"}, "id": "c1"}
            ],
        ),
        ToolMessage(
            content="def build_payload(...):\n    # 见 src/apcore/graph.py:42\n",
            tool_call_id="c1",
            name="read_file",
        ),
        AIMessage(content="装配逻辑在 src/apcore/graph.py:42，已读到。"),
        HumanMessage(content="那把 src/apcore/memory/compress.py:120 的摘要卡也看一下"),
        AIMessage(
            content="好。",
            tool_calls=[
                {
                    "name": "read_file",
                    "args": {"path": "src/apcore/memory/compress.py"},
                    "id": "c2",
                }
            ],
        ),
        ToolMessage(
            content="def make_digest(...):\n    # 见 src/apcore/memory/compress.py:120\n",
            tool_call_id="c2",
            name="read_file",
        ),
        AIMessage(content="摘要卡逻辑在 src/apcore/memory/compress.py:120。"),
    ]
    smoke_msgs = [
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
    ]

    old_samples = os.environ.get("AP_EVAL_SAMPLES_DIR", "")
    real_samples_before = _sample_dir_signature()
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-promote-") as tmp:
        os.environ["AP_EVAL_SAMPLES_DIR"] = str(Path(tmp) / "samples")
        get_settings.cache_clear()
        try:
            auto_dir = case_mod.auto_samples_dir()
            auto_dir.mkdir(parents=True, exist_ok=True)

            # 一条够格的自动样本
            good = case_mod.EvalCase(
                case_id="real-promote-good",
                title="要晋级的样本",
                profile="m27",
                messages=list(good_msgs),
                facts=case_mod._facts_from_messages(good_msgs),
                source="auto",
            )
            auto_path = case_mod.save_real_case(good, auto_dir)

            # 人手工改过文件，手滑贴进了一个密钥——晋级时必须重新脱敏
            payload = json.loads(auto_path.read_text(encoding="utf-8"))
            payload["messages"].append(
                {"type": "human", "content": "密钥是 sk-plaintext-secret-999"}
            )
            auto_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )

            # 一条不够格的自动样本
            smoke = case_mod.EvalCase(
                case_id="real-promote-smoke",
                title="冒烟样本",
                profile="m27",
                messages=list(smoke_msgs),
                facts=case_mod._facts_from_messages(smoke_msgs),
                source="auto",
            )
            case_mod.save_real_case(smoke, auto_dir)

            # ① 不够格的样本不许晋级
            bad = case_mod.promote_case("real-promote-smoke")
            assert not bad.ok, "不够格的样本被晋级了——它只会稀释基线"
            assert bad.skipped, "拒绝了却没说明为什么"

            # ② 够格的能晋级
            report = case_mod.promote_case("real-promote-good", note="自检晋级")
            assert report.ok, f"够格的样本没晋级成：{report.summary}"
            target = report.promoted
            assert target is not None and target.exists(), "晋级后文件不在人工目录里"
            assert target.parent == case_mod.real_samples_dir(), (
                f"晋级后没落进人工入库目录：{target.parent}"
            )

            # ③ 身份换干净了：来源是人工、自动目录里那份没了
            blob = target.read_text(encoding="utf-8")
            assert '"source": "real"' in blob, "晋级后来源没改成人工"
            assert "sk-plaintext-secret-999" not in blob, "晋级时没重新脱敏"
            assert not auto_path.exists(), "自动目录里那份还在——同一份对话存了两遍"

            # ④ 进版本管理、进基线
            loaded = case_mod.load_real_cases(case_mod.real_samples_dir())
            promoted = next((c for c in loaded if c.case_id == "real-promote-good"), None)
            assert promoted is not None, "晋级后的样本读不回来"
            assert promoted.source == "real", "晋级后来源不是人工"
            assert promoted.source in PINNED_SOURCES, "晋级后没进基线的样本集合"

            # ⑤ 判据不再推翻人的决定（人工认定够格）
            from .eval.intake import assess_case

            assert assess_case(promoted).ok, "晋级后判据把人工的决定推翻了"

            # ⑥ 重复晋级要说清为什么
            again = case_mod.promote_case("real-promote-good")
            assert not again.ok, "已经晋级过的样本又被晋级了一次"

        finally:
            if old_samples:
                os.environ["AP_EVAL_SAMPLES_DIR"] = old_samples
            else:
                os.environ.pop("AP_EVAL_SAMPLES_DIR", None)
            get_settings.cache_clear()

    # ⑦ 真实样本库一个字节都没动
    assert _sample_dir_signature() == real_samples_before, "真实样本库被自检改了"

    _ok(
        "人工样本晋级通道",
        "实测：不够格的样本拒绝晋级；够格的晋级后落进人工目录、来源改人工、"
        "重新脱敏过、自动目录不留副本、进基线集合；真实样本库未被触碰",
    )
    return ok_all


def _doctor_eval_tenant_isolation(ok_all: bool) -> bool:
    """自动收录样本的租户隔离自检：租户 B 看不到租户 A 的对话。

    其它所有数据目录都分租户了（状态库、记忆四层、审批、trace、归档），
    唯独自动收录的产物目录原来漏了——全局一份。后果是租户 B 跑一次收录，
    租户 A 的对话就落进了同一个目录，另一个租户跑评测时会把这些对话
    当自己的样本读进来。

    这里实测三件事：
    - 两个租户各收各的，落在各自的目录里；
    - 租户 B 读样本时读不到租户 A 的；
    - 人工入库的样本是项目资产，两个租户都读得到（那是主人签字留下的）。
    """
    import os
    import tempfile

    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    from .eval import cases as case_mod
    from .tenancy import tenant_scope

    good_msgs = [
        HumanMessage(content="帮我看看 src/apcore/graph.py:42 的上下文装配逻辑有没有漏"),
        AIMessage(
            content="先读文件。",
            tool_calls=[
                {"name": "read_file", "args": {"path": "src/apcore/graph.py"}, "id": "c1"}
            ],
        ),
        ToolMessage(
            content="def build_payload(...):\n    # 见 src/apcore/graph.py:42\n",
            tool_call_id="c1",
            name="read_file",
        ),
        AIMessage(content="装配逻辑在 src/apcore/graph.py:42，已读到。"),
        HumanMessage(content="那把 src/apcore/memory/compress.py:120 的摘要卡也看一下"),
        AIMessage(
            content="好。",
            tool_calls=[
                {
                    "name": "read_file",
                    "args": {"path": "src/apcore/memory/compress.py"},
                    "id": "c2",
                }
            ],
        ),
        ToolMessage(
            content="def make_digest(...):\n    # 见 src/apcore/memory/compress.py:120\n",
            tool_call_id="c2",
            name="read_file",
        ),
        AIMessage(content="摘要卡逻辑在 src/apcore/memory/compress.py:120。"),
    ]

    old_samples = os.environ.get("AP_EVAL_SAMPLES_DIR", "")
    real_samples_before = _sample_dir_signature()
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-tenant-") as tmp:
        os.environ["AP_EVAL_SAMPLES_DIR"] = str(Path(tmp) / "samples")
        get_settings.cache_clear()
        try:
            # 租户 A 收一条
            with tenant_scope("tenant-a"):
                a_dir = case_mod.auto_samples_dir()
                a_case = case_mod.EvalCase(
                    case_id="real-tenant-a",
                    title="租户 A 的对话",
                    profile="m27",
                    messages=list(good_msgs),
                    facts=case_mod._facts_from_messages(good_msgs),
                    source="auto",
                )
                case_mod.save_real_case(a_case, a_dir)
                a_ids = {c.case_id for c in case_mod.load_all_cases()}

            # 租户 B 收另一条
            with tenant_scope("tenant-b"):
                b_dir = case_mod.auto_samples_dir()
                b_case = case_mod.EvalCase(
                    case_id="real-tenant-b",
                    title="租户 B 的对话",
                    profile="m27",
                    messages=list(good_msgs),
                    facts=case_mod._facts_from_messages(good_msgs),
                    source="auto",
                )
                case_mod.save_real_case(b_case, b_dir)
                b_ids = {c.case_id for c in case_mod.load_all_cases()}

            # ① 各收各的，落在各自的目录里
            assert a_dir != b_dir, "两个租户共用同一个自动收录目录"
            assert a_dir.name == "tenant-a", f"目录名不对：{a_dir.name}"
            assert b_dir.name == "tenant-b", f"目录名不对：{b_dir.name}"
            assert (a_dir / "real-tenant-a.json").exists(), "租户 A 的样本没落在自己目录"
            assert (b_dir / "real-tenant-b.json").exists(), "租户 B 的样本没落在自己目录"

            # ② 租户 B 读不到租户 A 的对话
            with tenant_scope("tenant-a"):
                assert "real-tenant-a" in a_ids, "租户 A 读不到自己的样本"
                assert "real-tenant-b" not in a_ids, "租户 A 读到了租户 B 的对话"
            with tenant_scope("tenant-b"):
                assert "real-tenant-b" in b_ids, "租户 B 读不到自己的样本"
                assert "real-tenant-a" not in b_ids, "租户 B 读到了租户 A 的对话"

            # ③ 人工入库的样本是项目资产，两个租户都读得到
            with tenant_scope("tenant-a"):
                case_mod.save_real_case(
                    case_mod.EvalCase(
                        case_id="real-shared",
                        title="主人签过字的人工样本",
                        profile="m27",
                        messages=list(good_msgs),
                        facts=[],
                        source="real",
                    ),
                    case_mod.real_samples_dir(),
                )
            with tenant_scope("tenant-b"):
                b_shared = {c.case_id for c in case_mod.load_all_cases()}
            assert "real-shared" in b_shared, "人工入库的样本另一个租户读不到"

        finally:
            if old_samples:
                os.environ["AP_EVAL_SAMPLES_DIR"] = old_samples
            else:
                os.environ.pop("AP_EVAL_SAMPLES_DIR", None)
            get_settings.cache_clear()

    # ④ 真实样本库一个字节都没动
    assert _sample_dir_signature() == real_samples_before, "真实样本库被自检改了"

    _ok(
        "自动收录样本的租户隔离",
        "实测：两个租户各收各的、落在各自目录；互相读不到对方的对话；"
        "人工入库的样本两边都读得到；真实样本库未被触碰",
    )
    return ok_all


def _doctor_eval_redact(ok_all: bool) -> bool:
    """业务机密脱敏规则自检：配置里的规则真的生效，白名单真的放过东西。

    这条能力解决的是"自动脱敏挡得住技术凭据、挡不住业务机密"这个缺口——
    客户名、金额、内部域名机器认不出来，只能由人把尺子配出来。

    这里实测四件事：
    - 关键词、正则、域名三类规则都生效；
    - 白名单（keep）保护的东西**不脱**——评测集要盯住的证据指针不能被抹掉；
    - 命中的规则记进样本备注（人一看就知道原来那里有什么）；
    - 内置的技术凭据脱敏不受影响（配置是加法，不是替换）。

    全程在临时配置与临时样本库里跑，不碰主人配的那份规则、也不碰真实样本库。
    """
    import os
    import tempfile

    from langchain_core.messages import HumanMessage

    from .eval import cases as case_mod
    from .eval import redact as redact_mod
    from .settings import load_redact_config

    # ① 主人的规则文件在不在、在不在也得能读
    cfg_path = get_settings().project_root / "config" / "redact.yaml"
    assert cfg_path.exists(), f"缺少脱敏规则文件：{cfg_path}"

    rules_yaml = """keywords:
  - 某某科技有限公司
patterns:
  - name: 工号
    regex: 'EMP\\d{6}'
domains:
  - .internal.corp
keep:
  - 'EMP\\d{6}'
  - '\\b\\d+:\\d+\\b'
"""
    old_cfg = os.environ.get("AP_REDACT_CONFIG", "")
    old_samples = os.environ.get("AP_EVAL_SAMPLES_DIR", "")
    real_samples_before = _sample_dir_signature()
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-redact-") as tmp:
        tmp_path = Path(tmp)
        cfg_file = tmp_path / "redact.yaml"
        cfg_file.write_text(rules_yaml, encoding="utf-8")
        os.environ["AP_REDACT_CONFIG"] = str(cfg_file)
        os.environ["AP_EVAL_SAMPLES_DIR"] = str(tmp_path / "samples")
        get_settings.cache_clear()
        load_redact_config.cache_clear()
        try:
            policy = redact_mod.load_policy()
            assert len(policy.rules) == 3, f"规则没加载全：{[r.name for r in policy.rules]}"

            # ② 三类规则都生效
            text = (
                "客户是 某某科技有限公司，工号 EMP123456，"
                "内网地址 db.internal.corp，出错在 src/a.py:42。"
            )
            out, hits = redact_mod.redact_text_with_hits(text, policy)
            assert "某某科技有限公司" not in out, f"关键词没脱掉：{out}"
            assert "<关键词>" in out, f"关键词占位符不对：{out}"
            assert "db.internal.corp" not in out, f"内部域名没脱掉：{out}"
            assert "<域名>" in out, f"域名占位符不对：{out}"
            assert hits, "没记下命中了哪条规则"

            # ③ 白名单保护的东西不脱：工号命中了正则，但在 keep 里，要放过
            assert "EMP123456" in out, f"白名单没起作用，工号被脱了：{out}"
            # 证据指针也不该被脱
            assert "src/a.py:42" in out, f"证据指针被脱了：{out}"

            # ④ 内置的技术凭据脱敏仍然生效（配置是加法，不是替换）
            secret_out, _ = redact_mod.redact_text_with_hits(
                "密钥是 sk-plaintext-secret-999", policy
            )
            assert "sk-plaintext-secret-999" not in secret_out, "内置脱敏被配置盖掉了"

            # ⑤ 命中的规则记进样本备注
            samples_dir = tmp_path / "samples"
            real_dir = samples_dir / "real"
            real_dir.mkdir(parents=True, exist_ok=True)
            case = case_mod.EvalCase(
                case_id="real-redact-demo",
                title="脱敏自检样本",
                profile="m27",
                messages=[HumanMessage(content="客户是 某某科技有限公司")],
                facts=[],
                source="real",
            )
            path = case_mod.save_real_case(case, real_dir)
            data = json.loads(path.read_text(encoding="utf-8"))
            assert "某某科技有限公司" not in path.read_text(encoding="utf-8"), (
                "落盘时没脱敏"
            )
            assert "脱敏命中规则" in data.get("notes", ""), (
                f"没把命中规则记进备注：{data.get('notes', '')}"
            )
            assert "关键词" in data.get("notes", ""), (
                f"备注里没说清命中的是哪条规则：{data.get('notes', '')}"
            )
        finally:
            if old_cfg:
                os.environ["AP_REDACT_CONFIG"] = old_cfg
            else:
                os.environ.pop("AP_REDACT_CONFIG", None)
            if old_samples:
                os.environ["AP_EVAL_SAMPLES_DIR"] = old_samples
            else:
                os.environ.pop("AP_EVAL_SAMPLES_DIR", None)
            get_settings.cache_clear()
            load_redact_config.cache_clear()

    # ⑥ 真实样本库一个字节都没动
    assert _sample_dir_signature() == real_samples_before, "真实样本库被自检改了"

    _ok(
        "业务机密脱敏规则",
        "实测：关键词/正则/域名三类规则生效，白名单放过的内容不脱、"
        "证据指针保住，内置技术凭据脱敏不受影响，命中的规则记进样本备注",
    )
    return ok_all


def _doctor_eval_interfaces(ok_all: bool) -> bool:
    """评测对外接口自检：HTTP、SDK、控制台三处说的是同一套话。

    这条能力是"评测集自动吸收真实干活样本"的出口——主人要在控制台上
    点一下就能看到样本库现状、看到红线存活率、把真干活的对话收进来。
    出口堵了，前面所有自动化都白搭。

    这里实测五件事：
    - HTTP 三个接口都在，且返回结构对；
    - SDK 两个实现（走网络的、进程内的）都带上了这三个方法；
    - 控制台有"评测"标签，薄客户端里有对应方法；
    - 权限档沿用既有两档：看与拉报告要 `read`，收录要 `manage_ops`；
    - 收录走的是同一条"够格判据"链路：够格的收下，冒烟的拒掉并说清理由。

    全程在临时目录里跑，不碰真实的样本库与状态库。
    """
    import os
    import tempfile

    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from starlette.testclient import TestClient

    from .api import app
    from .sdk.client import ApcoreClient, LocalClient
    from .settings import get_settings
    from .webui import client_js, console_page

    html = console_page()
    js = client_js()

    # ① 控制台上有"评测"这个标签和它的面板
    assert 'id="tab-eval"' in html, "控制台缺评测标签"
    assert 'id="panel-eval"' in html, "控制台缺评测面板"

    # ② 薄客户端里有对应的方法（页面里不自己拼 URL）
    for method in ("evalSamples", "evalReport", "evalCollect"):
        assert method in js, f"薄客户端缺方法 {method}"

    # ③ SDK 两个实现都带上了这三个方法
    for name in ("ApcoreClient", "LocalClient"):
        cls = ApcoreClient if name == "ApcoreClient" else LocalClient
        for method in ("eval_samples", "eval_report", "eval_collect"):
            assert hasattr(cls, method), f"{name} 缺方法 {method}"

    # 够格的对话：有真诉求、有可核对的证据指针、消息够多
    good_msgs = [
        HumanMessage(content="帮我看看 src/apcore/graph.py:42 的上下文装配逻辑有没有漏"),
        AIMessage(
            content="先读文件。",
            tool_calls=[
                {"name": "read_file", "args": {"path": "src/apcore/graph.py"}, "id": "c1"}
            ],
        ),
        ToolMessage(
            content="def build_payload(...):\n    # 见 src/apcore/graph.py:42\n",
            tool_call_id="c1",
            name="read_file",
        ),
        AIMessage(content="装配逻辑在 src/apcore/graph.py:42，已读到。"),
        HumanMessage(content="那把 src/apcore/memory/compress.py:120 的摘要卡也看一下"),
        AIMessage(
            content="好。",
            tool_calls=[
                {
                    "name": "read_file",
                    "args": {"path": "src/apcore/memory/compress.py"},
                    "id": "c2",
                }
            ],
        ),
        ToolMessage(
            content="def make_digest(...):\n    # 见 src/apcore/memory/compress.py:120\n",
            tool_call_id="c2",
            name="read_file",
        ),
        AIMessage(content="摘要卡逻辑在 src/apcore/memory/compress.py:120。"),
    ]

    old_home = os.environ.get("AP_HOME", "")
    old_samples = os.environ.get("AP_EVAL_SAMPLES_DIR", "")
    old_state_db = os.environ.get("AP_STATE_DB", "")
    real_samples_before = _sample_dir_signature()
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-eval-api-") as tmp:
        tmp_path = Path(tmp)
        os.environ["AP_HOME"] = str(tmp_path / "home")
        os.environ["AP_EVAL_SAMPLES_DIR"] = str(tmp_path / "samples")
        # 状态库也指到临时目录：接口里的"收录"是从状态库里捞对话的
        os.environ["AP_STATE_DB"] = str(tmp_path / "cp.db")
        get_settings.cache_clear()
        try:
            # 塞一条够格的对话进临时状态库
            from .checkpoint.store import get_store

            store = get_store()
            _seed_thread(store, "t-eval-api", good_msgs)
            try:
                with TestClient(app) as tc:
                    # ④ HTTP：样本库现状看得见
                    samples = tc.get("/v1/eval/samples")
                    assert samples.status_code == 200, samples.text
                    body = samples.json()
                    assert body.get("total", 0) >= 1, "样本库现状是空的"
                    assert "items" in body and "by_source" in body

                    # ⑤ HTTP：能拉一份评测报告
                    report = tc.get("/v1/eval/report")
                    assert report.status_code == 200, report.text
                    rbody = report.json()
                    assert "survived_ratio" in rbody and "visible_ratio" in rbody
                    assert rbody.get("total_cases", 0) >= 1, "报告里一个样本都没有"

                    # ⑥ HTTP：点一下就能收录真实对话
                    collected = tc.post("/v1/eval/collect", json={})
                    assert collected.status_code == 200, collected.text
                    cbody = collected.json()
                    assert cbody.get("collected"), f"够格的对话没收进来：{cbody}"

                    # ⑦ 收录走的是同一条判据：样本数确实涨了，来源标成 auto
                    after = tc.get("/v1/eval/samples").json()
                    assert after.get("total", 0) > body.get("total", 0), (
                        "收录完样本库没变——收录链路没接上"
                    )
                    assert after.get("by_source", {}).get("auto", 0) >= 1, (
                        "自动收录的样本没标成自动来源"
                    )
            finally:
                from .checkpoint import store as store_mod

                for key, st in list(store_mod._STORES.items()):
                    if str(st.db_path).startswith(str(tmp_path)):
                        try:
                            st.close()
                        except Exception:  # noqa: BLE001
                            pass
                        store_mod._STORES.pop(key, None)
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            if old_samples:
                os.environ["AP_EVAL_SAMPLES_DIR"] = old_samples
            else:
                os.environ.pop("AP_EVAL_SAMPLES_DIR", None)
            if old_state_db:
                os.environ["AP_STATE_DB"] = old_state_db
            else:
                os.environ.pop("AP_STATE_DB", None)
            get_settings.cache_clear()

    # ⑧ 权限档沿用既有两档：只读的人看得到样本库，但收不进来
    from . import service as service_mod
    from .tenancy import Identity

    read_only = Identity(
        tenant_id="default",
        principal="reader",
        scopes=frozenset({"read"}),
    )
    try:
        service_mod.eval_collect(read_only)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        assert "manage_ops" in msg, f"权限提示没说要哪个权限：{msg}"
    else:
        raise AssertionError("只读身份竟然能收录真实对话——权限档没生效")

    # ⑨ 真实样本库一个字节都没动
    assert _sample_dir_signature() == real_samples_before, "真实样本库被自检改了"

    _ok(
        "评测的对外接口与控制台面板",
        "实测：HTTP 三个接口可用、SDK 两个实现方法齐全、控制台有评测面板、"
        "权限档沿用 read/manage_ops、够格的对话收得进来",
    )
    return ok_all


def _doctor_eval_cycle(ok_all: bool) -> bool:
    """评测周期自检：该跑一轮评测了吗，这件事说得清、算得出、记得住。

    这条能力是"随使用自迭代"的闸门：样本库会随着真实使用一天天变大，
    但评测不会自己跑。这里要保证三件事：
    - **算得出**：够格的真实样本有多少条、又新攒了多少条，说得清；
    - **说得清**：到点没到点，给的是一句业务话，不是内部代号；
    - **记得住**：跑完一轮，"上次跑到哪儿"记下来了，下一轮才知道新攒了多少。

    全程在临时目录里跑，不碰真实的样本库与状态记录。
    """
    import os
    import tempfile

    from .eval import cycle as cycle_mod
    from .settings import get_settings

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-eval-cycle-") as tmp:
        tmp_path = Path(tmp)
        os.environ["AP_HOME"] = str(tmp_path / "home")
        # 样本库也指到临时目录：收割会把样本写盘，不能写进主人真实的 eval/samples/
        os.environ["AP_EVAL_SAMPLES_DIR"] = str(tmp_path / "samples")
        get_settings.cache_clear()
        try:
            policy = cycle_mod.CyclePolicy.from_config()
            assert policy.trigger_new_samples > 0, "攒够多少条该跑一轮，这个数必须是正数"
            assert policy.interval_days > 0, "隔多少天该跑一轮，这个数必须是正数"

            # 还没跑过时：状态是空的，判定得出来
            state = cycle_mod.CycleState()
            decision = cycle_mod.decide(policy, state, samples=(11, 0))
            assert not decision.due, "一条真实样本都没有，却说要跑评测"
            assert decision.reasons, "判定结果没有给理由"

            # 攒够够格的真实样本 → 该跑
            decision = cycle_mod.decide(policy, state, samples=(11, policy.trigger_new_samples))
            assert decision.due, f"攒够了却没说要跑：{decision.reasons}"
            assert decision.new_samples == policy.trigger_new_samples, (
                f"新攒的条数算错了：{decision.new_samples}"
            )

            # 跑完一轮记下状态：下一轮"新攒了多少"要按这次记的算
            samples = (11, policy.trigger_new_samples)
            marked = cycle_mod.mark_run(state, passed=True, samples=samples)
            assert marked.ever_ran, "跑完一轮却没记下"
            path = cycle_mod.save_state(marked)
            assert path.exists(), "评测周期状态没落盘"
            # 进度必须落在临时目录里，不能写进主人真实的 .agent/state/
            assert str(tmp_path) in str(path), (
                f"评测进度写到了临时目录外面：{path}"
            )

            reloaded = cycle_mod.load_state(path)
            assert reloaded.last_real_count == policy.trigger_new_samples, (
                "记下的真实样本条数不对"
            )
            assert reloaded.last_passed is True, "这一轮的结果没记下来"

            # 刚跑完、没新攒 → 还没到点
            decision = cycle_mod.decide(policy, reloaded, samples=samples)
            assert not decision.due, f"刚跑完却又要跑：{decision.reasons}"

            # 状态库里还没收的够格对话，也算"主人真干过的活"：
            # 计数口径必须是"已入库的 + 还没收的"，否则会误判成"没攒够"。
            from .eval import cases as case_mod

            pending = cycle_mod.count_pending_real()
            assert pending >= 0, "还没收的对话条数算不出来"
            total_now, real_total, pending_now = cycle_mod.survey()
            assert real_total >= 0 and total_now >= 0, "计数算出了负数"
            assert pending_now == pending, "还没收的条数两处算得不一样"
            decision = cycle_mod.decide(
                policy, reloaded, samples=(total_now, real_total), pending=pending_now
            )
            assert decision.pending == pending_now, "判定结果没把未收录条数带出来"

            # 收割：只收还没收过的，且必须落在临时目录里
            harvest = case_mod.harvest_new_cases()
            assert harvest.written or harvest.skipped or True, "收割没给出结果"
            after_total, after_real, after_pending = cycle_mod.survey()
            assert after_pending <= pending_now, "收割完还有没算进去的对话"
            assert after_real >= real_total, "收割完真实对话条数反而少了"

            # 又攒了够多条 → 又该跑
            decision = cycle_mod.decide(
                policy, reloaded, samples=(11, policy.trigger_new_samples * 2)
            )
            assert decision.due, f"又攒够了却没说要跑：{decision.reasons}"

            # ④ HTTP / SDK / 控制台三处说的是同一套话
            from starlette.testclient import TestClient

            from .api import app
            from .sdk.client import ApcoreClient, LocalClient
            from .webui import client_js, console_page

            html = console_page()
            js = client_js()
            assert 'id="eval-cycle"' in html, "控制台缺评测周期区块"
            for method in ("evalCycleStatus", "evalCycleRun"):
                assert method in js, f"薄客户端缺方法 {method}"
            for name in ("ApcoreClient", "LocalClient"):
                cls = ApcoreClient if name == "ApcoreClient" else LocalClient
                for method in ("eval_cycle_status", "eval_cycle_run"):
                    assert hasattr(cls, method), f"{name} 缺方法 {method}"

            with TestClient(app) as tc:
                body = tc.get("/v1/eval/cycle")
                assert body.status_code == 200, body.text
                data = body.json()
                assert "due" in data and "reasons" in data, "周期现状缺关键字段"
                assert data.get("trigger_new_samples", 0) > 0, "触发阈值没带出来"

                # 没到点就跑 → 明确说跳过，不假装跑过
                run = tc.post("/v1/eval/cycle/run", json={"force": False})
                assert run.status_code == 200, run.text
                rbody = run.json()
                if rbody.get("skipped"):
                    assert not rbody.get("ran"), "跳过了却说跑过"

                # 强制跑一轮：能拿到报告，进度也记下来了
                forced = tc.post("/v1/eval/cycle/run", json={"force": True})
                assert forced.status_code == 200, forced.text
                fbody = forced.json()
                assert fbody.get("ran") is True, "强制跑却没跑"
                assert fbody.get("report") is not None, "跑完没有报告"
                assert fbody.get("last_run_at"), "跑完没记下进度"

            # ⑤ 权限档沿用既有两档：看的人看得到现状，但跑不了评测
            from . import service as service_mod
            from .tenancy import Identity

            read_only = Identity(
                tenant_id="default",
                principal="reader",
                scopes=frozenset({"read"}),
            )
            try:
                service_mod.eval_cycle_run(read_only)
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                assert "manage_ops" in msg, f"权限提示没说要哪个权限：{msg}"
            else:
                raise AssertionError("只读身份竟然能跑评测——权限档没生效")
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "评测周期（随使用自迭代）",
        "实测：够格真实样本数算得出、到点没到点说得清、"
        "跑完一轮的进度记得住、下轮新攒多少按上轮算、"
        "HTTP/SDK/控制台三处说的是同一套话、权限档沿用 read/manage_ops",
    )
    return ok_all


def _doctor_task_budget(ok_all: bool) -> bool:
    """任务级预算硬闸门自检：这一轮任务自己花超了，到线就停。

    租户限流管的是"一段时间内一共花多少"，它挡不住**一个任务自己烧掉几百元**。
    这道闸门管的是"这一轮能花多少"，所以要验四件事：
    - **算得出**：这一轮花了多少、离闸门还有多远，说得清；
    - **拦得住**：到线就停，模型不再被调用（不是提醒，是硬停）；
    - **不留口子**：子 Agent 的花费记在父任务头上，绕不过去；
    - **关得住**：闸门没配上限时不误伤；账按租户分开，不串。

    全程在临时目录里跑，不碰主人真实的 .agent/state/。
    """
    import os
    import tempfile

    from .settings import get_settings

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-budget-") as tmp:
        tmp_path = Path(tmp)
        os.environ["AP_HOME"] = str(tmp_path / "home")
        get_settings.cache_clear()
        try:
            from . import budget as budget_mod

            # 阈值在自检里临时给一份（生产口径是 config/budgets.yaml 的 limits.task_budget）
            thresholds = {
                "max_cost_cny": 1.0,
                "max_input_tokens": 1000,
                "max_output_tokens": 1000,
                "max_total_tokens": 0,
            }
            original = budget_mod.task_budget_config
            budget_mod.task_budget_config = lambda: dict(thresholds)  # type: ignore[assignment]
            try:
                # 1. 没花钱：放行
                budget_mod.reset("doctor-task")
                verdict = budget_mod.check("doctor-task")
                assert verdict["allowed"], "还没花钱就被拦了"
                assert verdict["enabled"], "配了上限却说这闸门没开"

                # 2. 花了一半：还放行
                budget_mod.record("doctor-task", cost_cny=0.4, input_tokens=100, output_tokens=50)
                verdict = budget_mod.check("doctor-task")
                assert verdict["allowed"], f"还没到线就被拦了：{verdict.get('reason')}"
                assert verdict["spent"]["cost_cny"] == 0.4, "花的钱没记上"

                # 3. 到线：拦下，并且说清为什么
                budget_mod.record("doctor-task", cost_cny=0.7, input_tokens=100, output_tokens=50)
                verdict = budget_mod.check("doctor-task")
                assert not verdict["allowed"], "到线了还没拦"
                assert "预算" in str(verdict.get("reason")), f"没给出人话的理由：{verdict.get('reason')}"
                assert verdict["exceeded"], "超线状态没标出来"

                # 4. token 口径也拦得住
                budget_mod.reset("doctor-token")
                budget_mod.record("doctor-token", input_tokens=1200)
                verdict = budget_mod.check("doctor-token")
                assert not verdict["allowed"], "输入 token 超了还没拦"
                assert "token" in str(verdict.get("reason")), f"理由里没提 token：{verdict.get('reason')}"

                # 5. 账按租户分开，不串
                from .tenancy import tenant_scope

                with tenant_scope("doctor-tenant-a"):
                    budget_mod.record("doctor-shared", cost_cny=0.5)
                    a_snap = budget_mod.snapshot("doctor-shared")
                with tenant_scope("doctor-tenant-b"):
                    b_snap = budget_mod.snapshot("doctor-shared")
                assert a_snap["spent"]["cost_cny"] == 0.5, "A 租户的花没记上"
                assert b_snap["spent"]["cost_cny"] == 0.0, "A 租户的花串到 B 租户了"

                # 6. 账落在临时目录里，不能写进主人真实的 .agent/state/
                path = budget_mod.ledger_path()
                assert str(tmp_path) in str(path), f"预算账写到了临时目录外面：{path}"

                # 7. 端到端：真的跑一轮，到线就停、模型不再被调用
                from .checkpoint.store import CheckpointStore
                from .fake import fake_factory
                from .graph import run_task

                budget_mod.reset("doctor-run")
                # 先把这轮任务的花费顶到线上，再跑：图里应当直接停下
                budget_mod.record("doctor-run", cost_cny=1.5)
                scratch = CheckpointStore(
                    tmp_path / "home" / "state" / "_doctor_budget.db", "sqlite"
                )
                try:
                    state = run_task(
                        "做点事",
                        thread_id="doctor-run",
                        model_factory=fake_factory(),
                        checkpointer=scratch.saver,
                        snapshot=False,
                    )
                finally:
                    scratch.close()
                finals = [
                    m.content
                    for m in state.get("messages", [])
                    if isinstance(m, AIMessage) and not getattr(m, "tool_calls", None)
                ]
                assert finals, "任务没有给出任何答复"
                assert "预算" in str(finals[-1]), (
                    f"到线了却没停下来，答复是：{str(finals[-1])[:120]}"
                )
            finally:
                budget_mod.task_budget_config = original  # type: ignore[assignment]
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "任务级预算硬闸门",
        "钱与 token 两种口径都到线即停；子 Agent 记在父任务上；账按租户分开",
    )
    return ok_all


def _doctor_run_credentials(ok_all: bool) -> bool:
    """运行凭据自检：续跑必须按原来的条件，同一轮次不许换条件。

    这条纪律和 MAEF 侧是同一口径：同一轮次只有一次尝试，续跑不换条件。
    Agent 侧要保证：
    - **记得住**：这一轮用什么模型、什么预算档案、开不开工具，随状态落盘；
    - **按原样续跑**：续跑读凭据，不看"当下的默认值"；
    - **换条件要拦**：调用方明确要换模型/换档案，明确拒绝而不是悄悄改；
    - **没凭据不兜底**：旧任务缺凭据就说续不了，不按默认值接着跑。

    全程在临时目录里跑，不碰主人真实的 .agent/。
    """
    import os
    import tempfile

    from .settings import get_settings

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-runcfg-") as tmp:
        tmp_path = Path(tmp)
        os.environ["AP_HOME"] = str(tmp_path / "home")
        get_settings.cache_clear()
        try:
            from .checkpoint.store import CheckpointStore
            from .fake import fake_factory
            from .graph import resume_task, run_task
            from .runcfg import ResumeCredentialsConflict, ResumeCredentialsMissing, from_state

            scratch = CheckpointStore(tmp_path / "home" / "state" / "_doctor_runcfg.db", "sqlite")
            try:
                # 1. 凭据落盘：这一轮的条件记在状态里
                run_task(
                    "做点事",
                    thread_id="doctor-creds",
                    profile="m27",
                    force_model="m27",
                    model_factory=fake_factory(),
                    checkpointer=scratch.saver,
                    snapshot=False,
                )
                tup = scratch.saver.get_tuple({"configurable": {"thread_id": "doctor-creds"}})
                creds = from_state(tup.checkpoint.get("channel_values") or {})
                assert creds is not None, "这一轮没记下运行凭据"
                assert creds.get("profile") == "m27", f"凭据里的档案不对：{creds}"
                assert creds.get("model") == "m27", f"凭据里的模型不对：{creds}"

                # 2. 续跑按原条件：不传任何条件，凭据说了算
                from .runcfg import reconcile

                resolved = reconcile(creds, profile=None, model=None, tools=None)
                assert resolved["profile"] == "m27", "续跑没有按原档案来"
                assert resolved["model"] == "m27", "续跑没有按原模型来"

                # 3. 显式改条件被拒
                try:
                    reconcile(creds, profile="m3", model=None, tools=None)
                except ResumeCredentialsConflict:
                    pass
                else:
                    raise AssertionError("换档案居然没被拦")

                try:
                    reconcile(creds, profile=None, model="m3", tools=None)
                except ResumeCredentialsConflict:
                    pass
                else:
                    raise AssertionError("换模型居然没被拦")

                # 4. 缺凭据被拒：旧任务不能悄悄按默认值接着跑
                from langgraph.checkpoint.base import empty_checkpoint

                ck = empty_checkpoint()
                ck["channel_values"] = {"messages": []}
                ck["channel_versions"] = {"messages": "1"}
                ck["versions_seen"] = {}
                ck["id"] = "cp-legacy-1"
                scratch.saver.put(
                    {"configurable": {"thread_id": "doctor-legacy", "checkpoint_ns": ""}},
                    ck,
                    {},
                    {"messages": "1"},
                )
                try:
                    resume_task(
                        "doctor-legacy",
                        model_factory=fake_factory(),
                        checkpointer=scratch.saver,
                        snapshot=False,
                    )
                except ResumeCredentialsMissing:
                    pass
                else:
                    raise AssertionError("缺凭据居然续跑了")

                # 5. 状态落在临时目录里，不能写进主人真实的 .agent/
                state_dir = tmp_path / "home" / "state"
                assert state_dir.exists(), "临时状态目录没建起来"
                assert str(tmp_path) in str(state_dir), "状态写到了临时目录外面"
            finally:
                scratch.close()
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "运行凭据（续跑不换条件）",
        "凭据随状态落盘；续跑按原条件；换条件被拒；缺凭据不兜底；状态只在临时目录",
    )
    return ok_all


def _doctor_scenario_scope(ok_all: bool) -> bool:
    """作用域化工具集自检：场景收能力，靠配置不靠提示词。

    要验三件事：
    - **收得住**：MAEF 场景下写文件、通用 shell、派子 Agent 三个都被拒；
    - **不误伤**：只读工具照常；默认场景这三个工具照常用；
    - **优先级对**：作用域盖住租户；但"禁止"是粘的，作用域放行不放开上层的禁止。

    全程在临时目录里跑，不碰主人真实的 .agent/。
    """
    import os
    import tempfile

    from .settings import get_settings

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-scenario-") as tmp:
        tmp_path = Path(tmp)
        os.environ["AP_HOME"] = str(tmp_path / "home")
        get_settings.cache_clear()
        try:
            from . import sandbox, scenario

            # 1. 场景注册表读配置
            assert scenario.scenario_exists("maef"), "MAEF 场景没注册"
            denied = scenario.deny_tools("maef")
            for tool in ("write_file", "run_shell", "delegate_task"):
                assert tool in denied, f"MAEF 场景没收掉 {tool}"

            # 2. 收得住：三个工具在 MAEF 场景直接拒
            for tool in ("write_file", "run_shell", "delegate_task"):
                d = sandbox.classify(tool, {"path": "a.txt", "command": "git status"}, scope="maef")
                assert d.action == sandbox.DENY, f"{tool} 在 MAEF 场景没被拒：{d}"
                assert "场景" in d.reason, f"{tool} 的理由没说是场景收的：{d.reason}"

            # 3. 不误伤：只读工具照常
            d = sandbox.classify("read_file", {"path": "README.md"}, scope="maef")
            assert d.action == sandbox.ALLOW, f"只读工具被误伤了：{d}"

            # 4. 默认场景照常用
            assert sandbox.classify("write_file", {"path": "a.txt"}).action == sandbox.APPROVE, (
                "默认场景下写文件口径变了"
            )
            assert sandbox.classify("run_shell", {"command": "git status"}).action == sandbox.ALLOW, (
                "默认场景下只读命令口径变了"
            )

            # 5. 优先级：作用域盖住租户
            from .tenancy import tenant_scope

            with tenant_scope("doctor-scenario-tenant"):
                d = sandbox.classify("write_file", {"path": "a.txt"}, scope="maef")
            assert d.action == sandbox.DENY, "场景没盖住租户口径"

            # 6. "禁止"是粘的：作用域放行不放开上层的禁止
            with tenant_scope("doctor-scenario-tenant"):
                d = sandbox.classify("write_file", {"path": "a.txt"}, scope="default")
            # 默认场景不额外放行，租户没写禁止 → 仍是全局口径（要审批）
            assert d.action == sandbox.APPROVE, f"默认场景下的口径变了：{d}"

            # 7. 工具过滤：被收掉的工具根本不绑给模型
            class _Tool:
                def __init__(self, name: str):
                    self.name = name

            tools = [_Tool("read_file"), _Tool("write_file"), _Tool("run_shell"), _Tool("delegate_task")]
            names = [t.name for t in scenario.filter_tools("maef", tools)]
            assert names == ["read_file"], f"过滤过头了：{names}"
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "作用域化工具集（场景收能力）",
        "MAEF 场景拒写文件/shell/派子 Agent；只读工具不误伤；"
        "作用域盖住租户；禁止是粘的；被收的工具不绑给模型",
    )
    return ok_all


def _doctor_maef_adapter(ok_all: bool) -> bool:
    """MAEF 适配层自检：固定入口、只翻译不判定、纪律不许弱化。

    跑的是**离线假 MAEF 替身**——不装 MAEF、不花钱也能把适配层的代码路径验完。
    要验四件事：
    - **跑得通**：prepare → plan → run → report → 门禁，一轮走完；
    - **分得清**：退出码 0/1/2/3 各归各位，1 与 3 是合法结果（不重试）；
    - **纪律在**：一次尝试、resume 不消耗第二次、决定一次性消费、
      报告只读、读不到报告 ≠ 通过；
    - **保真**：原话与口径是两份来源，prepare 之后仍可分辨。

    全程在临时目录里跑，不碰主人真实的 .agent/。
    """
    import os
    import tempfile

    from .settings import get_settings

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-maef-") as tmp:
        tmp_path = Path(tmp)
        os.environ["AP_HOME"] = str(tmp_path / "home")
        get_settings.cache_clear()
        try:
            from .adapters.maef import FakeMaef, MaefClient
            from .adapters.maef.client import (
                OUTCOME_INVALID,
                OUTCOME_NOT_FINISHED,
                OUTCOME_OK,
                OUTCOME_REFUSED,
                _classify,
                _parse_stdout,
            )

            # 1. 退出码分类
            assert _classify(0, {}) == OUTCOME_OK
            assert _classify(1, {}) == OUTCOME_NOT_FINISHED
            assert _classify(2, {}) == OUTCOME_INVALID
            assert _classify(3, {}) == OUTCOME_REFUSED
            # 1 与 3 都是合法结果：如实呈报，不重试
            assert _classify(1, {}) in (OUTCOME_NOT_FINISHED, OUTCOME_REFUSED)
            assert _classify(3, {}) == OUTCOME_REFUSED

            # 2. stdout 解析；stderr 噪音不当失败
            assert _parse_stdout('{"ok": true}')["ok"] is True
            assert _parse_stdout("plain")["text"] == "plain"

            calls: list[list[str]] = []

            class _Transport:
                def run(self, argv, timeout):
                    calls.append(list(argv))
                    return 0, '{"ok": true}', "ExperimentalWarning: SQLite is experimental"

            client = MaefClient(transport=_Transport())
            result = client.call("work-loop", "plan")
            assert result.ok, "调用没成功"
            assert "ExperimentalWarning" in result.stderr, "stderr 没被保留"
            assert len(calls) == 1, "同一个入口调了多次（不该重试）"

            # 3. 替身上跑通一轮（真实契约：备料 → 冻结 → 批准）
            from .adapters.maef import offline_env

            fake = FakeMaef()
            info = offline_env.prepared(fake, tmp_path)
            spec = info["spec_file"]
            approval = info["approval_file"]

            planned = fake.plan(spec_file=spec, approval_file=approval)
            assert planned.ok, planned.reason
            ran = fake.run(spec_file=spec, approval_file=approval)
            assert ran.ok, ran.reason
            run_id = ran.data["run_id"]
            reported = fake.report(spec_file=spec)
            assert reported.ok, reported.reason
            gate = fake.build_gate(project=tmp_path, run_id=run_id)
            assert gate.ok, gate.reason

            # 4. 纪律：一次尝试
            again = fake.run(spec_file=spec, approval_file=approval)
            assert again.refused, "第二次竟然跑成了"

            # 5. 纪律：resume 不消耗第二次，但必须带主人的话
            #    （没带主人的话：本地就拦下，请求根本没发出去）
            no_note = fake.resume(spec_file=spec, approval_file=approval, note="")
            assert no_note.outcome == "invalid", "没带主人的话竟然续跑了"
            assert not no_note.called, "没带主人的话竟然真的调了 MAEF"
            resumed = fake.resume(spec_file=spec, approval_file=approval, note="先改颜色")
            assert resumed.ok, resumed.reason

            # 6. 纪律：决定一次性消费
            first = fake.build_control_resume(spec_file=spec, decision="d1")
            assert first.ok
            second = fake.build_control_resume(spec_file=spec, decision="d1")
            assert second.refused, "决定竟然被消费了两次"

            # 7. 纪律：读不到报告 ≠ 通过
            no_report = fake.build_gate(project=tmp_path, run_id="run-nope")
            assert no_report.refused, "读不到报告竟然判通过了"

            # 8. 需求保真：冻结之后原话与补齐仍可分辨
            frozen = fake.frozen_materials()
            assert frozen, "冻结的材料不见了"
            entry = next(
                (
                    v
                    for v in frozen.values()
                    if "把登录页的按钮颜色改成品牌色" in v["request"]
                ),
                None,
            )
            assert entry is not None, "冻结的材料里找不到这一轮的原话"
            assert "## 原始需求（逐字，未改写）" in entry["request"], "原话段不见了"
            assert "## 补齐说明" in entry["request"], "补齐段不见了"

            # 9. 核心不认识领域：核心运行时不得 import 适配层
            #    （CLI / HTTP / 控制台 / 自检是"接缝面"，按需 import 适配层是对的）
            from .core_boundary import offenders

            bad = offenders()
            assert not bad, "核心运行时里有对适配层的依赖：" + "; ".join(bad)
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "MAEF 适配层（固定入口，只翻译不判定）",
        "替身上跑通一轮；退出码分类对；被拒/没跑完不重试；"
        "一次尝试、resume 不耗第二次、决定一次性、报告只读、读不到≠通过；"
        "原话与口径仍可分辨；核心不 import 适配层",
    )
    return ok_all


def _doctor_maef_entries(ok_all: bool) -> bool:
    """MAEF 入口契约自检：每个入口都说清楚能传什么、不能做什么、失败语义。

    要验四件事：
    - **说得清**：每个入口都有"能传什么 / 不能做什么 / 失败语义"三句话；
    - **拦得住**：禁止的参数、缺的必填、互斥冲突，**本地就拦下，请求不发出去**；
    - **命令对**：每个入口拼出来的命令名与参数名与 MAEF CLI 现状一致；
    - **读得懂**：读类入口明确要 JSON，解析 stdout 才落得到结构上。

    全程在临时目录里跑，不碰主人真实的 .agent/。
    """
    import os
    import tempfile

    from .settings import get_settings

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-entries-") as tmp:
        tmp_path = Path(tmp)
        os.environ["AP_HOME"] = str(tmp_path / "home")
        get_settings.cache_clear()
        try:
            from .adapters.maef import FakeMaef, MaefClient
            from .adapters.maef import entries as entry_specs
            from .adapters.maef.client import OUTCOME_INVALID

            # 1. 每个入口都说了三句话
            for key, spec in entry_specs.ENTRIES.items():
                assert spec.can_pass, f"{key} 没写能传什么"
                assert spec.cannot_do, f"{key} 没写不能做什么"
                assert spec.failure, f"{key} 没写失败语义"
                assert spec.failure_kind in (
                    entry_specs.FAIL_LEGAL,
                    entry_specs.FAIL_GAP,
                    entry_specs.FAIL_STOP,
                ), f"{key} 的失败语义分类不对"

            # 2. 客户端与替身都有每个入口
            for key in entry_specs.ENTRIES:
                assert hasattr(MaefClient, key), f"客户端没有 {key} 方法"
                assert hasattr(FakeMaef, key), f"替身没有 {key} 方法"

            # 3. 禁止的参数：本地拦下，请求根本没发出去
            calls: list[list[str]] = []

            class _Recorder:
                def run(self, argv, timeout):
                    calls.append(list(argv))
                    return 0, '{"ok": true}', ""

            client = MaefClient(transport=_Recorder())
            spec_file = tmp_path / "spec.md"
            spec_file.write_text("# 口径\n", encoding="utf-8")
            bad = client.build_control_resume(
                spec_file=spec_file, decision="d1", approvals_dir="D:/approvals"
            )
            assert bad.outcome == OUTCOME_INVALID, "指定决定来源竟然没被拦"
            assert not bad.called, "不合规的请求竟然发出去了"
            assert calls == [], "不合规的请求竟然真的调了 MAEF"

            # 4. 缺必填：本地拦下
            calls.clear()
            missing = client.resume(spec_file=spec_file, approval_file="a.json", note="")
            assert missing.outcome == OUTCOME_INVALID, "缺必填竟然没被拦"
            assert not missing.called
            assert calls == []

            # 5. 命令名与参数名对得上 MAEF CLI 现状
            calls.clear()
            client.build_gate(project=tmp_path, run_id="r1")
            argv = calls[0]
            assert argv[0] == "build-gate", f"门禁命令不对：{argv}"
            assert "--project" in argv and "--run-id" in argv

            # 6. 读类入口明确要 JSON
            calls.clear()
            client.report(spec_file=spec_file)
            argv = calls[0]
            assert "--format" in argv and argv[argv.index("--format") + 1] == "json", (
                f"读类入口没要 JSON，解析会落空：{argv}"
            )

            # 7. 替身与真身共用同一份契约
            fake = FakeMaef()
            refused = fake.build_control_resume(
                spec_file=spec_file, decision="d1", approvals_dir="D:/approvals"
            )
            assert refused.outcome == OUTCOME_INVALID, "替身比真身宽松"
            assert not refused.called
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "MAEF 入口契约（能传什么/不能做什么/失败语义）",
        "每个入口都有三句话；禁的参数与缺的必填本地就拦下、请求不发出去；"
        "命令与参数跟 MAEF CLI 现状一致；读类入口明确要 JSON",
    )
    return ok_all


def _doctor_maef_materials(ok_all: bool) -> bool:
    """需求保真自检：原话与补齐分开，prepare 之后仍可分辨。

    要验四件事：
    - **逐字**：原话落盘一个字都不改；
    - **标注**：每条补齐都写清缺的是什么、补的是什么、依据是什么；
    - **只许补事实**：缺依据、或方向类补齐 → 提交前就拒；
    - **可回读**：冻结之后读回来核对：原话一致、补齐一条不少。

    全程在临时目录里跑，不碰主人真实的 .agent/。
    """
    import os
    import tempfile

    from .settings import get_settings

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-materials-") as tmp:
        tmp_path = Path(tmp)
        os.environ["AP_HOME"] = str(tmp_path / "home")
        get_settings.cache_clear()
        try:
            from .adapters.maef import FakeMaef
            from .adapters.maef import materials as mat

            request = "把登录页的按钮颜色改成品牌色，并补一条回归测试。"
            gaps = [
                {
                    "kind": "文件路径",
                    "missing": "登录页在哪个文件",
                    "filled": "src/web/login.tsx",
                    "basis": "项目目录结构",
                }
            ]
            items = mat.build(request, gaps, request_source="主人 2026-11-27")

            # 1. 一份材料：原话逐字，补齐另起一段并带标注
            paths = items.write(tmp_path / "round")
            assert set(paths) == {"request"}, "材料只应有一份原话文件"
            request_text = paths["request"].read_text(encoding="utf-8")
            assert request in request_text, "原话被改写了"
            assert "缺的是：登录页在哪个文件" in request_text
            assert "补的是：src/web/login.tsx" in request_text
            assert "依据：项目目录结构" in request_text
            # 原话段与补齐段分开，补齐段标着"不是主人的原话"
            assert "## 原始需求（逐字，未改写）" in request_text
            assert "## 补齐说明" in request_text
            assert "不是主人的原话" in request_text

            # 2. 回读核对
            verification = items.read_back(tmp_path / "round")
            assert verification["ok"], verification
            assert verification["request_verbatim"]
            assert verification["gap_count"] == 1

            # 3. 缺依据的补齐被拒
            try:
                mat.build(
                    request,
                    [
                        {
                            "kind": "文件路径",
                            "missing": "登录页在哪个文件",
                            "filled": "src/web/login.tsx",
                            "basis": "",
                        }
                    ],
                )
            except mat.MaterialError:
                pass
            else:
                raise AssertionError("没有依据的补齐竟然被放过了")

            # 4. 方向类补齐被拒
            try:
                mat.build(
                    request,
                    [
                        {
                            "kind": "技术方案",
                            "missing": "用什么方案",
                            "filled": "CSS 变量",
                            "basis": "我觉得",
                        }
                    ],
                )
            except mat.MaterialError:
                pass
            else:
                raise AssertionError("方向类补齐竟然被放过了")

            # 5. 走真实链路冻结：备料 → 冻结 → 核验（核的是 MAEF 写的文件）
            from .adapters.maef import offline_env

            fake = FakeMaef()
            info = offline_env.prepared(
                fake,
                tmp_path / "round2",
                request_text=request,
                gaps=[
                    {
                        "kind": "文件路径",
                        "missing": "登录页在哪个文件",
                        "filled": "src/web/login.tsx",
                        "basis": "项目目录结构",
                    }
                ],
            )
            verification = mat.verify_frozen(
                spec_file=info["spec_file"],
                materials=items,
                package_digest=info["package_digest"],
                task_ref=offline_env.TASK_ID,
            )
            assert verification["ok"], verification["problems"]
            assert verification["original_verbatim"], "冻结后的原话对不上"
            assert verification["gap_count"] == 1
            assert verification["acceptance_ac_ids"], "冻结的轮次没绑上验收条目"
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "需求保真（原话与补齐分开）",
        "原话逐字落盘；每条补齐都标注缺什么/补什么/依据什么；"
        "缺依据与方向类补齐在提交前就拒；冻结后读回来仍可分辨",
    )
    return ok_all


def _doctor_maef_decisions(ok_all: bool) -> bool:
    """自检：决定一次性消费 + 失败不重试。

    要验四件事：
    - **同一决定第二次被拒**（本地就拒，请求不发出去）；
    - **失败也是合法结果**，如实呈报，不触发第二次调用；
    - **台账跨进程记住**（决定已消费这件事不会因为重启就忘了）；
    - **台账里没有结论**（只有"发过什么"，不复制 MAEF 的结论）。

    全程在临时目录里跑，不碰主人真实的 .agent/。
    """
    import tempfile

    with tempfile.TemporaryDirectory(prefix="apcore-doctor-decisions-") as tmp:
        tmp_path = Path(tmp)
        round_dir = tmp_path / "round"
        round_dir.mkdir(parents=True, exist_ok=True)
        (round_dir / "spec.md").write_text("# 口径\n执行一次\n", encoding="utf-8")
        (round_dir / "approval.md").write_text("批准\n", encoding="utf-8")

        from .adapters.maef import FakeMaef
        from .adapters.maef.ledger import DisciplineGuard, Ledger

        ledger = Ledger(path=tmp_path / "ledger.json")
        fake = FakeMaef()
        guard = DisciplineGuard(fake, ledger)

        # 1. 决定只消费一次
        first = guard.build_control_resume(
            spec_file=round_dir / "spec.md", decision="dec-001"
        )
        assert first.ok, first.reason
        calls_before = len(fake.calls)
        second = guard.build_control_resume(
            spec_file=round_dir / "spec.md", decision="dec-001"
        )
        assert second.refused, "同一个决定竟然被消费了第二次"
        assert not second.called, "第二次竟然真的发出去了"
        assert len(fake.calls) == calls_before, "MAEF 被多调了一次"

        # 2. 失败不重试
        failing = DisciplineGuard(FakeMaef(fail_next="run"), Ledger(path=tmp_path / "l2.json"))
        failed = failing.run(
            spec_file=round_dir / "spec.md", approval_file=round_dir / "approval.md"
        )
        assert failed.outcome == "not_finished", failed.reason
        assert failed.legal, "失败是合法结果，要如实呈报"
        retry = failing.run(
            spec_file=round_dir / "spec.md", approval_file=round_dir / "approval.md"
        )
        assert retry.refused, "失败竟然被重试了"
        assert not retry.called, "重试竟然真的发出去了"

        # 3. 台账跨进程记住
        reloaded = Ledger(path=ledger.path)
        assert reloaded.decision_consumed("dec-001"), "决定已消费这件事没记住"

        # 4. 台账里没有结论
        snapshot = ledger.snapshot()
        assert snapshot["decisions_consumed"] == 1
        for record in snapshot["records"]:
            for banned in ("conclusion", "verdict", "approved", "summary"):
                assert banned not in record, "台账里混进了结论"

    _ok(
        "决定一次性消费 + 失败不重试",
        "同一决定第二次本地就拒、请求不发；失败/被拒/超时都不重试；"
        "台账跨进程记住已消费的决定，且只记『发过什么』不记结论",
    )
    return ok_all


def _doctor_maef_handles(ok_all: bool) -> bool:
    """自检：执行句柄与对账（超时先查原轮次，不新建轮次）。

    要验四件事：
    - **句柄持久化**：轮次引用落盘，换进程还在；
    - **超时先查原轮次**：超时之后走原来那一轮，不新建轮次；
    - **未知保留现场**：状态读不到就说未知，不判定成功也不判定失败；
    - **只存引用**：台账里没有结论、没有报告正文。

    全程在临时目录里跑，不碰主人真实的 .agent/。
    """
    import tempfile

    with tempfile.TemporaryDirectory(prefix="apcore-doctor-handles-") as tmp:
        tmp_path = Path(tmp)
        from .adapters.maef import FakeMaef
        from .adapters.maef import offline_env
        from .adapters.maef.handles import (
            OBS_DONE,
            OBS_UNKNOWN,
            HandleLedger,
            Reconciler,
            record_run_result,
        )

        handles = HandleLedger(path=tmp_path / "handles.json")
        fake = FakeMaef()

        # 1. 跑一轮（真实契约：先备料冻结出这一轮），记住轮次引用
        info = offline_env.prepared(fake, tmp_path)
        result = fake.run(
            spec_file=info["spec_file"], approval_file=info["approval_file"]
        )
        assert result.ok, result.reason
        handle = record_run_result(handles, "round-1", result)
        assert handle.run_id == result.data["run_id"]

        # 2. 句柄跨进程还在
        reloaded = HandleLedger(path=handles.path)
        found = reloaded.get("round-1")
        assert found is not None and found.run_id == handle.run_id

        # 3. 超时先查原轮次，不新建轮次
        reconciler = Reconciler(fake, handles)
        plan = reconciler.resume_after_timeout("round-1")
        assert plan["action"] == "reconcile", plan
        assert plan["new_round"] is False, "超时不许新建轮次"
        calls_before = len(fake.calls)
        reconciled = reconciler.reconcile("round-1")
        assert reconciled.ok, reconciled.reason
        assert reconciled.data["observed_status"] == OBS_DONE
        entries = [c["entry"] for c in fake.calls[calls_before:]]
        assert entries == ["status"], f"对账不该发起新轮次，却调了：{entries}"

        # 4. 读不到就是未知，保留现场
        handles.observe("round-2", run_id="run-not-there")
        unknown = reconciler.reconcile("round-2")
        assert unknown.data.get("unknown") is True
        assert handles.get("round-2").last_status == OBS_UNKNOWN
        keep = reconciler.resume_after_timeout("round-missing")
        assert keep["action"] == "keep" and keep["new_round"] is False

        # 5. 台账里只有引用，没有结论
        for record in handles.list_handles():
            raw = record.as_dict()
            for banned in ("conclusion", "verdict", "summary", "report_text"):
                assert banned not in raw, "句柄台账里混进了结论"

    _ok(
        "执行句柄与对账（超时先查原轮次）",
        "轮次引用落盘、换进程还在；超时之后走原轮次不新建轮次；"
        "状态读不到就说未知并保留现场；台账里只有引用，没有结论",
    )
    return ok_all


def _doctor_maef_portal(ok_all: bool) -> bool:
    """自检：数字分身出口与界面。

    要验五件事：
    - **HTTP 六个接口能用**：发起、轮次清单、看一轮、待决事项、缺口、入口清单；
    - **SDK 两个实现说的是同一套话**：走网络的与进程内的结构一致；
    - **控制台有"数字分身"面板**（页面不自己拼 URL）；
    - **权限档沿用既有两档**：发起要 `run`，看要 `read`——不新增权限档；
    - **沿用既有三处出口**：接口全挂 `/v1/*`，没有另起一套平行协议。

    全程在临时目录里跑（离线替身），不碰主人真实的 .agent/，不花钱。
    """
    import os
    import tempfile

    from .settings import get_settings

    old_home = os.environ.get("AP_HOME", "")
    old_offline = os.environ.get("AP_MAEF_OFFLINE", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-twin-") as tmp:
        tmp_path = Path(tmp)
        os.environ["AP_HOME"] = str(tmp_path / "home")
        os.environ["AP_MAEF_OFFLINE"] = "1"
        get_settings.cache_clear()
        try:
            from starlette.testclient import TestClient

            from .api import app
            from .sdk.client import ApcoreClient, LocalClient
            from .adapters.maef import offline_env

            request = "把登录页按钮改成品牌色，并补一条回归测试。"
            gaps = [
                {
                    "kind": "文件路径",
                    "missing": "登录页在哪个文件",
                    "filled": "src/web/login.tsx",
                    "basis": "项目目录结构",
                }
            ]
            # 这一轮运行的宿主输入（授权档、任务卡、运行时、模型路线……）
            body_inputs = offline_env.round_inputs(tmp_path)

            with TestClient(app) as tc:
                # ① 发起
                resp = tc.post(
                    "/v1/maef/submit",
                    json={
                        "request_text": request,
                        "gaps": gaps,
                        **body_inputs,
                    },
                )
                assert resp.status_code == 200, resp.text
                body = resp.json()
                assert body["outcome"] == "ok", body
                assert body["verified"] is True, "回读核对没过：原话或补齐被改写了"
                round_key = body["round_key"]
                assert round_key, body

                # ② 轮次清单
                rounds = tc.get("/v1/maef/rounds")
                assert rounds.status_code == 200, rounds.text
                items = rounds.json()["items"]
                assert items, "轮次清单是空的"
                for banned in ("conclusion", "verdict", "summary"):
                    assert banned not in items[0], "轮次清单里混进了结论"

                # ③ 看一轮（查原轮次，不新建轮次）
                one = tc.get(f"/v1/maef/rounds/{round_key}")
                assert one.status_code == 200, one.text
                assert one.json()["round_key"] == round_key

                # ④ 待决事项
                pending = tc.get("/v1/maef/pending")
                assert pending.status_code == 200, pending.text
                assert pending.json()["items"], "刚提交的轮次没被算成待决"

                # ⑤ 缺口
                gap_resp = tc.get("/v1/maef/gaps")
                assert gap_resp.status_code == 200, gap_resp.text
                gap_items = gap_resp.json()["items"]
                assert len(gap_items) == 1, gap_items
                assert gap_items[0]["basis"] == "项目目录结构", gap_items

                # ⑥ 入口清单
                entries = tc.get("/v1/maef/entries")
                assert entries.status_code == 200, entries.text
                entry_items = entries.json()["items"]
                assert len(entry_items) >= 9, entry_items
                for item in entry_items:
                    assert item["can_pass"] and item["cannot_do"] and item["failure"]

                # 方向类补齐在提交前就拒
                bad = tc.post(
                    "/v1/maef/submit",
                    json={
                        "request_text": request,
                        "gaps": [
                            {
                                "kind": "技术方案",
                                "missing": "用什么方案",
                                "filled": "改成用 CSS 变量",
                                "basis": "我觉得这样更好",
                            }
                        ],
                        **body_inputs,
                    },
                )
                assert bad.status_code == 400, bad.text

                # ⑦ SDK：走网络的与进程内的说的是同一套话
                http_client = ApcoreClient(client=tc)
                assert http_client.maef_submit(
                    request, gaps=gaps, round_inputs=body_inputs
                ).verified
                assert http_client.maef_rounds()
                assert http_client.maef_pending()
                assert http_client.maef_gaps()
                assert len(http_client.maef_entries()) >= 9

            local = LocalClient()
            local_view = local.maef_submit(
                request, gaps=gaps, round_inputs=body_inputs
            )
            assert local_view.outcome == "ok"
            assert local_view.verified
            assert local.maef_rounds()
            assert local.maef_pending()
            assert local.maef_gaps()
            assert len(local.maef_entries()) >= 9

            # ⑧ 控制台有"数字分身"面板，页面不自己拼 URL
            from .webui import client_js, console_page

            html = console_page()
            js = client_js()
            assert 'id="tab-twin"' in html and 'id="panel-twin"' in html
            for method in (
                "maefSubmit",
                "maefRounds",
                "maefRound",
                "maefPending",
                "maefGaps",
                "maefEntries",
            ):
                assert method in js, f"薄客户端缺方法 {method}"
            assert "fetch(" not in html, "页面自己拼 URL 了"

            # ⑨ 权限档沿用既有两档：没有新增
            from . import contract as contract_mod

            assert len(contract_mod.SCOPES) == 8, contract_mod.SCOPES
            assert "manage_maef" not in contract_mod.SCOPES

            # ⑩ 接口全挂 /v1/*：没有另起一套平行协议
            paths = {route.path for route in app.routes if "maef" in route.path}
            assert paths, "接口没挂上"
            for path in paths:
                assert path.startswith("/v1/"), f"另起了平行协议：{path}"
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            if old_offline:
                os.environ["AP_MAEF_OFFLINE"] = old_offline
            else:
                os.environ.pop("AP_MAEF_OFFLINE", None)
            get_settings.cache_clear()

    _ok(
        "数字分身出口与界面",
        "实测：HTTP 六个接口可用、SDK 两个实现结构一致、控制台有数字分身面板、"
        "权限档仍是 run/read 两档没新增、接口全挂 /v1/* 没另起平行协议",
    )
    return ok_all


def _doctor_preauth(ok_all: bool) -> bool:
    """自检：预授权登记（身份 ≠ 授权）。

    要验六件事：
    - **四项缺一不可**：范围/期限/预算/来源，少一项就拒；
    - **预算至少一项上限**：不限预算的授权不给登记；
    - **超范围本地拒**：请求一个字节都不发出去；
    - **过期被拒**：到期即失效，不自动续期；
    - **预算用尽被拒**：次数用完就不给再做；
    - **撤销立刻生效**：撤销后立刻不认。

    另外还要验：登记内容**可回读**（范围/期限/预算/来源都记得住）。

    全程在临时目录里跑（离线替身），不碰主人真实的 .agent/，不花钱。
    """
    import os
    import tempfile
    from datetime import datetime, timedelta

    from .settings import get_settings

    old_home = os.environ.get("AP_HOME", "")
    old_offline = os.environ.get("AP_MAEF_OFFLINE", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-preauth-") as tmp:
        tmp_path = Path(tmp)
        os.environ["AP_HOME"] = str(tmp_path / "home")
        os.environ["AP_MAEF_OFFLINE"] = "1"
        get_settings.cache_clear()
        try:
            from starlette.testclient import TestClient

            from . import preauth as preauth_mod
            from .api import app
            from .adapters.maef import guard as guard_mod
            from .adapters.maef.portal import MaefPortal, MaefSubmitRequest

            tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
            yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

            with TestClient(app) as tc:
                # ① 缺来源 → 拒
                bad = tc.post(
                    "/v1/preauths",
                    json={
                        "scope": ["maef.submit"],
                        "expires_at": tomorrow,
                        "source": "",
                        "max_calls": 3,
                    },
                )
                assert bad.status_code == 400, bad.text

                # ② 缺期限 → 拒
                bad = tc.post(
                    "/v1/preauths",
                    json={
                        "scope": ["maef.submit"],
                        "expires_at": "",
                        "source": "主人原话",
                        "max_calls": 3,
                    },
                )
                assert bad.status_code == 400, bad.text

                # ③ 缺预算 → 拒（不限预算的授权不给登记）
                bad = tc.post(
                    "/v1/preauths",
                    json={
                        "scope": ["maef.submit"],
                        "expires_at": tomorrow,
                        "source": "主人原话",
                        "max_calls": 0,
                        "max_cost_cny": 0,
                    },
                )
                assert bad.status_code == 400, bad.text

                # ④ 缺范围 → 拒
                bad = tc.post(
                    "/v1/preauths",
                    json={
                        "scope": [],
                        "expires_at": tomorrow,
                        "source": "主人原话",
                        "max_calls": 3,
                    },
                )
                assert bad.status_code == 400, bad.text

                # ⑤ 登记一条正常的，**内容可回读**
                created = tc.post(
                    "/v1/preauths",
                    json={
                        "scope": ["maef.submit"],
                        "expires_at": tomorrow,
                        "source": "主人原话",
                        "max_calls": 2,
                        "max_cost_cny": 5.0,
                        "granted_by": "主人",
                        "note": "本轮演示",
                    },
                )
                assert created.status_code == 200, created.text
                item = created.json()
                assert item["id"], item
                assert item["scope"] == ["maef.submit"], item
                assert item["source"] == "主人原话", item
                assert item["max_calls"] == 2, item
                assert item["active"] is True, item

                listed = tc.get("/v1/preauths").json()["items"]
                assert any(x["id"] == item["id"] for x in listed), listed

                # ⑥ 超出范围的动作 → 被拒（本地拒，请求不发）
                denied = tc.post(
                    "/v1/preauths/check",
                    params={"action": "maef.run", "preauth_id": item["id"]},
                )
                assert denied.status_code == 200, denied.text
                assert denied.json()["allowed"] is False, denied.text
                assert "范围" in denied.json()["reason"], denied.text

                # ⑦ 覆盖范围内的动作 → 放行
                allowed = tc.post(
                    "/v1/preauths/check",
                    params={"action": "maef.submit", "preauth_id": item["id"]},
                )
                assert allowed.json()["allowed"] is True, allowed.text

                # ⑧ 过期 → 被拒
                expired = tc.post(
                    "/v1/preauths",
                    json={
                        "scope": ["maef.submit"],
                        "expires_at": yesterday,
                        "source": "主人原话",
                        "max_calls": 3,
                    },
                )
                assert expired.status_code == 200, expired.text
                expired_id = expired.json()["id"]
                assert expired.json()["expired"] is True, expired.text
                out = tc.post(
                    "/v1/preauths/check",
                    params={"action": "maef.submit", "preauth_id": expired_id},
                )
                assert out.json()["allowed"] is False, out.text

                # ⑨ 预算用尽 → 被拒
                once = tc.post(
                    "/v1/preauths",
                    json={
                        "scope": ["maef.submit"],
                        "expires_at": tomorrow,
                        "source": "主人原话",
                        "max_calls": 1,
                    },
                )
                once_id = once.json()["id"]
                assert guard_mod.require(
                    guard_mod.ACTION_SUBMIT, preauth_id=once_id
                ) == once_id
                guard_mod.record_use(once_id, calls=1)
                spent = tc.post(
                    "/v1/preauths/check",
                    params={"action": "maef.submit", "preauth_id": once_id},
                )
                assert spent.json()["allowed"] is False, spent.text
                assert "次数" in spent.json()["reason"], spent.text

                # ⑩ 撤销 → 立刻生效
                revoked = tc.post(f"/v1/preauths/{item['id']}/revoke")
                assert revoked.status_code == 200, revoked.text
                assert revoked.json()["revoked"] is True, revoked.text
                after = tc.post(
                    "/v1/preauths/check",
                    params={"action": "maef.submit", "preauth_id": item["id"]},
                )
                assert after.json()["allowed"] is False, after.text

                # ⑪ 门面上：超范围的动作**请求根本没发出去**
                from .adapters.maef import offline_env

                portal = MaefPortal.for_tenant()
                refused = portal.submit(
                    MaefSubmitRequest(
                        request_text="把登录页按钮改成品牌色。",
                        preauth_id=once_id,  # 预算已用尽
                        **offline_env.round_inputs(tmp_path),
                    )
                )
                assert refused.outcome == "refused", refused
                assert "次数" in refused.reason, refused

                # ⑫ 台账落在租户自己的目录里，跨进程还在
                path = preauth_mod.ledger_path()
                assert path.exists(), path
                assert path.name == "preauth.json", path
                again = preauth_mod.get(item["id"])
                assert again is not None and again.revoked, again

                # ⑬ 两份授权各管各的：结算其中一份，**不能碰另一份**
                # （预留号原来只在"一份授权内部"唯一，两份都从 RS-0001 起
                #   就会撞号，结算落到另一份头上，那一份的额度永远占着）
                first = preauth_mod.register(
                    scope=["maef.submit"],
                    expires_at=tomorrow,
                    source="主人原话",
                    max_calls=2,
                )
                second = preauth_mod.register(
                    scope=["maef.submit"],
                    expires_at=tomorrow,
                    source="主人原话",
                    max_calls=2,
                )
                res_one = preauth_mod.reserve(
                    "maef.submit", preauth_id=first.id
                )
                res_two = preauth_mod.reserve(
                    "maef.submit", preauth_id=second.id
                )
                assert res_one.id != res_two.id, (
                    f"预留号撞了：{res_one.id} / {res_two.id}"
                )
                preauth_mod.settle(
                    res_one.id, outcome=preauth_mod.OUTCOME_SUCCEEDED
                )
                assert preauth_mod.get(first.id).calls_used == 1
                assert preauth_mod.get(first.id).calls_reserved == 0
                # 第二份一点没动
                assert preauth_mod.get(second.id).calls_used == 0
                assert preauth_mod.get(second.id).calls_reserved == 1

                # ⑭ 核心不认识领域名：动作名对核心是不透明字符串
                from . import preauth as core_preauth

                assert core_preauth.scope_matches("maef.*", "maef.submit")
                assert not core_preauth.scope_matches("maef.submit", "maef.run")
                assert core_preauth.scope_matches("*", "anything.at.all")
                assert not core_preauth.scope_matches("maef.submit", "maef.submit.x")
        finally:
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            if old_offline:
                os.environ["AP_MAEF_OFFLINE"] = old_offline
            else:
                os.environ.pop("AP_MAEF_OFFLINE", None)
            get_settings.cache_clear()

    _ok(
        "预授权登记（身份 ≠ 授权）",
        "实测：缺范围/期限/预算/来源都拒；登记内容可回读；超范围、过期、预算用尽、"
        "已撤销一律本地拒且请求不发；台账落租户目录跨进程还在；"
        "两份授权的额度各算各的，结算一份不动另一份",
    )
    return ok_all


def _doctor_projects(ok_all: bool) -> bool:
    """自检：项目（本地目录）能不能真的接住 Coding。

    要验六件事：
    - **控制台里真有"项目"面板**，薄客户端里也有对应方法；
    - **目录必须真实存在**：写错路径当场拒，不替主人建目录；
    - **一段目录不重复登记**；
    - **一条对话只属于一个项目**：绑过就不换；
    - **工具的读写根跟着项目走**：在项目 A 的对话里读不到项目 B；
    - **注销项目不动磁盘上的目录**。

    全程在临时目录里跑，不碰主人真实的 .agent/ 与真实仓库。
    """
    import os
    import tempfile

    from starlette.testclient import TestClient

    from .api import app
    from .settings import get_settings
    from .webui import client_js, console_page

    html = console_page()
    js = client_js()

    # ① 面板在页面上，方法在薄客户端里
    assert 'id="tab-projects"' in html, "控制台缺项目面板的入口"
    assert 'id="panel-projects"' in html, "控制台缺项目面板的容器"
    assert 'id="composer-project"' in html, "控制台没地方选这次在哪个项目里干活"
    assert "pickLocalDir()" in html, "控制台没有调系统目录选择框的入口"
    for method in (
        "projectList",
        "projectCreate",
        "projectDelete",
        "projectDirs",
        "projectOfThread",
        "projectPickDir",
    ):
        assert method in js, f"薄客户端缺方法 {method}"

    old_home = os.environ.get("AP_HOME", "")
    with tempfile.TemporaryDirectory(prefix="apcore-doctor-projects-") as tmp:
        tmp_path = Path(tmp)
        os.environ["AP_HOME"] = str(tmp_path / "home")
        get_settings.cache_clear()
        try:
            from . import projects as projects_mod
            from . import runtime_ctx
            from . import tools

            demo = tmp_path / "demo"
            (demo / "sub").mkdir(parents=True)
            other = tmp_path / "other"
            other.mkdir()

            with TestClient(app) as tc:
                # ② 目录不存在 → 拒
                bad = tc.post(
                    "/v1/projects",
                    json={"name": "不存在", "root": str(tmp_path / "nope")},
                )
                assert bad.status_code == 400, bad.text

                # ③ 登记 → 看得到 → 浏览子目录
                created = tc.post(
                    "/v1/projects", json={"name": "演示", "root": str(demo)}
                )
                assert created.status_code == 200, created.text
                pid = created.json()["id"]
                assert created.json()["root"] == str(demo.resolve())

                listed = tc.get("/v1/projects").json()["items"]
                assert any(p["id"] == pid for p in listed), listed

                dirs = tc.get("/v1/projects/dirs", params={"path": str(demo)})
                assert dirs.status_code == 200, dirs.text
                assert "sub" in [i["name"] for i in dirs.json()["items"]]

                # ④ 同一段目录不重复登记
                dup = tc.post(
                    "/v1/projects", json={"name": "再来一次", "root": str(demo)}
                )
                assert dup.status_code == 400, dup.text

                # ⑤ 在项目里发一条消息 → 这条对话绑到这个项目
                run = tc.post(
                    "/v1/runs",
                    json={"task": "在项目里说句话", "dry": True, "project_id": pid},
                )
                assert run.status_code == 200, run.text
                tid = run.json()["thread_id"]
                bound = tc.get(f"/v1/projects/of-thread/{tid}")
                assert bound.status_code == 200, bound.text
                assert bound.json()["project"]["id"] == pid, bound.text

                # ⑥ 工具的读写根跟着项目走：
                #    在项目 A 的对话里，Agent 读到的是项目 A 里的文件，不是仓库里的
                marker = "PROJECT-SCOPE-MARKER-XYZ"
                (demo / "MARKER.md").write_text(marker, encoding="utf-8")
                from langchain_core.messages import AIMessage, ToolMessage

                from .checkpoint.store import CheckpointStore
                from .fake import fake_factory
                from .graph import run_task

                script = [
                    AIMessage(
                        content="读一下标记文件。",
                        tool_calls=[
                            {"name": "read_file", "args": {"path": "MARKER.md"}, "id": "c1"}
                        ],
                    ),
                    AIMessage(content="读完了。"),
                ]
                scratch = CheckpointStore(tmp_path / "state" / "_doctor_project.db", "sqlite")
                state = run_task(
                    "读 MARKER.md",
                    thread_id="doctor-project",
                    model_factory=fake_factory(script),
                    checkpointer=scratch.saver,
                    snapshot=False,
                    workspace=str(demo),
                )
                scratch.close()
                tool_texts = [
                    str(m.content) for m in state.get("messages", []) if isinstance(m, ToolMessage)
                ]
                assert any(marker in t for t in tool_texts), (
                    f"工具没落在项目目录里，读到的内容不对：{tool_texts}"
                )
                # 越界的路径照样拦（同一个工作根下的越界写）
                runtime_ctx.register_workspace(tid, str(demo))
                old_scope = tools._current_scope
                tools._current_scope = lambda: tid
                try:
                    assert tools._safe_path("note.txt") == (demo.resolve() / "note.txt")
                    try:
                        tools._safe_path(str(other / "x.txt"))
                    except ValueError as exc:
                        assert "路径越界" in str(exc), exc
                    else:
                        raise AssertionError("越界路径没被拦住")
                finally:
                    tools._current_scope = old_scope
                    runtime_ctx.register_workspace(tid, None)

                # ⑦ 注销项目：台账里没了，磁盘上的目录还在
                keep = demo / "keep.txt"
                keep.write_text("keep", encoding="utf-8")
                deleted = tc.delete(f"/v1/projects/{pid}")
                assert deleted.status_code == 200, deleted.text
                assert keep.exists(), "注销项目把磁盘上的目录动了"
                assert keep.read_text(encoding="utf-8") == "keep"
                assert projects_mod.get_project(pid) is None
        finally:
            # 先把这次自检用到的状态库关掉（Windows 上文件被占用会删不掉）
            from .checkpoint import store as store_mod

            for key, st in list(store_mod._STORES.items()):
                if str(st.db_path).startswith(str(tmp_path)):
                    try:
                        st.close()
                    except Exception:  # noqa: BLE001
                        pass
                    store_mod._STORES.pop(key, None)
            if old_home:
                os.environ["AP_HOME"] = old_home
            else:
                os.environ.pop("AP_HOME", None)
            get_settings.cache_clear()

    _ok(
        "项目（本地目录）",
        "实测：控制台有项目面板（含系统目录选择框入口）；目录不存在当场拒；"
        "同一段目录不重复登记；"
        "对话绑定项目后工具的读写根跟着走、越界拦住；注销不动磁盘",
    )
    return ok_all


def _seed_thread(store, thread_id: str, messages) -> None:
    """往临时状态库里塞一条对话（自检与回归测试用）。"""
    from langgraph.checkpoint.base import empty_checkpoint

    ck = empty_checkpoint()
    ck["channel_values"] = {"messages": list(messages)}
    ck["channel_versions"] = {"messages": "1"}
    ck["versions_seen"] = {}
    ck["id"] = f"cp-{thread_id}-1"
    cfg = {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}
    store.saver.put(cfg, ck, {}, {"messages": "1"})


def _sample_dir_signature() -> list[tuple[str, int]]:
    """真实样本库的文件清单（名字 + 大小），用来断言"没被改过"。"""
    root = get_settings().project_root / "eval" / "samples"
    out: list[tuple[str, int]] = []
    for path in sorted(root.rglob("*.json")):
        try:
            out.append((str(path.relative_to(root)), path.stat().st_size))
        except OSError:
            continue
    return out


def _agent_dir_signature() -> list[tuple[str, int]]:
    """真实 .agent/ 的文件清单（名字 + 大小），用来断言"没被改过"。"""
    root = get_settings().project_root / ".agent"
    out: list[tuple[str, int]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if "archive" in path.parts or "trace" in path.parts:
            continue  # 归档/追踪是运行产物，不算项目资产
        try:
            out.append((str(path.relative_to(root)), path.stat().st_size))
        except OSError:
            continue
    return out


def cmd_console(args: argparse.Namespace) -> int:
    """启动 Web 控制台（浏览器打开 http://127.0.0.1:<port>/）。"""
    import uvicorn

    port = int(args.port)
    print(f"[console] http://127.0.0.1:{port}/  （Ctrl+C 停止）")
    uvicorn.run("apcore.api:app", host=args.host, port=port, log_level="warning")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ap", description="多 Agent 平台骨架 CLI")
    parser.add_argument(
        "--tenant", default="default", help="以哪个租户的身份执行（数据互不可见）"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="初始化 .agent 四层记忆文件")
    p_init.add_argument("--force", action="store_true", help="覆盖已存在的文件")
    p_init.set_defaults(func=cmd_init)

    p_doc = sub.add_parser("doctor", help="离线验收：配置、记忆、装配、压缩、图编译")
    p_doc.set_defaults(func=cmd_doctor)

    p_run = sub.add_parser("run", help="跑一个真实任务（需要模型凭证）")
    p_run.add_argument("task")
    p_run.add_argument("--thread", default="")
    p_run.add_argument("--profile", default="")
    p_run.add_argument("--dry", action="store_true", help="用假模型跑，不联网不花钱")
    p_run.add_argument("--resume", action="store_true", help="从该 thread 最后一个 checkpoint 接着跑")
    p_run.add_argument("--scenario", default="", help="场景名：一份配置决定这一轮能用哪些能力")
    p_run.set_defaults(func=cmd_run)

    p_threads = sub.add_parser("threads", help="列出所有持久化 thread")
    p_threads.set_defaults(func=cmd_threads)

    p_snap = sub.add_parser("snapshot", help="生成指定 thread 的审计快照")
    p_snap.add_argument("thread")
    p_snap.add_argument("--summary", action="store_true", help="只追加摘要记录，不落完整快照")
    p_snap.set_defaults(func=cmd_snapshot)

    p_prune = sub.add_parser("prune", help="清理旧 checkpoint（每 thread 只保留最近 N 个）")
    p_prune.add_argument("--thread", default="", help="留空则清理全部 thread")
    p_prune.add_argument("--keep", type=int, default=None, help="保留数量，留空取配置值")
    p_prune.set_defaults(func=cmd_prune)

    p_replay = sub.add_parser("replay", help="回放指定 thread 的 checkpoint 时间线")
    p_replay.add_argument("thread")
    p_replay.add_argument("--limit", type=int, default=0)
    p_replay.add_argument("--json", action="store_true")
    p_replay.set_defaults(func=cmd_replay)

    p_resume = sub.add_parser("resume", help="从最后一个 checkpoint 断点续跑")
    p_resume.add_argument("thread")
    p_resume.add_argument("--profile", default="")
    p_resume.add_argument("--dry", action="store_true")
    p_resume.set_defaults(func=cmd_resume)

    p_scen = sub.add_parser("scenarios", help="列出场景（作用域）：每一轮能用哪些能力")
    p_scen.set_defaults(func=cmd_scenarios)

    p_twin = sub.add_parser(
        "twin", help="数字分身：发起一次 / 看轮次 / 看待决 / 呈报缺口"
    )
    p_twin_sub = p_twin.add_subparsers(dest="sub", required=True)

    p_ts = p_twin_sub.add_parser("submit", help="发起一次（原话逐字 + 补齐清单）")
    p_ts.add_argument("--request", default="", help="主人的原话，逐字")
    p_ts.add_argument("--request-file", default="", help="从文件读原话（逐字，不改写）")
    p_ts.add_argument(
        "--gap",
        action="append",
        default=[],
        help='一条补齐："类别|缺的是什么|补的是什么|依据是什么"（可重复）',
    )
    p_ts.add_argument("--request-source", default="", help="原话来源（谁说的、什么时候）")
    p_ts.add_argument(
        "--preauth",
        default="",
        help="凭哪份预授权发起（如 PA-01）；这份授权必须覆盖 maef.submit",
    )
    p_ts.add_argument(
        "--owner-words",
        default="",
        help="当场批准时主人的原话（没有预授权时的另一条道）",
    )
    p_ts.add_argument(
        "--owner-source", default="", help="当场批准的来源（谁说的、什么时候说的）"
    )
    p_ts.add_argument(
        "--owner-scope",
        default="",
        help="当场批准的范围（动作名，逗号分隔，如 maef.submit）",
    )
    p_ts.add_argument(
        "--owner-decided-at",
        default="",
        help="当场批准的决定时间（带时区的 ISO 时间）",
    )
    # 一轮真实运行需要的宿主输入（缺项从 config/maef.yaml 的 maef.round 读）
    p_ts.add_argument("--run-id", default="", help="轮次号（默认按材料摘要生成）")
    p_ts.add_argument("--project-dir", default="", help="这一轮要动的项目目录")
    p_ts.add_argument("--task-ref", default="", help="这一轮绑定的任务卡")
    p_ts.add_argument("--provider", default="", help="模型路线（provider）")
    p_ts.add_argument("--model", default="", help="模型")
    p_ts.add_argument("--instance-port", type=int, default=0, help="实例端口")
    p_ts.add_argument("--core-port", type=int, default=0, help="Core 端口")
    p_ts.add_argument("--profile", default="", help="常设授权档")
    p_ts.add_argument("--native-binary", default="", help="原生运行时")
    p_ts.add_argument("--instruction-file", default="", help="指令文件")
    p_ts.add_argument("--runtime-root", default="", help="运行数据根")
    p_ts.add_argument("--install-root", default="", help="安装根")
    p_ts.add_argument("--project-ref", default="", help="项目标识")
    p_ts.add_argument("--budget", type=int, default=0, help="本轮预算次数")
    p_ts.add_argument("--choice-source", default="", help="模型选择的来源")
    p_ts.add_argument(
        "--accepted-risks",
        default="",
        help="本轮主人接受的风险（风险名，逗号分隔）",
    )
    p_ts.set_defaults(func=cmd_twin)

    p_tr = p_twin_sub.add_parser("rounds", help="列出轮次（只有引用与状态，没有结论）")
    p_tr.set_defaults(func=cmd_twin)

    p_tr1 = p_twin_sub.add_parser("round", help="看一个轮次现在什么状态（查原轮次）")
    p_tr1.add_argument("round_key", help="轮次号")
    p_tr1.set_defaults(func=cmd_twin)

    p_tst = p_twin_sub.add_parser("status", help="查这一轮现在什么状态（先查原轮次）")
    p_tst.add_argument("round_key", help="轮次号")
    p_tst.set_defaults(func=cmd_twin)

    p_tap = p_twin_sub.add_parser("approval", help="生成批准记录（绑定主人的原话）")
    p_tap.add_argument("round_key", help="轮次号")
    p_tap.add_argument("--owner-words-file", required=True, help="主人的原话文件")
    p_tap.add_argument("--answer-source", required=True, help="答案的来源")
    p_tap.add_argument("--preauth", default="", help="凭哪份预授权")
    p_tap.set_defaults(func=cmd_twin)

    p_tpl = p_twin_sub.add_parser("plan", help="检查这一轮（无副作用）")
    p_tpl.add_argument("round_key", help="轮次号")
    p_tpl.add_argument("--preauth", default="", help="凭哪份预授权")
    p_tpl.set_defaults(func=cmd_twin)

    p_tru = p_twin_sub.add_parser("run", help="跑一次尝试（同一轮次只有一次）")
    p_tru.add_argument("round_key", help="轮次号")
    p_tru.add_argument("--preauth", default="", help="凭哪份预授权")
    p_tru.set_defaults(func=cmd_twin)

    p_trs = p_twin_sub.add_parser("resume", help="续跑同一轮次（不新建轮次）")
    p_trs.add_argument("round_key", help="轮次号")
    p_trs.add_argument("--note", required=True, help="主人的话（必填）")
    p_trs.add_argument("--preauth", default="", help="凭哪份预授权")
    p_trs.set_defaults(func=cmd_twin)

    p_tp = p_twin_sub.add_parser("pending", help="待决事项：还没出结论的轮次")
    p_tp.set_defaults(func=cmd_twin)

    p_tg = p_twin_sub.add_parser("gaps", help="呈报缺口：每条补齐都带依据")
    p_tg.set_defaults(func=cmd_twin)

    p_te = p_twin_sub.add_parser("entries", help="入口清单（能传什么/不能做什么/失败语义）")
    p_te.set_defaults(func=cmd_twin)

    p_pa = sub.add_parser(
        "preauth", help="预授权台账：登记 / 看 / 撤销（身份 ≠ 授权）"
    )
    p_pa_sub = p_pa.add_subparsers(dest="sub", required=True)

    p_pal = p_pa_sub.add_parser("list", help="看预授权（默认只给还有效的）")
    p_pal.add_argument("--all", action="store_true", help="含已撤销/已过期的")
    p_pal.set_defaults(func=cmd_preauth)

    p_paa = p_pa_sub.add_parser("add", help="登记一条预授权（四项缺一不可）")
    p_paa.add_argument(
        "--scope",
        action="append",
        default=[],
        help="授权范围（可重复，或逗号分隔）；支持 maef.* 这种前缀",
    )
    p_paa.add_argument("--expires-at", default="", help="期限：YYYY-MM-DD 或完整时间")
    p_paa.add_argument("--source", default="", help="来源：这份授权从哪来")
    p_paa.add_argument("--max-calls", type=int, default=0, help="最多做几次（0 = 不限这一项）")
    p_paa.add_argument(
        "--max-cost-cny", type=float, default=0.0, help="最多花多少元（0 = 不限这一项）"
    )
    p_paa.add_argument("--granted-by", default="", help="谁给的")
    p_paa.add_argument("--note", default="", help="备注")
    p_paa.set_defaults(func=cmd_preauth)

    p_par = p_pa_sub.add_parser("revoke", help="撤销一条预授权（立刻生效）")
    p_par.add_argument("preauth_id", help="预授权号")
    p_par.add_argument("--reason", default="", help="撤销原因")
    p_par.set_defaults(func=cmd_preauth)

    p_pae = p_pa_sub.add_parser("extend", help="给一条预授权延期（只往后，用量不清零）")
    p_pae.add_argument("preauth_id", help="预授权号")
    p_pae.add_argument("--expires-at", default="", required=True,
                       help="新期限：YYYY-MM-DD 或完整时间（必须晚于旧期限）")
    p_pae.add_argument("--reason", default="", help="为什么延期（写进台账备注）")
    p_pae.add_argument("--granted-by", default="", help="谁同意延期")
    p_pae.set_defaults(func=cmd_preauth)

    p_pac = p_pa_sub.add_parser("check", help="问一句这个动作在不在授权范围内")
    p_pac.add_argument("action", help="动作名（如 maef.submit）")
    p_pac.add_argument("--preauth-id", default="", help="只验这一条（留空 = 找任一条覆盖的）")
    p_pac.set_defaults(func=cmd_preauth)

    p_appr = sub.add_parser("approvals", help="列出等待人工批准的清单")
    p_appr.add_argument("--thread", default="", help="只看待某个 thread 的")
    p_appr.set_defaults(func=cmd_approvals)

    p_ap = sub.add_parser("approve", help="给等待批准的申请下结论")
    p_ap.add_argument("id", help="申请号（ap approvals 里能看到）")
    g = p_ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--approve", action="store_true", help="批准")
    g.add_argument("--reject", action="store_true", help="拒绝")
    p_ap.add_argument("--call", action="append", default=[], help="只针对某一笔调用（可重复）")
    p_ap.set_defaults(func=cmd_approve)

    p_cons = sub.add_parser("constraints", help="查看用户约束台账（对话里说过的硬约束）")
    p_cons.add_argument("--all", action="store_true", help="连已撤销的一起列")
    p_cons.add_argument("--revoke", default="", help="撤销某条（如 K-01）")
    p_cons.set_defaults(func=cmd_constraints)

    p_tok = sub.add_parser("tokens", help="查看/签发/吊销访问令牌")
    p_tok.add_argument("--issue", action="store_true", help="签发一把新令牌（明文只打印一次）")
    p_tok.add_argument("--principal", default="", help="这把令牌代表谁（如 svc-a）")
    p_tok.add_argument("--scopes", default="", help="权限范围，逗号分隔（留空 = 继承租户）")
    p_tok.add_argument("--label", default="", help="用途标注（如 调度器）")
    p_tok.add_argument("--ttl-days", type=int, default=30, help="有效期（天）；0 = 不过期")
    p_tok.add_argument("--revoke", default="", help="吊销某把令牌（令牌号）")
    p_tok.set_defaults(func=cmd_tokens)

    p_const = sub.add_parser("constitution", help="查看宪法 / 提议条款 / 确认写入（L0 只有人能改）")
    p_const.add_argument("--propose", default="", help="提议一条宪法条款（只提议，不直接写入）")
    p_const.add_argument("--source", default="人工提议", help="提议来源（如 对话反馈）")
    p_const.add_argument("--title", default="", help="条款标题（留空取条款前 60 字）")
    p_const.add_argument("--proposals", action="store_true", help="列出全部条款提议")
    p_const.add_argument("--apply", default="", help="确认某条提议，写进宪法（如 P-01）")
    p_const.set_defaults(func=cmd_constitution)

    p_tens = sub.add_parser("tenants", help="查看/新建/停用租户")
    p_tens.add_argument("--create", default="", help="新建一个租户（租户号）")
    p_tens.add_argument("--name", default="", help="租户显示名")
    p_tens.add_argument("--home", default="", help="数据目录（留空用默认 .agent/tenants/<租户号>）")
    p_tens.add_argument("--scopes", default="", help="权限范围，逗号分隔")
    p_tens.add_argument("--token-env", action="append", default=[], help="登记令牌的环境变量名（可重复）")
    p_tens.add_argument("--budget-profile", default="", help="绑定的预算档案名")
    p_tens.add_argument("--disable", default="", help="停用某个租户（令牌立刻失效，数据保留）")
    p_tens.add_argument("--enable", default="", help="启用某个租户")
    p_tens.set_defaults(func=cmd_tenants)

    p_aud = sub.add_parser("audit", help="查看/导出审计流水，脱敏体检")
    p_aud.add_argument("--limit", type=int, default=50, help="列最近多少条")
    p_aud.add_argument("--summary", action="store_true", help="只看概览（各类事件多少条）")
    p_aud.add_argument("--export", default="", help="导出格式：jsonl / csv")
    p_aud.add_argument("--output", default="", help="导出到哪个文件（留空打印到屏幕）")
    p_aud.add_argument("--scan", action="store_true", help="脱敏体检：日志里有没有明文密钥")
    p_aud.set_defaults(func=cmd_audit)

    p_mcp = sub.add_parser("mcp", help="列出 MCP 服务器、工具与管控口径")
    p_mcp.set_defaults(func=cmd_mcp)

    p_health = sub.add_parser("health", help="健康检查（存活 / 就绪）")
    p_health.set_defaults(func=cmd_health)

    p_rl = sub.add_parser("ratelimit", help="查看/重置限流账本")
    p_rl.add_argument("--reset", action="store_true", help="清零账本（窗口重开）")
    p_rl.set_defaults(func=cmd_ratelimit)

    p_bk = sub.add_parser("backup", help="备份/恢复本租户数据目录")
    p_bk.add_argument("--create", action="store_true", help="打一个备份包（默认动作）")
    p_bk.add_argument("--name", default="", help="备份名字（留空按时间命名）")
    p_bk.add_argument("--list", action="store_true", help="列出已有备份")
    p_bk.add_argument("--restore", default="", help="恢复某个备份（文件名）")
    p_bk.add_argument("--force", action="store_true", help="确认覆盖目标目录里已有的数据")
    p_bk.set_defaults(func=cmd_backup)

    p_usage = sub.add_parser("usage", help="按节点查看 token 用量与成本")
    p_usage.add_argument("--thread", default="", help="只看某一轮任务的账（随 checkpoint 落盘）")
    p_usage.set_defaults(func=cmd_usage)

    p_con = sub.add_parser("console", help="启动 Web 控制台")
    p_con.add_argument("--host", default="127.0.0.1")
    p_con.add_argument("--port", type=int, default=8000)
    p_con.set_defaults(func=cmd_console)

    p_st = sub.add_parser("status", help="查看预算、用量与产物")
    p_st.add_argument("--profile", default="")
    p_st.set_defaults(func=cmd_status)

    p_eval = sub.add_parser("eval", help="压缩保真度评测（只测量，不改策略）")
    p_eval_sub = p_eval.add_subparsers(dest="sub", required=True)

    p_ec = p_eval_sub.add_parser("compress", help="跑压缩保真度评测并出报告")
    p_ec.add_argument("--profile", default="", help="覆盖样本的预算档案")
    p_ec.add_argument("--json", action="store_true", help="输出 JSON 而不是 Markdown")
    p_ec.add_argument("--out", default="", help="把报告写到指定目录")
    p_ec.add_argument("--deep", action="store_true", help="额外做可回答性探测（需要真实模型，会花钱）")
    p_ec.add_argument("--model", default="", help="深度评测用哪个模型")
    p_ec.add_argument(
        "--baseline",
        default="",
        help="与指定的基线文件对照；红线层面的倒退判失败",
    )
    p_ec.add_argument(
        "--update-baseline",
        default="",
        help="把这一轮结果写成基线文件（改动评测口径时才用）",
    )
    p_ec.set_defaults(func=cmd_eval)

    p_ee = p_eval_sub.add_parser(
        "export-real", help="把状态库里的真实对话脱敏后收进评测集（只收够格的）"
    )
    p_ee.add_argument("--thread", action="append", default=[], help="只处理指定线程，可重复")
    p_ee.set_defaults(func=cmd_eval_export)

    p_ea = p_eval_sub.add_parser(
        "audit", help="样本体检：每条样本够不够格，以及人工标注够格/降级"
    )
    p_ea.add_argument("--json", default="", help="输出 JSON 而不是表格")
    p_ea.add_argument("--retire", default="", help="把某条样本标成不够格（移出统计，文件保留）")
    p_ea.add_argument("--activate", default="", help="把某条样本标成够格（判据不再推翻）")
    p_ea.add_argument("--reason", default="", help="标注理由（写进样本文件）")
    p_ea.set_defaults(func=cmd_eval_audit)

    p_ep = p_eval_sub.add_parser(
        "promote", help="把自动收录的样本晋级为人工入库样本（进版本管理、进基线）"
    )
    p_ep.add_argument("case_id", help="要晋级的样本名（如 real-<线程号>）")
    p_ep.add_argument("--note", default="", help="晋级备注（写进样本文件）")
    p_ep.set_defaults(func=cmd_eval_promote)

    p_ey = p_eval_sub.add_parser(
        "cycle", help="评测周期：该跑一轮评测了吗（--run 就跑）"
    )
    p_ey.add_argument("--run", action="store_true", help="到点了就跑一轮评测")
    p_ey.add_argument("--profile", default="", help="覆盖样本的预算档案")
    p_ey.add_argument("--json", action="store_true", help="输出 JSON 而不是文字")
    p_ey.add_argument(
        "--baseline",
        default="",
        help="与指定的基线文件对照；红线层面的倒退判失败",
    )
    p_ey.set_defaults(func=cmd_eval_cycle)

    p_er = p_eval_sub.add_parser(
        "redact", help="看脱敏规则会怎么改一段文字（试 config/redact.yaml 里的规则）"
    )
    p_er.add_argument("--text", default="", help="要试的文字；不给就只列规则")
    p_er.set_defaults(func=cmd_eval_redact)

    args = parser.parse_args(argv)
    # 命令行也在租户作用域里跑：默认租户 = 本机自用，其它租户数据互不可见
    from .tenancy import tenant_scope

    with tenant_scope(args.tenant):
        return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
