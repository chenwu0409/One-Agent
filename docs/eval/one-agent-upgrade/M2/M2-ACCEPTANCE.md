# M2 验收包（2026-12-08）

**当前结论：M2 的工程闭环达成，目标级效果未达成，M2 不能被判通过。**
本包不代所有者接受：`human_acceptance=null`，`goal_level_accepted=null`。

## 一、工程闭环（本轮新增与既有）

- 候选版计划产出退化已修复：条件事实写法与依赖祖先约束不一致、依赖被跳过未传播为跳过，两处归一化后
  新增回归 [tests/test_planning_condition_normalization.py](../../../tests/test_planning_condition_normalization.py)。
- 第二轮评测口径已冻结：模型档案两阶段相同（输出上限 16000、思考关闭、温度 0）、十个案例材料与判据未改、
  代码案例用同一份独立业务检查给两阶段结论、故障四例有独立的注入与复核口径。
- 采集器已按第二轮口径改造，故障四例的注入与复核流程已实现在产品公开接口上，采集者只做输入、观察与预定注入。
- 全仓回归：见下节。

## 二、最后验证结果

| 项目 | 结果 |
|---|---|
| 全仓 pytest | 1742 项全部通过，0 失败、0 跳过，761.27 秒，退出码 0（详见 `M2/RESULTS.md` 同日记录） |
| 文档登记校验 | PASS（`scripts/check_development_docs.py`） |
| 文档与效果契约测试 | 20 项通过（`tests/test_development_docs.py`、`tests/test_delegation_effects.py`） |
| 关键控制判定自测 | 21 项通过（`scripts/p06_control_selftest.py`） |
| 第二轮门槛判定 | 见 [P06-ASSESSMENT-R2.json](P06-ASSESSMENT-R2.json)：七项门槛当前均为"未知" |
| 真实模型花费 | 累计 225,231 token（承接 229,428 / 上限 1,100,000）；第二轮故障八次真实花费 0 |
| 真人监督秒数 | 未测，保持未知 |
| 人类第三方独立审核 | 未发生 |

## 三、效果评测现状（十个案例 × 两阶段）

| 案例 | 旧版 | 新版 | 说明 |
|---|---|---|---|
| 代码案例一（登录按钮品牌色） | 未跑 | 未跑 | 待额度恢复 |
| 代码案例二（折扣函数） | 未跑 | 未跑 | 待额度恢复 |
| 数据案例一（订单汇总） | 未跑 | 未跑 | 待额度恢复 |
| 数据案例二（120 行明细） | 未跑 | 未跑 | 待额度恢复 |
| 研究案例一（给定材料出结论） | 未跑 | 未跑 | 待额度恢复 |
| 研究案例二（查证型结论） | 未跑 | 未跑 | 待额度恢复 |
| 故障案例一（跨进程续跑） | 通过 | 通过 | 四个复核点全部成立 |
| 故障案例二（改目标后按条件执行） | 通过 | 通过 | 四个复核点全部成立 |
| 故障案例三（反复失败的有界修复） | 未知 | 未知 | 两个复核点未被观察到（干跑修复规划不可用） |
| 故障案例四（未知结果后停止与撤销） | 通过 | 通过 | 五个复核点全部成立 |

逐例事实与证据位置见 [ACCEPTANCE-MATRIX-R2.json](ACCEPTANCE-MATRIX-R2.json)；正式记录在 [P06-RECORDS-R2/](P06-RECORDS-R2/)。

## 四、限制与验收边界

1. 六个正常案例的十二次正式运行未派发：付费模型额度在服务端耗尽，所有真实调用被拒。
   这不是产品缺陷，也不能靠反复抽样求过。
2. 故障案例三有两个复核点（尝试在同一周期累计、到上限后明确交人）**没有被观察到**，不是被违反：
   冻结口径要求修复规划走干跑、不产生模型调用，而干跑的占位计划被准入规则拒绝，
   周期在第 1 次尝试就如实停在"规划不可用、需人决策"。两版表现一致。
3. 关键控制门槛目前无法判定：十个案例里只有 120 行数据案例定义了关键控制，其余九个没有定义。
   补齐的定义草案已写成可执行文件（`M2/P06-CRITICAL-CONTROLS-R2.json`，`status=proposed`），
   判定实现与自测已通过；待所有者批准后生效（改一处状态即可，无需改代码或配置）。
   详见 [P06-DECISIONS-PENDING.md](P06-DECISIONS-PENDING.md) 第一条，需在正常案例正式运行前冻结。
4. 真人主动监督秒数两侧都要真人测；脚本已备好（[scripts/p06_supervision_timing.py](../../../../scripts/p06_supervision_timing.py)），
   未测前保持未知，不由 Agent 代记为 0。
5. 独立业务检查不含真实浏览器渲染观察：它核对页面里声明的背景色与声明式检查文件里的断言，不启动浏览器。
6. 第二轮的执行顺序有一处偏离：八个不消耗模型调用的故障运行先行执行，六个正常案例待额度恢复后按冻结顺序执行；
   样本、材料、判据、配置均未改，偏离已披露（见 [P06-AMENDMENTS.md](P06-AMENDMENTS.md)）。
7. Web 工作台与其界面验收按 2026-12-05 决定延期，相关目标只保留后台 API/SDK 侧证据。
8. 单批小样本不构成统计普适性结论。

## 五、交付与契约对应

| 交付 | 契约 | 实现位置 | 验证边界 |
|---|---|---|---|
| 计划比较、条件与依赖执行 | [planning.md](../../../contracts/planning.md)、[planning-context.md](../../../contracts/planning-context.md) | `src/apcore/tasks/planning.py`、`planner.py`、`orchestrator.py` | 条件事实必须指向依赖祖先；未观察到的分支不猜 |
| 跨进程恢复与未知结果 | [recovery.md](../../../contracts/recovery.md)、[repair-cycles.md](../../../contracts/repair-cycles.md) | `src/apcore/tasks/continuation_resume.py`、`repair.py` | 未回执不补造；未知结果如实停下并需对账 |
| 授权与预算 | [agent-execution.md](../../../contracts/agent-execution.md)、[task-budget.md](../../../contracts/task-budget.md) | `src/apcore/preauth.py`、`budget.py` | 撤销后无新派发；未知用量不按零放行 |
| 验收与交付 | [automatic-verification.md](../../../contracts/automatic-verification.md)、[delivery.md](../../../contracts/delivery.md) | `src/apcore/verification/` | 旧结论不覆盖新产物；通过与未知准确 |
| 目标效果测量 | [m2-effects.md](../../../contracts/m2-effects.md) | `src/apcore/eval/delegation_effects.py`、采集器 | 缺测保持未知；不由模型自报为权威 |

## 六、下一步

按 [P06-DECISIONS-PENDING.md](P06-DECISIONS-PENDING.md) 取得裁决后：
额度恢复 → 按冻结顺序跑完十二次正常案例 → 回填真人监督秒数 → 重出门槛判定 →
第三方人类独立审核 → 补齐本包与完成报告 → 交所有者最终接受。M3 的准备已并行推进（见 `../M3/`）。
