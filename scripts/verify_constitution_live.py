"""宪法人工提升通道的端到端实测。

这轮要证明的是一件业务事：**人能安全地把一条约束升级成宪法条款，
而系统自己永远不会偷偷改宪法。**
验证方式是对着真实 HTTP 服务跑一遍：

A. 走真实 HTTP 服务
   1. 提议一条宪法条款——接口能提议，宪法一个字都没变；
   2. 确认这条提议——条款真的进了宪法，并记下了条款号；
   3. 改动前的旧版整份留了快照；
   4. 提交一个带硬约束的任务（自动提升跑一遍）——宪法逐字不变。

跑法：
    # 1) 起服务（另开一个终端；建议指向一个临时数据目录，别污染真实 .agent/）
    $env:AP_HOME = "<临时目录>"
    python -m uvicorn apcore.api:app --host 127.0.0.1 --port 8021
    # 2) 跑实测
    python scripts/verify_constitution_live.py --home "<临时目录>"
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from apcore.sdk import ApcoreClient  # noqa: E402

BASE = "http://127.0.0.1:8021"

CLAUSE = "以后所有对外发布必须先问人。"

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
        help="服务端用的数据目录（用来核对宪法文件与快照）",
    )
    args = parser.parse_args()

    client = ApcoreClient(base_url=args.base_url)
    line("服务地址", args.base_url)

    home = Path(args.home) if args.home else None
    constitution_path = home / "constitution.md" if home else None

    before_text = client.constitution().text
    before_file = constitution_path.read_text(encoding="utf-8") if constitution_path and constitution_path.exists() else ""

    print("\n== A. 提议不等于写入 ==")
    proposal = client.propose_constitution(CLAUSE, source="实测")
    line("提议号", proposal.id)
    check("提议状态是待确认", proposal.status == "待确认")
    after_text = client.constitution().text
    check("提议没有改宪法", after_text == before_text)

    listed = client.list_constitution_proposals()
    check("提议台账里能查到", any(p.id == proposal.id for p in listed))

    print("\n== B. 确认才写进宪法 ==")
    applied = client.apply_constitution_proposal(proposal.id)
    line("写入条款号", applied.applied_clause)
    check("条款号有值", bool(applied.applied_clause))
    final_text = client.constitution().text
    check("宪法里真的有这条条款", CLAUSE in final_text)
    check("写进宪法的是逐字原文", CLAUSE in final_text)

    print("\n== C. 改动前的旧版留了快照 ==")
    if home:
        snapshots = sorted((home / "history" / "constitution").glob("constitution-*.md"))
        check("快照文件存在", bool(snapshots), str(snapshots[0]) if snapshots else "没有")
        if snapshots and before_file:
            check(
                "快照内容就是改动前的宪法",
                snapshots[0].read_text(encoding="utf-8") == before_file,
            )
    else:
        print("  （没给 --home，跳过快照核对）")

    print("\n== D. 自动流程永远不碰宪法 ==")
    client.run_and_wait(
        "任务：修一个登录缺陷。以后所有改动必须先跑回归测试。",
        dry=True,
        poll=0.5,
        timeout=180,
    )
    after_auto = client.constitution().text
    check("自动提升之后宪法逐字不变", after_auto == final_text)
    constraints = client.list_constraints()
    check(
        "自动提升写的是 L1 约束台账，不是宪法",
        any("必须先跑回归" in c.text for c in constraints),
    )

    print()
    if _failures:
        print(f"结论：未通过（{len(_failures)} 项失败）—— " + "；".join(_failures))
        return 1
    print("结论：全部通过——人能安全地把约束升级成宪法条款，系统自己永远不会改宪法。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
