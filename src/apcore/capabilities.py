"""Trusted capability registration; schemas are generated from actual input models.

A catalog entry says **what** a capability is. It does not say whether the capability
can be used *right now* — that is a separate question, answered by an availability check
that runs against the product's own policy (`config/sandbox.yaml` plus the run's scope).
Keeping the two apart matters: a directory that lists a capability is not a promise that
the capability works, and M3's rule "缺省不冒充事实" applies to the catalog too.

Three availability states, and the middle one is deliberately absent:

* ``available`` — the capability can be used now (the policy says so, and the reason says
  whether a human approval is still needed before the call goes through);
* ``unavailable`` — the capability is known to be unusable now (policy forbids it, or the
  capability itself is not there);
* ``not_observed`` — nobody checked, or the check could not be completed. This is not the
  same as "unavailable": a missing observation must never be reported as a failure, and
  never as a success either.

The selection record (`CapabilityChoice`) is the product's own account of one decision:
which capability was picked, what was checked about it, what was given up and why, and
where the retreat path leads. It is defined here — next to the catalog it describes — so
that the runtime, the storage layer and the evaluation layer all speak one shape.
"""
from dataclasses import dataclass
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, TypeAdapter

from .tasks.models import Record


AvailabilityStatus = Literal["available", "unavailable", "not_observed"]

#: 经验类能力在目录里的标识前缀。**标识里带候选号**——
#: 于是"这次任务选的是哪条经验"在能力选择记录里一眼可读，
#: 判定层也不必靠自然语言去猜。
EXPERIENCE_CAPABILITY_PREFIX = "experience_"

#: 只读工具：它们**本体**报错也没有任何副作用（没写文件、没改状态）。
#:
#: 这些工具的失败因此算「已知失败」——动作记成 failed（不是 unknown），
#: 失败原因回给模型，让它改参数重调，而不是把整次运行判死。
#: 写类工具（write_file）不在这里：它出错时效果可能已经发生，仍旧走
#: 「效果未知 → 恢复核对」。
READ_ONLY_TOOL_NAMES = frozenset({"read_file", "read_file_chunk", "summarize_sales_csv"})


def read_only_capabilities(registry: "CapabilityRegistry") -> frozenset[str]:
    """目录里声明**没有副作用**的能力（含产品自己的只读工具名）。

    这样的能力失败时确定什么都没发生——它的失败属于「已知失败」，
    不用人核对，让模型改参数重调就行。
    """
    names = set(READ_ONLY_TOOL_NAMES)
    for view in registry.views():
        if view.side_effect == "none":
            names.add(view.id)
    return frozenset(names)



def experience_capability_id(candidate_id: str) -> str:
    """一条经验候选作为能力时的目录标识。"""
    candidate = str(candidate_id or "").strip()
    if not candidate:
        raise ValueError("candidate id required")
    return EXPERIENCE_CAPABILITY_PREFIX + candidate


def task_scope(store: Any, task_id: str) -> str:
    """本次任务的适用范围：任务所属项目的标识。

    任务的适用范围就是它落在哪个项目里——项目标识本身就是一条范围路径，
    与知识层的范围口径一致（更宽的范围覆盖更窄的范围）。
    没有项目归属的任务没有范围，范围未知就不登记经验类能力。
    """
    from .tasks.store import NotFound

    try:
        task = store.get_task(task_id)
    except NotFound:
        return ""
    return str(task.project_id or "")

# The check outcome that travels with a selection record.
AvailabilityCheck = Literal["passed", "failed", "not_observed"]


class CapabilityAvailability(Record):
    """Whether this capability can actually be used right now, and why."""

    capability: str = Field(min_length=1)
    version: str = ""
    status: AvailabilityStatus
    reason: str = Field(min_length=1)


class RejectedCapability(Record):
    """One capability that was given up, and the reason it was given up."""

    capability: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class CapabilityChoice(Record):
    """One capability decision, with the reason a reader can recompute."""

    capability: str = Field(min_length=1)
    version: str = ""
    availability_check: AvailabilityCheck = "not_observed"
    chosen_because: str = ""
    rejected: tuple[RejectedCapability, ...] = ()
    fallback: str = ""
    fallback_used: bool = Field(default=False, strict=True)


class CapabilityView(Record):
    id: str
    version: str
    kind: Literal["tool", "skill", "mcp", "agent"]
    description: str
    required_permissions: tuple[str, ...]
    side_effect: Literal["none", "local_write", "external_write"]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    availability: CapabilityAvailability


