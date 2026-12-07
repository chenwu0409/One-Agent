# I04 任务级自动评审：开工设计与实施记录

2026-12-02。DEV-ROOT1.4、TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2版本未变；HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，全部修改/untracked保留。依据目标映射W09/W10/W13及详细方案5.4，不另造通用Agent循环。当前补回归42项通过，评审模式边界已实施、关联结果在单独记录；这些都不证明本自动化已存在。

G04/G05/G06/G08→S06/S07/S08/S02/S10→W07/W08/W09/W10/W13→I04/I06、M1/M2；R02/R03/R04/R05/R06、DEV-03/04/05/06/07/09/10，AC-A02/A03/C01/C02/D05/V02/R02/R04、O04/O05/O06/O08。开发/验证只使用临时材料和合成模型，不部署、不启动真实付费评审。

## 必要变化及实际代码入口

当前ReviewJob只能在Run结束后逐次显式配置模型/授权；worker.run_supervision_cycle只扫描配置Run和RepairCycle。语义方法自身不是模型授权，所以不能简单在unknown分支找默认模型。需要独立持久的任务版本评审配置，用户一次明确授权之后，worker按原配置对原生文件执行的新材料自主verify，并将实际Delivery交回原监督/修复链路。

采用模块化单体及原schema11 records/requests/events。新增ReviewAutomation领域配置/控制器，复用review_jobs单次领取、modelcall/AuthorizedModel、Task预算、review_evidence和automatic，不复制校验器、模型调用或Job状态机。Job创建和自动化归属关联同事务；停止与创建串行。worker不在Web启动时自动部署。

## 实体及接口约束（编码前在领域契约补齐精确schema）

ReviewAutomation绑定task_id/revision_id、project_id/workspace、明确criterion_ids、model_key/preauth_id及dry；scope只允许该Revision已定义的semantic_review。用户明确给max_model_calls，服务端上限再收紧，首次锁定，不由材料变化、换Run、新请求或恢复清零。该上限是自动派发次数约束，不是新增授权或金额额度；实际调用仍通过原预授权和同Task预算。数量范围、服务端默认上限须在contract/type中唯一确定，不能散落在worker/UI。

配置有服务器UUID、version、actor、UTC时间、status=active/needs_decision/stopped、程序reason、owned_job_ids和最近实际观察。原配置固定；需要更换授权时通过显式恢复决定保留新引用，原引用及次数历史保留。未知供应商结果、未结算预算和次数耗尽不能通过恢复或换ID解除。Task改口/项目换根后不继承旧配置，需按新版本明确决定；Task预算仍跨Revision保留。

每TaskRevision/模式最多一个配置。dry与真实配置/证据严格区分，真实证据不可被dry替代；从演练转真实必须显式给模型、授权和上限，不隐式转换原配置。候选接口沿用现有模式：按Task创建/列表，按automation_id读取、advance、stop、resume；写需run scope，读需read；创建/恢复client_request_id与状态/事件原子，expected_revision/version防旧请求。GET不推进，advance单次最多派发一个模型调用。最终请求/响应/状态码和字段卡需在coding前补齐。

## 调度与恢复

先核对Task有效Revision/停止、项目根、实际授权和Task预算；同Task仍有未结束Run/规划时等待，避免读取正在写入的旧产物。选择最新当前版本已结束Run，按预定方法读取完整实际材料。已有同材料真实评审可复用；确定failed不重抽，交由原有修复策略。新材料可创建新Job，但同一配置累计次数仍受限。

只有本配置明确创建/接管并原子关联的Job可自动执行、停止或按原授权有界重试，不接管不同配置的人工Job。实际派发之前，Job领取与自动化剩余次数核对同事务；公共run入口也不能绕过所属自动化的上限。claimed/unknown占用次数，not_dispatched保留历史且不记作真实付费尝试。合法已知响应但结构/引文错误可在原Job政策与自动化双重上限内按固定授权重试；未知结果/预算/权限变化转人工，不盲重发或挑更宽授权。

