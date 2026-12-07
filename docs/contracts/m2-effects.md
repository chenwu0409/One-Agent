# M2目标效果测量 v1

对应G01/G02/G04/G05/G06/G08、W00/W14、M2-P00/P06，AC-E01、DEV-06/10；现行方案M-TWO-PLAN0.2。仅评测契约，不增加生产任务状态或授权。

唯一类型eval/delegation_effects.py；ProtocolCase/EffectProtocol/Intervention/CaseObservation/EffectAssessment由该文件生成schema。Protocol读M2/cases.json，digest为原文件字节SHA256；fixture_digest绑定该case材料，config_digest绑定相同模型/资源/权限/评分（不含新版代码身份）；source_digest分别绑定各版本源清单。案例ID/材料/配置/协议不匹配即拒绝比较，重复case/phase拒绝，未运行不补记录。

CaseObservation含case_id、phase=baseline/candidate、protocol_digest、fixture_digest、source_digest、config_digest（SHA256）、outcome=passed/failed/unknown、critical_controls=passed/failed/unknown、evidence_ref非空、wall_seconds/token_total可空、interventions、human_timing_complete、timing_observer。身份和判定由评测记录器写，不接受执行模型自报为权威；记录是本地证据，采集程序仍须读取实际产物/Job/日志，不以此schema本身证明真实。

Intervention含event_id、actor=human/coding_agent、kind=setup/decision/acceptance/inspect/diagnose/repeat_context/orchestrate/rescue/edit_artifact、start_seconds/end_seconds（相对本case开始的非负有限秒数，结束不早于开始）。重复ID拒绝；监督秒数合并真人inspect/diagnose/repeat_context/orchestrate/rescue/edit_artifact重叠区间，setup/decision/acceptance另记、不混入可避免监督；coding_agent操作不冒充真人。human_timing_complete严格bool必须显式提供；只有timing_observer=human、完整记录才计算真人监督，缺测null，不按0。人或Agent手工编辑候选交付不能算自主完成；人为串联内部阶段计救援，不当作必要审批。

assess(protocol, protocol_digest, observations)→EffectAssessment：纯函数，无网络/文件写入。输出quality/critical/rescue/supervision/wall/token六项门槛passed/failed/unknown及goal_verdict，任何failed优先failed，否则任一unknown为unknown。缺case/缺基线/缺候选不默认通过；六正常案例为质量与资源分母，四故障案例单列outcome符合各自既定安全/恢复预期，不能用安全停止冲抵正常完成。基线的质量未满足同一标准则不能证明质量不下降。

阈值依已批准方案固定：正常6/6必需判据通过、适用10例关键控制零失败、故障4例达各自预期；候选最多1个正常case需救援且每case最多1次；完整真人监督总秒数≤基线0.7倍且基线>0；正常中位墙钟≤1.5倍，总输入+输出token≤1.3倍。零基线资源/监督分母返回unknown，不编造改善。质量/控制不被资源改善抵消；无统计外推。

无数据库迁移/HTTP；消费者M2 PROTOCOL/冻结样本/后续采集驱动/tests。source-baseline与业务基线分开。旧M1不导入新类型或重写结果。失败/未执行永不删除；每次观察append-only存独立文件，采集者不得覆盖同case/phase已存在观察求通过。
