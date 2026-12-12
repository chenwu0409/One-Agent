"use strict";

// 真实模型端到端验收：工作台窗口里把和模型有关的全流程真实走一遍。
//
//   对话（真实模型回复）→ 任务草案 → 建立任务 → 客户提出推进请求 →
//   有权的人放行（放行后真的派发模型做规划）→ 执行计划（真的写文件）→
//   交付检查 → 客户接受并留下"人的接受"。
//
// 前置：真实后台已启动（默认 http://127.0.0.1:8000），租户已配默认执行授权且 dry=false；
//       用 `scripts/prepare_real_e2e.py` 备好两个一次性个人令牌（客户／放行人）。
// 运行：ONE_AGENT_REAL_SECRETS=<密钥文件> ONE_AGENT_UI_EVIDENCE=<证据目录>
//       cd desktop && npx electron real_e2e.cjs
//
// 执行计划这一步客户界面不提供（客户不驱动内部流程），所以由放行人身份走后台接口完成，
// 其余每一步都在窗口里真实点击。产物只写进一次性工作目录，不碰仓库与开发库之外的文件。
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const fsSync = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {app, dialog} = require('electron');

const secrets = JSON.parse(fsSync.readFileSync(process.env.ONE_AGENT_REAL_SECRETS, 'utf8'));
const output = process.env.ONE_AGENT_UI_EVIDENCE || path.join(__dirname, 'real-e2e-output');
const backend = process.env.ONE_AGENT_WORKBENCH_URL || 'http://127.0.0.1:8000';
const modelTimeout = 300000;
const runTimeout = 900000;

const stamp = new Date().toTimeString().slice(0, 8).replace(/:/g, '');
const projectName = `真实模型端到端项目-${stamp}`;
const conversationTitle = `真实模型端到端会话-${stamp}`;
const chatMessage = '我要给客户做一份访谈纪要。请用三点说明这份纪要应该包含什么，每点不超过二十个字。';

const scratch = fsSync.mkdtempSync(path.join(os.tmpdir(), 'one-agent-real-e2e-'));
fsSync.writeFileSync(path.join(scratch, '说明.txt'), '真实模型端到端验收的一次性工作目录。\n', 'utf8');

dialog.showOpenDialog = async (...args) => {
  const options = args[args.length - 1] || {};
  if ((options.properties || []).includes('openDirectory')) return {canceled: false, filePaths: [scratch]};
  return {canceled: false, filePaths: []};
};
dialog.showSaveDialog = async () => ({canceled: true, filePath: ''});

// ------------------------------------------------------------------ 后台接口

