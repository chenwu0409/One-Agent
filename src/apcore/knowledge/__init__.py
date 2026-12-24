"""知识层：经验候选的形状、来源接入、只追加账本，以及验证、发布与撤回。

模块分工明确：

- ``candidates``：形状与状态流转规则的**唯一来源**（四要素、允许的流转、适用范围匹配）；
- ``sources``：来源接入——只取产品已经记录的事实，指针解析不到就不入库；
- ``store``：只追加落库与读取（任务库 ``records`` 表，新增种类，不改既有表结构）；
- ``registry``：提出／验证／发布／撤回的**唯一实现**（M4 段 2 与段 3）——验证必须发生在新任务上，
  读数只看终态产物，发布与撤回都要人批准，撤回批准即生效且历史不抹；
- ``assets``：**经验资产目录与移交导出**（E1 阶段一，只读）——目录只收已发布经验，
  按项目归集；导出只出对外口径，逐条带内容摘要、整体带一份清单摘要。
"""
from .assets import (  # noqa: F401
    EXPORT_VERSION,
    KnowledgeAssetCatalog,
    KnowledgeAssetExport,
    KnowledgeAssetExportEntry,
    KnowledgeAssetGroup,
    KnowledgeAssetInternalView,
    KnowledgeAssetView,
    catalog_digest,
    content_digest,
    entry_payload,
    export_assets,
    list_assets,
    scope_roots,
)
from .candidates import (  # noqa: F401
    ALLOWED_TRANSITIONS,
    CANDIDATE_KIND,
    STATES_REQUIRING_APPROVAL,
    CandidateApproval,
    CandidateRecord,
    CandidateSource,
    CandidateState,
    KnowledgeConflict,
    UnresolvableSource,
    scope_matches,
)
from .context import (  # noqa: F401
    GAP_CRITERIA,
    BusinessLineView,
    ContextHit,
    ContextSearchResult,
    FactReferenceView,
    FactView,
    confirm_fact,
    create_business_line,
    get_fact,
    list_business_lines,
    list_facts,
    list_references,
    propose_fact,
    record_reference,
    revise_fact,
    search_context,
    withdraw_fact,
)
from .fact_store import FactLedger  # noqa: F401
from .facts import (  # noqa: F401
    ALLOWED_FACT_TRANSITIONS,
    BUSINESS_LINE_KIND,
    FACT_KIND,
    FACT_SOURCE_KIND_LABELS,
    REFERENCE_KIND,
    BusinessLine,
    FactConfirmation,
    FactConflict,
    FactRefused,
    FactSource,
    FactState,
    KnowledgeFact,
    check_fact_transition,
)
from .registry import (  # noqa: F401
    ADOPTION_KIND,
    PUBLICATION_KIND,
    REVOCATION_KIND,
    VALIDATION_KIND,
    Adoption,
    AdoptionRefused,
    KnowledgeRegistry,
    Publication,
    PublicationRefused,
    Revocation,
    RevocationRefused,
    Validation,
    Verdict,
)
from .sources import (  # noqa: F401
    propose_from_source,
    record_failure_evidence,
    resolve_source,
)
from .store import KnowledgeLedger  # noqa: F401
