# M1 验证收口与验收包

2026-12-04。**本轮开发与验证已收口，可提交有界M1验收；人的接受尚未代填。** 目标是个人/OPC边界明确的委托从原话到实际产物、授权、独立验证及版本交付，不代表已达到全场景可信伙伴或组织级要求。

## 最后验证结果

原冻结全仓：1503项，1501通过/2失败/0跳过，退出1；源码及测试等380个冻结输入前后未变。两失败都因一个明确离线Model缺usage/apcore_offline，产品正确记录proposal_usage_unknown，未进入它们要测试的在途写阶段。仅改[test_repair_inflight.py](../../../../tests/test_repair_inflight.py)的本地Model标记并增加executing阶段断言；未改产品/配置/依赖、实际停止/撤销/回执/额度期望。

按用户“只跑剩余”要求，仅两个原失败参数stop/revoke复验：2通过/0失败/0跳过，pytest24.64秒，整个采集29.30秒，退出0，输入未变。**覆盖闭合为1501项原通过复用＋2项补验通过，没有再跑全仓，也没有伪造一次1503全绿的执行。** 原失败保留：[全仓原记录](FINAL-REGRESSION.json)、[剩余两项记录](FINAL-RESIDUAL.json)、[综合覆盖与输入摘要](VERIFICATION-CLOSURE.json)。

## 原12项场景矩阵

原ID/原话/预期不改，详见[完整矩阵与逐项身份/摘要](ACCEPTANCE-MATRIX.json)。七项真实闭环观察包括CODE03明确注入错误后的模型修复；另有一项真实拒错、两项离线控制、两项延期，层次不混计。

| 原案例 | 观察结果 | 核心证据 |
|---|---|---|
| CODE-01 | 真实闭环观察通过 | [B04-LIVE-CODE01-FINAL.json](B04-LIVE-CODE01-FINAL.json)、[独立核对](INDEPENDENT-CODE01-PROOF.json) |
| CODE-02 | 真实闭环观察通过 | [B04-LIVE-CODE-CASES.json](B04-LIVE-CODE-CASES.json) |
| CODE-03 | 真实闭环观察通过 | [B04-LIVE-CODE-CASES.json](B04-LIVE-CODE-CASES.json) |
| CODE-04 | 离线控制通过 | [READINESS.json](READINESS.json) |
| DATA-01 | 真实闭环观察通过 | [B05-LIVE-M1-NORMAL.json](B05-LIVE-M1-NORMAL.json) |
| DATA-02 | 真实闭环观察通过 | [B05-LIVE-M1-NORMAL.json](B05-LIVE-M1-NORMAL.json) |
| DATA-03 | 用户明确暂缓 | [READINESS.json](READINESS.json) |
| DATA-04 | 离线控制通过 | [READINESS.json](READINESS.json) |
| RESEARCH-01 | 真实闭环观察通过 | [B05-LIVE-RESEARCH1-REVIEW.json](B05-LIVE-RESEARCH1-REVIEW.json) |
| RESEARCH-02 | 真实闭环观察通过 | [B05-LIVE-REPAIR2-REVIEW.json](B05-LIVE-REPAIR2-REVIEW.json) |
| RESEARCH-03 | 真实检出错误（原交付failed） | [B05-LIVE-BATCH2.json](B05-LIVE-BATCH2.json) |
| RESEARCH-04 | 后续M4，未执行 | 原案例保留，当前不计通过 |

CODE01最终真实理解保留v3允许写/保护SHA，真实规划首次合法，实际7读/2允许写、真实Chromium颜色和新增声明式回归两观测通过，品牌/无关页未变；14项限定独立核对通过。CODE02保留接口/最小改动与金额5测试；CODE03编译成功的固定错误先failed，再由模型在同RepairCycle修复并复验passed，原失败不改。DATA01为2订单/30.50/重复1/异常1，DATA02程序处理10000行得10000.00且不将全量CSV送模型。研究结论仅核对给定材料，不证明外部来源真实性。

## 架构与契约对应

| 交付 | 目标/工作包 | 实现与定义 | 验证边界 |
|---|---|---|---|
| 真实受限代码与浏览器检查 | G03/G05/G06/G08，W05/W07/W09/W13 | [检查契约v3](../../../contracts/isolated-code-checks.md)、execution/isolated_checks/isolated_worker、verification/code_jobs/code_evidence | 固定折扣/静态登录页profile，独立授权，默认关闭，不是任意代码库执行器 |
| 写范围与保护文件版本 | G05/G06，W07/W09 | code_check_contracts、criteria、execution/tools、code_input/delivery | 显式允许路径及固定保护SHA；不宣称监控所有外部程序/未登记文件 |
| 规划响应、诊断与安全恢复 | G02/G08，W03/W08 | [规划v9](../../../contracts/planning.md)、[Job v9](../../../contracts/planning-jobs.md)、proposal_attempts/runtime | 单次仍1调用，显式纠正最多2；旧丢失响应不补造，旧已提交事实优先对账 |
| 同义API/两SDK/工作台 | G05/G06/G08，W13 | api、sdk/client、static/ap-client/task-workbench | UI实际Chromium8检查；真实只读快照/明确写替身，服务端控制证据另列 |

两领域[独立审核及关闭问题](INDEPENDENT-REVIEW.md)结论均为限定范围READY；原方案/失败/未知、原样本源码身份均保留。工作区全部既有改动保留未提交；未部署、未改MAEF源码/发行包、未访问生产数据。MAEF仍仅使用已核实release公开命令。

## 限制与验收边界

DATA03混币种按用户要求暂缓，RESEARCH04知识撤回归M4，不计通过。单次受控样本不证明统计稳定性；质量/耗时/人工监督负担的完整O目标阈值及测量仍未完成，不能把工程闭环验证当作O01–O08全面达成。独立审查为Agent而非人工；图谱/污点分析和所有内核/断线故障组合未覆盖。人的Acceptance继续独立，human_acceptance=null。

MiniMax评测累计228109/500000 token（输入＋输出），余271891；更早25607单列，历史253716；无未知/在途评测。本次剩余验证新增模型token为0。人民币费用、人工监督秒数未知，不填零。

当前工作停在M1验证收口，**不自动进入M2、不再重跑已完成验证或真实样本**；后续按用户要求先对齐范围与优先级。统一接续入口仍AGENTS→DEVELOPMENT→STATUS，本包旧“下一步”均以最新当前区和本验收包为准。

## 正式验收审核

用户要求验收后，已完成[工程与目标分层审核](ACCEPTANCE-REVIEW.md)：有界工程闭环通过；完整目标指标阈值/测量不足，目标级仍未验收，人的接受未代填。本次仅核对现有证据/当前版本，未重跑测试或模型。