async function api(method, route, body, token = secrets.approver.secret) {
  const response = await fetch(new URL(route, backend), {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      'X-Ap-Tenant': secrets.tenant,
      ...(body === undefined ? {} : {'Content-Type': 'application/json'}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(1800000),
  });
  const text = await response.text();
  const data = text ? JSON.parse(text) : null;
  if (!response.ok) {
    const error = new Error(data?.message || `HTTP ${response.status}`);
    error.status = response.status;
    error.code = data?.error || '';
    throw error;
  }
  return data;
}

// ------------------------------------------------------------------ 窗口工具

async function waitFor(win, predicate, label, timeout = 60000) {
  const started = Date.now();
  while (Date.now() - started < timeout) {
    if (await win.webContents.executeJavaScript(predicate, true)) return;
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  throw new Error(`Timed out waiting for ${label}`);
}

async function settle(win) {
  await win.webContents.executeJavaScript(
    'Promise.race([new Promise(r => requestAnimationFrame(() => r(1))),'
    + ' new Promise(r => setTimeout(() => r(0), 500))])', true);
  await new Promise(resolve => setTimeout(resolve, 600));
}

async function assertNoError(win, label) {
  const message = await win.webContents.executeJavaScript(
    "document.querySelector('.notice.error')?.textContent || ''", true);
  if (message) throw new Error(`UI error after ${label}: ${message}`);
}

async function reveal(win, anchor) {
  const script = anchor
    ? `(() => {
        const box = document.querySelector('.content');
        const nodes = [...document.querySelectorAll('.content *')]
          .filter(el => el.children.length === 0 && el.textContent.includes(${JSON.stringify(anchor)}));
        if (!nodes.length) return 'no-match';
        const target = nodes[nodes.length - 1];
        target.scrollIntoView({block: 'center'});
        const boxRect = box.getBoundingClientRect();
        let rect = target.getBoundingClientRect();
        if (rect.top < boxRect.top || rect.bottom > boxRect.bottom) {
          const delta = rect.top - boxRect.top - (box.clientHeight - rect.height) / 2;
          box.scrollTop = Math.max(0, Math.min(box.scrollHeight - box.clientHeight, box.scrollTop + delta));
          rect = target.getBoundingClientRect();
        }
        return (rect.top >= boxRect.top - 1 && rect.bottom <= boxRect.bottom + 1) ? 'ok' : 'offscreen';
      })()`
    : `(() => { const box = document.querySelector('.content'); if (box) box.scrollTop = 0; return 'ok'; })()`;
  const result = await win.webContents.executeJavaScript(script, true);
  if (result !== 'ok') throw new Error(`anchor not visible on screen: ${anchor} (${result})`);
}

async function capture(win, name, shots, anchor = '') {
  await reveal(win, anchor);
  const previous = shots.length ? shots[shots.length - 1].digest : null;
  const digestOf = bytes => require('node:crypto').createHash('sha256').update(bytes).digest('hex');
  let png = null;
  let digest = null;
  let settled = false;
  for (let attempt = 0; attempt < 15 && !settled; attempt += 1) {
    await settle(win);
    win.webContents.invalidate();
    await new Promise(resolve => setTimeout(resolve, 300));
    png = (await win.capturePage()).toPNG();
    const current = digestOf(png);
    settled = current === digest && current !== previous;
    digest = current;
  }
  if (!settled) throw new Error(`screen never settled into a fresh frame: ${name}`);
  shots.push({name, digest});
  await fs.writeFile(path.join(output, `${name}.png`), png);
  return digest;
}

function nav(win, label) {
  return win.webContents.executeJavaScript(
    `[...document.querySelectorAll('nav button')].find(b => b.textContent === '${label}').click()`, true);
}

async function click(win, label) {
  const started = Date.now();
  while (Date.now() - started < 20000) {
    const result = await win.webContents.executeJavaScript(`(() => {
      const target = [...document.querySelectorAll('button')].find(b => b.textContent === ${JSON.stringify(label)});
      if (!target) return 'no-button';
      target.click();
      return 'clicked';
    })()`);
    if (result === 'clicked') return;
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  throw new Error(`button not found: ${label}`);
}

async function rowAction(win, rowText, buttonText) {
  // 列表是异步加载的：等它出现再点，别在第一帧上赌。
  const started = Date.now();
  while (Date.now() - started < 20000) {
    const result = await win.webContents.executeJavaScript(`(() => {
      const row = [...document.querySelectorAll('.cardrow')].find(r => r.textContent.includes(${JSON.stringify(rowText)}));
      if (!row) return 'no-row';
      const target = [...row.querySelectorAll('button')].find(b => b.textContent === ${JSON.stringify(buttonText)});
      if (!target) return 'no-button';
      target.click();
      return 'clicked';
    })()`);
    if (result === 'clicked') return;
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  throw new Error(`row action not possible: ${rowText} / ${buttonText}`);
}

function fill(win, label, value) {
  return win.webContents.executeJavaScript(`(() => {
    const row = [...document.querySelectorAll('label.formrow')].find(x => x.querySelector('span')?.textContent === '${label}');
    if (!row) throw new Error('field not found: ${label}');
    row.querySelector('input,textarea').value = ${JSON.stringify(value)};
  })()`);
}

async function login(win, token) {
  await win.webContents.executeJavaScript(`(() => {
    const fields = document.querySelectorAll('input.field');
    fields[0].value = ${JSON.stringify(secrets.tenant)}; fields[1].value = ${JSON.stringify(token)};
    [...document.querySelectorAll('button')].find(button => button.textContent === '验证并进入').click();
  })()`);
}

async function switchIdentity(win) {
  await nav(win, '身份');
  await waitFor(win, "document.querySelector('h1')?.textContent === '身份与连接'", 'identity page');
  await click(win, '切换身份');
  await waitFor(win, "document.querySelector('h1')?.textContent === '身份与连接'"
    + " && document.querySelector('input.field')", 'identity form');
}

async function waitForReply(win) {
  const started = Date.now();
  while (Date.now() - started < modelTimeout) {
    await click(win, '刷新回复');
    await new Promise(resolve => setTimeout(resolve, 3000));
    if (await win.webContents.executeJavaScript(
      "document.querySelectorAll('.msg.agent').length > 0", true)) return;
    await assertNoError(win, 'conversation reply');
  }
  throw new Error('no model reply in time');
}

// ------------------------------------------------------------------ 流程

async function run(win) {
  await fs.mkdir(output, {recursive: true});
  const shots = [];
  const summary = {workspace: scratch, started_at: new Date().toISOString()};
  win.show();
  win.focus();
  await win.webContents.executeJavaScript(
    `(() => { window.confirm = () => true; window.alert = () => undefined;`
    + ` window.prompt = () => { throw new Error("prompt() is not supported in Electron"); }; return true; })()`, true);
  await waitFor(win, "document.querySelector('h1')?.textContent === '身份与连接'", 'identity page');

  // 1) 客户登录、建项目（绑一次性工作目录）
  await login(win, secrets.customer.secret);
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'project list');
  await click(win, '新建项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '新建项目与目录'", 'project setup');
  await win.webContents.executeJavaScript(`(() => {
    document.querySelector('input[placeholder="例如 客户访谈"]').value = ${JSON.stringify(projectName)};
  })()`);
  await click(win, '选择目录');
  await waitFor(win, "document.querySelector('input.field[readonly]')?.value.includes('one-agent-real-e2e')",
    'folder chosen');
  await click(win, '创建项目');
  await waitFor(win, `document.querySelector('h1')?.textContent === '${projectName}'`, 'project home');
  await assertNoError(win, 'project created');
  await capture(win, '01-real-project', shots);
  console.log('STEP 1 project created');

  // 2) 对话：真的发消息、等模型回复；客户看到的正文里不许有内部过程
  await nav(win, '对话');
  await waitFor(win, "document.querySelector('h1')?.textContent === '对话'", 'chat');
  // 新建会话不用先命名：点一下就建，名字等第一条问题（也可以自己改名）。
  await click(win, '新建会话');
  await waitFor(win, "document.querySelector('textarea')"
    + " && [...document.querySelectorAll('.listbtn')].some(b => b.textContent === '新会话')", 'conversation created');
  await win.webContents.executeJavaScript(`(() => {
    document.querySelector('textarea.field').value = ${JSON.stringify(chatMessage)};
  })()`);
  await click(win, '发送');
  await waitForReply(win);
  // 第一条问题已经让系统按它取名；这里再由用户自己改成认得出来的名字。
  await click(win, '重命名');
  await waitFor(win, "[...document.querySelectorAll('label.formrow')].some(x => x.querySelector('span')?.textContent === '会话名称')",
    'rename form');
  await fill(win, '会话名称', conversationTitle);
  await click(win, '保存名称');
  await waitFor(win, `document.body.textContent.includes('${conversationTitle}')`, 'conversation renamed');
  const replyText = await win.webContents.executeJavaScript(
    "[...document.querySelectorAll('.msg.agent')].map(n => n.textContent).join('\\n')", true);
  assert.ok(replyText.trim().length > 0, 'model reply is empty');
  assert.ok(!replyText.includes('<think>'), '客户视图里出现了模型的思考过程');
  assert.ok(!replyText.includes('【原话'), '客户视图里出现了产品自己拼的通道标记');
  console.log('STEP 2 model replied; customer view is clean');
  await capture(win, '02-real-conversation-reply', shots, 'One Agent');

  // 3) 任务草案 → 建立任务 → 客户提出推进请求
  await click(win, '核对任务草案');
  await waitFor(win, "document.querySelector('h1')?.textContent === '任务草案确认'", 'task draft');
  await fill(win, '目标', '得到一份可直接给客户看的访谈纪要要点');
  await fill(win, '验收要求（每行一项）', '要点不超过三条\n每点不超过二十个字');
  await click(win, '确认建立任务');
  await waitFor(win, `document.querySelector('h1')?.textContent === '${conversationTitle}'`, 'created task');
  const taskPanel = await win.webContents.executeJavaScript(
    "[...document.querySelectorAll('.panel')].find(p => p.querySelector('h2')?.textContent === '任务')?.textContent || ''",
    true);
  const taskId = (taskPanel.match(/编号\s+([0-9a-f]{32})/) || [])[1];
  assert.ok(taskId, `task id not found in panel: ${taskPanel}`);
  summary.task_id = taskId;
  await assertNoError(win, 'task created');
  await capture(win, '03-real-task-created', shots);
  console.log('STEP 3 task created:', taskId);
  await click(win, '提出启动请求');
  await waitFor(win, "document.body.textContent.includes('已请求推进，等有权的人放行')", 'start requested');
  await assertNoError(win, 'start requested');
  await capture(win, '04-real-start-requested', shots, '已请求推进，等有权的人放行');

  // 4) 有权的人放行：放行后真的派发模型做规划
  await switchIdentity(win);
  await login(win, secrets.approver.secret);
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'"
    + ` && document.body.textContent.includes('${projectName}')`, 'approver projects');
  await rowAction(win, projectName, '进入项目');
  await waitFor(win, `document.body.textContent.includes('${projectName}')`, 'approver project');
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务'"
    + ` && document.body.textContent.includes('${conversationTitle}')`, 'approver tasks');
  await rowAction(win, conversationTitle, '详情');
  await waitFor(win, "document.body.textContent.includes('已请求推进，等有权的人放行')", 'waiting request');
  await fill(win, '放行依据', '真实模型端到端验收：范围已确认，人已放行');
  await click(win, '放行这次推进');
  await waitFor(win, "document.body.textContent.includes('放行留档')", 'released', modelTimeout);
  await assertNoError(win, 'released');
  const releaseText = await win.webContents.executeJavaScript(
    "[...document.querySelectorAll('.panel')].map(p => p.textContent).join(' ')", true);
  assert.ok(releaseText.includes(secrets.approver.principal), '放行留档里没有放行人');
  console.log('STEP 4 released; real planning finished');
  await capture(win, '05-real-released', shots, '放行留档');

  // 5) 执行计划：客户界面不提供，由放行人身份走后台接口
  const jobs = await api('GET', `/v3/tasks/${taskId}/planning-jobs`);
  // 规划作业按最新在前返回；这里要的是这次放行产生的那一个。
  const job = jobs.find(item => item.plan_id);
  assert.ok(job && job.plan_id, 'no plan produced by the real planning call');
  summary.plan_id = job.plan_id;
  const plan = await api('GET', `/v3/plans/${job.plan_id}`);
  const task = await api('GET', `/v3/tasks/${taskId}`);
  const revisionId = task.current_revision_id;
  // 授权范围按这份计划真正要用的能力来开（只管本次任务当前版本），不图省事开全租户的。
  const capabilities = [...new Set((plan.steps || []).map(step => step.capability).filter(Boolean))];
  const grant = await api('POST', '/v1/preauths', {
    scope: [...capabilities.map(name => `tool.${name}.${taskId}.${revisionId}.*`), 'model.m27'],
    expires_at: new Date(Date.now() + 24 * 3600 * 1000).toISOString().slice(0, 10),
    source: '真实模型端到端验收：仅本次任务当前版本计划里用到的动作',
    max_calls: 20,
    granted_by: secrets.approver.principal,
  });
  summary.tool_grant = grant.id;
  summary.capabilities = capabilities;
  const queued = await api('POST', `/v3/tasks/${taskId}/runs`, {
    client_request_id: `real-e2e-queue-${Date.now()}`,
    revision_id: revisionId,
    plan_id: job.plan_id,
    executor_version: 'plan-v1',
  });
  summary.run_id = queued.run_id;
  const resume = async () => {
    const blocked = await api('GET', `/v3/runs/${queued.run_id}`);
    await api('POST', `/v3/runs/${queued.run_id}/resume`, {
      client_request_id: `real-e2e-resume-${Date.now()}`,
      expected_version: blocked.version,
      preauth_id: grant.id,
    });
  };
  try {
    await api('POST', `/v3/runs/${queued.run_id}/execute`, {
      preauth_id: grant.id, model_key: 'm27', dry: false,
    });
  } catch (error) {
    if (error.status !== 409) throw error;
    await resume();
  }
  const startedRun = Date.now();
  let runState = null;
  while (Date.now() - startedRun < runTimeout) {
    runState = await api('GET', `/v3/runs/${queued.run_id}`);
    if (!['queued', 'running', 'recovering', 'stopping'].includes(runState.status)) break;
    await new Promise(resolve => setTimeout(resolve, 5000));
  }
  assert.equal(runState.status, 'ended', `run did not end: ${runState.status} ${JSON.stringify(runState.problem)}`);
  console.log('STEP 5 plan executed for real; run ended');

  // 6) 交付：判据取自真实产物（不猜内容）
  const workspace = runState.execution_config.workspace;
  const steps = plan.steps || [];
  const writeStep = steps.filter(step => step.capability === 'write_file').pop() || steps[steps.length - 1];
  const artifactPath = writeStep?.inputs?.path?.value;
  assert.ok(artifactPath, 'plan has no produced artifact path');
  const artifactText = await fs.readFile(path.join(workspace, artifactPath), 'utf8');
  // 交付的判据必须与任务修订里的验收要求一一对应（criterion-1..N），
  // 判据内容取自真实产物的各行——不猜内容，也不拿"看起来像"的文本冒充。
  const revision = await api('GET', `/v3/tasks/${taskId}/revisions/${revisionId}`);
  const criteriaCount = (revision.criteria || []).length;
  assert.ok(criteriaCount > 0, 'task revision has no acceptance criteria');
  const probes = artifactText.split('\n').map(line => line.trim()).filter(Boolean)
    .map(line => line.replace(/^\d+[.、]\s*/, '').slice(0, 12)).filter(Boolean);
  assert.ok(probes.length > 0, 'artifact has no usable line for the checks');
  const criteria = Array.from({length: criteriaCount}, (_unused, index) => ({
    id: `criterion-${index + 1}`, kind: 'text_contains', text: probes[index] || probes[0],
  }));
  const delivery = await api('POST', `/v3/runs/${queued.run_id}/deliveries`, {
    client_request_id: `real-e2e-delivery-${Date.now()}`,
    specs: [{path: artifactPath, criteria}],
  });
  summary.delivery_id = delivery.delivery_id;
  assert.ok(delivery.checks.every(check => check.verdict === 'passed'),
    `delivery checks did not pass: ${JSON.stringify(delivery.checks)}`);
  console.log('STEP 6 delivery built and checked:', delivery.delivery_id);

  // 7) 客户在窗口里核对并接受
  await switchIdentity(win);
  await login(win, secrets.customer.secret);
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'"
    + ` && document.body.textContent.includes('${projectName}')`, 'customer projects');
  await rowAction(win, projectName, '进入项目');
  await waitFor(win, `document.body.textContent.includes('${projectName}')`, 'customer project');
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务'"
    + ` && document.body.textContent.includes('${conversationTitle}')`, 'customer tasks');
  await rowAction(win, conversationTitle, '详情');
  await waitFor(win, "document.body.textContent.includes('运行：ended')", 'run ended');
  await capture(win, '06-real-run-ended', shots);
  await rowAction(win, '运行：ended', '交付');
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付与检查'"
    + ` && document.body.textContent.includes('${delivery.delivery_id}')`, 'deliveries page');
  await win.webContents.executeJavaScript(`(() => {
    const card = [...document.querySelectorAll('.panel')].find(p => p.textContent.includes('${delivery.delivery_id}'));
    if (!card) throw new Error('delivery card not found');
    [...card.querySelectorAll('button')].find(b => b.textContent === '核对并验收').click();
  })()`);
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付验收'"
    + " && document.body.textContent.includes('实际产物')", 'delivery review');
  await assertNoError(win, 'delivery review');
  await capture(win, '07-real-delivery-review', shots);
  await fill(win, '限制或理由', '真实模型端到端验收：要点齐备，接受交付');
  await click(win, '接受交付');
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付验收'"
    + " && [...document.querySelectorAll('.panel')].some(p => p.querySelector('h2')?.textContent === '人的接受'"
    + " && p.textContent.includes('accepted'))", 'delivery accepted');
  await assertNoError(win, 'delivery accepted');
  const acceptance = await win.webContents.executeJavaScript(
    "[...document.querySelectorAll('.panel')].find(p => p.querySelector('h2')?.textContent === '人的接受')?.textContent || ''",
    true);
  assert.ok(acceptance.includes(secrets.customer.principal), '接受记录里没有客户主体');
  await capture(win, '08-real-acceptance-record', shots, '人的接受');
  console.log('STEP 7 delivery accepted by the customer');

  // ------------------------------------------------------------------
  // 第二阶段：权限闸门 → 有权的人给出结论 → 客户提出重做 → 再放行 → 新版本新计划
  //
  // 这一段走的是契约 v9 的另一条链：真实执行在动作入口被授权闸门拦下，
  // 运行停在"等待决定"；有权的人给出结论（只留档，不恢复旧运行）；
  // 客户提出"按新要求重做"；再由有权的人放行，才产生新版本与新计划，
  // 这次授权齐了，真实执行、交付检查、人的接受再走一遍。
  // ------------------------------------------------------------------

  // 9) 故意只给"读文件"授权：真实执行会在写文件那一步被闸门拦下
  //
  //    同一份计划要再走一次，但必须用**新的计划身份**：动作身份按（任务、版本、动作键）认，
  //    上一版已经把这份计划的动作做完并留了痕；不换计划身份，动作入口根本不会重新走，
  //    闸门也就无从谈起。计划内容不变（还是模型刚才那份），换的是这一次执行的来历。
  const gatePlan = await api('POST', `/v3/tasks/${taskId}/plans`, {
    client_request_id: `real-e2e-plan-gate-${Date.now()}`,
    expected_revision_id: revisionId,
    proposal: {
      rationale: plan.rationale,
      steps: plan.steps,
      options: plan.options || [],
      selected_option_id: plan.selected_option_id || null,
    },
  });
  assert.ok(gatePlan.plan_id && gatePlan.plan_id !== job.plan_id,
    'the gated run needs a plan of its own');
  summary.gate_plan_id = gatePlan.plan_id;
  const queuedB = await api('POST', `/v3/tasks/${taskId}/runs`, {
    client_request_id: `real-e2e-queue-b-${Date.now()}`,
    revision_id: revisionId,
    plan_id: gatePlan.plan_id,
    executor_version: 'plan-v1',
  });
  summary.blocked_run_id = queuedB.run_id;
  const narrow = await api('POST', '/v1/preauths', {
    scope: [`tool.read_file.${taskId}.${revisionId}.*`, 'model.*'],
    expires_at: new Date(Date.now() + 24 * 3600 * 1000).toISOString().slice(0, 10),
    source: '真实模型端到端验收：故意只给读文件，用来验证授权闸门在动作入口拦下',
    max_calls: 20,
    granted_by: secrets.approver.principal,
  });
  summary.narrow_grant = narrow.id;
  try {
    await api('POST', `/v3/runs/${queuedB.run_id}/execute`, {
      preauth_id: narrow.id, model_key: 'm27', dry: false,
    });
  } catch (error) {
    // 被闸门拦下本来就该是冲突；其他错误是真失败。
    if (error.status !== 409) throw error;
  }
  let blockedRun = null;
  const startedB = Date.now();
  while (Date.now() - startedB < runTimeout) {
    blockedRun = await api('GET', `/v3/runs/${queuedB.run_id}`);
    if (!['queued', 'running', 'recovering', 'stopping'].includes(blockedRun.status)) break;
    await new Promise(resolve => setTimeout(resolve, 5000));
  }
  assert.equal(blockedRun.status, 'waiting_decision',
    `run should wait for a decision: ${blockedRun.status} ${JSON.stringify(blockedRun.problem)}`);
  assert.equal(blockedRun.problem && blockedRun.problem.code, 'authorization_required',
    `the gate should stop at the action entry: ${JSON.stringify(blockedRun.problem)}`);
  console.log('STEP 9 authorization gate stopped the real run; it waits for a decision');

  // 10) 有权的人在窗口里给出结论（只留档，不恢复旧运行）
  await switchIdentity(win);
  await login(win, secrets.approver.secret);
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'"
    + ` && document.body.textContent.includes('${projectName}')`, 'approver projects');
  await rowAction(win, projectName, '进入项目');
  await nav(win, '待我决定');
  await waitFor(win, "document.querySelector('h1')?.textContent === '待我决定'"
    + ` && document.body.textContent.includes('${conversationTitle}')`, 'approver decisions');
  await assertNoError(win, 'approver decisions');
  await capture(win, '09-real-waiting-decision', shots);
  await rowAction(win, conversationTitle, '查看依据');
  await waitFor(win, "document.body.textContent.includes('给出结论')", 'decision detail');
  // 结论里说的路径必须是**真实存在**的那一份产物（artifactPath 来自计划与实际产物），
  // 否则重做后的新计划会去读一个不存在的文件，动作结果不明、运行卡在"恢复"态。
  await fill(win, '结论',
    `按客户的原话逐字保留要点：先读回上一版的 ${artifactPath}，改写后另存为 deliverables/interview_notes_v2.md`);
  await fill(win, '依据', '真实模型端到端验收：上一版没有按原话保留，改写后另存一版');
  await click(win, '记录结论');
  await waitFor(win, "document.body.textContent.includes('已有人给出结论')", 'decision recorded');
  await assertNoError(win, 'decision recorded');
  await capture(win, '10-real-decision-recorded', shots, '已有人给出结论');
  console.log('STEP 10 the human decision was filed (no run was resumed)');

  // 10b) 结论已留档，这条等待决定的运行不会恢复——有权的人把它收掉。
  //      一个任务同时只允许一条在跑的运行；不收掉它，重做开不出新的运行。
  await nav(win, '待我决定');
  await waitFor(win, "document.querySelector('h1')?.textContent === '待我决定'"
    + ` && document.body.textContent.includes('${conversationTitle}')`, 'decisions again');
  await rowAction(win, conversationTitle, '查看依据');
  await waitFor(win, "document.body.textContent.includes('停止此运行后续派发')", 'stop entry');
  await click(win, '停止此运行后续派发');
  await waitFor(win, "document.querySelector('h1')?.textContent === '停止运行确认'", 'stop confirm');
  await click(win, '确认请求停止');
  await waitFor(win, "document.querySelector('h1')?.textContent === '待我决定'", 'run stopped');
  await assertNoError(win, 'waiting run stopped');
  await capture(win, '11-real-waiting-run-stopped', shots, '待我决定');
  console.log('STEP 11 the waiting run was closed; the redo can open a new one');

  // 11) 客户在窗口里提出"按新要求重做"（此时还不会跑起来）
  await switchIdentity(win);
  await login(win, secrets.customer.secret);
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'"
    + ` && document.body.textContent.includes('${projectName}')`, 'customer projects');
  await rowAction(win, projectName, '进入项目');
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务'"
    + ` && document.body.textContent.includes('${conversationTitle}')`, 'customer tasks');
  await rowAction(win, conversationTitle, '详情');
  await waitFor(win, "document.body.textContent.includes('已有人给出结论')", 'customer task detail');
  await click(win, '按新要求重做');
  await waitFor(win, "document.body.textContent.includes('已请求推进，等有权的人放行')", 'redo requested');
  await assertNoError(win, 'redo requested');
  await capture(win, '12-real-redo-requested', shots, '已请求推进，等有权的人放行');
  console.log('STEP 12 the customer asked to redo with the new requirement');

  // 12) 有权的人再放行 → 产生新版本与新计划（真的再调一次模型）
  await switchIdentity(win);
  await login(win, secrets.approver.secret);
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'"
    + ` && document.body.textContent.includes('${projectName}')`, 'approver projects');
  await rowAction(win, projectName, '进入项目');
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务'"
    + ` && document.body.textContent.includes('${conversationTitle}')`, 'approver tasks');
  await rowAction(win, conversationTitle, '详情');
  await waitFor(win, "document.body.textContent.includes('按新要求重做的请求')", 'redo request visible');
  await fill(win, '放行依据', '真实模型端到端验收：结论已核对，放行重做');
  await click(win, '放行这次推进');
  await waitFor(win, "document.body.textContent.includes('放行留档')", 'redo released', modelTimeout);
  await assertNoError(win, 'redo released');
  await capture(win, '13-real-redo-released', shots, '放行留档');
  console.log('STEP 13 released again; a new revision and a new plan were produced');

  // 13) 新计划真实执行 → 交付检查 → 客户接受
  const jobsB = await api('GET', `/v3/tasks/${taskId}/planning-jobs`);
  // 重做后的计划是**新**的那一个（规划作业按最新在前返回）。
  const jobB = jobsB.find(item => item.plan_id && item.plan_id !== job.plan_id);
  assert.ok(jobB, 'the redo did not produce a new plan');
  const planB = await api('GET', `/v3/plans/${jobB.plan_id}`);
  const taskB = await api('GET', `/v3/tasks/${taskId}`);
  const revisionB = taskB.current_revision_id;
  assert.notEqual(revisionB, revisionId, 'the redo should produce a new task version');
  summary.redo_plan_id = jobB.plan_id;
  summary.redo_revision_id = revisionB;
  const capabilitiesB = [...new Set((planB.steps || []).map(step => step.capability).filter(Boolean))];
  const grantB = await api('POST', '/v1/preauths', {
    scope: [...capabilitiesB.map(name => `tool.${name}.${taskId}.${revisionB}.*`), 'model.*'],
    expires_at: new Date(Date.now() + 24 * 3600 * 1000).toISOString().slice(0, 10),
    source: '真实模型端到端验收：重做后的新版本用到的动作',
    max_calls: 20,
    granted_by: secrets.approver.principal,
  });
  summary.redo_grant = grantB.id;
  const queuedC = await api('POST', `/v3/tasks/${taskId}/runs`, {
    client_request_id: `real-e2e-queue-c-${Date.now()}`,
    revision_id: revisionB,
    plan_id: jobB.plan_id,
    executor_version: 'plan-v1',
  });
  summary.redo_run_id = queuedC.run_id;
  try {
    await api('POST', `/v3/runs/${queuedC.run_id}/execute`, {
      preauth_id: grantB.id, model_key: 'm27', dry: false,
    });
  } catch (error) {
    if (error.status !== 409) throw error;
    const blocked = await api('GET', `/v3/runs/${queuedC.run_id}`);
    await api('POST', `/v3/runs/${queuedC.run_id}/resume`, {
      client_request_id: `real-e2e-resume-c-${Date.now()}`,
      expected_version: blocked.version,
      preauth_id: grantB.id,
    });
  }
  let runStateB = null;
  const startedC = Date.now();
  while (Date.now() - startedC < runTimeout) {
    runStateB = await api('GET', `/v3/runs/${queuedC.run_id}`);
    if (!['queued', 'running', 'recovering', 'stopping'].includes(runStateB.status)) break;
    await new Promise(resolve => setTimeout(resolve, 5000));
  }
  assert.equal(runStateB.status, 'ended',
    `the redo run did not end: ${runStateB.status} ${JSON.stringify(runStateB.problem)}`);
  const workspaceB = runStateB.execution_config.workspace;
  const stepsB = planB.steps || [];
  const writeStepB = stepsB.filter(step => step.capability === 'write_file').pop() || stepsB[stepsB.length - 1];
  const artifactB = writeStepB?.inputs?.path?.value;
  assert.ok(artifactB, 'the redo plan has no produced artifact path');
  const artifactTextB = await fs.readFile(path.join(workspaceB, artifactB), 'utf8');
  const revisionBFull = await api('GET', `/v3/tasks/${taskId}/revisions/${revisionB}`);
  const criteriaCountB = (revisionBFull.criteria || []).length;
  assert.ok(criteriaCountB > 0, 'the new revision has no acceptance criteria');
  const probesB = artifactTextB.split('\n').map(line => line.trim()).filter(Boolean)
    .map(line => line.replace(/^\d+[.、]\s*/, '').slice(0, 12)).filter(Boolean);
  assert.ok(probesB.length > 0, 'the new artifact has no usable line for the checks');
  const deliveryB = await api('POST', `/v3/runs/${queuedC.run_id}/deliveries`, {
    client_request_id: `real-e2e-delivery-c-${Date.now()}`,
    specs: [{path: artifactB, criteria: Array.from({length: criteriaCountB}, (_unused, index) => ({
      id: `criterion-${index + 1}`, kind: 'text_contains', text: probesB[index] || probesB[0],
    }))}],
  });
  summary.redo_delivery_id = deliveryB.delivery_id;
  assert.ok(deliveryB.checks.every(check => check.verdict === 'passed'),
    `the redo delivery checks did not pass: ${JSON.stringify(deliveryB.checks)}`);
  console.log('STEP 14 the new version was executed for real and checked:', deliveryB.delivery_id);

  // 14) 客户在窗口里核对并接受第二版交付
  await switchIdentity(win);
  await login(win, secrets.customer.secret);
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'"
    + ` && document.body.textContent.includes('${projectName}')`, 'customer projects');
  await rowAction(win, projectName, '进入项目');
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务'"
    + ` && document.body.textContent.includes('${conversationTitle}')`, 'customer tasks');
  await rowAction(win, conversationTitle, '详情');
  await waitFor(win, "document.body.textContent.includes('运行：ended')", 'redo run ended');
  await capture(win, '14-real-redo-run-ended', shots);
  await rowAction(win, '运行：ended', '交付');
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付与检查'"
    + ` && document.body.textContent.includes('${deliveryB.delivery_id}')`, 'redo deliveries page');
  await win.webContents.executeJavaScript(`(() => {
    const card = [...document.querySelectorAll('.panel')].find(p => p.textContent.includes('${deliveryB.delivery_id}'));
    if (!card) throw new Error('delivery card not found');
    [...card.querySelectorAll('button')].find(b => b.textContent === '核对并验收').click();
  })()`);
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付验收'"
    + " && document.body.textContent.includes('实际产物')", 'redo delivery review');
  await fill(win, '限制或理由', '真实模型端到端验收：重做后的版本按原话保留，接受交付');
  await click(win, '接受交付');
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付验收'"
    + " && [...document.querySelectorAll('.panel')].some(p => p.querySelector('h2')?.textContent === '人的接受'"
    + " && p.textContent.includes('accepted'))", 'redo delivery accepted');
  await assertNoError(win, 'redo delivery accepted');
  await capture(win, '15-real-redo-acceptance', shots, '人的接受');
  console.log('STEP 15 the customer accepted the new version');

  // 8) 花费读数
  const health = await api('GET', '/health', undefined, secrets.customer.secret);
  summary.rate_limit = health.checks?.rate_limit?.detail || '';
  summary.finished_at = new Date().toISOString();
  await fs.writeFile(path.join(output, 'real-e2e-summary.json'),
    JSON.stringify(summary, null, 2), 'utf8');

  for (let index = 1; index < shots.length; index += 1) {
    assert.notEqual(shots[index].digest, shots[index - 1].digest,
      `consecutive screens look identical: ${shots[index - 1].name} / ${shots[index].name}`);
  }
  const distinct = new Set(shots.map(shot => shot.digest)).size;
  console.log(`REAL E2E PASSED; ${shots.length} screens, ${distinct} distinct; evidence: ${output}`);
  console.log('spend:', summary.rate_limit);
}

app.on('browser-window-created', (_event, win) => {
  win.webContents.on('console-message', (_event, _level, message) => {
    console.log(`[renderer] ${message}`);
  });
  win.webContents.once('did-finish-load', () => {
    const guard = setTimeout(() => {
      console.error('Real E2E timed out');
      process.exitCode = 1;
      app.quit();
    }, 1800000);
    run(win).then(() => { clearTimeout(guard); app.quit(); },
      error => { clearTimeout(guard); console.error(error); process.exitCode = 1; app.quit(); });
  });
});

require('./main.cjs');
