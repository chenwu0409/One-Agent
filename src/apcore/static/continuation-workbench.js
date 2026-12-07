/* Thin task delegation controls. Scheduling, grants and completion stay on the server. */
const ContinuationWorkbench = (() => {
  let generation = 0, timer = null;
  const attempts = new Map();
  const el = (box, tag, text = '') => { const node = document.createElement(tag); node.textContent = text; box.append(node); return node; };
  const lines = value => [...new Set(value.split('\n').map(s => s.trim()).filter(Boolean))];
  const notice = text => { document.getElementById('task-notice').textContent = text; };
  const requestId = (operation, body) => {
    const signature = operation + JSON.stringify(body);
    if (!attempts.has(signature)) attempts.set(signature, crypto.randomUUID());
    return attempts.get(signature);
  };
  function button(box, text, action) {
    const control = el(box, 'button', text); control.type = 'button';
    control.onclick = async () => { control.disabled = true; try { await action(); } catch (error) { notice(error.message + '；请刷新查询原记录。'); } finally { control.disabled = false; } };
    return control;
  }
  function field(box, label, tag = 'input', value = '') {
    const wrapper = el(box, 'label', label + ' '), input = el(wrapper, tag);
    input.setAttribute('aria-label', label); input.value = value;
    if (tag === 'textarea') { input.rows = 2; input.style.width = '100%'; }
    return input;
  }
  function grantPicker(box, label, grants, optional = false) {
    const picker = field(box, label, 'select'); picker.add(new Option(optional ? '保留当前授权' : '明确选择已有授权', ''));
    for (const grant of grants.items || []) picker.add(new Option((grant.note || grant.source || '授权') + ' · ' + grant.scope.join(', '), grant.id));
    return picker;
  }
  function modelPicker(box, label, catalog) {
    const picker = field(box, label, 'select'); picker.add(new Option('明确选择模型', ''));
    for (const provider of catalog.providers || []) for (const model of provider.models || []) {
      picker.add(new Option((model.label || model.model || model.key) + ' · ' + provider.label, model.key));
    }
    return picker;
  }
  const reasons = {
    configured:'配置已保存，尚未启用。', enabled:'已启用，等待本地执行进程领取。', resumed_after_decision:'已记录你的决定，等待后台接续。',
    context_read_configured:'已准备读取明确披露的资料。', context_read_recorded:'实际资料读取已记录。', context_recorded:'已保存本次规划材料版本。',
    planning_configured:'已建立本次规划记录。', planning_observed:'已取得规划结果。', execution_configured:'已准备按方案执行。', execution_observed:'正在核对实际执行结果。',
    review_configured:'已准备独立语义评审。', review_observed:'正在核对独立评审结果。', code_check_configured:'已准备独立代码检查。', code_check_observed:'正在核对代码检查结果。',
    repair_configured:'原检查发现错误，已准备有界修复。', repair_observed:'正在沿原记录修复和复验。', repair_awaiting_verification:'等待修复产物的独立验证。',
    authorization_unavailable:'原授权不可用，需要明确补充授权。', authorization_required:'当前动作缺少可用授权。', review_authorization_unavailable:'独立评审授权不可用。',
    code_check_binding_unavailable:'代码检查授权或固定检查范围需要核对。', planning_context_stale:'资料版本已变化，不能直接沿旧材料继续。',
    planning_result_pending:'原规划请求结果尚未确认；不会重复调用。', code_check_reconciliation_required:'原代码检查结果待对账；补授权不会重发未知执行。',
    delivery_recorded:'已保存交付；逐项验证和你的接受见交付记录。', stop_requested:'已停止后续推进；已经发生和在途结果仍需核对。',
    requirements_changed:'任务要求已变化，旧版本停止后续派发。', no_progress_limit:'没有足够的新进展，已停止自动尝试。',
    automatic_attempt_limit:'已达到自动接续上限。', repair_attempt_limit:'已达到修复上限。', duplicate_policy_required:'订单数据存在需你决定的口径问题。'
  };
  async function operation(item, kind, extra, token) {
    const body = {expected_version:item.version, ...extra};
    body.client_request_id = requestId(kind + item.continuation_id, body);
    await ApClient[kind](item.continuation_id, body);
    if (token === generation) await TaskWorkbench.select(item.task_id);
  }
  async function resumeForm(row, item, token) {
    const grants = await ApClient.preauthList(); if (token !== generation) return;
    const box = el(row, 'div'); el(box, 'p', '仅提交已经解决的事项；服务器仍会核对原回执、范围、次数和未知结果。');
    const decision = field(box, '已解决事项或审批依据');
    const planning = grantPicker(box, '更换规划授权', grants, true), execution = grantPicker(box, '更换文件操作授权', grants, true);
    const review = item.policy.review ? grantPicker(box, '更换独立评审授权', grants, true) : null;
    const codes = (item.policy.code_checks || []).map(binding => ({criterion_id:binding.scope.criterion_id,
      picker:grantPicker(box, '更换代码检查授权：' + binding.scope.criterion_id, grants, true)}));
    button(box, '记录决定并申请接续', async () => {
      if (!decision.value.trim()) { notice('请填写已经解决的事项或审批依据。'); return; }
      const changes = {};
      if (planning.value) changes.planning_grant_ref = planning.value;
      if (execution.value) changes.execution_grant_ref = execution.value;
      if (review && review.value) changes.review_grant_ref = review.value;
      const replacements = codes.filter(item => item.picker.value).map(item => ({criterion_id:item.criterion_id, preauth_id:item.picker.value}));
      if (replacements.length) changes.code_grants = replacements;
      await operation(item, 'resumeTaskContinuation', {decision_ref:decision.value.trim(), grants:changes}, token);
    });
  }
  function renderExisting(box, task, configs, token) {
    box.replaceChildren(); el(box, 'h4', '自主委托记录');
    for (const item of configs) {
      const row = el(box, 'section');
      const state = {active:item.enabled ? '已启用' : '尚未启用', needs_decision:'等待你决定', stopped:'已停止后续推进', closed:'本次自动推进已结束'};
      el(row, 'p', state[item.disposition] + (item.policy.dry ? ' · 离线演练' : ''));
      el(row, 'p', reasons[item.reason_code] || '请核对原始任务和执行记录后处理。');
      if (item.lease_expires_at && new Date(item.lease_expires_at).getTime() > Date.now()) el(row, 'p', '执行进程正在处理本次委托。');
      el(row, 'p', '已登记资料读取 ' + (item.context_run_ids || []).length + ' 次、代码检查 ' + (item.code_check_job_ids || []).length + ' 项；次数不因刷新或补权清零。');
      const details = el(row, 'details'); el(details, 'summary', '原始边界与接续依据');
      el(details, 'p', '允许读取：' + (item.policy.read_paths.join('、') || '无') + '；允许写入：' + (item.policy.write_paths.join('、') || '无'));
      el(details, 'p', '原规划模型：' + item.policy.planning_model_key + '；规划最多 ' + item.policy.max_plan_generations + ' 次，检查最多 ' + item.policy.max_check_dispatches + ' 次，修复最多 ' + item.policy.max_repair_rounds + ' 轮。');
      el(details, 'p', '原因记录：' + item.reason_code + '；记录版本：' + item.version);
      for (const decision of item.resume_decisions || []) el(details, 'p', '已记录决定：' + decision.decision_ref + ' · ' + new Date(decision.created_at).toLocaleString());
      if (item.revision_id !== task.current_revision_id) { el(row, 'p', '属于旧任务要求，不能用来启动当前版本。'); continue; }
      if (item.disposition === 'active' && !item.enabled) button(row, '启用本次自主委托', () => operation(item, 'enableTaskContinuation', {}, token));
      if (item.disposition === 'needs_decision') button(row, '核对后申请接续', () => resumeForm(row, item, token));
      if (!['closed','stopped'].includes(item.disposition)) button(row, '停止本次自主委托', () => operation(item, 'stopTaskContinuation', {}, token));
      if (item.delivery_id) button(row, '查看交付与逐项验证', () => TaskWorkbench.showDelivery(item.delivery_id));
    }
  }
  async function show(task, revision, configs) {
    const token = ++generation; clearTimeout(timer);
    const box = document.getElementById('task-continuation'); box.replaceChildren();
    el(box, 'h4', '委托后自主推进');
    el(box, 'p', '一次明确边界并启用后，由已运行的本地执行进程衔接规划、执行、独立检查和有限修复。保存与刷新不执行，关闭页面不会停止委托。');
    const current = configs.filter(item => item.revision_id === task.current_revision_id);
    const records = el(box, 'div'); renderExisting(records, task, configs, token);
    button(box, '刷新自主委托状态（不执行）', () => TaskWorkbench.select(task.task_id));
    if (current.some(item => item.enabled && item.disposition === 'active')) {
      timer = setTimeout(async () => {
        try {
          const latest = await ApClient.listTaskContinuations(task.task_id); if (token !== generation) return;
          if (latest.some(item => current.some(previous => previous.continuation_id === item.continuation_id && previous.disposition === 'active') && ['closed','needs_decision','stopped'].includes(item.disposition))) await TaskWorkbench.select(task.task_id);
          else await show(task, revision, latest);
        } catch (error) { if (token === generation) notice(error.message + '；本地委托状态请刷新查询。'); }
      }, 2000);
    }
    if (current.length || !task.project_id) {
      if (!task.project_id) el(box, 'p', '请先绑定项目，才能明确文件边界。');
      return;
    }
    const [catalog, grants] = await Promise.all([ApClient.models(), ApClient.preauthList()]); if (token !== generation) return;
    const form = el(box, 'div'), model = modelPicker(form, '规划模型', catalog);
    const planning = grantPicker(form, '规划使用的授权', grants), execution = grantPicker(form, '文件操作使用的授权', grants);
    const writes = field(form, '允许写入的文件（每行一个）', 'textarea', (revision.required_checks || []).map(item => item.path).join('\n'));
    const reads = field(form, '其他允许读取的文件（每行一个）', 'textarea');
    const context = field(form, '允许发给规划模型的参考文本（每行一个）', 'textarea');
    el(form, 'p', '参考文本会按授权读取片段；统计只发结构化汇总。两类合计最多两份来源，原CSV不会整份发给模型。');
    const csv = (revision.required_checks || []).filter(item => item.criterion.kind === 'csv_sales_summary').map(item => {
      const label = el(form, 'label', '允许将 ' + item.criterion.source_path + ' 按任务既定口径统计后提供给规划模型 '), input = el(label, 'input');
      input.type = 'checkbox'; input.setAttribute('aria-label', '披露统计：' + item.criterion.source_path);
      return {method:item.criterion, input};
    });
    const semantic = (revision.required_checks || []).some(item => item.criterion.kind === 'semantic_review');
    const reviewModel = semantic ? modelPicker(form, '独立评审模型', catalog) : null;
    const reviewGrant = semantic ? grantPicker(form, '独立评审使用的授权', grants) : null;
    const codes = [];
    for (const req of (revision.required_checks || []).filter(item => item.criterion.kind === 'isolated_project_check')) {
      const preview = await ApClient.getCheckDispatchScope(task.task_id, req.criterion.id); if (token !== generation) return;
      const details = el(form, 'details'); el(details, 'summary', '代码检查固定范围：' + req.path); el(details, 'pre', preview.authorization_scope);
      codes.push({scope:preview.scope, picker:grantPicker(form, '代码检查授权：' + req.path, grants)});
    }
    el(form, 'p', '本次边界：规划最多3次、独立检查合计最多6次、修复最多2轮；语义评审或每项代码检查最多3次，仍受原授权和任务预算限制。');
    el(form, 'p', '当前任务提供的资料：' + ((revision.source_refs || []).map(item => item.source_id + ' · ' + item.location).join('；') || '无额外资料摘录') + '。保存配置即确认将这些资料及上述明确片段/统计提供给所选模型。');
    button(form, '保存自主委托配置（暂不执行）', async () => {
      const selectedCsv = csv.filter(item => item.input.checked).map(item => item.method), paths = lines(context.value), writePaths = lines(writes.value);
      if (!model.value || !planning.value || !execution.value || (semantic && (!reviewModel.value || !reviewGrant.value)) || codes.some(item => !item.picker.value)) { notice('请明确选择模型及各阶段已有授权。'); return; }
      if (paths.length + selectedCsv.length > 2) { notice('参考文本与统计合计最多两份来源。'); return; }
      const readPaths = [...new Set([...lines(reads.value), ...paths, ...selectedCsv.map(item => item.source_path)])];
      const capabilities = [...(readPaths.length ? ['read_file@v1','read_file_chunk@v1'] : []), ...(writePaths.length ? ['write_file@v1'] : []), ...(selectedCsv.length ? ['summarize_sales_csv@v1'] : [])];
      if (!capabilities.length) { notice('请明确至少一项文件读取或写入边界。'); return; }
      const policy = {planning_model_key:model.value, planning_grant_ref:planning.value, execution_grant_ref:execution.value,
        allowed_capabilities:capabilities, read_paths:readPaths, write_paths:writePaths, source_ids:(revision.source_refs || []).map(item => item.source_id),
        dry:document.getElementById('task-dry').checked, max_context_rounds:2, max_plan_generations:3, max_check_dispatches:6, max_repair_rounds:2};
      if (paths.length) policy.context_paths = paths;
      if (selectedCsv.length) policy.csv_context_criterion_ids = selectedCsv.map(item => item.id);
      if (semantic) policy.review = {model_key:reviewModel.value, preauth_id:reviewGrant.value, max_model_calls:3};
      if (codes.length) policy.code_checks = codes.map(item => ({scope:item.scope, preauth_id:item.picker.value, max_dispatches:3}));
      const body = {expected_revision_id:task.current_revision_id, policy}; body.client_request_id = requestId('create:' + task.task_id, body);
      await ApClient.createTaskContinuation(task.task_id, body);
      if (token === generation) { await TaskWorkbench.select(task.task_id); notice('配置已保存；尚未启用或调用模型。'); }
    });
  }
  function clear() { ++generation; clearTimeout(timer); document.getElementById('task-continuation').replaceChildren(); }
  return {show, clear};
})();
