# 独立受限代码检查 v6（B04/M1）

G03/G04/G05/G06/G08，S05/S07/S08/S10，W05/W07/W08/W09/W13/W14。当前开工与环境证据见M1/B04-DESIGN。本契约定义待实现增量，索引登记不表示已通过。

唯一检查类型code_check_contracts.IsolatedProjectCheck：id为当前criterion-N、kind=isolated_project_check、profile仅discount-cents-v1/login-brand-v1、support_files为去重相对项目文件及固定SHA256。discount profile不需辅助文件；login profile必须一个JSON规范文件，读取其login_button_color（#RRGGBB）作为实际背景色预期，不由模型猜色。ArtifactRequirement.path指向真实待检Python/HTML。规范变更须新Revision；源码变更保留旧检查但不能继承通过。

首批discount固定入口discounted_total(amount:str,discount_percent:str)->str，金额按Decimal和ROUND_HALF_UP到分；固定5个正常/边界样例（10.05/10%、0.05/10%、100/100%、100/0%、0/10%），独立程序计算预期并实际pytest断言，编译通过不算通过。login固定#login-submit选择器，实际Chromium读取backgroundColor并截取800×600页面；截图/浏览器版本、样式值和品牌来源绑定版本，不能用HTML包含颜色字符串代替渲染。其他项目/测试框架/网络站点不在v1能力范围。

POST /v3/runs/{run_id}/isolated-checks：CreateCodeCheckRequest(client_request_id,expected_revision_id,criterion_id,preauth_id)，权限run；要求当前Revision、Run ended、受控动作回执可对账、真实项目workspace未变、该method有效、源文件可读且规范摘要匹配。创建仅冻结材料/生成queued Job，不执行代码或消耗批准；同键同请求幂等，同键异参409；跨租户不可见404，非法字段422，不适用/过期409。GET /v3/isolated-checks/{job_id}需read，POST .../{job_id}/run需run，POST .../{job_id}/stop需run。HTTP/两SDK/工作台共用领域入口。

run固定读取原preauth，匹配check.isolated.<task>.<revision>.<input_manifest_digest>，预留1次执行；不接受模型/调用方替换profile命令、宿主目录、环境变量、发行版或资源上限。预算不可用/停止/缺权不派发；已领取终态/未知不自动重发。Job与派发标记有持久排他；结果/截图/日志先留证再发布checked，断线未知须对账；不能因lease过期假设未执行。共享Task预算和原批准不重置。

CodeCheckJob公共字段：job/task/revision/run/criterion身份、profile、input_manifest_digest、preauth_id、status queued/running/checked/unknown/canceled、dispatch_claimed、reservation_id可空、result摘要可空、时间/原因。输入源码字节、实际原始输出和截图二进制只保存在运行私有目录，不由公共Job直接返回。持久对象另含FrozenCheckInput和完整实际回执，schema_version=1；旧记录无需SQL迁移，沿records表新增kind。公开result仅包含真实verdict、计数、观测、日志/截图摘要及版本引用；未知成本不补0。

执行适配仅可信配置启用OneAgentM1，默认关闭、无宿主Shell回退。WSL固定root-owned helper先进入专用cgroup，再清空环境/降uid1000后读取冻结JSON材料；bwrap强制user/net/pid命名空间、drop all caps、只读运行库/项目/可信检查文件，只有该次输出/临时目录可写；无Windows挂载/interop/凭据继承。单次1GiB/128进程/1CPU/60秒、文件/日志/截图有界；取消/EOF须杀实际cgroup并确认无子进程，包装器退出不能证明取消。可信profile脚本不得来自待检项目。

Verifier只消费同Run/当前criterion与材料版本的真实私有Job证据，不读执行者自报；匹配到多份矛盾/重复材料证据则unknown，不挑通过。实际失败优先，未运行/异常/零测试/缺截图等unknown。Verification basis必须包含有效Job结果/版本，检查完成后可新建Delivery而不重放先前unknown；品牌输入通过criterion_inputs进入版本/接受检查。人的Acceptance保持独立，不自动接受。

兼容：增加唯一criterion分支及CodeEvidenceRef（缺省省略），旧API/CheckResult/Delivery幂等形状与历史manifest不改；生成schema自动供Intake/SDK使用，UI显示真实method及待检查状态。无新模型循环/任意执行器平台，不替代MAEF（仅release既有公开查询）。

