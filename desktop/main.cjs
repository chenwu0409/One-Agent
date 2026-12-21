const { app, BrowserWindow, clipboard, dialog, ipcMain, Menu, shell } = require('electron');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const fs = require('node:fs/promises');
const fsSync = require('node:fs');
const {spawn, spawnSync} = require('node:child_process');
const {recoverBackend: recoverWithRetries} = require('./backend_recovery.cjs');
const crypto = require('node:crypto');
const os = require('node:os');

// --------------------------------------------------------------------------
// 后台在哪、界面连哪
// --------------------------------------------------------------------------

const REPO_ROOT = path.resolve(__dirname, '..');
const PACKAGED = app.isPackaged;

// 验收脚本（界面冒烟、真机端到端）是用 `electron <脚本>.cjs` 起的，
// 它们 require 本文件来借用窗口与接口，但它们**不是**桌面应用本身：
// 不该抢单实例锁（会把真的应用挡在门外），也不该管后台的生死
// （后台是验收脚本自己准备好的）。
// 判据：Electron 启动时 argv[1] 是入口脚本；真的应用是 main.cjs 或打包后的可执行文件。
const ENTRY = process.argv[1] || '';
const HARNESS = !PACKAGED && /\.cjs$/i.test(ENTRY) && path.basename(ENTRY) !== 'main.cjs';

// 后台地址：验收脚本模式下用脚本给的后台（默认 8000，与旧行为一致）；
// 桌面应用模式下先空着，由看门人（复用或拉起）填上。
let backend = process.env.ONE_AGENT_WORKBENCH_URL || (HARNESS ? 'http://127.0.0.1:8000' : '');
let launchSession = null;   // 本次运行的一次性令牌（自己起的后台才有）
let backendChild = null;    // 自己拉起的后台进程
let backendRuntime = null;  // 运行时发现信息（端口、进程号、运行标识）
let startupError = null;
let win_updateHint = '';   // 后台比界面新时的提示（界面照常进入，但要看得见）
// 后台在**运行期**退出（崩了、被系统杀了）时的处置：
// - backendStopping：我们主动停的（退出应用），不算故障，不提示；
// - backendRecovering：正在自动拉起，别重复触发；
let backendStopping = false;
let backendRecovering = false;
// 自动拉起的次数与间隔（毫秒）：后台运行期崩了就按这个节奏重试，
// 重试用完了就如实告诉主人「没能拉起来」，不无限刷。
const RECOVER_ATTEMPTS = 3;
const RECOVER_DELAYS = [800, 2000, 5000];

function dataHome() {
  if (process.env.AP_HOME) return path.resolve(process.env.AP_HOME);
  return PACKAGED ? path.join(os.homedir(), '.one-agent') : path.join(REPO_ROOT, '.agent');
}

function discoveryFile() {
  return path.join(dataHome(), 'runtime', 'workbench-runtime.json');
}

function assertLoopbackOrigin(raw) {
  const parsed = new URL(raw);
  if (parsed.protocol !== 'http:' || !['127.0.0.1', 'localhost', '[::1]'].includes(parsed.hostname) ||
      parsed.username || parsed.password || parsed.pathname !== '/' || parsed.search || parsed.hash) {
    throw new Error('Workbench backend must be a plain loopback HTTP origin');
  }
  return raw;
}

// --------------------------------------------------------------------------
// 界面身份
// --------------------------------------------------------------------------

let token = null;
let tenant = null;

// 放行会在服务端一直等到规划完成：租户默认授权不是演练时，这一步要真的调模型，
// 二十秒不够。其余请求仍按二十秒算，免得界面卡住。
const REQUEST_TIMEOUTS = {releaseStart: 300000, resumeRun: 300000,
  testProvider: 60000, testModel: 60000, importAttachment: 120000};
let generation = 0;
let selectedFolder = null;
let workbenchWindow = null;

// --------------------------------------------------------------------------
// 界面入口
//
// 新界面是 React 版（desktop/ui，Vite 构建产物在 desktop/ui/dist/index.html）；
// 旧界面（desktop/renderer）先留着并存，方便随时回退。
// 优先加载新界面，没构建过就回退到旧界面。
// --------------------------------------------------------------------------
function rendererEntry() {
  const built = path.join(__dirname, 'ui', 'dist', 'index.html');
  if (fsSync.existsSync(built)) return built;
  return path.join(__dirname, 'renderer', 'index.html');
}

function assertRenderer(event) {
  if (!workbenchWindow || event.sender !== workbenchWindow.webContents ||
      event.senderFrame?.url !== pathToFileURL(rendererEntry()).href) {
    throw new Error('Only the workbench window may call this operation');
  }
}

