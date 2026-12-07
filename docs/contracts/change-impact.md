# 任务变更影响契约 v1

归属G01/G02/G04/G05/G08→S02/S03/S05/S06/S07/S10→W02/W03/W07/W08/W10/W13，M2-P04/P05-B，AC-T02/L02/A02/R01/R02/R03/D05/E01。顶层规约见[DEVELOPMENT](../../DEVELOPMENT.md)。唯一类型tasks/change_impact.py，store.revise生产，原Run门禁/continuation/service/API/两SDK消费。

## 实体与字段

RevisionImpact为不可变本地记录，服务端impact_id UUID、task_id、from_revision_id、to_revision_id（同Task且后者直接supersedes前者）、created_at UTC、schema_version/version固定1。只由revise同一SQLite事务写，含changed_fields（实际RevisionSpec字段名差异，无语义猜测）、changed_criterion_ids（位置id任一侧定义变化）、affected_plans（旧版本Plan及需重判断step_ids）、checks_to_reassess（变化判据ID）、grant_refs_to_reassess（旧配置实际grant引用，不表示已撤销授权）、inflight_action_refs（修改时dispatched/unknown事实快照）。空数组表示没有对应对象/结构差异，不等于目标已达成。

objective/constraints/assumptions/non_goals/source_refs变化保守使旧所有步骤及检查待重判断；只改criteria/required_checks时按判据关联步骤及传递后继定位；只改request_text保守重判断全部（原话可能有新约束），不把字符串相似作为等价证明。未变步骤只表示未被结构差异选中，并非可直接复用/继承passed。旧Plan/Run/Action/Delivery/Acceptance不修改、不可级联删除；同键同体replay返回原Revision及原唯一影响，不生成新记录。事务失败全部回滚，无工具/模型/取消副作用。旧历史Revision没有此对象，不伪造历史影响。隐私按同租户read授权，无材料全文/密钥外发。

RevisionImpactView含impact及unresolved_action_refs（查询时所有更早版本仍dispatched/unknown动作），status为reconciliation_required或ready_for_replanning；后者仅表示此动作门禁无未知，不代表授权/其他控制就绪。查询返回原事实+当前投影，不改存储版本。

## 接口与门禁

getRevisionImpact GET /v3/tasks/{task_id}/revision-impacts/{impact_id}；listRevisionImpacts GET /v3/tasks/{task_id}/revision-impacts（最近50，无大于50分页承诺）。HTTP/LocalClient/ApcoreClient同领域入口，同租户read权限；200唯一类型，404对象不存在/跨Task/租户不可见，401/403沿原鉴权，503存储不可用。GET无派发/预算/模型/取消。reviseTask请求/Revision响应不变；客户端通过list发现影响ID。

新Run领取、原租约校验及工具真实派发事务查本Task更早版本Action；dispatched/unknown任一存在即409 Conflict('prior_revision_actions_unresolved')，不因旧Run停止/租约过期/新grant消除。父_guard同原因进入needs_decision，新Planner调用前也检查；只读影响查询仍可用。旧Action晚到原回执沿record_receipt保留/结算，不能从新版本凭空写成功；无法证明则继续等待，不借此新增危险重试。原版本自身恢复仍走原规则。新版本费用/资格继续归同Task，不重置。

此版不承诺跨Plan成果复用/旧副作用去重已实现，后续需独立证明来源、版本、当前授权及新判据。实例：旧写已派发但Run stopped，revise成功并列出该Action，新Run禁止领取；原回执真实落盘结算后查询不再列其未知，新Run仍须当前明确授权才可执行。
