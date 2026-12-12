// 打包配置：唯一的形状事实源是 packaging.config.json，这里只做翻译。
//
// 三条纪律（改动时不要绕过）：
// 1. 安装包**不含**用户数据与密钥：用户数据在 %USERPROFILE%\.one-agent，由后台运行时创建；
// 2. 卸载**保留**用户数据：删除数据是单独一个选项，要二次确认；
// 3. 构建**不上传**任何东西：发布走 generic（腾讯云 COS）目标，上传由人显式执行。

const path = require('node:path');
const fs = require('node:fs');
const crypto = require('node:crypto');

const ROOT = __dirname;
const packageJson = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
const pack = JSON.parse(fs.readFileSync(path.join(ROOT, 'packaging.config.json'), 'utf8'));

// 随包后端运行时：构建脚本装配到 .runtime/backend，打包时原样带进 resources/backend。
const backendDir = path.join(ROOT, pack.backend.source);
if (!fs.existsSync(path.join(backendDir, 'python.exe'))) {
  throw new Error(
    `随包后台还没装配：缺 ${path.join(pack.backend.source, 'python.exe')}。` +
    '先跑 npm run backend:prepare。'
  );
}

// 本地已解好的 Electron 发行版（可选）。
// 为什么需要它：electron-builder 默认会自己去下载 150MB 的 Electron 包，
// 在网络慢或受限的机器上这一步会卡住整条流水线（本机实测只下到 7MB 就停住）。
// 机器上已经有解好的 Electron 时，用环境变量 ONE_AGENT_ELECTRON_DIST 指过去，
// 打包器直接复制，不再联网。指错了就回落到默认下载行为。
const localElectronDist = process.env.ONE_AGENT_ELECTRON_DIST
  || path.join(ROOT, '.runtime', 'electron-dist');
const useLocalElectron = fs.existsSync(path.join(localElectronDist, 'electron.exe'));

module.exports = {
  appId: pack.appId,
  productName: pack.productName,
  copyright: `Copyright © ${new Date().getFullYear()} One Agent`,
  directories: {
    output: 'dist',
    buildResources: 'build',
  },
  // 应用本体：只有界面与主进程。后台与 Python 运行时走 extraResources，不进 asar。
  files: [
    'main.cjs',
    'preload.cjs',
    'renderer/**',
    '!**/*.map',
  ],
  extraResources: [
    {
      from: pack.backend.source,
      to: pack.backend.target,
      filter: ['**/*'],
    },
    {
      // 许可与隐私说明随包带（契约第 6 节：许可随包与下载页一致）。
      // 仓库根目录的 LICENSE 由构建脚本复制到 build/LICENSE 再带进来。
      from: 'build/LICENSE',
      to: 'LICENSE',
    },
    {
      from: 'release/PRIVACY.md',
      to: 'PRIVACY.md',
    },
  ],
  asar: true,
  win: {
    target: [
      {
        target: 'nsis',
        arch: ['x64'],
      },
    ],
    icon: 'build/icon.ico',
    artifactName: pack.artifactName,
    // 签名：MVP 阶段不付费，未签名安装包会提示"未知发布者"。
    // 走 SignPath 拿到证书后，把 CSC_LINK/CSC_KEY_PASSWORD 配上即可，不用改配置。
    signAndEditExecutable: true,
  },
  nsis: {
    oneClick: pack.nsis.oneClick,
    perMachine: pack.nsis.perMachine,
    allowToChangeInstallationDirectory: pack.nsis.allowToChangeInstallationDirectory,
    createDesktopShortcut: pack.nsis.createDesktopShortcut,
    createStartMenuShortcut: pack.nsis.createStartMenuShortcut,
    shortcutName: pack.nsis.shortcutName,
    uninstallDisplayName: pack.nsis.uninstallDisplayName,
    // Electron 自己的 AppData 缓存不删；用户数据目录由卸载脚本单独管。
    deleteAppDataOnUninstall: pack.nsis.deleteAppDataOnUninstall,
    // 卸载界面上的"保留/删除用户数据"选项与说明，走自定义 NSIS 宏。
    include: 'build/installer.nsh',
    installerLanguages: ['zh_CN', 'en_US'],
    language: '2052',
  },
  publish: {
    provider: pack.publish.provider,
    url: pack.publish.url,
  },
  // 复现性：同一个版本号产出同样的安装包内容（时间戳除外）。
  buildVersion: packageJson.version,
  ...(useLocalElectron ? { electronDist: localElectronDist } : {}),
};
