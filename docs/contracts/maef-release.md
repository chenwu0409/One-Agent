# MAEF发行包查询接缝 v1

G03/G05/G06/G08、W05/W07/W09/W13/W14，M1/B04。唯一类型adapters/maef/release.ReleaseIdentity，调用沿原client.MaefClient/ProcessTransport，不新增公开HTTP路由或自动执行器。仅改One Agent，不改Harness或发行包。旧FakeMaef/自定义Transport原契约不变。

## 入口、身份与命令

ProcessTransport.cli_path/AP_MAEF_CLI/config.maef.cli_path必须指向发行物bin/maef.cmd，拒绝旧开发仓/包内cli.js；明确拒绝不静默兼容绕过。release_tag可选固定预期tag，不匹配拒绝。inspect_release只读VERSION、manifest/freeze/resources及公开launcher/运行器/CLI资源；版本/标记/提交一致，所用运行器/CLI字节与资源清单相符。ReleaseIdentity含root/entry、tag/version/commit、资源清单/launcher摘要；服务产生、不可由模型填写，不是签名验证或证明整包所有依赖可信。

本期仅放行help及work-loop的status/budget-status/report/evidence/requests；调用固定公开bin入口，Windows cmd /d /v:off /s /c，每个参数整体加引号，含引号、百分号、感叹号、换行/NUL及shell元字符的参数拒绝。出站写文件参数--out/--out-dir/--snapshot/--ledger拒绝。run/resume/package/prepare/approval、服务启停、quota、取消或未支持命令在本地拒绝，无进程派发，不能借查询接缝启动真实任务。取消/Core stop不能互相替代。未来开放写操作需另行完成真实授权/执行边界契约，不以配置一个路径自动解锁。

## 环境与错误

runtime_root/workspace服务指定，构造器或可信config.maef.query_runtime_root/query_workspace配置；默认配置保持空且不写真实路径。缺省使用当前租户独立maef-release数据根及项目根；相互/发行目录不得重叠。子进程仅基础系统环境、新MAEF_HOME/MAEF_WORKSPACE/USERPROFILE以及合成无服务后台URL/口令，不继承模型/API凭据或读取真实service.json；适用于本期查询，不是实际模型运行配置。node字段仅定位Node并让公开launcher在PATH优先用该Node，不直接执行内部cli.js。查询超时最多30秒，单次派发，无自动重试；超时不能宣称后代进程已经取消。

ReleaseError有稳定code，经MaefError.code呈报；本地明确未派发时MaefError.called=false，MaefClient转为既有invalid/exit2/called=false结果并保留problem code，原DisciplineGuard不消耗真实尝试/决定。超时/不可核实派发的异常仍抛出并保持未知，不构造默认成功。现有结果0为CLI调用成功（不表示业务完成/验证通过），1为未完成，2为用法无效，3为拒绝，其他含4/6保持错误并保留原退出码/输出；6可能已有效果，不重试或说没发生。JSON解析沿原约定，文本保留text、缺/空响应不补验证。stderr噪音不单独判失败，原始输出供核对。

真实冒烟只在已核对的发行校验副本和新临时数据根进行：help、隔离空轮次状态/预算、缺spec只读报告；无真实模型、服务启动或开发轮次。安装文件前后摘要一致。真实业务能力/隔离/取消/视觉/结构化测试计数仍未验收。配置旧.js入口将显式不可用，维护者须切为发行入口；不自动改现有生产配置。

## 隔离探测报告

scripts/probe_maef_release.py只接entry/expected-tag/output，不接任意命令、模型或业务轮次。使用新临时根调用5条固定查询：help、空轮次status/budget-status、缺spec report/evidence。ReleaseQueryObservation保存argv/原退出码/outcome/data/stderr；ReleaseProbeReport保存ReleaseIdentity、观察数组、临时根及发行文件前后是否相同，real_round_started固定false、business_verification固定not_evaluated。输出文件在调用方有权写的路径；源运行数据不读取，临时证据不自动清理。

Windows实际调用必须以完整命令行字符串传CreateProcess，并固定executable=系统cmd.exe，避免Python对列表尾部再次转义导致cmd把反斜线当字面值；先对全部参数做上述严格拒绝和整体引用。真实cmd空格路径/参数测试与实际发行物探测共同验证，单纯mock的argv断言不足以证明可启动。