必须验证：坏源码编译成功但边界失败、正确实现5测试通过、颜色字符串存在但被CSS覆盖失败、实际样式/截图通过、源/规范变更失效、无授权/取消/超时/输出上限/真实子进程清理、读取宿主/其他home/网络拒绝、重复与并发零重复派发、跨进程重读、旧Delivery兼容；最后完整Task→实际修改→CheckJob→Delivery纵向证据。未完成项明确列缺口。


实现中的资源持有补充：可信启动层在解析任何材料前建立root持有的每次检查组，锁定目录和memory/pids/cpu控制，只向低权限worker开放进入/停止；强制cgroup命名空间，不能依赖可自行调高的普通账户限额。最小root清理父进程不读取任务输入，降权子进程才解析数据；父进程只等待/定时清理其自己创建的组。实际回执必须确认限额不可写及负载进程已清理。创建/降权/清理失败仍unknown，不回退放宽限制。

固定执行器按SHA256落位/opt/oneagent-checks/<sha256>/worker.py，已安装版本只读且不覆写；避免升级时改变在途检查读取的程序身份。服务需可信环境变量AP_ISOLATED_CHECKS_DISTRO及AP_ISOLATED_CHECKS_RUNNER_SHA256，两者缺失或摘要与当前代码不同即不执行；API/LLM不得选择这些值。scripts/setup_isolated_check_runner.py --install只安装此固定版本到已准备的独立WSL，不创建/启动One Agent服务、不写全局配置。原始回执记录实际distribution及摘要，零模型调用不计入MiniMax额度。

### v2：实际交付的登录页回归测试

新增profile=login-brand-regression-v1，仅此profile必须提供regression_test_path（规范化相对路径，与target/brand不同），support_files仍恰好一个固定SHA的品牌JSON。新字段旧profile不得提供，缺省省略以保留历史身份。回归JSON是交付物，不预先猜测其SHA；冻结时读取实际文件，加入FrozenCheckInput.support_files及manifest、criterion_inputs动态版本依赖，旧Delivery接受仍校验该实际版本。worker按顺序接收品牌、回归JSON。
回归文件唯一格式为 {"cases":[{"selector":"#login-submit","property":"backgroundColor","equals":"rgb(0, 102, 204)"}]}，equals须与实际品牌规范计算值一致；恰好一条固定选择器/属性断言，不接受JS或任意选择器。测试在真实Chromium中读取实际样式，新增authored-login-regression观测；可信rendered-login-brand独立观测仍保留。新profile checked须两个观测与实际截图/浏览器，任一业务断言失败则failed，格式/来源/零测试缺陷为unknown，不能由执行者改预期绕过独立oracle。此v2只扩展明确的有界声明式回归文件，不声称任意项目测试框架支持。

### v3：受保护文件范围是验证事实

独立审核复现：v2样式/测试通过不能证明综合criterion所承诺的无关页面未改；评测驱动外层断言不能代替产品检查。本版新增唯一字段preserved_files:tuple[BoundCheckFile]，最多32个去重规范化路径/固定SHA，缺省空省略兼容旧Job/manifest；与target/support/regression路径不能重合。此字段只声明原任务明确不得变的文件，不授权读取/写入，不根据文件名或自由文本猜规则。
冻结输入新增preserved_files实际快照，必须匹配固定SHA；作为criterion_inputs和manifest的一部分，但不发送给WSL候选执行环境。派发前/派发后核对同一任务材料时包含受保护文件；变更则原检查不能证明当前材料。Verifier先读取实际protected文件，已知摘要不符直接failed（checker_version=protected-files-v1），不能被样式passed覆盖；不可读仍unknown。Job有效通过的CheckResult.input_artifacts同时包含真实品牌/回归/保护文件。接受前按固定SHA及原检查版本再次核对。
Intake/Planner schema消费同一类型；原话声明不改无关页时必须在可验证任务契约中绑定明确文件版本，不能用模糊综合文字替代。旧未声明preserved_files的历史结果不追认具备范围检查，旧通过保留其历史限制。原真实CODE01颜色/回归样本保留，完整范围效果需新冻结有保护文件的原任务协议实际验证。

v3同批补充allowed_write_paths:tuple[str]（最多32个唯一规范化相对路径，空缺省省略），用于原任务明确的允许写对象；Verifier核对该Run真实write_file回执中的文件路径，越出声明集合直接failed（write-scope-v1），不能用只列既有preserved文件冒充禁止新增其他文件。实际回执先过原动作/授权/摘要核对；缺证据保持unknown。此检查衡量已记录任务动作，不宣称自动监控用户/外部程序对任意未登记文件的变动；受保护固定版本仍单独核对。allowed_write_paths包含目标及声明式测试（如有），ArtifactRequirement拒绝遗漏target的矛盾定义。本字段是验收范围承诺，不新增执行授权。