function endpoint(name, params = {}) {
  const id = (key) => encodeURIComponent(String(params[key] || ''));
  const query = (...keys) => {
    const values = new URLSearchParams();
    for (const key of keys) if (params[key]) values.set(key, String(params[key]));
    const encoded = values.toString();
    return encoded ? `?${encoded}` : '';
  };
  // 工作台是客户侧界面：任务列表与任务详情一律取对外视图
  // （对外视图里有"有没有启动、有没有结束"这些状态字段）。
  const clientQuery = (...keys) => {
    const values = new URLSearchParams();
    values.set('view', 'client');
    for (const key of keys) if (params[key]) values.set(key, String(params[key]));
    return `?${values.toString()}`;
  };
  const routes = {
    me: ['GET', '/v1/me'],
    projects: ['GET', `/v3/workbench/projects${query('after')}`],
    createProject: ['POST', '/v3/workbench/projects'],
    // 换/绑项目的本机目录（裁决二：用户想迁时帮他迁）。
    bindProjectFolder: ['POST', `/v3/workbench/projects/${id('projectId')}/folder`],
    project: ['GET', `/v3/workbench/projects/${id('projectId')}`],
    conversations: ['GET', `/v3/workbench/projects/${id('projectId')}/conversations${query('after')}`],
    createConversation: ['POST', `/v3/workbench/projects/${id('projectId')}/conversations`],
    renameConversation: ['POST', `/v3/workbench/conversations/${id('conversationId')}/rename`],
    messages: ['GET', `/v3/workbench/conversations/${id('conversationId')}/messages?view=client`],
    // 这条会话碰过的文件（契约 v40 第四十节）。
    conversationFiles: ['GET', `/v3/workbench/conversations/${id('conversationId')}/files`],
    // 这条会话的待办清单与派出去的子任务（契约 v42 第四十二节）。
    conversationTodos: ['GET', `/v3/workbench/conversations/${id('conversationId')}/todos`],
    conversationSubtasks: ['GET', `/v3/workbench/conversations/${id('conversationId')}/subtasks`],
    // 这条会话的压缩状态与「压缩这段」（契约 v44 第四十四节）。
    conversationCompact: ['GET', `/v3/workbench/conversations/${id('conversationId')}/compact`],
    compactConversation: ['POST', `/v3/workbench/conversations/${id('conversationId')}/compact`],
    sendMessage: ['POST', `/v3/workbench/conversations/${id('conversationId')}/messages`],
    // 待批清单与下结论：界面要能显示"这一步要你批"，并把结论给回去。
    approvals: ['GET', `/v1/approvals${query('thread_id')}`],
    decideApproval: ['POST', `/v1/approvals/${id('approvalId')}`],
    // 记住的审批习惯（设置页看一眼；清掉后回到默认顺序）。
    approvalHabits: ['GET', '/v1/approval-habits'],
    clearApprovalHabits: ['DELETE', '/v1/approval-habits'],
    // 批完从断点继续跑（这一轮接着往下做，不重开一轮）。
    resumeRun: ['POST', `/v1/runs/${id('runId')}/resume`],
    tasks: ['GET', `/v3/tasks${clientQuery('project_id', 'after', 'section')}`],
    createTask: ['POST', '/v3/tasks'],
    task: ['GET', `/v3/tasks/${id('taskId')}?view=client`],
    // 归档与软删（契约 v46 第四十五节）：归档＝不摆在日常列表里；
    // 删除＝留痕的软删（记录还在，可另找入口翻出来）。
    archiveTask: ['POST', `/v3/workbench/tasks/${id('taskId')}/archive`],
    unarchiveTask: ['POST', `/v3/workbench/tasks/${id('taskId')}/unarchive`],
    deleteTask: ['DELETE', `/v3/workbench/tasks/${id('taskId')}`],
    restoreTask: ['POST', `/v3/workbench/tasks/${id('taskId')}/restore`],
    progress: ['GET', `/v3/workbench/tasks/${id('taskId')}/progress`],
    // 这个任务走到哪一步了（契约 v42 第四十二节）。
    taskSteps: ['GET', `/v3/workbench/tasks/${id('taskId')}/steps`],
    reviseTask: ['POST', `/v3/workbench/tasks/${id('taskId')}/revisions`],
    startRequests: ['GET', `/v3/workbench/tasks/${id('taskId')}/start-requests`],
    requestStart: ['POST', `/v3/workbench/tasks/${id('taskId')}/start-requests`],
    releaseStart: ['POST', `/v3/workbench/start-requests/${id('requestId')}/release`],
    approveWrite: ['POST', `/v3/workbench/tasks/${id('taskId')}/approve-write`],
    taskDecisions: ['GET', `/v3/workbench/tasks/${id('taskId')}/decisions`],
    // 推进配置（暂停／恢复用；契约 v24 第 24.6 节）。
    continuations: ['GET', `/v3/tasks/${id('taskId')}/continuations`],
    stopContinuation: ['POST', `/v3/continuations/${id('continuationId')}/stop`],
    resumeContinuation: ['POST', `/v3/continuations/${id('continuationId')}/resume`],
    recordDecision: ['POST', `/v3/workbench/tasks/${id('taskId')}/decisions`],
    decisions: ['GET', `/v3/workbench/decisions${query('project_id', 'after')}`],
    runs: ['GET', `/v3/tasks/${id('taskId')}/runs?view=client`],
    stopRun: ['POST', `/v3/runs/${id('runId')}/stop`],
    deliveries: ['GET', `/v3/runs/${id('runId')}/deliveries?view=client`],
    deliveryReview: ['GET', `/v3/workbench/deliveries/${id('deliveryId')}/review`],
    acceptDelivery: ['POST', `/v3/workbench/deliveries/${id('deliveryId')}/accept`],
    uploads: ['GET', `/v3/uploads${query('after', 'project_id')}`],
    createUpload: ['POST', '/v3/uploads'],
    upload: ['GET', `/v3/uploads/${id('uploadId')}`],
    revokeUpload: ['DELETE', `/v3/uploads/${id('uploadId')}`],
    deletions: ['GET', `/v3/uploads/${id('uploadId')}/deletions`],
    files: ['GET', `/v3/workbench/projects/${id('projectId')}/files${query('path')}`],
    importAttachment: ['POST', `/v3/workbench/projects/${id('projectId')}/attachments`],
    preview: ['GET', `/v3/workbench/projects/${id('projectId')}/files/preview?path=${encodeURIComponent(String(params.path || ''))}`],
    // 附件缩略图：项目内相对路径 → data URL（契约 v32 第 32.2 条）。
    projectImage: ['GET', `/v3/workbench/projects/${id('projectId')}/files/image?path=${encodeURIComponent(String(params.path || ''))}`],
    proposal: ['POST', `/v3/workbench/projects/${id('projectId')}/file-proposals`],
    getProposal: ['GET', `/v3/workbench/file-proposals/${id('proposalId')}`],
    applyProposal: ['POST', `/v3/workbench/file-proposals/${id('proposalId')}/apply`],
    knowledgeCandidates: ['GET', '/v3/knowledge/candidates?view=client'],
    knowledgeExperiences: ['GET', '/v3/knowledge/experiences?view=client'],
    knowledgeCandidate: ['GET', `/v3/knowledge/candidates/${id('candidateId')}?view=client`],
    knowledgeExperience: ['GET', `/v3/knowledge/experiences/${id('candidateId')}?view=client`],
    publishKnowledge: ['POST', `/v3/knowledge/candidates/${id('candidateId')}/publish`],
    revokeKnowledge: ['POST', `/v3/knowledge/candidates/${id('candidateId')}/revoke`],
    // 经验闭环的两个入口（阶段二）：提报、试用登记。
    proposeKnowledge: ['POST', '/v3/knowledge/candidates'],
    trialKnowledge: ['POST', `/v3/knowledge/candidates/${id('candidateId')}/trials`],
    knowledgeTrials: ['GET', `/v3/knowledge/candidates/${id('candidateId')}/trials`],
    // 内部视图只用来知道"这条候选是从哪个任务提的"（试用目标不能是它自己）。
    knowledgeCandidateInternal: ['GET', `/v3/knowledge/candidates/${id('candidateId')}?view=internal`],
    // 模型目录与接入信息：设置页加模型、输入框下方选模型都走这几条。
    models: ['GET', '/v1/models'],
    testModel: ['POST', '/v1/models/test'],
    addCustomModel: ['POST', '/v1/models/custom'],
    // 设置页两个配置位：服务来源（地址+密钥）与模型（只填模型名）。
    testProvider: ['POST', '/v1/providers/test'],
    registerModel: ['POST', '/v1/models'],
    setCredential: ['POST', '/v1/credentials'],
    clearCredential: ['DELETE', `/v1/credentials/${id('provider')}`],
  };
  if (!Object.hasOwn(routes, name)) throw new Error('Operation is not available in this workbench');
  return routes[name];
}

