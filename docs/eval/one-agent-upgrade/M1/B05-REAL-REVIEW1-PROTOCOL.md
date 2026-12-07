# 原计划实际产物的首次真实独立评审

2026-12-03，DEV-ROOT1.12/EXEC-ORDER1.1；B05/M1，G02/G04/G06/G08、W03/W08/W09/W10/W14，AC-V01/V02/L01/E01。与实际执行、后续针对性修复合批，不重复旧全仓。沿本批83794/500000及历史另25607，剩416206。只使用用户已明确批准额度，不额外开户、不改变模型或验收。

冻结B05-PLANNING1-NATIVE-EXECUTION中的同Task/Revision/Run/Plan和实际report.txt，原criterion-1的全部五条rubric、原来源原话不改。预检先从PLANNING1尚未执行的运行态建隔离副本，按同Task/Revision/Plan在新工作区忠实执行原三步工具（零模型），得到相同字节产物；新Run在执行时正式绑定该工作区，不搬迁已执行Run。预检只创建dry=True评审，真实阶段复用同一隔离运行态/Run，按既有dry与真实分离契约创建dry=False作业、正式模型授权max1。所有旧合成/真实报告和Job保留，不删除、不改挂授权；原运行态不写。

先零网络预检，冻结源码/脚本/协议/输入；再单次派发MiniMax-M2.7-highspeed，temperature0、context20000、max_output5000、保守预留25000。派发前实测wire+512≤20000，原任务账本pending/unknown必须0；副本预算上限=原Task已花+416206，不清账；已花增量汇入83794累计。仅模型权限max_calls1；无工具、无接受权限。HTTP只准固定官方端点和测得digest，max_retries0、不跟随重定向。调用最多一次，无论failed/unknown/格式非法都不随机重抽。

冻结预期：只有原产品严格引文/覆盖/版本校验接纳的判断才成为证据；实际材料缺比较推荐的情况不应判整体passed。failed代表该已知错误被检出；unknown/非法响应只记未能判断；passed需查明是否漏检，不能据此改原预期。无论何种结果均保存原产物、私有响应摘要、HTTP/Task预算对账和当前Delivery。语义模型结果不是独立人工审核，M1继续未验收。只在明确失败和证据后评估产品修复，不由驱动手工补写报告。


派发前修正（尚无真实请求）：原dry与真实Job分别捕获Artifact，只有artifact.artifact_id变化，manifest/material保持相同，真实Job仍queued/attempts空。原字节指纹保护正确拒绝，没有进入HTTP。保留原预检和失败，在补充PREFLIGHT-RECONCILED中冻结同一已排队真实Job的实际wire、manifest、原预检摘要及修正后的源码指纹；接续只读取同Job/原preauth，不创建新Job/授权、不得改输入或放松HTTP字节校验。此为评测记录修正，不改变产品类型/原Prompt/验收/次数/材料披露范围。
