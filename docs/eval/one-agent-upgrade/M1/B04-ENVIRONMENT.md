# B04 MAEF发行包入口与剩余验证缺口

当前更新：用户已提供beta.12发行包说明，并明确仅用release命令、不改MAEF Harness源码。实际ZIP已定位和校验，One Agent查询接缝已实现并通过真实公开help/隔离空轮次探测（见B04-RESULTS）；下文“未配置入口”为此前历史核对，不再表示没有找到发行物。发行物可用仍不能替代OS隔离/取消/视觉等缺口。

2026-12-02，沿DEV-ROOT1.9/EXEC-ORDER1.0，CODE-01/02/03、G06/W05/W09；仅只读核对，没有安装、部署、运行项目代码或MAEF。

实际核对：Get-Command未发现docker/podman/maef；Python shutil.which也未发现docker/podman；直接读取项目config/maef.yaml的cli_path及AP_MAEF_CLI是否存在，二者均未配置（只记录bool，无凭据/生产读取）。adapters/maef/client.py实际为node CLI进程外调用且无自行重试；现有Task executor只有legacy/langchain/plan受控原生能力，没有自动将MAEF材料/轮次接为代码行为或视觉证据的实现。未对机器所有可能的隔离产品做穷举，不能据PATH缺命令断言整机没有虚拟化。

因此可以继续设计公共受限执行协议与复用现有MAEF契约，但实际代码/视觉验收需要可定位、可核对权限边界的运行环境。仅补一个本地subprocess或假执行器不能满足该闭环。接入应先明确本地既有专业执行器/受限运行环境的实际位置、文件/网络/凭据/进程边界与取消/输出上限，再绑定Task/Revision/Action、原审批与回执及产物版本；保留原MAEF准备/确认/对账语义，不复制其内部规划。

当前未授予安装/改变机器隔离配置、部署外部服务或真实付费专业执行。缺口保留，原3个CODE场景仍not_run；不以单元测试替代环境验收，不因该问题转向知识发布/通用并行。B05真实模型效果也仍待明确预算/评分/独立评审，实际费用和人工监督指标保持null。

## 待审核的最小接入方案（尚未实现）

本方案只解决CODE-01/02/03所需的真实行为/视觉证据，不扩建通用远程执行平台。

1. 优先核对维护者提供的现有MAEF或受限执行环境入口，复用其真实运行/查询/取消接口及边界。无既有入口时，先确定受限运行配置，再另行实施；本轮不下载安装或改变系统配置。
2. 配置由可信服务维护固定runner/profile版本。计划只选择已登记能力与测试目标，不接受LLM指定任意宿主命令、容器特权、宿主挂载、环境变量或服务URL。工作目录由Task绑定，源版本在派发前固定；审批绑定实际目标和配置版本。
3. 真正运行必须与One Agent控制库/凭据隔离，限定可读写目录、网络、进程、时限和资源，保留执行/取消/未知结果的真实回执。仅cwd、命令白名单或独立子进程不足以证明隔离；所选现有环境不能满足时保留缺口。
4. 行为测试先选一个有正常/边界金额的确定性缺陷夹具：已知错误实现应被检出，最小修复后通过。编译或pytest进程退出0不能单独证明测试有效，需核对实际选择的测试、断言、执行数量、源码/测试版本及日志。专业执行器的“成功”不直接写One Agent验证通过。
5. 视觉任务另有真实浏览器/渲染检查：目标登录页、规定颜色与无关页面约束，保留截图/计算样式及对应产物版本。缺浏览器能力时CODE-01视觉判据仍unknown，不用文本包含颜色字符串替代。
6. 走原Task/Revision/Plan→Action授权/预算→专业回执/日志→独立验证→Delivery，失败回原有界修复/待决定路径。先证明单一原案例，再增加原其他案例；本阶段不做全仓，只有满足DEVELOPMENT5.1的稳定业务前提才判断是否需要。

当前所需输入仅为既有环境的本地入口/配置位置及其已知权限边界；不索取凭据。适配实体/字段/错误/幂等/恢复契约在核对真实接口后细化，不能先编造MAEF命令或假定某套运行环境已安装。无既有环境时，本节作为接入方向供审核，具体运行配置和系统变更仍待确定。