async function call(name, params = {}, body = undefined) {
  if (!token || !tenant) throw new Error('请先连接个人令牌');
  const started = generation;
  const [method, route] = endpoint(name, params);
  if (name === 'createProject' && body?.root && body.root !== selectedFolder) {
    throw new Error('项目目录必须通过本机目录选择框选定');
  }
  if (name === 'bindProjectFolder' && body?.path && body.path !== selectedFolder) {
    throw new Error('项目目录必须通过本机目录选择框选定');
  }
  const response = await fetch(new URL(route, backend), {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      'X-Ap-Tenant': tenant,
      ...(body === undefined ? {} : {'Content-Type': 'application/json'}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(REQUEST_TIMEOUTS[name] || 20000),
  });
  if (started !== generation) throw new Error('身份已切换，旧请求已丢弃');
  const result = await response.json().catch(() => ({}));
  if (response.status === 401) {
    token = null;
    tenant = null;
    generation++;
    throw new Error('AUTH_EXPIRED');
  }
  if (!response.ok) throw new Error(result.message || result.detail?.message || `请求失败（${response.status}）`);
  if (name === 'createProject') selectedFolder = null;
  if (name === 'bindProjectFolder') selectedFolder = null;
  return result;
}

ipcMain.handle('workbench:connect', async (event, credentials) => {
  assertRenderer(event);
  token = null;
  tenant = null;
  generation++;
  selectedFolder = null;
  const candidate = String(credentials?.token || '').trim();
  const tenantId = String(credentials?.tenant || '').trim();
  if (!candidate || !/^[A-Za-z0-9_-]{1,100}$/.test(tenantId)) throw new Error('请输入有效的租户和个人令牌');
  token = candidate;
  tenant = tenantId;
  try {
    const profile = await call('me');
    if (profile.tenant !== tenantId || !profile.principal || !Array.isArray(profile.scopes)) {
      throw new Error('服务返回的身份与所选租户不一致');
    }
    return profile;
  }
  catch (error) { token = null; tenant = null; generation++; throw error; }
});
ipcMain.handle('workbench:disconnect', (event) => { assertRenderer(event); token = null; tenant = null; selectedFolder = null; generation++; });
ipcMain.handle('workbench:call', (event, name, params, body) => { assertRenderer(event); return call(name, params, body); });

// --------------------------------------------------------------------------
// 会话状态推送（只读 SSE）：界面据此自动刷新，不用手点"刷新回复"。
// --------------------------------------------------------------------------

let streamAbort = null;

function stopStream() {
  if (streamAbort) {
    try { streamAbort.abort(); } catch { /* 已经结束了 */ }
    streamAbort = null;
  }
}

ipcMain.handle('workbench:stream-stop', (event) => { assertRenderer(event); stopStream(); });

ipcMain.handle('workbench:stream', async (event, conversationId) => {
  assertRenderer(event);
  stopStream();
  const id = String(conversationId || '').trim();
  if (!id) throw new Error('没有会话可订阅');
  if (!token || !tenant) throw new Error('请先连接个人令牌');
  const controller = new AbortController();
  streamAbort = controller;
  const started = generation;
  const send = (type, payload) => {
    if (!workbenchWindow || workbenchWindow.isDestroyed()) return;
    workbenchWindow.webContents.send('workbench:stream-event', {type, payload});
  };
  try {
    const response = await fetch(
      new URL(`/v3/workbench/conversations/${encodeURIComponent(id)}/stream`, backend),
      {
        headers: {Authorization: `Bearer ${token}`, 'X-Ap-Tenant': tenant},
        signal: controller.signal,
      });
    if (!response.ok || !response.body) {
      send('error', {message: `订阅失败（${response.status}）`});
      return;
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    for (;;) {
      const {done, value} = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, {stream: true});
      let cut = buffer.indexOf('\n\n');
      while (cut !== -1) {
        const chunk = buffer.slice(0, cut);
        buffer = buffer.slice(cut + 2);
        const dataLine = chunk.split('\n').find(line => line.startsWith('data:'));
        if (dataLine) {
          try { send('conversation', JSON.parse(dataLine.slice(5).trim())); }
          catch { /* 不是 JSON 的心跳，忽略 */ }
        }
        cut = buffer.indexOf('\n\n');
      }
    }
    send('end', {});
  } catch (error) {
    if (controller.signal.aborted) return;
    if (started !== generation) return;
    send('error', {message: error.message || String(error)});
  } finally {
    if (streamAbort === controller) streamAbort = null;
  }
});
ipcMain.handle('workbench:folder', async (event) => {
  assertRenderer(event);
  const result = await dialog.showOpenDialog({properties: ['openDirectory']});
  selectedFolder = result.canceled ? null : result.filePaths[0];
  return selectedFolder;
});
ipcMain.handle('workbench:upload-file', async (event) => {
  assertRenderer(event);
  const result = await dialog.showOpenDialog({properties: ['openFile']});
  if (result.canceled) return null;
  const selected = result.filePaths[0];
  const stat = await fs.stat(selected);
  if (!stat.isFile() || stat.size > 10 * 1024 * 1024) throw new Error('只支持不超过 10 MB 的普通文件');
  return {filename: path.basename(selected), content_base64: (await fs.readFile(selected)).toString('base64')};
});
ipcMain.handle('workbench:clipboard-files', async (event) => {
  assertRenderer(event);
  const out = [];
  // 剪贴板里的图片（截图、别处复制的图）。
  try {
    const image = clipboard.readImage();
    if (image && !image.isEmpty()) {
      const png = image.toPNG();
      if (png && png.length) {
        out.push({
          filename: `粘贴图片-${Date.now()}.png`,
          content_base64: png.toString('base64'),
        });
      }
    }
  } catch { /* 剪贴板里没有图片 */ }
  // 剪贴板里的文件（从资源管理器复制文件）。
  try {
    const raw = clipboard.readBuffer('fileName');
    if (raw && raw.length) {
      const picked = raw.toString('utf8').replace(/^"|"$/g, '').trim();
      if (picked) {
        const stat = await fs.stat(picked);
        if (stat.isFile() && stat.size <= 10 * 1024 * 1024) {
          out.push({
            filename: path.basename(picked),
            content_base64: (await fs.readFile(picked)).toString('base64'),
          });
        }
      }
    }
  } catch { /* 剪贴板里没有文件 */ }
  return out;
});
ipcMain.handle('workbench:download-upload', async (event, uploadId, filename) => {
  assertRenderer(event);
  if (!token || !tenant || !/^[a-f0-9]{32}$/i.test(String(uploadId))) throw new Error('无效资料编号或身份');
  const chosen = await dialog.showSaveDialog(workbenchWindow, {defaultPath: path.basename(String(filename || '资料'))});
  if (chosen.canceled || !chosen.filePath) return {saved: false};
  const started = generation;
  const response = await fetch(new URL(`/v3/uploads/${uploadId}/content`, backend), {
    headers: {Authorization: `Bearer ${token}`, 'X-Ap-Tenant': tenant},
    signal: AbortSignal.timeout(20000),
  });
  if (started !== generation) throw new Error('身份已切换，旧请求已丢弃');
  if (response.status === 401) { token = null; tenant = null; generation++; throw new Error('AUTH_EXPIRED'); }
  if (!response.ok) throw new Error(`资料调取失败（${response.status}）`);
  const bytes = Buffer.from(await response.arrayBuffer());
  if (bytes.length > 10 * 1024 * 1024) throw new Error('资料超过桌面端下载上限');
  if (started !== generation) throw new Error('身份已切换，旧请求已丢弃');
  await fs.writeFile(chosen.filePath, bytes, {flag: 'wx'});
  return {saved: true, filename: path.basename(chosen.filePath)};
});

// --------------------------------------------------------------------------
// 右侧预览面板：本地已落盘文件、公开网页（契约 v29 第 29.3 节）
// --------------------------------------------------------------------------

// 面板一次最多显示这么多字符：够看一份文档，又不至于把窗口卡住。
const PREVIEW_MAX_CHARS = 200000;

// 本机兜底预览：图片后缀 → MIME（图片直接给 data URL，界面摆图）。
const LOCAL_IMAGE_MIME = {
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.gif': 'image/gif',
  '.webp': 'image/webp',
  '.bmp': 'image/bmp',
};

function isPublicHost(hostname) {
  // 只看公开网页：本机与内网地址不在面板里打开（别把内网页面拉回来显示）。
  const host = String(hostname || '').toLowerCase().replace(/^\[|\]$/g, '');
  if (!host) return false;
  if (host === 'localhost' || host.endsWith('.localhost') || host.endsWith('.local')) return false;
  if (/^(127\.|10\.|192\.168\.|169\.254\.|0\.)/.test(host)) return false;
  if (/^172\.(1[6-9]|2\d|3[01])\./.test(host)) return false;
  if (host === '::1' || /^(fc|fd|fe80)/.test(host)) return false;
  return true;
}

function htmlToText(html) {
  // 网页正文只看文字：去掉脚本、样式与标签，段落之间留空行。
  const text = String(html || '')
    .replace(/<script[\s\S]*?<\/script>/gi, ' ')
    .replace(/<style[\s\S]*?<\/style>/gi, ' ')
    .replace(/<!--[\s\S]*?-->/g, ' ')
    .replace(/<\/(p|div|li|tr|h[1-6]|section|article|br)>/gi, '\n')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;/gi, "'")
    .replace(/[ \t]+/g, ' ')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
  return text;
}

