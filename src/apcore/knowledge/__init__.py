"""知识层：经验候选的形状、来源接入、只追加账本，以及验证、发布与撤回。

模块分工明确：

- ``candidates``：形状与状态流转规则的**唯一来源**（四要素、允许的流转、适用范围匹配）；
- ``sources``：来源接入——只取产品已经记录的事实，指针解析不到就不入库；
- ``store``：只追加落库与读取（任务库 ``records`` 表，新增种类，不改既有表结构）；
- ``registry``：提出／验证／发布／撤回的**唯一实现**（M4 段 2 与段 3）——验证必须发生在新任务上，
  读数只看终态产物，发布与撤回都要人批准，撤回批准即生效且历史不抹。
"""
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