@dataclass(frozen=True)
class RegisteredCapability:
    id: str
    version: str
    kind: Literal["tool", "skill", "mcp", "agent"]
    description: str
    required_permissions: tuple[str, ...]
    side_effect: Literal["none", "local_write", "external_write"]
    input_model: type[BaseModel]
    output_type: Any
    tool: Any
    # Optional probe: given the run's scope (场景名, None means "no extra scope"),
    # answer (status, reason). Probes must be side-effect free.
    availability_probe: Callable[[str | None], tuple[str, str]] | None = None

    def availability(self, scope: str | None = None) -> CapabilityAvailability:
        if self.availability_probe is None:
            return CapabilityAvailability(capability=self.id, version=self.version,
                status="not_observed", reason="未登记可用性探针，本轮未观察到该能力是否可用")
        try:
            status, reason = self.availability_probe(scope)
        except Exception as exc:  # noqa: BLE001 a failed probe is an unobserved check
            return CapabilityAvailability(capability=self.id, version=self.version,
                status="not_observed", reason=f"可用性检查未完成：{type(exc).__name__}: {exc}")
        if status not in {"available", "unavailable", "not_observed"}:
            raise ValueError("availability probe must answer a known status")
        return CapabilityAvailability(capability=self.id, version=self.version,
            status=status, reason=str(reason) or "未给出理由")

    def view(self, scope: str | None = None) -> CapabilityView:
        return CapabilityView(id=self.id, version=self.version, kind=self.kind,
            description=self.description, required_permissions=self.required_permissions,
            side_effect=self.side_effect, input_schema=self.input_model.model_json_schema(),
            output_schema=TypeAdapter(self.output_type).json_schema(),
            availability=self.availability(scope))


class CapabilityRegistry:
    def __init__(self):
        self._items: dict[tuple[str, str], RegisteredCapability] = {}

    def register(self, capability: RegisteredCapability) -> None:
        key = (capability.id, capability.version)
        if not all(part.strip() and "@" not in part for part in key):
            raise ValueError("capability id and version must be nonempty and contain no @")
        if key in self._items:
            raise ValueError("duplicate capability version")
        capability.view()  # Validate serializable schemas and declared metadata before publication.
        self._items[key] = capability

    def get(self, identity: str, version: str) -> RegisteredCapability:
        try:
            return self._items[(identity, version)]
        except KeyError as exc:
            raise ValueError("capability version is not registered") from exc

    def keys(self) -> set[str]:
        return {identity + "@" + version for identity, version in self._items}

    def views(self, scope: str | None = None) -> tuple[CapabilityView, ...]:
        return tuple(item.view(scope) for _, item in sorted(self._items.items()))

    def availability(self, identity: str, version: str,
                     scope: str | None = None) -> CapabilityAvailability:
        return self.get(identity, version).availability(scope)

    def availability_map(self, scope: str | None = None) -> dict[str, CapabilityAvailability]:
        return {f"{item.id}@{item.version}": item.availability(scope)
                for _, item in sorted(self._items.items())}

    def validate_input(self, identity: str, version: str, values: dict[str, Any]) -> BaseModel:
        capability = self.get(identity, version)
        if set(values) - set(capability.input_model.model_fields):
            raise ValueError("unknown capability input field")
        return capability.input_model.model_validate(values)


class ExperienceUseRequest(BaseModel):
    """经验类能力没有参数：要用的那一条经验由能力标识本身指明。

    参数为空不是"少写了"，而是**没有得选**：一条任务里用哪条经验，
    由目录里那条能力的标识决定，不由调用方临时挑。
    """


#: 执行期模型生成一步的能力标识（E2 段 3，路线 B）。
MODEL_GENERATE_DOCUMENT = "model_generate_document"


class ModelGenerateDocumentRequest(BaseModel):
    """执行期模型生成一步的入参。

    四项：

    - ``path``：产物落在哪个文件（相对工作区）；
    - ``brief``：这一份产物要怎么写（撰写要求）；
    - ``materials``：要读的材料文件（相对工作区的路径，**执行期**才读）；
    - ``experiences``：这一步要用的已发布经验（能力标识，形如 ``experience_xxx``）。

    内容**不在这里**：内容由执行期模型按 brief 与材料产出（规划期不写死正文）。
    """

    path: str = Field(min_length=1)
    brief: str = Field(min_length=1)
    materials: tuple[str, ...] = ()
    experiences: tuple[str, ...] = ()