function pageTitle(html, fallback) {
  const match = /<title[^>]*>([\s\S]*?)<\/title>/i.exec(String(html || ''));
  if (!match) return fallback;
  const title = htmlToText(match[1]).replace(/\s+/g, ' ').trim();
  return title || fallback;
}

ipcMain.handle('workbench:preview-local-file', async (event, rawPath) => {
  assertRenderer(event);
  const target = String(rawPath || '').trim();
  if (!target) throw new Error('没有给出文件路径');
  if (!path.isAbsolute(target)) throw new Error('只支持绝对路径');
  const stat = await fs.stat(target).catch(() => null);
  if (!stat || !stat.isFile()) throw new Error('文件不存在');
  if (stat.size > 8 * 1024 * 1024) throw new Error('文件太大，右侧面板摆不下');
  const buffer = await fs.readFile(target);
  // 图片：直接给 data URL，界面摆图（契约 v33 第 33.4 条）。
  const mime = LOCAL_IMAGE_MIME[path.extname(target).toLowerCase()];
  if (mime) {
    return {
      path: target,
      content: '',
      truncated: false,
      dataUrl: `data:${mime};base64,${buffer.toString('base64')}`,
    };
  }
  if (buffer.includes(0)) {
    // 项目内的文件由后台读（PDF／Word 都能抽正文）；这里只是本机兜底，
    // 只能读文本——说清楚，别让人以为是"文件坏了"。
    throw new Error('这是二进制文件，本机兜底只能读文本；项目目录里的 PDF／Word 由后台抽正文');
  }
  const content = buffer.toString('utf8');
  return {
    path: target,
    content: content.slice(0, PREVIEW_MAX_CHARS),
    truncated: content.length > PREVIEW_MAX_CHARS,
  };
});

