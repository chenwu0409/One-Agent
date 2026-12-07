# 任务预定检查 v4

v4新增IsolatedProjectCheck；唯一字段、profile/support_files/regression_test_path与授权、实际证据约束见[独立受限代码检查v3](isolated-code-checks.md)。定义不授予执行权限，Intake/Planner消费同一schema；动态测试文件列入当前材料basis，旧结果不能验证新文件。

G01/G06/G08、S01/S02/S08/S10、W01/W02/W09/W13。唯一类型apcore.criteria，Record共同基类来自apcore.records；tasks.models与verification.artifacts保留旧导出名，原API请求/响应基本字段不重命名。

v2仅新增明确semantic_review方法，不将旧IndependentReview自动替换成模型检查。SemanticReview.source_ids须为本Revision已保留的SourceRef；rubric与scope随版本冻结。其字段、实际输入及证据约束见semantic-review.md；当前无Job结果仍unknown，作业/证据/交付/API/SDK/工作台已接通并离线自测，真实质量与自动配置仍未完成。

## 定义与不变量

ArtifactRequirement(path,criterion)：path为非空项目内相对文件路径，反斜杠转斜杠并按纯路径规范化，拒绝绝对路径、drive/备用流、..或空目标；只定位、不读文件、不授权。criterion复用唯一Criterion判别联合，id沿用criterion-1..N；原text_contains/csv_rows/csv_sum字段及语义不变。新增IndependentReview(id,kind=independent_review,reason非空白)，表示此项需要尚未提供的独立评审；读取产物实际版本后返回unknown，不因文件存在/模型自报成功而passed。

RevisionSpec.required_checks:tuple[ArtifactRequirement,...]=()；空/旧缺省表示没有记录预定检查，不推断不存在业务要求或已经验证。非空时id必须唯一并恰好覆盖Revision.criteria的全部criterion-N。原话/文字判据仍保留，方法与路径随Revision不可变；客户改变定义需要新Revision。字段是任务输入中的方法承诺，不等于方法已获执行权限或真实语义已被证实。来源/判据引用仍由现行事实/版本规则约束。

IntakeProposal增加同一可选字段；未知方法可留空并保留缺口，不能为凑方法捏造正确性。proposal_spec/confirm_draft显式复制并用RevisionSpec验证；草案确认界面展示方法供审阅。Planner/两执行器读取完整Revision，不另外维护schema副本。

## 交付与接受

有required_checks的版本，create_delivery先按criterion_id对照每项(path,criterion完整规范化字段值)，必须全部一致；顺序可不同，同一路径多项可分组，Decimal数值相同但尾零格式不同视为同一预期值。改预期、列、路径、kind或漏项均拒绝（422或既有状态冲突409），在读取文件前完成定义检查。实际IO仍需当前任务版本、ended Run、可信项目工作根、文件边界、真实digest和独立检查。不因为定义合法就自动passed。

Delivery.check_basis为服务生成Literal[revision_bound,caller_configured]，旧记录缺省caller_configured；绑定方法的交付为revision_bound，并在新清单摘要中覆盖basis。旧请求/交付摘要不因增加缺省字段重算，旧idempotent响应可读。新版SDK需随新增字段同步升级，不承诺旧extra-forbid客户端自动忽略所有新增字段。

revision_bound只证明执行了该版本预定方法，不证明人/模型选的方法语义充分。未绑定的旧任务仍支持显式配置基础检查，UI清楚说明指定检查与目标对应关系尚未独立确认；保留旧验证/接受事实，不回填虚假预定检查。IndependentReview返回unknown会阻止普通接受；显式accepted_with_limits必须备注并保留未知，不能改为passed。

UI有预定检查时只读展示并按定义生成请求，不能通过换表单弱化；所有客户端仍被服务器约束。工作台/两SDK/API从唯一模型读写。无数据库表迁移；create/revise幂等payload省略新增空required_checks，保持旧请求形状；非空变化同键409。未知额外字段、非法数值与引用沿用严格校验。check_basis与新kind的消费者需同步覆盖。

异步显示约束：切换Task时立即移除旧任务操作，待新任务事实加载后再启用；交付区域在列表/检查/详情/步骤/监督间切换具有独立显示代次。较早的读取、检查或接受响应可保留服务端真实结果，但不得覆盖用户后来选择的区域，也不得把旧Task交付显示在新Task中。此显示代次不是业务状态或新的审批机制。

范围：此接口不执行任意测试命令、不调用模型评审、不访问网络。业务代码执行与独立语义核查另以受限能力和证据接入，不能由independent_review默认兜底为通过。

## v3：方法能力语义由唯一类型供给

Criterion各变体类型描述说明实际检查范围和执行前提，并自动进入模型schema：semantic_review为系统支持的给定材料独立职责模型评审Job，执行仍需授权、预算和真实证据；independent_review表示尚无可用独立评审证据的占位，不是同义词。程序规则检查不承担超出规则的语义判断。仅描述补齐，不改变字段/校验/API/持久化，不自动选择方法或把unknown变passed；实际可调用性仍由原控制判断。
