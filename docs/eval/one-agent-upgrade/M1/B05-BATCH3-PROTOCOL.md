# 第三批：配对判据与缺口策略固定基线

2026-12-02用户明确：继续20,000 token，不够可自行增至100,000。本轮按新增20k、每次20k增量、总上限100k执行；历史25607不清账，原余9734不重复加到本批。每次增加只因下一阶段实际保守预留不足，先落盘原因，不增加同版本模型尝试次数。原失败/已用尝试全部保留，新临时任务只代表新代码实验，不冒充旧业务恢复。

DEV-ROOT1.10/EXEC-ORDER1.0不变，B05仍优先；当前intake v4/structured-model-output v4，94关联已通过。冻结同第二批RESEARCH-01有界原话（report.txt、一个综合项、仅给定材料）、DATA-03原话及CNY/USD资料、固定反向报告RESEARCH-03；原材料/评分不变。每模型阶段一次，不修JSON、不补长、不抽样求通过。正常草案/方案严格合法才能执行，实际报告交Review；反例真实评审不通过才构成有效证据。新代码整批同时包含正常/决定/反例控制，独立人工审核未发生。

scripts/evaluate_m1_batch3.py复用第二批透明runner，唯一变化为新的输出/历史对账/可审计额度扩展；真实入口MiniMax-M2.7-highspeed不变，Token Plan原本地Key，合成资料，零凭据输出。每阶段MockTransport测原生产payload正文bytes+512+输出2500/1500，实际请求SHA一致；聚合各Task spent+reserved在当前额度内才派发，pending/unknown立即停。源码运行前后摘要一致。Task自身预算100k是最终授权硬上限，当前批额度更窄由派发guard落实，不代表当前就消费100k。

无Shell、MAEF执行或真实业务写入，仅新临时工作区原生读写；不代用户接受、不降低原12验收。结果B05-LIVE-BATCH3.json存在拒绝重跑。剩余真实质量/独立审核/环境决定分别报告；M1未验收，不为此启动全仓。G01/G02/G05/G06/G08→W01/W02/W03/W07/W09/W14，I02/I03/I04/I05/I00、M1；AC-T01/L02/V01/V02/C02/E01。


## 真实失败后必要修复的新规划基线

第三基线固定结束14028（历史39635），无pending/unknown。Planner字段生成约束已按planning v5修复，53关联通过22.13秒；只对受影响正常RESEARCH-01做下一代码基线，输入/评分保持不变，每阶段仍一次，不修原响应。独立输出B05-LIVE-BATCH4.json，runner evaluate_m1_batch4.py必须读取上批已知用量与SHA，carried14028、本轮限额沿用已提高40k，必要时按原授权20k递增至100k；不是新开100k。新Task子账本与已用量聚合，历史总=25607+本轮聚合；原旧Job不重启。未修复DATA-03与已有真实有效反例不重复调用。正常Intake如改变验收粒度仍保留失败，不人工代替Planner生成报告。


## Windows保存保真修复后的新代码基线

BATCH4已完整结束：本轮26666、历史52273、无未知。正常Intake/Plan通过及实际执行ended，Review因多行引用LF与保存的CRLF不符严格unknown。原失败不改。tools.write_file改为精确UTF8字节保存，3个真实临时文件用例修复前失败，最终53关联通过11.22秒；不放宽任何引用规则。

B05-LIVE-BATCH5.json仅同正常样本的新代码差分，每阶段一次、要求/材料/评分/输出上限不变；runner读取BATCH4摘要/已知聚合26666，沿同本轮当前40k，必要时递增至100k硬上限，不是新增额度。参与摘要显式加入tools.py，生产代码运行中不改；本批最后再核对。其他分支不重跑，若失败先记录具体原因，不自行追加同基线尝试。


## BATCH5后独立I/O控制回归（非完整自主链路通过）

BATCH5正常Intake输出合法但needs_lookup，未选择检查方法；保留并停止该基线，实际新增2692，本轮累计29358、历史54965。不能不断重抽Intake。

为验证已定位写入缺陷，只执行一个事前限定的BATCH6固定控制：冻结BATCH4真实模型已提出且合法的TaskSpec和Plan原样，经新临时Task/项目公共API保存及原生执行，报告内容来自原Plan literal，不改字句/评分/方法，不重启原ReviewJob。新文件必须与原Plan.content.encode完全相同；单次独立Review严格引用，保留任何结果。此实验仅验证IO修复后的固定报告控制，不能算本轮真实Intake/Planner完整自主成功。输出B05-LIVE-BATCH6.json，carried29358/当前40k/最终100k，历史基数25607保持；参与tools.py源码摘要。若未知即停，不自动尝试第二次。


