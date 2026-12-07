# B05 BATCH12：固定RESEARCH-02需求理解恢复协议

2026-12-03。继承BATCH11实际本轮72654/100000、历史98261，剩27346；仅使用此前用户允许自主至100k的同一聚合额度，不另开新20k。原BATCH3–11、原失败、混币种暂缓和M1验收保持。

## 测什么

使用B05-LIVE-BATCH11.json中同一RESEARCH-02原话/SourceRef：比较A/B，优先本地低并发且成本可控；A许可0但维护/电费未知，B租赁500/月且运维未知。完整内容逐字从该冻结报告读取，输入摘要与首个wire摘要对照旧基线。不改要求/验收、不过滤已有事实、不人工预填TaskSpec。

本次只评测真实Intake在新持久恢复/有限字段反馈下的结构完成与停止行为，不是新完整Intake→Plan→执行→Review任务。miniMax-M2.7-highspeed同名API、temperature0、每次输出2500、固定ModelSpec输入保守界20000；同一Session/IntakeAttempt显式one_correction最多两次真实派发，使用仅model能力的max_calls2本地预授权。首次合法/needs_decision/lookup即停止，不为演示纠正破坏合法响应；首次完整且结构非法才由产品自身进入一次纠正；截断/未知/结算失败/停止/不足额度不重发。禁止第三次或重启旧Job、另抽样求通过。

## 严格资源与派发

先--preflight，只用MockTransport+合成Key/离线域名，不读凭据不发真实请求；冻结源文件/依赖/配置/协议摘要及原始输入。--run须已有相同源基线预检且无既有B05-LIVE-BATCH12.json，目标文件原子独占创建；任何已存在报告必须先核对，不删除或覆盖重跑。

固定每次预算预留20000+2500=22500，在新隔离Task账本中设置当前剩27346为上限；总账=72654+新Task实际/未决预留。每次真正调用原modelcall前，用原ChatOpenAI序列化+MockTransport测实际wire；输入wire字节+512不得超过固定20000，原任务已花/已预留+22500不得超过27346，未知/未决不得新增派发。即使新输入更长也不改变ModelSpec；不足时返回明确未派发控制结果，保留原失败和私有响应，不降预留/输出cap或再找新Session。

真实HTTP只允许一次该阶段已测digest和固定api.minimax.chat/v1/chat/completions，max_retries0/no redirects；每阶段记录HTTP派发尝试、实际返回模型与usage，并与原Task预算ledger核对。未知费用/用量保留预留，不当零；模型返回名不符则停止后续。API响应名匹配不证明内部权重。累计实际不得重置、且不自行超过100k。

## 证据与判定

源代码副本和生成运行材料位于独立Codex本地评测目录；只保存明确源文件，拒绝复制实际API Key，不复制用户业务/生产目录。新AP_HOME/Project仅合成options材料，模型无工具权限，不确认草案、不执行/接受业务交付。报告保留源/输入/digest、Session/Attempt/Draft及私有响应digest/诊断、原账本、未知项、耗时；Key只在内存/header，不入代码/命令行/文档。

结构成功=原严格类型/来源/判据绑定接纳了草案；一次纠正效果=真实首次invalid后同Owner第二次admitted。首次即合法只记无需纠正，不能称纠正成功；两次非法/截断/控制拒绝如实保存。草案语义/是否遗漏关键约束仍独立待审，quality_score/cost_cny/监督时长保持null，不将模型自称正确当证据。M1与独立审核保持未验收。
