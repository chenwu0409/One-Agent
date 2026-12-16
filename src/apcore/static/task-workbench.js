'use strict';
const TaskWorkbench = (() => {
  let selected = null, cursor = null, saveAttempt = null, runAttempt = null, busy = false;
  let generation = 0, deliveryGeneration = 0;
  let currentRevision = null, deliveryAttempt = null;
  const resumeAttempts = new Map();
  const supervisionAttempts = new Map();
  const planningAttempts = new Map(), preferredPlans = new Map();
  const repairAttempts = new Map();
  const repairResumeAttempts = new Map();
  const reviewAttempts = new Map(), reviewResumeAttempts = new Map();
  const automationAttempts = new Map(), automationResumeAttempts = new Map();
  const codeCheckAttempts = new Map();
  let availablePlans = [];
  const byId = id => document.getElementById(id);
  const key = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');
  const notice = text => { byId('task-notice').textContent = text; };
  function add(parent, tag, text) {
    const node = document.createElement(tag);
    node.textContent = text;
    parent.appendChild(node);
    return node;
  }
  function button(parent, text, action) {
    const node = add(parent, 'button', text);
    node.onclick = action;
    return node;
  }
  function describeCheck(item) {
    const check = item.criterion;
    const method = check.kind === 'text_contains' ? '包含文本：' + check.text
      : check.kind === 'csv_rows' ? '数据行数：' + check.expected
      : check.kind === 'csv_sales_summary' ? '按原始CSV独立核对去重、异常和人民币汇总：' + check.source_path
      : check.kind === 'csv_sum' ? '汇总列 ' + check.column + '，预期 ' + check.expected
      : check.kind === 'isolated_project_check' ? '独立代码检查：' + (check.profile === 'discount-cents-v1' ? '金额与边界行为' : '实际按钮样式与品牌规范') + '（需单独授权运行）'
      : check.kind === 'semantic_review' ? '按所给材料语义评审：' + check.rubric.join('；') + '（需独立版本证据）'
      : '需要独立评审（尚未提供）：' + check.reason;
    return item.path + ' · ' + method;
  }
  function taskRows(items, append) {
    const box = byId('task-list');
    if (!append) box.replaceChildren();
    for (const item of items) button(box, item.title + ' · 版本 ' + item.version, () => select(item.task_id));
    if (!items.length && !append) add(box, 'p', '尚无任务。');
  }
  async function page(after, append) {
    const result = await ApClient.listTasks({ limit: 30, after });
    taskRows(result.items, append);
    cursor = result.next_cursor;
    byId('task-more').hidden = !cursor;
  }
  async function load() {
    try {
      const [projects, grants] = await Promise.all([ApClient.projectList(), ApClient.preauthList()]);
      const project = byId('task-project'), priorProject = project.value;
      project.replaceChildren(new Option('暂不绑定', ''));
      for (const item of projects.items || []) project.add(new Option(item.name, item.id));
      project.value = priorProject;
      const authorization = byId('task-authorization'), priorGrant = authorization.value;
      authorization.replaceChildren(new Option('请选择已有授权', ''));
      for (const item of grants.items || []) authorization.add(new Option((item.note || item.source || '授权') + ' · ' + (item.scope || []).join(', '), item.id));
      authorization.value = priorGrant;
      await page(null, false);
      await IntakeWorkbench.load();
      notice('任务记录已刷新。执行结束与验证通过分别记录。');
    } catch (error) { notice(error.message); }
  }
  async function more() {
    if (!cursor) return;
    try { await page(cursor, true); } catch (error) { notice(error.message); }
  }
  async function select(id) {
    const token = ++generation;
    ++deliveryGeneration;
    selected = null; currentRevision = null;
    ContinuationWorkbench.clear();
    byId('task-run').disabled = true; byId('task-plan').disabled = true;
    byId('task-runs').replaceChildren(); byId('task-delivery-area').replaceChildren();
    byId('task-selected-title').textContent = '正在加载任务'; byId('task-original').textContent = '';
    try {
      const task = await ApClient.getTask(id);
      const [revision, runs, plans, jobs, cycles, continuations] = await Promise.all([ApClient.getTaskRevision(id, task.current_revision_id),
        ApClient.listTaskRuns(id), ApClient.listTaskPlans(id), ApClient.listPlanningJobs(id), ApClient.listRepairCycles(id), ApClient.listTaskContinuations(id)]);
      if (token !== generation) return;
      selected = task;
      currentRevision = revision;
      byId('task-delivery-area').replaceChildren();
      byId('task-selected-title').textContent = task.title;
      const facts = [revision.request_text, '目标：\n' + revision.objective,
        '约束：\n' + (revision.constraints.length ? revision.constraints.join('\n') : '未记录额外约束'),
        '验收要求：\n' + revision.criteria.join('\n')];
      if ((revision.non_goals || []).length) facts.push('本次不做：\n' + revision.non_goals.join('\n'));
      if ((revision.assumptions || []).length) facts.push('暂用假设（可撤回，尚未核实）：\n' + revision.assumptions.map(
        item => item.question + ' → ' + item.statement + (item.source_ids.length ? '；参考资料：' + item.source_ids.join('、') : '')).join('\n'));
      if ((revision.source_refs || []).length) facts.push('提供的资料摘录（未自动查证）：\n' + revision.source_refs.map(
        item => item.source_id + ' · ' + item.location + '\n' + item.excerpt).join('\n\n'));
      if ((revision.required_checks || []).length) facts.push('任务预定检查：\n' + revision.required_checks.map(describeCheck).join('\n'));
      byId('task-original').textContent = facts.join('\n\n');
      byId('task-run').disabled = !task.project_id || busy;
      byId('task-plan').disabled = busy;
      const managed = continuations.some(item => item.revision_id === task.current_revision_id && (item.enabled_at || item.enabled || item.lease_token > 0));
      if (managed) { byId('task-plan').disabled = true; byId('task-run').disabled = true; }
      await ContinuationWorkbench.show(task, revision, continuations);
      if (token !== generation) return;
      availablePlans = plans.filter(item => item.revision_id === task.current_revision_id);
      const picker = byId('task-plan-picker');
      picker.replaceChildren(new Option('直接执行（未绑定计划）', ''));
      for (const item of availablePlans) picker.add(new Option(item.rationale.slice(0, 100), item.plan_id));
      picker.value = preferredPlans.has(id) ? preferredPlans.get(id) : (availablePlans[0] ? availablePlans[0].plan_id : '');
      if (picker.selectedIndex < 0) picker.value = '';
      picker.onchange = () => { preferredPlans.set(id, picker.value); renderPlan(); };
      renderPlan();
      const jobsBox = byId('task-planning-jobs'); jobsBox.replaceChildren();
      if (jobs.length) add(jobsBox, 'h4', '已保存的规划记录');
      const jobLabels = { running:'规划尚未结束', proposed:'规划完成，方案已保存', unknown:'规划结果待核实，可查看记录后决定是否重新发起', canceled:'已取消后续发布，在途模型调用仍可能产生费用' };
      for (const job of jobs) {
        const row = add(jobsBox, 'div', (jobLabels[job.status] || '待核对') + (job.dry ? ' · 离线演练' : ''));
        if (job.proposal_recovery === 'one_correction') {
          add(row, 'p', '允许一次方案纠正，最多两次规划模型调用；未知在途调用不会重复。');
          if (job.detail === 'proposal_correction_limit') add(row, 'p', '已到方案纠正上限，仍没有有效计划。');
          if (job.status === 'running') button(row, '接续本次规划', async () => {
            try { await ApClient.advancePlanningJob(job.job_id); await select(id); } catch (error) { notice(error.message); }
          });
        }
        if (job.status === 'running') button(row, '取消本次规划', async () => {
          try { await ApClient.stopPlanningJob(job.job_id); await select(id); } catch (error) { notice(error.message); }
        });
      }
      if (cycles.length) add(jobsBox, 'h4', '有界修复记录');
      const cycleLabels = { active:'等待下一次修复规划', planning:'修复规划中，已领取的模型结果不重复调用',
        executing:'按原运行授权执行修复', verified:'预定方法复验通过，尚未替你接受', needs_decision:'自动修复暂停，需要核对记录', canceled:'已停止修复的后续派发' };
      for (const cycle of cycles) {
        const row = add(jobsBox, 'div', cycleLabels[cycle.status] || '修复状态待核对');
        const reasons = { planning_result_pending:'原模型调用结果尚未确认；不会重复付费调用。', planning_unavailable:'规划未形成可用修复方案。',
          repair_attempt_limit:'已达到本任务版本的修复上限。', requirements_changed:'任务要求已变化，需按新要求处理。',
          project_unavailable:'登记项目不可用。', project_workspace_changed:'项目位置已变化。', capability_scope_changed:'方案需要原运行工具范围之外的能力。',
          project_directory_unavailable:'登记项目的目录用不了（可能已经被删掉或者改名了），需要重新选一个目录。',
          execution_requires_decision:'执行需人工决定或补充授权。', action_reconciliation_required:'动作结果待对账，不能重新提交。',
          repair_evidence_unavailable:'失败证据已变化或不可用，需要先核对。', verification_unavailable:'复验仍未知或受阻，不能声明修好。',
          task_has_unfinished_work:'同一委托还有未完成的运行或规划，修复已暂停等待处理。' };
        if (reasons[cycle.reason_code]) add(row, 'p', reasons[cycle.reason_code]);
        add(row, 'p', '已记录 ' + cycle.attempts.length + ' 轮，上限 ' + cycle.policy.max_rounds + ' 轮；换运行或刷新不会清零。');
        if (cycle.revision_id !== task.current_revision_id) add(row, 'p', '属于旧任务要求。');
        for (const blocker of cycle.blockers || []) {
          const blockedRun = blocker.kind === 'run' ? runs.items.find(item => item.run_id === blocker.object_id) : null;
          const blockedPlan = blockedRun ? plans.find(item => item.plan_id === blockedRun.plan_id) : null;
          add(row, 'p', '当时等待：' + (blocker.kind === 'planning_job' ? '未结束的规划作业' : ('未结束的运行' + (blockedPlan ? '，方案：' + blockedPlan.rationale : ''))) + '；请在对应记录中处理。');
        }
        if (cycle.status === 'needs_decision' && cycle.revision_id === task.current_revision_id
            && ['task_has_unfinished_work','execution_requires_decision','action_reconciliation_required','verification_unavailable'].includes(cycle.reason_code)) {
          const label = cycle.reason_code === 'task_has_unfinished_work' ? '核对处理结果并接续修复'
            : cycle.reason_code === 'verification_unavailable' ? '按最新复验证据接续修复' : '按所选授权接续原运行和修复';
          button(row, label, () => resumeRepairCycle(cycle));
        }
        if (['active', 'planning', 'executing'].includes(cycle.status)) {
          button(row, '推进已配置修复', async () => {
            try { await ApClient.advanceRepairCycle(cycle.cycle_id); if (token === generation) await select(id); }
            catch (error) { if (token === generation) notice(error.message); }
          });
        }
        if (!['verified','canceled'].includes(cycle.status)) {
          button(row, '停止修复', async () => {
            try { await ApClient.stopRepairCycle(cycle.cycle_id); if (token === generation) await select(id); }
            catch (error) { if (token === generation) notice(error.message); }
          });
        }
        for (const attempt of cycle.attempts) {
          add(row, 'p', '第 ' + attempt.sequence + ' 轮：' + ({ planning:'规划', executing:'执行', passed:'原方法复验通过', failed:'原方法复验未通过', unknown:'结果待核实' }[attempt.status] || '待核对'));
          if (attempt.result_delivery_id) button(row, '查看第 ' + attempt.sequence + ' 轮交付', async () => {
            try {
              const delivery = await ApClient.getTaskDelivery(attempt.result_delivery_id);
              if (token === generation) await renderDelivery(delivery);
            } catch (error) { if (token === generation) notice(error.message); }
          });
        }
      }
      if ((revision.required_checks || []).some(item => item.criterion.kind === 'semantic_review')) {
        button(jobsBox, '配置任务自动评审', () => showAutomations());
      }
      const box = byId('task-runs'); box.replaceChildren();
      const labels = { queued:'已入队，尚未执行', running:'执行中', ended:'执行已结束；检查与验收见交付记录', recovering:'结果待对账', waiting_decision:'等待决定', stopped:'已停止后续执行，在途结果需核对', failed:'执行失败' };
      const internalReads = new Set(continuations.flatMap(item => item.context_run_ids || []));
      for (const run of runs.items.filter(item => item.executor_version !== "context-read-v1" && !internalReads.has(item.run_id))) {
        const row = add(box, 'div', labels[run.status] || run.status);
        add(row, 'p', '本轮建立时间：' + new Date(run.created_at).toLocaleString());
        const executedPlan = plans.find(item => item.plan_id === run.plan_id);
        add(row, 'p', '本轮方案：' + (executedPlan ? executedPlan.rationale : (run.plan_id ? '历史方案，当前列表未载入' : '直接执行')));
        if (run.revision_id !== task.current_revision_id) add(row, 'p', '本轮属于旧要求，检查结果不覆盖当前任务版本。');
        if (run.problem) {
          const reasons = { authorization_required:'本步需要有效授权。', receipt_changed:'执行回执已变化，需要核对。',
            artifact_changed:'文件已变化，旧步骤结果不能直接复用。', receipt_unavailable:'执行回执不可用，需要核对。',
            reservation_reconciliation_required:'动作额度记录需要对账。', action_reconciliation_required:'动作结果尚未确定，需要先对账。',
            merge_conflict_unresolved:'合并的分支结果互相冲突，这条规则决定不了，需要人定。',
            merge_output_unreadable:'这条合并规则读不了被合并的分支结果，需要换规则或改合并对象。',
            condition_or_dependency_unresolved:'前置步骤或条件尚未满足。', requirements_uncovered:'已执行步骤尚未覆盖全部要求。',
            response_truncated:'本次模型响应触及输出上限，尚未形成完整结果。',
            step_execution_error:'本步执行遇到问题，需要核对。' };
          add(row, 'p', reasons[run.problem.code] || '本轮遇到问题，需要核对执行记录。');
          if (run.problem.business_decision) {
            const decision = run.problem.business_decision;
            add(row, 'p', '需要确认业务口径：' + decision.question);
            add(row, 'p', '来源：' + decision.path + '，记录 ' + decision.record_number + '，SHA256 ' + decision.digest);
            add(row, 'p', '确认口径并修订委托或资料后再开始新运行；增加授权或直接接续不会解决此问题。');
          }
        }
        if (run.plan_id) {
          button(row, '查看步骤', () => showSteps(run));
          button(row, '查看监督记录', () => showSupervision(run.run_id));
          if (!['stopped', 'failed'].includes(run.status)) button(row, '监督并判断下一步', () => supervise(run));
          if (['running', 'waiting_decision', 'recovering'].includes(run.status) && !(run.problem && run.problem.business_decision)) {
            button(row, '检查并接续', () => resume(run));
          }
        }
        if (run.status === 'ended') {
          button(row, '检查产物', () => prepareDelivery(run.run_id));
          button(row, '查看交付', () => showDeliveries(run.run_id));
          if (run.revision_id === task.current_revision_id && (revision.required_checks || []).some(item => item.criterion.kind === 'semantic_review')) {
            button(row, '独立语义评审', () => showReviews(run.run_id));
          }
          if ((revision.required_checks || []).some(item => item.criterion.kind === 'isolated_project_check')) {
            button(row, '独立代码检查', () => showCodeChecks(run.run_id));
          }
        }
        if (run.status === 'queued') button(row, '执行此轮', () => execute(run.run_id));
        if (['queued', 'running', 'waiting_decision', 'recovering'].includes(run.status)) button(row, '停止', async () => {
          try { await ApClient.stopTaskRun(run.run_id); await select(id); } catch (error) { notice(error.message); }
        });
      }
    } catch (error) { notice(error.message); }
  }
  async function resumeRepairCycle(cycle) {
    if (busy || !selected) return;
    const token = generation, taskId = selected.task_id;
    const body = {expected_version:cycle.version};
    const signature = cycle.cycle_id + ':' + cycle.version;
    if (!repairResumeAttempts.has(signature)) repairResumeAttempts.set(signature, key());
    busy = true;
    try {
      if (!['task_has_unfinished_work','verification_unavailable'].includes(cycle.reason_code)) {
        const run = await ApClient.getTaskRun(cycle.current_run_id);
        if (token !== generation) return;
        if (run.status !== 'ended') {
          const grant = byId('task-authorization').value;
          if (!grant) throw new Error('请选择明确补充的工具授权；不会自动选择其他授权。');
          const runKey = signature + ':' + run.version + ':' + grant;
          if (!resumeAttempts.has(runKey)) resumeAttempts.set(runKey, key());
          await ApClient.resumeTaskRun(run.run_id, {client_request_id:resumeAttempts.get(runKey), expected_version:run.version, preauth_id:grant});
          if (token !== generation) return;
        }
      }
      await ApClient.resumeRepairCycle(cycle.cycle_id, {...body, client_request_id:repairResumeAttempts.get(signature)});
      repairResumeAttempts.delete(signature);
      if (token === generation) {
        await select(taskId);
        notice('已按实际处理结果接续原修复周期；轮次和预算保持，后续仍须复验。');
      }
    } catch (error) { if (token === generation) notice(error.message + '；请核对原运行或未完成规划记录。'); }
    finally {
      busy = false;
      byId('task-plan').disabled = !selected;
      byId('task-run').disabled = !selected || !selected.project_id;
    }
  }
  function renderPlan() {
    const box = byId('task-plan-summary'); box.replaceChildren();
    const plan = availablePlans.find(item => item.plan_id === byId('task-plan-picker').value);
    if (!plan) return;
    add(box, 'h4', '所选方案与执行步骤');
    add(box, 'p', plan.rationale);
    if (plan.repair) {
      add(box, 'p', '修复原因假设：' + plan.repair.cause_hypothesis);
      add(box, 'p', '拟采取的变化：' + plan.repair.strategy_change);
      add(box, 'p', '基于已保存的失败检查拟订，执行后仍需按原任务方法复验。');
    }
    add(box, 'p', '方案经过结构检查，质量与费用估计仍需事实验证；方案本身不授予执行权限。');
    for (const option of plan.options || []) {
      add(box, 'p', (option.id === plan.selected_option_id ? '已选择：' : '备选：') + option.approach);
      if (option.risks.length) add(box, 'p', '风险：' + option.risks.join('；'));
      if (option.assumptions.length) add(box, 'p', '假设：' + option.assumptions.join('；'));
      add(box, 'p', '验证：' + option.verification_method + '；回退：' + option.fallback);
      add(box, 'p', option.estimated_cost_cny ? '模型估计费用范围：￥' + option.estimated_cost_cny.lower + '–' + option.estimated_cost_cny.upper + '，并非实际账单。' : '费用尚无可靠估计。');
    }
    for (const step of plan.steps) {
      const dependencies = step.depends_on.map(id => plan.steps.find(item => item.id === id).objective);
      add(box, 'p', step.objective + (dependencies.length ? '；前置：' + dependencies.join('、') : '') + (step.condition ? '；需在执行时核对条件' : ''));
      if (['write_file', 'read_file'].includes(step.capability) && step.inputs.path) {
        const binding = step.inputs.path;
        add(box, 'p', (step.capability === 'write_file' ? '写入文件：' : '读取文件：') + (binding.kind === 'literal' ? String(binding.value) : '执行时由前置步骤的实际输出确定'));
      }
    }
  }
  async function plan(repairDeliveryId = null) {
    if (busy || !selected) return;
    const grant = byId('task-authorization').value;
    if (!grant) { notice('请先选择包含模型调用权限的已有授权。'); return; }
    const task = selected, token = generation;
    const body = { expected_revision_id: task.current_revision_id, preauth_id: grant, model_key: null, dry: byId('task-dry').checked };
    if (byId('task-proposal-recovery').checked) body.proposal_recovery = 'one_correction';
    if (typeof repairDeliveryId === 'string') body.repair_delivery_id = repairDeliveryId;
    const signature = task.task_id + JSON.stringify(body);
    if (!planningAttempts.has(signature)) planningAttempts.set(signature, key());
    busy = true; byId('task-plan').disabled = true; byId('task-run').disabled = true;
    try {
      notice('正在按授权拟订方案。连接中断时请查询本任务的规划记录，不要重复新建。');
      const ticket = await ApClient.createPlanningJob(task.task_id, { ...body, client_request_id: planningAttempts.get(signature) });
      const job = await ApClient.getPlanningJob(ticket.job_id);
      if (job.plan_id) preferredPlans.set(task.task_id, job.plan_id);
      planningAttempts.delete(signature);
      if (token === generation) {
        await select(task.task_id);
        notice(job.status === 'proposed' ? '方案已保存并选中，尚未执行。' : '规划状态已保存，请查看记录。');
      }
    } catch (error) { if (token === generation) notice(error.message + '；请查询已保存的规划记录。'); }
    finally {
      busy = false; byId('task-plan').disabled = !selected; byId('task-run').disabled = !selected || !selected.project_id;
    }
  }
  async function showSteps(run) {
    const token = generation;
    const panelToken = ++deliveryGeneration;
    try {
      const [steps, plan] = await Promise.all([ApClient.getTaskRunSteps(run.run_id), ApClient.getTaskPlan(run.plan_id)]);
      if (token !== generation || panelToken !== deliveryGeneration) return;
      const box = byId('task-delivery-area'); box.replaceChildren();
      add(box, 'h4', '已保存的步骤进度');
      add(box, 'p', '步骤执行结果与最终交付验收分别记录。');
      if (!steps.length) add(box, 'p', '尚无已开始的步骤。');
      const labels = { running:'执行中或等待恢复核对', succeeded:'执行结果已记录', skipped:'条件不成立，已跳过', blocked:'本步受阻' };
      for (const step of steps) {
        const definition = plan.steps.find(item => item.id === step.step_id);
        add(box, 'p', (definition ? definition.objective : '待核对步骤') + '：' + (labels[step.status] || '待核对') + (step.reused ? '；已复用原执行回执' : ''));
      }
    } catch (error) { if (token === generation) notice(error.message); }
  }
  async function showSupervision(runId) {
    const token = generation;
    const panelToken = ++deliveryGeneration;
    try {
      const [record, verification] = await Promise.all([
        ApClient.getTaskRunSupervision(runId), ApClient.getAutomaticVerification(runId)
      ]);
      if (token !== generation || panelToken !== deliveryGeneration) return;
      const box = byId('task-delivery-area'); box.replaceChildren();
      add(box, 'h4', '最近监督决定');
      if (!record) add(box, 'p', '尚无监督记录。');
      if (record) {
      const decisions = { start:'启动已配置、已授权的运行', resume:'从原执行记录安全接续', wait:'继续等待',
        reconcile:'先核对已发生的动作', replan:'需要重新规划', verify:'执行结束，转入独立验证',
        needs_decision:'暂停自动尝试，等待决定', stopped:'停止后续执行', unsupported:'当前执行器尚不支持自动监督' };
      const reasons = { no_progress_limit:'多次尝试没有出现新结果，已停止自动重试。',
        automatic_attempt_limit:'已达到自动尝试次数上限。', execution_lease_active:'原执行者仍在有效执行时间内。',
        action_reconciliation_required:'动作结果或额度尚未核对，不能重复提交。',
        requirements_changed:'任务要求已变化，旧运行不能直接继续。', authorization_unavailable:'原授权不可用，需要明确有效授权。',
        authorization_required:'本步需要明确有效授权。', task_budget_exhausted:'任务预算不可用或已用尽。',
        execution_ended_requires_verification:'执行结束不等于交付已经验证。', explicit_execution_required:'尚未明确配置本轮执行，请先按授权执行。',
        predefined_checks_recorded:'已按任务版本预定方法记录实际检查结果。', verification_failed:'预定检查发现错误，需要修复并复验。',
        independent_verification_required:'仍有待核实或过期证据，需要独立核验。', verification_methods_missing:'任务版本未预定检查方法，尚未自动核验。' };
      add(box, 'p', '当时的决定：' + (decisions[record.decision] || '待核对'));
      if (reasons[record.reason_code]) add(box, 'p', reasons[record.reason_code]);
      add(box, 'p', '当时累计自动尝试 ' + record.automatic_attempts + ' 次，其中在相同执行结果下尝试 ' + record.same_signal_attempts + ' 次。');
      add(box, 'p', '这是监督决定的记录，当前执行与交付结果见上方运行和交付记录。');
      }
      add(box, 'h4', '自动预定检查');
      if (!verification) { add(box, 'p', '尚无自动检查结果。'); return; }
      if (verification.status === 'recorded') {
        const labels = { passed:'预定检查通过', failed:'预定检查未通过', unknown:'仍待核实', stale:'证据已过期' };
        add(box, 'p', labels[verification.verdict] || '待核对');
        add(box, 'p', '结果仅覆盖该任务版本预定的方法；实际产物变更后需要复验，人的接受另行记录。');
        button(box, '打开自动检查交付', async () => {
          try {
            const delivery = await ApClient.getTaskDelivery(verification.delivery_id);
            if (token === generation && panelToken === deliveryGeneration) await renderDelivery(delivery);
          } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
        });
      } else if (verification.status === 'not_configured') {
        add(box, 'p', '该任务版本未预定检查方法，没有自动生成通过结论。');
      } else {
        const reasons = { action_reconciliation_required:'执行动作仍需对账。', receipt_unavailable:'执行回执不可用。',
          receipt_changed:'执行回执已变化。', receipt_invalid:'执行回执无法核实。', reservation_reconciliation_required:'额度结算仍需对账。',
          control_unavailable:'控制记录暂不可用。', file_path_denied:'产物位置受保护，不能读取。', artifact_unavailable:'产物不可用。',
          project_unavailable:'登记项目不可用。', project_workspace_changed:'登记项目位置已变化。',
          project_directory_unavailable:'登记项目的目录用不了（可能已经被删掉或者改名了），需要重新选一个目录。',
          requirements_changed:'原运行对应的任务要求已变化。', stop_requested:'已要求停止。' };
        add(box, 'p', '自动检查受阻：' + (reasons[verification.reason_code] || '需要核对原执行记录。'));
      }
    } catch (error) { if (token === generation) notice(error.message); }
  }
  async function supervise(run) {
    if (busy || !selected) return;
    const token = generation, taskId = selected.task_id;
    const signature = run.run_id + ':' + run.version + ':' + selected.current_revision_id;
    if (!supervisionAttempts.has(signature)) supervisionAttempts.set(signature, key());
    busy = true;
    try {
      notice('正在依据本轮原执行授权核对进展；不会从授权下拉框另选更宽权限。');
      await ApClient.superviseTaskRun(run.run_id, { client_request_id: supervisionAttempts.get(signature) });
      supervisionAttempts.delete(signature);
      if (token === generation) {
        await select(taskId);
        if (selected && selected.task_id === taskId) {
          await showSupervision(run.run_id);
          notice('监督记录已更新；实际执行与交付结果见本轮记录。');
        }
      }
    } catch (error) { if (token === generation) notice(error.message); }
    finally { busy = false; byId('task-plan').disabled = !selected; byId('task-run').disabled = !selected || !selected.project_id; }
  }
  async function resume(run) {
    if (busy || !selected) return;
    const token = generation, taskId = selected.task_id;
    const grant = byId('task-authorization').value || null;
    const signature = run.run_id + ':' + run.version + ':' + (grant || 'original');
    if (!resumeAttempts.has(signature)) resumeAttempts.set(signature, key());
    busy = true;
    try {
      notice('正在核对原执行记录并尝试接续；仍在执行或结果未知的动作不会重复派发。');
      await ApClient.resumeTaskRun(run.run_id, { client_request_id: resumeAttempts.get(signature), expected_version: run.version, preauth_id: grant });
      if (token === generation) {
        await select(taskId);
        notice('接续请求已记录，请查看本轮实际状态及步骤。');
      }
    } catch (error) { if (token === generation) notice(error.message); }
    finally { busy = false; byId('task-plan').disabled = !selected; byId('task-run').disabled = !selected || !selected.project_id; }
  }
  function prepareDelivery(runId) {
    const token = generation;
    const panelToken = ++deliveryGeneration;
    const box = byId('task-delivery-area'); box.replaceChildren();
    add(box, 'h4', '逐项检查实际产物');
    add(box, 'p', '检查配置需要忠实对应原要求。基础检查通过不等于所有语义要求均已满足。');
    if ((currentRevision.required_checks || []).length) {
      add(box, 'p', '按这份任务版本预定的对象和方法检查，不能在交付时改为更容易通过的条件。');
      const groups = new Map();
      for (const item of currentRevision.required_checks) {
        add(box, 'p', describeCheck(item));
        if (!groups.has(item.path)) groups.set(item.path, {path:item.path, criteria:[]});
        groups.get(item.path).criteria.push(item.criterion);
      }
      const specs = Array.from(groups.values());
      const submit = button(box, '按任务预定方法检查', async () => {
        try {
          const signature = runId + JSON.stringify(specs);
          if (!deliveryAttempt || deliveryAttempt.signature !== signature) deliveryAttempt = {signature, id:key()};
          submit.disabled = true;
          const delivery = await ApClient.createTaskDelivery(runId, {client_request_id:deliveryAttempt.id, specs});
          if (token !== generation || panelToken !== deliveryGeneration) return;
          deliveryAttempt = null;
          await renderDelivery(delivery);
        } catch (error) { if (token === generation) { notice(error.message); submit.disabled = false; } }
      });
      return;
    }
    const fields = currentRevision.criteria.map((text, index) => {
      const row = add(box, 'div', '');
      add(row, 'p', (index + 1) + '. ' + text);
      const pathLabel = add(row, 'label', '产物相对项目的路径 ');
      const path = add(pathLabel, 'input', ''); path.placeholder = '例如 report.csv';
      const kindLabel = add(row, 'label', ' 检查方式 ');
      const kind = add(kindLabel, 'select', '');
      [['text_contains','包含指定文本'], ['csv_rows','CSV数据行数'], ['csv_sum','CSV金额汇总']].forEach(([value, label]) => kind.add(new Option(label, value)));
      const expectedLabel = add(row, 'label', ' 预期文本或数值 ');
      const expected = add(expectedLabel, 'input', '');
      const columnLabel = add(row, 'label', ' 金额列名 ');
      const column = add(columnLabel, 'input', ''); columnLabel.hidden = true;
      kind.onchange = () => { columnLabel.hidden = kind.value !== 'csv_sum'; };
      return { id: 'criterion-' + (index + 1), path, kind, expected, column };
    });
    const submit = button(box, '读取产物并检查', async () => {
      try {
        const groups = new Map();
        for (const field of fields) {
          const path = field.path.value.trim(), value = field.expected.value;
          if (!path || !value.trim()) throw new Error('每项均需填写路径和预期。');
          let criterion = { id: field.id, kind: field.kind.value };
          if (field.kind.value === 'text_contains') criterion.text = value;
          if (field.kind.value === 'csv_rows') {
            const count = Number(value);
            if (!Number.isSafeInteger(count) || count < 0) throw new Error('行数须为非负整数。');
            criterion.expected = count;
          }
          if (field.kind.value === 'csv_sum') {
            if (!field.column.value.trim()) throw new Error('请填写金额列名。');
            criterion.expected = value; criterion.column = field.column.value.trim();
          }
          if (!groups.has(path)) groups.set(path, { path, criteria: [] });
          groups.get(path).criteria.push(criterion);
        }
        const specs = Array.from(groups.values()), signature = runId + JSON.stringify(specs);
        if (!deliveryAttempt || deliveryAttempt.signature !== signature) deliveryAttempt = { signature, id: key() };
        submit.disabled = true;
        const delivery = await ApClient.createTaskDelivery(runId, { client_request_id: deliveryAttempt.id, specs });
        if (token !== generation || panelToken !== deliveryGeneration) return;
        deliveryAttempt = null;
        await renderDelivery(delivery);
      } catch (error) { notice(error.message); submit.disabled = false; }
    });
  }
  async function showDeliveries(runId) {
    const token = generation;
    const panelToken = ++deliveryGeneration;
    try {
      const deliveries = await ApClient.listTaskDeliveries(runId);
      if (token !== generation || panelToken !== deliveryGeneration) return;
      const box = byId('task-delivery-area'); box.replaceChildren();
      add(box, 'h4', '已保存的交付');
      if (!deliveries.length) add(box, 'p', '尚无交付，请先检查产物。');
      for (const delivery of deliveries) {
        button(box, delivery.artifacts.map(a => a.path).join('、') + ' · ' + delivery.checks.length + ' 项检查', () => renderDelivery(delivery).catch(error => notice(error.message)));
      }
    } catch (error) { notice(error.message); }
  }
  function reviewDetails(box, job, result = job.result) {
    const labels = { passed:'通过', failed:'未通过', unknown:'待核实' };
    add(box, 'p', '评审产物：' + job.inputs.artifact.path + '；版本：' + job.inputs.artifact.digest.slice(0, 12));
    add(box, 'p', '本结论只评价给定材料的这一版本，不证明外部来源真实，不替代代码行为测试。');
    if (!result) {
      add(box, 'p', '尚无可采用的独立评审结论。');
      return;
    }
    for (const item of result.items) {
      const index = Number(item.rubric_id.replace('rubric-', '')) - 1;
      add(box, 'p', (job.inputs.method.rubric[index] || item.rubric_id) + '：' + labels[item.verdict]);
      add(box, 'p', item.reason);
      for (const citation of item.citations) {
        const source = job.inputs.sources.find(value => 'source:' + value.source_id === citation.document_id);
        add(box, 'p', citation.document_id === 'artifact' ? '产物原文：' : '所给资料摘录：' + (source ? source.location : citation.document_id));
        add(box, 'pre', citation.quote);
      }
      for (const uncertainty of item.uncertainties) add(box, 'p', '尚不确定：' + uncertainty);
    }
  }
  async function showReviewEvidence(reference) {
    const token = generation, panelToken = ++deliveryGeneration;
    try {
      const job = await ApClient.getReviewJob(reference.job_id);
      if (token !== generation || panelToken !== deliveryGeneration) return;
      if (job.input_manifest_digest !== reference.input_manifest_digest || job.material_digest !== reference.material_digest) {
        throw new Error('该交付引用的评审材料版本不匹配，不能采用当前记录代替。');
      }
      const attempt = job.attempts.find(item => item.attempt_id === reference.attempt_id);
      if (!attempt || attempt.dispatch_state !== 'response_received' || !attempt.response_text) {
        throw new Error('该交付引用的原评审响应不可用，不能用最新评审代替。');
      }
      const historical = JSON.parse(attempt.response_text);
      if (!Array.isArray(historical.items)) throw new Error('原评审响应结构无法核对。');
      const box = byId('task-delivery-area'); box.replaceChildren();
      add(box, 'h4', '这项检查采用的独立评审');
      add(box, 'p', '交付采用的是第 ' + attempt.sequence + ' 次评审；后续评审不会改写这份依据。');
      reviewDetails(box, job, historical);
      button(box, '查看该任务版本评审记录', () => showReviews(job.run_id));
    } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
  }
  async function showAutomations() {
    if (!selected) return;
    const token = generation, panelToken = ++deliveryGeneration, task = selected;
    try {
      const [configs, catalog] = await Promise.all([ApClient.listReviewAutomations(task.task_id), ApClient.models()]);
      if (token !== generation || panelToken !== deliveryGeneration) return;
      const box = byId('task-delivery-area'); box.replaceChildren();
      add(box, 'h4', '任务自动评审');
      add(box, 'p', '一次明确配置后，已启动的监督进程可对新产物继续评审，并接回原修复流程。保存不调用模型，也不会替你接受交付。');
      const methods = (currentRevision.required_checks || []).filter(item => item.criterion.kind === 'semantic_review');
      const choices = methods.map(item => {
        const label = add(box, 'label', currentRevision.criteria[Number(item.criterion.id.replace('criterion-', '')) - 1]);
        const input = add(label, 'input', ''); input.type = 'checkbox'; input.checked = true;
        return {id:item.criterion.id,input};
      });
      const label = add(box, 'label', '明确选择评审模型 '), picker = add(label, 'select', '');
      picker.add(new Option('请选择，不使用默认模型', ''));
      for (const provider of catalog.providers || []) for (const model of provider.models || []) {
        picker.add(new Option((model.label || model.model || model.key) + ' · ' + provider.label, model.key));
      }
      const capLabel = add(box, 'label', '累计调用上限（1–20） '), cap = add(capLabel, 'input', '');
      cap.type = 'number'; cap.min = '1'; cap.max = '20'; cap.step = '1'; cap.placeholder = '请明确填写';
      add(box, 'p', '使用上方所选授权与演练模式。累计上限跨运行、产物和恢复保留；模型费用另受任务预算约束。');
      button(box, '保存任务自动评审配置', async () => {
        const ids = choices.filter(item => item.input.checked).map(item => item.id);
        const grant = byId('task-authorization').value, amount = Number(cap.value);
        if (!ids.length || !picker.value || !grant || !cap.value || !Number.isInteger(amount) || amount < 1 || amount > 20) {
          notice('请选择验收项、模型及授权，并明确填写1至20的累计调用上限。'); return;
        }
        const body = {expected_revision_id:task.current_revision_id,criterion_ids:ids,model_key:picker.value,
          preauth_id:grant,dry:byId('task-dry').checked,max_model_calls:amount};
        const signature = task.task_id + JSON.stringify(body);
        if (!automationAttempts.has(signature)) automationAttempts.set(signature,key());
        try {
          await ApClient.createReviewAutomation(task.task_id,{...body,client_request_id:automationAttempts.get(signature)});
          automationAttempts.delete(signature);
          if (token === generation && panelToken === deliveryGeneration) { await showAutomations(); notice('配置已保存，未发起模型调用。'); }
        } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
      });
      for (const config of configs) {
        const row = add(box, 'div', ({active:'自动评审已配置',needs_decision:'自动评审需要决定',stopped:'自动评审已停止'})[config.status]);
        add(row, 'p', (config.dry ? '离线演练' : '真实评审') + ' · 累计上限 ' + config.max_model_calls + ' 次 · 已关联 ' + config.owned_job_ids.length + ' 份评审记录。');
        const reasons = {configured:'等待产物',execution_unfinished:'执行或规划尚未结束',execution_unavailable:'尚无已结束运行',
          verification_passed:'原方法复验通过，尚未替你接受',verification_failed:'原方法复验未通过',verification_unknown:'原方法复验仍未知',
          semantic_judgment_unknown:'评审无法确定，需要核对',review_inflight_or_unresolved:'原调用等待结果，不会重复派发',
          review_outcome_requires_reconciliation:'原调用超过等待时限或结果未知，需要对账，不会重新派发',
          invalid_response_recorded:'响应结构或引文未通过检查，将按剩余次数处理',stop_requested:'已阻止后续派发；在途事实保留',
          requirements_changed:'任务要求已变化',project_workspace_changed:'项目位置已变化',manual_review_requires_decision:'已有独立人工评审，需先核对',
          resumed_after_decision:'已记录新的明确授权，累计次数保留'};
        add(row, 'p', reasons[config.reason_code] || '当前需要核对原评审、授权或剩余额度，尚不能确认完成。');
        if (config.revision_id !== task.current_revision_id) { add(row,'p','属于旧任务要求。'); continue; }
        for (const jobId of config.owned_job_ids) button(row,'查看关联评审材料和依据',async () => {
          try { const job = await ApClient.getReviewJob(jobId); if (token === generation) await showReviews(job.run_id); }
          catch(error) { if (token === generation) notice(error.message); }
        });
        if (config.status === 'active') button(row, '按已保存配置推进一次（可能调用模型）', async () => {
          try { await ApClient.advanceReviewAutomation(config.automation_id); if (token === generation) await showAutomations(); }
          catch(error) { if (token === generation) notice(error.message); }
        });
        if (config.status === 'needs_decision') button(row, '按所选授权申请接续（不重置次数）', async () => {
          const grant = byId('task-authorization').value;
          if (!grant) { notice('请明确选择接续使用的授权。'); return; }
          const signature = config.automation_id+':'+config.version+':'+grant;
          if (!automationResumeAttempts.has(signature)) automationResumeAttempts.set(signature,key());
          try { await ApClient.resumeReviewAutomation(config.automation_id,{client_request_id:automationResumeAttempts.get(signature),
            expected_version:config.version,preauth_id:grant}); if (token === generation) await showAutomations(); }
          catch(error) { if (token === generation) notice(error.message); }
        });
        if (config.status !== 'stopped') button(row, '停止此任务自动评审', async () => {
          try { await ApClient.stopReviewAutomation(config.automation_id); if (token === generation) await showAutomations(); }
          catch(error) { if (token === generation) notice(error.message); }
        });
      }
      button(box,'刷新配置（不调用模型）',() => showAutomations());
    } catch(error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
  }
  function codeCheckDetails(box, job) {
    const status = {queued:'已保存，尚未运行', running:'检查执行中', checked:'实际检查已记录', unknown:'结果待核对', canceled:'已确认停止'};
    const verdict = {passed:'通过', failed:'未通过', unknown:'待核实'};
    add(box, 'p', status[job.status] || '待核对');
    add(box, 'p', '材料版本：' + job.input_manifest_digest.slice(0, 12));
    if (job.cancel_requested && job.status === 'unknown') add(box, 'p', '停止已请求；尚无执行器清理确认，不能当作已取消。');
    if (job.cancel_requested && job.status === 'checked') add(box, 'p', '停止请求未撤回已经完成的检查；下面保留实际结果。');
    const reasons = {isolated_runner_unavailable:'当前检查环境不可用，未运行代码。',
      isolated_check_not_dispatched:'未派发检查，请核对授权与任务版本。',
      isolated_dispatch_unresolved:'执行结果尚未确认，不会重新派发。',
      material_changed_after_dispatch:'材料已变化，本次结果不能验证当前版本。',
      reservation_reconciliation_required:'检查授权记录需核对，结果尚不能采用。'};
    if (reasons[job.detail]) add(box, 'p', reasons[job.detail]);
    if (!job.result) return;
    add(box, 'p', '检查结果：' + verdict[job.result.verdict] + '；实际 ' + job.result.tests_run + ' 项，未通过 ' + job.result.failed_count + ' 项。');
    for (const item of job.result.observations) add(box, 'p', item.name + '：' + (item.passed ? '通过' : '未通过') + '；' + item.detail);
    const token = generation, panelToken = deliveryGeneration;
    button(box, '查看检查日志', async () => {
      try {
        const logs = await ApClient.getCodeCheckLogs(job.job_id);
        if (token !== generation || panelToken !== deliveryGeneration || !box.isConnected) return;
        if (logs.result_digest !== job.result.result_digest) throw new Error('日志不属于这次检查结果。');
        add(box, 'pre', logs.stdout + '\n' + logs.stderr);
      } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
    });
    if (job.result.screenshot_digest) button(box, '查看这次实际截图', async () => {
      let url = null;
      try {
        const blob = await ApClient.getCodeCheckScreenshot(job.job_id);
        if (token !== generation || panelToken !== deliveryGeneration || !box.isConnected) return;
        url = URL.createObjectURL(blob);
        const image = add(box, 'img', ''); image.alt = '这次材料版本的实际页面截图'; image.style.maxWidth = '100%';
        image.onload = image.onerror = () => URL.revokeObjectURL(url);
        image.src = url;
      } catch (error) {
        if (url) URL.revokeObjectURL(url);
        if (token === generation && panelToken === deliveryGeneration) notice(error.message);
      }
    });
  }
  async function showCodeCheckEvidence(reference) {
    const token = generation, panelToken = ++deliveryGeneration;
    try {
      const job = await ApClient.getCodeCheckJob(reference.job_id);
      if (token !== generation || panelToken !== deliveryGeneration) return;
      if (!job.result || job.result.result_digest !== reference.result_digest || job.input_manifest_digest !== reference.input_manifest_digest
          || job.profile + '@' + job.runner_digest !== reference.checker_version) throw new Error('原检查证据不可用，不能用其他结果替代。');
      const box = byId('task-delivery-area'); box.replaceChildren();
      add(box, 'h4', '这份交付采用的独立代码检查'); codeCheckDetails(box, job);
      button(box, '查看本轮检查记录', () => showCodeChecks(job.run_id));
    } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
  }
  async function showCodeChecks(runId) {
    if (!selected) return;
    const token = generation, panelToken = ++deliveryGeneration;
    try {
      const [jobs, run] = await Promise.all([ApClient.listCodeCheckJobs(runId), ApClient.getTaskRun(runId)]);
      if (token !== generation || panelToken !== deliveryGeneration) return;
      const box = byId('task-delivery-area'); box.replaceChildren(); add(box, 'h4', '独立代码检查');
      add(box, 'p', '保存配置不会执行；明确开始后按已保存的授权实际运行。检查结果与接受交付分别记录。');
      const methods = run.revision_id === selected.current_revision_id && run.status === 'ended'
        ? (currentRevision.required_checks || []).filter(item => item.criterion.kind === 'isolated_project_check') : [];
      for (const item of methods) {
        const label = currentRevision.criteria[Number(item.criterion.id.replace('criterion-', '')) - 1];
        button(box, '保存检查配置：' + label, async () => {
          const grant = byId('task-authorization').value;
          if (!grant) { notice('请先明确选择这次检查使用的已有授权。'); return; }
          const body = {expected_revision_id:run.revision_id, criterion_id:item.criterion.id, preauth_id:grant};
          const signature = runId + JSON.stringify(body);
          if (!codeCheckAttempts.has(signature)) codeCheckAttempts.set(signature, key());
          try {
            await ApClient.createCodeCheckJob(runId, {...body, client_request_id:codeCheckAttempts.get(signature)});
            if (token === generation && panelToken === deliveryGeneration) await showCodeChecks(runId);
          } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
        });
      }
      if (!jobs.length) add(box, 'p', '尚无已保存的代码检查。');
      for (const job of jobs) {
        const row = add(box, 'div', ''); codeCheckDetails(row, job);
        if (job.status === 'queued') button(row, '按已保存配置开始检查', () => advanceCodeCheck(job, runId));
        if (job.dispatch_claimed && ['running','unknown'].includes(job.status)) {
          button(row, '核对原检查结果（不会重新执行）', () => advanceCodeCheck(job, runId));
        }
        if (['queued','running','unknown'].includes(job.status) && !job.cancel_requested) button(row, '请求停止此检查', async () => {
          try {
            await ApClient.stopCodeCheckJob(job.job_id);
            if (token === generation && panelToken === deliveryGeneration) await showCodeChecks(runId);
          } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
        });
      }
      button(box, '刷新检查记录（不执行代码）', () => showCodeChecks(runId));
      button(box, '按原方法查看本轮交付', () => prepareDelivery(runId));
    } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
  }
  async function advanceCodeCheck(job, runId) {
    if (busy || !selected) return;
    const token = generation, panelToken = deliveryGeneration;
    busy = true;
    try {
      await ApClient.runCodeCheckJob(job.job_id);
      if (token === generation && panelToken === deliveryGeneration) {
        await showCodeChecks(runId); notice('原检查记录已更新；实际交付仍由你决定是否接受。');
      }
    } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message + '；请先核对原检查记录。'); }
    finally { busy = false; }
  }
  async function showReviews(runId) {
    const token = generation, panelToken = ++deliveryGeneration;
    try {
      const [jobs, catalog, run] = await Promise.all([ApClient.listReviewJobs(runId), ApClient.models(), ApClient.getTaskRun(runId)]);
      if (token !== generation || panelToken !== deliveryGeneration) return;
      const box = byId('task-delivery-area'); box.replaceChildren();
      add(box, 'h4', '按所给材料独立语义评审');
      add(box, 'p', '模型单独读取实际产物、原要求与指定资料。规则检查和你的接受另行记录；相同材料的已有评审不会因换运行而重新抽样。');
      const methods = selected && run.revision_id === selected.current_revision_id
        ? (currentRevision.required_checks || []).filter(item => item.criterion.kind === 'semantic_review') : [];
      if (methods.length && run.status === 'ended') {
        const methodLabel = add(box, 'label', '评审要求 '), method = add(methodLabel, 'select', '');
        for (const item of methods) {
          const index = Number(item.criterion.id.replace('criterion-', '')) - 1;
          method.add(new Option(currentRevision.criteria[index], item.criterion.id));
        }
        const label = add(box, 'label', ' 明确选择评审模型 '), picker = add(label, 'select', '');
        picker.add(new Option('请选择，不自动使用默认模型', ''));
        for (const provider of catalog.providers || []) for (const model of provider.models || []) {
          picker.add(new Option((model.label || model.model || model.key) + ' · ' + provider.label, model.key));
        }
        add(box, 'p', '使用上方明确选择的已有授权。保存不调用模型；开始评审才使用额度。离线演练只给待核实结论。');
        const submit = button(box, '保存评审配置', async () => {
          const grant = byId('task-authorization').value;
          if (!picker.value || !grant) { notice('请明确选择评审模型和包含模型调用权限的授权。'); return; }
          const body = {expected_revision_id:run.revision_id, criterion_id:method.value,
            model_key:picker.value, preauth_id:grant, dry:byId('task-dry').checked};
          const signature = runId + JSON.stringify(body);
          if (!reviewAttempts.has(signature)) reviewAttempts.set(signature, key());
          submit.disabled = true;
          try {
            await ApClient.createReviewJob(runId, {...body, client_request_id:reviewAttempts.get(signature)});
            reviewAttempts.delete(signature);
            if (token === generation && panelToken === deliveryGeneration) {
              await showReviews(runId);
              notice('评审记录已打开；保存动作没有发起新模型调用，相同材料可能复用原有记录。');
            }
          } catch (error) {
            if (token === generation && panelToken === deliveryGeneration) { notice(error.message); submit.disabled = false; }
          }
        });
      }
      if (!jobs.length) add(box, 'p', '该任务版本尚无评审记录。');
      for (const job of jobs) {
        const labels = {queued:'已保存，等待明确开始', running:'原模型调用已领取，等待结果，不会重复调用',
          reviewed:'评审结果已记录', unknown:'结果尚不能采用，需要核对', canceled:'已停止后续评审，在途事实仍保留'};
        const row = add(box, 'div', labels[job.status] || '待核对');
        add(row, 'p', '建立时间：' + new Date(job.created_at).toLocaleString() + (job.dry ? ' · 离线演练' : ''));
        if (job.run_id !== runId) add(row, 'p', '这是本任务版本原有运行的材料评审，原归属保留。');
        if (job.detail === 'response_truncated') add(row, 'p', '评审响应触及输出上限，结论仍待核实；用量及原响应保留，不会自动重试。');
        if (job.detail === 'invalid_review_proposal') add(row, 'p', '评审响应未满足判据或引用契约，结论尚不能采用；原响应和尝试记录已保留。');
        const charged = job.attempts.filter(item => item.dispatch_state !== 'not_dispatched').length;
        add(row, 'p', '可能消费的尝试 ' + charged + '/' + job.policy.max_attempts + '；明确未派发 ' + (job.attempts.length - charged) + ' 次。');
        const details = add(row, 'details', ''); add(details, 'summary', '查看这一版本的材料与逐项依据');
        reviewDetails(details, job);
        if (job.status === 'queued') button(row, '按已保存配置开始评审', () => advanceReview(job, runId, false));
        const last = job.attempts[job.attempts.length - 1];
        if (!job.automation_id && (job.status === 'unknown' || (job.status === 'reviewed' && job.verdict === 'unknown')) && last
            && ['not_dispatched','response_received'].includes(last.dispatch_state) && charged < job.policy.max_attempts) {
          button(row, '按所选授权再次评审（使用剩余次数）', () => advanceReview(job, runId, true));
        }
        if (['queued','running','unknown'].includes(job.status) || (job.status === 'reviewed' && job.verdict === 'unknown')) {
          button(row, '停止此评审', async () => {
            try {
              await ApClient.stopReviewJob(job.job_id);
              if (token === generation && panelToken === deliveryGeneration) await showReviews(runId);
            } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
          });
        }
      }
      button(box, '刷新评审记录（不调用模型）', () => showReviews(runId));
      button(box, '按原方法检查本轮产物', () => prepareDelivery(runId));
      button(box, '查看本轮交付', () => showDeliveries(runId));
    } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
  }
  async function advanceReview(job, runId, resume) {
    if (busy || !selected) return;
    const token = generation, panelToken = deliveryGeneration;
    const grant = resume ? byId('task-authorization').value : null;
    if (resume && !grant) { notice('请明确选择这次再次评审使用的授权。'); return; }
    busy = true; byId('task-plan').disabled = true; byId('task-run').disabled = true;
    try {
      if (resume) {
        const signature = job.job_id + ':' + job.version + ':' + grant;
        if (!reviewResumeAttempts.has(signature)) reviewResumeAttempts.set(signature, key());
        await ApClient.resumeReviewJob(job.job_id, {client_request_id:reviewResumeAttempts.get(signature),
          expected_version:job.version, preauth_id:grant});
      }
      if (token === generation && panelToken === deliveryGeneration) notice('正在使用已明确配置的模型与授权评审。连接中断后先查询原记录，不要重复新建；可停止后续发布。');
      await ApClient.runReviewJob(job.job_id);
      if (token === generation && panelToken === deliveryGeneration) {
        deliveryAttempt = null;
        await showReviews(runId);
        notice('原评审记录已更新，实际结论和交付分别查看；没有替你接受。');
      }
    } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
    finally { busy = false; byId('task-plan').disabled = !selected; byId('task-run').disabled = !selected || !selected.project_id; }
  }
  async function renderDelivery(delivery) {
    const token = generation;
    const panelToken = ++deliveryGeneration;
    const acceptance = await ApClient.getDeliveryAcceptance(delivery.delivery_id);
    if (token !== generation || panelToken !== deliveryGeneration) return;
    const box = byId('task-delivery-area'); box.replaceChildren();
    add(box, 'h4', '交付检查结果');
    add(box, 'p', '结论绑定当时的要求与产物版本。后续修改需要重新检查。');
    add(box, 'p', delivery.check_basis === 'revision_bound' ? '已按这份任务版本预定的方法检查；方法本身是否充分仍需独立评估。'
      : '本记录只检查调用时指定的内容；检查方法与完整任务目标的对应关系尚未独立确认。');
    const labels = { passed:'通过', failed:'未通过', unknown:'待核实', stale:'已过期' };
    for (const check of delivery.checks) {
      const index = Number(check.criterion_id.replace('criterion-', '')) - 1;
      add(box, 'p', (delivery.requirements[index] || check.criterion_id) + '：' + (labels[check.verdict] || check.verdict));
      const detail = check.detail === 'literal text check' ? '已按指定文本检查。'
        : check.detail.startsWith('independent review required: ') ? '独立评审尚未提供：' + check.detail.slice(29)
        : check.detail.startsWith('rows=') ? '实际数据行数：' + check.detail.slice(5)
        : check.detail.startsWith('sum=') ? '实际汇总金额：' + check.detail.slice(4) : check.detail;
      add(box, 'p', detail);
      for (const input of (check.input_artifacts || [])) add(box, 'p', '核对来源：' + input.path + ' · SHA256 ' + input.digest);
      if (check.code_evidence) button(box, '查看此项代码检查证据', () => showCodeCheckEvidence(check.code_evidence));
      if (check.semantic_evidence) {
        add(box, 'p', '此项采用独立模型对所给材料的判断；并非外部事实查证或代码执行测试。');
        button(box, '查看此项评审证据', () => showReviewEvidence(check.semantic_evidence));
      }
    }
    if (acceptance) {
      add(box, 'p', acceptance.decision === 'accepted' ? '你已接受这次交付。' : '你已接受这次交付的限制；原检查结论保留。');
      add(box, 'p', acceptance.note || '');
    } else {
      const passed = delivery.checks.every(c => c.verdict === 'passed');
      const noteLabel = add(box, 'label', '验收备注 '), note = add(noteLabel, 'input', '');
      button(box, passed ? '确认接受本次交付' : '接受已明确的限制', async () => {
        try {
          if (!passed && !note.value.trim()) throw new Error('请先说明你接受哪些限制。');
          await ApClient.acceptTaskDelivery(delivery.delivery_id, { expected_manifest: delivery.manifest_digest, accept_with_limits: !passed, note: note.value });
          if (token !== generation || panelToken !== deliveryGeneration) return;
          await renderDelivery(delivery);
        } catch (error) { notice(error.message); }
      });
    }
    if (selected && delivery.revision_id === selected.current_revision_id && delivery.check_basis === 'revision_bound'
        && delivery.checks.some(check => check.verdict === 'failed')) {
      button(box, '按失败证据拟订修复方案', () => plan(delivery.delivery_id));
      button(box, '配置有界自动修复', () => prepareRepairCycle(delivery));
    }
    button(box, '返回交付记录', () => showDeliveries(delivery.run_id));
  }
  async function prepareRepairCycle(delivery) {
    const token = generation, panelToken = ++deliveryGeneration;
    try {
      const catalog = await ApClient.models();
      if (token !== generation || panelToken !== deliveryGeneration) return;
      const box = byId('task-delivery-area'); box.replaceChildren();
      add(box, 'h4', '配置有界修复');
      add(box, 'p', '仅针对这次实际失败交付；原验收要求保持，次数上限由系统锁定。');
      add(box, 'p', '规划使用下面明确选择的模型和上方已有授权；文件执行沿用原运行授权，参数变化仍需授权有效。');
      const label = add(box, 'label', '固定修复模型 '), picker = add(label, 'select', '');
      picker.add(new Option('请选择模型，不自动使用默认模型', ''));
      for (const provider of catalog.providers || []) for (const model of provider.models || []) {
        picker.add(new Option((model.label || model.model || model.key) + ' · ' + provider.label, model.key));
      }
      add(box, 'p', '沿用上方离线演练选择。离线假模型只能验证入口，不证明真实诊断质量。保存后由已启动的监督程序持续推进，也可在修复记录中推进。');
      button(box, '保存并启用有界修复', async () => {
        const grant = byId('task-authorization').value;
        if (!picker.value || !grant) { notice('请选择固定模型及包含模型调用权限的已有授权。'); return; }
        const body = { model_key:picker.value, planning_preauth_id:grant, dry:byId('task-dry').checked };
        const signature = delivery.run_id + JSON.stringify(body);
        if (!repairAttempts.has(signature)) repairAttempts.set(signature, key());
        try {
          const ticket = await ApClient.createRepairCycle(delivery.run_id, {...body, client_request_id:repairAttempts.get(signature)});
          const cycle = await ApClient.getRepairCycle(ticket.cycle_id);
          repairAttempts.delete(signature);
          if (token !== generation || panelToken !== deliveryGeneration) return;
          const id = selected.task_id; await select(id);
          notice('已保存有界修复配置，最多 ' + cycle.policy.max_rounds + ' 轮；尚未因保存而调用模型或工具。');
        } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
      });
    } catch (error) { if (token === generation && panelToken === deliveryGeneration) notice(error.message); }
  }
  async function save() {
    if (busy) return;
    const raw = byId('task-request').value;
    const criteria = byId('task-criteria').value.split('\n').map(s => s.trim()).filter(Boolean);
    if (!raw.trim() || !criteria.length) { notice('请填写要求与至少一项验收要求。'); return; }
    const body = { title: byId('task-title').value.trim() || raw.trim().slice(0, 80), project_id: byId('task-project').value || null,
      spec: { request_text: raw, objective: raw, constraints: [], criteria } };
    const signature = JSON.stringify(body);
    if (!saveAttempt || saveAttempt.signature !== signature) saveAttempt = { signature, id: key() };
    busy = true; byId('task-save').disabled = true;
    try {
      const task = await ApClient.createTask({ ...body, client_request_id: saveAttempt.id });
      saveAttempt = null; await load(); await select(task.task_id); notice('委托已保存，尚未执行。');
    } catch (error) { notice(error.message); }
    finally { busy = false; byId('task-save').disabled = false; byId('task-plan').disabled = !selected; byId('task-run').disabled = !selected || !selected.project_id; }
  }
  async function execute(runId) {
    const grant = byId('task-authorization').value;
    if (!grant) { notice('请选择已有授权；没有授权不会执行。'); return; }
    try {
      notice('正在按授权执行。若连接中断，请刷新查询本轮状态，勿重复新建运行。');
      await ApClient.executeTaskRun(runId, { preauth_id: grant, dry: byId('task-dry').checked });
      await select(selected.task_id); notice('本轮状态已更新；尚未进行产物验收。');
    } catch (error) { notice(error.message + '；请刷新查询本轮状态。'); }
  }
  async function run() {
    if (!selected || busy) return;
    if (!byId('task-authorization').value) { notice('请先选择本次使用的授权。'); return; }
    busy = true; byId('task-run').disabled = true;
    const planId = byId('task-plan-picker').value || null;
    const signature = selected.task_id + ':' + selected.current_revision_id + ':' + (planId || 'direct');
    if (!runAttempt || runAttempt.signature !== signature) runAttempt = { signature, id: key() };
    try {
      const queued = await ApClient.queueTaskRun(selected.task_id, { client_request_id: runAttempt.id, revision_id: selected.current_revision_id, plan_id: planId });
      runAttempt = null;
      await execute(queued.run_id);
    } catch (error) { notice(error.message); }
    finally { busy = false; byId('task-plan').disabled = !selected; byId('task-run').disabled = !selected || !selected.project_id; }
  }
  async function showDelivery(id) {
    const token = generation, delivery = await ApClient.getTaskDelivery(id);
    if (token === generation) await renderDelivery(delivery);
  }
  return { load, more, save, run, plan, select, showDelivery };
})();
