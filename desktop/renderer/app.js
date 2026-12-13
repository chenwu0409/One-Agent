const root = document.getElementById('app');
const state = {identity: null, page: 'identity', projects: [], projectsCursor: null,
  project: null, conversations: [], conversationsCursor: null, conversation: null,
  detail: null, nextCursor: null, draft: null, uploadFile: null, error: '', epoch: 0,
  newConversation: false, renaming: null, updateHint: '',
  // 设置页的两个配置位：服务来源（地址+密钥）与模型（只填模型名）。
  // 表单值存在这里，重绘时不会丢——测完连通性再保存，填过的东西还在。
  settings: {providerKey: '', modelProviderKey: '', modelName: '', drafts: {},
    providerTest: null, modelTest: null},
  // 左侧菜单收起状态、模型目录与当前选中的模型：都是界面自己的事，不进业务数据。
  sideCollapsed: readLocal('workbench.sideCollapsed') === '1',
  catalog: null, modelKey: readLocal('workbench.modelKey') || '',
  // 会话区的界面状态：输入框内容放这里（重绘时不丢）、是否正在生成、问题卡的选中项。
  draftText: '', busy: false, pendingQuestion: null,
  // 当前会话是不是已经转成任务了（转了就给一个"去任务里看"的入口）。
  chatTask: null,
  // 这条会话当前等着人批的动作（后台挂在审批点上时的待批清单）。
  approvals: [],
  // 打开着的会话：顶部一排标签页（OpenCode 的做法：同时开着几条会话就并排摆着）。
  // busy 记的是"这条会话正在跑"——跑着的标签页上有个不打扰人的动态小图标。
  openTabs: [], tabBusy: {},
  // 左栏里"一般不用"的入口收在一个可展开的分组里，默认收起。
  moreOpen: readLocal('workbench.moreOpen') === '1',
  // 用户的选择习惯（按问题类型记一条"以后默认这样"）：只存在本机。
  habits: readHabits()};
const bridge = window.workbench;
const api = {
  ...bridge,
  async call(...args) {
    const epoch = state.epoch;
    const result = await bridge.call(...args);
    if (epoch !== state.epoch) throw new Error('旧页面请求已取消');
    return result;
  },
  async downloadUpload(...args) {
    const epoch = state.epoch;
    const result = await bridge.downloadUpload(...args);
    if (epoch !== state.epoch) throw new Error('旧页面请求已取消');
    return result;
  },
};
function clearIdentity() {
  state.epoch++; state.identity = null; state.project = null; state.conversation = null;
  state.conversations = []; state.detail = null; state.projects = [];
  state.openTabs = []; state.tabBusy = {};
  state.projectsCursor = null; state.conversationsCursor = null; state.nextCursor = null;
  state.draft = null; state.uploadFile = null; state.page = 'identity';
  state.newConversation = false; state.renaming = null; state.catalog = null;
  state.settings = {providerKey: '', modelProviderKey: '', modelName: '', drafts: {},
    providerTest: null, modelTest: null};
}

function el(tag, className = '', text = '') {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}
// 界面偏好（菜单收起、选了哪个模型）只存在本机界面里，不随会话、不进后台。
function readLocal(key) { try { return localStorage.getItem(key) || ''; } catch { return ''; } }
function writeLocal(key, value) { try { localStorage.setItem(key, value); } catch { /* 记不住就算了 */ } }
// 用户的选择习惯：同类问题以后默认按上次的选择来。只存在本机（选中的答案本身进对话账本）。
function readHabits() {
  try { return JSON.parse(localStorage.getItem('workbench.habits') || '{}') || {}; }
  catch { return {}; }
}
function writeHabits(habits) {
  state.habits = habits || {};
  try { localStorage.setItem('workbench.habits', JSON.stringify(state.habits)); } catch { /* 记不住就算了 */ }
}
function add(parent, ...children) { for (const child of children) parent.append(child); return parent; }
function button(label, action, kind = '') { const node = el('button', `btn ${kind}`, label); node.onclick = action; return node; }
function input(label, placeholder = '', type = 'text') {
  const wrap = el('label', 'formrow');
  const field = el('input', 'field'); field.type = type; field.placeholder = placeholder;
  add(wrap, el('span', 'label', label), field); return [wrap, field];
}
function section(title, subtitle = '') { return add(el('div', 'heading'), add(el('div'), el('h1', '', title), el('div', 'sub', subtitle))); }
// 下拉选择：选项是 {key, label}。
function selectField(label, options, value, onchange) {
  const wrap = el('label', 'formrow');
  const node = el('select', 'field');
  for (const option of options) {
    const item = el('option', '', option.label);
    item.value = option.key;
    node.append(item);
  }
  node.value = value;
  if (onchange) node.onchange = onchange;
  add(wrap, el('span', 'label', label), node);
  return [wrap, node];
}
function panel(title, body = '') { return add(el('div', 'panel'), el('h2', '', title), el('p', 'muted', body)); }
function notice(message, bad = false) { return el('div', `notice ${bad ? 'error' : ''}`, message); }
function empty(message) { return el('div', 'empty', message); }
function canRun() { return (state.identity?.scopes || []).includes('run'); }
// 能放行、能给结论的是带"人批准"权限的主体；客户身份没有这个权限，服务端也会拒。
function canApprove() { return (state.identity?.scopes || []).includes('approve'); }
// 模型目录展平成可选项：键、显示名、所属服务来源。
function modelOptions() {
  const options = [];
  for (const provider of state.catalog?.providers || []) {
    for (const item of provider.models || []) {
      options.push({key: item.key,
        label: `${item.name || item.model || item.key} · ${provider.label || provider.key}`,
        provider: provider.key});
    }
  }
  return options;
}
// 取一次模型目录，顺手把当前选中的模型对齐到目录里真实存在的那个。
async function loadModels() {
  const result = await api.call('models');
  state.catalog = result;
  const options = modelOptions();
  if (!options.length) return;
  if (!options.some(option => option.key === state.modelKey)) {
    state.modelKey = (options.find(option => option.key === result.default_model) || options[0]).key;
    writeLocal('workbench.modelKey', state.modelKey);
  }
}
// 任务侧用的模型选择器：选了哪个模型，这件事的规划与执行就用哪个模型。
// 范围与对话侧一致——只能是目录里已登记的模型。
function taskModelPicker(label = '用哪个模型') {
  const options = modelOptions();
  if (!options.length) {
    return [el('div', 'smalltext', '模型目录还没取到，可在设置里添加模型。'), null];
  }
  const [wrap, node] = selectField(label, options, state.modelKey || options[0].key, () => {
    state.modelKey = node.value;
    writeLocal('workbench.modelKey', state.modelKey);
  });
  return [wrap, node];
}
function listRow(title, note, action, badge = '') {
  const row = el('div', 'cardrow'); const copy = add(el('div'), el('strong', '', title), el('div', 'smalltext', note));
  add(row, copy, button(badge || '查看', action)); return row;
}

// --------------------------------------------------------------------------
// 需要用户拍板时：发问题、给选项，不要求用户自己打文字（契约 v14 第 14.3 节）
// --------------------------------------------------------------------------

// Agent 在"确实卡住、要人拍板"时，回复末尾会带【待批】或【待确认】。
// 判定与选项集中在这里一处，界面别处只照着渲染。
const QUESTION_OPTIONS = {
  authorization: [
    {key: 'allow_once', label: '允许一次', answer: '授权：允许一次。'},
    {key: 'deny', label: '拒绝', answer: '授权：拒绝。'},
    {key: 'allow_always', label: '允许并记住', answer: '授权：允许，并记住：以后同类问题按这个来。', remember: true},
  ],
  material: [
    {key: 'provide', label: '我来提供', answer: '我来提供需要的材料。'},
    {key: 'hold', label: '先搁置', answer: '先搁置这件事。'},
  ],
  approval: [
    {key: 'agree', label: '同意', answer: '同意，按你说的做。'},
    {key: 'deny', label: '拒绝', answer: '拒绝，请不要这样做。'},
    {key: 'explain', label: '我来说明', answer: '', needsText: true},
  ],
};
function questionOf(content) {
  const text = String(content || '');
  const mark = text.match(/【(待批|待确认)】\s*$/);
  if (!mark) return null;
  const body = text.replace(/【(待批|待确认)】\s*$/, '').trim();
  const lines = body.split('\n').map(line => line.trim()).filter(Boolean);
  const type = /授权|联网|网络|工具|权限|外部接口|访问/.test(body) ? 'authorization'
    : (/补充|提供|材料|上传/.test(body) ? 'material' : 'approval');
  return {
    type,
    question: lines.length ? lines[lines.length - 1] : body,
    options: QUESTION_OPTIONS[type] || QUESTION_OPTIONS.approval,
  };
}
// 会话状态：这些状态说明后台还在干活，界面就该显示"正在生成"。
const BUSY_STATUSES = ['running', 'starting', 'planning', 'executing', 'pending'];
function isBusy(status) { return BUSY_STATUSES.includes(String(status || '').toLowerCase()); }

// --------------------------------------------------------------------------
// 消息区：内容一变就重画（收到推送时也走这里）
// --------------------------------------------------------------------------