## 发行包实际核对（2026-12-02）

- 原包：F:/projects/MAEF/build/release/maef-0.1.0-f28-beta.12-win-x64.zip，仅从发行物目录读取，不使用开发仓命令。
- 完整SHA256：d749c329618358967d8ca7db7b5190052b1a1dfa2ce8e750c09a5f9fe881994b，8169823字节，与用户说明前后缀/大小一致。VERSION/freeze均beta.12、程序0.1.0、提交4c1b58ea994dec7b1d001a6d45407d3ffcb3c9a6。Node实际v24.13.0；未把README历史beta.11当现行身份。
- 在C:/Users/<user>/Documents/Codex/oneagent-maef-release-hc8uydbm下创建原样解压校验副本；实际入口为其maef-0.1.0-f28-beta.12-win-x64/bin/maef.cmd。manifest/resources.json的497个app资源逐项字节/摘要相符；包内含依赖总文件2950，help前后全部摘要一致，未修改发行包。
- 唯一执行的MAEF命令是发行入口`bin/maef.cmd help`，exit0。stdout/stderr/verification.json保存在上述校验副本父目录；没有直接node调用包内cli.js、没有修改MAEF源码或运行开发仓脚本。
- 子进程使用新的MAEF_HOME/MAEF_WORKSPACE/USERPROFILE、仅基础系统环境及明确的合成后台URL/口令；根据公开wrapper分支避免读取真实OpenCode service.json，无真实API凭据。没有调用doctor/启动/停止服务、package/prepare/approval/run/resume或quota probe。

[结构化证据](MAEF-RELEASE-VERIFICATION.json)只证明发行物身份/资源一致性和help入口可用，不证明真实执行行为。

## 对当前接入判断的影响

用户提供的发行说明明确：没有OS级隔离，网络仅构造期拒绝；没有轮次cancel/abort/stop；视觉采集/验收不支持；测试计数未结构化。实际help未提供轮次取消入口，但本次不凭帮助缺行外推所有实现，也未用真实轮次验证这些声明。不能把Core stop包装为轮次取消，不能把角色“测试通过”文字转换为One Agent确定性业务通过，不能把写面事后核对当作运行前阻止越界。

实际help的quota说明仅为计划余量/可用性读数，并注明没有可信来源读取剩余额度；与用户说明中“厂商额度余量”的简写需区分。quota probe还可写ledger/snapshot且会联网，本次未运行。

下一步可在One Agent侧细化发行命令适配及只读查询/不支持状态映射，保持现有MAEF准备/审批/轮次/对账边界；真实运行、缺失隔离与视觉证据须另有可审查方案，不能靠改Harness源码或手写内部路径补齐。当前CODE-01/02/03仍未验收，无全仓触发依据。

2026-12-02恢复后补查（仅只读）：PATH未发现docker/podman/vmrun/VBoxManage，存在C:/WINDOWS/system32/wsl.exe；受限查询返回E_ACCESSDENIED，授权只读--list --quiet查询exit0且UTF16输出/错误为空，没有发现登记发行版。未启动WSL、安装、配置虚拟化或运行项目代码；不据此断言整机没有其他隔离设施。B04环境/视觉缺口保持，MAEF材料已齐不重复索取。B05真实额度已授权及实测，最新15341累计见B05-FLOW-RESULTS，不沿用旧“预算未定”事实。

2026-12-03后续现状：官方Ubuntu .wsl完整388975696字节、SHA256 bb415d824822c4b878125729af451a5d18fb13d1cf5cbed9a7393ad64ac6039e与官方SHA256SUMS匹配；专用OneAgentM1发行版安装成功，Windows盘自动挂载和进程互操作已关闭，仅终止重启该新发行版使设置生效，无电脑重启/Windows管理员提升。依赖安装会话36331在途；不声称OS测试边界已通过。既有显式one_correction新Job对原RESEARCH-01首次合法，实际新增7513、累计150237/500000、余349763、历史175844，用量已知、旧unknown Job不变；首次即合法不声称真实纠正已发生。实际报告/原8条rubric复验尚未完成。评测驱动初次路径误用在模型/动作前FileNotFoundError，正在修正为产品已绑定的RESEARCH-01目录，不搬迁执行根。
