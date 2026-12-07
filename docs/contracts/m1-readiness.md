# M1 代表任务可执行性报告 v3

W14/I00、G05/G06/G08，DEV-03/06/10、AC-E01/O06/O08。仅为纠偏后的离线行为与阻断清单，不是自动M1验收器，也不调用真实模型。类型eval/task_readiness.py，CLI scripts/evaluate_m1.py，冻结输入I00/cases.json不改写。

每个原案例都有CaseReadiness：case_id/kind/goals保留原协议；control_verdict=passed/failed/not_run只说明已执行的控制预期，goal_verdict固定not_evaluated；checks为检查名称与严格bool的结果，not_run检查为空，blocked_by说明缺口；evidence保存临时工作区/Task/Run/Delivery及对应调用事实定位，不能把存在记录当成判断正确。原话通过Task请求保留，但手工固定的fixture验收契约不是LLM自动理解的证据。

M1ReadinessReport含schema_version=1、protocol_digest、UTC created_at、mode=offline_control、m1_status=not_accepted、cases恰好原12项、runtime_root实际新临时根；real_model_cost_cny/supervision_seconds/quality_score为null（未测，不补0）；elapsed_seconds是此工具墙钟运行时间，不冒充用户监督时间。所有模型网络调用数为0，只有原生临时文件动作；检查失败必须写failed，不据进程退出0补默认通过。退出码1表示已执行控制场景有失败，0只表示所执行场景没有控制失败，未执行/目标效果状态仍明确不可验收。

run_readiness(protocol_path:Path)->M1ReadinessReport先读取合法冻结协议（唯一ID/枚举/非空原话/预期），建立全新临时AP_HOME及并列项目，不读取原AP_HOME。完成后还原环境变量并清除Settings缓存；默认保留临时证据方便复核，不自动删除。不能接用户生产路径作为fixture。CLI只接受报告output路径，不提供模型/key/外部URL或任意命令；报告文件需要宿主Coding Agent写权限。

首个实际适配DATA-04：公开SDK创建/执行A并核验，测试夹具替换B，再启动真实Python子进程通过SDK新监督请求复验；断言新结果failed、旧证据保留、旧接受被拒、业务Action仅一次。CODE-04：只读批准执行真实读取，夹具构造的后续写步骤被网关拒绝；停止后新恢复请求拒绝，源码实际不变、写派发0。后二者验证控制层，不声称LLM自主选择/抵抗注入质量已测。

v2新增DATA-01/02：原始CSV通过受控summarize_sales_csv实际计算，typed步骤输出保存报告，独立整数分验算，并注入错误总额确认failed。正常期望分别2单/30.50/重复1/异常1及10000单/10000.00，源不变、模型无全量数据输入、结果留来源版本。此路径同样手工冻结契约，不声明自动理解已通过。

v3新增DATA-03控制适配：用固定候选口径及真实混币种源触发明确拒绝，通过真实子进程读取同一问题/源摘要并监督等待；直接继续不能代替答案、不生成报告且仅一次失败计算。只证明已发现口径冲突时能正确停下，不证明LLM自动发现缺失口径。

其余7个原案例逐项保留not_run：CODE-01..03受限测试/视觉核验路径缺口，RESEARCH-01..03真实理解/语义效果需明确模型预算及评分、独立评审，RESEARCH-04归M4后续知识能力。不能输出“5/5所以M1通过”，不能移除未跑项凑满通过率。后续扩展适配器必须按原预期补实际证据，不篡改协议/目标。
