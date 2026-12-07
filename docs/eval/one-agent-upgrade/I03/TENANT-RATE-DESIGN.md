# I03 租户费用预留与账本可靠性：开工设计（仅设计）

当前状态：依用户2026-12-02纠偏决定列为后续增强，暂缓实施；开始新开发先读[M1闭环优先清单](../M1/CLOSURE.md)，本设计不单独授予立即开工。

2026-12-02。DEV-ROOT1.4/现行源文件版本未变；HEAD18d023310f1c204dd569a1d09828f6eb08b88a32及所有既有改动保留。G05/G04/G08→S07/S02→W07/W08/W13→I03/M1/M2；R03/R04/R05、DEV-06/07/09，AC-C02/R03/R04/E01。仅已授权本地开发/隔离离线测试，不清理真实账本、不请求真实模型费用。

## 已查证缺口

实际ratelimit.py用进程内RLock、直接写JSON，_read解析失败回空账、record_spend写失败吞异常，record_model_call缺usage/价格以零处理。调用前gate只查已经结算成本，没有跨Task并发预留，重启时虽然有文件但并发可丢账。Task预算的原子预留已修复，不等于租户共享限流同时可靠；当前STATUS一直保留该缺口。

原实现是从window_started_at计算的固定统计窗口，不是真正逐笔滚动24小时；本包先保持窗口原语义，不以修复并发为由偷偷改成本政策。界面/文档应称当前统计窗口；完整滚动策略作为后续明确增量。

## 最小实现方向

复用同一FileLock、原子临时文件替换、budget._call_bounds/actual_amount的费用单位和保守模型界限；原spend_ledger.json兼容读取，新增有版本的TenantRateReservation。每次真实模型派发前同租户锁内检查已结算金额+所有未解决预留，再申请此次上界；modelcall共用控制，换Task/Agent/Run不能清零租户累计。离线假模型不收费、不占真实额度；不绕过模型/工具原授权。

TenantRateReservation服务器UUID、Task/模型引用、最大可能成本（可空）、status=held/settled/released/unknown、actual_cost_cny可空、UTC created_at/reason；唯一类型从Pydantic生成。未知价格无法满足已启用金额cap时拒绝派发；cap关闭仍保留未知计量，不记作0。真正not_dispatched才能release；provider未知或结算失败保留预留，窗口到期不能释放可能在途的旧预留。

调用后租户结算与Task预算分别幂等，任一不能确认不采用正常模型结果；跨账本不假装原子。需要消除record_usage/record_model_call重复记账路径，原直接记账入口仍保留但必须如实记录未知、写失败抛出。原始费用小数不用6位舍入抹成0。并发写/读、reset均用同一跨进程锁；控制数据损坏/不可写不能当空账放行。

snapshot保留旧字段，增加pending_calls/reserved_cny/unknown_cost_calls等真实可见状态。reset仅运维权限原路径，拒绝清除held/unknown与未知直接账目，不借reset绕过未知成本；不提供假对账接口。旧JSON读取及新格式回退/备份边界须在精确契约里明确，自动迁移只在被授权真实业务今后写账时发生，本开发测试不读取真实账本。

## 开发前仍须补齐

docs/contracts/tenant-rate.md精确实体/字段、文件版本与旧数据转换、内部接口/错误/幂等、HTTP DTO兼容及模型调用窗口；当前只设计，产品代码未变。验收至少包含真正多进程抢最后额度/多进程记账无丢失、破损/写失败零调用、调用后账失败保留未知、provider超时无免费重试、窗口变化未解决预留不消失、离线模型及旧Ops/API/Task预算兼容。已执行结果另记，不能以本设计冒充费用保障已完成。
