"""预授权面板的真服务实测（阶段 10）。

对着**真的 HTTP 服务**跑一遍，证明控制台上那件事真的能办成：
能登记、能看、能撤销；超范围的动作被本地拒。

跑法：
    # 1) 起服务（另开终端；指向临时目录，别污染真的 .agent/）
    $env:AP_HOME = "<临时目录>"
    python -m uvicorn apcore.api:app --host 127.0.0.1 --port 8025
    # 2) 跑实测
    python scripts/verify_preauth_live.py --home "<同一个临时目录>"
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

BASE = "http://127.0.0.1:8025"

_failures: list[str] = []


def check(label: str, ok: bool, detail: str = "") -> bool:
    mark = "[PASS]" if ok else "[FAIL]"
    print(f"  {mark} {label}" + (f"  {detail}" if detail else ""))
    if not ok:
        _failures.append(label)
    return ok


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", default="", help="服务用的临时数据目录")
    args = parser.parse_args()
    if args.home:
        os.environ["AP_HOME"] = args.home

    from apcore.sdk import ApcoreClient

    client = ApcoreClient(base_url=BASE)

    print("A. 页面与薄客户端")
    import urllib.request

    with urllib.request.urlopen(BASE + "/", timeout=10) as resp:
        html = resp.read().decode("utf-8")
    check("首页能出", "数字分身" in html)
    check("有预授权标签页", 'id="tab-preauth"' in html and 'id="panel-preauth"' in html)
    with urllib.request.urlopen(BASE + "/static/ap-client.js", timeout=10) as resp:
        js = resp.read().decode("utf-8")
    for method in ("preauthList", "preauthRegister", "preauthRevoke", "preauthCheck"):
        check(f"薄客户端有 {method}", method in js)

    print("B. 登记")
    item = client.preauth_register(
        scope=["maef.submit"],
        expires_at="2099-12-31",
        source="真服务实测",
        max_calls=2,
    )
    check("登记成功且有编号", bool(item.id), item.id)
    check("登记内容可回读", item.source == "真服务实测" and item.max_calls == 2)

    print("C. 看")
    listed = client.preauth_list()
    check("台账里看得到", any(x.id == item.id for x in listed))
    check("范围记着", item.scope == ["maef.submit"])

    print("D. 超范围被拒")
    out = client.preauth_check("maef.run", preauth_id=item.id)
    check("范围外动作被拒", out["allowed"] is False, out.get("reason", ""))
    ok = client.preauth_check("maef.submit", preauth_id=item.id)
    check("范围内动作放行", ok["allowed"] is True)

    print("E. 撤销")
    revoked = client.preauth_revoke(item.id, reason="实测收尾")
    check("撤销成功", revoked.revoked is True)
    after = client.preauth_check("maef.submit", preauth_id=item.id)
    check("撤销后立刻不认", after["allowed"] is False)

    print()
    if _failures:
        print(f"结论：{len(_failures)} 项失败 —— " + "；".join(_failures))
        return 1
    print("结论：全部通过——控制台上预授权这件事真的能办成。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
