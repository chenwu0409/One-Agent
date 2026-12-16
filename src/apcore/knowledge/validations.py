"""验证读数的自动来源：交付检查完成后，为试用过的候选各记一次读数。

阶段二（I10）。三条纪律：

1. **读数由产品自己算。** 结论来自那次运行的交付检查结果（`passed`／`failed`／
   `unknown`），不由调用方声明，也不由模型自评。
2. **只补记缺失的读数。** 同一候选在同一次运行上已有读数就不再补——
   读数是事实，不是次数。
3. **补记失败不影响交付判定。** 验证读数是知识层的账，交付成不成立是另一件事；
   知识层出错不该把已经算好的交付结论掀掉（错误不被吞掉：读数补不上时
   读数就是缺的，界面与台账照实显示"没有读数"）。

入口只有一个：`record_validations_for_run`。
"""
from __future__ import annotations

from typing import Any

from .registry import KnowledgeRegistry, Validation


def record_validations_for_run(store: Any, run_id: str) -> tuple[Validation, ...]:
    """为这次运行里试用过的候选各记一条验证读数（产品自己算）。

    读数的结论由 `KnowledgeRegistry.evaluate` 从该次运行的交付检查结果算出：
    检查全部通过是 ``passed``，有未通过是 ``failed``，缺测是 ``unknown``。
    """
    knowledge = KnowledgeRegistry(store)
    run = store.get_run(run_id)
    results: list[Validation] = []
    for use in knowledge.uses_for_run(run_id):
        existing = knowledge.validations(use.candidate_id)
        if any(item.task_id == use.task_id and item.run_id == use.run_id
               for item in existing):
            continue
        try:
            results.append(knowledge.evaluate(
                use.candidate_id,
                actor="product",
                reason="这次试用之后由产品按交付检查结果自动记读数",
                validation_task_id=use.task_id,
                validation_run_id=use.run_id))
        except (LookupError, ValueError):
            # 候选已经撤回或状态不允许再评估：这条读数不补，历史保留。
            continue
    return tuple(results)


__all__ = ["record_validations_for_run"]