## BATCH7：方法能力语义供给后的固定三场景

继承本轮31978/当前40k/最终100k，不新开额度；历史基数25607。只新增Criterion类型的支持范围/权限描述，原字段/validator/未知处理不变；关联检查见DESIGN。BATCH7完整正常/必要决定/错误反例，同第三批原话/材料/评分、每模型阶段一次，正常须自主Intake及Planner，不采用固定计划替代。原BATCH5 needs_lookup不纠正，单独新代码基线。来源摘要包含criteria.py/tools.py，不在运行中修改代码；若仍unknown/失败则如实保存，不自动重复。


## BATCH8：按用户调整仅正常委托，机械绑定由程序生成

现行DEV-ROOT1.11/EXEC-ORDER1.1，混币种暂缓，本基线只有RESEARCH-01，不运行DATA-03。planning v6模型视图将literal_inputs与output_inputs分开，严格转换回旧领域DTO；repair-planning v2同步实际UTF8写入预测，82关联通过22.46秒；完整两类产品夹具升级到新视图2通过6.28秒。其他要求/材料/评分仍原有界正常任务，不人工补计划/检查。每模型阶段一次，失败原样保留。

继承BATCH7已知47957及源码结果摘要，当前额度60k、最终100k，历史基数25607；新报告B05-LIVE-BATCH8.json存在拒绝重跑，来源摘要包含新转换及repair_evidence/criteria/tools，沿同本轮聚合，不因换基线另开100k。不把人类独立审核或M1记为通过。预算必要时只按原授权提升并落盘原因。


## BATCH9：一次已知截断后的资源配置对照

BATCH8正常Intake通过，Planning finish_reason=length，实际7741=5241输入+2500输出，其中2053为reasoning，输出JSON截断；Planning保留response_truncated并未采纳。本轮58661、历史84268，用量已知。代码新转换及同内容修复守卫82关联通过，两类新格式完整离线链路2通过；并未真实证明新格式规划质量。

不更改生产默认或旧Job；单独建立资源对照B05-LIVE-BATCH9.json，仅正常RESEARCH-01，同材料/评分/schema/Intake2500/Review1500，Planner输出改5000（增加推理与JSON空间），每阶段一次。此为评测资源配置变化，不称代码新收益，不把原length修成通过。runner新Task基线仍继承58661/当前80k/最终100k累计。真实正文按新cap零网络测量+SHA guard，不删材料减预留，不同版本样本不混算成功率。用户已批准必要时自主至100k，不增加同业务Job尝试上限、不恢复混币种。


## BATCH10：隔离Intake随机差异的规划资源控制

BATCH9在Intake即未就绪，未触发Planner5000，结果保留；本轮61582、历史87189，无未知。为只评规划输出空间，不再重抽Intake，冻结BATCH8实际已合法接受的草案原内容，转换成同RevisionSpec，经公共API在新临时Task建立，原方法/来源/全部要求保持，Planner5000一次→受控实际执行→Review1500一次。报告B05-LIVE-BATCH10.json。不是新完整Intake成功，不与其他基线拼成同一任务成功；真实Planner是否完整/合法与独立交付分别记录。

继承61582/当前80k/最终100k，所有新Task预算聚合且保守预留不足即not_run；原业务Job/记录不改、不增加原尝试。本资源控制无产品代码改动，不扩建能力/重复混币种，不改变评分。


## BATCH11：下一原案例RESEARCH-02，非重复正常任务求通过

正常RESEARCH-01各失败保留，不再随机重抽。资源控制BATCH10完整返回但literal/output同名冲突，严格unknown；本轮68957、历史94564，无未知。当前代码/runtime合法性门槛不改。按原12案例的下一独立需求“比较两种方案，优先本地低并发且成本可控”建立有界输入变体：report.txt、一个综合验收项、只核对提供材料。来源options.txt：A本地低并发/复用电脑/许可0元/维护与电费未知；B独立集群/租赁500元每月/运维未知。评分须按约束推荐、已知成本与未知分开、主张可追溯，不手工预填答案/Task契约/计划。

每模型阶段一次，Intake2500/Planner5000/Review1500，完整产品路径同前；报告B05-LIVE-BATCH11.json，carried68957、当前与最终100k，历史基数25607。保守预留不足则not_run，不减少输入/协议余量/输出cap凑预算，不触发混币种。此为不同代表需求，不算RESEARCH-01修复成功；未运行阶段和独立审核仍未测。
