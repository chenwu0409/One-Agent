r"""数字分身门面：把 MAEF 适配层收成**一个可以给人看的入口**。

这一层是"接缝面"的一部分——HTTP / SDK / 控制台都走它，
所以三处出口看到的是同一份语义，不会各说各话。

## 一条轮次真的要走完的五步

```
发起（submit）  → 备料(package) → 冻结(prepare) → 核验(verify_frozen)
批准（approval）→ 生成批准记录（绑定主人的原话）
计划（plan）    → 无副作用地检查这一轮
执行（run）     → 跑一次尝试（同一轮次只有一次）
续跑（resume）  → 把主人的话交回**同一轮次**
状态（status）  → 查 MAEF 那边现在什么状态
```

**本层不自己造轮次配置**：草案由 MAEF 的 `package` 按常设授权档生成，
我们只把**原话**交给 `prepare`，然后**读 MAEF 写出来的文件**核对
（`materials.verify_frozen()`）——不是把我们提交前的文件读一遍就报"保真通过"。

## 三条纪律

1. **材料变了就是另一轮**：轮次键跟着原话与补齐的摘要走；
   同一份材料再提一次 → **幂等**（不新建轮次、不发第二次）。
2. **一轮只发一次尝试**：`run` 发过就不许再发；`resume` 是同一次尝试的继续。
3. **读不到就是未知**：暂停、超时、重启之后**先查原轮次**，
   状态标成"结果未知"，**不新建轮次、不换编号**。

**它不下技术判定**：结论只有 MAEF 一个来源，这里只做翻译与排队。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from . import entries as entry_specs
from . import guard as guard_mod
from . import handles as handle_mod
from . import ledger as ledger_mod
from . import materials as mat
from . import roundinputs as inputs_mod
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


class MaefOwnerApproval(BaseModel):
    """当场批准：主人这一次的授权凭据（四个字段缺一不可）。"""

    words: str = Field(min_length=1)
    source: str = Field(min_length=1)
    scope: list[str] = Field(default_factory=list)
    decided_at: str = Field(min_length=1)


class MaefApprovalRequest(BaseModel):
    """生成批准记录的请求（绑定主人的原话，助手不代签）。"""

    owner_words_file: str = Field(min_length=1)
    answer_source: str = Field(min_length=1)
    preauth_id: str = ""
    owner_approval: MaefOwnerApproval | None = None


class MaefRoundActionRequest(BaseModel):
    """轮次动作的请求（计划 / 执行 / 续跑）。"""

    preauth_id: str = ""
    # 续跑必须带主人的话（note）
    note: str = ""


class MaefSubmitRequest(BaseModel):
    """发起一次数字分身任务：原话（逐字）＋ 补齐清单。

    **轮次输入**（授权档、任务卡、运行时、模型路线…）都是**主人那边的事实**，
    缺一项就如实报缺，不拿占位值凑。每一项都可以在这里逐项覆盖，
    没给的就从 `config/maef.yaml` 的 `maef.round:` 读。
    """

    request_text: str = Field(min_length=1)
    gaps: list[MaefGapSpec] = Field(default_factory=list)
    request_source: str = ""
    # 凭哪份预授权发起（留空 = 没有预授权凭据，由上层身份闸门管）。
    # 给了就必须覆盖 `maef.submit`，否则本地拒、请求不发。
    preauth_id: str = ""
    # 当场批准（没有预授权时的另一条道，必须写来源与范围）
    owner_approval: MaefOwnerApproval | None = None
    # --- 轮次输入 ---
    run_id: str = ""
    project_dir: str = ""
    task_ref: str = ""
    provider: str = ""
    model: str = ""
    instance_port: int = 0
    core_port: int = 0
    profile: str = ""
    native_binary: str = ""
    instruction_file: str = ""
    runtime_root: str = ""
    install_root: str = ""
    project_ref: str = ""
    budget: int = 0
    choice_source: str = ""
    accepted_dependency_exception: str = ""
    # 本轮主人接受的风险（风险名清单）。MAEF 的批准检查要求批准记录
    # 带上这一轮列出的风险，所以发起时就要写清楚。
    accepted_risks: list[str] = Field(default_factory=list)


class MaefRoundView(BaseModel):
    """一个轮次引用（面板与 SDK 共用）。"""

    round_key: str
    run_id: str = ""
    package_digest: str = ""
    last_status: str = STATE_UNKNOWN
    state: str = handle_mod.STATE_NOT_SENT
    evidence_path: str = ""
    report_pointer: str = ""
    last_observed_at: float = 0.0
    note: str = ""
    preauth_id: str = ""
    authorization_kind: str = ""
    authorization_source: str = ""
    spec_path: str = ""
    request_path: str = ""
    approval_path: str = ""
    task_ref: str = ""
    acceptance_ac_ids: list[str] = Field(default_factory=list)
    materials_digest: str = ""


class MaefSubmitResult(BaseModel):
    """发起一次的结果（含核对情况）。"""

    outcome: str
    reason: str = ""
    round_key: str = ""
    run_id: str = ""
    package_digest: str = ""
    verified: bool = False
    request_path: str = ""
    spec_path: str = ""
    task_ref: str = ""
    acceptance_ac_ids: list[str] = Field(default_factory=list)
    gap_count: int = 0
    problems: list[str] = Field(default_factory=list)
    authorization: dict[str, Any] = Field(default_factory=dict)


class MaefActionResult(BaseModel):
    """一次动作的结果（批准 / 计划 / 执行 / 续跑 / 查状态）。"""

    outcome: str
    reason: str = ""
    round_key: str = ""
    state: str = handle_mod.STATE_NOT_SENT
    run_id: str = ""
    problems: list[str] = Field(default_factory=list)
    authorization: dict[str, Any] = Field(default_factory=dict)
    detail: dict[str, Any] = Field(default_factory=dict)


class MaefPendingItem(BaseModel):
    """一条待决事项：还没到"已出结论"的轮次。"""

    round_key: str
    run_id: str = ""
    status: str = STATE_UNKNOWN
    state: str = handle_mod.STATE_NOT_SENT
    reason: str = ""
    evidence_path: str = ""


class MaefGapItem(BaseModel):
    """一条缺口：缺的是什么、补的是什么、依据是什么。"""

    round_key: str = ""
    kind: str = ""
    missing: str = ""
    filled: str = ""
    basis: str = ""


def _round_key(request_text: str, gaps: list[dict[str, str]]) -> str:
    """轮次键：跟着**原话与补齐**的摘要走（材料变了就是另一轮）。"""
    raw = (request_text or "").encode("utf-8")
    for gap in gaps:
        raw += b"\x00" + "|".join(
            str(gap.get(key, "")) for key in ("kind", "missing", "filled", "basis")
        ).encode("utf-8")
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

    # -- 内部工具 ---------------------------------------------------------

    def _round_dir(self, round_key: str) -> Path:
        return self.home / "state" / "maef" / "rounds" / str(round_key)

    def _owner_approval(self, req: MaefSubmitRequest) -> guard_mod.OwnerApproval | None:
        approval = getattr(req, "owner_approval", None)
        if approval is None:
            return None
        return guard_mod.OwnerApproval(
            words=approval.words,
            source=approval.source,
            scope=list(approval.scope),
            decided_at=approval.decided_at,
        )

    @staticmethod
    def _maef_problems(result: Any) -> list[str]:
        """MAEF 自己给的原因（它拒一轮时通常不给一句总结，只给明细）。

        这一层**只翻译不判定**：原样带过去，主人看得见 MAEF 到底说的是什么，
        而不是只看到一句"被拒绝"。
        """
        raw = (getattr(result, "data", None) or {}).get("problems")
        if not isinstance(raw, list):
            return []
        return [str(x).strip() for x in raw if str(x).strip()]

    @staticmethod
    def _spec_risks(spec_path: Path | str) -> list[str]:
        """冻结下来的轮次配置里列出的风险（批准时要原样带上）。

        读不到就当没有——如实报缺，不拿占位值凑。
        """
        if not spec_path:
            return []
        try:
            data = json.loads(Path(spec_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        risks = data.get("accepted_risks") or []
        if not isinstance(risks, list):
            return []
        return [str(x).strip() for x in risks if str(x).strip()]

    def _inputs(self, req: MaefSubmitRequest) -> inputs_mod.RoundInputs:
        """这一轮的输入（请求里逐项覆盖，缺项从配置读）。"""
        overrides = {
            "run_id": req.run_id,
            "project_dir": req.project_dir,
            "task_ref": req.task_ref,
            "provider": req.provider,
            "model": req.model,
            "instance_port": req.instance_port or 0,
            "core_port": req.core_port or 0,
            "profile": req.profile,
            "native_binary": req.native_binary,
            "instruction_file": req.instruction_file,
            "runtime_root": req.runtime_root,
            "install_root": req.install_root,
            "project_ref": req.project_ref,
            "choice_source": req.choice_source,
            "accepted_dependency_exception": req.accepted_dependency_exception,
        }
        if req.budget:
            overrides["budget"] = req.budget
        if req.accepted_risks:
            overrides["accepted_risks"] = [
                str(x).strip() for x in req.accepted_risks if str(x).strip()
            ]
        round_inputs = inputs_mod.from_config(overrides)
        if not round_inputs.runtime_root:
            # 运行数据根默认放在**租户自己的目录**里：
            # 不去动主人真实的 MAEF 数据根（那是一次真实工程轮次才能碰的地方）。
            round_inputs.runtime_root = str(
                self.home / "state" / "maef" / "runtime"
            )
        if not round_inputs.choice_source:
            round_inputs.choice_source = (
                "主人这次的发起请求（One Agent 面板/接口）"
            )
        return round_inputs

    def _authorize(
        self,
        action: str,
        *,
        preauth_id: str = "",
        owner_approval: guard_mod.OwnerApproval | None = None,
        cost_cny: float | None = None,
        calls: int = 1,
        meter: str = "",
    ) -> guard_mod.Authorization:
        """取得执行权（超范围/超预算 → 本地拒，请求不发出去）。"""
        return guard_mod.authorize(
            action,
            preauth_id=preauth_id,
            owner_approval=owner_approval,
            cost_cny=cost_cny,
            calls=calls,
            meter=meter,
            tenant_id=self.tenant_id or None,
        )

    def _settle(
        self,
        authorization: guard_mod.Authorization | None,
        result: MaefResult | None,
        *,
        note: str = "",
    ) -> str:
        """结算额度：本地就拒 → 释放；发出去了 → 占用。"""
        if authorization is None or not authorization.reservation_id:
            return ""
        if result is None:
            outcome = guard_mod.OUTCOME_UNKNOWN
        elif not result.called:
            outcome = guard_mod.OUTCOME_REFUSED
        elif result.ok:
            outcome = guard_mod.OUTCOME_SUCCEEDED
        elif result.outcome in ("not_finished", "refused"):
            outcome = guard_mod.OUTCOME_FAILED
        else:
            outcome = guard_mod.OUTCOME_UNKNOWN
        return guard_mod.settle(
            authorization,
            outcome,
            note=note or result.reason,
            tenant_id=self.tenant_id or None,
        )

    # -- 1. 发起 ----------------------------------------------------------

    def submit(self, req: MaefSubmitRequest) -> MaefSubmitResult:
        """发起一次：原话 → 备料 → 冻结 → **读 MAEF 写出来的文件核对**。

        凭预授权发起时，**先本地校验并预留额度**：这份授权必须覆盖
        `maef.submit`，否则一个字节都不发出去，直接如实呈报理由。
        """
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
        gap_data = [
            {
                "kind": g.kind,
                "missing": g.missing,
                "filled": g.filled,
                "basis": g.basis,
            }
            for g in items.gaps
        ]
        key = _round_key(items.original_text(), gap_data)
        directory = self._round_dir(key)

        # **幂等**：同一份材料再提一次 → 不新建轮次、不发第二次
        existing = self.handles.get(key)
        if existing is not None and existing.state in (
            handle_mod.STATE_ACCEPTED,
            handle_mod.STATE_RUNNING,
            handle_mod.STATE_DONE,
        ):
            return MaefSubmitResult(
                outcome="ok",
                reason="这一轮已经发起过了（同一份材料不新建轮次）",
                round_key=key,
                run_id=existing.run_id,
                package_digest=existing.package_digest,
                verified=bool(existing.spec_path),
                request_path=existing.request_path,
                spec_path=existing.spec_path,
                task_ref=existing.task_ref,
                acceptance_ac_ids=list(existing.acceptance_ac_ids),
                gap_count=len(items.gaps),
                problems=[],
                authorization={
                    "kind": existing.authorization_kind or guard_mod.AUTH_NONE,
                    "preauth_id": existing.preauth_id,
                    "scope_source": existing.authorization_source,
                    "reused": True,
                },
            )

        round_inputs = self._inputs(req)
        # 轮次号：跟着材料摘要走，同一份材料永远是同一个轮次号
        round_inputs.run_id = round_inputs.run_id or f"oneagent-{key[:12]}"
        round_inputs.require_valid()

        owner_approval = self._owner_approval(req)
        authorization: guard_mod.Authorization | None = None
        try:
            authorization = self._authorize(
                guard_mod.ACTION_SUBMIT,
                preauth_id=req.preauth_id,
                owner_approval=owner_approval,
                cost_cny=None,  # 宿主不估费用：费用未知就是未知
                calls=1,
                meter="round_prepare",
            )
        except guard_mod.GuardError as exc:
            # 超范围 → 本地拒，请求没发出去
            self.handles.observe(
                key,
                status=STATE_REFUSED,
                state=handle_mod.STATE_NOT_SENT,
                note=f"本地就拒：{exc}",
                preauth_id=req.preauth_id,
                authorization_kind=guard_mod.AUTH_NONE,
                authorization_source=str(exc),
                materials_digest=mat.digest(items.render_request()),
            )
            return MaefSubmitResult(
                outcome="refused",
                reason=str(exc),
                round_key=key,
                gap_count=len(items.gaps),
                problems=[str(exc)],
                authorization={"kind": guard_mod.AUTH_NONE, "problems": [str(exc)]},
            )

        # 原话落盘（逐字；既有材料不静默覆盖）
        paths = items.write(directory)
        request_path = paths["request"]

        # 轮次号已经在上头定好（同一份材料永远是同一个轮次号）
        run_id = round_inputs.run_id

        # --- 第一步：备料（MAEF 按常设授权档生成草案轮次配置） ---
        package = self.client.package(
            profile=round_inputs.profile,
            run_id=run_id,
            project_dir=round_inputs.project_dir,
            native_binary=round_inputs.native_binary,
            instruction_file=round_inputs.instruction_file,
            provider=round_inputs.provider,
            model=round_inputs.model,
            instance_port=round_inputs.instance_port,
            core_port=round_inputs.core_port,
            task_ref=round_inputs.task_ref,
            runtime_root=round_inputs.runtime_root,
            install_root=round_inputs.install_root or None,
            project_ref=round_inputs.project_ref or None,
            budget=round_inputs.budget,
            accepted_dependency_exception=round_inputs.accepted_dependency_exception,
            accepted_risks=list(round_inputs.accepted_risks),
        )
        draft_spec = str(
            package.data.get("specFile") or package.data.get("spec_file") or ""
        )
        if not package.ok or not draft_spec:
            self._settle(authorization, package, note="备料没成")
            reason = package.reason or "备料没成"
            self.handles.observe(
                key,
                status=STATE_REFUSED if not package.called else STATE_UNKNOWN,
                state=(
                    handle_mod.STATE_NOT_SENT
                    if not package.called
                    else handle_mod.STATE_UNKNOWN
                ),
                note=f"备料没成：{reason}",
                request_path=str(request_path),
                run_id=run_id,
                preauth_id=req.preauth_id,
                authorization_kind=authorization.kind,
                authorization_source=authorization.scope_source,
                task_ref=round_inputs.task_ref,
                materials_digest=mat.digest(items.render_request()),
            )
            return MaefSubmitResult(
                outcome=package.outcome,
                reason=reason,
                round_key=key,
                run_id=run_id,
                request_path=str(request_path),
                gap_count=len(items.gaps),
                problems=[reason],
                authorization=authorization.as_dict(),
            )

        # --- 第二步：冻结（JSON 轮次配置草案 ＋ 原话文件） ---
        frozen = self.client.prepare(
            spec_file=draft_spec,
            request_file=request_path,
            provider=round_inputs.provider,
            model=round_inputs.model,
            choice_source=round_inputs.choice_source,
        )
        spec_path = str(frozen.data.get("spec_file") or "")
        package_digest = str(frozen.data.get("package_digest") or "")
        if not frozen.ok or not spec_path:
            self._settle(authorization, frozen, note="冻结没成")
            reason = frozen.reason or "冻结材料没成"
            self.handles.observe(
                key,
                status=STATE_REFUSED if not frozen.called else STATE_UNKNOWN,
                state=(
                    handle_mod.STATE_NOT_SENT
                    if not frozen.called
                    else handle_mod.STATE_UNKNOWN
                ),
                note=f"冻结没成：{reason}",
                request_path=str(request_path),
                draft_spec_path=draft_spec,
                run_id=run_id,
                preauth_id=req.preauth_id,
                authorization_kind=authorization.kind,
                authorization_source=authorization.scope_source,
                task_ref=round_inputs.task_ref,
                materials_digest=mat.digest(items.render_request()),
            )
            return MaefSubmitResult(
                outcome=frozen.outcome,
                reason=reason,
                round_key=key,
                run_id=run_id,
                request_path=str(request_path),
                spec_path=spec_path,
                gap_count=len(items.gaps),
                problems=[reason],
                authorization=authorization.as_dict(),
            )

        # --- 第三步：核验（读 MAEF 写出来的文件） ---
        verification = mat.verify_frozen(
            spec_file=spec_path,
            materials=items,
            package_digest=package_digest,
            task_ref=round_inputs.task_ref,
        )
        problems = list(verification.get("problems") or [])
        acceptance = list(verification.get("acceptance_ac_ids") or [])

        self.handles.observe(
            key,
            status=STATE_SUBMITTED,
            state=handle_mod.STATE_ACCEPTED,
            run_id=run_id,
            package_digest=package_digest,
            request_path=str(request_path),
            draft_spec_path=draft_spec,
            spec_path=spec_path,
            task_ref=round_inputs.task_ref,
            acceptance_ac_ids=acceptance,
            preauth_id=req.preauth_id,
            authorization_kind=authorization.kind,
            authorization_source=authorization.scope_source,
            materials_digest=mat.digest(items.render_request()),
            note=(
                f"材料已冻结（{len(items.gaps)} 条补齐）"
                + ("" if verification.get("ok") else "；回读核对对不上")
            ),
        )
        self._settle(authorization, frozen, note="冻结材料")

        return MaefSubmitResult(
            outcome=frozen.outcome,
            reason=frozen.reason,
            round_key=key,
            run_id=run_id,
            package_digest=package_digest,
            verified=bool(verification.get("ok")),
            request_path=str(request_path),
            spec_path=spec_path,
            task_ref=round_inputs.task_ref,
            acceptance_ac_ids=acceptance,
            gap_count=len(items.gaps),
            problems=problems,
            authorization=authorization.as_dict(),
        )

    # -- 2. 批准（绑定主人的原话） ----------------------------------------

    def approval(
        self,
        round_key: str,
        *,
        owner_words_file: Path | str,
        answer_source: str,
        preauth_id: str = "",
        owner_approval: guard_mod.OwnerApproval | None = None,
    ) -> MaefActionResult:
        """生成批准记录：**绑定主人的原话**，助手不代签。

        批准记录**已经存在** → 不覆盖（如实呈报）。
        """
        handle = self.handles.get(round_key)
        if handle is None:
            return MaefActionResult(
                outcome="refused",
                reason=f"没有这一轮：{round_key}",
                round_key=round_key,
                problems=[f"没有这一轮：{round_key}"],
            )
        if not handle.spec_path:
            return MaefActionResult(
                outcome="refused",
                reason="这一轮还没有冻结材料（先发起）",
                round_key=round_key,
                state=handle.state,
                problems=["这一轮还没有冻结材料（先发起）"],
            )
        out_file = self._round_dir(round_key) / "approval.json"
        if Path(out_file).exists():
            return MaefActionResult(
                outcome="ok",
                reason="批准记录已经有了，不覆盖",
                round_key=round_key,
                state=handle.state,
                run_id=handle.run_id,
                detail={"approval_path": str(out_file)},
            )

        # 批准记录要带上**这一轮列出的风险**（MAEF 的检查：与轮次配置完全一致）。
        # 风险清单只有一份事实来源：冻结下来的轮次配置。
        risks = self._spec_risks(handle.spec_path)
        if not risks:
            reason = (
                "这一轮没有写明主人接受哪些风险（accepted_risks）："
                "MAEF 要求批准记录带上这一轮列出的风险，发起时补上再批准"
            )
            return MaefActionResult(
                outcome="refused",
                reason=reason,
                round_key=round_key,
                state=handle.state,
                run_id=handle.run_id,
                problems=[reason],
            )

        authorization: guard_mod.Authorization | None = None
        try:
            authorization = self._authorize(
                guard_mod.ACTION_APPROVAL,
                preauth_id=preauth_id,
                owner_approval=owner_approval,
                cost_cny=None,
                calls=1,
                meter="round_approval",
            )
        except guard_mod.GuardError as exc:
            return MaefActionResult(
                outcome="refused",
                reason=str(exc),
                round_key=round_key,
                state=handle.state,
                problems=[str(exc)],
            )

        result = self.client.approval(
            spec_file=handle.spec_path,
            owner_words_file=owner_words_file,
            answer_source=answer_source,
            out_file=out_file,
            accepted_risks=risks,
        )
        self._settle(authorization, result, note="生成批准记录")
        if result.ok:
            self.handles.observe(
                round_key,
                status=STATE_SUBMITTED,
                state=handle_mod.STATE_ACCEPTED,
                approval_path=str(out_file),
                note=f"批准记录已生成（{answer_source}）",
            )
        return MaefActionResult(
            outcome=result.outcome,
            reason=result.reason,
            round_key=round_key,
            state=handle.state,
            run_id=handle.run_id,
            problems=[] if result.ok else [result.reason],
            authorization=authorization.as_dict(),
            detail={"approval_path": str(out_file)},
        )

    # -- 3. 计划 ----------------------------------------------------------

    def plan(
        self,
        round_key: str,
        *,
        preauth_id: str = "",
        owner_approval: guard_mod.OwnerApproval | None = None,
    ) -> MaefActionResult:
        """检查这一轮（无副作用：不启动进程、不开端口、不读凭证）。"""
        return self._round_action(
            round_key,
            "plan",
            preauth_id=preauth_id,
            owner_approval=owner_approval,
        )

    # -- 4. 执行 ----------------------------------------------------------

    def run(
        self,
        round_key: str,
        *,
        preauth_id: str = "",
        owner_approval: guard_mod.OwnerApproval | None = None,
    ) -> MaefActionResult:
        """跑**一次**尝试（同一轮次只有一次；发过就不许再发）。

        `owner_approval`：主人这次当场点头的凭据（没有预授权时也能跑，
        但范围必须盖住 `maef.run`）。
        """
        return self._round_action(
            round_key, "run", preauth_id=preauth_id, owner_approval=owner_approval
        )

    # -- 5. 续跑 ----------------------------------------------------------

    def resume(
        self,
        round_key: str,
        *,
        note: str,
        preauth_id: str = "",
    ) -> MaefActionResult:
        """把主人的话交回**同一轮次**（不新建轮次，也不发第二次尝试）。"""
        if not str(note or "").strip():
            return MaefActionResult(
                outcome="refused",
                reason="续跑必须带主人的话（note）",
                round_key=round_key,
                problems=["续跑必须带主人的话（note）"],
            )
        return self._round_action(round_key, "resume", preauth_id=preauth_id, note=note)

    # -- 6. 查状态 --------------------------------------------------------

    def report(self, round_key: str) -> MaefActionResult:
        """读这一轮的结论（**只读**：不改写结论、不重新判定）。

        证据指针（`ledger://...`）不是一个文件——要读到内容得问 MAEF 要报告。
        """
        handle = self.handles.get(round_key)
        if handle is None:
            return MaefActionResult(
                outcome="refused",
                reason=f"没有这一轮：{round_key}",
                round_key=round_key,
                problems=[f"没有这一轮：{round_key}"],
            )
        if not handle.spec_path:
            return MaefActionResult(
                outcome="refused",
                reason="这一轮还没有冻结材料（先发起）",
                round_key=round_key,
                state=handle.state,
                problems=["这一轮还没有冻结材料（先发起）"],
            )
        result = self.client.report(
            spec_file=handle.spec_path,
            run_id=handle.run_id or None,
        )
        return MaefActionResult(
            outcome=result.outcome,
            reason=result.reason,
            round_key=round_key,
            state=handle.state,
            run_id=handle.run_id,
            problems=[] if result.ok else self._action_problems(result),
            detail={
                "report": dict(result.data or {}),
                "evidence_path": handle.evidence_path,
                "report_pointer": handle.report_pointer,
                "spec_path": handle.spec_path,
            },
        )

    def status(self, round_key: str) -> MaefActionResult:
        """查这一轮现在什么状态（**先查原轮次**，不新建）。"""
        handle = self.handles.get(round_key)
        if handle is None:
            return MaefActionResult(
                outcome="refused",
                reason=f"没有这一轮：{round_key}",
                round_key=round_key,
                problems=[f"没有这一轮：{round_key}"],
            )
        reconciler = handle_mod.Reconciler(self.client, self.handles)
        result = reconciler.reconcile(round_key)
        updated = self.handles.get(round_key) or handle
        return MaefActionResult(
            outcome=result.outcome,
            reason=result.reason,
            round_key=round_key,
            state=updated.state,
            run_id=updated.run_id,
            problems=[] if result.ok else self._action_problems(result),
            detail={
                "observed_status": updated.last_status,
                "evidence_path": updated.evidence_path,
                "reconciled": bool(result.data.get("reconciled")),
            },
        )

    # -- 轮次动作的公共部分 ----------------------------------------------

    def _round_action(
        self,
        round_key: str,
        entry: str,
        *,
        preauth_id: str = "",
        note: str = "",
        owner_approval: guard_mod.OwnerApproval | None = None,
    ) -> MaefActionResult:
        """计划 / 执行 / 续跑：同一段逻辑，不同的入口与动作名。"""
        handle = self.handles.get(round_key)
        if handle is None:
            return MaefActionResult(
                outcome="refused",
                reason=f"没有这一轮：{round_key}",
                round_key=round_key,
                problems=[f"没有这一轮：{round_key}"],
            )
        if not handle.spec_path:
            return MaefActionResult(
                outcome="refused",
                reason="这一轮还没有冻结材料（先发起）",
                round_key=round_key,
                state=handle.state,
                problems=["这一轮还没有冻结材料（先发起）"],
            )
        approval_path = handle.approval_path or str(
            self._round_dir(round_key) / "approval.json"
        )
        if not Path(approval_path).exists():
            return MaefActionResult(
                outcome="refused",
                reason="这一轮还没有批准记录（先批准：绑定主人的原话）",
                round_key=round_key,
                state=handle.state,
                problems=["这一轮还没有批准记录（先批准：绑定主人的原话）"],
            )

        action = guard_mod.action_for(entry)
        authorization: guard_mod.Authorization | None = None
        try:
            authorization = self._authorize(
                action,
                preauth_id=preauth_id,
                owner_approval=owner_approval,
                cost_cny=None,
                calls=1,
                meter=f"round_{entry}",
            )
        except guard_mod.GuardError as exc:
            return MaefActionResult(
                outcome="refused",
                reason=str(exc),
                round_key=round_key,
                state=handle.state,
                problems=[str(exc)],
            )

        guard = ledger_mod.DisciplineGuard(self.client, self.ledger)
        if entry == "plan":
            result = self.client.plan(
                spec_file=handle.spec_path, approval_file=approval_path
            )
        elif entry == "run":
            result = guard.run(
                spec_file=handle.spec_path,
                approval_file=approval_path,
                round_key=round_key,
            )
        else:
            result = guard.resume(
                spec_file=handle.spec_path,
                approval_file=approval_path,
                note=note,
                round_key=round_key,
            )

        self._settle(authorization, result, note=f"{entry} 这一轮")
        updated = handle_mod.record_run_result(self.handles, round_key, result)
        if entry == "plan" and result.ok:
            updated = self.handles.observe(
                round_key,
                status=STATE_SUBMITTED,
                state=handle_mod.STATE_ACCEPTED,
                note="计划已检查（无副作用）",
            )
        return MaefActionResult(
            outcome=result.outcome,
            reason=result.reason,
            round_key=round_key,
            state=updated.state,
            run_id=updated.run_id,
            problems=(
                []
                if result.ok
                else self._action_problems(result)
            ),
            authorization=authorization.as_dict(),
            detail={
                "called": result.called,
                "exit_code": result.exit_code,
                "spec_path": handle.spec_path,
                "approval_path": approval_path,
            },
        )

    @classmethod
    def _action_problems(cls, result: Any) -> list[str]:
        """一次动作的失败原因：MAEF 给的明细在前，一句总结在后。"""
        problems = cls._maef_problems(result)
        reason = str(getattr(result, "reason", "") or "").strip()
        if reason and reason not in problems:
            problems.append(reason)
        return problems or ["这一轮没有跑完（MAEF 没给更细的原因）"]

    # -- 看轮次状态 ------------------------------------------------------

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
            if handle.state == handle_mod.STATE_DONE:
                continue
            items.append(
                MaefPendingItem(
                    round_key=handle.round_key,
                    run_id=handle.run_id,
                    status=handle.last_status or STATE_UNKNOWN,
                    state=handle.state,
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
            request_path = directory / "owner-request.md"
            if not request_path.exists():
                continue
            text = request_path.read_text(encoding="utf-8")
            for gap in mat.gap_entries(text):
                items.append(MaefGapItem(round_key=directory.name, **gap))
        return items

    # -- 面板用的静态信息 -------------------------------------------------

    @staticmethod
    def entries() -> list[dict[str, Any]]:
        """入口清单（能传什么/不能做什么/失败语义）。"""
        return entry_specs.describe_all()

    @staticmethod
    def actions() -> dict[str, str]:
        """动作名清单（授权范围用这些名字）。"""
        return dict(guard_mod.ACTIONS)


def _pending_reason(handle: handle_mod.RoundHandle) -> str:
    """待决事项的一句话理由。"""
    status = handle.last_status or STATE_UNKNOWN
    if handle.state == handle_mod.STATE_NOT_SENT:
        return "这一轮还没发出去（本地就拒，或还没发起）"
    if handle.state == handle_mod.STATE_UNKNOWN:
        return "结果未知：保留现场，等下一次对账（不新建轮次、不换编号）"
    if status == handle_mod.OBS_RUNNING:
        return "这一轮还在跑，等它出结论"
    if status == handle_mod.OBS_REFUSED:
        return "这一轮被拒或没跑完（合法结果），等主人决定要不要另起一轮"
    if status == handle_mod.OBS_FAILED:
        return "这一轮出错（可能是超时），先查原轮次，不新建轮次"
    if handle.state == handle_mod.STATE_ACCEPTED:
        return "材料已冻结，等 MAEF 那边往下走"
    return "状态未知，保留现场，等下一次对账"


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
