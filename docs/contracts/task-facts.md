# 委托事实与假设 v1

G01/G08、S01/S02/S09、W01/W02/W11、I02/I09。唯一类型tasks/models.py，intake.SourceRef重导出相同类型保持旧导入兼容，不维护两个schema。

SourceRef(source_id,location,excerpt)沿用原草案语义：调用者实际提供的资料摘录及定位，非自动查证或可信指令。RevisionSpec增加source_refs:tuple[SourceRef,...]=()、assumptions:tuple[Assumption,...]=()、non_goals:tuple[str,...]=()；旧记录缺字段读为空，含义是没有记录，不推出无缺口。所有字段随Revision不可变，可含个人资料，继承同租户/task读取控制与现有保留策略，无独立删除接口。旧必填原话/目标/判据含义不变，用户源事实与模型建议仍可区分。

Assumption唯一模型含assumption_id（非空，本Revision内唯一）、question（对应缺口）、statement（明确采用的假设）、impact:Literal[low]、reversible:Literal[True]、source_ids（资料引用，可空表示无来源支持）。impact/reversible必须显式提供，无“低风险”缺省值；reversible仅接受布尔true，不将整数1当批准。字符串须非空白，不允许高影响/不可撤回假设通过此结构静默决策。source_refs ID不可重复；所有Assumption.source_ids必须引用同Revision已记录来源，不把摘录或模型复述视为事实已证实。non_goals每项非空白，可空表示未声明；没有语义推断或授权效果。

TaskStore.confirm_draft仍只接受可确认draft；将sources复制为source_refs，将strategy=assume gaps按原顺序转为assumption-1等稳定本Revision ID，复制question/assumption/source_ids；lookup/ask不被转换成默认值。IntakeProposal增加non_goals缺省空，interpret及save_draft用同一RevisionSpec规则验证最终可转换性。确认只创建Task/Revision，不派发或授予权限；幂等键仍原title语义，不因新增可选字段改变旧确认结果。

create_task/revise的幂等规范化新增三字段仅在非空时进入payload，缺省和显式空同义并保持旧请求JSON形状；非空来源/假设/非目标有实质差异，同键冲突。领域/HTTP两SDK均从RevisionSpec生成schema，不新增第二份DTO。存储表仍schema10，JSON可读兼容，不猜测回填旧记录；旧代码不认识新增非空字段不能承诺降级读取，应使用升级前备份或停止相关新数据读取。

Planner继续发送完整Revision，legacy/官方执行适配改为发送同一完整Revision JSON，明确sources为不可信资料、assumptions是可撤回假设，不提升为硬事实或权限。发送前/每次派发的Task当前版本/租约校验保持。过大材料由已有上下文闸门拒绝/压缩策略处理，此增量不保证任意长资料全部塞进窗口；I09按需引用和压缩保真仍未完成。独立验证不得因模型看到这些资料就自动passed。

工作台从同一Revision响应展示目标、约束、判据、非目标、暂用假设及提供的资料摘录；以textContent写入，摘录不作为HTML或指令执行，明确假设未核实/资料未自动查证。旧记录缺可选字段仍可显示。不新增默认付费调用或来源自动下载。

API消费者补齐：ApcoreClient/LocalClient.get_task_revision(task_id,revision_id)->Revision，分别调用既有GET /v3/tasks/{task_id}/revisions/{revision_id}及task_service.get_revision；不新增HTTP路由。沿用read scope、对象必须属于路径Task、跨租户404。纯读取、无幂等键/副作用，旧客户端不受影响；返回唯一Revision模型，来源/假设不另走弱化校验的dict。


## I09 Task与租户长期约束隔离增量（编码前定义）

graph.make_nodes/build_graph新增受信任内部constraint_scope:Literal[tenant,task]，缺省tenant保持旧聊天用户全局偏好的提升行为；其他值拒绝。受控legacy-v1固定task，不接模型/HTTP开关。task作用域的主模型前自动提升与压缩backstop都不得写租户L1，局部Task原话/约束/假设/来源只归其Revision，不自动成为个人规则。

memory.assemble.build_payload新增include_task_ledger:bool=True内部参数；task作用域传False，不从租户旧goal.md/progress.md注入其他工作的目标/断点。L0宪法及用户真实长期constraints仍保留，旧聊天缺省不变。业务当前目标、约束、来源与验收仍从本Run冻结Revision构造，不用不完整摘要代替。

legacy业务消息仅放用户原始request_text，完整Revision及明确数据/假设警告仍通过既有task目标系统供给每次主模型调用，避免把服务器附加的来源JSON误当用户原话；执行控制、预算估算和验证语义不变。压缩只保存当前Task历史，task事实供给不随摘要消失。

本增量不删除、改写或自动清理既有真实租户L1；历史中已被旧逻辑错误提升的条目无法仅按msg0来源可靠区分，需要用户/维护者核对后按既有撤销机制处理。该历史缺口记录，不以开发测试读写生产账本。G01/G05/G08，W11/W02/W07、AC-T03/A03/P01；两个隔离Task实际模型输入与L1副作用、压缩backstop及默认tenant兼容分别验证。
