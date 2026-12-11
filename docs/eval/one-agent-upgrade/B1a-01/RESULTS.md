# 自测结果

日期：2026-11-30。代码：cd79955 基线上本次未提交差异。测试为开发者运行，独立复核未执行。

## 状态、SDK 与 HTTP

命令：`.venv/Scripts/python.exe -m pytest tests/test_run_status.py tests/test_sdk.py tests/test_contract.py -q`

最终结果：退出码 0，62 passed，8.51 秒。覆盖无工具自报成功、文本自检、阶段性收尾、旧快照、事件流和拒绝未验证验收。

旧测试断言调整原因：dry 模型和仅有 done 的旧快照没有实际产物检查依据，原先断言 awaiting_acceptance 或 accepted 会固化误报。保留真正处于 awaiting_acceptance 的服务验收接口测试。

最初在受限环境的运行卡在 Windows asyncio 创建 socketpair；中断该测试进程后，以同一离线测试组在限制外重跑成功。没有将中断的运行记作通过。另一次排除 HTTP 的诊断运行：54 passed、6 deselected；不作为完整通过依据。

## 专业能力与上下文回归

命令：`.venv/Scripts/python.exe -m pytest tests/test_maef_taskcard.py tests/test_memory.py tests/test_compress_quality.py tests/test_compress_fixes.py -q -x`

最终结果：退出码 0，46 passed，2.50 秒。MAEF 夹具明确设置 AP_MAEF_OFFLINE=1，使用临时数据与假 MAEF。受限环境的首次运行出现失败和等待后中断；限制外重跑全部通过。

## 限制

没有运行全仓测试、真实模型或生产链路。没有完成 AC-V01 的实际产物验证、AC-D03/D05 的版本闭环、进程级恢复或独立审查。108 项通过仅适用于本次列出的测试集合。`git diff --check` 通过。