// 最后一条模型回复要不要"逐段揭示"：整段文字到齐后按节奏铺开，看着像在写。
// 揭示过的内容不重复揭示。
let revealedKeys = new Set();
// --------------------------------------------------------------------------
// 消息区的滚动位置：内容变多时贴着底部；用户自己往上翻时不抢他的位置。
//
// 为什么会"每次提交信息都刷新到第一行"：
// ① 整页重绘（render）会把消息区整个换掉，旧位置就丢了；
// ② 换新的时候容器还没进文档，量不出高度，"到底了没有"根本判不出来。
// 这里把位置先记下来，等新容器进了文档再贴回去。
// --------------------------------------------------------------------------
const chatScroll = {atBottom: true, top: 0};
function captureChatScroll() {
  const box = state.messagesBox;
  if (!box || !box.isConnected) return;
  chatScroll.top = box.scrollTop;
  chatScroll.atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
}
function applyChatScroll() {
  const box = state.messagesBox;
  if (!box || !box.isConnected) return;
  // 贴着底部就继续贴底；用户自己翻上去的，就还给他原来的位置。
  if (chatScroll.atBottom) box.scrollTop = box.scrollHeight;
  else box.scrollTop = chatScroll.top;
}
// 换了一条会话（或换了项目）：回到底部，从头看。
function resetChatScroll() {
  chatScroll.atBottom = true;
  chatScroll.top = 0;
}
function paintMessages() {
  const box = state.messagesBox;
  if (!box) return;
  const column = state.messagesColumn || box;
  const items = state.detail?.items || [];
  const connected = box.isConnected;
  // 容器还没进文档时量不出高度：这时按上一次记下的位置判断。
  const atBottom = connected
    ? box.scrollHeight - box.scrollTop - box.clientHeight < 60
    : chatScroll.atBottom;
  column.replaceChildren();
  items.forEach((item, index) => {
    const bubble = el('div', `msg ${item.role === 'user' ? 'user' : 'agent'}`);
    add(bubble, el('div', 'who', item.role === 'user' ? '我' : 'One Agent'));
    const body = el('div', 'body');
    // 键里带会话：同一条消息不重复揭示，换一条会话重新揭示。
    const key = `${state.conversation?.conversation_id || ''}:${index}`;
    const last = index === items.length - 1 && item.role === 'assistant';
    if (last && item.content.length > 24 && !revealedKeys.has(key)) {
      revealedKeys.add(key);
      revealText(body, item.content);
    } else if (item.role === 'assistant') {
      // 模型回复按 Markdown 排版（粗体、表格、列表都认）。原文当纯文本转义后再排版，
      // 模型回复里的 HTML 一律当文字显示，不会被执行。
      body.innerHTML = window.mdToHtml ? window.mdToHtml(item.content) : '';
      if (!window.mdToHtml) body.textContent = item.content;
    } else {
      body.textContent = item.content;
    }
    // 上游明说没写完时，如实告诉用户"这段没写完"，不装作完整。
    if (item.truncated) bubble.append(el('div', 'smalltext', '（这段回复没有生成完）'));
    bubble.append(body);
    column.append(bubble);
  });
  if (state.busy) column.append(el('div', 'working', '正在生成…'));
  if (connected && atBottom) box.scrollTop = box.scrollHeight;
}
// 按节奏把文字铺出来（OpenCode 的做法：服务端推整段快照，客户端自己揭示）。
// 铺完的那一段换成 Markdown 排版：写的过程是纯文字，写完才是排好版的正文。
function revealText(node, text) {
  const box = state.messagesBox;
  // 揭示期间内容会一直变长：原来贴着底部的，继续贴着，别让最新一段沉下去。
  const stick = Boolean(box && box.isConnected &&
    box.scrollHeight - box.scrollTop - box.clientHeight < 60);
  const step = Math.max(24, Math.ceil(text.length / 60));
  let shown = 0;
  const tick = () => {
    shown = Math.min(text.length, shown + step);
    if (shown >= text.length && window.mdToHtml) {
      node.innerHTML = window.mdToHtml(text);
    } else {
      node.textContent = text.slice(0, shown);
    }
    if (stick && box && box.isConnected) box.scrollTop = box.scrollHeight;
    if (shown < text.length) setTimeout(tick, 16);
  };
  tick();
}
// 当前待用户拍板的问题：只看最后一条模型回复。
function pendingQuestion() {
  const items = state.detail?.items || [];
  for (let index = items.length - 1; index >= 0; index -= 1) {
    const item = items[index];
    if (item.role !== 'assistant') return null;
    return questionOf(item.content);
  }
  return null;
}
// 问题卡：一句问题 + 若干可点选项（不给选项就不叫选项式提问）。
function questionCard(question) {
  const card = el('div', 'questioncard');
  add(card, el('div', 'qhead', '需要你拍板'), el('div', 'qtext', question.question));
  const habit = state.habits[question.type] || '';
  const row = el('div', 'qoptions');
  for (const option of question.options) {
    const remembered = habit && habit === option.key;
    const node = button(option.label + (remembered ? '（已记住）' : ''),
      () => answerQuestion(question, option), remembered ? 'primary' : '');
    row.append(node);
  }
  add(card, row);
  if (habit) add(card, el('div', 'smalltext', `已记住：以后同类问题默认按「${labelOf(question, habit)}」处理（可在设置里清除）。`));
  add(card, el('div', 'smalltext', '也可以直接在下面输入框里写一句话回答。'));
  return card;
}
function labelOf(question, key) {
  const found = (question.options || []).find(option => option.key === key);
  return found ? found.label : key;
}
// --------------------------------------------------------------------------
// 待批入口：后台挂在"这一步要你批"上时，界面直接把要批的动作摆出来。
//
// 为什么要有它：模型不该在对话里问用户"请给我一个查询天气的接口"，
// 也不该让用户去猜该批什么。要批什么、为什么批，界面说清楚，给两个按钮。
// --------------------------------------------------------------------------

// 取这条会话当前待批的清单（按会话过滤，不看别的会话）。
async function loadApprovals(conversationId) {
  if (!conversationId) { state.approvals = []; return; }
  const before = JSON.stringify(state.approvals);
  try {
    const result = await api.call('approvals', {thread_id: conversationId});
    const items = result.items || [];
    state.approvals = items.filter(item => item.thread_id === conversationId && !item.consumed);
  } catch (error) {
    // 取不到待批清单不是致命错误：只是这一会儿没有可批的入口。
    state.approvals = [];
  }
  // 清单变了就重画（可批入口在输入区上方，得重新渲染才上屏）。
  if (JSON.stringify(state.approvals) !== before) render();
}
function approvalText(approval) {
  const items = approval.items || [];
  if (!items.length) return '后台要你确认一步动作。';
  return items
    .map(item => `${item.tool}：${item.summary || item.reason || '（没有说明）'}`)
    .join('\n');
}
// 可批卡片：写清要批什么、为什么批，给"允许一次"与"拒绝"两个按钮。
function approvalCard(approval) {
  const card = el('div', 'approvalcard');
  add(card, el('div', 'qhead', '这一步等你批'), el('div', 'qtext', approvalText(approval)));
  const row = el('div', 'qoptions');
  row.append(button('允许一次', () => decideApproval(approval, 'approve'), 'primary'));
  row.append(button('拒绝', () => decideApproval(approval, 'reject')));
  add(card, row);
  add(card, el('div', 'smalltext', '批完就从断点接着往下做，不用重开一轮。'));
  return card;
}
// 给出结论 → 让后台接着跑 → 刷新这条会话。
async function decideApproval(approval, decision) {
  await work(async () => {
    await api.call('decideApproval', {approvalId: approval.id}, {decision});
    await api.call('resumeRun', {runId: approval.thread_id});
    await loadApprovals(approval.thread_id);
    state.detail = await api.call('messages', {conversationId: approval.thread_id});
    state.busy = isBusy(state.detail?.status);
    markTabBusy();
    paintMessages();
    subscribeConversation(approval.thread_id);
  });
}
// 选一个选项＝答复：把选中的内容作为一条用户消息发出去（对话账本里留痕）。
function answerQuestion(question, option) {
  if (option.needsText) {
    // "我来说明"：用输入框里已经写好的那句话（Electron 没有浏览器的 prompt()）。
    const reply = String(state.draftText || '').trim();
    if (!reply) { state.error = '请先在下面的输入框里写一句你要说明的话。'; render(); return; }
    sendAsUser(`我来说明：${reply}`);
    return;
  }
  if (option.remember) writeHabits({...state.habits, [question.type]: option.key});
  sendAsUser(option.answer);
}
async function sendAsUser(content) {
  await work(async () => {
    const conversationId = state.conversation?.conversation_id;
    if (!conversationId) throw new Error('还没有选会话');
    await api.call('sendMessage', {conversationId},
      {client_request_id: crypto.randomUUID(), content, use_project_files: false,
        model: state.modelKey || ''});
    state.draftText = '';
    state.detail = await api.call('messages', {conversationId});
    state.busy = true;
    markTabBusy();
    paintMessages();
    subscribeConversation(conversationId);
  });
}

// --------------------------------------------------------------------------
// 自动刷新：后台一有变化就上屏（订阅 SSE；订阅不成时退回定点轮询）
// --------------------------------------------------------------------------

