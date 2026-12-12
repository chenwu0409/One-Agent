const root = document.getElementById('app');
const state = {identity: null, page: 'identity', projects: [], projectsCursor: null,
  project: null, conversations: [], conversationsCursor: null, conversation: null,
  detail: null, nextCursor: null, draft: null, uploadFile: null, error: '', epoch: 0,
  newConversation: false, renaming: null, updateHint: '', modelTest: null,
  // 左侧菜单收起状态、模型目录与当前选中的模型：都是界面自己的事，不进业务数据。
  sideCollapsed: readLocal('workbench.sideCollapsed') === '1',
  catalog: null, modelKey: readLocal('workbench.modelKey') || ''};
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
  state.projectsCursor = null; state.conversationsCursor = null; state.nextCursor = null;
  state.draft = null; state.uploadFile = null; state.page = 'identity';
  state.newConversation = false; state.renaming = null; state.catalog = null;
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
function switchPage(page) { state.epoch++; state.page = page; state.detail = null; state.nextCursor = null; state.error = ''; state.newConversation = false; state.renaming = null; render(); if (['tasks', 'materials', 'files', 'chat', 'projects', 'decisions', 'knowledge', 'settings'].includes(page)) refresh(); }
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
      if (conversationId) { const messages = await api.call('messages', {conversationId}); if (epoch === state.epoch) state.detail = messages; }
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
  state.conversationsCursor = null; state.nextCursor = null;
  state.draft = null; state.uploadFile = null; state.newConversation = false; state.renaming = null;
  state.page = 'project-home'; render();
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
  const layout = el('div', 'chatlayout');
  const sessions = panel('本项目会话');
  const main = el('div', 'chatmain');
  const info = panel('任务边界', '对话只是澄清入口；请核对目标与验收标准后，再创建独立任务。');
  const head = add(el('div', 'chathead'),
    el('h1', 'chattitle', state.conversation ? (state.conversation.title || '新会话') : '选择一条会话'),
    el('div', 'smalltext', `当前项目：${state.project?.name || ''} · 会话不会跨项目混用`));
  const headActions = el('div', 'chatheadactions');
  add(main, head, headActions);
  if (canRun()) {
    // 新建会话不必先命名：点一下就建，标题先空着，等第一条问题再由系统取名（也可随时自己改）。
    add(sessions, button('新建会话', () => work(async () => {
      const created = await api.call('createConversation', {projectId: state.project.project_id},
        {client_request_id: crypto.randomUUID()});
      state.conversation = created;
      await reloadConversations();
      state.detail = await api.call('messages', {conversationId: created.conversation_id});
    }), 'primary'));
  }
  for (const item of state.conversations) {
    const choice = el('button', `listbtn ${state.conversation?.conversation_id === item.conversation_id ? 'on' : ''}`,
      item.title || '新会话');
    choice.onclick = () => work(async () => { state.conversation = item; state.detail = await api.call('messages', {conversationId: item.conversation_id}); });
    sessions.append(choice);
  }
  if (state.conversationsCursor) sessions.append(button('加载更多会话', () => more('conversations', state.conversationsCursor, state.project.project_id)));
  // 消息区自己滚动；输入区固定在会话窗口底部（见契约 v12 第 12.1 节）。
  const messages = el('div', 'messages');
  for (const item of state.detail?.items || []) add(messages, add(el('div', `msg ${item.role === 'user' ? 'user' : 'agent'}`), el('div', 'who', item.role === 'user' ? '我' : 'One Agent'), el('div', '', item.content)));
  add(main, messages);
  if (state.conversation) {
    const draft = el('textarea', 'field composerinput');
    draft.placeholder = '描述目标，或回答 One Agent 的澄清问题';
    const send = () => work(async () => {
      const content = draft.value.trim();
      if (!content) throw new Error('请先写下要问的内容');
      await api.call('sendMessage', {conversationId: state.conversation.conversation_id},
        {client_request_id: crypto.randomUUID(), content, use_project_files: false,
          model: state.modelKey || ''});
      draft.value = '';
      state.detail = await api.call('messages', {conversationId: state.conversation.conversation_id});
      // 第一条问题发出后系统会按它给会话取名，列表要跟着刷新一次。
      await reloadConversations();
    });
    draft.addEventListener('keydown', event => {
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); send(); }
    });
    const composer = el('div', 'composer');
    const row = el('div', 'composerrow');
    add(row, draft, button('发送', send, 'primary'));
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
    add(composer, row, bar);
    if (canRun()) add(main, composer);
    headActions.append(button('刷新回复', refresh));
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
            state.renaming = null;
            await reloadConversations();
          }), 'primary'),
          button('取消', () => { state.renaming = null; render(); }));
      } else {
        headActions.append(button('重命名', () => { state.renaming = state.conversation.conversation_id; render(); }));
      }
    }
    if (canRun()) info.append(button('核对任务草案', () => {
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
  add(layout, sessions, main, info); add(content, layout);
}
function settingsPage(content) {
  add(content, section('设置', '模型与接入信息。密钥只存在后台内存里，默认不落盘。'));
  const dirCard = panel('可用模型', '对话输入框下方选的就是这里列出来的模型。');
  const providers = state.catalog?.providers || [];
  if (!providers.length) add(dirCard, empty('还没取到模型目录。'));
  for (const provider of providers) {
    const credential = provider.credential || {};
    const row = el('div', 'cardrow');
    const copy = add(el('div'), el('strong', '', provider.label || provider.key),
      el('div', 'smalltext', `接入信息：${credential.has_key ? (credential.masked_key || '已配置') : '未配置'}`));
    const models = (provider.models || []).map(item => `${item.name || item.model}（${item.key}）`).join('、');
    add(row, copy, el('div', 'smalltext', models || '暂无模型'));
    dirCard.append(row);
  }
  add(content, dirCard);

  const card = panel('添加模型', '任何 OpenAI 兼容的服务都可以接上。保存后它会出现在模型列表里。');
  const options = providers.map(provider => ({key: provider.key, label: provider.label || provider.key}));
  if (!options.length) options.push({key: 'custom', label: '自定义（任意 OpenAI 兼容服务）'});
  const [providerWrap, providerSelect] = selectField('服务来源', options, options[0].key, () => {
    const provider = providers.find(item => item.key === providerSelect.value);
    url.value = provider?.default_base_url || '';
  });
  const [urlWrap, url] = input('服务地址', '例如 https://api.example.com/v1');
  const [keyWrap, key] = input('API Key', '留空表示沿用已配置的密钥', 'password');
  const [modelWrap, model] = input('模型名', '例如 gpt-4o-mini');
  const payload = () => ({
    provider: providerSelect.value,
    base_url: url.value.trim(),
    api_key: key.value.trim() ? key.value.trim() : null,
    model: model.value.trim(),
  });
  add(card, providerWrap, urlWrap, keyWrap, modelWrap,
    button('测试连通性', () => work(async () => {
      const body = payload();
      if (!body.model) throw new Error('请先填模型名');
      state.modelTest = await api.call('testModel', {}, body);
    })),
    button('保存并加入模型列表', () => work(async () => {
      const body = payload();
      if (!body.model) throw new Error('请先填模型名');
      const created = await api.call('addCustomModel', {}, body);
      state.modelTest = {ok: true, reply: `已加入模型列表：${created.model || created.key}`, latency_ms: 0};
      key.value = '';
      await loadModels();
      state.modelKey = created.key || '';
      writeLocal('workbench.modelKey', state.modelKey);
    }), 'primary'));
  if (state.modelTest) {
    add(card, state.modelTest.ok
      ? notice(state.modelTest.reply ? `${state.modelTest.reply}（${state.modelTest.latency_ms || 0} 毫秒）` : '连通')
      : notice(state.modelTest.error || '不通', true));
  }
  add(content, card, notice('密钥默认只留在后台内存里，后台一退出就没了；界面只显示掩码。'));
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
  add(card, titleWrap, requestWrap, objectiveWrap, criteriaWrap, constraintsWrap, modelWrap,
    button('确认建立任务', () => work(async () => {
      const specs = criteriaArea.value.split('\n').map(x => x.trim()).filter(Boolean);
      if (!title.value.trim() || !request.value.trim() || !objective.value.trim() || !specs.length) {
        throw new Error('标题、原要求、目标和至少一条验收要求都必须填写');
      }
      const created = await api.call('createTask', {}, {
        client_request_id: draft.requestId, title: title.value.trim(),
        project_id: state.project.project_id, origin_conversation_id: draft.conversationId,
        model_key: modelSelect ? modelSelect.value : '',
        spec: {request_text: request.value.trim(), objective: objective.value.trim(),
          criteria: specs, constraints: constraintsArea.value.split('\n').map(x => x.trim()).filter(Boolean)},
      });
      state.draft = null; state.page = 'task-detail';
      state.detail = {task: created, runs: [], progress: await api.call('progress', {taskId: created.task_id})};
    }), 'primary'), button('返回继续澄清', () => switchPage('chat')));
  add(content, card);
}
function tasksPage(content) {
  add(content, section('我的任务', state.project ? `当前项目：${state.project.name}` : '全部可见项目'));
  if (!state.detail?.length) add(content, empty('当前范围没有任务。'));
  for (const item of state.detail || []) add(content, listRow(item.title, `创建于 ${item.created_at || ''}`, () => work(async () => {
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
      el('p', 'muted', `规划作业 ${detail.release.planning_job_id || ''}　状态 ${detail.release.job_status || ''}`));
  }
  return card;
}
function taskDetail(content) {
  const detail = state.detail; add(content, section(detail?.task?.title || '任务详情', '任务状态来自后端记录'));
  if (!detail?.task) return;
  add(content, panel('任务', `编号 ${detail.task.task_id} · 版本 ${detail.task.version}`),
    panel('原要求', detail.progress?.request_text || '未取得原要求'),
    panel('目标', detail.progress?.objective || '未取得目标'));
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
  root.replaceChildren(); const app = el('div', 'app'); const top = add(el('header', 'top'));
  // 左侧菜单可收起：收起后整条让位，会话区拿到全部宽度（契约 v12 第 12.1 节）。
  const toggle = el('button', 'sideToggle', state.sideCollapsed ? '展开菜单' : '收起菜单');
  toggle.onclick = () => { state.sideCollapsed = !state.sideCollapsed; writeLocal('workbench.sideCollapsed', state.sideCollapsed ? '1' : '0'); render(); };
  add(top, toggle, el('div', 'brand', 'One Agent'), el('div', 'divider'), el('div', 'muted', '工作台'));
  add(top, el('div', 'topspacer'), el('div', 'muted', state.project?.name || '未选择项目'),
    el('div', 'identity', state.identity ? `${state.identity.principal} · ${state.identity.tenant}` : '未连接'));
  const shell = el('div', `shell ${state.sideCollapsed ? 'sidecollapsed' : ''}`); const side = el('nav', 'side');
  const content = el('main', `content ${state.page === 'chat' ? 'chatpage' : ''}`);
  const menu = [['projects', '项目'], ['chat', '对话'], ['tasks', '我的任务'], ['files', '项目文件'], ['decisions', '待我决定'], ['materials', '资料'], ['knowledge', '知识'], ['settings', '设置'], ['identity', '身份']];
  for (const [page, label] of menu) { const link = el('button', state.page === page ? 'active' : '', label); link.onclick = () => {
    if (!state.identity) return switchPage('identity');
    if (['chat', 'files'].includes(page) && !state.project) return switchPage('projects');
    switchPage(page);
  }; side.append(link); }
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
}

// 启动时的自动连接：桌面应用自己拉起的后台会带一枚本次运行的一次性身份，
// 界面直接用它连上——正常路径里用户不需要手抄令牌。
// 连不上（没有一次性身份、后台是别人起的）就退回身份页，让用户自己填令牌。
async function bootstrap() {
  render();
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
