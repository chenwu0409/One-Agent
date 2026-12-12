#!/usr/bin/env node
// 把打包好的产物发到腾讯云 COS（发布通道见契约 DESKTOP-RELEASE 第 6 节）。
//
// 为什么单独一个脚本：上传是**唯一会写到外部**的动作，所以它必须
// ① 默认不传（没有凭证就只演练）、② 传之前把要传的东西和目标地址打出来、
// ③ 传完回读校验、④ 不把密钥写进任何文件、不打进日志。
//
// 用法：
//   node scripts/publish-release.cjs --dry-run     # 只演练：列清单、算校验值，不上传（**默认**）
//   node scripts/publish-release.cjs --upload      # 真上传（从本地凭证文件或环境变量取凭证）
//
// 凭证从哪来（优先级从高到低）：
//   1. 环境变量：COS_SECRET_ID / COS_SECRET_KEY / COS_REGION / COS_BUCKET / COS_PREFIX
//   2. 本地文件：desktop/release/cos-credentials.local.json（已 .gitignore，**不会进版本库**）
//   GitHub Actions 那条路走环境变量（仓库 Secrets）；本地走文件。两条路跑的是同一个脚本。

const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const ROOT = path.resolve(__dirname, '..');
const pack = JSON.parse(fs.readFileSync(path.join(ROOT, 'packaging.config.json'), 'utf8'));
const packageJson = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
const DIST = path.join(ROOT, 'dist');
const CREDENTIAL_FILE = path.join(ROOT, 'release', 'cos-credentials.local.json');

// 演练／真传怎么定（**默认永远是演练**——上传是唯一会写到外部的动作）：
//   --dry-run             演练（列清单与校验值，不上传）
//   --dry-run=true        演练
//   --dry-run=false       真上传
//   --upload              真上传（与 --dry-run=false 等价，写起来更直白）
//   什么都不带            演练
// GitHub Actions 那条路传的是 --dry-run=<true|false>，所以必须支持等号写法。
function parseDryRun(argv) {
  for (const arg of argv) {
    if (arg === '--upload' || arg === '--real') return false;
    if (arg === '--dry-run') return true;
    if (arg.startsWith('--dry-run=')) {
      const value = arg.slice('--dry-run='.length).trim().toLowerCase();
      return !(value === 'false' || value === '0' || value === 'no');
    }
  }
  return true;
}

const DRY_RUN = parseDryRun(process.argv.slice(2));

function fail(message) { console.error('[publish] 失败：' + message); process.exit(1); }
function log(...args) { console.log('[publish]', ...args); }

// ---------------------------------------------------------------------------
// 凭证
// ---------------------------------------------------------------------------

function readCredentials() {
  const fromEnv = {
    secret_id: process.env.COS_SECRET_ID || '',
    secret_key: process.env.COS_SECRET_KEY || '',
    region: process.env.COS_REGION || '',
    bucket: process.env.COS_BUCKET || '',
    prefix: process.env.COS_PREFIX || '',
    public_base_url: process.env.COS_PUBLIC_BASE_URL || '',
  };
  let fromFile = {};
  if (fs.existsSync(CREDENTIAL_FILE)) {
    try {
      fromFile = JSON.parse(fs.readFileSync(CREDENTIAL_FILE, 'utf8'));
    } catch (error) {
      fail(`凭证文件读不出来（JSON 格式错？）：${CREDENTIAL_FILE}\n${error.message}`);
    }
  }
  const pick = (key) => (fromEnv[key] || fromFile[key] || '');
  const credentials = {
    secret_id: pick('secret_id'),
    secret_key: pick('secret_key'),
    region: pick('region'),
    bucket: pick('bucket'),
    prefix: pick('prefix') || 'releases/',
    public_base_url: pick('public_base_url'),
  };
  return {credentials, fromFile: Boolean(fromFile.secret_id)};
}

function assertCredentials(credentials) {
  const missing = ['secret_id', 'secret_key', 'region', 'bucket']
    .filter((key) => !credentials[key]);
  if (missing.length) {
    fail([
      `凭证不全，缺：${missing.join('、')}`,
      '两种填法：',
      '  A. 本地文件：把 release/cos-credentials.example.json 复制成 release/cos-credentials.local.json，填上真实值；',
      '  B. 环境变量：COS_SECRET_ID / COS_SECRET_KEY / COS_REGION / COS_BUCKET（可选 COS_PREFIX）。',
      '没有凭证时想先看要传什么，就加 --dry-run。',
    ].join('\n'));
  }
  if (!credentials.prefix.endsWith('/')) credentials.prefix += '/';
  // 占位值没改（比如所有者复制了模板但还没填）也当没填：
  // 与其让 COS 报一个看不懂的签名错，不如当场说清楚是"还没填"。
  const placeholders = ['secret_id', 'secret_key', 'region', 'bucket']
    .filter((key) => /填|这里|your|xxx|example|placeholder/i.test(credentials[key]));
  if (placeholders.length) {
    fail([
      `凭证文件里这几项还是占位值，没有填：${placeholders.join('、')}`,
      '把 release/cos-credentials.local.json 里的真实值填进去再跑。',
      '（该文件已 .gitignore，填了也不会进版本库。）',
    ].join('\n'));
  }
  // 桶名必须带 AppId 后缀：COS SDK 是拿 `桶名 + ".cos." + 地域 + ".myqcloud.com"`
  // 拼地址的，漏掉 AppId 会变成 404 或签名不匹配。趁传之前就说清楚。
  if (!/-\d+$/.test(credentials.bucket)) {
    fail([
      `桶名看起来不完整：${credentials.bucket}`,
      'COS 的桶名必须带 AppId 后缀，例如 one-agent-releases-1250000000。',
      '（控制台里显示的桶名就是带后缀那个；不带后缀会直接 404 或签名不匹配。）',
    ].join('\n'));
  }
}