def _experience_tool(candidate_id: str, reader: Callable[[], str]) -> Any:
    """经验类能力的执行体：按需读取这条已发布经验的正文。

    目录条目里**没有正文**（引用不复制，与 M5-A 的"引用不复制"一致）：
    正文在真正调用这条能力时，才从知识层把**已发布记录**读出来。
    经验正文的失效由知识层的撤回裁决决定，目录里不另存一份。
    """
    from langchain_core.tools import tool as _langchain_tool

    def read_published_experience() -> str:
        """读取这条已发布经验的正文与它的依据（来源、范围、版本、发布与验证指针）。"""
        return reader()

    read_published_experience.__name__ = f"read_experience_{candidate_id}"
    read_published_experience.__doc__ = (
        "读取这条已发布经验的正文与依据：来源、适用范围、版本、发布事件与新任务验证指针。"
        "只读，不改任何状态，也不带任何新的权限。"
    )
    return _langchain_tool(read_published_experience)


def _experience_description(candidate: Any, publication: Any) -> str:
    """目录条目的说明：指向已发布记录，不复制正文。"""
    return (f"已发布经验「{candidate.title}」：引用发布记录 {publication.publication_id}"
            f"（适用范围 {candidate.scope}，来源 {candidate.source.ref}，"
            f"版本 v{candidate.version}）；正文在调用这条能力时按需读取，目录条目不复制正文。")


def _experience_reader(store: Any, candidate_id: str,
                      scope: str | None = None) -> Callable[[], str]:
    """读出这条经验的正文与依据（调用时才读，读的是已发布记录本身）。

    正文来源与可用性判定都在**共用件**里（`knowledge/experience_access.py`）：
    两条执行路线读的是同一处正文，判的是同一把尺子。
    """
    from .knowledge.experience_access import experience_reader

    return experience_reader(store, candidate_id, scope)


def _experience_probe(store: Any, candidate_id: str, scope: str
                      ) -> Callable[[str | None], tuple[str, str]]:
    """经验类能力的可用性探针：每次问都回知识层重新判一次。

    为什么不在登记时判完就定死：撤回**经人批准后即刻生效**。
    计划做出来之后、动手之前这条经验被撤回，这一步就必须停在动手之前——
    与 M3 的"撤销动手前生效"同一口径。

    判定口径在**共用件**里（`knowledge/experience_access.py`），两条执行路线同一把尺子。
    """
    from .knowledge.experience_access import experience_availability

    def probe(requested_scope: str | None) -> tuple[str, str]:
        return experience_availability(store, candidate_id, scope, requested_scope)

    return probe


def _register_experience_capabilities(registry: CapabilityRegistry, *, scope: str,
                                      store: Any) -> None:
    """把已发布的经验登记成能力目录里的一类能力（``kind="skill"``）。

    四条口径：

    1. **只登记已发布的**：还处在"已提出／已评估"的候选不是能力，不进目录
       （候选不自动成为规则）。
    2. **撤回即刻生效**：处在生效撤回下的经验**不再登记**——目录里查不到它，
       规划时也不会把它作为可选分支交给模型。
    3. **范围外不误用**：适用范围外的经验**仍然登记**（模型看得见它存在，
       也看得见为什么这次用不了），但可用性判为"不可用"，
       于是它不会作为可选分支出现在模型的分支里。
    4. **不引入新的权限来源**：经验类能力不带任何权限字段；
       能不能动手仍走既有授权网关。
    """
    from .knowledge.candidates import scope_matches
    from .knowledge.registry import KnowledgeRegistry
    from .knowledge.store import KnowledgeLedger

    ledger = KnowledgeLedger(store)
    knowledge = KnowledgeRegistry(store, ledger)
    for candidate in ledger.list_all():
        publications = knowledge.publications_for(candidate.candidate_id)
        if not publications:
            continue
        if knowledge.is_revoked(candidate.candidate_id):
            continue
        publication = publications[-1]
        identity = experience_capability_id(candidate.candidate_id)
        registry.register(RegisteredCapability(
            id=identity, version=f"v{candidate.version}", kind="skill",
            description=_experience_description(candidate, publication),
            required_permissions=(), side_effect="none",
            input_model=ExperienceUseRequest, output_type=str,
            tool=_experience_tool(candidate.candidate_id,
                                  _experience_reader(store, candidate.candidate_id, scope)),
            availability_probe=_experience_probe(store, candidate.candidate_id, scope)))