let subscribedConversation = '';
let pollTimer = null;
function subscribeConversation(conversationId) {
  if (!conversationId) return;
  subscribedConversation = conversationId;
  bridge.stream(conversationId).catch(() => { startPolling(conversationId); });
}
function startPolling(conversationId) {
  if (pollTimer) return;
  pollTimer = setInterval(async () => {
    if (!conversationId || subscribedConversation !== conversationId) return;
    try {
      const result = await api.call('messages', {conversationId});
      if (subscribedConversation !== conversationId) return;
      const changed = JSON.stringify(result) !== JSON.stringify(state.detail);
      if (changed) { state.detail = result; state.busy = isBusy(result.status); markTabBusy(); paintMessages(); loadApprovals(conversationId); }
      if (!state.busy) { clearInterval(pollTimer); pollTimer = null; }
    } catch { /* 身份失效等由 work() 处理 */ }
  }, 1500);
}
// 主进程推来的会话状态：内容或状态变了就重画消息区。
function handleStreamEvent(payload) {
  if (!payload) return;
  if (payload.type === 'conversation' && payload.payload) {
    const data = payload.payload;
    if (!state.conversation || data.conversation_id !== state.conversation.conversation_id) return;
    state.detail = data;
    state.busy = isBusy(data.status);
    markTabBusy();
    paintMessages();
    // 状态变成"等你批"时，待批入口要跟着出现。
    loadApprovals(data.conversation_id);
    return;
  }
  if (payload.type === 'end') {
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
    if (state.busy && subscribedConversation) {
      // 订阅到头了但后台还在跑：过一会儿再订一次。
      setTimeout(() => { if (subscribedConversation) subscribeConversation(subscribedConversation); }, 1200);
    }
    return;
  }
  if (payload.type === 'error') {
    if (subscribedConversation) startPolling(subscribedConversation);
  }
}
async function work(job) {
  const stamp = state.epoch;
  state.error = '';
  try { await job(); }
  catch (error) {
    if (/AUTH_EXPIRED/.test(error.message || '')) {
      clearIdentity();
      state.error = '身份已失效，请重新验证个人令牌。';
      render();
      return;
    }
    if (stamp === state.epoch) {
      const message = error.message || String(error);
      state.error = /fetch failed|ECONNREFUSED|network error/i.test(message)
        ? '无法连接本机 One Agent 服务，请确认后台已启动。'
        : message.replace(/^Error invoking remote method '[^']+': Error: /, '');
    }
  }
  if (stamp === state.epoch) render();
}
function switchPage(page) { state.epoch++; state.page = page; state.detail = null; state.nextCursor = null; state.error = ''; state.newConversation = false; state.renaming = null; if (page !== 'chat') state.messagesBox = null; render(); if (['tasks', 'materials', 'files', 'chat', 'projects', 'decisions', 'knowledge', 'settings'].includes(page)) refresh(); }
async function refresh() {
  await work(async () => {
    const epoch = state.epoch; const page = state.page; const projectId = state.project?.project_id; const conversationId = state.conversation?.conversation_id;
    if (page === 'projects') { const result = await api.call('projects'); if (epoch === state.epoch) { state.projects = result.items; state.projectsCursor = result.next_cursor; } }
    if (page === 'tasks') { const result = await api.call('tasks', projectId ? {project_id: projectId} : {}); if (epoch === state.epoch) { state.detail = result.items; state.nextCursor = result.next_cursor; } }
    if (page === 'materials') { const result = await api.call('uploads'); if (epoch === state.epoch) { state.detail = result.items; state.nextCursor = result.next_cursor; } }
    if (page === 'decisions') { const result = await api.call('decisions', projectId ? {project_id: projectId} : {}); if (epoch === state.epoch) { state.detail = result.items; state.nextCursor = result.next_cursor; } }
    if (page === 'knowledge') {
      const candidates = (await api.call('knowledgeCandidates')).items;
      const experiences = (await api.call('knowledgeExperiences')).items;
      if (epoch === state.epoch) state.detail = {candidates, experiences};
    }
    if (page === 'files' && state.project?.folder_bound) { const items = await api.call('files', {projectId}); if (epoch === state.epoch) state.detail = items; }
    if (page === 'chat' || page === 'settings') { await loadModels(); }
    if (page === 'chat' && projectId) {
      const result = await api.call('conversations', {projectId});
      if (epoch === state.epoch) { state.conversations = result.items; state.conversationsCursor = result.next_cursor; }
      // 这条会话是不是已经转成任务了：转了就在会话里给一个入口，主人一眼能找到。
      const taskResult = await api.call('tasks', {project_id: projectId});
      if (epoch === state.epoch) {
        state.chatTask = (taskResult.items || []).find(item => item.origin_conversation_id === conversationId) || null;
      }
      if (conversationId) {
        const messages = await api.call('messages', {conversationId});
        if (epoch === state.epoch) { state.detail = messages; state.busy = isBusy(messages.status); }
        // 订阅后台推送：回复一产出就自动上屏，不再靠手点刷新。
        subscribeConversation(conversationId);
      }
    }
  });
}
// 重新拉一次会话列表：新建、自动命名、改名之后列表都要跟上。
async function reloadConversations() {
  const projectId = state.project?.project_id;
  if (!projectId) return;
  const result = await api.call('conversations', {projectId});
  state.conversations = result.items;
  state.conversationsCursor = result.next_cursor;
  // 当前会话的标题也会变（自动命名或改名），跟着列表一起更新。
  const current = result.items.find(item => item.conversation_id === state.conversation?.conversation_id);
  if (current) state.conversation = current;
  // 标签页上的名字也跟着更新（系统自动取名、改名都走这里）。
  for (const item of result.items) {
    const tab = state.openTabs.find(entry => entry.conversation_id === item.conversation_id);
    if (tab && item.title) tab.title = item.title;
  }
}
// --------------------------------------------------------------------------
// 顶部标签页：同时开着几条会话就并排摆着，跑着的那条标一个不打扰人的小图标。
// 标签页下面一条面包屑，写清"这是哪个项目里的哪条会话"。
// --------------------------------------------------------------------------
function ensureTab(conversation) {
  if (!conversation || !conversation.conversation_id) return;
  const id = conversation.conversation_id;
  const found = state.openTabs.find(tab => tab.conversation_id === id);
  if (found) { found.title = conversation.title || found.title; return; }
  state.openTabs.push({conversation_id: id, title: conversation.title || '新会话'});
}
function closeTab(conversationId) {
  state.openTabs = state.openTabs.filter(tab => tab.conversation_id !== conversationId);
  delete state.tabBusy[conversationId];
}
// 当前会话跑起来／停下来时，标签页上那个小图标跟着变（不整页重画，免得把位置弄丢）。
function markTabBusy() {
  const id = state.conversation?.conversation_id;
  if (!id) return;
  state.tabBusy[id] = Boolean(state.busy);
  for (const node of document.querySelectorAll('.tab')) {
    if (node.dataset.conversationId !== id) continue;
    const spinner = node.querySelector('.tabspin');
    if (state.busy && !spinner) node.insertBefore(el('span', 'tabspin'), node.querySelector('.tabclose'));
    if (!state.busy && spinner) spinner.remove();
  }
}
// 打开一条会话（从左栏点、从任务跳回来、新建的都走这一条路）。
async function openConversation(conversation) {
  if (!conversation || !conversation.conversation_id) return;
  state.conversation = conversation;
  state.draftText = '';
  state.detail = await api.call('messages', {conversationId: conversation.conversation_id});
  await loadApprovals(conversation.conversation_id);
  state.busy = isBusy(state.detail?.status);
  state.tabBusy[conversation.conversation_id] = state.busy;
  ensureTab(conversation);
  resetChatScroll();
  paintMessages();
  subscribeConversation(conversation.conversation_id);
}
function tabStrip() {
  const strip = el('div', 'tabstrip');
  for (const tab of state.openTabs) {
    const active = state.conversation?.conversation_id === tab.conversation_id;
    const node = el('div', `tab ${active ? 'active' : ''}`);
    node.dataset.conversationId = tab.conversation_id;
    const label = el('button', 'tablabel', tab.title || '新会话');
    label.onclick = () => work(async () => {
      const found = state.conversations.find(item => item.conversation_id === tab.conversation_id);
      await openConversation(found || {conversation_id: tab.conversation_id, title: tab.title});
    });
    node.append(label);
    // 正在跑：标签页名右侧一个转圈的小环，安静但看得出来。
    if (state.tabBusy[tab.conversation_id]) node.append(el('span', 'tabspin'));
    const close = el('button', 'tabclose', '×');
    close.title = '关掉这一条';
    close.onclick = () => { closeTab(tab.conversation_id); render(); };
    node.append(close);
    strip.append(node);
  }
  return strip;
}
// 面包屑：项目名 / 会话名。会话名可以点（契约 v24 第 24.7 节）——
// 改名入口就在看到名字的地方，头部那枚「重命名」按钮已撤掉。
function breadcrumb() {
  const node = el('div', 'crumb');
  node.append(el('span', 'crumbpart', state.project?.name || '未选择项目'));
  node.append(el('span', 'crumbsep', '›'));
  if (state.conversation) {
    const name = el('span', 'crumbpart strong crumbname', state.conversation.title || '会话');
    name.title = '点一下改会话名';
    name.onclick = () => { state.renaming = state.conversation.conversation_id; render(); };
    node.append(name);
  } else {
    node.append(el('span', 'crumbpart strong', '会话'));
  }
  return node;
}
function more(page, cursor, projectId) {
  if (!cursor) return;
  work(async () => {
    const params = {after: cursor};
    if (page === 'conversations') params.projectId = projectId;
    if (['tasks', 'decisions'].includes(page) && projectId) params.project_id = projectId;
    const result = await api.call(page, params);
    if (page === 'projects') { state.projects.push(...result.items); state.projectsCursor = result.next_cursor; }
    else if (page === 'conversations') { state.conversations.push(...result.items); state.conversationsCursor = result.next_cursor; }
    else { state.detail.push(...result.items); state.nextCursor = result.next_cursor; }
  });
}
function setProject(project) {
  state.epoch++; state.project = project; state.conversation = null; state.conversations = []; state.detail = null;
  state.chatTask = null;
  // 换项目＝换一批会话：标签页清空重来。
  state.openTabs = []; state.tabBusy = {};
  resetChatScroll();
  state.conversationsCursor = null; state.nextCursor = null;
  state.draft = null; state.uploadFile = null; state.newConversation = false; state.renaming = null;
  state.page = 'project-home'; render();
  // 进了项目就把这个项目的会话拉出来（否则左栏是空的，看不到已有会话）。
  work(async () => { await reloadConversations(); });
}
function identityPage(content) {
  add(content, section('身份与连接', '个人令牌由管理员预先签发，只在本次运行的内存中使用。'));
  if (state.identity) {
    add(content, panel('当前身份', `租户：${state.identity.tenant || ''} · 主体：${state.identity.principal || ''} · 权限：${(state.identity.scopes || []).join('、')}`),
      button('切换身份', async () => { clearIdentity(); await api.disconnect(); render(); }, 'warn'));
    return;
  }
  const card = panel('连接本机 One Agent', '后台地址由桌面启动环境配置；这里不签发令牌。');
  const [tenantWrap, tenant] = input('租户 ID', '例如 default');
  const [tokenWrap, token] = input('个人令牌', '粘贴管理员签发的令牌', 'password');
  add(card, tenantWrap, tokenWrap, button('验证并进入', () => work(async () => {
    const epoch = state.epoch;
    const profile = await api.connect({tenant: tenant.value, token: token.value});
    if (epoch !== state.epoch) { await api.disconnect(); return; }
    state.identity = profile;
    token.value = ''; state.page = 'projects';
    const result = await api.call('projects'); state.projects = result.items; state.projectsCursor = result.next_cursor;
    // 模型目录先取回来：任务侧的模型选择器也要用它（建任务、提启动请求）。
    await loadModels();
  }), 'primary')); add(content, card);
}
function projectsPage(content) {
  const head = section('项目', '每个项目有独立会话与可选本机目录。');
  if (canRun()) head.append(button('新建项目', () => switchPage('project-setup'), 'primary')); add(content, head);
  if (!state.projects.length) add(content, empty('还没有可见项目，先创建一个项目。'));
  for (const item of state.projects) add(content, listRow(item.name,
    `${item.folder_bound ? `已绑定 ${item.folder_name}` : '未绑定目录，文件能力关闭'} · ${item.conversation_count} 条会话`,
    () => setProject(item), '进入项目'));
  if (state.projectsCursor) add(content, button('加载更多项目', () => more('projects', state.projectsCursor)));
}
function setupPage(content) {
  add(content, section('新建项目与目录', '未选目录也可以对话；文件读写与命令保持关闭。'));
  const card = panel('项目范围'); const [nameWrap, name] = input('项目名称', '例如 客户访谈');
  const [noteWrap, note] = input('说明', '可选'); const [rootWrap, folder] = input('本机目录', '可选，只支持与后台同机'); folder.readOnly = true;
  add(card, nameWrap, noteWrap, rootWrap, button('选择目录', async () => { folder.value = await api.chooseFolder() || ''; }),
    button('创建项目', () => work(async () => {
      const created = await api.call('createProject', {}, {client_request_id: crypto.randomUUID(), name: name.value, note: note.value, root: folder.value || null});
      const result = await api.call('projects'); state.projects = result.items; state.projectsCursor = result.next_cursor; setProject(created);
    }), 'primary'));
  add(content, card, notice('目录绑定只限定边界；写文件仍需逐次核对具体差异。'));
}
function projectHome(content) {
  const project = state.project;
  add(content, section(project.name, '项目首页'), panel('目录状态', project.folder_bound ? `已绑定 ${project.folder_name}` : '无目录项目：可对话，文件能力关闭。'));
  add(content, button('进入会话', () => switchPage('chat'), 'primary'), button('查看项目任务', () => switchPage('tasks')));
}
function chatPage(content) {
  // 排版照 OpenCode 的通行做法：会话列表在左栏，主区只有「消息滚动区 + 底部输入区」。
  const main = el('div', 'chatmain');
  const head = add(el('div', 'chathead'),
    el('h1', 'chattitle', state.conversation ? (state.conversation.title || '新会话') : '选择一条会话'),
    el('div', 'smalltext', `当前项目：${state.project?.name || ''} · 会话不会跨项目混用`));
  const headActions = el('div', 'chatheadactions');
  add(main, head, headActions);
  // 已经转成任务了：会话里给一个入口，主人不用去"我的任务"里翻。
  if (state.chatTask) {
    const banner = el('div', 'cardrow');
    add(banner, el('div', 'smalltext', `这件事已转成任务：${state.chatTask.title}`),
      button('去任务里看', () => work(async () => {
        state.page = 'task-detail'; state.detail = await loadTaskDetail(state.chatTask.task_id);
      }), 'primary'));
    add(main, banner);
  }
  // 消息区自己滚动；输入区固定在会话窗口底部（契约 v12 第 12.1 节、v14 第 14.2 节）。
  // 滚动容器铺满整个宽度（滚动条落在窗口最右侧），正文列居中限宽，读起来不费劲。
  const messages = el('div', 'messages');
  const column = el('div', 'msgcolumn');
  state.messagesBox = messages;
  state.messagesColumn = column;
  messages.append(column);
  add(main, messages);
  paintMessages();
  if (state.conversation) {
    const draft = el('textarea', 'field composerinput');
    draft.placeholder = '描述目标，或回答 One Agent 的澄清问题';
    draft.value = state.draftText || '';
    draft.addEventListener('input', () => { state.draftText = draft.value; });
    const send = () => work(async () => {
      const content = draft.value.trim();
      if (!content) throw new Error('请先写下要问的内容');
      await api.call('sendMessage', {conversationId: state.conversation.conversation_id},
        {client_request_id: crypto.randomUUID(), content, use_project_files: false,
          model: state.modelKey || ''});
      state.draftText = ''; draft.value = '';
      state.detail = await api.call('messages', {conversationId: state.conversation.conversation_id});
      await loadApprovals(state.conversation.conversation_id);
      state.busy = true; markTabBusy(); paintMessages();
      // 第一条问题发出后系统会按它给会话取名，列表要跟着刷新一次。
      await reloadConversations();
      subscribeConversation(state.conversation.conversation_id);
    });
    draft.addEventListener('keydown', event => {
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); send(); }
    });
    const composer = el('div', 'composer');
    // 需要用户拍板时，输入区上方出现问题卡：给选项，不要求用户自己打文字。
    const question = pendingQuestion();
    if (question) add(composer, questionCard(question));
    // 后台挂在审批点上时，这里给可批入口：要批什么写清楚，批完接着跑。
    const approval = state.approvals[0];
    if (approval) add(composer, approvalCard(approval));
    const row = el('div', 'composerrow');
    add(row, draft);
    // 生成中时发送键变成"停止"（OpenCode 的做法：同一个键位随时能打断）。
    if (state.busy) {
      add(row, button('停止', () => work(async () => {
        await api.call('stopRun', {runId: state.conversation.conversation_id});
        state.busy = false; markTabBusy(); paintMessages();
      }), 'warn'));
    } else {
      add(row, button('发送', send, 'primary'));
    }
    const bar = el('div', 'composerbar');
    // 模型选择器在输入框下方：这一轮用哪个模型回答由用户选，范围是目录里已有的模型。
    const options = modelOptions();
    if (options.length) {
      const picker = el('select', 'modelselect');
      for (const option of options) {
        const node = el('option', '', option.label);
        node.value = option.key;
        picker.append(node);
      }
      picker.value = state.modelKey || options[0].key;
      picker.onchange = () => { state.modelKey = picker.value; writeLocal('workbench.modelKey', state.modelKey); };
      add(bar, el('span', 'modellabel', '模型'), picker);
    } else {
      add(bar, el('span', 'smalltext', '模型目录还没取到，可在设置里添加模型。'));
    }
    add(bar, el('span', 'smalltext', 'Ctrl+Enter 发送'));
    add(bar, el('span', 'smalltext', '对话只是澄清入口；确认目标后再建任务'));
    add(composer, row, bar);
    if (canRun()) add(main, composer);
    // 「立即刷新」按钮撤掉了（契约 v24 第 24.7 节）：后台一有变化就自动上屏，
    // 界面上不再给手点刷新的入口。
    // 改名在界面里自己填：Electron 不支持浏览器的 prompt()（调用即抛错、界面毫无反应）。
    if (canRun()) {
      if (state.renaming === state.conversation.conversation_id) {
        const [nameWrap, name] = input('会话名称', '例如 访谈纪要整理');
        name.value = state.conversation.title || '';
        add(headActions, nameWrap,
          button('保存名称', () => work(async () => {
            const title = name.value.trim();
            if (!title) throw new Error('会话名称不能为空');
            const updated = await api.call('renameConversation', {conversationId: state.conversation.conversation_id}, {title});
            state.conversation = updated;
            // 标签页上的名字跟着改。
            const tab = state.openTabs.find(item => item.conversation_id === updated.conversation_id);
            if (tab) tab.title = updated.title || tab.title;
            state.renaming = null;
            await reloadConversations();
          }), 'primary'),
          button('取消', () => { state.renaming = null; render(); }));
      } else {
        // 改名入口移到面包屑（点会话名）：这里不再放「重命名」按钮。
      }
    }
    if (canRun()) headActions.append(button('核对任务草案', () => {
      const previous = [...(state.detail?.items || [])].reverse().find(item => item.role === 'user');
      state.draft = {conversationId: state.conversation.conversation_id, requestId: crypto.randomUUID(),
        request_text: previous?.content || '',
        title: state.conversation.title || (previous?.content || '').slice(0, 40) || '新会话任务',
        objective: '', criteria: '', constraints: ''};
      state.page = 'task-draft'; render();
    }));
  } else {
    main.append(empty('选择会话或新建一条会话。'));
  }
  // 顶部一排会话标签页，标签页下面一条面包屑（项目 / 会话）。
  add(content, tabStrip(), breadcrumb(), main);
}
// 设置页的两个配置位（参考 OpenCode 的做法：来源与模型分开配）。
// 表单值一律存在 state 里：重绘（测完连通性、保存、切页回来）都不会把填过的东西抹掉。
function settingsDraft(providerKey) {
  const s = state.settings;
  if (!s.drafts[providerKey]) {
    const provider = (state.catalog?.providers || []).find(item => item.key === providerKey);
    s.drafts[providerKey] = {
      baseUrl: provider?.credential?.base_url || provider?.default_base_url || '',
      apiKey: '',
      persist: false,
    };
  }
  return s.drafts[providerKey];
}
// 受控输入框：值存在 state 里，改了写回去，重绘时按 state 还原。
function boundInput(label, placeholder, type, draft, field) {
  const [wrap, node] = input(label, placeholder, type);
  node.value = draft[field] || '';
  node.oninput = () => { draft[field] = node.value; };
  return [wrap, node];
}
function settingsPage(content) {
  const s = state.settings;
  const providers = state.catalog?.providers || [];
  add(content, section('设置', '两处分开配：先配好服务来源（地址 + 密钥），再在来源下面添加模型。密钥默认只存在后台内存里。'));

  // ------------------------------------------------------------ 服务来源位
  const sourceCard = panel('服务来源', '一个来源 = 一个服务地址 + 一套密钥。配好之后，下面的模型位就只填模型名。');
  const options = providers.map(provider => ({key: provider.key, label: provider.label || provider.key}));
  if (!options.length) options.push({key: 'custom', label: '自定义（任意 OpenAI 兼容服务）'});
  if (!options.some(option => option.key === s.providerKey)) s.providerKey = options[0].key;
  const provider = providers.find(item => item.key === s.providerKey);
  const draft = settingsDraft(s.providerKey);
  const [providerWrap, providerSelect] = selectField('服务来源', options, s.providerKey, () => {
    s.providerKey = providerSelect.value;
    s.providerTest = null;
    render();
  });
  const [urlWrap, url] = boundInput('服务地址', '例如 https://api.example.com/v1', 'text', draft, 'baseUrl');
  const [keyWrap, key] = boundInput('API Key', '留空表示沿用已配置的密钥', 'password', draft, 'apiKey');
  const credential = provider?.credential || {};
  const credentialLine = credential.has_key
    ? `已配置接入信息（${credential.masked_key || '密钥已存'}）· 地址 ${credential.base_url || '未填'}`
    : '还没配置接入信息';
  add(sourceCard, providerWrap,
    el('div', 'smalltext', credentialLine),
    urlWrap, keyWrap,
    button('测试连通性（不保存）', () => work(async () => {
      const result = await api.call('testProvider', {}, {
        provider: s.providerKey,
        base_url: url.value.trim() || null,
        api_key: key.value.trim() || null,
      });
      s.providerTest = result;
    })),
    button('保存接入信息', () => work(async () => {
      const saved = await api.call('setCredential', {}, {
        provider: s.providerKey,
        base_url: url.value.trim() || null,
        api_key: key.value.trim() || null,
        persist: false,
      });
      s.providerTest = {ok: true, models: [], error: '', latency_ms: 0};
      s.providerTest.saved = saved;
      draft.apiKey = '';
      key.value = '';
      await loadModels();
    }), 'primary'),
    button('清除接入信息', () => work(async () => {
      await api.call('clearCredential', {provider: s.providerKey});
      s.providerTest = null;
      const cleared = settingsDraft(s.providerKey);
      cleared.apiKey = '';
      await loadModels();
    }), 'warn'));
  if (s.providerTest) {
    if (s.providerTest.saved) {
      add(sourceCard, notice(`接入信息已保存：${s.providerTest.saved.masked_key || '密钥已存'}`));
    } else if (s.providerTest.ok) {
      const found = (s.providerTest.models || []).length;
      add(sourceCard, notice(`连通正常（${s.providerTest.latency_ms || 0} 毫秒）`
        + (found ? `· 这个来源下有 ${found} 个模型` : '')));
    } else {
      add(sourceCard, notice(s.providerTest.error || '不通', true));
    }
  }
  add(content, sourceCard);

  // ------------------------------------------------------------ 模型位
  const modelCard = panel('添加模型', '在已经配好的来源下面添加模型。这里只填模型名，地址和密钥用上面配好的那份。');
  const modelOptions = options.filter(option => {
    const found = providers.find(item => item.key === option.key);
    return found ? (found.credential?.has_key || found.local) : option.key === 'custom';
  });
  if (!modelOptions.length) modelOptions.push(...options);
  if (!modelOptions.some(option => option.key === s.modelProviderKey)) s.modelProviderKey = modelOptions[0].key;
  const [modelProviderWrap, modelProviderSelect] = selectField('挂在哪个来源下', modelOptions, s.modelProviderKey, () => {
    s.modelProviderKey = modelProviderSelect.value;
    s.modelTest = null;
    render();
  });
  const [modelWrap, model] = input('模型名', '例如 gpt-4o-mini');
  model.value = s.modelName || '';
  model.oninput = () => { s.modelName = model.value; };
  add(modelCard, modelProviderWrap, modelWrap,
    button('测试这个模型', () => work(async () => {
      if (!model.value.trim()) throw new Error('请先填模型名');
      s.modelTest = await api.call('testModel', {}, {
        provider: s.modelProviderKey,
        model: model.value.trim(),
      });
    })),
    button('加入模型列表', () => work(async () => {
      if (!model.value.trim()) throw new Error('请先填模型名');
      const created = await api.call('registerModel', {}, {
        provider: s.modelProviderKey,
        model: model.value.trim(),
      });
      s.modelTest = {ok: true, reply: `已加入模型列表：${created.model || created.key}`, latency_ms: 0};
      await loadModels();
      state.modelKey = created.key || '';
      writeLocal('workbench.modelKey', state.modelKey);
    }), 'primary'));
  if (s.modelTest) {
    add(modelCard, s.modelTest.ok
      ? notice(s.modelTest.reply ? `${s.modelTest.reply}（${s.modelTest.latency_ms || 0} 毫秒）` : '连通')
      : notice(s.modelTest.error || '不通', true));
  }
  add(content, modelCard);

  // ------------------------------------------------------------ 目录
  const dirCard = panel('可用模型', '对话输入框下方选的就是这里列出来的模型。');
  if (!providers.length) add(dirCard, empty('还没取到模型目录。'));
  for (const item of providers) {
    const itemCredential = item.credential || {};
    const row = el('div', 'cardrow');
    const copy = add(el('div'), el('strong', '', item.label || item.key),
      el('div', 'smalltext', `接入信息：${itemCredential.has_key ? (itemCredential.masked_key || '已配置') : '未配置'}`));
    const models = (item.models || []).map(modelItem => `${modelItem.name || modelItem.model}（${modelItem.key}）`).join('、');
    add(row, copy, el('div', 'smalltext', models || '暂无模型'));
    dirCard.append(row);
  }
  add(content, dirCard, notice('密钥默认只留在后台内存里，后台一退出就没了；界面只显示掩码。'));
}
function taskDraftPage(content) {
  const draft = state.draft;
  add(content, section('任务草案确认', `项目：${state.project?.name || ''} · 确认前不会创建正式任务`));
  if (!draft || draft.conversationId !== state.conversation?.conversation_id) {
    add(content, notice('当前会话已切换，请回到对应会话重新核对。')); return;
  }
  const card = panel('核对委托内容', '请按原话填写可验证的目标与验收要求；这里不会猜测未说出的条件。');
  const [titleWrap, title] = input('任务标题'); title.value = draft.title;
  const [requestWrap, request] = input('原要求'); request.value = draft.request_text;
  const [objectiveWrap, objective] = input('目标'); objective.value = draft.objective;
  const [criteriaWrap, criteria] = input('验收要求（每行一项）');
  const criteriaArea = el('textarea', 'field'); criteriaArea.value = draft.criteria; criteriaWrap.replaceChild(criteriaArea, criteria);
  const [constraintsWrap, constraints] = input('限制（每行一项，可空）');
  const constraintsArea = el('textarea', 'field'); constraintsArea.value = draft.constraints; constraintsWrap.replaceChild(constraintsArea, constraints);
  // 这件事用哪个模型：由客户在目录里已登记的模型中选，选了就钉在任务上。
  const [modelWrap, modelSelect] = taskModelPicker('这件事用哪个模型');
  // 产物放在哪个文件：填了它，任务放行之后才能自己跑到交付（验收要有对象）。
  const [artifactWrap, artifact] = input('产物放在哪个文件', '例如 交付-访谈纪要.md（相对项目目录；没绑目录就放在这个项目自己的默认目录）');
  add(card, titleWrap, requestWrap, objectiveWrap, criteriaWrap, constraintsWrap, modelWrap, artifactWrap,
    button('确认建立任务', () => work(async () => {
      const specs = criteriaArea.value.split('\n').map(x => x.trim()).filter(Boolean);
      if (!title.value.trim() || !request.value.trim() || !objective.value.trim() || !specs.length) {
        throw new Error('标题、原要求、目标和至少一条验收要求都必须填写');
      }
      const created = await api.call('createTask', {}, {
        client_request_id: draft.requestId, title: title.value.trim(),
        project_id: state.project.project_id, origin_conversation_id: draft.conversationId,
        model_key: modelSelect ? modelSelect.value : '',
        artifact_path: artifact.value.trim(),
        spec: {request_text: request.value.trim(), objective: objective.value.trim(),
          criteria: specs, constraints: constraintsArea.value.split('\n').map(x => x.trim()).filter(Boolean)},
      });
      state.draft = null; state.page = 'task-detail';
      // 任务刚建好，界面要能立刻看到"它现在什么状态"——所以取一次完整详情。
      state.detail = await loadTaskDetail(created.task_id);
    }), 'primary'), button('返回继续澄清', () => switchPage('chat')));
  add(content, card);
}
// 任务现在什么状态：界面只问两件事——有没有启动、结束了没有。
// 状态词是后台给的，界面不自己翻译。
function taskStatusText(item) {
  const label = item.status_label || '状态未知';
  const started = item.started ? '已启动' : '未启动';
  const finished = item.finished ? '已结束' : '未结束';
  return `状态：${label}　是否启动：${started}　是否结束：${finished}`;
}
function tasksPage(content) {
  add(content, section('我的任务', state.project ? `当前项目：${state.project.name}` : '全部可见项目'));
  if (!state.detail?.length) add(content, empty('当前范围没有任务。'));
  for (const item of state.detail || []) add(content, listRow(item.title,
    `创建于 ${item.created_at || ''}　${taskStatusText(item)}`, () => work(async () => {
    state.page = 'task-detail'; state.detail = await loadTaskDetail(item.task_id);
  }), '详情'));
  if (state.nextCursor) add(content, button('加载更多任务', () => more('tasks', state.nextCursor, state.project?.project_id)));
}
// 任务详情一次取齐：任务本体、运行、进度、推进请求与已落档的人的结论。
async function loadTaskDetail(taskId) {
  return {task: await api.call('task', {taskId}),
    runs: (await api.call('runs', {taskId})).items,
    progress: await api.call('progress', {taskId}),
    starts: await api.call('startRequests', {taskId}),
    decisions: await api.call('taskDecisions', {taskId})};
}
// 推进面板：提出请求、等放行、放行留档都在这一块，文字用业务说法。
function pushPanel(detail) {
  const taskId = detail.task.task_id;
  const starts = detail.starts || [];
  const decisions = detail.decisions || [];
  const card = el('div', 'panel');
  add(card, el('h2', '', '推进状态'));
  if (!starts.length) card.append(el('p', 'muted', '还没有提出过推进请求。提出请求只是请有权的人放行，事情不会自己跑起来。'));
  for (const item of starts) {
    const row = el('div', 'cardrow');
    add(row, el('strong', '', item.kind === 'redo' ? '按新要求重做的请求' : '启动请求'),
      el('div', 'smalltext', `${item.message || ''}　请求时间 ${item.requested_at || ''}`));
    if (item.selected_model) row.append(el('div', 'smalltext', `这次用模型：${item.selected_model}`));
    if (item.released_at) row.append(el('div', 'smalltext', `已放行：${item.released_at}`));
    card.append(row);
  }
  if (decisions.length) {
    card.append(el('div', 'smalltext', `已有人给出结论：${decisions.length} 条。结论落档后仍要再点一次"按新要求重做"，并由有权的人放行。`));
  }
  if (canRun()) {
    // 这次推进用哪个模型：客户选了就以它为准（会覆盖任务上原来钉的）。
    const [modelWrap, modelSelect] = taskModelPicker('这次推进用哪个模型');
    add(card, modelWrap);
    card.append(button('提出启动请求', () => work(async () => {
      await api.call('requestStart', {taskId}, {client_request_id: crypto.randomUUID(), kind: 'start',
        model_key: modelSelect ? modelSelect.value : ''});
      state.detail = await loadTaskDetail(taskId);
    }), 'primary'));
    if (decisions.length) {
      card.append(button('按新要求重做', () => work(async () => {
        await api.call('requestStart', {taskId}, {client_request_id: crypto.randomUUID(),
          kind: 'redo', decision_id: decisions[0].decision_id,
          model_key: modelSelect ? modelSelect.value : ''});
        state.detail = await loadTaskDetail(taskId);
      })));
    }
  }
  const waiting = starts.find(item => item.status === 'waiting_release');
  if (canApprove() && waiting) {
    const [basisWrap, basis] = input('放行依据', '为什么可以放行这次推进');
    add(card, basisWrap, button('放行这次推进', () => {
      if (!basis.value.trim()) { state.error = '放行依据必须填写。'; render(); return; }
      work(async () => {
        const outcome = await api.call('releaseStart', {requestId: waiting.request_id}, {basis: basis.value.trim()});
        state.detail = {...await loadTaskDetail(taskId), release: outcome};
      });
    }, 'primary'));
  }
  if (detail.release) {
    add(card, el('h2', '', '放行留档'),
      el('p', 'muted', `放行人 ${detail.release.released_by || ''}　放行时间 ${detail.release.released_at || ''}`),
      el('p', 'muted', `依据 ${detail.release.basis || ''}`),
      el('p', 'muted', `规划作业 ${detail.release.planning_job_id || ''}　状态 ${detail.release.job_status || ''}`),
      el('p', 'muted', detail.release.auto_push
        ? `放行后已自动往下推进：${detail.release.stage || '已开始'}（后台自己往前跑，不用再点"执行"）`
        : `放行后没有自动推进：${detail.release.auto_push_note || '未开启'}`));
  }
  return card;
}
function taskDetail(content) {
  const detail = state.detail; add(content, section(detail?.task?.title || '任务详情', '任务状态来自后端记录'));
  if (!detail?.task) return;
  add(content, panel('任务', `编号 ${detail.task.task_id} · 版本 ${detail.task.version}`),
    panel('任务状态', `${taskStatusText(detail.task)}　最近变化：${detail.task.updated_at || '暂无'}`),
    panel('原要求', detail.progress?.request_text || '未取得原要求'),
    panel('目标', detail.progress?.objective || '未取得目标'));
  // 自动推进到哪一步、产物落在哪：主人一眼看得见事情走到哪儿了。
  const stage = detail.task.push_stage_label || detail.progress?.push_stage_label || '';
  if (stage) add(content, panel('现在走到哪一步', stage));
  const artifact = detail.task.artifact_path || detail.progress?.artifact_path || '';
  if (artifact) {
    const where = detail.task.artifact_location || detail.progress?.artifact_location || '';
    add(content, panel('产物放在哪', `${artifact}${where ? `（${where}）` : ''}`));
  }
  // 改文件前停一次：主人点头，任务才真的写下去。
  const pendingWrite = detail.progress?.pending_write_path || '';
  if (pendingWrite) {
    const card = panel('要改文件了，先看一眼', `这次要写入：${pendingWrite}`);
    if (canRun()) {
      card.append(button('批准这次写入', () => work(async () => {
        await api.call('approveWrite', {taskId: detail.task.task_id});
        state.detail = await loadTaskDetail(detail.task.task_id);
      }), 'primary'));
    }
    add(content, card);
  }
  // 来源会话：这件事是从哪句话来的，能跳回去看当时的讨论。
  if (detail.task.origin_conversation_id) {
    add(content, button('回到当时的讨论', () => work(async () => {
      const conversations = await api.call('conversations', {projectId: state.project.project_id});
      const found = (conversations.items || []).find(item => item.conversation_id === detail.task.origin_conversation_id);
      if (!found) { state.error = '找不到当时的会话了。'; render(); return; }
      state.page = 'chat';
      await openConversation(found);
    })));
  }
  // 客户钉在任务上的模型：规划与执行都用它（没钉＝按服务端既定策略取）。
  if (detail.task.selected_model) {
    add(content, panel('这件事用哪个模型', detail.task.selected_model));
  }
  const criteria = panel('验收要求');
  for (const item of detail.progress?.criteria || []) criteria.append(el('div', 'cardrow', item));
  add(content, criteria);
  add(content, pushPanel(detail));
  if (canRun()) add(content,
    button('修订任务要求', () => { state.detail = {taskId: detail.task.task_id, progress: detail.progress}; state.page = 'task-revise'; render(); }));
  for (const progress of detail.progress?.runs || []) if (progress.needs_human) add(content, notice(progress.question || '此运行等待人工决定。'));
  for (const run of detail.runs || []) {
    const row = listRow(`运行：${run.state}`, `执行档位：${run.tier}`,
      () => work(async () => { state.page = 'delivery'; state.detail = {run,
        deliveries: await api.call('deliveries', {runId: run.run_id})}; }), '交付');
    const status = (detail.progress?.runs || []).find(item => item.run_id === run.run_id)?.state;
    if (canRun() &&
        ['queued', 'running', 'waiting_decision', 'recovering'].includes(status)) row.append(button('停止后续派发', () => {
      if (!confirm('确认请求停止？已经派出的动作仍需核对实际结果。')) return;
      work(async () => {
        await api.call('stopRun', {runId: run.run_id});
        state.detail = await loadTaskDetail(detail.task.task_id);
      });
    }, 'warn'));
    add(content, row);
  }
  if (!detail.runs?.length) add(content, empty('任务已建立；尚无运行记录。规划与执行不会仅因创建任务而自动发生。'));
}
function deliveryPage(content) {
  add(content, section('交付与检查', '逐项检查与人的接受分开显示。'));
  for (const item of state.detail?.deliveries || []) {
    const card = panel(`交付：${item.state}`, `编号 ${item.delivery_id}`);
    for (const check of item.checks || []) card.append(el('div', 'cardrow', `${check.criterion_id}：${check.verdict} ${check.detail || ''}`));
    card.append(button('核对并验收', () => work(async () => {
      state.detail = await api.call('deliveryReview', {deliveryId: item.delivery_id});
      state.page = 'delivery-review';
    }), 'primary'));
    add(content, card);
  }
  if (!state.detail?.deliveries?.length) add(content, empty('尚无交付记录。'));
}
function deliveryReviewPage(content) {
  const review = state.detail; const item = review?.delivery;
  add(content, section('交付验收', '要求、检查、产物和人的接受分别核对。'));
  if (!item) return;
  const requirements = panel('要求'); for (const text of item.requirements || []) requirements.append(el('div', 'cardrow', text));
  const checks = panel('检查结论'); for (const check of item.checks || []) checks.append(el('div', 'cardrow', `${check.criterion_id}：${check.verdict} · ${check.detail || ''}`));
  const artifacts = panel('实际产物'); for (const artifact of item.artifacts || []) artifacts.append(el('div', 'cardrow', `${artifact.name} · ${artifact.size_bytes} 字节`));
  add(content, requirements, checks, artifacts);
  if (review.acceptance) { add(content, panel('人的接受', `${review.acceptance.decision} · ${review.acceptance.actor} · ${review.acceptance.note || '无附加说明'}`)); return; }
  if (!canRun()) { add(content, notice('当前身份只有查看权限，不能接受交付。')); return; }
  const hasUnknown = (item.checks || []).some(check => check.verdict !== '通过' && check.verdict !== 'passed');
  if (hasUnknown) add(content, notice('存在未通过、未知或过期检查。若仍接受，必须明确限制或理由。'));
  const [noteWrap, note] = input('限制或理由'); add(content, noteWrap,
    button('接受交付', () => {
      if (hasUnknown) { state.error = '当前检查未全部通过，只能选择“有限制地接受”并填写说明。'; render(); return; }
      if (!confirm('确认接受这一版交付？后台将再次核对实际产物。')) return;
      work(async () => { await api.call('acceptDelivery', {deliveryId: item.delivery_id},
        {expected_task_version: review.task_version, accept_with_limits: false, note: note.value});
        state.detail = await api.call('deliveryReview', {deliveryId: item.delivery_id}); });
    }, 'primary'),
    button('有限制地接受', () => {
      if (!note.value.trim()) { state.error = '请填写限制或理由。'; render(); return; }
      if (!confirm('确认有限制地接受这一版交付？原检查结论不会改变。')) return;
      work(async () => { await api.call('acceptDelivery', {deliveryId: item.delivery_id},
        {expected_task_version: review.task_version, accept_with_limits: true, note: note.value.trim()});
        state.detail = await api.call('deliveryReview', {deliveryId: item.delivery_id}); });
    }));
}
function decisionsPage(content) {
  add(content, section('待我决定', state.project ? `当前项目：${state.project.name}` : '全部可见任务'));
  if (!state.detail?.length) add(content, empty('当前范围没有等待决定的运行。'));
  for (const item of state.detail || []) add(content, listRow(item.title, item.question, () => {
    state.detail = item; state.page = 'decision-detail'; render();
  }, '查看依据'));
  if (state.nextCursor) add(content, button('加载更多待决定', () => more('decisions', state.nextCursor, state.project?.project_id)));
}
function decisionDetailPage(content) {
  const item = state.detail;
  add(content, section('决定详情', item?.title || ''), panel('待回答的问题', item?.question || ''));
  add(content, panel('处理边界', '此运行正在等待业务决定。若原任务要求有误，可修订任务；原运行不会自动恢复，仍需有权处理的人核对后续计划。'));
  // 要改文件这一种：主人点头就写下去，不必再写一段结论。
  if (item?.kind === 'write_approval' && item?.approvable) {
    const card = panel('要改文件了，先看一眼', item?.detail || '这次要写入的文件见上。');
    card.append(button('批准这次写入', () => work(async () => {
      await api.call('approveWrite', {taskId: item.task_id});
      state.detail = await loadTaskDetail(item.task_id);
      state.page = 'task-detail';
    }), 'primary'));
    add(content, card);
    add(content, notice('批准只对这一条任务的这一版有效，不是长期放行；批完任务会自己接着往下跑。'));
    return;
  }
  if (canApprove()) {
    const card = el('div', 'panel');
    add(card, el('h2', '', '给出结论'));
    card.append(el('p', 'muted', '结论会留档（谁、何时、结论、依据）。结论落档不等于事情跑起来：客户还要再提出一次重做，并等有权的人放行。'));
    const questionWrap = el('label', 'formrow');
    const question = el('textarea', 'field'); question.value = item?.question || '';
    add(questionWrap, el('span', 'label', '待回答的问题'), question);
    const [conclusionWrap, conclusion] = input('结论', '你给出的答案');
    const [basisWrap, basis] = input('依据', '为什么是这个结论');
    add(card, questionWrap, conclusionWrap, basisWrap, button('记录结论', () => {
      if (!conclusion.value.trim() || !basis.value.trim()) { state.error = '结论与依据都必须填写。'; render(); return; }
      work(async () => {
        await api.call('recordDecision', {taskId: item.task_id}, {
          client_request_id: crypto.randomUUID(), run_id: item.run_id,
          question: question.value.trim() || item?.question || '', conclusion: conclusion.value.trim(),
          basis: basis.value.trim()});
        state.detail = await loadTaskDetail(item.task_id);
        state.page = 'task-detail';
      });
    }, 'primary'));
    add(content, card);
  }
  if (canRun()) add(content, button('核对并修订任务要求', () => work(async () => {
    state.detail = {taskId: item.task_id, progress: await api.call('progress', {taskId: item.task_id})};
    state.page = 'task-revise';
  }), 'primary'));
  if (canRun()) add(content, button('停止此运行后续派发', () => {
    state.detail = item; state.page = 'decision-confirm'; render();
  }, 'warn'));
  add(content, notice('给出结论只留档，不会恢复旧运行；结论落档后还需要客户提出重做、并由有权的人放行。'));
}
function decisionConfirmPage(content) {
  const item = state.detail;
  add(content, section('停止运行确认', item?.title || ''),
    panel('影响范围', `只请求停止运行 ${item?.run_id || ''} 的后续派发。已经在途的动作需核对实际结果。`),
    panel('原问题', item?.question || ''));
  if (!item) return;
  add(content, button('确认请求停止', () => work(async () => {
    await api.call('stopRun', {runId: item.run_id});
    state.detail = (await api.call('decisions', state.project ? {project_id: state.project.project_id} : {})).items;
    state.page = 'decisions';
  }), 'warn'), button('返回详情', () => { state.detail = item; state.page = 'decision-detail'; render(); }));
}
function taskRevisePage(content) {
  const {taskId, progress} = state.detail || {};
  add(content, section('修订任务要求', '新要求形成新版本；等待决定的旧运行不会自动恢复。'));
  if (!progress) return;
  const card = panel('核对新版本', `当前任务版本：${progress.task_version}`);
  const fields = [
    ['原要求', progress.request_text], ['目标', progress.objective],
    ['验收要求（每行一项）', (progress.criteria || []).join('\n')],
    ['限制（每行一项）', (progress.constraints || []).join('\n')],
  ].map(([label, value]) => {
    const wrap = el('label', 'formrow'); const area = el('textarea', 'field'); area.value = value;
    add(wrap, el('span', 'label', label), area); card.append(wrap); return area;
  });
  card.append(button('提交新版本', () => {
    const [request, objective, criteria, constraints] = fields.map(field => field.value.trim());
    const checks = criteria.split('\n').map(x => x.trim()).filter(Boolean);
    if (!request || !objective || !checks.length) { state.error = '原要求、目标和验收要求不能为空。'; render(); return; }
    if (!confirm('确认建立新的任务要求版本？旧运行不会自动继续。')) return;
    work(async () => {
      const updated = await api.call('reviseTask', {taskId}, {
        client_request_id: crypto.randomUUID(), expected_task_version: progress.task_version,
        spec: {request_text: request, objective, criteria: checks,
          constraints: constraints.split('\n').map(x => x.trim()).filter(Boolean)},
      });
      state.detail = {taskId, progress: updated}; state.page = 'task-revise';
    });
  }, 'primary'));
  add(content, card);
}
// 候选状态的业务说法：内部状态词不直接摆给客户看。
function candidateStateText(item) {
  if (item.revoked) return '已撤回';
  if (item.published) return '已发布';
  if (item.state === 'evaluated') return '已验证，未发布';
  if (item.state === 'published') return '已发布';
  if (item.state === 'withdrawn') return '已撤回';
  return '待验证';
}
function knowledgePage(content) {
  add(content, section('知识与经验', '候选、验证、发布和撤回是不同状态；未发布候选不自动成为能力。'));
  const candidates = panel('经验候选');
  for (const item of state.detail?.candidates || []) candidates.append(listRow(item.title,
    `${candidateStateText(item)} · 验证 ${item.validation_count} 次`,
    () => work(async () => { state.detail = await api.call('knowledgeCandidate', {candidateId: item.candidate_id}); state.page = 'knowledge-detail'; }), '详情'));
  if (!state.detail?.candidates?.length) candidates.append(empty('没有可见候选。'));
  const experiences = panel('已发布经验');
  for (const item of state.detail?.experiences || []) experiences.append(listRow(item.title,
    `${item.scope} · ${item.available ? '可用' : '不可用'}`,
    () => work(async () => { state.detail = await api.call('knowledgeCandidate', {candidateId: item.candidate_id}); state.page = 'knowledge-detail'; }), '详情'));
  if (!state.detail?.experiences?.length) experiences.append(empty('没有可用经验。'));
  add(content, candidates, experiences);
}
function knowledgeDetailPage(content) {
  const item = state.detail;
  add(content, section(item?.title || '经验详情', item?.scope || ''));
  if (!item) return;
  add(content, panel('内容', item.statement), panel('当前状态', candidateStateText(item)),
    panel('状态与证据',
      `版本 ${item.version} · 验证 ${item.validation_count} 次 · 反例 ${item.rejected_attempts} 次 · 采用 ${item.adoption_count} 次`));
  // 人批准留档是业务事实（谁批的、什么时候、依据是什么），客户侧视图本来就会返回它。
  if (item.approval) add(content, panel('人批准留档',
    `批准人 ${item.approval.approver} · 批准时间 ${item.approval.approved_at} · 依据 ${item.approval.basis}`));
  if (!(state.identity?.scopes || []).includes('approve')) return;
  // 按钮按真实状态给：已撤回是终点（后台拒绝再发布），已发布才能撤回。
  if (item.revoked) {
    add(content, notice('这条经验已撤回，不能再发布或撤回。撤回记录已留存。'));
    return;
  }
  const [basisWrap, basis] = input('批准依据'); const [reasonWrap, reason] = input('发布/撤回原因');
  add(content, basisWrap, reasonWrap);
  const action = item.published ? 'revokeKnowledge' : 'publishKnowledge';
  const label = action === 'revokeKnowledge' ? '撤回经验' : '批准发布';
  add(content, button(label, () => {
    if (!basis.value.trim() || !reason.value.trim()) { state.error = '批准依据和原因必须填写。'; render(); return; }
    if (!confirm(`确认${label}“${item.title}”？此操作会留下人批准记录。`)) return;
    work(async () => {
      await api.call(action, {candidateId: item.candidate_id}, {
        approver: state.identity.principal, approved_at: new Date().toISOString(),
        basis: basis.value.trim(), reason: reason.value.trim(),
      });
      state.detail = await api.call('knowledgeCandidate', {candidateId: item.candidate_id});
    });
  }, action === 'revokeKnowledge' ? 'warn' : 'primary'));
}
function materialsPage(content) {
  const head = section('资料', '上传与撤回均由后端记录。');
  if (canRun()) head.append(button('上传资料', () => switchPage('upload'), 'primary')); add(content, head);
  if (!state.detail?.length) add(content, empty('没有可见资料。'));
  for (const item of state.detail || []) add(content, listRow(item.filename, `${item.size_bytes} 字节 · ${item.created_at}`,
    () => work(async () => {
      const upload = await api.call('upload', {uploadId: item.upload_id});
      const deletions = await api.call('deletions', {uploadId: item.upload_id});
      state.page = 'material-detail'; state.detail = {...upload, deletions};
    }), '详情'));
  if (state.nextCursor) add(content, button('加载更多资料', () => more('uploads', state.nextCursor)));
}
function uploadPage(content) {
  add(content, section('上传资料', '提交文件时同时记录谁同意、依据和范围。'));
  const card = panel('文件与同意凭据');
  const fileName = el('div', 'smalltext', state.uploadFile?.filename || '尚未选择文件');
  const [personWrap, person] = input('同意人', '姓名或明确主体');
  const [basisWrap, basis] = input('同意依据', '例如书面同意');
  const [scopeWrap, scope] = input('使用范围', '说明允许怎样使用');
  add(card, button('选择本机文件', async () => {
    try { state.uploadFile = await api.chooseUpload(); fileName.textContent = state.uploadFile?.filename || '尚未选择文件'; }
    catch (error) { state.error = error.message || String(error); render(); }
  }), fileName, personWrap, basisWrap, scopeWrap,
  button('上传并记录同意', () => work(async () => {
    if (!state.uploadFile) throw new Error('请先选择文件');
    await api.call('createUpload', {}, {...state.uploadFile, content_type: 'application/octet-stream',
      consent: {consented_by: person.value.trim(), basis: basis.value.trim(), scope: scope.value.trim()}});
    state.uploadFile = null;
    state.page = 'materials'; state.detail = (await api.call('uploads')).items;
  }), 'primary'));
  add(content, card);
}
function materialDetailPage(content) {
  const item = state.detail;
  add(content, section(item?.filename || '资料详情', '原文调取会留痕；撤回后附件删除、回执保留。'));
  if (!item) return;
  add(content, panel('资料归属', `上传者：${item.owner} · 归属任务：${item.task_id || '无'} · 留存至：${item.retention_until}`),
    panel('同意凭据', `同意人：${item.consent?.consented_by || ''} · 依据：${item.consent?.basis || ''} · 范围：${item.consent?.scope || ''}`));
  if (!item.deletions?.length) add(content, button('调取原文到本机', () => work(async () => {
    const saved = await api.downloadUpload(item.upload_id, item.filename);
    if (saved.saved) state.detail = {...item, savedAs: saved.filename};
  })));
  if (item.savedAs) add(content, notice(`原文已保存为 ${item.savedAs}；后台会记录这次调取。`));
  add(content, button('查看撤回回执', () => work(async () => {
    state.detail = {...item, deletions: await api.call('deletions', {uploadId: item.upload_id})};
  })));
  if (canRun()) add(content, button('撤回并删除附件', () => { state.detail = item; state.page = 'revoke-confirm'; render(); }, 'warn'));
  for (const receipt of item.deletions || []) add(content, panel('撤回回执', `${receipt.at} · ${receipt.actor} · 附件删除 ${receipt.attachments_deleted} · ${receipt.reason}`));
}
function revokeConfirmPage(content) {
  const item = state.detail;
  add(content, section('撤回确认', item?.filename || ''),
    notice('撤回会删除原文和附件，同意凭据与每次删除回执保留。已经在途的外部动作需另行对账。'));
  if (!item) return;
  const [wrap, reason] = input('撤回原因', '写入本次回执');
  add(content, wrap, button('确认撤回', () => work(async () => {
    await api.call('revokeUpload', {uploadId: item.upload_id}, {reason: reason.value.trim()});
    state.detail = {...item, deletions: await api.call('deletions', {uploadId: item.upload_id})};
    state.page = 'material-detail';
  }), 'warn'), button('返回资料', () => { state.detail = item; state.page = 'material-detail'; render(); }));
}
function filesPage(content) {
  add(content, section('项目文件', state.project?.name || '请先选择项目'));
  if (!state.project?.folder_bound) { add(content, notice('项目未绑定目录。文件读取、写入和命令均关闭。')); return; }
  if (state.detail?.relative_path) {
    const parts = state.detail.relative_path.split('/'); parts.pop();
    add(content, button('返回上级目录', () => work(async () => {
      state.detail = await api.call('files', {projectId: state.project.project_id, path: parts.join('/')});
    })));
  }
  for (const item of state.detail?.items || []) add(content, listRow(item.name, item.kind,
    () => work(async () => { if (item.kind === 'directory') { state.detail = await api.call('files', {projectId: state.project.project_id, path: item.relative_path}); }
      else { state.page = 'file-preview'; state.detail = await api.call('preview', {projectId: state.project.project_id, path: item.relative_path}); } }), '查看'));
}
function filePreview(content) {
  add(content, section('文件预览', state.detail?.relative_path || ''), panel('只读内容'));
  content.lastChild.append(el('pre', 'mono', state.detail?.content || ''));
  if (canRun() && state.detail?.relative_path) add(content, button('提出修改', () => {
    state.detail = {preview: state.detail}; state.page = 'file-edit'; render();
  }, 'primary'));
}
function fileEditPage(content) {
  const original = state.detail?.preview;
  add(content, section('修改项目文件', original?.relative_path || ''), notice('请先核对目标路径；下一步只生成差异提案，不会直接写文件。'));
  if (!original) return;
  const card = panel('新内容'); const editor = el('textarea', 'field'); editor.value = original.content; editor.style.minHeight = '300px';
  add(card, editor, button('生成差异', () => work(async () => {
    const proposal = await api.call('proposal', {projectId: state.project.project_id}, {
      client_request_id: crypto.randomUUID(), relative_path: original.relative_path,
      expected_digest: original.digest, content: editor.value,
    });
    state.detail = {proposal}; state.page = 'write-review';
  }), 'primary')); add(content, card);
}
function writeReviewPage(content) {
  const proposal = state.detail?.proposal;
  add(content, section('写入核对', '只批准这一份文件、这一版内容。'));
  if (!proposal) return;
  add(content, panel('目标文件', proposal.relative_path));
  const diffPanel = panel('具体差异'); diffPanel.append(el('pre', 'mono', proposal.diff || '内容未变化')); add(content, diffPanel);
  add(content, button('确认本次写入', () => {
    if (!confirm(`确认写入 ${proposal.relative_path}？后台会重新核对当前文件版本。`)) return;
    work(async () => { const receipt = await api.call('applyProposal', {proposalId: proposal.proposal_id});
      state.detail = {receipt}; state.page = 'write-receipt'; });
  }, 'primary'), button('放弃', () => switchPage('files'), 'warn'));
}
function writeReceiptPage(content) {
  const receipt = state.detail?.receipt;
  add(content, section('本次写入回执', '文件版本以后台实际核对结果为准。'),
    panel('结果', receipt ? `${receipt.relative_path} · ${receipt.status} · ${receipt.digest}` : '无回执'));
}
function placeholders(content) {
  const labels = {decisions: '待我决定', knowledge: '知识与经验', 'task-draft': '任务草案确认'};
  add(content, section(labels[state.page] || state.page), notice('此页面的任务级接口尚未完成。界面不会从内部流程接口拼凑可操作事项。'));
}
function render() {
  // 重绘前先把消息区的位置记下来（重绘不该把用户翻到的位置弄丢）。
  captureChatScroll();
  root.replaceChildren(); const app = el('div', 'app'); const top = add(el('header', 'top'));
  // 左侧菜单可收起：收起后整条让位，会话区拿到全部宽度（契约 v12 第 12.1 节）。
  const toggle = el('button', 'sideToggle', state.sideCollapsed ? '展开菜单' : '收起菜单');
  toggle.onclick = () => { state.sideCollapsed = !state.sideCollapsed; writeLocal('workbench.sideCollapsed', state.sideCollapsed ? '1' : '0'); render(); };
  add(top, toggle, el('div', 'brand', 'One Agent'), el('div', 'divider'), el('div', 'muted', '工作台'));
  add(top, el('div', 'topspacer'), el('div', 'muted', state.project?.name || '未选择项目'),
    el('div', 'identity', state.identity ? `${state.identity.principal} · ${state.identity.tenant}` : '未连接'));
  const shell = el('div', `shell ${state.sideCollapsed ? 'sidecollapsed' : ''}`); const side = el('nav', 'side');
  const content = el('main', `content ${state.page === 'chat' ? 'chatpage' : ''}`);
  const menu = [['projects', '项目'], ['chat', '对话'], ['tasks', '我的任务'], ['decisions', '待我决定']];
  // 一般不用的入口（项目文件、资料、知识）收在一个可展开的分组里，默认收起——
  // 跟 OpenCode 把 File / Edit / View 那几块藏起来是同一个道理：不是不要，是不占地方。
  const moreMenu = [['files', '项目文件'], ['materials', '资料'], ['knowledge', '知识']];
  for (const [page, label] of menu) { const link = el('button', state.page === page ? 'active' : '', label); link.onclick = () => {
    if (!state.identity) return switchPage('identity');
    if (['chat', 'files'].includes(page) && !state.project) return switchPage('projects');
    switchPage(page);
  }; side.append(link); }
  const moreButton = el('button', `side morebtn ${state.moreOpen ? 'open' : ''}`, '更多');
  moreButton.onclick = () => { state.moreOpen = !state.moreOpen; writeLocal('workbench.moreOpen', state.moreOpen ? '1' : '0'); render(); };
  side.append(moreButton);
  const moreBox = el('div', 'morebox' + (state.moreOpen ? '' : ' hidden'));
  for (const [page, label] of moreMenu) { const link = el('button', state.page === page ? 'active' : '', label); link.onclick = () => {
    if (!state.identity) return switchPage('identity');
    if (['chat', 'files'].includes(page) && !state.project) return switchPage('projects');
    switchPage(page);
  }; moreBox.append(link); }
  side.append(moreBox);
  // 本项目的会话列表也放在左栏（OpenCode 的做法：侧栏列会话），不再单占一列。
  if (state.project && state.page === 'chat') {
    side.append(el('div', 'sidesection', '本项目会话'));
    if (canRun()) side.append(button('新建会话', () => work(async () => {
      const created = await api.call('createConversation', {projectId: state.project.project_id},
        {client_request_id: crypto.randomUUID()});
      await reloadConversations();
      await openConversation(created);
    }), 'sideNew'));
    for (const item of state.conversations) {
      const choice = el('button', `listbtn ${state.conversation?.conversation_id === item.conversation_id ? 'on' : ''}`,
        item.title || '新会话');
      choice.onclick = () => work(async () => {
        await openConversation(item);
      });
      side.append(choice);
    }
    if (state.conversationsCursor) side.append(button('加载更多会话', () => more('conversations', state.conversationsCursor, state.project.project_id)));
  }
  for (const [page, label] of [['settings', '设置'], ['identity', '身份']]) {
    const link = el('button', `sidebottom ${state.page === page ? 'active' : ''}`, label);
    link.onclick = () => { if (!state.identity && page !== 'identity') return switchPage('identity'); switchPage(page); };
    side.append(link);
  }
  side.append(el('div', 'sidefoot', '个人 / OPC 工作台 · 后端保管任务状态与授权事实'));
  if (state.error) content.append(notice(state.error, true));
  if (state.updateHint) content.append(notice(state.updateHint));
  if (!state.identity || state.page === 'identity') identityPage(content);
  else if (state.page === 'projects') projectsPage(content);
  else if (state.page === 'project-setup') setupPage(content);
  else if (state.page === 'project-home') projectHome(content);
  else if (state.page === 'chat') chatPage(content);
  else if (state.page === 'task-draft') taskDraftPage(content);
  else if (state.page === 'tasks') tasksPage(content);
  else if (state.page === 'task-detail') taskDetail(content);
  else if (state.page === 'delivery') deliveryPage(content);
  else if (state.page === 'delivery-review') deliveryReviewPage(content);
  else if (state.page === 'materials') materialsPage(content);
  else if (state.page === 'decisions') decisionsPage(content);
  else if (state.page === 'decision-detail') decisionDetailPage(content);
  else if (state.page === 'decision-confirm') decisionConfirmPage(content);
  else if (state.page === 'task-revise') taskRevisePage(content);
  else if (state.page === 'knowledge') knowledgePage(content);
  else if (state.page === 'settings') settingsPage(content);
  else if (state.page === 'knowledge-detail') knowledgeDetailPage(content);
  else if (state.page === 'upload') uploadPage(content);
  else if (state.page === 'material-detail') materialDetailPage(content);
  else if (state.page === 'revoke-confirm') revokeConfirmPage(content);
  else if (state.page === 'files') filesPage(content);
  else if (state.page === 'file-preview') filePreview(content);
  else if (state.page === 'file-edit') fileEditPage(content);
  else if (state.page === 'write-review') writeReviewPage(content);
  else if (state.page === 'write-receipt') writeReceiptPage(content);
  else placeholders(content);
  add(shell, side, content); add(app, top, shell); root.append(app);
  // 新页面进了文档之后才量得出高度：这时把滚动位置贴回去（贴底或原位）。
  requestAnimationFrame(applyChatScroll);
}

