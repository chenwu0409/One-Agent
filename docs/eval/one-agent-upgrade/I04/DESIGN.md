# I04 独立检查切片

2026-12-01，依据持续执行授权；DEV-ROOT1.2现行清单，HEAD18d0233，全部工作区差异保留。G06→S08→W09→I04/M1，R02/R06，AC-D05/V01/V02。

本切片可独立于尚未接通的worker实现，不改变总体顺序与权限。正常例：实际CSV金额30.50满足判据；失败例：30.00预期被拒，改动文件后旧摘要stale。契约docs/contracts/artifact-checks.md；唯一类型与实现verification/artifacts.py；调用方未来为交付层。

仅读workspace文件，不执行代码或联网。ArtifactSnapshot与CheckResult独立于Run结束及人的验收。Decimal出现不可精确计算或溢出时unknown，不静默舍入。此阶段尚无产物持久登记、全部验收项聚合、交付API、语义判断或UI；完整I04未完成。
