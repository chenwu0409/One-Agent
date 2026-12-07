# 能力注册v1

G03/G07→S04→W04→I05（为I07/I08复用提供接缝）。受信任代码注册RegisteredCapability，包含稳定id/version、kind(tool/skill/mcp/agent)、描述、所需业务权限、副作用、输入模型、输出类型和实际工具对象；模型/HTTP不能注册Python对象或自行声明已授权。

CapabilityView的input_schema来自工具唯一Pydantic参数模型，output_schema来自TypeAdapter输出类型生成；客户端只读取视图，不作为执行权限。registry重复(id,version)拒绝，未知版本拒绝；validate_input检查字段类型，未知输入通过工具schema是否extra forbid决定，本注册层额外拒绝未定义顶层字段。选择返回已注册能力，不凭名称猜测未注册能力。

首批default_registry只有read_file@v1和write_file@v1，输入直接复用现有工具args_schema，输出为str；相关权限file.read/file.write为业务需求声明，实际放行仍由授权网关。无能力估价时cost为unknown，不填零。本阶段不接MCP发现或Agent自动选型，不将目录合法性等同路由质量。
