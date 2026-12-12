#!/usr/bin/env node
// 桌面发行版的**一条命令**打包流水线。
//
// 为什么要有这个脚本：打包这条路上有好几个"不看文档就一定会踩"的坑
// （配置文件名不被识别、Electron 下载卡死、NSIS 宏的写法规矩、7za 工具集要手工放…）。
// 把顺序、检查和参数都写死在这里，换一台机器、换一个 Agent 来跑，结果都一样。
//
// 用法：
//   node scripts/build-release.cjs                # 完整流程（推荐）
//   node scripts/build-release.cjs --skip-backend # 复用已有的随包后台（不重装依赖）
//   node scripts/build-release.cjs --verify-only  # 不重新打包，只对 dist/ 里的产物做体检
//   node scripts/build-release.cjs --allow-download-toolsets  # 允许 electron-builder 联网下载工具集
//
// 纪律（与 docs/contracts/desktop-release.md 一致）：
// 1. **不上传任何东西**：产物只落在 desktop/dist/，发布到 COS 由人显式执行；
// 2. **不碰用户数据与密钥**：安装包不含 .env、不含任何 API Key；
// 3. **版本号只有一个**：桌面应用版本 = 后台发行版本 = 数据格式契约里的版本。

const fs = require('node:fs');
const fsp = require('node:fs/promises');
const path = require('node:path');
const crypto = require('node:crypto');
const {spawnSync} = require('node:child_process');

const ROOT = path.resolve(__dirname, '..');
const REPO = path.resolve(ROOT, '..');
const pack = JSON.parse(fs.readFileSync(path.join(ROOT, 'packaging.config.json'), 'utf8'));
const packageJson = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
const DIST = path.join(ROOT, 'dist');

const argv = process.argv.slice(2);
const has = (flag) => argv.includes(flag);
const SKIP_BACKEND = has('--skip-backend');
const VERIFY_ONLY = has('--verify-only');
const ALLOW_DOWNLOAD = has('--allow-download-toolsets');

// 工具集位置：默认在仓库的 .runtime 下（开发机用法）。
// 自托管机器上 .runtime 会被 checkout 清掉（它在 .gitignore 里），
// 所以那里要用 ONE_AGENT_7ZIP_PATH / ONE_AGENT_ELECTRON_DIST 指到仓库外的固定位置。
const SEVENZIP = process.env.ONE_AGENT_7ZIP_PATH
  || path.join(ROOT, '.runtime', 'toolsets', '7zip', 'bin', '7za.exe');
const ELECTRON_DIST = process.env.ONE_AGENT_ELECTRON_DIST
  || path.join(ROOT, '.runtime', 'electron-dist');

let stepNumber = 0;
function log(...args) { console.log(...args); }
function step(title) { stepNumber += 1; console.log(`\n[${stepNumber}/5] ${title}`); }
function fail(message) { console.error(`\n[build-release] 失败：${message}`); process.exit(1); }

// ---------------------------------------------------------------------------
// 前置检查：缺什么就当场说清楚，不让流程跑到一半才失败
// ---------------------------------------------------------------------------

function checkPrerequisites() {
  step('前置检查');

  const nodeMajor = Number(process.versions.node.split('.')[0]);
  if (nodeMajor < 20) {
    fail(`Node 版本太老（当前 ${process.versions.node}）。本流程需要 Node 20 以上。`);
  }
  log(`  Node ${process.versions.node}  OK`);

  for (const dep of ['electron', 'electron-builder']) {
    if (!fs.existsSync(path.join(ROOT, 'node_modules', dep))) {
      fail(`缺少依赖 ${dep}。先在 desktop/ 下跑：npm install`);
    }
  }
  log('  electron / electron-builder  OK');

  // 7za 工具集：本机实测 electron-builder 自动下载会卡住，所以要求手工放。
  if (!fs.existsSync(SEVENZIP)) {
    if (ALLOW_DOWNLOAD) {
      log('  7za 工具集不在本地，允许 electron-builder 联网下载（可能很慢）');
    } else {
      fail([
        '缺少 7za 工具集：' + SEVENZIP,
        '这一步**不要**让打包器自己去下载（实测会卡住整条流水线）。',
        '手工放法：下载 7-Zip 独立命令行版 7zr.exe，复制成上述路径的 7za.exe。',
        '（自托管机器上 .runtime 会被 checkout 清掉，用 ONE_AGENT_7ZIP_PATH 指到仓库外的固定位置。）',
        '（或加 --allow-download-toolsets 强行联网下载，会很慢。）',
      ].join('\n'));
    }
  } else {
    log('  7za 工具集  OK');
  }

  // Electron 发行版：本地有就用本地的（省一次 150MB 下载），没有就让它自己下。
  if (fs.existsSync(path.join(ELECTRON_DIST, 'electron.exe'))) {
    log('  Electron 发行版  用本地已解好的 ' + path.relative(ROOT, ELECTRON_DIST));
  } else {
    log('  Electron 发行版  本地没有，打包器会自己下载（约 150MB，网络慢时要等）');
  }

  // 仓库的 .env 是开发者的密钥文件：**绝不能**进安装包。后面体检时还会再查一遍。
  const envFile = path.join(REPO, '.env');
  if (fs.existsSync(envFile)) {
    log('  仓库 .env 存在（只用于开发；体检会确认它没有进安装包）');
  }
}

