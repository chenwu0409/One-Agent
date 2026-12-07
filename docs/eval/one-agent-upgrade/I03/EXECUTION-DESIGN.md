# 受控执行增量定义

G04/G05/G06→S05/S07→W05/W07/W08→I03。用户持续执行授权有效；无新增重大选择，全部差异保留，HEAD18d0233。源规范沿用DEV-ROOT1.2清单。契约见docs/contracts/tool-execution.md。

执行网关复用sandbox与preauth、budget及cancel，不另建允许所有动作的默认策略。精确scope含工具与参数摘要；宿主run_shell暂不开放。跨库不确定窗口保留unknown或额度，不自动重派。回执真实输出存租户私有文件，普通日志不泄露异常原文。

tasks.worker.run_single_action是内部单步骤适配：claim→gateway→ended或recovering；需决定时waiting_decision。不启动后台常驻服务，无默认工具或授权，不自动消费公开queued Run。后续LegacyExecutor已通过可选图接缝和显式execute API接入read_file/write_file、模型预授权、任务预算与租约，运行凭据不可变，托管检查点不允许走旧入口。多步骤计划、常驻租约心跳服务及外部对账仍待实现，不能在没有授权上下文时让API入队即执行任意工具。

正例：确切批准一次临时CSV写入，invoke一次、持久回执、实际金额校验并形成交付接受。反例：参数摘要不同零调用、策略deny不能覆盖、工具抛异常按未知、重试已派发动作不能二次invoke。控制存储错误失败停止，需后续故障注入补齐全部窗口。