ipcMain.handle('workbench:check-external-url', async (event, rawUrl) => {
  assertRenderer(event);
  // 内置浏览器（契约 v30 第 30.5 节）：面板里直接开网页之前，
  // 先按同一把尺子量一遍——只 http/https、只公开地址，本机与内网不放进来。
  const url = new URL(String(rawUrl || '').trim());
  if (url.protocol !== 'http:' && url.protocol !== 'https:') throw new Error('只支持 http/https 网址');
  if (!isPublicHost(url.hostname)) throw new Error('这个地址是本机或内网，不在面板里打开');
  return {ok: true, url: url.toString()};
});

ipcMain.handle('workbench:preview-url', async (event, rawUrl) => {
  assertRenderer(event);
  const url = new URL(String(rawUrl || '').trim());
  if (url.protocol !== 'http:' && url.protocol !== 'https:') throw new Error('只支持 http/https 网址');
  if (!isPublicHost(url.hostname)) throw new Error('这个地址是本机或内网，不在右侧面板里打开');
  const response = await fetch(url.toString(), {
    redirect: 'follow',
    headers: {'User-Agent': 'OneAgent-Workbench/1.0'},
    signal: AbortSignal.timeout(20000),
  });
  const type = String(response.headers.get('content-type') || '');
  const text = Buffer.from(await response.arrayBuffer()).toString('utf8');
  const isHtml = /text\/html/i.test(type) || /^\s*<!doctype html/i.test(text);
  const content = isHtml ? htmlToText(text) : text;
  return {
    url: url.toString(),
    title: isHtml ? pageTitle(text, url.hostname) : url.hostname,
    content: content.slice(0, PREVIEW_MAX_CHARS),
    truncated: content.length > PREVIEW_MAX_CHARS,
    isHtml,
  };
});

