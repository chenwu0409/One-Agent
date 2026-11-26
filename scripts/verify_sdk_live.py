"""对外 SDK 的端到端实测（真实 HTTP 服务 + 真实进程）。

跑法：
    python -m uvicorn apcore.api:app --host 127.0.0.1 --port 8012
    python scripts/verify_sdk_live.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from apcore.sdk import ApcoreClient, NotFoundError, UnauthenticatedError  # noqa: E402

BASE = "http://127.0.0.1:8012"


def line(title: str, value: object) -> None:
    print(f"{title}: {value}")


def main() -> int:
    client = ApcoreClient(base_url=BASE)

    meta = client.meta()
    line("契约版本", meta["contract_version"])
    line("状态集合", ",".join(meta["statuses"]))
    line("事件类型数", len(meta["event_types"]))

    # 跑一个任务并等到结果（离线假模型，不联网不花钱）
    result = client.run_and_wait("读一下项目说明", dry=True, poll=0.5, timeout=120)
    line("运行状态", result.status)
    line("答复片段", (result.answer or "")[:40])

    threads = client.threads()
    line("本租户线程数", len(threads.items) if hasattr(threads, "items") else len(threads))

    state = client.thread_state(result.run_id)
    line("线程消息数", len(state.messages))
    line("线程存在", state.exists)

    usage = client.usage()
    line("用量租户", usage.tenant)
    line("用量调用数", usage.calls)

    approvals = client.approvals()
    line("待批条数", len(approvals))

    # 令牌不对 → 类型化的未授权错误
    bad = ApcoreClient(base_url=BASE, token="wrong-token")
    try:
        bad.threads()
        line("错误令牌", "未拒绝（有问题）")
    except UnauthenticatedError as exc:
        line("错误令牌", f"已拒绝：{exc.code} / {exc.message}")

    # 不存在的线程 → 类型化的不存在错误（跨租户访问也是这个结果）
    try:
        client.thread_state("no-such-thread")
        line("不存在的线程", "未报错（有问题）")
    except NotFoundError as exc:
        line("不存在的线程", f"已报错：{exc.code} / {exc.message}")

    # 事件流
    events = []
    for ev in client.events(result.run_id):
        events.append(ev.type)
        if ev.type in ("run.done", "run.failed"):
            break
    line("收到事件", ",".join(events[:8]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
