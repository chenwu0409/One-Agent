# 原生只读数据能力的业务决定等待 v1

G01/G04/G05/G08，W01/W02/W07/W08/W13/W14，M1/B05/DATA-03。唯一纯事实类型decision_contracts.BusinessDecision，异常SalesBusinessDecisionRequired；所有者为任务事实与执行接缝。不是授权、不是人已回答的决定，不修改Approval/Acceptance。

BusinessDecision包含服务器固定code（currency_policy_required/duplicate_policy_required）、question（固定说明，不执行材料指令）、path（项目内规范相对来源）、digest/size_bytes（实际已读版本）、record_number（CSV逻辑记录序号，表头为1）。字段必填，大小不超过8MiB，SHA256格式严格；无缺省成功。模型/客户端不能提交RunProblem或伪造已批准回答。原数据不复制到问题正文；位置和摘要仅当前Task/租户可读，沿原任务留存/备份策略，无独立删除接口。

SalesBusinessDecisionRequired仍继承ValueError，供原生销售计算在混币种/同订单不同金额时抛出；正常SalesSummaryOutput和能力v1 schema不变。网关仅对实际服务器原生summarize_sales_csv识别该异常：已通过原授权并实际读取，重新核对文件观察与异常事实的digest/size；一致时Action.failed，回执保存action_id/business_decision/files，不生成output/report。调用及失败结算保留，不当未派发。若再读取/观察失效、控制异常或普通ValueError，则原Action.unknown/对账流程不变，不能一律当可澄清拒绝。

RunProblem新增business_decision和decision_action_id，缺省null表示未记录此类事实，两者须同时出现且code一致；store.block_run只允许绑定本Run实际failed的原生只读Action及回执，进入waiting_decision，当前Step blocked，后续写入未派发。旧记录无需SQL迁移（schema11）；旧响应读取兼容需支持可选字段，新版本不重写历史响应。

Supervisor遇这种等待返回needs_decision，既有次数/预算保持，不自动重试、换模型或增加授权掩盖缺失口径。原地resume在领取/清problem前拒绝；同键重放仍按原幂等契约，不能把新grant或“继续”当作口径答案。缺回执/普通外部未知继续reconcile。用户真正更改要求或更正资料时，保留原失败，停止旧Run、创建新TaskRevision/Plan/Run；新版本固定所选资料摘要与口径、保留原话/来源，不自动猜汇率或选重复金额。

UI仅显示问题和源定位，并指出需确认后修订；不展示虚构报告、默认汇率或“已验证”。现有API/两SDK沿Run类型传同一事实；尚无新增通用回答端点或自动资料过滤/换汇能力。正常、混币种、重复冲突、观察变化、普通异常、重启读取、补权拒绝、用户修订后新运行以及原12案例均留实际证据。控制通过不证明真实LLM理解/提问质量。

两模型执行器补强：legacy-v1/langchain-v1在原网关回执返回后读取同一受控BusinessDecision，保存waiting_decision并阻止后续模型/工具派发。只读来源拒绝不是一次可供模型自行忽略的ToolMessage。两者问题展示/持久化与监督等待同plan-v1；原模型执行器的通用自动恢复仍未开放，不能据此称已实现。
