# I00 架构基线

HEAD：cd79955e1bf88e061e1ee6cf428a6cc8d537a487146a5a68c1d70f6a461a971c。已有未提交修改：HANDOFF、README、graph/runstate/service/webui、test_run_status/test_sdk；新增规约与历史证据目录。本包保留全部，未提交或部署。解释器为仓库 .venv。

以下是静态入口核对，不表示所有路径已运行。现状与目标分开记录。

| 职责 | 当前证据入口 | 当前状态与缺口 | 保留／改造 |
|---|---|---|---|
| S01 需求 | service._task_text/_check_gaps；contract.RunRequest | 已有原话与带依据补齐；通用委托及验收草案部分设计 | 保留原话，新增 intake |
| S02 生命周期 | service.submit_run/_invoke/_get_run；checkpoint.store | 内存记录加检查点，run_id 仍为 thread_id；独立业务实体未建 | 新增事务领域层 |
| S03 规划 | graph 的继续／自检路由 | 有运行循环，不等于可版本化方案比较与依赖计划 | I05 新增 Planner |
| S04 能力 | scenario、tools.all_tools、mcp、subagents.roles | 已有可用能力和场景，统一能力描述与选择契约待建 | 保留适配，新建目录 |
| S05 编排 | graph.build_graph；subagents.delegate/graph | 自定义主子图；依赖条件与资源调度缺统一模型 | 适配 legacy 再渐进替换 |
| S06 监督 | graph.after_verify/after_continue；resume_task | 有自检续跑及局部恢复，任务领取与故障窗口未验证 | I06 深化，不冒称已有完整恢复 |
| S07 控制 | modelcall.call_model、tool_gate、sandbox、preauth、budget | 主路径有控制；子图直接调用和宿主 Shell 隔离风险仍需专项测试 | 保留领域账本，统一实际入口 |
| S08 验证 | graph.verify_node；service.accept_run；MAEF taskcard | 普通自检基于文字，MAEF 有专业证据；防误报补丁仅局部 | 新增实际产物检查及交付版本 |
| S09 知识 | memory/assemble/quality/promote/layers | 上下文与约束能力存在；验证后能力发布撤回未形成通用闭环 | 保留保真，增任务事实与候选治理 |
| S10 接入 | api、sdk/client、static/console、webui | 多入口已存在；状态依赖旧 run/thread 关系 | 保留旧接口，v3 共用领域入口 |

G01–G08 基线结论均为“尚无完整 O 目标效果证据”。cases.json 固定三类12项场景及预期，不把结构检查通过当任务通过。真实任务结果、费用、人工纠正与监督时间均未测，不填零。当前包没有真实模型或外部 MAEF 调用。

历史 B1a-01 的108项结果不重标为本次全量基线。全仓测试及所有运行路径未完整执行，后续各包先记录关联已有失败。I00 的静态基线足以定位下一包 I01，但不能用来证明现有平台全功能正常。
