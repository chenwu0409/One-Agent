# I06 新复验证据后的周期接续

2026-12-01。DEV-ROOT1.4及现行源清单未变，HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，所有差异保留。语义评审全仓1122通过，后补历史引用专项7项通过；这不是本增量证据。

G04/G06/G05/G08→S06/S08/S02/S07/S10→W08/W09/W10/W13→I06/M2，R02/R04/R05/R06、DEV-03/04/05/07/09、AC-R02/R04/V01/V02及O04/O06/O08。持续授权内离线实现，不派发真实付费评审或部署。

现状：Cycle派生Run已ended但新语义方法尚无Job证据时，advance保存verification_unavailable/needs_decision。后来ReviewJob明确完成且AutomaticVerification发布新passed/failed时，Run版本无需改变；现有resume只支持冲突和执行补权，拒绝新核验已解决的暂停。必须按实际证据接续，不能伪造Run状态变动。

定义先行（repair-cycles v3增量）：只对verification_unavailable允许显式resume，要求暂停阶段executing、当前派生Run/Attempt关联一致且实际ended；所有Action回执/额度已知，最新AutomaticVerification为recorded且passed/failed、对应当前Run/Revision、Delivery为revision_bound且任务方法未改；重新读取全部产物，摘要与交付一致。未知/stale/blocked、旧要求/停止/改项目仍拒绝。原Cycle、模型/授权、轮次、原交付和人的接受不变；返回原executing阶段，后续advance按新事实收束或在原剩余次数内修复。

接续不触发模型/工具，不因GET出现新证据就自动恢复。复用原POST /resume expected_version/client_request_id与同事务重放、冲突判断；新增原因不需要新API字段/数据库表。UI按原因显示“按最新复验证据接续修复”，不能暗示必须补写权限或重跑已结束Run。未完成工作仍原子核对，不能打断独立Job/Run。

测试必须包含：unknown暂停→明确生成同Run新语义核验→passed接续→同轮verified、原未知交付保留；缺新证据/文件变化/Task改口/外部动作未知拒绝；failed新证据只在原轮次预算内继续，不能改验收或加次数；同键响应丢失/停止后重放不复活。任务级自动创建ReviewJob和付费配置是下一独立增量，本切片不冒充自动化完整闭环。

## 2026-12-02恢复核对

用户已恢复持续目标；根规约DEV-ROOT1.4及清单所列源修订未变，HEAD仍18d023310f1c204dd569a1d09828f6eb08b88a32，全部既有修改及untracked保留。当前先补原中止的五文件修复关联回归及完整离线回归，不将历史1122直接算作本增量已验证。当前环境默认写入范围变为Documents，仓库仍在F盘，运行及后续修改通过环境的授权审查在原仓库进行；不迁移、不覆盖、不提交。新自动评审配置尚未落地，不能将历史设想参数当现行契约。

恢复验证：原中止五文件修复关联42 passed（82.29秒，exit0）；完整隔离离线1129 passed（316.91秒，exit0）。两者覆盖本新核验接续业务变更，不覆盖随后新增的评审模式代码；真实模型与独立审核仍未执行。