def _trial_description(candidate: Any, trial: Any) -> str:
    """目录条目（试用项）：说清这是"待验证的建议"，不是已生效的经验。"""
    return (f"待验证的经验候选「{candidate.title}」：本次任务被指派试用它"
            f"（试用登记 {trial.trial_id}，适用范围 {candidate.scope}，"
            f"来源 {candidate.source.ref}，版本 v{candidate.version}）；"
            f"它还没有发布，用过之后由产品自己记验证读数。")


def _trial_tool(candidate_id: str, reader: Callable[[], str]) -> Any:
    """试用项的执行体：读出交给这次任务的建议原文（快照）。

    与已发布经验同一把尺子：**目录条目里没有正文**，正文在真正调用时才读。
    """
    from langchain_core.tools import tool as _langchain_tool

    def read_trial_advice() -> str:
        """读取这次任务被指派试用的经验候选：建议原文、适用范围、来源与版本。"""
        return reader()

    read_trial_advice.__name__ = f"read_experience_trial_{candidate_id}"
    read_trial_advice.__doc__ = (
        "读取这次任务被指派试用的经验候选：建议原文与依据（来源、适用范围、版本、试用登记）。"
        "只读，不改任何状态，也不带任何新的权限。"
    )
    return _langchain_tool(read_trial_advice)


def _trial_reader(store: Any, trial: Any) -> Callable[[], str]:
    """读出这次试用登记交给任务的建议原文与依据。"""
    import json

    def read() -> str:
        from .knowledge.registry import KnowledgeRegistry
        from .knowledge.store import KnowledgeLedger

        knowledge = KnowledgeRegistry(store, KnowledgeLedger(store))
        current = KnowledgeLedger(store).current(trial.candidate_id)
        if current is None:
            return json.dumps({"error": "这条经验候选已经不在产品知识层里了"},
                              ensure_ascii=False)
        return json.dumps({
            "candidate_id": current.candidate_id,
            "title": current.title,
            "statement": trial.statement,
            "statement_digest": trial.statement_digest,
            "source": current.source.model_dump(mode="json"),
            "scope": trial.scope,
            "version": trial.version,
            "trial_id": trial.trial_id,
            "published": bool(knowledge.publications_for(trial.candidate_id)),
            "revoked": knowledge.is_revoked(trial.candidate_id),
        }, ensure_ascii=False)

    return read


def _trial_probe(store: Any, trial: Any, scope: str
                 ) -> Callable[[str | None], tuple[str, str]]:
    """试用项的可用性探针：每次问都回知识层重新判一次。

    与已发布经验同一口径：**撤回经人批准后即刻生效**，撤回之后这条候选
    就不再进新的模型/工具派发。
    """
    from .knowledge.candidates import scope_matches
    from .knowledge.registry import KnowledgeRegistry
    from .knowledge.store import KnowledgeLedger

    def probe(requested_scope: str | None) -> tuple[str, str]:
        knowledge = KnowledgeRegistry(store, KnowledgeLedger(store))
        current = KnowledgeLedger(store).current(trial.candidate_id)
        if current is None:
            return ("not_observed", "读不到这条候选的记录，可用性未观察到")
        if knowledge.is_revoked(trial.candidate_id):
            return ("unavailable", "这条候选已被撤回，撤回即刻生效，不能再试用")
        if current.state not in {"proposed", "evaluated"}:
            return ("unavailable", f"这条候选已经是「{current.state}」，不再作为试用项")
        effective = requested_scope if requested_scope is not None else scope
        if effective and not scope_matches(current.scope, effective):
            return ("unavailable",
                    f"不在本次任务的适用范围内（适用范围 {current.scope}，本次 {effective}）")
        return ("available",
                f"待验证的经验候选（试用登记 {trial.trial_id}），适用范围 {current.scope}")

    return probe


