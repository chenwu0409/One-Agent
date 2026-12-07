# B03 有界数据程序处理与独立核验：实际结果

2026-12-02。DEV-ROOT1.9/EXEC-ORDER1.0，原源文档修订未变；开工依据[B03-DESIGN](B03-DESIGN.md)，契约[sales-csv](../../../contracts/sales-csv.md)。HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，原跟踪与未跟踪改动均保留未提交；本轮相关源码/配置/测试最终摘要见B03-FILES.json，不冒充历史或全仓快照。不部署/生产读取/外部写入/真实付费模型。

## 目标到证据

| 变更 | G/S/W/I与契约 | 实现 | 行为与证据 | 未覆盖 |
|---|---|---|---|---|
| 结构化只读计算 | G03/G05→S04/S05/S07→W04/W05/W07→I03；sales-csv v1 | sales_contracts、execution/sales_csv、tools、capabilities、两执行器 | 明确口径/冻结摘要，真实去重异常计算，10000行输出小于1500字符，8MiB/100000行上限，无Shell/网络 | 不支持任意数据格式/币种换算/通用代码 |
| 原生授权与版本 | G05/G08→S07/S02→W07/W08；DEV-05/07/09 | execution/tools、原Action/计划回执 | 私有输入预留前拒绝；旧read_file授权不覆盖新能力；原目录版本保留；读取与观察版本变化unknown | 非OS沙箱/宿主竞态仍有边界 |
| 独立复算及证据 | G06/G08→S08→W09→I04；artifact-checks v4、delivery v3、automatic-verification v4 | verification/sales_summary、CheckResult.input_artifacts、basis/acceptance | 不调用执行算法，整数分重算；错误总额/源/口径failed或unknown；源改变新核验stale、旧交付passed不变；旧接受不覆盖新源 | 只证明明确口径下业务计算，不证明LLM理解口径 |
| 公开链路与展示 | G08→S10→W13/W14→I00/I04 | SDK typed计划绑定保存、工作台方法与源摘要标签、readiness v2 | 公开SDK计算→写报告→监督→Delivery→正常接受持久化；两执行器实际消费统计ToolMessage、不含原始CSV行；node语法检查 | 未做新增标签真实浏览器检查；尚无专用CSV表单/美化表格 |
| 原DATA案例 | G03/G06/G08→W14 | eval/task_readiness、READINESS.json | DATA-01有效2/30.50/重复1/异常1；DATA-02有效10000/10000.00；均实际计算、保存、独立复算并检出注入错误总额 | fixture手工冻结契约，不等于自然语言理解/规划质量已测 |

## 实际运行（各组有重叠，不累加）

全部pytest为新临时AP_HOME、AP_MAEF_OFFLINE=1，原生临时文件与合成模型；未调用真实模型。

1. `pytest tests/test_sales_csv.py tests/test_capabilities.py tests/test_artifact_checks.py tests/test_delivery.py -q -o faulthandler_timeout=45`：34 passed，29.56秒，exit0。
2. 新能力/目录/片段/自动核验/材料刷新/语义交付/要求/TaskAPI/原案例/编排：116 passed、1 failed，148.43秒，exit1。失败为test_task_api目录仍只期待旧3项，新能力实际已注册；依据新契约将精确集合改为4项，仍保留原工具和版本拒绝断言。旧manifest测试显式排除两个新增空引用字段，继续按历史shape逐字摘要比较，没有改历史manifest实现。
3. 补固定Decimal精度、不继承调用者舍入环境及源规范路径一致性后：`pytest tests/test_sales_csv.py tests/test_task_api.py::test_plan_api_uses_registered_capability_versions tests/test_semantic_review_delivery.py::test_old_deterministic_manifest_omits_empty_semantic_reference tests/test_orchestrator.py tests/test_recovery.py tests/test_tool_execution.py tests/test_file_access.py tests/test_development_docs.py -q -o faulthandler_timeout=45`：84 passed，48.99秒，exit0。
4. 实际受影响schema/worker消费者：`pytest tests/test_intake.py tests/test_intake_sessions.py tests/test_planner.py tests/test_planning_jobs.py tests/test_langchain_api.py tests/test_worker_delivery_path.py tests/test_repair_verification_resume.py tests/test_review_automation_worker.py -q -o faulthandler_timeout=45`：53 passed，96.69秒，exit0。
5. 随后仅补新数据交付正常接受/原接受持久化断言，无产品改动：`pytest tests/test_sales_csv.py::test_sdk_plan_to_versioned_delivery_and_source_change_cannot_reuse_pass -q`：1 passed，2.13秒，exit0。
6. `python scripts/evaluate_m1.py --output docs/eval/one-agent-upgrade/M1/READINESS.json`：实际4 passed/0 failed/8 not_run，exit0；原12案例与protocol_digest保留，M1仍not_accepted，所有goal_verdict=not_evaluated；真实费用/质量/监督时长仍null。结果内保留临时workspace、Task/Run/Delivery、错误总额交付与源摘要定位。
7. node --check工作台、check_development_docs及git diff --check已检查；交付前再核对当前链接/语法，不重跑无关测试。

没有新增全仓：当前M1还未具备已验收的稳定最小核心业务闭环，不能回答1.9规定的整体完整性/下一轮依赖门槛。旧1186只为本轮前基线，不能覆盖B03；当前以关联和真实确定性场景证据支持工程结论。

## 当前边界及接续

B03明确业务边界下的程序计算/独立验证工程阻断已解决，原需求理解/自主规划效果未验收，独立人工审核未发生。产物为结构化JSON统计报告与来源/异常定位，非通用表格清洗软件或美化报表。源改变需要修订目标源版本再计算，不能静默沿用旧输入；旧未知/失败/接受均保留历史。

B04受限代码/视觉验证的实际环境接入尚缺，见[B04-ENVIRONMENT](B04-ENVIRONMENT.md)；只读证据未发现配置MAEF CLI或PATH中的Docker/Podman，未穷举整机隔离产品，未安装或伪用宿主Shell。B05真实需求理解/研究评审效果仍需要明确真实模型预算与独立评分/监督证据。后续按M1阻断继续，不因以上缺口转向知识发布、通用并行或租户计费平台扩建。根持续目标工作台仍先前暂停状态，本轮授权不等于工具已将其恢复；不冒称整体完成。
