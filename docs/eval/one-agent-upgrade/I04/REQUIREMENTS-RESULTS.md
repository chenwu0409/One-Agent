# I04 预定检查：实现与验证

2026-12-01，DEV-ROOT1.4现行清单未变，HEAD18d0233及全部差异未提交未部署。G01/G06/G08→W01/W02/W09/W13，契约verification-requirements.md、artifact-checks v2、delivery v2；独立复核及真实模型质量未执行。

唯一类型抽为records.Record及criteria的判别联合，旧tasks.models.Record/verification.artifacts检查器导入重导出同一类；RevisionSpec/IntakeProposal.required_checks复制到正式不可变版本，非空精确覆盖所有criterion-N。旧空字段幂等形状保留。交付按规范化路径、类型及完整预期值比较，阻止事后换列/数值/路径/类型；相同Decimal尾零表示不造成无意义拒绝。Delivery.check_basis区分revision_bound与caller_configured，旧JSON缺省不回算旧摘要。

IndependentReview目前只记录尚未提供独立评审，真实版本读取后unknown，不调用模型或代码；普通接受拒绝，明确限接受保留未知。未绑定的历史任务仍支持原基础检查，界面明确其与完整目标对应关系未独立确认，不回填虚假绑定。此增量不证明方法语义充分或三类业务任务达成。

测试：test_verification_requirements及产物/交付/intake/facts关联 **55 passed in 15.64s**；补公共私有路径403反例后，预定检查/file_access/task_api关联 **48 passed in 32.17s**。反例有实际错误CSV、弱化方法在capture前拒绝、路径非法/缺项/重复项、声明成功仍unknown、旧请求/旧交付JSON兼容、HTTP正式任务→Plan实际写文件→预定检查；私有控制文件不能通过公共交付读取，错误体不含哨兵。

全仓隔离离线：独立临时AP_HOME、AP_MAEF_OFFLINE=1，`.venv/Scripts/python.exe -m pytest -q`，**991 passed in 294.72s，exit0**。全仓启动后另补了纯工作台显示代次保护；该JS部分另经node语法检查及下述真实延迟浏览器验证，不冒称991逐项覆盖所有异步显示时序。文档入口PASS。

## 浏览器证据

本机8879，临时home/项目，合成CSV和代码文本；Run ended由隔离夹具建立，仅验证验证器/UI，不声称夹具执行过真实业务代码。CSV任务展示预定列/总额/行数，“检查产物”没有可编辑输入（只读DOM字段数0），按预定方法读真实CSV后显示金额30.50、行数2通过。独立评审任务source.py虽含成功声明仍待核实，无普通接受按钮，未填限制备注不能接受；填“仅接受草稿，业务行为尚未经过独立验证。”后限接受，刷新重开仍待核实且保留备注。预览与标签均已关闭。

快速操作暴露旧UI的响应竞态：接受请求尚未返回时切回列表，迟到render可能覆盖后来视图。已增加交付区域显示代次，并在切换Task时清除旧操作/禁用直至新事实加载。单独8880隔离预览把接受响应延迟2秒：点击接受后立刻返回列表，只读确认服务器已生成1条Acceptance后再观察，仍是“已保存的交付”列表，没有被切回详情。该预览仅改测试实例的响应时延，生产代码无sleep；标签和服务已关闭。

尚缺：自然语言与方法的独立语义对应验证、真正代码行为检查/研究事实核验、自动检查与修复循环、失败/多设备完整UI、三类真实任务目标评测。下一增量把已预定检查接监督器自动验证，再进入有界修复；不因本切片而将I04或M1标完成。
