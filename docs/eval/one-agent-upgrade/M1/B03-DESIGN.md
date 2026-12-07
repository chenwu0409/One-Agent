# B03 数据处理闭环：开工记录

2026-12-02，DEV-ROOT1.9/EXEC-ORDER1.0，TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2；已核对源文档。HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，全部既有跟踪/未跟踪修改保留。本轮用户审核通过并要求继续，授权本地实现/隔离测试，不部署/真实模型/生产访问。

选择B03：原DATA-01/02缺受控计算能力，现有注册只有读取、片段与写入；不能由LLM写固定答案代替程序。G03/G05/G06/G08→S04/S05/S07/S08/S10→W04/W05/W07/W09/W13/W14→I03/I04/I00、M1；R01/R02/R03/R05/R06/R09/R10/R11，DEV-03/05/06/07/09/10；AC-A01/A02/F02/V01/V02/D05/R01/E01，O03/O06/O08。未选择知识发布/并行等后续增强。

最小正常链：原请求/明确CNY去重口径→固定源摘要→程序读取去重/排异常/汇总→授权write_file保存结构化报告→独立整数分重算→版本绑定交付。DATA-01应有效2/总30.50/重复1/异常1，DATA-02应10000行/10000.00；反例为篡改总额/来源变化/混币种/同单冲突/越权。假模型/手工契约不证明自动理解质量。

契约先行docs/contracts/sales-csv.md。唯一类型sales_contracts，执行execution/sales_csv；验证verification/sales_summary不调用执行算法，以整数分重新计算。计划用原typed输入输出绑定；源文件证据进入CheckResult.input_artifacts，旧记录缺省空/旧manifest排除空字段以保兼容；新接受与显式核验均校验源版本。schema11不变，旧tool_names不自动增加；新能力需要新工具授权。保持只读计算+独立受控写入，不开Shell、不联网。

验证按1.9仅运行新能力/独立验收/原授权与交付等关联集，不跑全仓。M1未形成已验收业务闭环，真实质量/监督负担/独立复核保持未测。最终结果及下一步写B03-RESULTS，STATUS/HANDOVER同步。
