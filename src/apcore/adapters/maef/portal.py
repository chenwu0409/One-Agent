"""数字分身门面：把 MAEF 适配层收成**一个可以给人看的入口**。

这一层是"接缝面"的一部分——HTTP / SDK / 控制台都走它，
所以三处出口看到的是同一份语义，不会各说各话。

它做四件事（不多不少）：

1. **发起**：把原话与补齐落成两个文件，交给 MAEF 冻结，**读回来核对**；
2. **看轮次状态**：轮次引用台账 ＋ 对账（先查原轮次，不新建轮次）；
3. **看待决事项**：还没到"已出结论"的轮次——等人看一眼、拿个主意；
4. **呈报缺口**：材料里标出来的缺口、以及回读核对时对不上的地方。

**它不下技术判定**：结论只有 MAEF 一个来源，这里只做翻译与排队。
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from . import entries as entry_specs
from . import guard as guard_mod
from . import handles as handle_mod
from . import ledger as ledger_mod
from . import materials as mat
from .client import MaefClient, MaefResult

# 面板上用的状态词（面向人）
STATE_SUBMITTED = "submitted"  # 材料已冻结，等 MAEF 那边往下走
STATE_RUNNING = "running"  # 还在跑
STATE_DONE = "done"  # 已出结论
STATE_REFUSED = "refused"  # 被拒 / 没跑完（合法结果）
STATE_UNKNOWN = "unknown"  # 读不到：保留现场


class MaefGapSpec(BaseModel):
    """一条补齐（口径里标出来的那一条）。"""

    kind: str = Field(min_length=1)
    missing: str = Field(min_length=1)
    filled: str = Field(min_length=1)
    basis: str = Field(min_length=1)


class MaefSubmitRequest(BaseModel):
    """发起一次数字分身任务：原话（逐字）＋ 补齐清单。"""

    request_text: str = Field(min_length=1)
    gaps: list[MaefGapSpec] = Field(default_factory=list)
    request_source: str = ""
    # 凭哪份预授权发起（留空 = 走当场身份授权那道道）。
    # 给了就必须覆盖 `maef.submit`，否则本地拒、请求不发。
    preauth_id: str = ""


class MaefRoundView(BaseModel):
    """一个轮次引用（面板与 SDK 共用）。"""

    round_key: str
    run_id: str = ""
    package_digest: str = ""
    last_status: str = STATE_UNKNOWN
    evidence_path: str = ""
    report_pointer: str = ""
    last_observed_at: float = 0.0
    note: str = ""


class MaefSubmitResult(BaseModel):
    """发起一次的结果（含核对情况）。"""

    outcome: str
    reason: str = ""
    round_key: str = ""
    package_digest: str = ""
    verified: bool = False
    request_path: str = ""
    spec_path: str = ""
    gap_count: int = 0
    problems: list[str] = Field(default_factory=list)


class MaefPendingItem(BaseModel):
    """一条待决事项：还没到"已出结论"的轮次。"""

    round_key: str
    run_id: str = ""
    status: str = STATE_UNKNOWN
    reason: str = ""
    evidence_path: str = ""


class MaefGapItem(BaseModel):
    """一条缺口：缺的是什么、补的是什么、依据是什么。"""

    round_key: str = ""
    kind: str = ""
    missing: str = ""
    filled: str = ""
    basis: str = ""


def _round_key(request_text: str, spec_text: str) -> str:
    """轮次键：跟着材料内容走（跟 MAEF 冻结材料的口径一致）。"""
    raw = (request_text or "").encode("utf-8") + b"\x00" + (spec_text or "").encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


class MaefPortal:
    """数字分身门面（租户作用域内）。

    - `client`：MAEF 的固定入口客户端（真身或离线替身）；
    - `ledger`：决定台账（决定一次性消费、失败不重试）；
    - `handles`：轮次引用台账（超时先查原轮次）。
    """

    def __init__(
        self,
        client: Any,
        ledger: ledger_mod.Ledger,
        handles: handle_mod.HandleLedger,
        *,
        home: Path | str,
        tenant_id: str = "",
    ):
        self.client = client
        self.ledger = ledger
        self.handles = handles
        self.home = Path(home)
        self.tenant_id = tenant_id

    # -- 装配 -------------------------------------------------------------

    @classmethod
    def for_tenant(
        cls,
        tenant_id: str | None = None,
        *,
        client: Any | None = None,
        offline: bool = False,
    ) -> "MaefPortal":
        """某个租户的门面。

        `offline=True` 时用**离线替身**——不装 MAEF、不花钱也能把面板跑通。
        """
        from ...tenancy import ensure_tenant_home, tenant_home

        ensure_tenant_home(tenant_id)
        home = tenant_home(tenant_id)
        if client is None:
            client = _make_client(offline=offline)
        return cls(
            client=client,
            ledger=ledger_mod.Ledger.for_tenant(tenant_id),
            handles=handle_mod.HandleLedger.for_tenant(tenant_id),
            home=home,
            tenant_id=tenant_id or "",
        )

    # -- 1. 发起 ----------------------------------------------------------

    def submit(self, req: MaefSubmitRequest) -> MaefSubmitResult:
        """发起一次：原话与补齐 → 两个文件 → MAEF 冻结 → 读回来核对。

        凭预授权发起时，**先本地校验**：这份授权必须覆盖 `maef.submit`，
        否则一个字节都不发出去，直接如实呈报理由。
        """
        used_preauth = ""
        if getattr(req, "preauth_id", ""):
            try:
                used_preauth = guard_mod.require(
                    guard_mod.ACTION_SUBMIT,
                    preauth_id=req.preauth_id,
                    tenant_id=self.tenant_id or None,
                )
            except guard_mod.GuardError as exc:
                # 超范围 → 本地拒，请求没发出去
                return MaefSubmitResult(
                    outcome="refused",
                    reason=str(exc),
                    problems=[str(exc)],
                )

        items = mat.build(
            req.request_text,
            [
                {
                    "kind": g.kind,
                    "missing": g.missing,
                    "filled": g.filled,
                    "basis": g.basis,
                }
                for g in req.gaps
            ],
            request_source=req.request_source,
        )
        key = _round_key(items.render_request(), items.render_spec())
        directory = self.home / "state" / "maef" / "rounds" / key

        payload = mat.submit_prepare(self.client, items, directory)
        result: MaefResult = payload["result"]
        verification = payload.get("verification") or {}
        problems = list(verification.get("problems") or [])
        if not result.ok:
            problems.append(result.reason)

        if result.ok:
            self.handles.observe(
                key,
                status=STATE_SUBMITTED,
                package_digest=str(result.data.get("package_digest") or ""),
                note=f"材料已冻结（{len(items.gaps)} 条补齐）",
            )
            if used_preauth:
                # 授权用掉一次就记一次（次数/预算随之递减）
                guard_mod.record_use(
                    used_preauth, calls=1, tenant_id=self.tenant_id or None
                )

        return MaefSubmitResult(
            outcome=result.outcome,
            reason=result.reason,
            round_key=key,
            package_digest=str(result.data.get("package_digest") or ""),
            verified=bool(payload.get("verified")),
            request_path=str(payload["paths"].get("request", "")),
            spec_path=str(payload["paths"].get("spec", "")),
            gap_count=len(items.gaps),
            problems=problems,
        )

    # -- 2. 看轮次状态 ----------------------------------------------------

    def rounds(self) -> list[MaefRoundView]:
        """轮次清单（引用台账里的，不含结论）。"""
        return [
            MaefRoundView(**handle.as_dict())
            for handle in self.handles.list_handles()
        ]

    def reconcile(self, round_key: str) -> MaefRoundView | None:
        """对账一个轮次：查 MAEF 那边现在什么状态。"""
        reconciler = handle_mod.Reconciler(self.client, self.handles)
        reconciler.reconcile(round_key)
        handle = self.handles.get(round_key)
        if handle is None:
            return None
        return MaefRoundView(**handle.as_dict())

    # -- 3. 看待决事项 ----------------------------------------------------

    def pending(self) -> list[MaefPendingItem]:
        """待决事项：还没到"已出结论"的轮次。

        口径只有一条：**没有结论就算待决**（包括状态未知）——
        读不到不是"没问题"，是"还不知道"，得等人看一眼。
        """
        items: list[MaefPendingItem] = []
        for handle in self.handles.list_handles():
            if handle.last_status in (STATE_DONE,):
                continue
            items.append(
                MaefPendingItem(
                    round_key=handle.round_key,
                    run_id=handle.run_id,
                    status=handle.last_status or STATE_UNKNOWN,
                    reason=_pending_reason(handle),
                    evidence_path=handle.evidence_path,
                )
            )
        return items

    # -- 4. 呈报缺口 ------------------------------------------------------

    def gaps(self) -> list[MaefGapItem]:
        """缺口清单：材料里标出来的每一条补齐（缺什么/补什么/依据什么）。"""
        items: list[MaefGapItem] = []
        root = self.home / "state" / "maef" / "rounds"
        if not root.exists():
            return items
        for directory in sorted(root.iterdir()):
            if not directory.is_dir():
                continue
            spec_path = directory / "spec.md"
            if not spec_path.exists():
                continue
            text = spec_path.read_text(encoding="utf-8")
            for gap in _parse_gap_lines(text):
                items.append(MaefGapItem(round_key=directory.name, **gap))
        return items

    # -- 面板用的静态信息 -------------------------------------------------

    @staticmethod
    def entries() -> list[dict[str, Any]]:
        """入口清单（能传什么/不能做什么/失败语义）。"""
        return entry_specs.describe_all()


def _pending_reason(handle: handle_mod.RoundHandle) -> str:
    """待决事项的一句话理由。"""
    status = handle.last_status or STATE_UNKNOWN
    if status == handle_mod.OBS_RUNNING:
        return "这一轮还在跑，等它出结论"
    if status == handle_mod.OBS_REFUSED:
        return "这一轮被拒或没跑完（合法结果），等主人决定要不要另起一轮"
    if status == handle_mod.OBS_FAILED:
        return "这一轮出错（可能是超时），先查原轮次，不新建轮次"
    if status == STATE_SUBMITTED:
        return "材料已冻结，等 MAEF 那边往下走"
    return "状态未知，保留现场，等下一次对账"


def _parse_gap_lines(spec_text: str) -> list[dict[str, str]]:
    """从口径文件里把每条补齐切出来（靠标注前缀分辨，不靠猜）。"""
    out: list[dict[str, str]] = []
    for line in spec_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith(mat.GAP_MARK):
            continue
        body = stripped[len(mat.GAP_MARK) :].strip()
        # 第一条带序号（"1. 缺的是：…"），把序号去掉
        if body[:1].isdigit() and "." in body[:4]:
            body = body.split(".", 1)[1].strip()
        if body.startswith("缺的是："):
            out.append({"kind": "", "missing": body[len("缺的是：") :].strip()})
        elif body.startswith("补的是：") and out:
            out[-1]["filled"] = body[len("补的是：") :].strip()
        elif body.startswith("依据：") and out:
            rest = body[len("依据：") :].strip()
            kind = ""
            if rest.endswith("）") and "（类别：" in rest:
                kind = rest.split("（类别：", 1)[1].rstrip("）").strip()
                rest = rest.split("（类别：", 1)[0].strip()
            out[-1]["basis"] = rest
            out[-1]["kind"] = kind
    return [
        {
            "kind": item.get("kind", ""),
            "missing": item.get("missing", ""),
            "filled": item.get("filled", ""),
            "basis": item.get("basis", ""),
        }
        for item in out
    ]


def _make_client(*, offline: bool) -> Any:
    """造一个 MAEF 客户端：离线就用替身。

    判据的顺序（先具体后笼统）：
    1. 显式传 `offline=True`；
    2. 环境变量 `AP_MAEF_OFFLINE=1`（自检与回归用，不动主人配的那份）；
    3. `config/maef.yaml` 的 `maef.offline`。
    """
    if not offline:
        import os

        offline = os.environ.get("AP_MAEF_OFFLINE", "").strip() in ("1", "true", "yes")
    if not offline:
        offline = bool(_maef_config().get("offline"))
    if offline:
        from .fake import FakeMaef

        return FakeMaef()
    return MaefClient()


def _maef_config() -> dict[str, Any]:
    """MAEF 适配层配置（读不到就当空）。"""
    try:
        from ...settings import load_maef_config

        cfg = load_maef_config() or {}
        return dict(cfg.get("maef") or {})
    except Exception:  # noqa: BLE001 配置读不到就当没配
        return {}
