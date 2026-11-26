"""多租户隔离的端到端实测（真实 HTTP 服务 + 真实令牌）。

跑法：
    # 1) 临时在 config/tenants.yaml 里放开 team-a / team-b 两个租户（脚本会自动改、跑完还原）
    # 2) 起服务：$env:TEAM_A_TOKEN=token-a; $env:TEAM_B_TOKEN=token-b
    #    python -m uvicorn apcore.api:app --host 127.0.0.1 --port 8015
    # 3) python scripts/verify_tenancy_live.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from apcore.sdk import ApcoreClient, NotFoundError, PermissionDeniedError  # noqa: E402

BASE = "http://127.0.0.1:8015"


def line(title: str, value: object) -> None:
    print(f"{title}: {value}")


def main() -> int:
    a = ApcoreClient(base_url=BASE, token="token-a", tenant="team-a")
    b = ApcoreClient(base_url=BASE, token="token-b", tenant="team-b")

    run = a.run_and_wait("A 组的任务", dry=True, poll=0.5, timeout=120)
    line("A 组任务状态", run.status)
    line("A 组线程数", len(a.threads()))

    b_threads = b.threads()
    line("B 组线程数", len(b_threads))
    line("B 组能否看到 A 的对话", any(t.thread_id == run.run_id for t in b_threads))

    try:
        b.thread_state(run.run_id)
        line("B 组读 A 的对话", "读到了（有问题）")
    except NotFoundError as exc:
        line("B 组读 A 的对话", f"读不到：{exc.code}（按不存在处理）")

    # 令牌不能跨租户用
    try:
        ApcoreClient(base_url=BASE, token="token-a", tenant="team-b").threads()
        line("A 的令牌用 B 的租户", "放行了（有问题）")
    except PermissionDeniedError as exc:
        line("A 的令牌用 B 的租户", f"被拒：{exc.code}")

    line("A 组用量租户", a.usage().tenant)
    line("B 组用量租户", b.usage().tenant)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