ipcMain.handle('workbench:open-external', async (event, rawUrl) => {
  assertRenderer(event);
  const url = new URL(String(rawUrl || '').trim());
  if (url.protocol !== 'http:' && url.protocol !== 'https:') throw new Error('只支持 http/https 网址');
  await shell.openExternal(url.toString());
  return {opened: true};
});

// --------------------------------------------------------------------------
// 启动后台（主进程当后台的看门人）
// --------------------------------------------------------------------------

function pythonCommand() {
  if (process.env.ONE_AGENT_PYTHON) return process.env.ONE_AGENT_PYTHON;
  if (PACKAGED) {
    const bundled = path.join(process.resourcesPath, 'backend', process.platform === 'win32' ? 'python.exe' : 'bin/python3');
    if (fsSync.existsSync(bundled)) return bundled;
    throw new Error('安装包里没有找到后台运行时（backend/python）。请重新安装最新版本。');
  }
  const win = path.join(REPO_ROOT, '.venv', 'Scripts', 'python.exe');
  const posix = path.join(REPO_ROOT, '.venv', 'bin', 'python');
  if (fsSync.existsSync(win)) return win;
  if (fsSync.existsSync(posix)) return posix;
  throw new Error('没找到 Python 运行环境（.venv）。请在项目目录安装依赖后再启动。');
}

function backendCwd() {
  return PACKAGED ? path.join(process.resourcesPath, 'backend') : REPO_ROOT;
}

function readDiscovery() {
  try {
    const data = JSON.parse(fsSync.readFileSync(discoveryFile(), 'utf8'));
    return data && typeof data === 'object' ? data : null;
  } catch { return null; }
}

function alive(pid) {
  if (!Number.isInteger(pid) || pid <= 0) return false;
  try { process.kill(pid, 0); return true; } catch (error) { return error.code === 'EPERM'; }
}

async function waitForHealth(origin, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  let lastError = '后台没有回应';
  while (Date.now() < deadline) {
    try {
      const response = await fetch(new URL('/v1/meta', origin), {signal: AbortSignal.timeout(2000)});
      if (response.ok) return await response.json();
      lastError = `后台回了 ${response.status}`;
    } catch (error) {
      lastError = error.message || String(error);
    }
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  throw new Error(`后台健康检查没通过：${lastError}`);
}

async function waitForDiscovery(launchId, timeoutMs) {
  // 按本次运行标识认自己的后台：Windows 上启动器会再起一个真解释器，
  // 直接起的那个进程号跟真正干活的进程号对不上。
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const info = readDiscovery();
    if (info && String(info.launchId || '') === String(launchId)) return info;
    await new Promise((resolve) => setTimeout(resolve, 150));
  }
  return null;
}

/** 已经在跑的健康后台可以直接接着用（不是自己起的，退出时不带走它）。 */
async function findRunningBackend() {
  const info = readDiscovery();
  if (!info || !alive(Number(info.pid)) || !info.port) return null;
  const origin = `http://127.0.0.1:${info.port}`;
  try {
    const meta = await waitForHealth(origin, 2000);
    return {info, origin, meta};
  } catch { return null; }
}

/**
 * 拉起后台并盯住它的生死。
 *
 * 启动期：健康检查没过就当失败抛出去（启动阶段的问题由界面报错）。
 * 运行期：后台自己退了（崩了、被系统杀了）——**不当作"应用退出了"**，
 * 而是通知界面「后台停了」，并按有界的节奏自动拉起（契约 v67 第六十七节）。
 */
