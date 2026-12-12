// 装配随包后端运行时。
//
// 做的事（顺序不能换）：
// 1. 取嵌入版 CPython（自带 SSL，模型调用要 HTTPS）；
// 2. 把锁定依赖装进 backend/Lib/site-packages；
// 3. 把后台源码、配置与锁文件放成 backend/ 下的同级结构；
// 4. 重写 python313._pth，让嵌入版解释器看得到这些目录；
// 5. 真跑一次：起后台、看它写没写出运行时发现信息、探活。
//
// 为什么这样切：后台与界面的调用约定是硬约定（契约第 2 节），
// 随包运行时与开发期虚拟环境必须给出**同一个**接口形状，
// 所以这里跑的是真的后台，不是替身。

const fs = require('node:fs');
const fsp = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const https = require('node:https');
const {spawn, spawnSync} = require('node:child_process');

// 这个脚本在 desktop/scripts/ 下；配置与产物都在 desktop/ 下。
const ROOT = path.resolve(__dirname, '..');
const REPO = path.resolve(ROOT, '..');
const pack = JSON.parse(fs.readFileSync(path.join(ROOT, 'packaging.config.json'), 'utf8'));

const RUNTIME = path.join(ROOT, '.runtime');
const CACHE = path.join(RUNTIME, 'cache');
const BACKEND = path.join(ROOT, pack.backend.source);
const PY = path.join(BACKEND, 'python.exe');

function log(...args) { console.log('[backend]', ...args); }
function fail(message) { console.error('[backend] 失败：', message); process.exit(1); }

function download(url, target) {
  return new Promise((resolve, reject) => {
    const file = fs.createWriteStream(target);
    https.get(url, {headers: {'User-Agent': 'one-agent-build'}}, (response) => {
      if (response.statusCode >= 300 && response.statusCode < 400 && response.headers.location) {
        file.close();
        fs.unlinkSync(target);
        download(response.headers.location, target).then(resolve, reject);
        return;
      }
      if (response.statusCode !== 200) {
        file.close();
        fs.unlinkSync(target);
        reject(new Error(`下载失败 ${response.statusCode}：${url}`));
        return;
      }
      response.pipe(file);
      file.on('finish', () => file.close(() => resolve(target)));
    }).on('error', (error) => { file.close(); reject(error); });
  });
}

// 用系统自带的 tar 解 zip（Windows 10+ 自带 bsdtar），不用额外依赖。
function extract(zip, dest) {
  const result = spawnSync('tar', ['-xf', zip, '-C', dest], {stdio: 'inherit'});
  if (result.status !== 0) fail('解压嵌入版 Python 失败');
}

async function fetchPython() {
  await fsp.mkdir(CACHE, {recursive: true});
  const zip = path.join(CACHE, `python-${pack.backend.python.version}-embed-amd64.zip`);
  if (!fs.existsSync(zip)) {
    log('下载嵌入版 Python', pack.backend.python.version);
    await download(pack.backend.python.url, zip);
  }
  const stamp = path.join(CACHE, 'python.stamp');
  const want = `${pack.backend.python.version}:${pack.backend.python.url}`;
  if (fs.existsSync(stamp) && fs.readFileSync(stamp, 'utf8') === want && fs.existsSync(PY)) return;
  log('解压嵌入版 Python');
  await fsp.rm(BACKEND, {recursive: true, force: true});
  await fsp.mkdir(BACKEND, {recursive: true});
  extract(zip, BACKEND);
  await fsp.writeFile(stamp, want, 'utf8');
}

function repoPython() {
  // 优先用 ONE_AGENT_PYTHON_HOME：GitHub Actions 的自托管机器上没有仓库里的 .venv
  // （那是工作区的产物，不会跟着 checkout 走），要靠这个变量指到预装好的虚拟环境。
  const fromEnv = process.env.ONE_AGENT_PYTHON_HOME;
  const candidates = [];
  if (fromEnv) {
    candidates.push(
      path.join(fromEnv, 'Scripts', 'python.exe'),
      path.join(fromEnv, 'bin', 'python'),
      path.join(fromEnv, 'python.exe'),
    );
  }
  candidates.push(
    path.join(REPO, '.venv', 'Scripts', 'python.exe'),
    path.join(REPO, '.venv', 'bin', 'python'),
  );
  for (const candidate of candidates) if (fs.existsSync(candidate)) return candidate;
  fail([
    '找不到装依赖用的 Python 解释器。',
    fromEnv
      ? `  ONE_AGENT_PYTHON_HOME 指向的 ${fromEnv} 里没有 python.exe。`
      : '  仓库里没有 .venv（开发期要按根 README 建一个）。',
    '  自托管机器上还可以设 ONE_AGENT_PYTHON_HOME 指向机器上预装好的虚拟环境。',
  ].join('\n'));
  return '';
}

