'use strict';
const IntakeWorkbench = (() => {
  const byId = id => document.getElementById(id);
  const key = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');
  const keys = new Map();
  const stableKey = signature => { if (!keys.has(signature)) keys.set(signature, key()); return keys.get(signature); };
  const notice = text => { byId('intake-notice').textContent = text; };
  let cursor = null, generation = 0, busy = false, selectedId = null;
  function add(parent, tag, text) {
    const node = document.createElement(tag); node.textContent = text; parent.appendChild(node); return node;
  }
  function button(parent, text, action) {
    const node = add(parent, 'button', text); node.onclick = action; return node;
  }
  async function page(after, append) {
    const result = await ApClient.listIntakeSessions({limit:20, after});
    const box = byId('intake-list'); if (!append) box.replaceChildren();
    for (const item of result.items) button(box, item.request_text.slice(0,60) + (item.confirmed_task_id ? ' · 已确认为任务' : ' · 待确认'), () => select(item.session_id));
    cursor = result.next_cursor; byId('intake-more').hidden = !cursor;
  }
  async function load() { await page(null, false); }
  async function more() { try { if (cursor) await page(cursor, true); } catch (error) { notice(error.message); } }
  function authorization() {
    const id = byId('task-authorization').value;
    if (!id) throw new Error('先在下方选择本次使用的已有授权。');
    return {preauth_id:id, dry:byId('task-dry').checked};
  }
  async function start() {
    if (busy) return;
    try {
      authorization();
      const body = {request_text:byId('task-request').value, project_id:byId('task-project').value || null};
      if (!body.request_text.trim()) throw new Error('先填写上面的要求。');
      busy = true; byId('intake-start').disabled = true;
      const signature = 'session:' + JSON.stringify(body);
      const session = await ApClient.createIntakeSession({...body, client_request_id:stableKey(signature)});
      // Keep the creation key: a lost later response must not create a second case.
      await load(); await select(session.session_id);
      const current = await ApClient.getIntakeSession(session.session_id);
      if (current.current_attempt_id) notice('已重新打开这份委托；可在记录内补充说明或查看已保存结果。');
      else await interpret(current, [], []);
    } catch (error) { notice(error.message + '；可刷新查看已保存的梳理记录。'); }
    finally { busy = false; byId('intake-start').disabled = false; }
  }
  async function interpret(session, answers, sources) {
    const token = generation;
    const body = {...authorization(), expected_version:session.version, answers, sources};
    if (byId('intake-proposal-recovery').checked) body.proposal_recovery = 'one_correction';
    const signature = 'attempt:' + session.session_id + ':' + JSON.stringify(body);
    notice('正在保存解释请求；模型调用需要已有授权，确认前不会执行业务。');
    const ticket = await ApClient.createIntakeAttempt(session.session_id, {...body, client_request_id:stableKey(signature)});
    if (token === generation && selectedId === session.session_id) await select(session.session_id);
    await execute(ticket.attempt_id, session.session_id);
  }
  async function execute(attemptId, sessionId) {
    const token = selectedId === sessionId ? generation : null;
    try {
      notice('正在梳理；如已发出模型请求，取消不保证停止远端调用或免除费用。');
      await ApClient.executeIntakeAttempt(attemptId);
      if (token === generation) {
        await select(sessionId);
        notice('解释状态已保存。请审阅草案与未解决事项，执行另行授权。');
      }
      await load();
    } catch (error) { if (token === generation) notice(error.message + '；请刷新记录，已派发的请求不会重复提交。'); }
  }
  async function stop(attemptId, sessionId) {
    try { await ApClient.stopIntakeAttempt(attemptId); await select(sessionId); notice('已取消后续发布；在途模型请求仍可能计费。'); }
    catch (error) { notice(error.message); }
  }
  async function confirm(session, draft, title) {
    if (!title.trim()) { notice('请填写委托名称。'); return; }
    try {
      const body = {title, project_id:session.project_id || byId('task-project').value || null};
      const signature = 'confirm:' + draft.draft_id + ':' + JSON.stringify(body);
      const task = await ApClient.confirmIntakeDraft(draft.draft_id, {...body, client_request_id:stableKey(signature)});
      await select(session.session_id); await TaskWorkbench.load(); await TaskWorkbench.select(task.task_id);
      notice('已确认为任务，尚未开始执行；交付仍需独立检查。');
    } catch (error) { notice(error.message); }
  }
  async function select(sessionId) {
    const token = ++generation;
    selectedId = sessionId;
    try {
      const [session, attempts] = await Promise.all([ApClient.getIntakeSession(sessionId), ApClient.listIntakeAttempts(sessionId)]);
      const latest = attempts.find(item => item.attempt_id === session.current_attempt_id);
      const draft = latest && latest.draft_id ? await ApClient.getIntakeDraft(latest.draft_id) : null;
      if (token !== generation) return;
      const box = byId('intake-detail'); box.replaceChildren();
      add(box, 'h4', '委托原话'); add(box, 'pre', session.request_text);
      if (session.confirmed_task_id) { add(box, 'p', '这份委托已确认为任务；实际执行和交付见任务记录。'); return; }
      add(box, 'p', session.project_id ? '确认后将使用创建时所选项目。' : '如需执行，请在上方选项目后确认；未绑定项目的委托可保存，当前无法执行。');
      if (latest) {
        const labels = {pending:'解释请求已保存，尚未派发',running:'请求已派发，结果尚未记录；请核对后再决定，不会自动重发',recorded:'解释结果已保存',unknown:'本次解释结果未知，不会自动重试',canceled:'本次解释已取消'};
        add(box, 'p', labels[latest.status] || '待核对');
        if (latest.detail === 'response_truncated') add(box, 'p', '本次响应触及输出上限，尚未形成完整草案；用量已记录，不会自动重试。');
        if (latest.dry) add(box, 'p', '离线演练占位结果，不代表真实需求已被理解。');
        if (latest.proposal_recovery === 'one_correction') {
          add(box, 'p', '允许一次草案纠正，最多两次模型调用；待你决定的问题不会被自动代答。');
          if (latest.detail === 'proposal_correction_limit') add(box, 'p', '已达到草案纠正上限，仍未形成有效草案。');
          if (latest.status === 'running') button(box, '接续已保存的解释', () => execute(latest.attempt_id, sessionId));
        }
        if (latest.status === 'pending') button(box, '按原授权执行这次解释', () => execute(latest.attempt_id, sessionId));
        if (['pending','running'].includes(latest.status)) button(box, '取消本次解释', () => stop(latest.attempt_id, sessionId));
        if (['pending','running'].includes(latest.status)) return;
      }
      const answerInputs = [];
      if (draft && draft.result.proposal) {
        const proposal = draft.result.proposal;
        add(box, 'h4', '待审阅草案');
        add(box, 'pre', '目标：' + proposal.objective + '\n约束：\n' + proposal.constraints.join('\n') + '\n怎样算完成：\n' + proposal.criteria.join('\n') + '\n本次不做：\n' + (proposal.non_goals || []).join('\n'));
        if ((proposal.required_checks || []).length) {
          add(box, 'p', '这份草案还预定了以下检查；确认前请核对是否忠实于你的要求：');
          for (const item of proposal.required_checks) {
            const check = item.criterion;
            const method = check.kind === 'text_contains' ? '包含文本：' + check.text
              : check.kind === 'csv_rows' ? '数据行数：' + check.expected
              : check.kind === 'csv_sum' ? '汇总列 ' + check.column + '，预期 ' + check.expected
              : check.kind === 'isolated_project_check' ? '独立代码检查：' + (check.profile === 'discount-cents-v1' ? '金额与边界行为' : '实际按钮样式与品牌规范') + '（需单独授权运行）'
      : check.kind === 'semantic_review' ? '按所给材料语义评审：' + check.rubric.join('；') + '（需独立版本证据）'
              : '需要独立评审（尚未提供）：' + check.reason;
            add(box, 'p', item.path + ' · ' + method);
          }
        }
        for (const [index, gap] of proposal.gaps.entries()) {
          add(box, 'p', gap.question + (gap.strategy === 'lookup' ? '（待补资料，系统尚未自动查证）' : gap.strategy === 'ask' ? '（请你决定）' : '（暂用可撤回假设：' + gap.assumption + '）'));
          const label = add(box, 'label', '补充说明 '); const input = document.createElement('textarea'); label.appendChild(input);
          answerInputs.push({index, input});
        }
        if (draft.result.status === 'draft') {
          const label = add(box, 'label', '委托名称 '); const title = document.createElement('input'); title.maxLength=500;
          title.value = byId('task-title').value || proposal.objective.slice(0,500); label.appendChild(title);
          button(box, '确认这份草案（只保存委托）', () => confirm(session, draft, title.value));
        } else add(box, 'p', '仍有未解决事项，不能确认这份草案。');
      } else if (draft) add(box, 'p', '未形成可靠草案，不能确认。可补充材料或核对授权后再次明确发起解释。');
      const label = add(box, 'label', '补充资料（作为提供资料，未自动查证） ');
      const supplement = document.createElement('textarea'); label.appendChild(supplement);
      const sourceId = 'user-supplement:' + key();
      button(box, latest ? '按授权根据补充重新梳理' : '按授权梳理这份要求', async () => {
        if (busy) return;
        busy = true;
        try {
          const answers = answerInputs.filter(item => item.input.value.trim()).map(item => ({gap_index:item.index,answer:item.input.value}));
          const sources = supplement.value.trim() ? [{source_id:sourceId,location:'用户提供的补充资料',excerpt:supplement.value}] : [];
          await interpret(session, answers, sources);
        } catch (error) { notice(error.message); }
        finally { busy = false; }
      });
    } catch (error) { if (token === generation) notice(error.message); }
  }
  return {start, load, more};
})();