async function startBackend() {
  const python = pythonCommand();
  const launchToken = crypto.randomBytes(24).toString('hex');
  const launchId = crypto.randomBytes(12).toString('hex');
  const launchTenant = (process.env.ONE_AGENT_TENANT || 'default').trim() || 'default';
  const env = {...process.env, AP_LAUNCH_TOKEN: launchToken, AP_LAUNCH_TENANT: launchTenant,
    AP_LAUNCH_ID: launchId};
  if (!env.AP_HOME) env.AP_HOME = dataHome();
  if (PACKAGED) env.AP_DISTRIBUTED = '1';
  const logDir = path.join(dataHome(), 'logs');
  await fs.mkdir(logDir, {recursive: true});
  const errStream = fsSync.createWriteStream(path.join(logDir, 'backend.err.log'), {flags: 'a'});
  const child = spawn(python, ['-m', 'apcore.desktop'], {
    cwd: backendCwd(),
    env,
    stdio: ['ignore', 'ignore', 'pipe'],
    windowsHide: true,
  });
  child.stderr.pipe(errStream);
  backendChild = child;

  // 起来了之后它再退，就是"运行期退出"——走自动拉起那条路。
  let settled = false;
  const failed = new Promise((_, reject) => {
    child.once('exit', (code) => {
      if (settled) {
        handleBackendExit(code);
        return;
      }
      reject(new Error(`后台没起来就退出了（退出码 ${code}）。日志在 ${path.join(logDir, 'backend.err.log')}`));
    });
  });
  const info = await Promise.race([waitForDiscovery(launchId, 20000), failed]);
  if (!info) throw new Error('后台没有写出运行时发现信息，不提供服务。请看数据目录 logs 里的日志。');
  const origin = `http://127.0.0.1:${info.port}`;
  const meta = await Promise.race([waitForHealth(origin, 30000), failed]);
  settled = true;
  backendRuntime = info;
  launchSession = {tenant: info.tenant || launchTenant, token: info.authToken || launchToken};
  return {origin, meta, info};
}

/** 把后台状态推给界面（界面据此在消息区提示）。 */
function notifyBackendStatus(payload) {
  if (!workbenchWindow || workbenchWindow.isDestroyed()) return;
  workbenchWindow.webContents.send('workbench:backend-status', payload);
}

/**
 * 后台在**运行期**退出了。
 *
 * 处置（契约 v67 第六十七节）：
 * - 是我们自己停的（退出应用）→ 不提示、不拉起；
 * - 否则先告诉界面"后台停了，正在重连"，再按有界次数自动拉起；
 * - 拉起来了 → 告诉界面"已恢复"，界面自己重连（令牌换了，得重新连）；
 * - 试完还不行 → 如实告诉界面"没能拉起来"，不再无限重试。
 */
function handleBackendExit(code) {
  if (backendStopping) return;
  if (backendRecovering) return;
  backendChild = null;
  // 退出的是**我们拉起的那个进程**，不一定等于"后台服务没了"：
  // Windows 上启动器有时会自己退出、真正的解释器还在接着服务。
  // 所以先问一句：现在还答不答话？答得上来就当没事发生。
  const origin = backend;
  if (origin) {
    fetch(new URL('/v1/meta', origin), {signal: AbortSignal.timeout(2000)})
      .then((response) => {
        if (!response.ok) throw new Error(`后台回了 ${response.status}`);
        // 服务还在：只是拉起它的那个壳退出了，不必打扰主人。
      })
      .catch(() => {
        if (backendStopping || backendRecovering) return;
        beginRecovery(code);
      });
    return;
  }
  beginRecovery(code);
}

function beginRecovery(code) {
  if (backendRecovering) return;
  backendRecovering = true;
  notifyBackendStatus({
    state: 'exited',
    message: `后台服务已停止（退出码 ${code ?? '未知'}），正在自动重新拉起…`,
  });
  void recoverBackend();
}

async function recoverBackend() {
  // 旧的一次性令牌（自己拉起后台时发的）随后台一起没了；
  // 主人自己填的个人令牌在令牌台账里存着，重启后台后照样有效。
  const previousLaunchToken = launchSession?.token || '';
  // 重试的节奏与上限放在独立模块里（backend_recovery.cjs），
  // 单元测试不必起一整个窗口就能验这套节奏。
  const result = await recoverWithRetries({
    attempts: RECOVER_ATTEMPTS,
    delays: RECOVER_DELAYS,
    shouldStop: () => backendStopping,
    start: async () => {
      const started = await startBackend();
      backend = started.origin;
      // 用的是一次性令牌的话，换成新后台发的那一枚——主人不用重新登一遍。
      if (previousLaunchToken && token === previousLaunchToken && launchSession?.token) {
        token = launchSession.token;
        tenant = launchSession.tenant || tenant;
      }
      return started;
    },
  });
  backendRecovering = false;
  if (result.ok) {
    notifyBackendStatus({
      state: 'restarted',
      message: '后台服务已重新拉起，正在恢复连接…',
    });
    return;
  }
  if (result.stopped) return;
  notifyBackendStatus({
    state: 'failed',
    message: `后台服务没能自动拉起：${result.error?.message || result.error || '未知原因'}。请重启工作台。`,
  });
}

/** 版本握手：界面比后台新 → 明确拒绝；界面比后台旧 → 允许但提示更新。 */
function compareVersions(left, right) {
  const parse = (value) => String(value || '0').split('.').map((part) => Number.parseInt(part, 10) || 0);
  const a = parse(left);
  const b = parse(right);
  for (let index = 0; index < Math.max(a.length, b.length); index += 1) {
    const diff = (a[index] || 0) - (b[index] || 0);
    if (diff !== 0) return diff > 0 ? 1 : -1;
  }
  return 0;
}

