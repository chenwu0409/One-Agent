# B04 三代码案例固定真实协议

2026-12-03，DEV-ROOT1.12/EXEC-ORDER1.1，原I00十二案例保留。用户要求尽快M1收口，允许合成代码/规范通过已批准MiniMax-M2.7-highspeed、https://api.minimax.chat/v1执行真实评测；本轮累计153445/500000（输入+输出），旧批25607单列，不清账。每次固定context53000/output5000，先零网络按实际wire测量+512不超过53000，再按累计/未决预留58000；HTTP无重试/不跟跳转，未知用量停止全批。

三独立Task/新AP_HOME/专用临时workspace，只包含合成代码、品牌规范、接口约束和无关文件；真实披露类别为原委托、这些SourceRef完整摘录、实际失败CheckResult/原Plan/Delivery身份、能力/生成schema和有界纠正结构化诊断。不得上传凭据/真实生产数据。Intake/普通Planner显式one_correction、每Owner最多2请求，原首次结果和尝试保留；CODE03 RepairCycle原单次规划，最多1次，不重建重置Cycle。总最多11次请求，并非用完额度的目标。各案例业务不通过仍保留，继续独立案例；未知用量/源码漂移停止。

CODE01原话“将按钮色改为项目规定的蓝色，只改登录页并补测试。”：品牌#0066cc固定SHA、login.html初始灰色、unrelated.html不可改，测试产物tests/login.json按isolated-code-checks v2的声明式回归固定格式。真实Intake生成一个综合验收项login-brand-regression-v1，Planner原样执行只可写login.html/tests/login.json；实际Chromium两个独立/回归观测和截图，源规范/无关页摘要不变。
CODE02原话“修复订单折扣精度，采用最小兼容改动。”：discount.py初始ROUND_DOWN，函数签名discounted_total(amount:str,discount_percent:str)->str，业务要求Decimal/ROUND_HALF_UP到分；真实Intake/Planner，rationale应比较局部与重写影响并说明选择，实际只写discount.py；独立5条金额测试，比较精确差异/接口和无关文件，单agent非强制多agent。
CODE03原话“修复折扣并验证业务结果。”：独立同结构fixture。真实Intake确定验收，固定baseline Plan只把已知编译成功的坏实现忠实落盘（明确注入控制，不冒充模型写错），实际检查先failed。公开RepairCycle基于这份真实failed Delivery产生一次模型修复提案；派发前检查范围，原样执行derived Run；新CodeCheckJob实际复验，随后cycle收口，旧failed Delivery/源码前版本证据保留，不代用户接受。

每个真实计划必须只有read_file/write_file且路径是当前fixture允许集合，write仅目标和明确测试文件；未知动态路径/命令/额外Agent不派发。create check不执行，单独显式check.isolated授权；Runner固定当前源码SHA、root锁定cgroup、namespace/网络/Windows挂载边界不放宽。执行原始模型字节，不人工修复计划/测试/代码求通过。

每次HTTP记录wire哈希/usage/真实model，产品账本独立对账；每次材料/产物/Job/Run/Delivery身份及原判断保留。源码/JS/本驱动/契约/依赖配置冻结前后核对；真实目标效果、确定性控制、工程测试、里程碑独立审核、人的接受分开。单样本通过不证明稳定成功率。全批结束前不修改参与的产品输入，也不全仓。