def _register_trial_capabilities(registry: CapabilityRegistry, *, scope: str,
                                  store: Any, task_id: str) -> None:
    """把**被指派给这个任务试用**的候选登记进目录（``kind="skill"``）。

    五条口径（阶段二）：

    1. **只登记被指派到这个任务的**：别的任务的试用项不在这次的可选集合里；
    2. **未发布才登记**：已发布的是能力目录里的正式经验，不需要再试用；
    3. **撤回即刻生效**：撤回之后不再登记，也不再进入新的模型/工具派发；
    4. **范围外不误用**：范围不覆盖本次任务时判为不可用，不作为可选分支；
    5. **不引入新的权限来源**：试用项不带任何权限字段，能不能动手仍走既有授权网关。

    谁在这次任务里用哪条候选，仍由**模型在目录里选**（固定的选项集，不许临场组装）。
    """
    from .knowledge.registry import KnowledgeRegistry
    from .knowledge.store import KnowledgeLedger

    ledger = KnowledgeLedger(store)
    knowledge = KnowledgeRegistry(store, ledger)
    for trial in knowledge.trials_for_task(task_id):
        current = ledger.current(trial.candidate_id)
        if current is None:
            continue
        if knowledge.is_revoked(trial.candidate_id):
            continue
        if current.state not in {"proposed", "evaluated"}:
            continue
        identity = experience_capability_id(trial.candidate_id)
        registry.register(RegisteredCapability(
            id=identity, version=f"v{current.version}", kind="skill",
            description=_trial_description(current, trial),
            required_permissions=(), side_effect="none",
            input_model=ExperienceUseRequest, output_type=str,
            tool=_trial_tool(trial.candidate_id, _trial_reader(store, trial)),
            availability_probe=_trial_probe(store, trial, scope)))


def _policy_probe(tool_name: str) -> Callable[[str | None], tuple[str, str]]:
    """Ask the product's own tool policy whether this capability can be used now.

    The sandbox configuration is the single source of truth for tool policy
    (`config/sandbox.yaml`, with the tenant and scope layers on top). This probe
    deliberately asks the same question the gateway asks, so the catalog cannot
    disagree with the gate.
    """
    def probe(scope: str | None) -> tuple[str, str]:
        from . import sandbox

        decision = sandbox.classify(tool_name, {}, scope=scope)
        if decision.action == sandbox.DENY:
            return ("unavailable", decision.reason or "工具口径禁止使用该能力")
        if decision.action == sandbox.APPROVE:
            return ("available", f"工具口径：需人工批准后放行（{decision.reason or '按最严口径处理'}）")
        return ("available", f"工具口径：自动放行（{decision.reason or '只读免审'}）")
    return probe


def _agent_probe(role_key: str) -> Callable[[str | None], tuple[str, str]]:
    """角色类能力的可用性探针：**问产品自己的委派口径**。

    与工具能力用同一把尺子（`config/sandbox.yaml` 加上作用域那一层），
    所以目录不会和闸门各说各话：只读角色自动放行、会改文件的角色要人点头，
    场景禁用的角色直接不可用。
    """
    def probe(scope: str | None) -> tuple[str, str]:
        from . import sandbox

        decision = sandbox.classify("delegate_task", {"role": role_key}, scope=scope)
        if decision.action == sandbox.DENY:
            return ("unavailable", decision.reason or "当前口径禁止派这个角色")
        if decision.action == sandbox.APPROVE:
            return ("available", f"需人工点头后放行（{decision.reason or '按最严口径处理'}）")
        return ("available", f"自动放行（{decision.reason or '只读免审'}）")
    return probe


def _register_agent_capabilities(registry: CapabilityRegistry) -> None:
    """把受控选项目录里的角色登记成能力目录条目（``kind="agent"``）。

    四条口径（契约 v48 第四十七节）：

    1. **目录条目一一对应**：目录里一个角色 = 目录里一条能力（``agent_<角色>``）；
    2. **角色固定**：这一条的入参里角色是写死的那一个（模型不能在选这条能力时
       换成别的角色）；
    3. **不新增权限来源**：可用性问的是产品自己的委派口径，不是新开的口子；
    4. **只登记不扩权**：登记进目录**不等于**给了权限——能不能动手仍走既有授权网关。
    """
    from .subagents.roles import ROLES as ROLE_SPECS
    from .subagents.roles import role_request_model
    from .tools import delegate_task

    for role in ROLE_SPECS.values():
        registry.register(RegisteredCapability(
            id=f"agent_{role.key}", version="v1", kind="agent",
            description=f"{role.title}：{role.summary}",
            required_permissions=("file.write",) if role.writes else ("file.read",),
            side_effect="local_write" if role.writes else "none",
            input_model=role_request_model(role.key), output_type=str, tool=delegate_task,
            availability_probe=_agent_probe(role.key)))


def _generation_tool() -> Any:
    """执行期模型生成这一步的**目录占位**执行体。

    这一步不由通用派发器直接调用：它要**执行期**的运行上下文（模型、授权、
    工作目录、运行号），由执行器（`tasks/orchestrator.py`）绑定后派发。
    真被通用路径调到时就说清"这一步要走执行器"，不假装自己能跑。
    """
    def generate_document(**kwargs: Any) -> str:
        raise RuntimeError("执行期模型生成这一步必须由执行器派发")

    generate_document.__name__ = MODEL_GENERATE_DOCUMENT
    generate_document.__doc__ = (
        "由执行期模型生成内容并落成产物（这一步由执行器派发，不直接调用）。"
    )
    return generate_document