停止配置时同事务阻止新Job关联，停止其未结束的owned Jobs发布；不取消独立Run/规划/人工评审，不声称撤回在途调用或费用。晚回响应如实保存但不通过停止传播发布通过。配置后没有新材料/结果时保持等待，不因观察ID变化制造进展，也不重复写无限日志或挤占独立任务。

新ReviewJob终结后调用既有纯核验。RepairCycle若因verification_unavailable暂停，只有该任务已有明确自动评审配置覆盖本次方法、同Run新核验已known且上下文一致，才能以可追溯控制器决定调用原resume_cycle；不得直接改Cycle状态、增加轮次或自动处理其他需人决定原因。即使自动评审通过，也不替人Acceptance。

## 先验验收

正常纵向：配置Task评审→原生计划产物→worker自动Job→失败证据→原修复周期→新材料评审→原方法复验及Delivery，无每个派生Run再填模型授权。实际模型/工具调用计数与原任务预算、旧失败记录/新通过及人的未接受逐项核对。

反例：未配置零模型调用；配置只覆盖指定方法；两worker竞争不重复；请求丢失/重启不加次数；provider结果丢失不再调用；多材料/换Run/换请求共享上限；撤权/停止/改口/换根后无新派发；真实failed不能用dry刷新；人工Job不被擅自接管；同材料复用不调用；API/两SDK/UI和真实浏览器配置/停止/重开一致。

开工时仅设计，以下接续记录更新实际实施；不能以本文件存在标记任务自动verify完成。实现、行为回归、真实质量和独立审核仍分别报告。

接续开工：已完整读取现行入口并补读源规范；1133全仓已确认exit0，HEAD和全部工作区差异保留。精确实体/接口定义先落实docs/contracts/review-automation.md v1，类型automation_models，实际ReviewJob/worker/service/API/SDK/UI为本包影响位置。次数1..20、服务端只收紧，计数从Job Attempt派生；nullable automation_id兼容旧记录，schema11不变。实际回归及未覆盖随后回填；没有重大目标/授权/验收变更。

## 本次实施与验证（2026-12-02）

实体/接口先定义于docs/contracts/review-automation.md；新增automation_models/automation，复用原ReviewJob及modelcall/Task预算，不新增通用模型循环。Job归属创建、领取累计上限、停止owned Job以及原Cycle接续的配置门禁由同一写事务约束；新公开接口/两SDK/JS工作台及显式worker已接通。服务端等待上限冻结，超时只转待对账，不释放未知预算或重新派发。最新运行失败/停止时不借旧ended身份评新材料。

39项关联通过（90.28秒，exit0），涵盖新类型/API/两SDK/worker完整修复纵向、旧监督及新证据接续；随后补充的派发前撤权→明确补权→原Job接续专项1 passed（1.44秒，exit0）。此前宽关联46 passed（86.11秒）不覆盖最后等待超时增量。实际命令、映射与局限见REVIEW-AUTOMATION-RESULTS.md。

真实浏览器在全隔离临时服务中完成缺字段阻止保存、明确模型/授权/上限保存、单次推进、实际原文/来源引文、交付通过但未替人接受、刷新持久、停止不再显示推进。服务已关闭；状态库实际1 Job/1 Attempt、Acceptance0、配置stopped。超时提示最后增量未单独再做浏览器交互，类型及后端场景已验证。未测试多设备/多视口、真实模型或独立审核。

全仓回归正在执行，不能将此前1133基线标为本包通过。恢复时优先读取C:/Users/<user>/Documents/Codex/oneagent-automation-full-20261202.result.json和同名.log，再核对当前差异；若进程仍活跃不重复启动。

调度复核增量：发现worker按records顺序取前limit个active配置，已完成但保持等待新材料的旧配置可使后续配置永久饥饿。G04/G08→S06→W08/W10，按review-automation.md新技术游标实体定义修正；仅元数据扫描轮转，不修改模型/授权/预算策略。当前全仓运行仍覆盖修正前产品基线，游标变更需单独关联及最终全仓验证。
