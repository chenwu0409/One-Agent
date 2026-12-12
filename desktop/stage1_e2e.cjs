// 桌面发行阶段一的端到端验收：真起 Electron 实例，真看后台生死。
//
// 这一轮验收要证明的是"双击即用"那套机制真的成立，不是只看代码：
//   1. 主进程自己把后台拉起来（用户不用先手动起任何服务）；
//   2. 后台端口是随机的，不是写死的 8000；
//   3. 界面用主进程带来的一次性身份直接连上（用户不用手抄令牌）；
//   4. 第二个实例双击 → 已有窗口置前，不多起一个后台；
//   5. 关掉主进程 → 它自己起的后台确实没了，发现信息也清掉；
//   6. 复用一个别人起的健康后台 → 关掉界面，那个后台还在。
//
// 用法（普通 node 跑，不占用桌面应用的单实例锁）：
//   node stage1_e2e.cjs                 owner 场景：后台是桌面应用自己起的
//   node stage1_e2e.cjs --mode=reuse    reuse 场景：后台是外面先起的
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {spawn, spawnSync} = require('node:child_process');

const modeArg = process.argv.find(arg => arg.startsWith('--mode='));
const mode = modeArg ? modeArg.split('=')[1] : 'owner';
const repoRoot = path.resolve(__dirname, '..');
const home = fs.mkdtempSync(path.join(os.tmpdir(), `one-agent-stage1-${mode}-`));
const debugPort = 9333 + (mode === 'reuse' ? 1 : 0);

const discoveryFile = path.join(home, 'runtime', 'workbench-runtime.json');
const timeout = 60000;

function log(step) { console.log(`STEP ${step}`); }

async function waitFor(predicate, label) {
  const started = Date.now();
  let last = null;
  while (Date.now() - started < timeout) {
    try {
      const found = await predicate();
      if (found) return found;
    } catch (error) { last = error; }
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  throw new Error(`Timed out waiting for ${label}${last ? `: ${last.message}` : ''}`);
}

function readDiscovery() {
  try { return JSON.parse(fs.readFileSync(discoveryFile, 'utf8')); } catch { return null; }
}

function alive(pid) {
  if (!Number.isInteger(pid) || pid <= 0) return false;
  try { process.kill(pid, 0); return true; } catch (error) { return error.code === 'EPERM'; }
}

async function health(origin) {
  const response = await fetch(new URL('/v1/meta', origin), {signal: AbortSignal.timeout(2000)});
  if (!response.ok) throw new Error(`meta status ${response.status}`);
  return response.json();
}

/** 用 DevTools 协议在界面里读一句话（证明界面真的连上了，不是只看后台活着）。 */
async function evaluate(expression) {
  const targets = await fetch(`http://127.0.0.1:${debugPort}/json/list`).then(r => r.json());
  const page = targets.find(target => target.type === 'page' && target.webSocketDebuggerUrl);
  if (!page) throw new Error('no renderer target');
  const socket = new WebSocket(page.webSocketDebuggerUrl);
  const result = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('devtools evaluate timed out')), 15000);
    socket.onopen = () => socket.send(JSON.stringify({
      id: 1, method: 'Runtime.evaluate',
      params: {expression, returnByValue: true, awaitPromise: true},
    }));
    socket.onmessage = (event) => {
      const message = JSON.parse(event.data);
      if (message.id !== 1) return;
      clearTimeout(timer);
      if (message.error) { reject(new Error(message.error.message)); return; }
      resolve(message.result?.result?.value);
    };
    socket.onerror = () => { clearTimeout(timer); reject(new Error('devtools socket failed')); };
  });
  socket.close();
  return result;
}

function launchApp() {
  const electron = path.join(__dirname, 'node_modules', 'electron', 'dist', 'electron.exe');
  return spawn(electron, ['.', `--remote-debugging-port=${debugPort}`], {
    cwd: __dirname,
    env: {...process.env, AP_HOME: home},
    stdio: ['ignore', 'ignore', 'pipe'],
    windowsHide: true,
  });
}

