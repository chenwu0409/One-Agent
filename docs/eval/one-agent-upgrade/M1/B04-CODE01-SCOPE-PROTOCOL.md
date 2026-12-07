# CODE01 原要求 v3 范围证据复验

2026-12-04；DEV-ROOT1.12/EXEC-ORDER1.1/B04，G01/G03/G05/G06/G08及原CODE01不变。独立审核发现v2只查颜色/回归，未把原综合criterion的只改两文件约束交给产品验证器；旧真实颜色样本和白名单拦截均保留，不能追认范围检查通过。v3新增preserved_files固定SHA和allowed_write_paths，实际网关派发前/Verifier回执/材料/接受均核对。此为已证实目标阻断修复，不新增任意平台。

仍同原话“将按钮色改为项目规定的蓝色，只改登录页并补测试。”，新独立AP_HOME/灰色login.html、同#0066cc品牌JSON及同unrelated.html、同tests/login.json格式；完整原合成摘录/SHA提供给真实Intake。由Intake真实生成一个综合criterion，包括allowed_write_paths精确两个路径、preserved_files精确无关页当前SHA、品牌固定SHA与回归路径；缺失不由脚本补成通过。Planner真实生成计划，允许已有受控read_file/read_file_chunk/write_file，写只两路径；模型内容原样落盘。

MiniMax-M2.7-highspeed与官方https://api.minimax.chat/v1不变；累计192047/500000，不清账。最多两个Owner各一次有限纠正（每Owner最多2请求，全批最多4）；不是重开旧Job/随机重试。每次先零网络精确序列化/wire哈希、+512<=53000，输入53000/输出5000预留58000，真实HTTP不重试不跳转，未知/用量未决/源变化停止。披露类别仍仅合成源码/品牌/文件SHA、原要求/生成schema/必要结构化诊断，无用户项目源码/凭据/生产数据。

check.isolated单独批准最多1真实WSL检查，环境/runner不放宽；检查真实Chromium样式与模型交付声明式测试，原品牌/无关页同时入CheckResult.input_artifacts和固定版本规则。实际写入路径只由用户约束列表允许，越界在网关前拒绝；保留父级/当前Revision及动作回执。结果/任务/计划/Run/Job/Delivery/PNG/原始模型Attempt持久保留；不代人接受。

驱动--scope-only使用新报告B04-LIVE-CODE01-SCOPE.json；脚本已有旧默认入口仍因旧报告存在拒绝重跑。源码/JS/当前驱动/本协议/契约/依赖配置全部冻结并把实际字节另存新runtime/frozen，结束核对。单例通过只证明有界范围，不构造稳定成功率、人工监督时长或事后阈值；真实效果/控制/独立审核/人的接受分开。闭环稳定并满足DEV5.1再全仓。
