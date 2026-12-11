"""备好一次真实模型端到端验收要用的东西：默认执行授权 + 两个一次性个人令牌。

- 默认执行授权：优先沿用 `config/tenants.yaml` 里已经配好的那一条；没有就新登记一条，
  并把要写进配置的片段打印出来（配置改不改由人决定，脚本不擅自改）。
- 令牌：客户（读＋跑）与放行人（读＋跑＋批准），一天后过期。
- 密钥只写到**仓库之外**的文件里，终端只打印编号，不打印明文。

用法：
    .venv\\Scripts\\python.exe scripts\\prepare_real_e2e.py --tokens 50000000
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from apcore import preauth, tenancy, tokens  # noqa: E402


def configured_grant() -> str:
    """配置里写明的默认执行授权（没有就返回空）。"""
    try:
        tenant = tenancy.load_tenants().get("default")
    except Exception:  # noqa: BLE001 配置读不出来就当没有
        return ""
    authorization = getattr(tenant, "default_authorization", None)
    return str(getattr(authorization, "preauth_id", "") or "")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenant", default="default")
    parser.add_argument("--tokens", type=int, default=50_000_000, help="模型预授权的 token 上限")
    parser.add_argument("--expires", default="", help="预授权到期日（YYYY-MM-DD），默认明天")
    parser.add_argument("--out", default=str(Path.home() / "AppData/Local/Temp/opencode/real_e2e_secrets.json"))
    args = parser.parse_args()

    grant_id = configured_grant()
    if grant_id:
        grant = preauth.get(grant_id, tenant_id=args.tenant)
        print(f"沿用配置里的默认执行授权：{grant.id}（范围 {grant.scope}，到期 {grant.expires_at}）")
    else:
        expires = args.expires or "2026-12-12"
        grant = preauth.register(
            scope=["model.*"], expires_at=expires,
            source="真实模型端到端验收（所有者授权）",
            max_tokens=args.tokens, granted_by="local", tenant_id=args.tenant,
        )
        print(f"新登记默认执行授权：{grant.id}（token 上限 {grant.max_tokens}，到期 {grant.expires_at}）")
        print("把下面这段写进 config/tenants.yaml 的 default 租户里，再启动后台：")
        print("    default_authorization:")
        print(f"      preauth_id: {grant.id}")
        print("      model_key: m27")
        print("      dry: false")

    customer, customer_secret = tokens.issue(
        args.tenant, principal="e2e-customer", scopes=["read", "run"],
        label="真实模型端到端验收·客户", ttl_days=1, issued_by="local")
    approver, approver_secret = tokens.issue(
        args.tenant, principal="e2e-approver", scopes=["read", "run", "approve"],
        label="真实模型端到端验收·放行人", ttl_days=1, issued_by="local")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "tenant": args.tenant,
        "preauth_id": grant.id,
        "customer": {"id": customer["id"], "principal": customer["principal"], "secret": customer_secret},
        "approver": {"id": approver["id"], "principal": approver["principal"], "secret": approver_secret},
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("客户令牌编号：", customer["id"], "主体：", customer["principal"])
    print("放行人令牌编号：", approver["id"], "主体：", approver["principal"])
    print("密钥已写到（仓库之外）：", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
