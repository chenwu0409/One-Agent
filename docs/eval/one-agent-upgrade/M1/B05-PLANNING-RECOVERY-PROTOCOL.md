# B05：真实规划有界恢复固定控制协议

2026-12-03。继承本批累计75975/500000（余424025），更早两批25607单列，历史总101582；只使用用户已明确批准的累计额度，不另开新额度、不把上限当作必须花完的目标。BATCH3–12、旧失败、混币种暂缓、M1验收与独立审核均保持不变。

## 测什么

使用B05-LIVE-BATCH12.json中同一真实已采纳草案（draft_id 92a877fec54647c5adf64272152da53f，原话与来源逐字冻结，只读复制）：比较A/B两种方案、优先本地低并发且成本可控、保存为report.txt、把适用性/已知成本条件/未知成本/有依据推荐作为一个综合验收项、只核对给定材料。草案在隔离副本中经产品路径确认成Task（task_id沿用reserved_task_id dbcbbabd4348422fb272ffed7634a31e），随后只评测**规划阶段**的真实行为。

本次只测一件事：真实Planner在**产品自身的有界恢复**下能否为这条真实任务产出被严格接纳的计划，并如实记录最多两次派发。判定=规划Job终态、计划是否被严格接纳、ProposalAttempt序列与诊断、以及HTTP与账本用量的对账。它不是完整Intake→Plan→执行→Review→交付任务，也不是M1验收。

## 严格资源与派发

先--preflight，只用httpx.MockTransport+合成Key/离线域名，不读凭据、不发真实请求；冻结源文件/依赖/配置/协议摘要与冻结输入。--run须已有相同源基线预检且无既有结果文件，目标文件原子独占创建；任何已存在报告必须先核对，不删除、不覆盖、不重跑。BATCH12运行态及其报告只读，运行材料复制到独立Codex本地评测目录，源目录只做摘要前后核对。

固定ModelSpec：model=MiniMax-M2.7-highspeed、provider=minimax、temperature=0、max_output=5000、context_window=53000。context_window按“基础规划载荷实测21253字节+512余量+上一次响应在5000输出上限内的最坏字节余量”固定，两次派发之间不得更改ModelSpec（更改会使提案输入摘要漂移并被产品拒绝）。单次固定预留=53000+5000=58000。

逐次准入：每次真正调用原modelcall前，用原ChatOpenAI序列化+MockTransport实测该次wire字节；wire+512不得超过固定53000，否则记context_exceeded并不派发；本任务已花+已预留+58000不得超过424025，否则记budget_exhausted并不派发；存在在途或未知用量时一律不新增派发。首次合法/needs_decision/lookup即停止；只有“收到完整响应且结构确定非法”才由产品自身进入一次纠正；截断/未知/结算失败/停止/额度不足不重发。禁止第三次派发、禁止重启旧Job、禁止另抽样求通过、禁止为演示纠正破坏合法响应。

真实HTTP只允许已测digest对应的固定https://api.minimax.chat/v1/chat/completions，max_retries0、不跟随重定向；实际请求必须与派发前实测的序列化摘要一致，否则中止。每个阶段记录HTTP派发尝试、实际返回模型名与usage，并与原Task预算ledger核对；模型返回名不符即停止后续。Token Plan不按调用返回金额，cost_cny保持null，不把0当免费。累计实际不得重置、不自行超过500000。

## 证据与判定

报告保留源/输入摘要、冻结Task/Revision标识、规划Job终态与plan_id、ProposalAttempt序列与状态/诊断（私有正文只留摘要）、原账本快照、未知项、耗时。Key只在内存/header，不入代码、命令行、报告或文档。源文件副本只归档明确源集，复制前校验其中不含凭据。

判定口径：计划被严格接纳=产品按唯一PlanProposal与实际能力schema校验通过并原子发布（Job=proposed且plan_id存在）；纠正效果=首次完整且结构非法、同Owner第二次admitted（attempt序列invalid→admitted）；首次即合法只记not_needed，不得称纠正成功；两次非法记proposal_correction_limit。计划语义质量、方案好坏与执行结果仍独立待审，quality_score保持null，草案语义自查不是独立评分或人工接受。M1与独立审核保持未验收。

限制：本次只覆盖规划阶段的一段真实链路，不证明完整闭环、真实理解质量或监督负担；B04受限代码执行与视觉证据缺口不受本次影响；原1186全仓是历史基线，与本次无关。
