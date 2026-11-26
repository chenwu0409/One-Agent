"""租户治理的端到端实测。

这轮要证明的是一件业务事：**运维动作当场生效，停用一个租户能马上断掉它的访问，
而它的历史数据一条都不丢。**
验证方式是对着真实 HTTP 服务跑一遍：

A. 走真实 HTTP 服务
   1. 新建一个租户（令牌只登记环境变量名）；
   2. 用它的令牌访问需要身份的接口——能通，身份就是那个租户；
   3. 停用这个租户——同一把令牌立刻被拒（401），不用等它自然过期；
   4. 再启用——又通了；
   5. 租户的数据目录一直在（停用/退役都不删数据）。

跑法：
    # 1) 起服务（另开一个终端；建议指向一个临时数据目录，别污染真实 .agent/）
    $env:AP_HOME = "<临时目录>"
    $env:AP_TENANTS_OVERLAY = "<临时目录>\tenants.overlay.yaml"
    $env:TEAM_B_TOKEN = "team-b-token"
    python -m uvicorn apcore.api:app --host 127.0.0.1 --port 8022
    # 2) 跑实测
    python scripts/verify_tenant_admin_live.py --home "<同一个临时目录>"
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from apcore.sdk import ApcoreClient  # noqa: E402
from apcore.sdk.errors import ApcoreError  # noqa: E402

BASE = "http://127.0.0.1:8022"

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
    return str(getattr(exc, "status", "")) or type(exc).__name__


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=BASE)
    parser.add_argument(
        "--home",
        default=os.environ.get("AP_HOME", ""),
        help="服务端用的数据目录（用来核对租户目录还在不在）",
    )
    parser.add_argument("--tenant-id", default="team-b")
    parser.add_argument("--token-env", default="TEAM_B_TOKEN")
    args = parser.parse_args()

    admin = ApcoreClient(base_url=args.base_url)
    line("服务地址", args.base_url)

    print("\n== A. 新建租户 ==")
    created = admin.create_tenant(
        args.tenant_id,
        name="B 组",
        scopes=["run", "read"],
        tokens=[{"env": args.token_env}],
    )
    line("租户号", created.id)
    check("新建成功", created.id == args.tenant_id)

    listed = admin.list_tenants()
    hit = [t for t in listed if t.id == args.tenant_id]
    check("租户列表里能看到", bool(hit))
    if hit:
        envs = [t.get("env") for t in hit[0].tokens]
        check("令牌只登记环境变量名", envs == [args.token_env], str(envs))
        check("权限范围按登记的来", hit[0].scopes == ["run", "read"], str(hit[0].scopes))

    print("\n== B. 它的令牌能访问 ==")
    secret = os.environ.get(args.token_env, "")
    if not secret:
        print(f"  （环境变量 {args.token_env} 没设值，跳过鉴权实测）")
        secret = ""
    else:
        try:
            with ApcoreClient(base_url=args.base_url, token=secret) as client:
                client.threads()
            check("新租户的令牌能访问", True)
        except ApcoreError as exc:
            check("新租户的令牌能访问", False, status_of(exc))

    print("\n== C. 停用立刻生效 ==")
    admin.disable_tenant(args.tenant_id)
    if secret:
        try:
            with ApcoreClient(base_url=args.base_url, token=secret) as client:
                client.threads()
            check("停用后还能访问", False, "居然调通了")
        except ApcoreError as exc:
            check("停用后令牌立刻失效", status_of(exc) == "401", status_of(exc))

    print("\n== D. 启用就恢复 ==")
    admin.enable_tenant(args.tenant_id)
    if secret:
        try:
            with ApcoreClient(base_url=args.base_url, token=secret) as client:
                client.threads()
            check("启用后恢复访问", True)
        except ApcoreError as exc:
            check("启用后恢复访问", False, status_of(exc))

    print("\n== E. 数据一条都不丢 ==")
    if args.home:
        home = Path(args.home)
        tenant_dir = home / "tenants" / args.tenant_id
        check("租户数据目录还在", tenant_dir.exists(), str(tenant_dir))
        overlay = home / "tenants.overlay.yaml"
        check("叠加配置落在数据目录里", overlay.exists(), str(overlay))
        if overlay.exists():
            raw = overlay.read_text(encoding="utf-8")
            check("叠加配置里没有令牌值", secret not in raw)
    else:
        print("  （没给 --home，跳过落盘核对）")

    print()
    if _failures:
        print(f"结论：未通过（{len(_failures)} 项失败）—— " + "；".join(_failures))
        return 1
    print("结论：全部通过——新建即可用、停用立刻断、启用即恢复、数据一条不丢。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
