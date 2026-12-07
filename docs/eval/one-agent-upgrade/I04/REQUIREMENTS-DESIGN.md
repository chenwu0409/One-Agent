# I04 任务判据与检查方法绑定：开工记录

2026-12-01。DEV-ROOT1.4及现行源修订不变，HEAD18d0233，全部已有差异保留。用户恢复连续开发，既定范围内本地实现/离线验证；不部署、不用真实业务数据或未批准付费模型。

G06/G01/G08→S01/S02/S08/S10→W01/W02/W09/W13→I04/M1；R01/R02/R06/R10，DEV-03/04/05/06，AC-D02/D04/D05/V01/V02/E01、O06。当前Revision.criteria仅文字，Delivery按顺序criterion-N保证逐项覆盖，但调用者可在交付时把业务要求对应成任意“包含文字”检查。文本检查通过是真的，然而不能证明忠实于预定方法，事后换容易方法也未拦截。

先定义contracts/verification-requirements.md，再实现：RevisionSpec可选required_checks，非空时必须完整绑定全部判据到项目内产物路径和唯一检查schema；内容随Revision不可变。Delivery只能执行该版本已定义的方法，改目标/列/预期/检查器类型拒绝，不能交付时弱化。无法机器确认的项可明确independent_review，执行返回unknown、普通接受拒绝，人的限接受仍保留unknown。

正常例：任务创建时明确sales.csv amount总额30.50，实际30.50通过、错误30.00失败；交付请求改成文本包含30.00或换列/路径，在读取/检查前拒绝。失败例：代码业务要求暂只有独立评审说明，文件存在仍unknown，不能靠模型自报pass；修改要求必须新Revision，旧Run/交付规则继续失效。

结构选择：抽出apcore.records.Record为无IO共同基类，tasks.models重导出维持原导入；检查类型移到apcore.criteria纯契约模块，verification/artifacts继续重导出原类型名，不复制两套schema，避免Task模型导入IO检查模块的循环。新增ArtifactRequirement(path,criterion)，复用同一Criterion判别联合（旧三种＋明确unknown的independent_review）。RevisionSpec/IntakeProposal及确认转换消费同一类型；旧required_checks缺省空，不猜测回填或把旧记录当已绑定。

幂等：新增空字段从原create/revise规范化payload省略，旧请求重放不变；非空检查定义属实质请求差异。存储JSON增量不改表版本。Delivery新增check_basis，旧记录缺省caller_configured，新绑定记录revision_bound，服务生成且纳入绑定交付清单。旧三种基础检查保留原行为与限定说明，不把历史记录重新认定为完整业务验证。

UI：草案/任务展示预定检查；有绑定时直接生成只读配置并实际检查，服务器仍独立校验防绕过；未绑定的旧任务仍用原显式配置流程并说明仅检查指定内容、对应关系未独立证明。人的接受不改检查事实。新增独立评审检查目前明确不调用模型、不执行代码、不伪造评审。

此增量不能自动证明自然语言与方法语义一致，不能代替真实代码行为、研究事实核查或独立效果评审。后续仍须按O06错误反例和三类真实任务扩展；本设计不是缩减整体G06验收，新增字段/测试数量不是目标完成证明。
