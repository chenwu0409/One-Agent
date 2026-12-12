#!/usr/bin/env node
// 打包完成后产出"发到 COS 的那几样东西"：
//   - SHA256SUMS.txt       下载页上给用户核对完整性
//   - release-metadata.json  版本、文件名、大小、校验值（机器可读）
//
// 只产出文件，**不上传**。上传由人显式执行（发布通道见契约 DESKTOP-RELEASE 第 6.1 节）。

const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const ROOT = path.resolve(__dirname, '..');
const pack = JSON.parse(fs.readFileSync(path.join(ROOT, 'packaging.config.json'), 'utf8'));
const packageJson = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
const DIST = path.join(ROOT, 'dist');

// 发布基址（产物里写的就是这个地址，用户按它下载）。
// 来源：①环境变量 ONE_AGENT_PUBLISH_BASE_URL（临时换基址，例如 CI 用的桶不同）
//      ②packaging.config.json 的 publish.url（打包契约里的事实源）
// **占位地址不许进产物**：占位值一旦发布出去，公开的更新元数据就会指向一个
// 不存在的地址，客户端拿不到安装包——所以这里当场报错，而不是先产出再说。
function resolvePublishBase() {
  const base = (process.env.ONE_AGENT_PUBLISH_BASE_URL || pack.publish.url || '').trim();
  if (!base) {
    console.error('[release] 没有发布基址：packaging.config.json 的 publish.url 是空的。');
    process.exit(1);
  }
  if (/REPLACE|占位|your-|example/i.test(base)) {
    console.error([
      '[release] 发布基址还是占位值，没有替换成真实地址：' + base,
      '改 packaging.config.json 的 publish.url，或设环境变量 ONE_AGENT_PUBLISH_BASE_URL。',
      '（占位地址一旦发布出去，公开元数据会指向不存在的地址，客户端下载不到安装包。）',
    ].join('\n'));
    process.exit(1);
  }
  return base.endsWith('/') ? base : base + '/';
}

function sha256(file) {
  return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
}

function main() {
  if (!fs.existsSync(DIST)) {
    console.error('[release] 没有 dist 目录，先跑 npm run dist:win。');
    process.exit(1);
  }
  const publishBase = resolvePublishBase();
  const artifacts = fs.readdirSync(DIST)
    .filter((name) => name.endsWith('.exe'))
    .map((name) => {
      const file = path.join(DIST, name);
      const stat = fs.statSync(file);
      return {
        filename: name,
        size_bytes: stat.size,
        sha256: sha256(file),
        url: `${publishBase}${name}`,
      };
    });
  if (!artifacts.length) {
    console.error('[release] dist 里没有安装包。');
    process.exit(1);
  }
  const sums = artifacts.map((item) => `${item.sha256}  ${item.filename}`).join('\n') + '\n';
  fs.writeFileSync(path.join(DIST, 'SHA256SUMS.txt'), sums, 'utf8');
  const metadata = {
    product: pack.productName,
    version: packageJson.version,
    release_version: packageJson.version,
    data_format_version: 1,
    channel: 'stable',
    published_at: new Date().toISOString(),
    artifacts,
    notes: 'Windows 用户级安装包。未签名：Windows 会提示“未知发布者”，可点“更多信息 → 仍要运行”。',
  };
  fs.writeFileSync(path.join(DIST, 'release-metadata.json'), JSON.stringify(metadata, null, 2) + '\n', 'utf8');
  console.log('[release] 已产出：');
  for (const item of artifacts) console.log(`  ${item.filename}  ${(item.size_bytes / 1024 / 1024).toFixed(1)} MB  sha256=${item.sha256}`);
  console.log(`  SHA256SUMS.txt`);
  console.log(`  release-metadata.json`);
  console.log('[release] 没有上传任何东西。上传由人显式执行到 COS。');
  renderDownloadPage(artifacts[0]);
}

// 下载页：把模板里的占位符换成真的版本号、大小和校验值。
function renderDownloadPage(artifact) {
  const template = path.join(ROOT, 'release', 'index.html');
  if (!fs.existsSync(template)) return;
  let html = fs.readFileSync(template, 'utf8');
  html = html
    .replaceAll('__VERSION__', packageJson.version)
    .replaceAll('__SIZE__', String(Math.round(artifact.size_bytes / 1024 / 1024)))
    .replaceAll('__SHA256__', artifact.sha256);
  fs.writeFileSync(path.join(DIST, 'index.html'), html, 'utf8');
  console.log(`  index.html（下载页，版本 ${packageJson.version}）`);
}

main();