// 启动时的自动连接：桌面应用自己拉起的后台会带一枚本次运行的一次性身份，
// 界面直接用它连上——正常路径里用户不需要手抄令牌。
// 连不上（没有一次性身份、后台是别人起的）就退回身份页，让用户自己填令牌。
async function bootstrap() {
  render();
  // 后台推送的会话状态：收到就重画消息区（自动刷新的入口）。
  try { bridge.onStream(handleStreamEvent); } catch { /* 推送不可用时退回轮询 */ }
  try {
    const info = await api.runtimeInfo();
    if (info?.updateHint) state.updateHint = info.updateHint;
    if (info?.startupError) state.error = info.startupError;
    const session = await api.launchSession();
    if (session?.token && session?.tenant) {
      const epoch = state.epoch;
      const profile = await api.connect({tenant: session.tenant, token: session.token});
      if (epoch !== state.epoch) { await api.disconnect(); return; }
      state.identity = profile;
      state.page = 'projects';
      const result = await api.call('projects');
      state.projects = result.items; state.projectsCursor = result.next_cursor;
      // 模型目录先取回来：任务侧的模型选择器也要用它（建任务、提启动请求）。
      await loadModels();
      render();
      return;
    }
  } catch (error) {
    const message = error.message || String(error);
    if (!/AUTH_EXPIRED/.test(message)) state.error = message.replace(/^Error invoking remote method '[^']+': Error: /, '');
  }
  render();
}
bootstrap();
