"""知识层：经验候选的形状、来源接入与只追加账本。

M4 段 1 的落点。三个模块分工明确：

- ``candidates``：形状与状态流转规则的**唯一来源**（四要素、允许的流转、适用范围匹配）；
- ``sources``：来源接入——只取产品已经记录的事实，指针解析不到就不入库；
- ``store``：只追加落库与读取（任务库 ``records`` 表，新增种类，不改既有表结构）。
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
from .sources import (  # noqa: F401
    propose_from_source,
    record_failure_evidence,
    resolve_source,
)
from .store import KnowledgeLedger  # noqa: F401
