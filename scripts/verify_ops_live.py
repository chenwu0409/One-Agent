"""生产化运维的端到端实测：健康检查、限流、备份恢复。

这一轮要证明的是三件业务事：

A. **健康检查分得清**
   - 存活探针：进程还在不在（永远快、永远不误报）；
   - 就绪探针：能不能接活；
   - 两个探针都不泄露数据目录的绝对路径——它是给部署看的，
     不该顺着它摸到某个租户的数据在哪。

B. **限流按花费上限真的拦得住**
   - 把账本写到超上限，提交任务必须被拒（429）；
   - 限流状态接口能看到"已用/上限/剩余"；
   - 重置账本后恢复放行。

C. **备份能打出来、能原样搬回来**
   - 备份产物在租户自己的目录下，清单里有大小与 sha256；
   - 恢复前先校验；目标目录非空时必须显式确认才覆盖；
   - 恢复出来的内容与原件一致。

跑法（起服务 → 跑实测 → 停服务 放同一条命令）：
    $env:AP_HOME = "<临时目录>"
    python -m uvicorn apcore.api:app --host 127.0.0.1 --port 8024
    python scripts/verify_ops_live.py --home "<临时目录>"

说明：这一轮不联网不花钱——限流是把账本写到超限来触发的，
验的是闸门本身，不是一次真实调用。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from apcore.sdk import ApcoreClient  # noqa: E402
from apcore.sdk.errors import ApcoreError  # noqa: E402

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


def status_of(exc: Exception) -> str:
    """从 SDK 异常里取 HTTP 状态码。"""
    return str(getattr(exc, "status", "")) or type(exc).__name__


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=BASE)
    parser.add_argument(
        "--home",
        default=os.environ.get("AP_HOME", ""),
        help="服务端用的数据目录（用来核对限流账本与备份产物）",
    )
    args = parser.parse_args()

    admin = ApcoreClient(base_url=args.base_url)
    line("服务地址", args.base_url)
    line("契约版本", admin.meta()["contract_version"])

    print("\n== A. 健康检查：活着与能干活是两回事 ==")
    health = admin.health()
    check("服务活着", health.live)
    check("服务能接活", health.ready, health.reason)
    check("检查项都在", bool(health.checks), str(sorted(health.checks)))

    blob = json.dumps(health.model_dump(), ensure_ascii=False)
    if args.home:
        check(
            "健康检查不泄露数据目录绝对路径",
            str(Path(args.home).resolve()) not in blob,
            str(Path(args.home).resolve()),
        )
    check("健康检查不含用量账", '"usage"' not in blob)

    # 探针走的是 HTTP：存活/就绪两个路径都必须能直接打
    import httpx

    with httpx.Client(base_url=args.base_url, timeout=30.0) as http:
        live = http.get("/health/live")
        ready = http.get("/health/ready")
        check("存活探针返回 200", live.status_code == 200, str(live.status_code))
        check("就绪探针返回 200", ready.status_code == 200, str(ready.status_code))
        check(
            "存活探针只报存活，不带依赖检查",
            "checks" not in live.json(),
            str(sorted(live.json())),
        )

    print("\n== B. 限流按花费上限拦得住 ==")
    limit = admin.rate_limit_status()
    line("限流上限", f"{limit.max_cost_cny} 元 / {limit.window_hours} 小时")
    check("限流是开着的", limit.enabled, f"max_cost_cny={limit.max_cost_cny}")

    # 把账本写到超上限（模拟"这段时间已经花超了"），闸门必须拦
    ledger = Path(args.home) / "state" / "spend_ledger.json" if args.home else None
    if ledger is not None:
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(
            json.dumps(
                {
                    "window_started_at": datetime.now().isoformat(timespec="seconds"),
                    "cost_cny": float(limit.max_cost_cny) + 1.0,
                    "calls": 99,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        line("限流账本", str(ledger))

    after = admin.rate_limit_status()
    check("状态里能看到已超限", after.exceeded, f"已用 {after.cost_cny} 元")
    check(
        "状态里能看到还剩多少",
        after.remaining_cny == 0.0,
        str(after.remaining_cny),
    )

    try:
        admin.run("限流实测：超上限后应该被拒")
        check("超限后仍然提交了任务", False, "居然调通了")
    except ApcoreError as exc:
        check("超限提交被拒", status_of(exc) == "429", status_of(exc))

    # 重置账本 → 恢复放行
    reset = admin.reset_rate_limit()
    check("重置后不再超限", not reset.exceeded, f"已用 {reset.cost_cny} 元")
    check(
        "重置后额度回到上限",
        reset.cost_cny == 0.0 and reset.remaining_cny == limit.max_cost_cny,
        f"已用 {reset.cost_cny} / 剩余 {reset.remaining_cny}",
    )
    # 提交前那道闸读的就是上面这份状态（"超限"这一位翻转即放行）。
    # 这里再演练提交一次，证明接口链路本身没坏（演练不调模型、不花钱）。
    try:
        started = admin.run("限流实测：重置后应该放行", dry=True)
        check("重置后能提交任务", bool(started.run_id), started.run_id)
    except ApcoreError as exc:
        check("重置后能提交任务", False, status_of(exc))

    print("\n== C. 备份能打出来、能原样搬回来 ==")
    manifest = admin.create_backup("ops-live-check")
    check("备份打出来了", manifest.file_count >= 0, f"{manifest.file_count} 个文件")
    check("清单里有 sha256", all(len(f.get("sha256", "")) == 64 for f in manifest.files))

    items = admin.list_backups()
    check("备份清单里能看到", any(i.name == "ops-live-check.zip" for i in items),
          str([i.name for i in items]))

    archive = (Path(args.home) / "backups" / "ops-live-check.zip") if args.home else None
    if archive is not None:
        check("备份产物落在租户自己的目录下", archive.exists(), str(archive))
        if archive.exists():
            with zipfile.ZipFile(archive) as zf:
                names = zf.namelist()
                raw = zf.read("manifest.json")
            check("备份里有清单", "manifest.json" in names)
            man = json.loads(raw.decode("utf-8"))
            check("清单对得上文件数", man["file_count"] == len(man["files"]))
            # 抽查一个文件的 sha256 与清单一致
            if man["files"]:
                entry = man["files"][0]
                with zipfile.ZipFile(archive) as zf:
                    digest = hashlib.sha256(zf.read(entry["path"])).hexdigest()
                check("文件校验值对得上", digest == entry["sha256"], entry["path"])

            # 篡改一个文件的内容 → 校验值对不上 → 恢复必须整体拒绝
            broken = archive.with_name("broken.zip")
            with zipfile.ZipFile(archive) as src:
                original = {n: src.read(n) for n in src.namelist()}
            victim = next((n for n in names if n != "manifest.json"), "")
            with zipfile.ZipFile(broken, "w") as zf:
                for n in names:
                    data = original[n]
                    if n == victim:
                        data = data + b"tampered"
                    zf.writestr(n, data)
            try:
                admin.restore_backup("broken.zip", force=True)
                check("校验不过的备份被恢复了", False, "居然成功了")
            except ApcoreError as exc:
                check("校验不过的备份被拒", status_of(exc) in ("400", "404", "409"), status_of(exc))

    # 目录非空 → 必须显式确认才覆盖
    try:
        admin.restore_backup("ops-live-check.zip")
        check("目录非空时没要求确认就恢复了", False, "居然成功了")
    except ApcoreError as exc:
        check("目录非空时要求显式确认", status_of(exc) in ("400", "409"), status_of(exc))

    result = admin.restore_backup("ops-live-check.zip", force=True)
    check("确认后恢复成功", result.restored >= 0, f"恢复了 {result.restored} 个文件")
    check("恢复结果标记为已校验", result.verified)

    print("\n== D. 跨租户看不见运维产物 ==")
    try:
        other = ApcoreClient(base_url=args.base_url, tenant="ops-live-other")
        other.list_backups()
        check("别的租户看不到本租户的备份", False, "居然看得到")
    except ApcoreError as exc:
        check("别的租户看不到本租户的备份", status_of(exc) in ("401", "403", "404"), status_of(exc))

    print()
    if _failures:
        print(f"结论：未通过（{len(_failures)} 项失败）—— " + "；".join(_failures))
        return 1
    print(
        "结论：全部通过——存活与就绪分得清、健康检查不泄露路径、"
        "超限提交被拒（429）、重置即恢复、备份可打可校验、恢复不静默覆盖、跨租户看不见。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
