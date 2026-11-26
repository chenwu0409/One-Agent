"""约束台账对外接口的端到端实测。

这轮要证明的是一件业务事：**用户说过的约束，外部系统查得到、也撤得掉。**
验证方式是对着真实 HTTP 服务跑一遍：

A. 走真实 HTTP 服务
   1. 提交一个带硬约束的任务（离线假模型，不联网不花钱）；
   2. 用接口列出台账——这条约束在里头；
   3. 用接口撤销它——生效清单里没有了，但历史记录还在（撤销是追加不是删）；
   4. 再提交同样的任务——约束被重新接回台账（撤销不等于永久禁止）。

跑法：
    # 1) 起服务（另开一个终端；建议指向一个临时数据目录，别污染真实 .agent/）
    $env:AP_HOME = "<临时目录>"
    python -m uvicorn apcore.api:app --host 127.0.0.1 --port 8020
    # 2) 跑实测
    python scripts/verify_constraints_api_live.py --home "<临时目录>"
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from apcore.sdk import ApcoreClient  # noqa: E402

BASE = "http://127.0.0.1:8020"

CONSTRAINT = "以后所有改动必须先跑回归测试。"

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
        help="服务端用的数据目录（用来核对台账文件）",
    )
    args = parser.parse_args()

    client = ApcoreClient(base_url=args.base_url)
    line("服务地址", args.base_url)

    print("\n== A. 说过的约束要能被接口查到 ==")
    client.run_and_wait(f"任务：修一个登录缺陷。{CONSTRAINT}", dry=True, poll=0.5, timeout=180)

    listed = client.list_constraints()
    matched = [c for c in listed if "必须先跑回归" in c.text]
    line("台账条目数", len(listed))
    check("接口能查到刚说过的约束", bool(matched), matched[0].id if matched else "没找到")
    if not matched:
        print("\n结论：未通过——约束没进台账")
        return 1

    entry_id = matched[0].id
    check("条目带指纹（去重靠它）", bool(matched[0].fingerprint))

    print("\n== B. 撤销走接口 ==")
    revoked = client.revoke_constraint(entry_id)
    check("撤销返回一条撤销记录", revoked.replaces == entry_id)

    active = client.list_constraints()
    check("撤销后不在生效清单里", all(c.id != entry_id for c in active))

    everything = client.list_constraints(include_all=True)
    check("撤销是追加记录，历史没被删", any(c.id == entry_id for c in everything))

    print("\n== C. 撤销不等于永久禁止 ==")
    client.run_and_wait(f"任务：修一个登录缺陷。{CONSTRAINT}", dry=True, poll=0.5, timeout=180)
    again = client.list_constraints()
    check("再说一次，约束又被接回台账", any("必须先跑回归" in c.text for c in again))

    if args.home:
        ledger = Path(args.home) / "constraints.md"
        check("台账文件落在租户目录里", ledger.exists(), str(ledger))

    print()
    if _failures:
        print(f"结论：未通过（{len(_failures)} 项失败）—— " + "；".join(_failures))
        return 1
    print("结论：全部通过——约束说一次就进台账，外部系统查得到、撤得掉，撤销留痕不删历史。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
