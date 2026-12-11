const { app, BrowserWindow, dialog, ipcMain } = require('electron');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const fs = require('node:fs/promises');

const backend = process.env.ONE_AGENT_WORKBENCH_URL || 'http://127.0.0.1:8000';
const parsed = new URL(backend);
if (parsed.protocol !== 'http:' || !['127.0.0.1', 'localhost', '[::1]'].includes(parsed.hostname) ||
    parsed.username || parsed.password || parsed.pathname !== '/' || parsed.search || parsed.hash) {
  throw new Error('Workbench backend must be a plain loopback HTTP origin');
}

let token = null;
let tenant = null;

// 放行会在服务端一直等到规划完成：租户默认授权不是演练时，这一步要真的调模型，
// 二十秒不够。其余请求仍按二十秒算，免得界面卡住。
const REQUEST_TIMEOUTS = {releaseStart: 300000};
let generation = 0;
let selectedFolder = null;
let workbenchWindow = null;

function assertRenderer(event) {
  if (!workbenchWindow || event.sender !== workbenchWindow.webContents ||
      event.senderFrame?.url !== pathToFileURL(path.join(__dirname, 'renderer', 'index.html')).href) {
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
  const routes = {
    me: ['GET', '/v1/me'],
    projects: ['GET', `/v3/workbench/projects${query('after')}`],
    createProject: ['POST', '/v3/workbench/projects'],
    project: ['GET', `/v3/workbench/projects/${id('projectId')}`],
    conversations: ['GET', `/v3/workbench/projects/${id('projectId')}/conversations${query('after')}`],
    createConversation: ['POST', `/v3/workbench/projects/${id('projectId')}/conversations`],
    messages: ['GET', `/v3/workbench/conversations/${id('conversationId')}/messages`],
    sendMessage: ['POST', `/v3/workbench/conversations/${id('conversationId')}/messages`],
    tasks: ['GET', `/v3/tasks${query('project_id', 'after')}`],
    createTask: ['POST', '/v3/tasks'],
    task: ['GET', `/v3/tasks/${id('taskId')}`],
    progress: ['GET', `/v3/workbench/tasks/${id('taskId')}/progress`],
    reviseTask: ['POST', `/v3/workbench/tasks/${id('taskId')}/revisions`],
    startRequests: ['GET', `/v3/workbench/tasks/${id('taskId')}/start-requests`],
    requestStart: ['POST', `/v3/workbench/tasks/${id('taskId')}/start-requests`],
    releaseStart: ['POST', `/v3/workbench/start-requests/${id('requestId')}/release`],
    taskDecisions: ['GET', `/v3/workbench/tasks/${id('taskId')}/decisions`],
    recordDecision: ['POST', `/v3/workbench/tasks/${id('taskId')}/decisions`],
    decisions: ['GET', `/v3/workbench/decisions${query('project_id', 'after')}`],
    runs: ['GET', `/v3/tasks/${id('taskId')}/runs?view=client`],
    stopRun: ['POST', `/v3/runs/${id('runId')}/stop`],
    deliveries: ['GET', `/v3/runs/${id('runId')}/deliveries?view=client`],
    deliveryReview: ['GET', `/v3/workbench/deliveries/${id('deliveryId')}/review`],
    acceptDelivery: ['POST', `/v3/workbench/deliveries/${id('deliveryId')}/accept`],
    uploads: ['GET', `/v3/uploads${query('after')}`],
    createUpload: ['POST', '/v3/uploads'],
    upload: ['GET', `/v3/uploads/${id('uploadId')}`],
    revokeUpload: ['DELETE', `/v3/uploads/${id('uploadId')}`],
    deletions: ['GET', `/v3/uploads/${id('uploadId')}/deletions`],
    files: ['GET', `/v3/workbench/projects/${id('projectId')}/files${query('path')}`],
    preview: ['GET', `/v3/workbench/projects/${id('projectId')}/files/preview?path=${encodeURIComponent(String(params.path || ''))}`],
    proposal: ['POST', `/v3/workbench/projects/${id('projectId')}/file-proposals`],
    getProposal: ['GET', `/v3/workbench/file-proposals/${id('proposalId')}`],
    applyProposal: ['POST', `/v3/workbench/file-proposals/${id('proposalId')}/apply`],
    knowledgeCandidates: ['GET', '/v3/knowledge/candidates?view=client'],
    knowledgeExperiences: ['GET', '/v3/knowledge/experiences?view=client'],
    knowledgeCandidate: ['GET', `/v3/knowledge/candidates/${id('candidateId')}?view=client`],
    knowledgeExperience: ['GET', `/v3/knowledge/experiences/${id('candidateId')}?view=client`],
    publishKnowledge: ['POST', `/v3/knowledge/candidates/${id('candidateId')}/publish`],
    revokeKnowledge: ['POST', `/v3/knowledge/candidates/${id('candidateId')}/revoke`],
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

function createWindow() {
  const win = new BrowserWindow({
    width: 1280, height: 800, minWidth: 1024, minHeight: 680,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  workbenchWindow = win;
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  win.webContents.setWindowOpenHandler(() => ({action: 'deny'}));
  win.webContents.on('will-navigate', (event) => event.preventDefault());
  win.webContents.session.setPermissionRequestHandler((_wc, _permission, callback) => callback(false));
}

app.whenReady().then(createWindow);
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
