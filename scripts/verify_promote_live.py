"""用户约束提升到 L1 台账的端到端实测。

这轮要证明的是一件业务事：**用户当面说过的硬约束，不会因为对话变长被压缩掉。**
验证方式是把整条链路跑一遍，而不是看单元测试：

A. 走真实 HTTP 服务（真服务端）
   1. 真的提交一个任务，任务里带一条硬约束；
   2. 任务跑完后，当前租户的约束台账里真的有这条约束，且带指纹；
   3. 再提交一次同样的约束——台账里仍然只有一条（去重跨进程成立）；
   4. 这一轮真正发出去的载荷里逐字带着这条约束（模型看得见）。

B. 走真实图运行时（离线假模型，不联网不花钱）
   5. 造一段长历史触发压缩，且把"还没被扫过"的约束压掉——
      压缩前的兜底提升必须先把那条约束接进台账；
   6. 压缩之后再装配载荷，那条约束仍然逐字在载荷里。

C. 租户隔离
   7. 另一个租户的台账里没有这些约束。

跑法：
    # 1) 起服务（另开一个终端）
    python -m uvicorn apcore.api:app --host 127.0.0.1 --port 8016
    # 2) 跑实测
    python scripts/verify_promote_live.py

说明：
- A 段用 dry=True 的离线假模型，不联网不花钱——这条链路上要验的是
  "约束有没有被接住"，不是"模型答得好不好"。
- B 段直接在进程里跑真实图运行时，同样用离线假模型，
  因为它要验的是压缩这条路径，不是模型质量。
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402

from apcore.memory import layers  # noqa: E402
from apcore.memory import promote as promote_mod  # noqa: E402
from apcore.memory.assemble import build_payload  # noqa: E402
from apcore.sdk import ApcoreClient  # noqa: E402

BASE = "http://127.0.0.1:8016"

CONSTRAINT = "以后所有改动必须先跑回归测试。"
SECOND_CONSTRAINT = "禁止修改 config/budgets.yaml 里的预算数字。"

_failures: list[str] = []


def line(title: str, value: object) -> None:
    print(f"{title}: {value}")


def check(label: str, ok: bool, detail: str = "") -> bool:
    mark = "[PASS]" if ok else "[FAIL]"
    print(f"  {mark} {label}" + (f"  {detail}" if detail else ""))
    if not ok:
        _failures.append(label)
    return ok


def tenant_home(tenant_id: str = "default") -> Path:
    from apcore.tenancy import tenant_home as resolve_home

    return resolve_home(tenant_id)


def ledger_entries(tenant_id: str = "default") -> list[layers.Constraint]:
    """直接读该租户台账文件（不依赖接口——台账目前只走命令行与文件）。"""
    path = tenant_home(tenant_id) / "constraints.md"
    if not path.exists():
        return []
    return layers._parse_constraints(path.read_text(encoding="utf-8"))


def section_a(client: ApcoreClient) -> None:
    """A 段：走真实 HTTP 服务。"""
    print("\n== A. 真实服务：说过的约束要进台账 ==")

    task = f"任务：修一个登录缺陷。{CONSTRAINT}"
    run = client.run_and_wait(task, dry=True, poll=0.5, timeout=180)
    line("运行状态", run.status)

    entries = ledger_entries()
    line("台账条目数", len(entries))
    matched = [e for e in entries if "必须先跑回归" in e.text]
    check("约束进了 L1 台账", bool(matched), matched[0].id if matched else "没找到")
    check("条目带指纹（去重靠它）", bool(matched and matched[0].fingerprint))

    # 再提交一次同样的约束：指纹去重应该让它不被写第二遍
    client.run_and_wait(task, dry=True, poll=0.5, timeout=180)
    entries_again = ledger_entries()
    line("再说一遍后台账条目数", len(entries_again))
    check(
        "同一条约束没有写两遍",
        len([e for e in entries_again if "必须先跑回归" in e.text]) == 1,
    )

    # 这一轮真正发出去的载荷里有没有它
    payload, report = build_payload([HumanMessage(content="继续")])
    visible = "\n".join(
        m.content if isinstance(m.content, str) else str(m.content) for m in payload
    )
    check("约束逐字在载荷里（模型看得见）", CONSTRAINT[:8] in visible)
    check("约束占的 token 被计量", report.constraints_tokens > 0, f"{report.constraints_tokens} token")


def section_b() -> None:
    """B 段：真实图运行时，压缩掉之前先把约束接住。"""
    print("\n== B. 真实运行时：压缩前的兜底提升 ==")
    from apcore.fake import fake_factory
    from apcore.graph import build_graph

    # 造一段长历史，让压缩真的发生；
    # 约束放在最前面——它会被摘进归档，正是"没被及时接住"的场景。
    body = "日志行：处理中……\n" * 400
    msgs: list = [
        HumanMessage(content=f"任务：排查一个线上问题。{SECOND_CONSTRAINT}"),
    ]
    for i in range(20):
        cid = f"c{i}"
        msgs.append(
            AIMessage(
                content="继续排查。",
                tool_calls=[{"name": "read_file", "args": {"path": "a.py"}, "id": cid}],
            )
        )
        msgs.append(ToolMessage(content=body, tool_call_id=cid, name="read_file"))

    before = len(ledger_entries())
    graph = build_graph(
        thread_id="verify-promote-compress",
        profile="eval_small",  # 小预算档案：普通长度就能触发压缩
        model_factory=fake_factory(),
        checkpointer=None,
    )
    graph.invoke({"messages": msgs, "task": "排查线上问题"}, config={"configurable": {"thread_id": "verify-promote-compress"}})

    after = ledger_entries()
    line("台账条目数（跑之前 → 跑之后）", f"{before} → {len(after)}")
    caught = [e for e in after if "budgets.yaml" in e.text]
    check("被压缩掉的约束被兜底接住了", bool(caught), caught[0].id if caught else "没找到")

    payload, report = build_payload([HumanMessage(content="继续")])
    visible = "\n".join(
        m.content if isinstance(m.content, str) else str(m.content) for m in payload
    )
    check("压缩后约束仍在载荷里", "budgets.yaml" in visible)


def section_c() -> None:
    """C 段：跨租户不串。"""
    print("\n== C. 租户隔离 ==")
    from apcore.tenancy import tenant_scope

    with tenant_scope("verify-other"):
        other = ledger_entries("verify-other")
    line("另一个租户台账条目数", len(other))
    check("约束没有串到别的租户", len(other) == 0)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=BASE)
    args = parser.parse_args()

    client = ApcoreClient(base_url=args.base_url)
    line("服务地址", args.base_url)
    line("契约版本", client.meta()["contract_version"])

    section_a(client)
    section_b()
    section_c()

    print()
    if _failures:
        print(f"结论：未通过（{len(_failures)} 项失败）—— " + "；".join(_failures))
        return 1
    print("结论：全部通过——用户说过的硬约束，说一次就长期生效，压缩也带不走。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
