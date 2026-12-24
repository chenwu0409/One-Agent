# 有界销售CSV汇总与独立核对 v4

**修订说明**：v4 是 **2026-12-24** 的修订。v1、v2、v3 的业务口径与字段一字未改（类型、金额规则、异常规则、输出形状、独立验证、兼容面全部不动）；v4 只改**一句过时的说法**：v3 里写「只读工具本体报错只在官方候选执行器里记成已知失败，默认那条路径仍旧 `unknown`／恢复核对」——**这句现在不成立了**：所有者 2026-12-24 拍板把同样的处置补到默认那条路径（`legacy-v1`／`plan-v1`）上，写类工具、证据对不上的仍旧 `unknown`／恢复核对，业务决定仍旧是「等客户澄清」。

**v3 的修订说明**：v3 是 **E2 包（2026-12-23）**的修订。v1、v2 的业务口径与字段一字未改（类型、金额规则、异常规则、输出形状、独立验证、兼容面全部不动）；v3 只改**失败时的处置**与**失败原因的写法**：只读工具本体报错在官方候选执行器里记成「已知失败」（`failed`，不是 `unknown`），原因回给模型让它改参数重调；默认那条路径仍旧 `unknown`／恢复核对。

G03/G05/G06/G08，W04/W05/W07/W09/W14，M1/B03。纯类型sales_contracts.py；能力summarize_sales_csv@v1为只读，消费SummarizeSalesCsvRequest，输出SalesSummaryOutput，由原能力目录生成schema。独立验证方法CsvSalesSummary通过原Criterion判别联合消费；没有新增HTTP路由/任意代码入口。原请求、Task/Revision/Plan/Action/Delivery所有权沿用原契约。

## 明确业务口径与边界

请求path为项目文件，expected_digest为调用前确认的SHA256，policy明确order_column/amount_column/currency=CNY、可空currency_column、duplicate_rule=same_order_same_amount、invalid_policy=exclude_and_report、allow_negative严格bool。字段必须给定，不默认汇率/去重或异常决定；多币种/同订单不同合法金额拒绝整次计算，需要澄清。缺失/空/未知字段拒绝；路径按原文件保护执行，私有路径在预留前拒绝。列名不同且非空。UTF8含可选BOM，最多8MiB、100000数据记录、100列，格式/行列不齐拒绝；不支持任意表格或汇率换算。

金额为最多12位整数、最多2位小数的普通十进制，支持负数须allow_negative=true，拒NaN/Inf/指数/超过分精度。订单ID去首尾空白，空为异常；非法金额/不允许负数单列异常并排除。有效订单按首次合法记录保留，相同订单同金额后续为重复；合法金额冲突拒绝，避免选取任意口径。行号是CSV解析的数据记录序号+表头（不是含换行字段的物理行号）。

SalesReport含schema_version=1、source_path/digest/size、policy、input_rows/valid_orders/duplicate_rows/invalid_rows、total_cny两位字符串、至多20条异常记录序号/reason及anomalies_truncated。输入行数=有效+重复+异常；无异常样本为空且明确未截断；异常多于20保留数量和源定位，不回传全量业务内容。输出含源摘要/字节数和report_json，report_json由同一SalesReport序列化，不由模型拼数字。只读计算无文件写入/私有归档/子进程/网络，独立write_file产物仍需写授权。

## 动作、错误与恢复

固定源摘要不符拒绝；计算后原文件观察版本须与输出一致，否则Action unknown，不当正常结果。执行经原派发/授权/停止/预算/回执结算路径，权限scope为tool.summarize_sales_csv.<task>.<revision>.<args_digest>；旧read_file批准不覆盖它。只读不授予写权。混币种/同单金额冲突通过[业务决定契约](business-decisions.md)持久为明确等待，来源观察失效和其他工具内失败仍沿原Action unknown/恢复核对，不伪称已知未派发；预检拒绝仍intent。大小/条数上限界定单次工作量，无无限轮询/重试；新旧进程恢复按原原生计划回执复用，源改变不可复用旧动作。

v3细化（2026-12-23）：**工具本体报错分两类处置**。一是**来源观察失效**（计算后原文件观察版本与输出版本对不上）——仍旧Action unknown／恢复核对，这一条不变。二是**工具自己拒绝**（口径不合这份数据：例如点了一个这份CSV里根本没有的列、金额写法不合、行形不齐）——这是只读计算，**确定什么都没发生**，记成Action failed，回执里带着失败种类与原因，原因按产品失败措辞（「工具执行失败：…」）回给执行期模型让它改参数重调，不因此把整次运行判死；改参数重调有上限（3次，入参不合法与本体报错共用），超过就停。失败原因要可操作：表头不合时必须点名**差的是哪一列**与这份数据**实际有哪些列**，否则模型改不回来。混币种／同单金额冲突仍旧是业务决定（等客户澄清），不是失败。

v4补记（2026-12-24）：上面这套处置**不再只限官方候选执行器**——默认那条路径（`legacy-v1`／`plan-v1`）也按同样口径走（只读能力本体报错＝已知失败、原因回给模型改参数重调）；**收紧的一条没放松**：来源观察失效、写类工具、证据对不上的仍旧 `unknown`／恢复核对，业务决定仍旧等客户澄清。默认路径上的落法见[受控工具执行](tool-execution.md) v5 与[规划与串行编排](planning.md) v15。

## 独立验证及兼容

CsvSalesSummary固定source_path/expected_digest/policy，不接受执行者提供预期总额。验证重新读取受保护原数据，以独立整数分聚合实现（不调用工具执行计算）与实际报告逐项比较；正确为passed，报告数字/口径/样本不符failed，源版本改变stale，不可读/格式失效unknown。只对给定材料业务规则核对，不证明币种口径本身由LLM正确理解。

CheckResult新增input_artifacts，缺省空代表未记录额外输入证据，不能推断已核对来源；非空含服务器生成ArtifactSnapshot。Delivery manifest仅在非空时纳入该字段，保留旧manifest字节语义；Acceptance读取报告与所有输入摘要，源改变拒绝沿用旧接受。自动核验basis增加该方法源文件身份，源改变即使报告未动也不能重放旧passed；历史Delivery/检查不改写。字段只由验证器产生，属于原任务/租户，沿原留存策略；原始业务CSV不进入普通日志/模型上下文。schema11/API路径不变，新判别枚举消费者需新版本；旧验证器不能验证新方法，不自动降级为passed。

正常、边界、错误/篡改、源改变/接受、真实SDK与重开存储、两执行器工具回执、旧权限与旧manifest兼容在tests/test_sales_csv.py及原相关测试；真实模型效果/独立审核另列。
