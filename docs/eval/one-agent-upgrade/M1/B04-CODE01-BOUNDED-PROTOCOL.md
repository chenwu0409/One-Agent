# CODE01 同任务：修正生成契约与诊断落盘后的有限验证

2026-12-04，原M1目标/EXEC-ORDER1.1不变。前一输出资源协议已结束：原单次none Job invalid_planning_input_binding、未执行，用量10883已知，累计218609/500000（余281391）。原原始响应旧路径未留存，因此不能声称知道具体哪个混用字段；不补造、不重开、不继续原单次协议。

本次代码基线有实质修复：普通none也先持久响应再严格接纳，复用原单次驱动；模型私有schema移除无引用的canonical LiteralInput定义并给literal_inputs/output_inputs直接值与互斥示例，公共类型/接纳不放宽。先4失败复现，规划/原子发布/崩溃/旧窗口关联稳定后才派发。原同Task/Revision/灰色fixture、原v3检查与允许写/保护文件契约均不改。

新PlanningJob明确proposal_recovery=one_correction，最多2次请求：第一份确定非法且有真实响应/诊断，才反馈该份内容与有限字段位置进行第二次；未知/截断/未知用量不发第二次。不是另建Job反复抽样；本protocol无第三次、不重置旧Job/次数。不再增加输出cap，仍10000/context输入上界53000，wire+512上界核对/逐次预留63000，累计沿218609/500000。记录2份响应/诊断/接纳事实，首次合法记录not_needed，不宣称发生纠正。

同MiniMax-M2.7-highspeed/官方https://api.minimax.chat/v1，披露原合成HTML/品牌/无关文件SHA、原委托/版本/方法、能力/生成schema，第二次仅加原响应及结构化诊断；无项目生产数据/用户源码/凭据。HTTP无重试/跳转、旧真实失败/Job和账本保留；未知或源变化停止该protocol。

合法Plan原样执行（最多8步，已有read_file/read_file_chunk/write_file，写仅login.html/tests/login.json，v3网关强制范围）；真实独立Chromium代码检查仅1次，材料与结果/品牌/回归/保护文件绑定同Run，实际变化核对，人的接受仍null。源码/测试相关驱动/协议/契约/依赖配置冻结实际字节且运行后核对；结果不等于统计稳定性或O01–O08全面达成。失败不隐去，不为赶M1降低验收。