// ---------------------------------------------------------------------------
// 步骤：装配随包后台
// ---------------------------------------------------------------------------

function prepareBackend() {
  step('装配随包后台（嵌入版 Python + 锁定依赖 + 后台源码）');
  if (SKIP_BACKEND) {
    log('  --skip-backend：复用现有的 ' + path.relative(ROOT, path.join(ROOT, pack.backend.source)));
    return;
  }
  const result = spawnSync(process.execPath, [path.join(__dirname, 'prepare-backend.cjs')],
    {cwd: ROOT, stdio: 'inherit'});
  if (result.status !== 0) fail('随包后台装配失败（看上面的输出）。');
}

// ---------------------------------------------------------------------------
// 步骤：打安装包
// ---------------------------------------------------------------------------

function buildInstaller() {
  step('打安装包（electron-builder + NSIS）');
  if (VERIFY_ONLY) {
    log('  --verify-only：跳过打包');
    return;
  }
  const env = {...process.env};
  if (fs.existsSync(SEVENZIP)) env.ELECTRON_BUILDER_7ZIP_PATH = SEVENZIP;
  // 配置**必须显式给**：electron-builder 只自动认 electron-builder.{yml,yaml,json,json5,toml,js,cjs,ts}，
  // 我们这个文件叫 electron-builder.config.cjs，不显式给就会被静默忽略（打出来的是默认配置）。
  const args = [
    path.join(ROOT, 'node_modules', 'electron-builder', 'cli.js'),
    '--win', 'nsis',
    '--publish', 'never',
    '--config', 'electron-builder.config.cjs',
  ];
  const result = spawnSync(process.execPath, args, {cwd: ROOT, stdio: 'inherit', env});
  if (result.status !== 0) fail('打包失败（看上面的输出；常见原因见运行手册的"已知坑"一节）。');
}

// ---------------------------------------------------------------------------
// 步骤：发布元数据（校验值、下载页）
// ---------------------------------------------------------------------------

function releaseMetadata() {
  step('产出发布元数据（SHA-256、下载页）');
  if (VERIFY_ONLY) {
    log('  --verify-only：跳过');
    return;
  }
  const result = spawnSync(process.execPath, [path.join(__dirname, 'release-metadata.cjs')],
    {cwd: ROOT, stdio: 'inherit'});
  if (result.status !== 0) fail('发布元数据产出失败。');
}

// ---------------------------------------------------------------------------
// 步骤：体检（产物在不在、对不对、有没有夹带密钥）
// ---------------------------------------------------------------------------

function sha256(file) {
  return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
}

function walk(dir, out = []) {
  for (const entry of fs.readdirSync(dir, {withFileTypes: true})) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walk(full, out);
    else out.push(full);
  }
  return out;
}

// 安装包里绝不能出现的东西：开发者的 .env、任何真实密钥。
// 文件名这一层在 Node 里查；内容这一层复用门禁的同一套规则（scripts/scan_package_secrets.py）。

function repoPython() {
  const candidates = [
    path.join(REPO, '.venv', 'Scripts', 'python.exe'),
    path.join(REPO, '.venv', 'bin', 'python'),
  ];
  for (const candidate of candidates) if (fs.existsSync(candidate)) return candidate;
  return '';
}

