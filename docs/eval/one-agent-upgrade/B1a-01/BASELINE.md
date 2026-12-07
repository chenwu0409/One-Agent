# 开发基线

日期：2026-11-30。用户指定当前 Codex 开发，OpenCode 后续独立验证或接续。

起点：提交 `18d0233`；开始前仅有本会话新增的两份优化文档和 HANDOFF.md 修改，没有业务代码改动。没有提交、部署或调用真实 MAEF。

环境：Windows、仓库 .venv、Python 3.13.18、pytest 9.2.0。测试使用临时 AP_HOME，模型和 MAEF 使用离线替身。

本次针对性读取 graph.py、runstate.py、service.py、webui.py、contract.py、SDK 和对应测试，确认 done 被当作已验证完成。完整 B0 的所有调用路径、依赖版本与全部现状核对尚未结束，不能称 B0 整体完成。

现状线索继承交接单第 4 节，实施各后续能力前需重新核对。当前差异为未提交工作区内容，证据应与实际 diff 一起审查。