v3派发入口补充：原受控原生write_file网关在额度预留/实际派发前，按当前Revision全部已声明allowed_write_paths核对规范化真实相对路径；任一有效范围不允许则FileAccessBlocked，目标不写、该动作不占用批准。scope不只交给Prompt或最终Verifier；动态路径解析后同样执行。Verifier的回执范围检查保留，用于旧/外来已发生动作不能误报passed。


## v4：父决定补权与迟到capture

CodeCheckJob.authorization_decision_ids为默认空省略的服务器父决定引用，仅未派发排队原Job可追加并更换明确grant；原创建请求与父policy保留旧引用。已有claimed/预留/响应/unknown不能靠改字段回到queued，需原capture对账。

run_code_job对已claimed始终只读取原capture。父needs_decision允许确定原事实接纳，但不启动进程、不继续父、不代用户接受；完整材料/runner/原授权结算/清理仍原验证。父stopped/closed、cancel、改口/材料变化继续unknown，保存原响应事实。真实进程结果缺失仍unknown且绝不重发。

## 已证明未启动代码进程的显式接续（2026-12-05）

CodeNonDispatchEvent为服务器证据：记录原Job version、preauth_id、dispatch_claimed、reservation_id、固定动作scope、input_manifest_digest、未派发原因及UTC，resumed_decision_id初null；CodeCheckJob.non_dispatch_events默认空省略，最多2条。只有原固定transport的RunnerUnavailable（定义保证未启动项目进程）或实际派发前授权/父控制拒绝分支能生成；未知Exception/无capture不能推断为未派发。已有原回执/结果/取消、输入或runner变化、原预留未被证明释放均不允许恢复。

父resume必须明确提供对应criterion的code_grants（可同原grant，但必须显式），并保持原项目/版本/方法/输入/Job ID；父决定和原子Job变更同事务。每Job仅允许一次此类接续；原未派发事件追加父决定引用保留，不覆盖原claim/预留/原因证据，新当前派发字段才回到queued。累计检查资格用当前claim或任一历史claim，避免回queued后清零；本次原资格继续使用，不新建Job。原释放预留保留在旧grant账本，后续实际执行经原网关重新预留/留capture/结算。没有明确决定、旧public run、worker轮询、换grant/请求键都不得自动重派；第二次未启动保留新事件但不能再恢复。真实启动过但结果未知保持unknown。

### v6：M2冻结材料适用的固定检查方法

新增discount-fixed85-v1：候选固定discount(amount)单一无默认amount位置/关键字参数，返回Decimal或十进制字符串并精确两位；正常100.00→85.00、0.10→0.09、0→0.00，-1及-0.01均明确ValueError拒绝，签名单独核对，共5项pytest观测。独立controller按Decimal*0.85及ROUND_HALF_UP计算预期，不从候选返回推断答案；实际候选只在原隔离子进程中执行，错误业务断言failed，导入/输出/零测试/执行异常unknown。不得用discounted_total双参数旧profile代验。固定85业务范围在能力名中明确；不支持任意折扣与签名。

新增login-brand-primary-regression-v1：support_files恰好1个带固定SHA的JSON品牌规范，字段primary=#RRGGBB；目标固定#login-button，regression_test_path必填，唯一声明式cases选择器同为#login-button、属性backgroundColor、equals必须对应真实品牌色。与旧login-brand-regression-v1相同2项独立/作者回归观察、Chromium版本/实际800x600 PNG和保护文件检查，旧login_button_color/#login-submit不改变。任意自定义selector/JS/命令仍拒绝。

唯一CheckProfile/Pydantic schema新增枚举，CodeExecutionResult完整计数同步：discount-fixed85=5、primary-regression=2；旧版本数目/语义保持，未知profile拒绝。standalone trusted worker允许集与主机唯一类型通过测试核对，执行器identity必须精确当前SHA/全部profile/resource/uid；旧已安装版本留存，不覆盖其历史证据。worker/support/结果/创建授权manifest均随profile及新runner字节固定，不把旧grant用于新runner。两SDK按唯一类型消费；客户端工作台继续延期。

这两个方法是冻结M2-CODE-01/02映射所需能力，不改变原fixture/要求/预期/评分。新profile实现/离线验证/WSL实际运行/真实LLM质量分别记录；未跑WSL或真实任务仍unknown，不能由代码存在宣布可验收。
