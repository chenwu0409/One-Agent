/* ap-client.js —— 控制台用的薄客户端。
 *
 * 只做三件事：拼请求、发请求、把错误归一。
 * 字段与路径一律按接口契约（/v1/*）来，不再在页面里各处手拼 URL。
 *
 * 契约版本随请求头带出去，页面可以据此判断服务端是不是同一版。
 */
'use strict';

const ApClient = (() => {
  let token = '';
  let tenant = '';

  function setAuth(opts) {
    opts = opts || {};
    if (typeof opts.token === 'string') token = opts.token;
    if (typeof opts.tenant === 'string') tenant = opts.tenant;
  }

  function headers() {
    const h = { 'Accept': 'application/json' };
    if (token) h['Authorization'] = 'Bearer ' + token;
    if (tenant) h['X-Ap-Tenant'] = tenant;
    return h;
  }

  function query(params) {
    if (!params) return '';
    const parts = [];
    Object.keys(params).forEach(k => {
      if (params[k] === undefined || params[k] === null || params[k] === '') return;
      parts.push(encodeURIComponent(k) + '=' + encodeURIComponent(params[k]));
    });
    return parts.length ? '?' + parts.join('&') : '';
  }

  class ApiError extends Error {
    constructor(code, message, status, body) {
      super(message || code);
      this.code = code;
      this.status = status;
      this.body = body;
    }
  }

  async function request(method, path, opts) {
    opts = opts || {};
    const h = headers();
    let body;
    if (opts.body !== undefined) {
      h['Content-Type'] = 'application/json';
      body = JSON.stringify(opts.body);
    }
    const res = await fetch(path + query(opts.params), {
      method: method,
      headers: h,
      body: body,
    });
    if (opts.blob && res.ok) return res.blob();
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
    if (!res.ok) {
      const code = (data && (data.error || data.code)) || ('http_' + res.status);
      const msg = (data && (data.message || data.detail)) || ('请求失败（HTTP ' + res.status + '）');
      throw new ApiError(code, msg, res.status, data);
    }
    return data;
  }

  const api = {
    getCheckDispatchScope: (id, criterion) => request('GET', '/v3/tasks/' + encodeURIComponent(id) + '/check-dispatch-scopes/' + encodeURIComponent(criterion)),
    createTaskContinuation: (id, body) => request('POST', '/v3/tasks/' + encodeURIComponent(id) + '/continuations', { body }),
    listTaskContinuations: id => request('GET', '/v3/tasks/' + encodeURIComponent(id) + '/continuations'),
    getTaskContinuation: id => request('GET', '/v3/continuations/' + encodeURIComponent(id)),
    enableTaskContinuation: (id, body) => request('POST', '/v3/continuations/' + encodeURIComponent(id) + '/enable', { body }),
    advanceTaskContinuation: (id, body) => request('POST', '/v3/continuations/' + encodeURIComponent(id) + '/advance', { body }),
    resumeTaskContinuation: (id, body) => request('POST', '/v3/continuations/' + encodeURIComponent(id) + '/resume', { body }),
    stopTaskContinuation: (id, body) => request('POST', '/v3/continuations/' + encodeURIComponent(id) + '/stop', { body }),
    ApiError: ApiError,
    setAuth: setAuth,

    // Task v3: explicit domain identities; never alias these to conversation handles.
    createTask: body => request('POST', '/v3/tasks', { body }),
    listTasks: params => request('GET', '/v3/tasks', { params }),
    createIntakeSession: body => request('POST', '/v3/intake-sessions', { body }),
    listIntakeSessions: params => request('GET', '/v3/intake-sessions', { params }),
    getIntakeSession: id => request('GET', '/v3/intake-sessions/' + encodeURIComponent(id)),
    createIntakeAttempt: (id, body) => request('POST', '/v3/intake-sessions/' + encodeURIComponent(id) + '/attempts', { body }),
    listIntakeAttempts: id => request('GET', '/v3/intake-sessions/' + encodeURIComponent(id) + '/attempts'),
    getIntakeAttempt: id => request('GET', '/v3/intake-attempts/' + encodeURIComponent(id)),
    executeIntakeAttempt: id => request('POST', '/v3/intake-attempts/' + encodeURIComponent(id) + '/execute'),
    stopIntakeAttempt: id => request('POST', '/v3/intake-attempts/' + encodeURIComponent(id) + '/stop'),
    listCapabilities: () => request('GET', '/v3/capabilities'),
    createTaskPlan: (id, body) => request('POST', '/v3/tasks/' + encodeURIComponent(id) + '/plans', { body }),
    getTaskPlan: id => request('GET', '/v3/plans/' + encodeURIComponent(id)),
    createPlanningJob: (id, body) => request('POST', '/v3/tasks/' + encodeURIComponent(id) + '/planning-jobs', { body }),
    createReviewAutomation: (id, body) => request('POST', '/v3/tasks/' + encodeURIComponent(id) + '/review-automations', { body }),
    listReviewAutomations: id => request('GET', '/v3/tasks/' + encodeURIComponent(id) + '/review-automations'),
    getReviewAutomation: id => request('GET', '/v3/review-automations/' + encodeURIComponent(id)),
    advanceReviewAutomation: id => request('POST', '/v3/review-automations/' + encodeURIComponent(id) + '/advance', { body: {} }),
    stopReviewAutomation: id => request('POST', '/v3/review-automations/' + encodeURIComponent(id) + '/stop', { body: {} }),
    resumeReviewAutomation: (id, body) => request('POST', '/v3/review-automations/' + encodeURIComponent(id) + '/resume', { body }),
    createCodeCheckJob: (id, body) => request('POST', '/v3/runs/' + encodeURIComponent(id) + '/isolated-checks', { body }),
    listCodeCheckJobs: id => request('GET', '/v3/runs/' + encodeURIComponent(id) + '/isolated-checks'),
    getCodeCheckJob: id => request('GET', '/v3/isolated-checks/' + encodeURIComponent(id)),
    runCodeCheckJob: id => request('POST', '/v3/isolated-checks/' + encodeURIComponent(id) + '/run', { body: {} }),
    stopCodeCheckJob: id => request('POST', '/v3/isolated-checks/' + encodeURIComponent(id) + '/stop', { body: {} }),
    getCodeCheckLogs: id => request('GET', '/v3/isolated-checks/' + encodeURIComponent(id) + '/logs'),
    getCodeCheckScreenshot: id => request('GET', '/v3/isolated-checks/' + encodeURIComponent(id) + '/screenshot', { blob: true }),
    createReviewJob: (id, body) => request('POST', '/v3/runs/' + encodeURIComponent(id) + '/review-jobs', { body }),
    getReviewJob: id => request('GET', '/v3/review-jobs/' + encodeURIComponent(id)),
    listReviewJobs: id => request('GET', '/v3/runs/' + encodeURIComponent(id) + '/review-jobs'),
    runReviewJob: id => request('POST', '/v3/review-jobs/' + encodeURIComponent(id) + '/run', { body: {} }),
    resumeReviewJob: (id, body) => request('POST', '/v3/review-jobs/' + encodeURIComponent(id) + '/resume', { body }),
    stopReviewJob: id => request('POST', '/v3/review-jobs/' + encodeURIComponent(id) + '/stop', { body: {} }),
    getPlanningJob: id => request('GET', '/v3/planning-jobs/' + encodeURIComponent(id)),
    listPlanningJobs: id => request('GET', '/v3/tasks/' + encodeURIComponent(id) + '/planning-jobs'),
    advancePlanningJob: id => request('POST', '/v3/planning-jobs/' + encodeURIComponent(id) + '/advance'),
    stopPlanningJob: id => request('POST', '/v3/planning-jobs/' + encodeURIComponent(id) + '/stop'),
    listTaskPlans: id => request('GET', '/v3/tasks/' + encodeURIComponent(id) + '/plans'),
    listTaskRuns: (id, params) => request('GET', '/v3/tasks/' + encodeURIComponent(id) + '/runs', { params }),
    getTaskRevision: (id, revisionId) => request('GET', '/v3/tasks/' + encodeURIComponent(id) + '/revisions/' + encodeURIComponent(revisionId)),
    getTask: id => request('GET', '/v3/tasks/' + encodeURIComponent(id)),
    reviseTask: (id, body) => request('POST', '/v3/tasks/' + encodeURIComponent(id) + '/revisions', { body }),
    queueTaskRun: (id, body) => request('POST', '/v3/tasks/' + encodeURIComponent(id) + '/runs', { body }),
    getTaskRun: id => request('GET', '/v3/runs/' + encodeURIComponent(id)),
    stopTaskRun: id => request('POST', '/v3/runs/' + encodeURIComponent(id) + '/stop'),
    executeTaskRun: (id, body) => request('POST', '/v3/runs/' + encodeURIComponent(id) + '/execute', { body }),
    resumeTaskRun: (id, body) => request('POST', '/v3/runs/' + encodeURIComponent(id) + '/resume', { body }),
    getTaskRunSteps: id => request('GET', '/v3/runs/' + encodeURIComponent(id) + '/steps'),
    superviseTaskRun: (id, body) => request('POST', '/v3/runs/' + encodeURIComponent(id) + '/supervise', { body }),
    getTaskRunSupervision: id => request('GET', '/v3/runs/' + encodeURIComponent(id) + '/supervision'),
    getAutomaticVerification: id => request('GET', '/v3/runs/' + encodeURIComponent(id) + '/automatic-verification'),
    createRepairCycle: (id, body) => request('POST', '/v3/runs/' + encodeURIComponent(id) + '/repair-cycles', { body }),
    getRepairCycle: id => request('GET', '/v3/repair-cycles/' + encodeURIComponent(id)),
    listRepairCycles: id => request('GET', '/v3/tasks/' + encodeURIComponent(id) + '/repair-cycles'),
    advanceRepairCycle: id => request('POST', '/v3/repair-cycles/' + encodeURIComponent(id) + '/advance', { body: {} }),
    stopRepairCycle: id => request('POST', '/v3/repair-cycles/' + encodeURIComponent(id) + '/stop', { body: {} }),
    resumeRepairCycle: (id, body) => request('POST', '/v3/repair-cycles/' + encodeURIComponent(id) + '/resume', { body }),
    createTaskDelivery: (id, body) => request('POST', '/v3/runs/' + encodeURIComponent(id) + '/deliveries', { body }),
    getTaskDelivery: id => request('GET', '/v3/deliveries/' + encodeURIComponent(id)),
    listTaskDeliveries: id => request('GET', '/v3/runs/' + encodeURIComponent(id) + '/deliveries'),
    getDeliveryAcceptance: id => request('GET', '/v3/deliveries/' + encodeURIComponent(id) + '/acceptance'),
    acceptTaskDelivery: (id, body) => request('POST', '/v3/deliveries/' + encodeURIComponent(id) + '/accept', { body }),
    getIntakeDraft: id => request('GET', '/v3/intake-drafts/' + encodeURIComponent(id)),
    confirmIntakeDraft: (id, body) => request('POST', '/v3/intake-drafts/' + encodeURIComponent(id) + '/confirm', { body }),

    // --- 契约 v1 --------------------------------------------------------
    meta: () => request('GET', '/v1/meta'),
    // 我是谁（租户 + 权限）：页面据此决定「管理员」「开发与诊断」给不给我看。
    me: () => request('GET', '/v1/me'),
    run: payload => request('POST', '/v1/runs', { body: payload }),
    getRun: id => request('GET', '/v1/runs/' + encodeURIComponent(id)),
    resume: id => request('POST', '/v1/runs/' + encodeURIComponent(id) + '/resume'),
    // 叫停：不再派发后续动作、不再调模型（已经发出的动作不追回）。
    stop: id => request('POST', '/v1/runs/' + encodeURIComponent(id) + '/stop'),
    // 确认验收：把「完成待验收」变成「已验收」。
    accept: id => request('POST', '/v1/runs/' + encodeURIComponent(id) + '/accept'),
    approvals: threadId => request('GET', '/v1/approvals', { params: { thread_id: threadId } }),
    decideApproval: (id, decision, callIds) => request(
      'POST', '/v1/approvals/' + encodeURIComponent(id),
      { body: { decision: decision, call_ids: callIds || null } }
    ),
    threads: () => request('GET', '/v1/threads'),
    threadState: id => request('GET', '/v1/threads/' + encodeURIComponent(id)),
    threadMessages: id => request('GET', '/v1/threads/' + encodeURIComponent(id) + '/messages'),
    replay: id => request('GET', '/v1/threads/' + encodeURIComponent(id) + '/replay'),
    diagnostics: id => request('GET', '/v1/threads/' + encodeURIComponent(id) + '/diagnostics'),
    usage: () => request('GET', '/v1/usage'),
    models: () => request('GET', '/v1/models'),
    setCredential: payload => request('POST', '/v1/credentials', { body: payload }),
    clearCredential: provider => request('DELETE', '/v1/credentials/' + encodeURIComponent(provider)),
    testModel: payload => request('POST', '/v1/models/test', { body: payload }),
    registerCustomModel: payload => request('POST', '/v1/models/custom', { body: payload }),

    // --- 约束台账 ---------------------------------------------------------
    listConstraints: includeAll => request(
      'GET', '/v1/constraints', { params: { include_all: includeAll ? 'true' : '' } }
    ),
    revokeConstraint: id => request(
      'POST', '/v1/constraints/' + encodeURIComponent(id) + '/revoke'
    ),

    // --- 令牌台账 ---------------------------------------------------------
    issueToken: payload => request('POST', '/v1/tokens', { body: payload }),
    listTokens: () => request('GET', '/v1/tokens'),
    revokeToken: id => request(
      'POST', '/v1/tokens/' + encodeURIComponent(id) + '/revoke'
    ),

    // --- 审计与脱敏体检 ---------------------------------------------------
    listAudit: params => request('GET', '/v1/audit', { params: params }),
    auditSummary: () => request('GET', '/v1/audit/summary'),
    exportAudit: fmt => request('GET', '/v1/audit/export', { params: { fmt: fmt } }),
    scanSecrets: () => request('POST', '/v1/audit/scan'),

    // --- 租户治理 ---------------------------------------------------------
    listTenants: () => request('GET', '/v1/tenants'),
    createTenant: payload => request('POST', '/v1/tenants', { body: payload }),
    updateTenant: (id, payload) => request(
      'PATCH', '/v1/tenants/' + encodeURIComponent(id), { body: payload }
    ),
    disableTenant: id => request(
      'POST', '/v1/tenants/' + encodeURIComponent(id) + '/disable'
    ),
    enableTenant: id => request(
      'POST', '/v1/tenants/' + encodeURIComponent(id) + '/enable'
    ),

    // --- 评测 -------------------------------------------------------------
    evalSamples: () => request('GET', '/v1/eval/samples'),
    evalReport: profile => request('GET', '/v1/eval/report', { params: { profile: profile || '' } }),
    evalCycleStatus: () => request('GET', '/v1/eval/cycle'),
    evalCycleRun: (force, baseline) => request(
      'POST', '/v1/eval/cycle/run', { body: { force: !!force, baseline: baseline || '' } }
    ),
    evalCollect: threadIds => request(
      'POST', '/v1/eval/collect', { body: { thread_ids: threadIds || [] } }
    ),

    // --- 数字分身 / MAEF --------------------------------------------------
    // 一条轮次的五步：发起、批准、计划、执行、续跑；外加查状态。
    // **所有出口都传同一份授权**（preauth_id）：没有它就没有预授权凭据。
    maefSubmit: payload => request('POST', '/v1/maef/submit', { body: payload }),
    maefRounds: () => request('GET', '/v1/maef/rounds'),
    maefRound: key => request('GET', '/v1/maef/rounds/' + encodeURIComponent(key)),
    maefPending: () => request('GET', '/v1/maef/pending'),
    maefGaps: () => request('GET', '/v1/maef/gaps'),
    maefEntries: () => request('GET', '/v1/maef/entries'),
    maefActions: () => request('GET', '/v1/maef/actions'),
    maefApproval: (key, payload) => request('POST', '/v1/maef/rounds/' + encodeURIComponent(key) + '/approval', { body: payload || {} }),
    maefPlan: (key, preauthId) => request('POST', '/v1/maef/rounds/' + encodeURIComponent(key) + '/plan', { body: { preauth_id: preauthId || '', note: '' } }),
    maefRun: (key, preauthId) => request('POST', '/v1/maef/rounds/' + encodeURIComponent(key) + '/run', { body: { preauth_id: preauthId || '', note: '' } }),
    maefResume: (key, note, preauthId) => request('POST', '/v1/maef/rounds/' + encodeURIComponent(key) + '/resume', { body: { preauth_id: preauthId || '', note: note || '' } }),
    maefStatus: key => request('GET', '/v1/maef/rounds/' + encodeURIComponent(key) + '/status'),

    // --- 任务确认卡（主人先看清要做什么，点头才执行）----------------------
    maefTaskPrepare: payload => request('POST', '/v1/maef/tasks', { body: payload }),
    maefTasks: () => request('GET', '/v1/maef/tasks'),
    maefTask: id => request('GET', '/v1/maef/tasks/' + encodeURIComponent(id)),
    maefTaskConfirm: (id, inputs) => request('POST', '/v1/maef/tasks/' + encodeURIComponent(id) + '/confirm', { body: { inputs: inputs || {} } }),
    maefTaskAccept: id => request('POST', '/v1/maef/tasks/' + encodeURIComponent(id) + '/accept', { body: {} }),
    maefTaskEvidence: id => request('GET', '/v1/maef/tasks/' + encodeURIComponent(id) + '/evidence'),

    // --- 预授权（身份 ≠ 授权）-------------------------------------------
    // 登记 = 给权限；查看 = 读。撤销立刻生效。
    preauthList: opts => request('GET', '/v1/preauths', { params: opts || {} }),
    preauthRegister: payload => request('POST', '/v1/preauths', { body: payload }),
    preauthRevoke: (id, reason) => request('POST', '/v1/preauths/' + encodeURIComponent(id) + '/revoke', { params: { reason: reason || '' } }),
    preauthCheck: (action, preauthId) => request('POST', '/v1/preauths/check', { params: { action: action, preauth_id: preauthId || '' } }),

    // --- 项目（本地目录）------------------------------------------------
    // 项目 = 一段本地目录 + 一个名字。对话绑在项目上，工具的读写根就是它。
    projectList: () => request('GET', '/v1/projects'),
    projectCreate: payload => request('POST', '/v1/projects', { body: payload }),
    projectDelete: id => request('DELETE', '/v1/projects/' + encodeURIComponent(id)),
    projectDirs: path => request('GET', '/v1/projects/dirs', { params: { path: path || '' } }),
    projectPickDir: path => request('POST', '/v1/projects/pick-dir', { body: { path: path || '' } }),
    projectOfThread: tid => request('GET', '/v1/projects/of-thread/' + encodeURIComponent(tid)),
  };

  /* 事件流（SSE）。
   * 有令牌时用 fetch 读流（EventSource 带不了 Authorization 头）；
   * 没令牌时用 EventSource 更省事。
   */
  api.eventsUrl = id => '/v1/runs/' + encodeURIComponent(id) + '/events';

  api.events = async function* (id) {
    if (!token) {
      // 无令牌：走 EventSource，按契约事件名回调
      const es = new EventSource(api.eventsUrl(id));
      const types = ['run.started', 'run.state', 'run.approval', 'run.done', 'run.failed', 'run.idle', 'trace'];
      try {
        const queue = [];
        let notify = null;
        const push = ev => { queue.push(ev); if (notify) notify(); };
        types.forEach(t => es.addEventListener(t, e => push({ type: t, data: unwrapEvent(safeJson(e.data)) })));
        es.addEventListener('error', () => push({ type: 'error', data: {} }));
        while (true) {
          if (!queue.length) {
            await new Promise(resolve => { notify = resolve; });
            notify = null;
            continue;
          }
          yield queue.shift();
        }
      } finally {
        es.close();
      }
      return;
    }
    const res = await fetch(api.eventsUrl(id), { headers: headers() });
    if (!res.ok) throw new ApiError('http_' + res.status, '事件流连接失败', res.status, null);
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = '';
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf('\n\n')) >= 0) {
        const frame = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        const ev = parseFrame(frame);
        if (ev) yield ev;
      }
    }
  };

  function safeJson(text) {
    try { return JSON.parse(text); } catch (e) { return { raw: text }; }
  }

  // 事件线上发的是信封：{"type","ts","data"}。
  // 这里把信封拆开，交给调用方的就是事件内容本身。
  function unwrapEvent(payload) {
    if (payload && typeof payload === 'object' && payload.data && typeof payload.data === 'object') {
      return payload.data;
    }
    return payload;
  }

  function parseFrame(frame) {
    let name = '';
    const chunks = [];
    frame.split('\n').forEach(line => {
      if (!line || line.startsWith(':')) return;
      const pos = line.indexOf(':');
      if (pos < 0) return;
      const key = line.slice(0, pos);
      let value = line.slice(pos + 1);
      if (value.startsWith(' ')) value = value.slice(1);
      if (key === 'event') name = value;
      else if (key === 'data') chunks.push(value);
    });
    if (!name && !chunks.length) return null;
    const data = safeJson(chunks.join('\n'));
    return { type: name || (data && data.type) || '', data: unwrapEvent(data) };
  }

  return api;
})();

if (typeof window !== 'undefined') window.ApClient = ApClient;
