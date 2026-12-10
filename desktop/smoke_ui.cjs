"use strict";

// Local Electron integration check against smoke_backend.py. No model request is sent.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {app} = require('electron');

const output = process.env.ONE_AGENT_UI_EVIDENCE || path.join(__dirname, 'smoke-output');
const timeout = 15000;

async function waitFor(win, predicate, label) {
  const started = Date.now();
  while (Date.now() - started < timeout) {
    const found = await win.webContents.executeJavaScript(predicate, true);
    if (found) return;
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  throw new Error(`Timed out waiting for ${label}`);
}

// 抓图必须等渲染真正刷新：DOM 断言过了不代表合成器已经出帧，
// 否则 capturePage 拿回上一屏的旧帧（曾出现多张截图字节完全相同）。
// 注意：窗口未获焦点时 requestAnimationFrame 会被节流甚至停摆，
// 所以这里让"下一帧"与"定时器"赛跑，绝不无限等。
async function settle(win) {
  await win.webContents.executeJavaScript(
    'Promise.race([new Promise(r => requestAnimationFrame(() => r(1))),'
    + ' new Promise(r => setTimeout(() => r(0), 500))])',
    true);
  await new Promise(resolve => setTimeout(resolve, 600));
}

// 每步之后检查界面上的错误提示：出错就立刻停下并说明是哪一步。
async function assertNoError(win, label) {
  const message = await win.webContents.executeJavaScript(
    "document.querySelector('.notice.error')?.textContent || ''", true);
  if (message) throw new Error(`UI error after ${label}: ${message}`);
}

// 抓当前屏并存证：返回该帧的内容指纹，供末尾断言"各屏互不相同"。
async function capture(win, name, shots) {
  await settle(win);
  const image = await win.capturePage();
  const png = image.toPNG();
  const digest = require('node:crypto').createHash('sha256').update(png).digest('hex');
  shots.push({name, digest});
  await fs.writeFile(path.join(output, `${name}.png`), png);
  return digest;
}

// 点侧栏：按可见文字找导航按钮。
function nav(win, label) {
  return win.webContents.executeJavaScript(
    `[...document.querySelectorAll('nav button')].find(b => b.textContent === '${label}').click()`, true);
}

// 点某一行的按钮：先按文字定位行，再点行内指定按钮。
function rowAction(win, rowText, buttonText) {
  return win.webContents.executeJavaScript(`(() => {
    const row = [...document.querySelectorAll('.cardrow')].find(r => r.textContent.includes('${rowText}'));
    if (!row) throw new Error('row not found: ${rowText}');
    const target = [...row.querySelectorAll('button')].find(b => b.textContent === '${buttonText}');
    if (!target) throw new Error('button not found: ${buttonText} in ${rowText}');
    target.click();
  })()`);
}

async function run(win) {
  await fs.mkdir(output, {recursive: true});
  const shots = [];
  win.show();
  win.focus();
  // 原生 confirm/alert 会弹出系统对话框并卡住自动化：这里固定为确认。
  await win.webContents.executeJavaScript(
    '(() => { window.confirm = () => true; window.alert = () => undefined; return true; })()', true);
  await waitFor(win, "document.querySelector('h1')?.textContent === '身份与连接'", 'identity page');
  console.log('STEP identity page');
  await assertNoError(win, 'identity page');
  await capture(win, '01-identity', shots);

  await win.webContents.executeJavaScript(`(() => {
    const fields = document.querySelectorAll('input.field');
    fields[0].value = 'smoke'; fields[1].value = 'one-agent-ui-smoke-only';
    [...document.querySelectorAll('button')].find(button => button.textContent === '验证并进入').click();
  })()`);
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'project list');
  console.log('STEP project list');
  await assertNoError(win, 'project list');
  assert.match(await win.webContents.executeJavaScript("document.body.textContent"), /smoke-user/);
  await capture(win, '02-projects', shots);

  await win.webContents.executeJavaScript("[...document.querySelectorAll('button')].find(b => b.textContent === '新建项目').click()");
  await waitFor(win, "document.querySelector('h1')?.textContent === '新建项目与目录'", 'project setup');
  console.log('STEP project setup');
  await assertNoError(win, 'project setup');
  await win.webContents.executeJavaScript(`(() => {
    document.querySelector('input[placeholder="例如 客户访谈"]').value = '界面验收项目';
    [...document.querySelectorAll('button')].find(b => b.textContent === '创建项目').click();
  })()`);
  await waitFor(win, "document.querySelector('h1')?.textContent === '界面验收项目'", 'project home');
  console.log('STEP project home');
  await assertNoError(win, 'project home');
  assert.match(await win.webContents.executeJavaScript("document.body.textContent"), /无目录项目/);
  await capture(win, '03-project-home', shots);

  await nav(win, '对话');
  await waitFor(win, "document.querySelector('h1')?.textContent === '对话'", 'chat');
  console.log('STEP chat');
  await assertNoError(win, 'chat');
  await win.webContents.executeJavaScript(`(() => {
    window.prompt = () => '界面验收会话';
    [...document.querySelectorAll('button')].find(b => b.textContent === '新建会话').click();
  })()`);
  await waitFor(win, "document.body.textContent.includes('界面验收会话') && document.querySelector('textarea')", 'conversation');
  console.log('STEP conversation');
  await assertNoError(win, 'conversation');
  await capture(win, '04-chat', shots);

  await win.webContents.executeJavaScript("[...document.querySelectorAll('button')].find(b => b.textContent === '核对任务草案').click()");
  await waitFor(win, "document.querySelector('h1')?.textContent === '任务草案确认'", 'task draft');
  console.log('STEP task draft');
  await assertNoError(win, 'task draft');
  await win.webContents.executeJavaScript(`(() => {
    const value = (name, text) => { const row = [...document.querySelectorAll('label.formrow')].find(x => x.querySelector('span')?.textContent === name); row.querySelector('input,textarea').value = text; };
    value('任务标题', '界面验收任务'); value('原要求', '整理一份验收清单');
    value('目标', '得到可核对的清单'); value('验收要求（每行一项）', '清单可读取');
    [...document.querySelectorAll('button')].find(b => b.textContent === '确认建立任务').click();
  })()`);
  await waitFor(win, "document.querySelector('h1')?.textContent === '界面验收任务' && document.body.textContent.includes('任务已建立')", 'created task');
  console.log('STEP created task');
  await assertNoError(win, 'created task');
  await capture(win, '05-task-detail', shots);

  // -- 任务修订：新要求形成新版本，旧运行不会自动继续 ----------------------------
  await win.webContents.executeJavaScript("[...document.querySelectorAll('button')].find(b => b.textContent === '修订任务要求').click()");
  await waitFor(win, "document.querySelector('h1')?.textContent === '修订任务要求'", 'task revise');
  console.log('STEP task revise');
  await assertNoError(win, 'task revise');
  await capture(win, '06-task-revise', shots);
  await win.webContents.executeJavaScript(`(() => {
    const field = (name) => { const row = [...document.querySelectorAll('label.formrow')].find(x => x.querySelector('span')?.textContent === name); return row.querySelector('textarea,input'); };
    field('目标').value = '得到可核对的清单，并且留下一条新要求';
    field('验收要求（每行一项）').value = '清单可读取\\n新增一条验收要求';
    [...document.querySelectorAll('button')].find(b => b.textContent === '提交新版本').click();
  })()`);
  await waitFor(win, "document.querySelector('h1')?.textContent === '修订任务要求' && document.body.textContent.includes('当前任务版本：2')", 'task revised');
  console.log('STEP task revised');
  await assertNoError(win, 'task revised');
  await capture(win, '07-task-revised', shots);
  // 回到任务详情：确认后台真的存了新版本（版本号 + 新目标）。
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务' && document.body.textContent.includes('界面验收任务')", 'tasks after revise');
  console.log('STEP tasks after revise');
  await assertNoError(win, 'tasks after revise');
  await rowAction(win, '界面验收任务', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '界面验收任务' && document.body.textContent.includes('版本 2') && document.body.textContent.includes('并且留下一条新要求')", 'revised task detail');
  console.log('STEP revised task detail');
  await assertNoError(win, 'revised task detail');
  await capture(win, '08-task-revised-detail', shots);

  // -- 项目文件：预览 → 提出修改 → 差异核对 → 写入 → 再预览确认真的改了 ----------
  await nav(win, '项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'project list with seeded folder');
  console.log('STEP project list with seeded folder');
  await assertNoError(win, 'project list with seeded folder');
  await rowAction(win, '带目录项目', '进入项目');
  await waitFor(win, "document.body.textContent.includes('带目录项目')", 'seeded project selected');
  console.log('STEP seeded project selected');
  await assertNoError(win, 'seeded project selected');
  await nav(win, '项目文件');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目文件' && document.body.textContent.includes('清单.txt')", 'project files');
  console.log('STEP project files');
  await assertNoError(win, 'project files');
  await rowAction(win, '清单.txt', '查看');
  await waitFor(win, "document.querySelector('h1')?.textContent === '文件预览' && document.body.textContent.includes('原始内容')", 'file preview');
  console.log('STEP file preview');
  await assertNoError(win, 'file preview');
  await capture(win, '09-file-preview', shots);
  await win.webContents.executeJavaScript("[...document.querySelectorAll('button')].find(b => b.textContent === '提出修改').click()");
  await waitFor(win, "document.querySelector('h1')?.textContent === '修改项目文件'", 'file edit');
  console.log('STEP file edit');
  await assertNoError(win, 'file edit');
  await win.webContents.executeJavaScript(`(() => {
    const editor = document.querySelector('textarea.field');
    // 每轮写入带唯一标记：后台是同一个临时目录，写同样的内容就没有差异了。
    editor.value = '原始内容\\n新增一行：验收通过 ' + Date.now();
    [...document.querySelectorAll('button')].find(b => b.textContent === '生成差异').click();
  })()`);
  await waitFor(win, "document.querySelector('h1')?.textContent === '写入核对' && document.body.textContent.includes('新增一行')", 'write review');
  console.log('STEP write review');
  await assertNoError(win, 'write review');
  await capture(win, '10-write-review', shots);
  await win.webContents.executeJavaScript("[...document.querySelectorAll('button')].find(b => b.textContent === '确认本次写入').click()");
  await waitFor(win, "document.querySelector('h1')?.textContent === '本次写入回执' && document.body.textContent.includes('applied')", 'write receipt');
  console.log('STEP write receipt');
  await assertNoError(win, 'write receipt');
  await capture(win, '11-write-receipt', shots);
  // 再读一次：后台读到新内容，才说明真的写进去了（不是只画了个回执）。
  await nav(win, '项目文件');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目文件' && document.body.textContent.includes('清单.txt')", 'project files again');
  console.log('STEP project files again');
  await assertNoError(win, 'project files again');
  await rowAction(win, '清单.txt', '查看');
  await waitFor(win, "document.body.textContent.includes('新增一行：验收通过')", 'file content changed');
  console.log('STEP file content changed');
  await assertNoError(win, 'file content changed');
  await capture(win, '12-file-updated', shots);

  // -- 资料：详情 → 撤回 → 回执（原文删除、回执保留）--------------------------------
  await nav(win, '资料');
  await waitFor(win, "document.querySelector('h1')?.textContent === '资料' && document.body.textContent.includes('客户材料.csv')", 'materials list');
  console.log('STEP materials list');
  await assertNoError(win, 'materials list');
  await capture(win, '13-materials', shots);
  await rowAction(win, '客户材料.csv', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '客户材料.csv' && document.body.textContent.includes('客户法务')", 'material detail');
  console.log('STEP material detail');
  await assertNoError(win, 'material detail');
  await capture(win, '14-material-detail', shots);
  await win.webContents.executeJavaScript("[...document.querySelectorAll('button')].find(b => b.textContent === '撤回并删除附件').click()");
  await waitFor(win, "document.querySelector('h1')?.textContent === '撤回确认'", 'revoke confirm');
  console.log('STEP revoke confirm');
  await assertNoError(win, 'revoke confirm');
  await win.webContents.executeJavaScript(`(() => {
    const row = [...document.querySelectorAll('label.formrow')].find(x => x.querySelector('span')?.textContent === '撤回原因');
    row.querySelector('input').value = '客户撤回同意';
    [...document.querySelectorAll('button')].find(b => b.textContent === '确认撤回').click();
  })()`);
  await waitFor(win, "document.querySelector('h1')?.textContent === '客户材料.csv' && document.body.textContent.includes('撤回回执') && document.body.textContent.includes('附件删除 1')", 'revoke receipt');
  console.log('STEP revoke receipt');
  await assertNoError(win, 'revoke receipt');
  await capture(win, '15-revoke-receipt', shots);

  // -- 待决定：等待人工决定的运行（不是空态，是真的有一条在等）------------------
  await nav(win, '待我决定');
  await waitFor(win, "document.querySelector('h1')?.textContent === '待我决定' && document.body.textContent.includes('等待决定任务')", 'decisions list');
  console.log('STEP decisions list');
  await assertNoError(win, 'decisions list');
  await capture(win, '16-decisions', shots);
  await rowAction(win, '等待决定任务', '查看依据');
  await waitFor(win, "document.querySelector('h1')?.textContent === '决定详情' && document.body.textContent.includes('待回答的问题')", 'decision detail');
  console.log('STEP decision detail');
  await assertNoError(win, 'decision detail');
  await capture(win, '17-decision-detail', shots);
  await win.webContents.executeJavaScript("[...document.querySelectorAll('button')].find(b => b.textContent === '停止此运行后续派发').click()");
  await waitFor(win, "document.querySelector('h1')?.textContent === '停止运行确认' && document.body.textContent.includes('影响范围')", 'stop confirm');
  console.log('STEP stop confirm');
  await assertNoError(win, 'stop confirm');
  await capture(win, '18-stop-confirm', shots);
  await win.webContents.executeJavaScript("[...document.querySelectorAll('button')].find(b => b.textContent === '确认请求停止').click()");
  await waitFor(win, "document.querySelector('h1')?.textContent === '待我决定' && document.body.textContent.includes('当前范围没有等待决定的运行')", 'decisions after stop');
  console.log('STEP decisions after stop');
  await assertNoError(win, 'decisions after stop');
  await capture(win, '19-decisions-after-stop', shots);

  // -- 交付：核对 → 接受 → 留下人的接受记录 ---------------------------------------
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务' && document.body.textContent.includes('交付验收任务')", 'tasks with delivery');
  console.log('STEP tasks with delivery');
  await assertNoError(win, 'tasks with delivery');
  await rowAction(win, '交付验收任务', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付验收任务' && document.body.textContent.includes('运行：ended')", 'delivery task detail');
  console.log('STEP delivery task detail');
  await assertNoError(win, 'delivery task detail');
  await rowAction(win, '运行：ended', '交付');
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付与检查' && document.body.textContent.includes('criterion-1')", 'deliveries');
  console.log('STEP deliveries');
  await assertNoError(win, 'deliveries');
  await capture(win, '20-deliveries', shots);
  await win.webContents.executeJavaScript("[...document.querySelectorAll('button')].find(b => b.textContent === '核对并验收').click()");
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付验收' && document.body.textContent.includes('实际产物')", 'delivery review');
  console.log('STEP delivery review');
  await assertNoError(win, 'delivery review');
  await capture(win, '21-delivery-review', shots);
  await win.webContents.executeJavaScript(`(() => {
    const row = [...document.querySelectorAll('label.formrow')].find(x => x.querySelector('span')?.textContent === '限制或理由');
    row.querySelector('input').value = '本轮验收通过';
    [...document.querySelectorAll('button')].find(b => b.textContent === '接受交付').click();
  })()`);
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付验收' && document.body.textContent.includes('人的接受')", 'delivery accepted');
  console.log('STEP delivery accepted');
  await assertNoError(win, 'delivery accepted');
  await capture(win, '22-delivery-accepted', shots);

  // -- 知识：候选可见、详情可读；客户身份没有批准发布的权限（按钮不出现）-----------
  await nav(win, '知识');
  await waitFor(win, "document.querySelector('h1')?.textContent === '知识与经验' && document.body.textContent.includes('验收任务先看差异再写回')", 'knowledge list');
  console.log('STEP knowledge list');
  await assertNoError(win, 'knowledge list');
  await capture(win, '23-knowledge', shots);
  await rowAction(win, '验收任务先看差异再写回', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '验收任务先看差异再写回' && document.body.textContent.includes('先核对差异再写回')", 'knowledge detail');
  console.log('STEP knowledge detail');
  await assertNoError(win, 'knowledge detail');
  assert.doesNotMatch(await win.webContents.executeJavaScript("document.body.textContent"), /批准发布|撤回经验/);
  await capture(win, '24-knowledge-detail', shots);

  // -- 隔离：换一个项目，看不到上一个项目的任务 -----------------------------------
  await nav(win, '项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'project list before switch');
  console.log('STEP project list before switch');
  await assertNoError(win, 'project list before switch');
  await win.webContents.executeJavaScript("[...document.querySelectorAll('button')].find(b => b.textContent === '新建项目').click()");
  await waitFor(win, "document.querySelector('h1')?.textContent === '新建项目与目录'", 'second project setup');
  console.log('STEP second project setup');
  await assertNoError(win, 'second project setup');
  await win.webContents.executeJavaScript(`(() => {
    document.querySelector('input[placeholder="例如 客户访谈"]').value = '隔离验收项目';
    [...document.querySelectorAll('button')].find(b => b.textContent === '创建项目').click();
  })()`);
  await waitFor(win, "document.querySelector('h1')?.textContent === '隔离验收项目'", 'second project');
  console.log('STEP second project');
  await assertNoError(win, 'second project');
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务' && document.body.textContent.includes('当前范围没有任务')", 'isolated task list');
  console.log('STEP isolated task list');
  await assertNoError(win, 'isolated task list');
  assert.doesNotMatch(await win.webContents.executeJavaScript("document.body.textContent"), /交付验收任务/);
  await capture(win, '25-isolated-project', shots);

  await nav(win, '身份');
  await waitFor(win, "document.querySelector('h1')?.textContent === '身份与连接'", 'identity switch');
  console.log('STEP identity switch');
  await assertNoError(win, 'identity switch');
  await win.webContents.executeJavaScript("[...document.querySelectorAll('button')].find(b => b.textContent === '切换身份').click()");
  await waitFor(win, "document.querySelector('h1')?.textContent === '身份与连接' && !document.body.textContent.includes('界面验收任务')", 'cleared identity');
  console.log('STEP cleared identity');
  await assertNoError(win, 'cleared identity');
  await capture(win, '26-switched-identity', shots);

  // -- 人批准留档：发布与撤回都要人批准并留档（换一个带批准权限的身份）--------------
  // 客户侧身份驱动不了发布与撤回（服务端直接拒），所以这段用一个带"人批准"权限的
  // 本地身份来跑，验证"批准人／批准时间／依据"真的落到记录里并显示出来。
  // 放在最后：带批准权限的身份能看到租户内全部东西，不能用它做跨项目隔离那��验证。
  await win.webContents.executeJavaScript(`(() => {
    const fields = document.querySelectorAll('input.field');
    fields[0].value = 'smoke'; fields[1].value = 'one-agent-ui-smoke-approver';
    [...document.querySelectorAll('button')].find(button => button.textContent === '验证并进入').click();
  })()`);
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'approver projects');
  console.log('STEP approver projects');
  await assertNoError(win, 'approver projects');
  assert.match(await win.webContents.executeJavaScript("document.body.textContent"), /smoke-admin/);
  await capture(win, '27-approver-projects', shots);
  await nav(win, '知识');
  await waitFor(win, "document.querySelector('h1')?.textContent === '知识与经验' && document.body.textContent.includes('验收任务先看差异再写回')", 'approver knowledge list');
  console.log('STEP approver knowledge list');
  await assertNoError(win, 'approver knowledge list');
  await rowAction(win, '验收任务先看差异再写回', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '验收任务先看差异再写回' && document.body.textContent.includes('批准发布')", 'approver knowledge detail');
  console.log('STEP approver knowledge detail');
  await assertNoError(win, 'approver knowledge detail');
  await capture(win, '28-approver-publish-review', shots);
  await win.webContents.executeJavaScript(`(() => {
    const field = (name) => { const row = [...document.querySelectorAll('label.formrow')].find(x => x.querySelector('span')?.textContent === name); return row.querySelector('input'); };
    field('批准依据').value = '本轮复核通过，人已确认';
    field('发布/撤回原因').value = '在另一任务上验证通过，批准发布';
    [...document.querySelectorAll('button')].find(b => b.textContent === '批准发布').click();
  })()`);
  await waitFor(win, "document.body.textContent.includes('已发布') && document.body.textContent.includes('人批准留档') && document.body.textContent.includes('smoke-admin')", 'published with approval record');
  console.log('STEP published with approval record');
  await assertNoError(win, 'published with approval record');
  await capture(win, '29-knowledge-published', shots);
  await win.webContents.executeJavaScript(`(() => {
    const field = (name) => { const row = [...document.querySelectorAll('label.formrow')].find(x => x.querySelector('span')?.textContent === name); return row.querySelector('input'); };
    field('批准依据').value = '发现反例，人已确认';
    field('发布/撤回原因').value = '反例已确认，撤回该条经验';
    [...document.querySelectorAll('button')].find(b => b.textContent === '撤回经验').click();
  })()`);
  await waitFor(win, "document.body.textContent.includes('已撤回') && document.body.textContent.includes('人批准留档')", 'revoked with approval record');
  console.log('STEP revoked with approval record');
  await assertNoError(win, 'revoked with approval record');
  assert.match(await win.webContents.executeJavaScript("document.body.textContent"), /不能再发布或撤回/);
  await capture(win, '30-knowledge-revoked', shots);
  // 相邻两屏必须互不相同：抓到旧帧时会出现连续两张相同。
  // （首屏与末屏都是"身份与连接"页，本来就相同，不参与比较。）
  for (let index = 1; index < shots.length; index += 1) {
    assert.notEqual(shots[index].digest, shots[index - 1].digest,
      `consecutive screens look identical: ${shots[index - 1].name} / ${shots[index].name}`);
  }
  const distinct = new Set(shots.map(shot => shot.digest)).size;
  console.log(`Electron UI smoke passed; ${shots.length} screens captured,`
    + ` ${distinct} distinct; evidence: ${output}`);
}

app.on('browser-window-created', (_event, win) => {
  win.webContents.on('console-message', (_event, _level, message) => {
    console.log(`[renderer] ${message}`);
  });
  win.webContents.once('did-finish-load', () => {
    // 总超时：卡住要失败并留下原因，不能一直挂着。
    const guard = setTimeout(() => {
      console.error('Electron UI smoke timed out');
      process.exitCode = 1;
      app.quit();
    }, 180000);
    run(win).then(() => { clearTimeout(guard); app.quit(); },
      error => { clearTimeout(guard); console.error(error); process.exitCode = 1; app.quit(); });
  });
});

require('./main.cjs');