def default_registry(*, scope: str | None = None, store: Any = None,
                     include_agents: bool = False, task_id: str | None = None) -> CapabilityRegistry:
    """产品自己登记的能力目录。

    ``scope`` 是**本次任务的适用范围**（有项目归属的任务就是它的项目标识）。
    给了范围，才登记经验类能力——范围未知就不登记：
    目录不替产品冒充"这条经验现在能用"。

    ``task_id`` 是**本次任务**。给了它，才登记"被指派给这个任务试用"的候选
    （阶段二）：别的任务的试用项不在这次的可选集合里。

    ``include_agents`` 决定**角色类能力**（``kind="agent"``）是否登记进来。
    对外的能力目录接口（`list_capabilities`）把它打开，于是目录里看得见
    「有哪些子 Agent 可以派」；计划编排器那一侧保持关闭——
    委派由主 Agent 通过 `delegate_task` 走（契约 v48 第四十七节）。
    """
    from .tools import read_file, write_file
    registry = CapabilityRegistry()
    for tool, permission, effect in ((read_file, "file.read", "none"), (write_file, "file.write", "local_write")):
        registry.register(RegisteredCapability(id=tool.name, version="v1", kind="tool",
            description=tool.description, required_permissions=(permission,), side_effect=effect,
            input_model=tool.args_schema, output_type=str, tool=tool,
            availability_probe=_policy_probe(tool.name)))
    from .tools import read_file_chunk
    from .execution.file_chunks import ReadFileChunkRequest,TextChunk
    registry.register(RegisteredCapability(id="read_file_chunk",version="v1",kind="tool",
        description=read_file_chunk.description,required_permissions=("file.read",),side_effect="none",
        input_model=ReadFileChunkRequest,output_type=TextChunk,tool=read_file_chunk,
        availability_probe=_policy_probe("read_file_chunk")))
    from .tools import summarize_sales_csv
    from .sales_contracts import SummarizeSalesCsvRequest,SalesSummaryOutput
    registry.register(RegisteredCapability(id="summarize_sales_csv",version="v1",kind="tool",
        description=summarize_sales_csv.description,required_permissions=("file.read",),side_effect="none",
        input_model=SummarizeSalesCsvRequest,output_type=SalesSummaryOutput,tool=summarize_sales_csv,
        availability_probe=_policy_probe("summarize_sales_csv")))
    # The merge capability: parallel branches are combined here, under a rule the
    # product implements. It is part of the parallel mechanism (M3 段 2), not an
    # enterprise capability: the rule set lives in ``apcore.tasks.merge``.
    from .tasks.merge import (MERGE_CAPABILITY, MergeBranchOutputsOutput,
                              MergeBranchOutputsRequest, merge_branch_outputs)
    registry.register(RegisteredCapability(id=MERGE_CAPABILITY,version="v1",kind="tool",
        description=merge_branch_outputs.description,required_permissions=("file.write",),
        side_effect="local_write",input_model=MergeBranchOutputsRequest,
        output_type=MergeBranchOutputsOutput,tool=merge_branch_outputs,
        availability_probe=_policy_probe(MERGE_CAPABILITY)))
    registry.register(RegisteredCapability(id=MODEL_GENERATE_DOCUMENT,version="v1",kind="tool",
        description=("由**执行期**模型生成内容并落成产物：这一步先读工作目录里的材料"
                      "（materials 里列相对路径）与已发布经验的口径（experiences 里列经验能力标识），"
                      "再由执行期模型按 brief 综合撰写，最后由写文件能力落盘。"
                      "正文不是规划期写死的——规划期写不出来的报告，执行期才写得出来。"),
        required_permissions=("file.write",),side_effect="local_write",
        input_model=ModelGenerateDocumentRequest,output_type=str,
        tool=_generation_tool(),availability_probe=_policy_probe("write_file")))
    if scope:
        if store is None:
            from .tasks.store import TaskStore
            store = TaskStore()
        _register_experience_capabilities(registry, scope=scope, store=store)
    if scope and task_id:
        if store is None:
            from .tasks.store import TaskStore
            store = TaskStore()
        _register_trial_capabilities(registry, scope=scope, store=store, task_id=task_id)
    if include_agents:
        _register_agent_capabilities(registry)
    return registry