async function installDependencies() {
  const sitePackages = path.join(BACKEND, 'Lib', 'site-packages');
  const marker = path.join(sitePackages, '.one-agent-deps');
  const lock = path.join(REPO, 'requirements.lock.txt');
  const lockHash = require('node:crypto').createHash('sha256')
    .update(fs.readFileSync(lock)).digest('hex');
  if (fs.existsSync(marker) && fs.readFileSync(marker, 'utf8') === lockHash) {
    log('依赖已就位（锁文件没变，跳过重装）');
    return;
  }
  await fsp.rm(sitePackages, {recursive: true, force: true});
  await fsp.mkdir(sitePackages, {recursive: true});
  log('按 requirements.lock.txt 安装依赖（这一步要几分钟）');
  // 注意：不能加 --only-binary=:all:——langgraph 等包在索引上不是纯 wheel，
  // 加上这个开关会直接装不上（实测过）。
  const result = spawnSync(repoPython(),
    ['-m', 'pip', 'install', '--target', sitePackages, '--no-compile', '-r', lock],
    {cwd: REPO, stdio: 'inherit'});
  if (result.status !== 0) fail('装锁定依赖失败');
  await fsp.writeFile(marker, lockHash, 'utf8');
}

async function copyBackendCode() {
  log('放入后台源码、配置与锁文件');
  await fsp.rm(path.join(BACKEND, 'src'), {recursive: true, force: true});
  await fsp.mkdir(path.join(BACKEND, 'src'), {recursive: true});
  await fsp.cp(path.join(REPO, 'src', 'apcore'), path.join(BACKEND, 'src', 'apcore'),
    {recursive: true, filter: (source) => !source.includes('__pycache__')});
  await fsp.rm(path.join(BACKEND, 'config'), {recursive: true, force: true});
  await fsp.cp(path.join(REPO, 'config'), path.join(BACKEND, 'config'), {recursive: true});
  await fsp.copyFile(path.join(REPO, 'requirements.lock.txt'),
    path.join(BACKEND, 'requirements.lock.txt'));
  // 许可随包带（契约第 6 节）。
  await fsp.mkdir(path.join(ROOT, 'build'), {recursive: true});
  await fsp.copyFile(path.join(REPO, 'LICENSE'), path.join(ROOT, 'build', 'LICENSE'));
}

function writePth() {
  const lines = [...pack.backend.pth, ''].join('\n');
  fs.writeFileSync(path.join(BACKEND, 'python313._pth'), lines, 'utf8');
  log('重写 python313._pth：', pack.backend.pth.join(' | '));
}

// 真跑一次随包后台：起起来 → 看发现信息 → 探活 → 收掉。
async function verify() {
  const home = path.join(RUNTIME, 'verify-home');
  await fsp.rm(home, {recursive: true, force: true});
  await fsp.mkdir(home, {recursive: true});
  const env = {...process.env,
    AP_HOME: home, AP_DISTRIBUTED: '1',
    AP_LAUNCH_TOKEN: 'verify-token', AP_LAUNCH_TENANT: 'default',
    AP_LAUNCH_ID: 'verify-launch'};
  const child = spawn(PY, ['-m', 'apcore.desktop'], {cwd: BACKEND, env, stdio: ['ignore', 'ignore', 'pipe']});
  let stderr = '';
  child.stderr.on('data', (chunk) => { stderr += chunk.toString(); });
  const discovery = path.join(home, 'runtime', 'workbench-runtime.json');
  const deadline = Date.now() + 60000;
  let info = null;
  while (Date.now() < deadline) {
    if (fs.existsSync(discovery)) {
      try {
        const parsed = JSON.parse(fs.readFileSync(discovery, 'utf8'));
        if (parsed.launchId === 'verify-launch') { info = parsed; break; }
      } catch { /* 正在写，等一下 */ }
    }
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  if (!info) {
    child.kill();
    fail(`随包后台没写出运行时发现信息。\n${stderr.slice(-2000)}`);
  }
  const origin = `http://127.0.0.1:${info.port}`;
  const meta = await fetch(`${origin}/v1/meta`).then((r) => r.json()).catch((e) => ({error: String(e)}));
  if (!meta.release_version) {
    child.kill();
    fail(`随包后台探活没通过。\n${JSON.stringify(meta)}`);
  }
  log('随包后台已跑通：', `端口 ${info.port}、发行版本 ${meta.release_version}、数据格式版本 ${meta.data_format_version}`);
  child.kill();
  await new Promise((resolve) => setTimeout(resolve, 500));
  try { spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], {stdio: 'ignore'}); } catch { /* 已退出 */ }
  await fsp.rm(home, {recursive: true, force: true});
}

async function main() {
  await fsp.mkdir(RUNTIME, {recursive: true});
  await fetchPython();
  await installDependencies();
  await copyBackendCode();
  writePth();
  await verify();
  log('随包后台就绪：', path.relative(ROOT, BACKEND));
}

main().catch((error) => fail(error.stack || String(error)));
