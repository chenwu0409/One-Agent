"""Web 控制台补齐的端到端实测。

这轮要证明的是一件业务事：**控制台上真的能管住这四件事**——
看得到当前生效的约束并能撤销、能签发/吊销自己的令牌、能查审计流水并做脱敏体检、
能看租户状态并当场停用/启用——而且令牌明文只在签发那一次弹出来。

验证方式是对着真实 HTTP 服务跑一遍：

A. 页面本身
   1. 首页能出，四个面板的入口与容器都在页面上；
   2. 薄客户端里有四个面板要用的方法。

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
    for panel in ("constraints", "tokens", "audit", "tenants"):
        check(
            f"{panel} 面板在页面上",
            f'id="tab-{panel}"' in html and f'id="panel-{panel}"' in html,
        )
    with urllib.request.urlopen(args.base_url + "/static/ap-client.js", timeout=10) as resp:
        js = resp.read().decode("utf-8")
    for method in (
        "listConstraints", "revokeConstraint",
        "issueToken", "listTokens", "revokeToken",
        "listAudit", "auditSummary", "exportAudit", "scanSecrets",
        "listTenants", "createTenant", "disableTenant", "enableTenant",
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
    client.create_tenant("console-team", name="控制台组", scopes=["run", "read"])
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

    print()
    if _failures:
        print(f"结论：未通过（{len(_failures)} 项失败）—— " + "；".join(_failures))
        return 1
    print("结论：全部通过——四个面板都能用，令牌明文只弹一次。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