// ---------------------------------------------------------------------------
// 要传什么
// ---------------------------------------------------------------------------

// 传哪些文件：安装包 + 校验文件 + 下载页 + 更新清单（阶段三自动升级要用）。
// 不传：解包目录（win-unpacked）、缓存、报告里的敏感内容。
const UPLOAD_RULES = [
  {match: /^OneAgent-.*-setup\.exe$/, label: '安装包'},
  {match: /^OneAgent-.*-setup\.exe\.blockmap$/, label: '增量更新块'},
  {match: /^SHA256SUMS\.txt$/, label: '校验值文件'},
  {match: /^release-metadata\.json$/, label: '发布元数据'},
  {match: /^latest\.yml$/, label: '更新清单'},
  {match: /^index\.html$/, label: '下载页'},
];

function collectArtifacts() {
  if (!fs.existsSync(DIST)) fail('没有 dist 目录，先跑 npm run release:build。');
  const artifacts = [];
  for (const name of fs.readdirSync(DIST)) {
    const file = path.join(DIST, name);
    if (!fs.statSync(file).isFile()) continue;
    const rule = UPLOAD_RULES.find((item) => item.match.test(name));
    if (!rule) continue;
    const bytes = fs.readFileSync(file);
    artifacts.push({
      name,
      label: rule.label,
      path: file,
      size: bytes.length,
      sha256: crypto.createHash('sha256').update(bytes).digest('hex'),
    });
  }
  if (!artifacts.some((item) => item.label === '安装包')) {
    fail('dist 里没有安装包（OneAgent-<版本>-setup.exe），不传。');
  }
  assertNoPlaceholder(artifacts);
  return artifacts;
}

// 占位地址不许进桶。发布出去的元数据里如果还写着
// "https://REPLACE_BUCKET.cos.REGION.myqcloud.com/..."，客户端按它去下载
// 只会拿到 404——而且这个错误要等到用户真去下载时才发现，所以在这里拦。
const PLACEHOLDER = /REPLACE_[A-Z_]+|占位|your-[a-z-]*bucket/i;
const TEXT_ARTIFACTS = ['release-metadata.json', 'latest.yml', 'index.html', 'SHA256SUMS.txt'];

function assertNoPlaceholder(artifacts) {
  const problems = [];
  for (const artifact of artifacts) {
    if (!TEXT_ARTIFACTS.includes(artifact.name)) continue;
    const text = fs.readFileSync(artifact.path, 'utf8');
    const match = text.match(PLACEHOLDER);
    if (match) {
      problems.push(`${artifact.name}：还有占位地址（${match[0]}）`);
    }
  }
  if (problems.length) {
    fail([
      '要传的文件里还有占位地址，不能发布：',
      ...problems.map((item) => '  - ' + item),
      '改 packaging.config.json 的 publish.url（发布基址），或设环境变量 ONE_AGENT_PUBLISH_BASE_URL，',
      '然后重新跑 npm run release:metadata 生成新的元数据。',
    ].join('\n'));
  }
}

// ---------------------------------------------------------------------------
// 上传
// ---------------------------------------------------------------------------

async function upload(credentials, artifacts) {
  let cos;
  try {
    cos = require('cos-nodejs-sdk-v5');
  } catch (error) {
    fail('缺少依赖 cos-nodejs-sdk-v5。在 desktop/ 下跑：npm install');
  }
  const client = new cos({
    SecretId: credentials.secret_id,
    SecretKey: credentials.secret_key,
  });
  const bucket = credentials.bucket;
  const region = credentials.region;

  const results = [];
  for (const artifact of artifacts) {
    const key = credentials.prefix + artifact.name;
    log(`上传 ${artifact.label}：${artifact.name}（${(artifact.size / 1024 / 1024).toFixed(1)} MB）`);
    await new Promise((resolve, reject) => {
      client.putObject({
        Bucket: bucket,
        Region: region,
        Key: key,
        Body: fs.createReadStream(artifact.path),
      }, (error, data) => (error ? reject(error) : resolve(data)));
    });
    results.push({name: artifact.name, key, size: artifact.size, sha256: artifact.sha256});
    log(`  已上传 → cos://${bucket}/${key}`);
  }
  return results;
}