function inspectPackage() {
  step('体检：产物完整性 + 不夹带密钥');
  const problems = [];
  const setupName = `OneAgent-${packageJson.version}-setup.exe`;
  const setup = path.join(DIST, setupName);
  const unpacked = path.join(DIST, 'win-unpacked');

  if (!fs.existsSync(setup)) {
    problems.push(`没有安装包：${setup}`);
  } else {
    const size = fs.statSync(setup).size;
    log(`  安装包  ${setupName}  ${(size / 1024 / 1024).toFixed(1)} MB`);
    log(`  SHA-256  ${sha256(setup)}`);
    if (size < 20 * 1024 * 1024) problems.push('安装包小得离谱，可能没打进去随包后台。');
  }
  for (const extra of [`${setupName}.blockmap`, 'latest.yml']) {
    if (!fs.existsSync(path.join(DIST, extra))) problems.push(`缺少 ${extra}`);
  }

  const resources = path.join(unpacked, 'resources');
  const mustHave = [
    ['app.asar', path.join(resources, 'app.asar')],
    ['随包后台 python.exe', path.join(resources, 'backend', 'python.exe')],
    ['许可 LICENSE', path.join(resources, 'LICENSE')],
    ['隐私说明 PRIVACY.md', path.join(resources, 'PRIVACY.md')],
  ];
  for (const [label, file] of mustHave) {
    if (fs.existsSync(file)) log(`  ${label}  在`);
    else problems.push(`缺少 ${label}：${file}`);
  }

  // 夹带检查（文件名层）：安装目录里不许有 .env，也不许有用户的凭据文件。
  if (fs.existsSync(resources)) {
    for (const file of walk(resources)) {
      const base = path.basename(file).toLowerCase();
      if (base === '.env' || base === 'credentials') {
        problems.push(`安装目录里出现了不该有的文件：${path.relative(unpacked, file)}`);
      }
    }
  }

  // 夹带检查（内容层）：复用门禁的密钥规则。
  const python = repoPython();
  let secretScan = {skipped: true};
  if (python && fs.existsSync(resources)) {
    const result = spawnSync(python, [path.join(REPO, 'scripts', 'scan_package_secrets.py'), resources],
      {cwd: REPO, encoding: 'utf8'});
    if (result.stdout) process.stdout.write(result.stdout);
    if (result.status !== 0) problems.push('安装目录里扫出疑似真实凭据（见上面的输出）。');
    secretScan = {skipped: false, exit_code: result.status};
  } else {
    log('  没找到仓库的 .venv，跳过内容层密钥扫描（文件名列的检查仍然做了）');
  }

  if (problems.length) {
    console.error('\n[build-release] 体检不通过：');
    for (const item of problems) console.error('  - ' + item);
    writeReport({verdict: 'fail', problems, secretScan});
    process.exit(1);
  }
  log('  体检通过：产物齐全，且没有夹带 .env 或密钥。');
  writeReport({verdict: 'pass', problems: [], secretScan});
}

// 机器可读的结论文件：控制台在中文 Windows 上可能显示乱码，
// Agent 直接读这个 JSON 最稳。
function writeReport(extra) {
  const setup = path.join(DIST, `OneAgent-${packageJson.version}-setup.exe`);
  const report = {
    product: pack.productName,
    version: packageJson.version,
    release_version: packageJson.version,
    data_format_version: 1,
    built_at: new Date().toISOString(),
    artifacts: fs.existsSync(setup)
      ? [{
        filename: path.basename(setup),
        size_bytes: fs.statSync(setup).size,
        sha256: sha256(setup),
      }]
      : [],
    data_dir: '%USERPROFILE%\\.one-agent',
    uploaded: false,
    signed: false,
    ...extra,
  };
  fs.writeFileSync(path.join(DIST, 'build-release-report.json'), JSON.stringify(report, null, 2) + '\n', 'utf8');
  log(`  机器可读结论：${path.join(DIST, 'build-release-report.json')}`);
}

// ---------------------------------------------------------------------------
// 收尾：告诉人下一步做什么
// ---------------------------------------------------------------------------

function printNextSteps() {
  const setupName = `OneAgent-${packageJson.version}-setup.exe`;
  const dataDir = path.join(process.env.USERPROFILE || '%USERPROFILE%', '.one-agent');
  console.log('\n[build-release] 完成。产物在 desktop/dist/：');
  for (const name of fs.readdirSync(DIST)) {
    const stat = fs.statSync(path.join(DIST, name));
    if (stat.isFile()) console.log(`  ${name}  ${(stat.size / 1024 / 1024).toFixed(1)} MB`);
  }
  console.log('\n[build-release] 下一步（都要人来做，脚本不替你做）：');
  console.log(`  1. 装到本机试：  desktop\\dist\\${setupName} /S`);
  console.log('  2. 起一次：      开始菜单里的"One Agent 工作台"，或直接跑安装目录里的"One Agent.exe"');
  console.log(`  3. 看数据目录：  ${dataDir}（运行时发现信息、日志、接入信息都在这儿；安装包本身不含这些）`);
  console.log('  4. 试卸载：      控制面板 → 程序 → One Agent；默认保留用户数据，删数据要连点两次确认');
  console.log('  5. 发到 COS：    npm run publish:release -- --dry-run   先演练看要传什么');
  console.log('                   npm run publish:release -- --upload    真传（会自动回读公开地址校验）');
  console.log('                   （发布通道与"不签名"的取舍见 docs/contracts/desktop-release.md 第 6 节；');
  console.log('                     完整流程见 docs/runbooks/desktop-release-publish.md）');
  console.log('\n[build-release] 没有上传任何东西，也没有签名。');
}

async function main() {
  checkPrerequisites();
  prepareBackend();
  buildInstaller();
  releaseMetadata();
  inspectPackage();
  printNextSteps();
}

main().catch((error) => fail(error.stack || String(error)));
