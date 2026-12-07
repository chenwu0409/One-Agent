# I09 版本绑定文本片段：实际结果

HEAD18d023310f1c204dd569a1d09828f6eb08b88a32；DEV-ROOT1.4及现行源规范修订未变，全部已有差异未提交保留。不部署、不访问生产数据、不运行真实模型或任意宿主代码。

| 变更 | 目标/规约 | 实现 | 实际证据 | 局限 |
|---|---|---|---|---|
| 真实范围/版本/边界 | G01/G08，W11；AC-P01，DEV-06 | execution/file_chunks、tools.read_file_chunk | UTF8/中文/emoji无损拼接、摘要绑定、非零偏移须原digest、文件改变拒绝；空/目录/大文件/二进制分别验证 | 最多8MiB UTF8，不是任意文档解析 |
| 能力schema与实际模型消费 | G03/G01，W04/W05/W11；R07/R09，AC-F02/P01 | registry、legacy/langchain工具集及ToolMessage | 实际第一片段无约束、第二片段有约束，两执行器后继主模型输入含中段硬约束；真实Action各2次 | 合成模型不证明语义理解质量 |
| 结构化计划输入输出 | G02/G08，W06/W11；DEV-03/06 | orchestrator验证TextChunk后转JSON | SDK公开创建计划→head.next_char/digest绑定middle→middle.content写实际文件→原TextContains复验passed；实际工具3次 | 确定性文本保留例，不证明任意研究交付 |
| 原控制路径及授权保持 | G05，W07；AC-A01/A03/C01/C02 | execute_action预检/实际IO/原AuthorizedModel | 私有目录/硬链接/路径别名、未知字段/数值字符串等反例；旧read_file批准不覆盖新工具，拒绝前无预留/派发；旧执行配置工具不增加 | 非OS沙箱，仍有宿主竞态边界 |
| 不混用读取及观察版本 | G04/G06/G08，W08/W09/W11 | execute_action文件观察一致性 | 读取A后观察时替换B，Action为unknown，回执无正常output，不能成功复用 | 未提供通用外部效果补偿 |

## 执行

全部使用隔离临时AP_HOME、AP_MAEF_OFFLINE=1及合成模型，不读真实运行状态。

- 首轮新增片段/能力/两执行器：31 passed、1 failed（10.53秒）；新增断言错看最后自检输入，修正为实际middle工具回执后主模型输入。
- 后续广关联：56 passed、1 failed（56.90秒）；中段示例因emoji码点计数误把约束放到首段，保留预期并修正合成资料、增加首段不含/第二段包含断言。专门复现该旧材料场景1 failed（28.00秒），随后用修正材料重验。
- `pytest tests/test_file_chunks.py tests/test_capabilities.py tests/test_task_api.py tests/test_langchain_executor.py tests/test_legacy_executor.py tests/test_recovery.py tests/test_review_automation_worker.py -q -o faulthandler_timeout=45`：57 passed（56.05秒，exit0）。
- `pytest tests/test_file_chunks.py::test_old_read_file_grant_does_not_authorize_the_new_range_tool tests/test_file_access.py -q`：22 passed（3.24秒，exit0）。只新增反例，未再改产品代码。
- I04轮转专项及旧监督16 passed（27.77秒，exit0）；该结果在本I09变更前取得。上面的57包含变更后的轮转纵向回归。

本包已实现并通过上述离线行为检查；最终全仓另记录，不能冒用I04之前1150基线。代码schema/API/两执行器从唯一类型消费，旧字符串工具与已保存tool_names保持。两处旧测试从精确2项能力改为3项，是已定义的新能力目录扩展，保留旧能力及版本断言，不降低其约束。

未覆盖：真实模型长资料理解/监督成本、完整Revision来源外置、自动检索/摘要保真、二进制文档、跨设备界面、官方安全恢复、任意代码隔离执行、独立审核。机器未发现docker命令，没有假装用宿主Shell完成隔离行为验证。当前无新增界面流程，因此本包未重复浏览器验收。


## 任务上下文作用域补强（后补增量）

实际反例：旧legacy-v1把Task原话/完整Revision放入HumanMessage，主模型前自动提升产生4条租户L1记录，隔离测试1 failed（1.56秒）。不是推测风险，也没有访问真实用户L1。

修复：graph.make_nodes/build_graph明确constraint_scope=tenant/task，旧聊天缺省tenant；受控legacy固定task，主调用及压缩backstop不写租户L1。仅原始request_text作为HumanMessage，完整Revision仍从当前Task目标系统供给；agent/finalize两个payload构造都排除旧goal.md/progress.md，L0及明确个人constraints保留。没有删除或迁移历史账本。

初步作用域/旧事实/压缩/记忆回归36 passed（4.38秒，exit0）。随后收尾也纳入作用域，并强化压缩测试为实际记录promote调用（防止异常被吞掉导致假通过）；`pytest tests/test_task_constraint_scope.py tests/test_task_facts.py tests/test_file_chunks.py tests/test_compress_quality.py tests/test_compress_fixes.py tests/test_memory.py tests/test_langchain_executor.py tests/test_legacy_executor.py tests/test_task_budget_reservations.py -q -o faulthandler_timeout=45`：113 passed（22.49秒，exit0）。

此前轮转+片段完整基线已确认1172 passed（493.59秒，exit0），日志C:/Users/<user>/Documents/Codex/oneagent-context-full-20261202.log及.result.json；该运行开始后才新增本作用域代码/反例，不能算覆盖本补强。本补强后的最终全仓另执行并记录。

历史限制：旧版本已经写入真实L1的条目来源通常仅msg0，无法自动可靠区分个人规则与任务资料；须维护者核对并按已有撤销机制处理。开发者没有因此清理或读取生产记忆。旧聊天全局自动提升仍保留原行为，不能把本次v3业务Task隔离外推为所有旧聊天任意引用都具备语义识别。

最终确认：作用域补强后完整隔离离线全仓1177 passed（411.55秒，exit0），oneagent-scope-full-20261202.result.json/.log均已核对。随后用户要求暂停开发，进入目标/任务计划评估；未继续新增产品代码。真实效果及独立审核仍未验收。
