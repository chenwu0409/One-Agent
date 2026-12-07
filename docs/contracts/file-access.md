# 普通文件能力与控制路径契约 v1（I03）

G05/G08→S07/S04/S05→W07；DEV-07、R03/R04、AC-A01/A02/C01。普通read_file/write_file是业务文件能力，不是运行管理能力；通配或精确文件批准都不能修改控制层来扩大自身权限。

## 唯一内部定义

execution/file_access.py拥有不可变FileAccessPolicy：private_roots（所有已登记租户home与全局agent_home）、installation_root（当前Settings.project_root）、checkpoint_files（当前及显式AP_STATE_DB原文件与SQLite侧车文件）、active_env_file（当前工作目录.env）。字段只由受信任Settings/租户登记构造，不接HTTP或模型输入，不缓存跨租户结果。配置/目录元数据不可读时拒绝，不静默使用空保护集。

check_project_path(path,write=False)输入已定位的Path，返回resolve后的允许Path，拒绝抛FileAccessDenied(reason_code)，不读取文件内容、不写状态、不泄露被保护内容。规则：运行私有根及后代读写均拒；活安装根写入拒，读取公开源代码仍允许；已知.env及.env.*凭证名读写拒（.env.example/.env.sample/.env.template为模板例外，活安装写禁仍适用）；有效.env与checkpoint文件/侧车读写拒；普通文件硬链接（nlink>1）与Windows备用数据流不支持并拒绝，防止别名绕过。保护无法穷举任意业务秘密文件，不能替代数据分级或OS隔离。

private_roots保护整个运行私有目录，不因其被登记为工作根而放行。业务工作区应位于私有数据目录之外；错误嵌套不通过扩大权限兼容。自身代码优化在另一个隔离副本/工作区修改，由受信任发布/管理员路径应用；本接口没有模型可切换的“忽略保护”开关。此限制针对运行中的One Agent文件工具，不限制已获授权的宿主Coding Agent编辑仓库。

## 生产者与消费者

tools._safe_path先固定当前工作根并resolve，检查工作根包含关系，再调用同一控制路径规则；read_file和write_file实际IO前均经过该函数，直接调用/旧图/子Agent也受规则约束。写工具传write=True，读取不能被误判为安装目录写操作。工具schema与说明明确限制，Planner消费真实能力描述。

execution/tools.py对实际内置文件工具在授权预留/dispatch前调用同一路径检查；拒绝保存了Action intent但不预留、不派发、不访问受保护内容，抛FileAccessBlocked（code=file_path_denied）。可信注入的其他工具对象不能据内置文件名被视为已受隔离保证；原生工具自身仍在实际IO点检查，其他能力必须有各自适配。租约、批准、停止和预算原规则仍要同时满足。

计划执行将file_path_denied归为需重新规划的边界问题，不以重试扩大权限；独立Verifier对产物文件读取也使用同一只读规则，防止通过交付检查泄露私有文件内容。内部控制层持久化/备份/记忆装配不是模型普通文件调用，不用此规则把自身运行写入禁止掉。

## 兼容与验证

不改数据库schema或HTTP请求字段。产物登记遇FileAccessDenied由公共服务映射既有forbidden/403，区别于存储故障503；已登记快照的独立检查无法读取时保持unknown，不返回私有内容或猜测结果。执行网关拒绝抛FileAccessBlocked，保留现行执行冲突响应与Run问题事实，不伪装HTTP存储错误。

部分旧测试把项目放在AP_HOME内部，改为临时home与project并列，符合真实私有/业务边界；不删除旧断言或放宽保护。反例需实际检查：父级工作根覆盖私有根、绝对/相对/..路径、其他租户外置home、外置checkpoint、凭证模板例外、软/硬链接别名、活安装目录写入；控制文件内容不变，拒绝前无dispatch和预留。正常业务文件仍读写且可独立交付检查。

路径resolve/检查/打开之间仍有宿主并发改变的竞态，不能宣称对恶意宿主进程的OS沙箱；当前无任意Shell受控执行器。大输出归档/证据应后续经任务归属接口回取，不能为了方便而放开整个运行私有目录。旧任意Shell路径、外部MCP、代码执行仍需自己的隔离边界和验证，不由本契约冒充完成。

I09新增read_file_chunk同为普通业务只读能力：路径预检及实际IO均复用原规则，工具名不同须明确匹配自己的授权；不能经片段读取私有spill、凭证或链接别名。版本/range与结构化回执另见file-chunks.md，现有read_file/write_file行为保持。
