# I02/I09委托事实保真证据

2026-12-01，开发者离线自测，非独立审核。定义见FACTS-DESIGN及docs/contracts/task-facts.md。唯一类型models.SourceRef/Assumption/RevisionSpec；原intake.SourceRef导入仍为同一类；无数据库表迁移，schema10不变，原记录不猜测回填。

实现：intake.proposal_spec显式复制来源/非目标并转换可撤回假设，proposal_status统一推导；TaskStore在保存和确认时复核真实缺口状态。create_task/revise通过_spec_payload省略新增空字段维持旧幂等形状。Planner已有完整Revision上下文，新增明确假设非事实的说明；两执行器均加载完整持久Revision，原版本/租约检查不变。工作台使用textContent展示同一事实。两Python SDK补齐既有getTaskRevision HTTP读取的get_task_revision方法，不另建路由或权限。

test_task_facts实际检查：确认→重新打开库后原话/资料/假设/非目标保留；假设不混成硬约束，不启动Run；类型重导出一致；高影响/不可撤回/整数1/缺风险字段/空说明/无来源引用/重复身份拒绝；旧JSON删除新增字段及旧幂等响应仍能读/重放，新事实异参冲突；新Revision不改旧假设；伪造draft状态掩盖ask不能存储或确认；三类真实模型调用输入（Planner、Legacy、官方）均读到持久事实，不只检查数据库字段。Planner测试故意返回无效计划并保持unknown，不伪造执行效果。

第一组关联62 passed（19.74s）。一次确认测试暴露局部import放错get_draft而非confirm_draft的NameError，已修正并通过；未删断言。全仓隔离离线命令AP_HOME=独立临时目录、AP_MAEF_OFFLINE=1，`.venv/Scripts/python.exe -m pytest -q`，**950 passed in 211.38s，exit0**，对应新增事实/模型上下文/UI文本代码基线。其后新增4项风险缺省/历史/HTTP与SDK测试及SDK读取方法，首轮发现SDK确实未暴露Revision查询，补定义和两消费者后，task_facts/intake/task_api/sdk关联 **51 passed in 7.84s**。950不覆盖后加SDK方法，51为其增量证据。

浏览器真实路径：临时AP_HOME/业务项目，只有合成sales.csv摘录和低风险草稿标题，预览仅127.0.0.1:8877。进入任务→选择记录，实际显示原话、目标、约束、判据、本次不做、明确“可撤回，尚未核实”的假设、明确“未自动查证”的来源摘录；刷新整个页面后重新选择，全部仍在。摘录包含`<script>不得执行</script>`作为普通可见文本；只读DOM检查hasScriptElement=false。未触发规划、模型调用或业务工具。测试标签页已关闭、预览服务CtrlC停止；无部署。

未覆盖：真实模型的需求理解/风险分类准确性，自动来源查证，草案解决决定流程和公开幂等解释作业，草案确认绑定项目，完整结构化Criterion，超长资料按需回取/摘要保真、三类目标质量与独立评审。此切片是I02/I09最小事实供给，不能标整个I09或M1已完成。旧客户端不能保证读取升级后新增非空字段，使用升级前备份回退，不能静默丢弃新增事实。

## 后续确认项目衔接

上段“草案确认绑定项目”现已作为后续增量实现：ConfirmDraftRequest.project_id可选，服务只接受本租户登记项目，Store确认事务冻结项目；原请求重放先于当前项目存在性检查，旧无项目payload不变。tests/test_draft_project.py四项真实API/SDK用例验证确认→重启读取项目→显式授权官方离线读取README，确认本身无Run；其他租户实际登记的项目不可选；项目注销后原确认重放仍同Task，但执行409且零Action；同键换项目冲突、缺省与null同义。该增量与intake/task_facts/task_api/langchain_api关联 **44 passed in 10.03s**。不改变原950全仓数字的验证基线；新增项目绑定并非已包含其中。

随后TaskStore/SDK/草案项目/官方API/租约/恢复/监督回归 **66 passed in 21.28s**；文档入口检查PASS。无新增待人决定事项。继续公开需求解释与澄清的持久身份/预算及单次派发，不开放裸模型调用。