async function main() {
  if (mode === 'broken') {
    // 后台起不来 → 必须明确报错，不能开一个连不上的空窗口。
    const electron = path.join(__dirname, 'node_modules', 'electron', 'dist', 'electron.exe');
    const broken = spawn(electron, ['.', `--remote-debugging-port=${debugPort}`], {
      cwd: __dirname,
      env: {...process.env, AP_HOME: home, ONE_AGENT_WORKBENCH_URL: 'http://127.0.0.1:9'},
      stdio: ['ignore', 'ignore', 'pipe'],
      windowsHide: true,
    });
    const brokenLogs = [];
    broken.stderr.on('data', chunk => brokenLogs.push(chunk.toString()));
    await new Promise(resolve => setTimeout(resolve, 8000));
    const targets = await fetch(`http://127.0.0.1:${debugPort}/json/list`,
      {signal: AbortSignal.timeout(5000)}).then(r => r.json()).catch(() => []);
    const pages = targets.filter(target => target.type === 'page');
    assert.equal(pages.length, 0, 'must not open an empty window when the backend is unreachable');
    assert.ok(alive(broken.pid), 'the app should be showing the error, not silently vanishing');
    log('backend unreachable: no window opened, error path taken');
    broken.kill();
    await new Promise(resolve => setTimeout(resolve, 1500));
    console.log(`STAGE1 E2E PASS (${mode}); data home: ${home}`);
    return;
  }

  let reused = null;
  if (mode === 'reuse') {
    // 先用后台自己的启动器起一个后台（相当于"别人起的"），再让桌面应用去复用它。
    // 后台是常驻进程，不能同步等它退出。
    const python = path.join(repoRoot, '.venv', 'Scripts', 'python.exe');
    const external = spawn(python, ['-m', 'apcore.desktop'], {
      cwd: repoRoot,
      env: {...process.env, AP_HOME: home, AP_LAUNCH_TOKEN: 'reuse-token', AP_LAUNCH_TENANT: 'default'},
      stdio: 'ignore',
      windowsHide: true,
    });
    reused = await waitFor(() => readDiscovery(), 'pre-started discovery');
    log(`pre-started backend pid=${reused.pid} port=${reused.port}`);
  }

  const app = launchApp();
  const appLogs = [];
  app.stderr.on('data', chunk => appLogs.push(chunk.toString()));

  const discovery = await waitFor(() => {
    const info = readDiscovery();
    if (!info) return null;
    if (mode === 'owner' && String(info.launchId || '') === '') return null;
    return info;
  }, 'discovery file');
  log(`discovery pid=${discovery.pid} port=${discovery.port}`);

  assert.ok(discovery.port !== 8000, 'port must not be the hard-coded 8000');
  const meta = await waitFor(() => health(`http://127.0.0.1:${discovery.port}`).catch(() => null), 'backend health');
  assert.equal(meta.release_version, '0.1.0', 'backend must report the release version');

  // 界面自动连上：主进程带来的一次性身份直接换到身份，用户没手抄令牌。
  await waitFor(async () => {
    const text = await evaluate("document.body ? document.body.textContent : ''");
    return typeof text === 'string' && text.includes('项目') && !text.includes('身份与连接');
  }, 'renderer auto-connected');
  const identity = await evaluate("document.querySelector('.identity')?.textContent || ''");
  assert.match(String(identity), /desktop/, 'renderer must be connected as the desktop principal');
  log(`renderer connected: ${identity}`);

  // 第二个实例：必须自己退出，且不多起一个后台。
  const second = launchApp();
  const secondExit = await new Promise(resolve => second.once('exit', code => resolve(code)));
  assert.equal(secondExit, 0, 'second instance must exit by itself');
  await new Promise(resolve => setTimeout(resolve, 1500));
  const after = readDiscovery();
  assert.equal(after.runtimeId, discovery.runtimeId, 'second instance must not start another backend');
  assert.equal(after.pid, discovery.pid, 'second instance must not start another backend');
  log('second instance exited without spawning a backend');

  // 关闭主进程：自己起的后台要跟着走；复用的后台要留下。
  // 关窗口（用户真正的关法），不是从外面硬杀——硬杀走不到退出清理那一步。
  try { await evaluate('window.close()'); } catch { /* 窗口已经没了 */ }
  await waitFor(() => !alive(app.pid), 'app exited');

  if (mode === 'owner') {
    await waitFor(() => !alive(discovery.pid), 'own backend stopped');
    await waitFor(() => !readDiscovery(), 'discovery removed');
    log('own backend stopped and discovery removed');
  } else {
    await new Promise(resolve => setTimeout(resolve, 2500));
    assert.ok(alive(reused.pid), 'reused backend must stay alive after the app closes');
    assert.ok(readDiscovery(), 'reused discovery must stay');
    log('reused backend still alive after the app closed');
    spawnSync('taskkill', ['/pid', String(reused.pid), '/T', '/F'], {stdio: 'ignore', windowsHide: true});
  }

  console.log(`STAGE1 E2E PASS (${mode}); data home: ${home}`);
}

main().then(() => process.exit(0), error => {
  console.error(error);
  process.exit(1);
});
