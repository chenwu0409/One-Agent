# 普通文件能力与运行控制数据的边界

开工接续：DEV-ROOT1.4及现行源修订未变，HEAD18d0233，全部既有差异保留。按连续实施授权修复，不做部署/真实外部写入。已先定义file-access.md：共享不可变控制路径政策；实际工具、派发前与独立产物读取一致保护；反例检查真实文件/调用数/额度，不只匹配提示文字。正常业务项目在私有目录之外继续可用；原始发现与待实施说明保留为基线，完成状态以本文件后续证据及STATUS为准。

2026-12-01，I06收尾核对发现。当前状态为**本节所列文件能力边界已实现并通过离线回归，未独立审核**。下文“下一步”保留发现时的问题与设计基线，不能据此误判仍未编码。G05/G08→S07/S04/S05→W07，R03/R04、DEV-07、AC-A01/A02/C01。连续实施授权范围内优先处理，不属于扩大用户授权或部署。

实际证据：src/apcore/tools.py的_safe_path只检查目标resolve后仍在当前工作根中；read_file/write_file直接使用该路径。src/apcore/sandbox.py的classify按工具规则/人工grant判定，config/sandbox.yaml对文件读写未列控制目录边界。execution/tools.py的受控网关虽复核批准、预算和租约，但没有单独排除控制数据路径。settings.Settings.agent_home缺省位于安装项目下.agent；当注册工作根覆盖该位置时，普通文件授权可能到达任务库、授权账本或其他运行数据。

这是实际路径权限缺口，不表示已观察到用户数据被篡改，也不把现有901项测试当作已覆盖这一边界。当前新增运行只在隔离临时目录测试，未部署。

下一步在扩展Agent/外部能力前，先定义并落实独立控制路径保护：普通项目文件能力不能读取运行私有数据或有效凭证，不能修改正在使用的运行控制/安装文件；即使工具范围为通配授权也不能借此自授权限。原生文件工具实际调用点和受控派发前检查共享同一规则，路径需按真实resolve结果判断。合法业务文件仍可在明确注册的工作根执行；Agent自身代码优化应在隔离副本/工作区形成候选，由受信任开发/发布路径接管，不能通过普通文件工具改活控制层。

编码前核对所有实际控制数据根、租户目录、配置/凭证路径及现有测试夹具，补齐实体/错误语义契约和反例。部分旧测试把业务项目嵌套在AP_HOME内，应按运行私有目录与业务工作区分开的真实边界调整，不通过放宽保护来维持测试。是否支持特权管理能力另行定义，不把用户批准普通项目写入解释成批准修改授权账本。

保护程序路径不等于OS隔离；外部MCP、任意Shell/代码执行仍要各自受限执行环境和能力契约。大文件归档/证据读取需后续通过任务归属接口提供，不能为了可回取而开放整个运行数据目录。修复证据另行登记，本文件不冒充已完成安全报告。

## 实施与证据（2026-12-01）

契约：docs/contracts/file-access.md v1，FileAccessPolicy只由受信任配置和已登记租户构造，无HTTP/模型放宽开关，不改数据库版本。execution/file_access.py拥有路径规则；tools._safe_path及read_file/write_file实际IO点、execution/tools.py派发前、verification/artifacts.py产物读取共享规则。tasks/service.py把产物路径拒绝映射forbidden，orchestrator及supervision将file_path_denied作为需重新规划的边界问题，避免无意义重试扩大权限。公开源代码可读，活安装目录不可写；隔离副本中的普通业务文件可写。

tests/test_file_access.py新增20个真实边界用例：父级工作根覆盖私有home，绝对/相对/..路径，真实硬链接与Windows目录junction，外置租户home及checkpoint/侧车，凭证名及模板例外，安装只读/隔离副本写入，Windows备用数据流，登记故障关闭，产物检查无法作为私有内容oracle。派发反例明确断言reserve和dispatch调用为零、Action仍intent且无reservation、原始哨兵内容未变。所有敏感内容均为测试临时文件。tests/test_task_api.py将AP_HOME改为tmp/home，保留项目与home并列和全部旧断言。

初次受限环境运行：18 passed、2 failed（系统拒绝创建测试硬链接/junction，尚未执行到路径断言）。经自动授权审查的同组关联回归实际创建两类链接：test_file_access、tool_execution、artifact_checks、delivery、legacy_executor、worker_delivery_path、orchestrator、recovery、supervision、task_api，**86 passed in 21.74s**。不跳过链接案例，不用mock替代真实链接证据。

全仓命令：独立临时AP_HOME、AP_MAEF_OFFLINE=1，`.venv/Scripts/python.exe -m pytest -q`，**922 passed in 110.12s，exit 0**。离线替身不调用付费模型；无真实外部写入、提交或部署。该结果验证当前文件能力及兼容行为，不证明操作系统隔离、恶意宿主竞态防护、任意外部工具安全或目标级质量。后续任务归属证据回取接口、外部执行隔离、并发费用预留仍保留缺口。
