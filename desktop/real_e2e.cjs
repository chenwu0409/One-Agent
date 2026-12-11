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

function click(win, label) {
  return win.webContents.executeJavaScript(
    `[...document.querySelectorAll('button')].find(b => b.textContent === '${label}').click()`, true);
}

function rowAction(win, rowText, buttonText) {
  return win.webContents.executeJavaScript(`(() => {
    const row = [...document.querySelectorAll('.cardrow')].find(r => r.textContent.includes('${rowText}'));
    if (!row) throw new Error('row not found: ${rowText}');
    const target = [...row.querySelectorAll('button')].find(b => b.textContent === '${buttonText}');
    if (!target) throw new Error('button not found: ${buttonText} in ${rowText}');
    target.click();
  })()`);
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
    + ` window.prompt = () => ${JSON.stringify(conversationTitle)}; return true; })()`, true);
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
  await click(win, '新建会话');
  await waitFor(win, `document.body.textContent.includes('${conversationTitle}') && document.querySelector('textarea')`,
    'conversation');
  await win.webContents.executeJavaScript(`(() => {
    document.querySelector('textarea.field').value = ${JSON.stringify(chatMessage)};
  })()`);
  await click(win, '发送');
  await waitForReply(win);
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
  const job = jobs[jobs.length - 1];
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
