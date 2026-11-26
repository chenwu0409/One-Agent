"""审计流水与脱敏体检的端到端实测。

这轮要证明的是一件业务事：**出了事查得到，而且日志里没有把密钥漏出去。**
验证方式是对着真实 HTTP 服务跑一遍：

A. 走真实 HTTP 服务
   1. 做几件"会留痕"的事（登记接入信息、签发令牌、停用租户）；
   2. 用接口查审计流水——这些事都在；
   3. 导出审计流水（jsonl / csv）；
   4. 往 trace 里塞一段带明文令牌的日志，跑体检——必须报出来。

跑法：
    # 1) 起服务（另开一个终端；建议指向一个临时数据目录，别污染真实 .agent/）
    $env:AP_HOME = "<临时目录>"
    python -m uvicorn apcore.api:app --host 127.0.0.1 --port 8023
    # 2) 跑实测
    python scripts/verify_audit_live.py --home "<同一个临时目录>"
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from apcore.sdk import ApcoreClient  # noqa: E402

BASE = "http://127.0.0.1:8023"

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
        help="服务端用的数据目录（用来核对审计文件与体检）",
    )
    args = parser.parse_args()

    client = ApcoreClient(base_url=args.base_url)
    line("服务地址", args.base_url)

    print("\n== A. 做了事就要有痕 ==")
    client.issue_token(principal="svc-live", scopes=["read"], label="实测令牌")
    client.create_tenant("audit-team", name="审计组", scopes=["run", "read"])
    client.disable_tenant("audit-team")

    entries = client.list_audit(limit=200)
    events = {e.event for e in entries}
    line("审计条目数", len(entries))
    check("签发令牌留痕", "token.issued" in events, str(sorted(events)))
    check("新建租户留痕", "tenant.created" in events)
    check("停用租户留痕", "tenant.disabled" in events)

    print("\n== B. 审计里没有明文 ==")
    if args.home:
        raw = Path(args.home).joinpath("trace", "audit.jsonl")
        check("审计流水落在租户目录里", raw.exists(), str(raw))
        if raw.exists():
            content = raw.read_text(encoding="utf-8")
            check("流水里没有令牌明文", "apt_" not in content)

    print("\n== C. 概览与导出 ==")
    summary = client.audit_summary()
    check("概览能数出总数", summary.total > 0, str(summary.total))
    check("概览按事件分类", "token.issued" in summary.events)

    jsonl = client.export_audit("jsonl")
    check("能导出 jsonl", "token.issued" in jsonl)
    csv_text = client.export_audit("csv")
    check("能导出 csv", csv_text.splitlines()[0].startswith("ts,"))

    print("\n== D. 脱敏体检抓得住漏进日志的密钥 ==")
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
    print("结论：全部通过——做了事查得到、流水里没有明文、体检抓得住漏进日志的密钥。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
