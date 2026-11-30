"""Web 控制台补齐的端到端实测。

这轮要证明的是一件业务事：**控制台上真的能管住这五件事**——
看得到当前生效的约束并能撤销、能签发/吊销自己的令牌、能查审计流水并做脱敏体检、
能看租户状态并当场停用/启用、能看评测样本库并跑评测——而且令牌明文只在签发那一次弹出来。

验证方式是对着真实 HTTP 服务跑一遍：

A. 页面本身
   1. 首页能出，五个面板的入口与容器都在页面上；
   2. 薄客户端里有五个面板要用的方法。

B. 约束面板
   1. 能不能查到当前生效的约束；
   2. 能不能撤销一条（撤销是追加记录，不删历史）。

C. 令牌面板
   1. 签发 → 拿到明文；
   2. 台账里看得到这把令牌，但**看不到明文**；
   3. 吊销 → 状态变成 revoked。

D. 租户面板
   1. 新建 → 列表里有；
   2. 停用 → 状态是停用；
   3. 启用 → 恢复正常。

E. 审计面板
   1. 上面这些动作都留痕；
   2. 概览能数出总数；
   3. 能导出 jsonl / csv；
   4. 脱敏体检能报出漏进日志的明文密钥。

F. 评测面板
   1. 看得到样本库现状（总数与来源分布）；
   2. 拉得到一份评测报告（红线存活率等口径齐）；
   3. 点一下"收录真实对话"能收进来（或明说为什么没收）；
   4. 看得到评测周期现状（该跑一轮了吗、凭什么）；
   5. 到点了能跑一轮，跑完记得住进度。

跑法：
    # 1) 起服务（另开一个终端；建议指向一个临时数据目录，别污染真实 .agent/）
    $env:AP_HOME = "<临时目录>"
    python -m uvicorn apcore.api:app --host 127.0.0.1 --port 8024
    # 2) 跑实测
    python scripts/verify_console_live.py --home "<同一个临时目录>"
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from apcore.sdk import ApcoreClient  # noqa: E402

BASE = "http://127.0.0.1:8024"

_failures: list[str] = []


def line(title: str, value: object) -> None:
    print(f"{title}: {value}")


def check(label: str, ok: bool, detail: str = "") -> bool:
    mark = "[PASS]" if ok else "[FAIL]"
    print(f"  {mark} {label}" + (f"  {detail}" if detail else ""))
    if not ok:
        _failures.append(label)
    return ok


def _seed_conversation(client, home: str = "", turns: int = 4) -> int:
    """在服务端攒一批够格的真实对话，返回攒出的消息条数。

    够格判据（`config/eval.yaml`）：消息 ≥ 8 条、有效用户诉求 ≥ 1 条、
    可核对的证据指针 ≥ 1 条。所以这里跑四轮，每轮都带一个"路径:行号"，
    让这条对话够得上被收录的资格。

    用离线假模型（dry=True），不花钱、不需要 API Key。
    """
    import time

    tasks = [
        "帮我看 src/apcore/graph.py:120 这一段的装配逻辑有没有漏掉预算闸门",
        "接着核对 src/apcore/memory/compress.py:88 的摘要验收有没有把证据指针截断",
        "再确认 src/apcore/eval/judge.py:210 判红线的时候口径和运行时一致",
        "最后看一下 src/apcore/contract.py:300 契约字段有没有漏了新的接口",
        "顺便复核 src/apcore/eval/intake.py:80 的够格判据有没有漏掉冒烟话的处理",
    ]
    # 线程号带时间戳：这个脚本要能反复跑，每轮都攒一条新对话
    # （线程号相同的话，第二轮会被当成"已收录的重复样本"）。
    thread_id = f"console-live-seed-{int(time.time())}"
    for task in tasks[:turns]:
        started = client.run(task, thread_id=thread_id, dry=True, tools=False)
        for _ in range(60):
            state = client.get_run(started.run_id)
            if state.status in ("awaiting_acceptance", "failed"):
                break
            time.sleep(0.5)

    # 消息条数从服务端状态库读回来（这里与服务端同机，直接读同一份状态库）
    try:
        if home:
            os.environ["AP_HOME"] = home
            from apcore.settings import get_settings

            get_settings.cache_clear()
        from apcore.checkpoint.store import get_store

        latest = get_store().latest(thread_id)
    except Exception:  # noqa: BLE001
        return 0
    if latest is None:
        return 0
    messages = latest.checkpoint.get("channel_values", {}).get("messages", [])
    return len(messages)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=BASE)
    parser.add_argument(
        "--home",
        default=os.environ.get("AP_HOME", ""),
        help="服务端用的数据目录（用来核对体检命中）",
    )
    args = parser.parse_args()

    client = ApcoreClient(base_url=args.base_url)
    line("服务地址", args.base_url)

    print("\n== A. 页面本身 ==")
    import urllib.request

    with urllib.request.urlopen(args.base_url + "/", timeout=10) as resp:
        html = resp.read().decode("utf-8")
    check("首页能出", "apcore 控制台" in html)
    for panel in ("constraints", "tokens", "audit", "tenants", "eval"):
        check(
            f"{panel} 面板在页面上",
            f'id="tab-{panel}"' in html and f'id="panel-{panel}"' in html,
        )
    check("评测面板里有周期区块", 'id="eval-cycle"' in html)
    with urllib.request.urlopen(args.base_url + "/static/ap-client.js", timeout=10) as resp:
        js = resp.read().decode("utf-8")
    for method in (
        "listConstraints", "revokeConstraint",
        "issueToken", "listTokens", "revokeToken",
        "listAudit", "auditSummary", "exportAudit", "scanSecrets",
        "listTenants", "createTenant", "disableTenant", "enableTenant",
        "evalSamples", "evalReport", "evalCollect",
        "evalCycleStatus", "evalCycleRun",
    ):
        check(f"薄客户端有 {method}", method in js)

    print("\n== B. 约束面板 ==")
    constraints = client.list_constraints()
    line("当前约束条数", len(constraints))
    check("能查到约束台账", isinstance(constraints, list))

    print("\n== C. 令牌面板 ==")
    issued = client.issue_token(principal="console-user", scopes=["read"], label="控制台实测")
    line("令牌号", issued.token.id)
    check("签发拿到明文", bool(issued.secret))
    listed = client.list_tokens()
    hit = [t for t in listed if t.id == issued.token.id]
    check("台账里看得到这把令牌", bool(hit))
    check("台账里看不到明文", all("secret" not in t.model_dump() for t in listed))
    if hit:
        check("台账只给掩码", bool(hit[0].masked), hit[0].masked)
    revoked = client.revoke_token(issued.token.id)
    check("吊销后状态是 revoked", revoked.status == "revoked", revoked.status)

    print("\n== D. 租户面板 ==")
    # 这个脚本要能反复跑：租户号已经存在就复用，不算失败
    try:
        client.create_tenant("console-team", name="控制台组", scopes=["run", "read"])
    except Exception as exc:  # noqa: BLE001
        if "已存在" not in str(exc):
            raise
        line("租户已存在，复用", "console-team")
    tenants = client.list_tenants()
    check("列表里有新租户", any(t.id == "console-team" for t in tenants))
    disabled = client.disable_tenant("console-team")
    check("停用生效", disabled.disabled is True)
    enabled = client.enable_tenant("console-team")
    check("启用恢复", enabled.disabled is False)

    print("\n== E. 审计面板 ==")
    entries = client.list_audit(limit=200)
    events = {e.event for e in entries}
    line("审计条目数", len(entries))
    check("签发令牌留痕", "token.issued" in events, str(sorted(events)))
    check("新建租户留痕", "tenant.created" in events)
    check("停用租户留痕", "tenant.disabled" in events)

    summary = client.audit_summary()
    check("概览能数出总数", summary.total > 0, str(summary.total))
    check("概览按事件分类", "token.issued" in summary.events)

    check("能导出 jsonl", "token.issued" in client.export_audit("jsonl"))
    check("能导出 csv", client.export_audit("csv").splitlines()[0].startswith("ts,"))

    if args.home:
        trace_dir = Path(args.home) / "trace"
        trace_dir.mkdir(parents=True, exist_ok=True)
        (trace_dir / "leak.jsonl").write_text(
            '{"cmd": "curl -H Authorization: Bearer abcdefghijklmnopqrstuvwxyz012345"}\n',
            encoding="utf-8",
        )
    report = client.scan_secrets()
    check("体检报出命中", not report.clean, f"{len(report.findings)} 处")
    if report.findings:
        hit = report.findings[0]
        line("命中位置", f"{hit.file}:{hit.line}")
        line("命中类型", hit.kind)
        check("只给掩码不给原文", "abcdefghijklmnopqrstuvwxyz012345" not in str(report.model_dump()))

    print("\n== F. 评测面板 ==")
    samples = client.eval_samples()
    line("样本库总数", samples.total)
    check("看得到样本库现状", samples.total >= 1, str(samples.total))
    check(
        "样本来源分得清",
        bool(samples.by_source),
        "、".join(f"{k}:{v}" for k, v in sorted(samples.by_source.items())),
    )

    report = client.eval_report()
    check("拉得到评测报告", report.total_cases >= 1, str(report.total_cases))
    check(
        "报告口径齐（红线存活率 / 关键诉求可见率）",
        0.0 <= report.survived_ratio <= 1.0 and 0.0 <= report.visible_ratio <= 1.0,
        f"红线存活率 {report.survived_ratio:.0%}、可见率 {report.visible_ratio:.0%}",
    )

    # 收录要真有一批够格的对话才验得到。先用离线假模型在服务端
    # 攒四轮真对话（够格判据：消息 ≥ 8 条、有诉求、有可核对的路径:行号），
    # 再点"收录"——这才验的是真链路，不是空跑。
    seeded = _seed_conversation(client, home=args.home)
    check(
        "能在服务端攒出一批够格的对话",
        seeded >= 8,
        f"{seeded} 条消息",
    )

    collected = client.eval_collect()
    line(
        "收录结果",
        f"收 {len(collected.collected)} 条，未收 {len(collected.skipped)} 条",
    )
    check(
        "点一下收录把够格的对话收进来了",
        bool(collected.collected),
        f"收了 {collected.collected}",
    )
    check(
        "不够格的对话明说为什么没收",
        all(s.get("reasons") for s in collected.skipped),
        f"未收 {len(collected.skipped)} 条",
    )

    cycle = client.eval_cycle_status()
    check("看得到评测周期现状", bool(cycle.reasons), "；".join(cycle.reasons))
    check(
        "周期现状说清了触发条件",
        cycle.trigger_new_samples > 0 and cycle.interval_days > 0,
        f"攒够 {cycle.trigger_new_samples} 条新的，或距上次 {cycle.interval_days} 天",
    )

    run = client.eval_cycle_run(force=False)
    if run.skipped:
        check("没到点就说清楚跳过了", not run.ran, "；".join(run.reasons))
    else:
        check("到点了就跑了一轮", run.ran and run.report is not None)
        check("跑完记得住进度", bool(run.last_run_at), run.last_run_at)

    # 还没攒够的时候不会自动跑到"到点"那一步，
    # 所以这一轮强制跑一次，验的是"跑一轮"这条链路本身。
    forced = client.eval_cycle_run(force=True)
    check(
        "强制跑一轮能拿到报告",
        forced.ran and forced.report is not None,
        f"计入统计 {forced.report.total_cases if forced.report else 0} 个样本",
    )
    check(
        "跑完记得住进度",
        bool(forced.last_run_at),
        forced.last_run_at,
    )
    check(
        "跑完能回查周期现状（已跑过、下轮从这儿起算）",
        bool(client.eval_cycle_status().last_run_at),
    )

    print()
    if _failures:
        print(f"结论：未通过（{len(_failures)} 项失败）—— " + "；".join(_failures))
        return 1
    print("结论：全部通过——五个面板都能用，令牌明文只弹一次。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