// 传完回读：公开可下载是硬门槛（未登录也要能下）。这里用公开地址 GET 一次头部。
//
// public_base_url 的两种写法都要支持：
//   A. 桶根地址： https://bucket.cos.region.myqcloud.com/         → 拼 prefix + 文件名
//   B. 已含前缀： https://bucket.cos.region.myqcloud.com/releases/ → 只拼文件名
// 拼错会变成 ".../releases/releases/xxx" 取不到，所以这里先看 base 里有没有前缀。
function publicUrl(credentials, key) {
  const prefix = credentials.prefix || '';
  const name = (prefix && key.startsWith(prefix) ? key.slice(prefix.length) : key)
    .split('/').map(encodeURIComponent).join('/');
  const base = credentials.public_base_url
    || `https://${credentials.bucket}.cos.${credentials.region}.myqcloud.com/`;
  const baseTrim = base.endsWith('/') ? base : base + '/';
  // base 已经含前缀就只补文件名，否则补 prefix + 文件名。
  const tail = (prefix && baseTrim.endsWith(prefix)) ? name : prefix + name;
  return baseTrim + tail;
}

async function verifyPublic(credentials, results) {
  const problems = [];
  for (const item of results) {
    const url = publicUrl(credentials, item.key);
    try {
      const response = await fetch(url, {method: 'GET', headers: {Range: 'bytes=0-0'}});
      if (!response.ok) {
        problems.push(`${item.name}：公开地址取不到（HTTP ${response.status}）——${url}`);
        continue;
      }
      const range = response.headers.get('content-range') || '';
      const total = Number(range.split('/')[1] || 0);
      if (total && total !== item.size) {
        problems.push(`${item.name}：远端大小 ${total} 与本地 ${item.size} 不一致`);
        continue;
      }
      log(`  公开可下载：${url}`);
    } catch (error) {
      problems.push(`${item.name}：回读失败（${error.message}）`);
    }
  }
  return problems;
}

// ---------------------------------------------------------------------------

async function main() {
  const {credentials, fromFile} = readCredentials();
  const artifacts = collectArtifacts();

  log(`产品：${pack.productName} ${packageJson.version}`);
  log(`要传的文件（${artifacts.length} 个）：`);
  for (const artifact of artifacts) {
    log(`  ${artifact.label}  ${artifact.name}  ${(artifact.size / 1024 / 1024).toFixed(1)} MB  sha256=${artifact.sha256}`);
  }

  if (DRY_RUN) {
    log('演练模式：不上传。');
    if (!credentials.secret_id) {
      log('（也没找到凭证：把 release/cos-credentials.local.json 填好，或设环境变量，就能真传）');
    } else {
      log(`目标：cos://${credentials.bucket}/${credentials.prefix}`);
    }
    writeReport({uploaded: false, dry_run: true, artifacts: artifacts.map(brief), credentials_source: fromFile ? 'file' : 'env'},
      {bucket: credentials.bucket, prefix: credentials.prefix, region: credentials.region});
    return;
  }

  assertCredentials(credentials);
  log(`凭证来源：${fromFile ? '本地文件 ' + path.relative(ROOT, CREDENTIAL_FILE) : '环境变量'}`);
  log(`目标：cos://${credentials.bucket}/${credentials.prefix}`);

  const results = await upload(credentials, artifacts);
  const problems = await verifyPublic(credentials, results);
  const safe = {bucket: credentials.bucket, prefix: credentials.prefix, region: credentials.region};
  if (problems.length) {
    log('传完了，但公开可下载这一条没通过：');
    for (const item of problems) log('  - ' + item);
    writeReport({uploaded: true, dry_run: false, artifacts: results, problems, credentials_source: fromFile ? 'file' : 'env'}, safe);
    fail('公开可下载校验没过：按纪律，这次发布不算数。');
  }

  log('全部传完，并且公开地址都能取到。');
  writeReport({uploaded: true, dry_run: false, artifacts: results, problems: [], credentials_source: fromFile ? 'file' : 'env'}, safe);
  log('下一步：把下载页 index.html 放到公开可访问的位置，并把发布说明写清"未签名"。');
}

function brief(artifact) {
  return {name: artifact.name, label: artifact.label, size: artifact.size, sha256: artifact.sha256};
}

function writeReport(report, safe = {}) {
  const file = path.join(DIST, 'publish-report.json');
  fs.writeFileSync(file, JSON.stringify({
    product: pack.productName,
    version: packageJson.version,
    channel: 'tencent-cos',
    bucket: safe.bucket,
    prefix: safe.prefix,
    region: safe.region,
    ...report,
    at: new Date().toISOString(),
  }, null, 2) + '\n', 'utf8');
  log(`发布报告：${file}`);
}

main().catch((error) => fail(error.stack || String(error)));
