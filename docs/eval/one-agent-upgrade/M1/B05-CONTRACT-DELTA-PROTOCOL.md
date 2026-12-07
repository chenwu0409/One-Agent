# 检查身份契约修复后的固定差分实验

2026-12-02，执行前冻结；依据用户新增20k授权，属于该授权的剩余12228，不是再批准20k。原第二批B05-LIVE-BATCH2.json实耗7772和全部未知/失败保持不可变；读取其摘要/已知用量作为carried_evidence。新报告B05-LIVE-CONTRACT-DELTA.json若存在拒绝重跑。新AP_HOME和任务仅用于新代码版本实验，不能冒充旧任务恢复/完成。

只复测受本次机械身份改动影响的RESEARCH-01：同第二批有界原话、同来源、同一个综合判据、同评分，绝不调整生成内容/校验门槛来求通过。每个模型阶段Intake/Planner/Review最多一次；不补长、不修模型JSON、不换键重试。真实草案须全方法且合法才能确认；Planner实际产物计划不允许评测脚本代写；计划只允许临时项目progress.txt/report.txt的原生受控读写。实际Report再交独立职责Review；不代替用户接受。

只修改模型生成视图和服务器机械身份填充的源代码基线；其他生产行为与已冻结上一基线相同。先已完成67关联检查。运行前冻结参与源码及runner摘要、请求payload本地MockTransport精确测量；仍以UTF8正文bytes+512+输出cap2500/1500为保守预留、同请求摘要guard，温度0/同名Highspeed/原Token Plan入口。只在carried7772+新子账本spent+reserved<=20000、无pending/unknown时派发；不足则not_run，即使不完整也不删资料降余量。所有调用包含在新增20k聚合中。

DATA-03因高影响lookup失败尚无对应改动，不复测；RESEARCH-03已有有效真实拒绝证据不重复。若新样本失败，保留失败与真实耗量，先分析架构/契约原因，不在此基线追加尝试。成功也只说明这一有界输入变体，不升级原12案例、M1或独立审核状态。金额/人工监督时间仍未知，历史总token=15341+新增聚合实际。

运行入口：`.venv/Scripts/python.exe scripts/evaluate_m1_batch2.py --run --contract-delta`。仅One Agent评测runner扩展该显式模式；MAEF/Harness源码和发行包不变，不运行全仓。
