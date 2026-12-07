# CODE01 已知截断后的单次资源调整

2026-12-04，现行DEV/顺序/目标不变。B04-LIVE-CODE01-SCOPE已终态，真实Intake正确保留v3允许写/保护文件；唯一Planner响应usage completion=5000（reasoning2560）且finish length，原Job unknown/response_truncated，未执行、用量已知。保留原报告/Job/私有Attempt，不解析残片或重启旧Job。
沿同Task/Revision和原材料，单独新PlanningJob，唯一变化是运行模型输出cap由5000提高10000；context输入上界53000、固定保守预留63000，精确wire+512<=53000，累计从207726/500000继续。仅一次HTTP规划请求、不自动纠正/重试/抽样；目的解决已证实的资源截断，不改善评分口径。披露仍已批准的合成原话/HTML/品牌JSON/SHA/范围、能力和生成schema；同MiniMax-M2.7-highspeed/官方接口，无项目生产数据、源码、凭据。
冻结当前源实际字节、请求测量和原完整任务契约；计划按原内容执行，最多8步，仅既有read_file/read_file_chunk/write_file，写范围由v3网关实际限制。独立check grant最多1次，实际浏览器/回归/保护版本同Run证据。旧Job/材料不变、实际差异/版本/Delivery/原始响应持久保留；模型未知用量或仍截断立即停止此protocol，不能再自动提高上限。不得代用户接受；未完整通过仍M1未验收。