function checkVersionHandshake(meta) {
  const appVersion = app.getVersion();
  const backendVersion = String(meta?.release_version || '');
  if (!backendVersion) return {appVersion, backendVersion, updateAvailable: false};
  const order = compareVersions(appVersion, backendVersion);
  if (order > 0) {
    throw new Error(`界面版本 ${appVersion} 比后台版本 ${backendVersion} 新。请更新 One Agent 工作台后再打开，不做降级凑合。`);
  }
  return {appVersion, backendVersion, updateAvailable: order < 0};
}

async function ensureBackend() {
  if (process.env.ONE_AGENT_WORKBENCH_URL) {
    // 明确指定了外部后台：接着用，不接管它的生死。
    backend = assertLoopbackOrigin(process.env.ONE_AGENT_WORKBENCH_URL);
    const meta = await waitForHealth(backend, 5000);
    return {origin: backend, meta};
  }
  const running = await findRunningBackend();
  if (running) {
    backend = running.origin;
    backendRuntime = running.info;
    launchSession = running.info.authToken
      ? {tenant: running.info.tenant || 'default', token: running.info.authToken}
      : null;
    return {origin: backend, meta: running.meta};
  }
  const started = await startBackend();
  backend = started.origin;
  return started;
}

// --------------------------------------------------------------------------
// 窗口
// --------------------------------------------------------------------------

function createWindow() {
  // 菜单栏：默认的 File / Edit / View / Window 一般用不上，一律不挂出来
  // （OpenCode 在 Windows 上就是按平台把这些菜单藏掉的）。复制粘贴等快捷键照常可用。
  Menu.setApplicationMenu(null);
  const win = new BrowserWindow({
    width: 1280, height: 800, minWidth: 1024, minHeight: 680,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      // 内置浏览器：右侧面板里直接开网页（契约 v30 第 30.5 节）。
      // 开的地址先经主进程量过（只 http/https、只公开地址）；
      // webview 自己不带 preload、不带 node 权限，它只是个"看网页"的地方。
      webviewTag: true,
    },
  });
  workbenchWindow = win;
  win.loadFile(rendererEntry());
  win.webContents.setWindowOpenHandler(() => ({action: 'deny'}));
  win.webContents.on('will-navigate', (event) => event.preventDefault());
  win.webContents.session.setPermissionRequestHandler((_wc, _permission, callback) => callback(false));
}

// --------------------------------------------------------------------------
// 生命周期：单实例、谁起谁关
// --------------------------------------------------------------------------

if (HARNESS) {
  // 验收脚本模式：后台是脚本自己准备的，这里只开窗口。
  app.whenReady().then(() => { createWindow(); });
} else {
  const gotLock = app.requestSingleInstanceLock();
  if (!gotLock) {
    // 已经有实例在跑：把它的窗口叫到前面来，然后自己退出。
    app.quit();
  } else {
    app.on('second-instance', () => {
      if (!workbenchWindow) return;
      if (workbenchWindow.isMinimized()) workbenchWindow.restore();
      workbenchWindow.show();
      workbenchWindow.focus();
    });

    app.whenReady().then(async () => {
      try {
        const started = await ensureBackend();
        const handshake = checkVersionHandshake(started.meta);
        if (handshake.updateAvailable) {
          win_updateHint = `后台版本 ${handshake.backendVersion} 比界面新，建议更新桌面应用。`;
        }
        createWindow();
      } catch (error) {
        startupError = error;
        dialog.showErrorBox('One Agent 工作台没能启动', String(error?.message || error));
        app.quit();
      }
    });
  }
}

ipcMain.handle('workbench:runtime-info', (event) => {
  assertRenderer(event);
  return {
    appVersion: app.getVersion(),
    backendOrigin: backend,
    backendVersion: backendRuntime?.releaseVersion || '',
    runtimeId: backendRuntime?.runtimeId || '',
    updateHint: win_updateHint,
    startupError: startupError ? String(startupError.message || startupError) : '',
  };
});

ipcMain.handle('workbench:launch-session', (event) => {
  assertRenderer(event);
  return launchSession;
});

function stopBackend() {
  // 这是"我们自己停的"——不算故障，不提示、也不自动拉起。
  backendStopping = true;
  if (!backendChild) return;
  const child = backendChild;
  backendChild = null;
  // Windows 上启动器进程会再起一个真解释器，杀掉整棵树才算真的带走。
  try {
    if (process.platform === 'win32') {
      spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], {stdio: 'ignore', windowsHide: true});
    } else {
      child.kill('SIGTERM');
    }
  } catch { /* 已经退出了 */ }
  // 后台自己也会删运行时发现信息；这里只在它没删干净时兜底，
  // 而且只在运行标识与本次运行标识都对得上时才删（不碰别人的）。
  const info = backendRuntime;
  if (info && info.runtimeId) {
    try {
      const current = readDiscovery();
      if (current && String(current.runtimeId) === String(info.runtimeId) &&
          String(current.launchId || '') === String(info.launchId || '')) {
        fsSync.unlinkSync(discoveryFile());
      }
    } catch { /* 删不掉就算了，下次启动会覆盖 */ }
  }
}

app.on('before-quit', stopBackend);
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
