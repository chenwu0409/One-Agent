"""访问令牌签发与吊销的端到端实测。

这轮要证明的是一件业务事：**令牌从签发到收回去，全程都管得住。**
验证方式是把整条链路对着真实 HTTP 服务跑一遍：

A. 真实服务（真服务端、真 HTTP）
   1. 签发一把令牌，拿到明文；
   2. 换一把新令牌（客户端带令牌）去调接口——能通，身份与权限都对；
   3. 台账里能看到这把令牌，但**落盘文件里没有明文**；
   4. 这把令牌拿去指别的租户——被拒；
   5. 吊销它——下一次调用就失败（401），另一把令牌照常能用；
   6. 签一把已经过期的令牌——立刻就用不了；
   7. 签发与吊销都留下审计流水。

跑法：
    # 1) 起服务（另开一个终端；建议指向一个临时数据目录，别污染真实 .agent/）
    $env:AP_HOME = "<临时目录>"
    python -m uvicorn apcore.api:app --host 127.0.0.1 --port 8018
    # 2) 跑实测（--home 指向同一个数据目录）
    python scripts/verify_tokens_live.py --home "<临时目录>"

说明：这一轮不碰模型，不联网不花钱——验的是令牌这一层本身。
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from apcore.sdk import ApcoreClient  # noqa: E402
from apcore.sdk.errors import ApcoreError  # noqa: E402

BASE = "http://127.0.0.1:8018"

_failures: list[str] = []


def line(title: str, value: object) -> None:
    print(f"{title}: {value}")


def check(label: str, ok: bool, detail: str = "") -> bool:
    mark = "[PASS]" if ok else "[FAIL]"
    print(f"  {mark} {label}" + (f"  {detail}" if detail else ""))
    if not ok:
        _failures.append(label)
    return ok


def status_of(exc: Exception) -> str:
    """从 SDK 异常里取 HTTP 状态码。"""
    return str(getattr(exc, "status", "")) or type(exc).__name__


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=BASE)
    parser.add_argument(
        "--home",
        default=os.environ.get("AP_HOME", ""),
        help="服务端用的数据目录（用来核对台账与审计文件）",
    )
    args = parser.parse_args()

    admin = ApcoreClient(base_url=args.base_url)
    line("服务地址", args.base_url)
    line("契约版本", admin.meta()["contract_version"])

    print("\n== A. 签发出来的令牌要能用 ==")
    issued = admin.issue_token(
        principal="svc-live", scopes=["run", "read"], label="实测令牌", ttl_days=30
    )
    secret = issued.secret
    line("令牌号", issued.token.id)
    line("权限范围", issued.token.scopes)
    check("签发返回了明文", bool(secret))
    check("明文只在这一次返回", issued.token.masked and secret not in issued.token.masked)

    # 换一把带令牌的客户端去调——这才是真实接入方的用法
    # （用需要身份的接口：/v1/meta 是不认身份的元信息接口，验不了鉴权）
    with ApcoreClient(base_url=args.base_url, token=secret) as client:
        client.threads()
        check("新令牌能通过鉴权", True)
        try:
            client.list_tokens()
            check("权限范围真的被管住了", False, "只给了 run/read 却能看令牌台账")
        except ApcoreError as exc:
            check("权限范围真的被管住了", status_of(exc) == "403", status_of(exc))

    listed = admin.list_tokens()
    check("台账里能看到这把令牌", any(t.id == issued.token.id for t in listed))
    check(
        "台账视图里没有明文",
        all(secret not in str(t.model_dump()) for t in listed),
    )

    print("\n== B. 令牌不跨租户 ==")
    try:
        ApcoreClient(base_url=args.base_url, token=secret, tenant="other").threads()
        check("令牌被拿去用别的租户了", False, "居然调通了")
    except ApcoreError as exc:
        check("令牌跨租户被拒", status_of(exc) in ("401", "403"), status_of(exc))

    print("\n== C. 吊销即时生效 ==")
    second = admin.issue_token(principal="svc-live-2", scopes=["read"], label="留着的")
    admin.revoke_token(issued.token.id)
    try:
        with ApcoreClient(base_url=args.base_url, token=secret) as client:
            client.threads()
        check("吊销后还能用", False, "居然调通了")
    except ApcoreError as exc:
        check("吊销后立即失效", status_of(exc) == "401", status_of(exc))

    with ApcoreClient(base_url=args.base_url, token=second.secret) as client:
        try:
            client.threads()
            check("另一把令牌不受影响", True)
        except ApcoreError as exc:
            check("另一把令牌不受影响", False, status_of(exc))

    print("\n== D. 过期令牌立刻用不了 ==")
    past = (datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds")
    expired = admin.issue_token(principal="svc-expired", scopes=["read"], expires_at=past)
    try:
        with ApcoreClient(base_url=args.base_url, token=expired.secret) as client:
            client.threads()
        check("过期令牌还能用", False, "居然调通了")
    except ApcoreError as exc:
        check("过期令牌立刻失效", status_of(exc) == "401", status_of(exc))

    print("\n== E. 落盘与留痕 ==")
    if args.home:
        home = Path(args.home)
        ledger = home / "tokens.json"
        check("令牌台账落在租户目录里", ledger.exists(), str(ledger))
        if ledger.exists():
            raw = ledger.read_text(encoding="utf-8")
            check("台账里没有明文", secret not in raw and second.secret not in raw)
            check("台账里存的是哈希", '"hash"' in raw)
        audit = home / "trace" / "audit.jsonl"
        check("审计流水存在", audit.exists(), str(audit))
        if audit.exists():
            events = {
                line.split('"event":')[1].split(",")[0].strip().strip('"')
                for line in audit.read_text(encoding="utf-8").splitlines()
                if '"event":' in line
            }
            check("签发与吊销都留痕", {"token.issued", "token.revoked"} <= events, str(sorted(events)))
    else:
        print("  （没给 --home，跳过落盘与留痕核对）")

    print()
    if _failures:
        print(f"结论：未通过（{len(_failures)} 项失败）—— " + "；".join(_failures))
        return 1
    print("结论：全部通过——令牌签发即可用、跨租户被拒、吊销即失效、过期即失效、明文不落盘、留痕可查。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
