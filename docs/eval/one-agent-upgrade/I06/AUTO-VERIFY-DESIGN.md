# I06/I04 监督器自动核验：开工记录

恢复核对：用户重新激活持续目标，根入口及七个源文档修订未变，实际未提交差异保留。已重读目标映射、详细方案、术语、定义规范、验收及R约束。实际preauth无get_reservation公共函数，按现有orchestrator方式读取含撤销授权的reservations，核对settled/outcome/action；不虚构API。当前代码supervise_once的ended分支确实只返回verify，worker会缓存终态，需一起修改。继续既有正常实现授权，不改变权限/目标/验收。

2026-12-01。DEV-ROOT1.4及现行清单未变，HEAD18d0233，全部差异保留。沿连续实施授权，仅读隔离演练资源，不部署、不运行真实付费模型。G04/G06/G08→S06/S08/S02/S10→W08/W09/W10/W13→I06/I04/M1-M2；R02/R04/R05/R06、DEV-03/04/05/09，AC-D01/D02/V01/V02/R03/E01、O04/O06/O08。

现状：supervise_once对ended Run只返回verify观察，worker终态只补一次观察；即使Revision已经定义required_checks，仍需人点击检查。上一I04已能独立执行预定方法，下一最小行为链应让监督器真正调用，不停留在“建议验证”。

设计见contracts/automatic-verification.md。纯确定性核验不调用模型或业务工具；按固定内部幂等键创建一次交付并持久化AutomaticVerification结果。进程在读取/交付写入/结果记录间退出可重新读或复用原交付，不伪造外部exactly-once；只有无成本、无外部副作用的验证读可重试。方法未知、产物不可读/越权、旧要求或待对账动作保持显式未验证/受阻，不创造passed。

实现归属：verification/automatic.py（内部结果实体和核验服务）、tasks/supervision.py（ended前置核验及结果分类）、worker.py（历史verify观察但缺结果时可补核验，终态不挤占活任务）、API/两SDK/工作台只读查询。不新增数据库表，schema11不变；结果作为固定内部operation/key的不可变typed response与事件同事务保存，交付沿现有独立表和稳定请求键。请求日志此处是内部幂等结果存储，不是新的模型任务队列。

正常例：已授权plan写出实际文件、任务预定方法匹配；下一监督周期无需用户点检查，即生成可重开的交付，读取实际金额/行数；零额外模型/工具调用，接受仍留给人。失败例：错误总额failed，独立评审缺失unknown；未知动作/预留/回执阻止自动交付；同键重放不增加第二交付；任务改口/取消/项目根变化阻止过期核验。

本切片先自动verify，下一切片再基于failed证据有界修复/重新规划；unknown或缺授权不以修复名义越界。自动结果和监督决定分开：决定为当时采取的动作，结果从AutomaticVerification/Delivery读取。验证通过只覆盖预定方法，不是完整语义目标，真实质量和独立审核仍未通过。
