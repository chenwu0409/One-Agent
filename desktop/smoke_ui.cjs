"use strict";

// Local Electron integration check against smoke_backend.py. No model request is sent.
//
// 界面断言按新界面的稳定标记（data-testid）写，不靠易变的样式类名。
// 新界面是 React 版（desktop/ui，构建产物 desktop/ui/dist/index.html）。
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const fsSync = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {app, dialog} = require('electron');

const output = process.env.ONE_AGENT_UI_EVIDENCE || path.join(__dirname, 'smoke-output');
const backend = process.env.ONE_AGENT_WORKBENCH_URL || 'http://127.0.0.1:8000';
const timeout = 15000;

// 一条会话在顶部页签里的选择器（按**会话号**，不按名字）。
// 按名字找会串台：同一台假后台连着跑两遍时，上一遍留下的会话同名。
const convTabSel = (conversationId) =>
  `[data-testid="tab"][data-conversation-id="${conversationId}"]`;

// 本脚本的断言是按**新界面**（React 版，desktop/ui）的稳定标记写的。
// 没构建过新界面时，桌面端会回退到旧界面，断言会一路找不到标记、
// 报错信息完全不指向真因。所以在这里先卡住并说清楚。
const uiEntry = path.join(__dirname, 'ui', 'dist', 'index.html');
if (!fsSync.existsSync(uiEntry)) {
  console.error(
    '[smoke] 找不到新界面的构建产物：' + uiEntry + '\n'
    + '[smoke] 先构建再跑：cd desktop\\ui && npm install && npm run build\n'
    + '[smoke] （不构建时桌面端会回退到旧界面，本脚本的断言是按新界面写的。）');
  process.exit(2);
}

// 原生的目录选择框与保存框会弹出系统对话框并卡住自动化。
// 这里在**验收脚本里**把它们换掉：产品代码的对话框路径一行没改，
// 只是验收时由脚本代替人给出"选中的文件"和"保存位置"。
const scratch = fsSync.mkdtempSync(path.join(os.tmpdir(), 'one-agent-ui-smoke-'));
const uploadSample = path.join(scratch, '界面验收资料.csv');
fsSync.writeFileSync(uploadSample, `项目,金额,说明\nA,10,本轮界面验收上传 ${Date.now()}\n`, 'utf8');
const savedCopies = path.join(scratch, 'saved');
fsSync.mkdirSync(savedCopies, {recursive: true});
dialog.showOpenDialog = async (...args) => {
  const options = args[args.length - 1] || {};
  const properties = options.properties || [];
  if (properties.includes('openFile')) return {canceled: false, filePaths: [uploadSample]};
  return {canceled: false, filePaths: []};
};
dialog.showSaveDialog = async (...args) => {
  const options = args[args.length - 1] || {};
  const name = path.basename(String(options.defaultPath || '资料'));
  return {canceled: false, filePath: path.join(savedCopies, `${Date.now()}-${name}`)};
};

async function waitFor(win, predicate, label, ms = timeout) {
  const started = Date.now();
  while (Date.now() - started < ms) {
    const found = await win.webContents.executeJavaScript(predicate, true);
    if (found) return;
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  throw new Error(`Timed out waiting for ${label}`);
}

// 抓图必须等渲染真正刷新：DOM 断言过了不代表合成器已经出帧，
// 否则 capturePage 拿回上一屏的旧帧（曾出现多张截图字节完全相同）。
// 注意：窗口未获焦点时 requestAnimationFrame 会被节流甚至停摆，
// 所以这里让"下一帧"与"定时器"赛跑，绝不无限等。
async function settle(win) {
  await win.webContents.executeJavaScript(
    'Promise.race([new Promise(r => requestAnimationFrame(() => r(1))),'
    + ' new Promise(r => setTimeout(() => r(0), 500))])',
    true);
  await new Promise(resolve => setTimeout(resolve, 600));
}

// 每步之后检查界面上的错误提示：出错就立刻停下并说明是哪一步。
async function assertNoError(win, label) {
  const message = await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"notice\"][data-variant=\"error\"]')?.textContent || ''", true);
  if (message) throw new Error(`UI error after ${label}: ${message}`);
}

// 关键内容常在长页面下方：抓图前把"要证明的那句话"滚进窗口，
// 否则截图只拍到页首，等于没有证据；不给锚点时回到页首。
// 滚完还要确认这句话真的落在可见区域内。
async function reveal(win, anchor) {
  const script = anchor
    ? `(() => {
        const box = document.querySelector('[data-testid="content"]');
        const nodes = [...document.querySelectorAll('[data-testid="content"] *')]
          // 只含文字的节点；也接受"文字 + 几个图标"的那种（图标不算文字层）。
          .filter(el => el.textContent.includes(${JSON.stringify(anchor)})
            && (el.children.length === 0
              || [...el.children].every(c => c.tagName.toLowerCase() === 'svg')));
        if (!nodes.length) {
          // 这一块已经搬到**右侧抽屉**里（契约 v62 第 61.1 节），不在主栏里：
          // 主栏回到页首就行，抽屉那一块照旧整窗拍得到。
          const anywhere = [...document.querySelectorAll('body *')]
            .filter(el => el.textContent.includes(${JSON.stringify(anchor)})
              && (el.children.length === 0
                || [...el.children].every(c => c.tagName.toLowerCase() === 'svg')));
          if (!anywhere.length) return 'no-match';
          if (box) box.scrollTop = 0;
          return 'ok';
        }
        const target = nodes[nodes.length - 1];
        target.scrollIntoView({block: 'center'});
        const boxRect = box.getBoundingClientRect();
        let rect = target.getBoundingClientRect();
        if (rect.top < boxRect.top || rect.bottom > boxRect.bottom) {
          // 容器自己再滚一次：scrollIntoView 偶尔停在够不着的位置。
          const delta = rect.top - boxRect.top - (box.clientHeight - rect.height) / 2;
          box.scrollTop = Math.max(0, Math.min(box.scrollHeight - box.clientHeight, box.scrollTop + delta));
          rect = target.getBoundingClientRect();
        }
        return (rect.top >= boxRect.top - 1 && rect.bottom <= boxRect.bottom + 1)
          ? 'ok'
          : 'offscreen top=' + Math.round(rect.top) + ' bottom=' + Math.round(rect.bottom)
            + ' box=' + Math.round(boxRect.top) + '-' + Math.round(boxRect.bottom)
            + ' scroll=' + Math.round(box.scrollTop) + '/' + Math.round(box.scrollHeight)
            + ' matches=' + nodes.length;
      })()`
    : `(() => { const box = document.querySelector('[data-testid="content"]'); if (box) box.scrollTop = 0; return 'ok'; })()`;
  // 有些内容是**短暂换一句**的（例如压缩状态在后台推送到达时会短暂变成
  // "正在看这段压过没有…"）。锚点暂时不在 ≠ 内容不存在——
  // 这里**等它回来**（最多 8 秒），而不是当场判失败。
  const deadline = Date.now() + 8000;
  let result = '';
  while (Date.now() < deadline) {
    result = await win.webContents.executeJavaScript(script, true);
    if (result === 'ok') return;
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  throw new Error(`anchor not visible on screen: ${anchor} (${result})`);
}

// 抓当前屏并存证：返回该帧的内容指纹，供末尾断言"各屏互不相同"。
// 合成器在窗口没有焦点时会迟迟不出新帧，曾经抓到"上一屏"的假证据。
// 所以这里：强制整窗重绘 → 连抓两次，字节相同才算稳定 → 并且必须不同于上一屏，
// 一直做不到就失败（宁可报错，也不留一张拍错的图）。
async function capture(win, name, shots, anchor = '') {
  await reveal(win, anchor);
  // 把窗口拉到前台再抓：窗口被别的窗口盖住时，Chromium 会**不再为新出现的内容重新画**，
  // 于是 DOM 已经变了、屏幕上的那一帧却还是旧的——抓出来的证据图会"少一块"。
  try {
    win.setAlwaysOnTop(true);
    win.show();
    win.focus();
  } catch { /* 拿不到焦点就照旧抓 */ }
  const previous = shots.length ? shots[shots.length - 1].digest : null;
  const digestOf = bytes => require('node:crypto').createHash('sha256').update(bytes).digest('hex');
  let png = null;
  let digest = null;
  let settled = false;
  for (let attempt = 0; attempt < 15 && !settled; attempt += 1) {
    await settle(win);
    win.webContents.invalidate();
    await new Promise(resolve => setTimeout(resolve, 300));
    png = (await win.capturePage()).toPNG();
    const current = digestOf(png);
    digest = current;
    // 判定标准：这一帧必须与上一屏不同（否则就是抓到了旧帧）。
    // 注意：页面上有动画时（"正在生成"的呼吸、跑着的会话转圈）两帧永远不会一样，
    // 所以不能要求"连续两帧相同"——那会让带动画的页面永远抓不到图。
    settled = attempt >= 1 && current !== previous;
  }
  if (!settled) throw new Error(`screen never settled into a fresh frame: ${name}`);
  shots.push({name, digest});
  await fs.writeFile(path.join(output, `${name}.png`), png);
  return png;
}

// 证据图里**那一块真的有东西**：DOM 断言过了不等于屏幕上画出来了
// （窗口被别的窗口盖住时，Chromium 会跳过重画，抓出来的图会少一块）。
// 这里数一数那一块里有多少"深色像素"（文字与边框），少就是没画出来。
function inkIn(png, region, scale) {
  const {nativeImage} = require('electron');
  const image = nativeImage.createFromBuffer(png);
  const size = image.getSize();
  const bitmap = image.toBitmap();
  const x0 = Math.max(0, Math.round(region.left * scale));
  const y0 = Math.max(0, Math.round(region.top * scale));
  const x1 = Math.min(size.width, Math.round((region.left + region.width) * scale));
  const y1 = Math.min(size.height, Math.round((region.top + region.height) * scale));
  let ink = 0;
  for (let y = y0; y < y1; y += 1) {
    for (let x = x0; x < x1; x += 1) {
      const i = (y * size.width + x) * 4;
      if (bitmap[i + 2] < 190 || bitmap[i + 1] < 190 || bitmap[i] < 190) ink += 1;
    }
  }
  return {ink, area: Math.max(1, (x1 - x0) * (y1 - y0)), size};
}

// 点侧栏：按可见文字找导航按钮。
// "项目文件 / 资料 / 知识"收在"更多"分组里，分组收起时这些按钮不在页面上——
// 找不到就先展开"更多"再点（照人操作的样子）。
async function nav(win, label) {
  const found = await win.webContents.executeJavaScript(
    `!![...document.querySelectorAll('nav button')].find(b => b.textContent === ${JSON.stringify(label)})`, true);
  if (!found) {
    await click(win, '更多');
    await waitFor(win, "document.querySelector('[data-testid=\"more-toggle\"]')?.dataset.open === 'true'", 'more expanded');
    await waitFor(win,
      `!![...document.querySelectorAll('nav button')].find(b => b.textContent === ${JSON.stringify(label)})`,
      `nav item ${label}`);
  }
  await win.webContents.executeJavaScript(
    `[...document.querySelectorAll('nav button')].find(b => b.textContent === ${JSON.stringify(label)}).click()`, true);
}

// 点某一行的按钮：先按文字定位行，再点行内指定按钮。
function rowAction(win, rowText, buttonText) {
  return win.webContents.executeJavaScript(`(() => {
    const row = [...document.querySelectorAll('[data-testid="list-row"]')].find(r => r.textContent.includes('${rowText}'));
    if (!row) throw new Error('row not found: ${rowText}');
    const target = [...row.querySelectorAll('button')].find(b => b.textContent === '${buttonText}');
    if (!target) throw new Error('button not found: ${buttonText} in ${rowText}');
    target.click();
  })()`);
}

// 点按钮：按可见文字找（同名按钮只有一个时才用）。
function click(win, label) {
  return win.webContents.executeJavaScript(`(() => {
    const buttons = [...document.querySelectorAll('button')];
    const target = buttons.find(b => b.textContent === ${JSON.stringify(label)});
    if (!target) throw new Error('button not found: ' + ${JSON.stringify(label)}
      + ' | visible: ' + buttons.map(b => b.textContent.trim()).filter(Boolean).join(' / '));
    target.click();
  })()`, true);
}

// 在指定范围里点按钮（对话框里同名按钮有多个时用）。
function clickWithin(win, selector, label) {
  return win.webContents.executeJavaScript(`(() => {
    const scope = document.querySelector(${JSON.stringify(selector)});
    if (!scope) throw new Error('scope not found: ${selector}');
    const target = [...scope.querySelectorAll('button')].find(b => b.textContent === '${label}');
    if (!target) throw new Error('button not found: ${label}');
    target.click();
  })()`);
}

// React 的受控输入：直接写 .value 不会触发它的 onChange，
// 必须用原生 setter 写值、再派发 input 事件，界面才会真的收到。
const SET_VALUE = `
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
  setter.call(el, value);
  el.dispatchEvent(new Event('input', {bubbles: true}));
`;

// 填一个带标签的输入框：按标签文字定位行，再写值。
function fill(win, label, value) {
  return win.webContents.executeJavaScript(`(() => {
    const row = [...document.querySelectorAll('[data-testid="form-row"]')]
      .find(x => x.querySelector('[data-testid="form-label"]')?.textContent === ${JSON.stringify(label)});
    if (!row) throw new Error('field not found: ${label}');
    const el = row.querySelector('input,textarea');
    if (!el) throw new Error('control not found: ${label}');
    const value = ${JSON.stringify(value)};
    ${SET_VALUE}
  })()`);
}

// Radix 的下拉菜单靠**指针事件**打开与选择：直接 .click() 不会触发它。
// 这里按真人的顺序派发一遍（按下 → 抬起 → 点击）。
async function pointerClick(win, selector) {
  return win.webContents.executeJavaScript(`(() => {
    const el = document.querySelector(${JSON.stringify(selector)});
    if (!el) throw new Error('element not found: ' + ${JSON.stringify(selector)});
    const opts = {bubbles: true, cancelable: true, button: 0, buttons: 1,
                   pointerType: 'mouse', isPrimary: true, view: window};
    el.dispatchEvent(new PointerEvent('pointerdown', opts));
    el.dispatchEvent(new MouseEvent('mousedown', opts));
    el.dispatchEvent(new PointerEvent('pointerup', {...opts, buttons: 0}));
    el.dispatchEvent(new MouseEvent('mouseup', {...opts, buttons: 0}));
    el.dispatchEvent(new MouseEvent('click', {...opts, buttons: 0}));
  })()`);
}

// 抽屉里那几颗按钮用上面的合成指针事件点不动（实测：点完没反应，原生 click 立刻就开）。
// 原因不在界面：真人点的是可信事件，自动化这边只能用 DOM 的 click()——
// React 一样收得到 onClick。这里给抽屉里的按钮用这一条。
function domClick(win, selector) {
  return win.webContents.executeJavaScript(`(() => {
    const el = document.querySelector(${JSON.stringify(selector)});
    if (!el) throw new Error('element not found: ' + ${JSON.stringify(selector)});
    el.click();
  })()`, true);
}

// **最像真人的点法**：把元素滚进视野，按它的真实位置发一次鼠标按下与抬起。
// 这是 Electron 提供的输入通道（可信事件），界面收到的是真的点击。
async function realClick(win, selector) {
  const point = await win.webContents.executeJavaScript(`(() => {
    const el = document.querySelector(${JSON.stringify(selector)});
    if (!el) throw new Error('element not found: ' + ${JSON.stringify(selector)});
    el.scrollIntoView({block: 'center'});
    const r = el.getBoundingClientRect();
    return {x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2)};
  })()`, true);
  win.webContents.sendInputEvent({type: 'mouseMove', x: point.x, y: point.y});
  win.webContents.sendInputEvent({type: 'mouseDown', x: point.x, y: point.y, button: 'left', clickCount: 1});
  win.webContents.sendInputEvent({type: 'mouseUp', x: point.x, y: point.y, button: 'left', clickCount: 1});
  await new Promise(resolve => setTimeout(resolve, 150));
}

// 填一个按占位文字定位的输入框。
function fillByPlaceholder(win, placeholder, value) {
  return win.webContents.executeJavaScript(`(() => {
    const el = document.querySelector('input[placeholder=${JSON.stringify(placeholder)}]');
    if (!el) throw new Error('field not found: ${placeholder}');
    const value = ${JSON.stringify(value)};
    ${SET_VALUE}
  })()`);
}

// 用个人令牌登录（界面上真的填表单、真的点"验证并进入"）。
async function login(win, tenant, token) {
  await win.webContents.executeJavaScript(`(() => {
    const fields = [...document.querySelectorAll('[data-testid="field"]')];
    if (fields.length < 2) throw new Error('identity form fields not found');
    const write = (el, value) => {
      const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
      setter.call(el, value);
      el.dispatchEvent(new Event('input', {bubbles: true}));
    };
    write(fields[0], ${JSON.stringify(tenant)});
    write(fields[1], ${JSON.stringify(token)});
    [...document.querySelectorAll('button')].find(button => button.textContent === '验证并进入').click();
  })()`);
}

// 切回身份页（清空旧数据），不重新登录。
async function switchIdentity(win) {
  await nav(win, '身份');
  await waitFor(win, "document.querySelector('h1')?.textContent === '身份与连接'", 'identity page');
  await click(win, '切换身份');
  await waitFor(win, "document.querySelector('h1')?.textContent === '身份与连接'"
    + " && document.querySelector('[data-testid=\"field\"]')", 'identity form');
}

async function run(win) {
  await fs.mkdir(output, {recursive: true});
  const shots = [];
  win.show();
  win.focus();
  // 清掉本机界面偏好（菜单收起状态、选中的模型等）再重载：
  // 这一轮要验的是"第一次打开时是什么样"，不能让上一轮留在本机的偏好影响它。
  await win.webContents.executeJavaScript(
    "localStorage.removeItem('workbench.moreOpen'); localStorage.removeItem('workbench.sideCollapsed');"
    + " localStorage.removeItem('workbench.modelKey'); localStorage.removeItem('workbench.previewWidth'); true", true);
  win.webContents.reload();
  await new Promise(resolve => setTimeout(resolve, 1500));
  // 原生 confirm/alert 会弹出系统对话框并卡住自动化：这里固定为确认。
  // prompt() 在 Electron 里根本不支持（调用即抛错），所以把它改成"一调用就报错"：
  // 界面若再拿它取输入，这轮验收会当场失败，而不是偷偷点不出反应。
  await win.webContents.executeJavaScript(
    '(() => { window.confirm = () => true; window.alert = () => undefined;'
    + ' window.prompt = () => { throw new Error("prompt() is not supported in Electron"); }; return true; })()', true);
  await waitFor(win, "document.querySelector('h1')?.textContent === '身份与连接'", 'identity page');
  console.log('STEP identity page');
  await assertNoError(win, 'identity page');
  await capture(win, '01-identity', shots);

  await login(win, 'smoke', 'one-agent-ui-smoke-only');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'project list');
  console.log('STEP project list');
  await assertNoError(win, 'project list');
  assert.match(await win.webContents.executeJavaScript("document.body.textContent"), /smoke-user/);
  await capture(win, '02-projects', shots);

  await click(win, '新建项目');
  // 界面 2026-12-17 那轮把这一页的标题改成了「新建项目」（不再是「新建项目与目录」）。
  await waitFor(win, "document.querySelector('h1')?.textContent === '新建项目'", 'project setup');
  console.log('STEP project setup');
  await assertNoError(win, 'project setup');
  await fillByPlaceholder(win, '例如 客户访谈', '界面验收项目');
  await click(win, '创建项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '界面验收项目'", 'project home');
  console.log('STEP project home');
  await assertNoError(win, 'project home');
  // 界面 2026-12-17 那轮改了文案：没绑目录的项目现在说「按项目名给你安排的位置」，
  // 不再叫「无目录项目」。
  assert.match(await win.webContents.executeJavaScript("document.body.textContent"), /按项目名给你安排的位置/);
  await capture(win, '03-project-home', shots);

  // -- 左栏里一般不用的入口收在"更多"里，默认收起 --------------------------------
  // 这是照 OpenCode 的做法来的：不是不要那些功能，只是不让它们占着左栏。
  assert.equal(await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"more-toggle\"]')?.textContent === '更多'"), true, 'more group button');
  assert.equal(await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"more-toggle\"]')?.dataset.open"), 'false', 'more group collapsed by default');
  await click(win, '更多');
  await waitFor(win, "document.querySelector('[data-testid=\"more-toggle\"]')?.dataset.open === 'true'", 'more expanded');
  assert.match(await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"more-box\"]')?.textContent || ''"), /项目文件/, 'more group holds rare entries');
  console.log('STEP more group');
  await assertNoError(win, 'more group');

  // -- 没绑目录的项目：文件能力在界面上写明关闭（服务端也会拒）--------------------
  await nav(win, '项目文件');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目文件'"
    + " && document.body.textContent.includes('文件读取、写入和命令均关闭')", 'files closed');
  console.log('STEP files closed');
  await assertNoError(win, 'files closed');
  await capture(win, '04-files-closed', shots);
  // "更多"收起回去：藏与不藏都听人的。
  await click(win, '更多');
  await waitFor(win, "document.querySelector('[data-testid=\"more-toggle\"]')?.dataset.open === 'false'", 'more collapsed');

  // -- 对话：同一项目的两条会话各自独立 -----------------------------------------
  await nav(win, '对话');
  await waitFor(win, "document.querySelector('[data-testid=\"chat-main\"]')", 'chat');
  console.log('STEP chat');
  await assertNoError(win, 'chat');
  // 左侧菜单可收起：**只收左栏**，会话窗口必须还在（契约 v14 第 14.1 节）。
  // 这条断言守的就是"收起菜单把会话窗口一起收走"那个缺陷。
  // 收起菜单的按钮在**左侧菜单栏顶上**（图标按钮，契约 v30 第 30.4 节）：
  // 按标记点，别按文字点（它没有文字，只有一个图标）。
  // 侧栏顶上这一块同时摆着收起开关、项目名与当前身份。
  await waitFor(win, "!!document.querySelector('[data-testid=\"sidebar-toggle\"]')"
    + " && !!document.querySelector('[data-testid=\"sidebar-project\"]')"
    + " && !!document.querySelector('[data-testid=\"sidebar-identity\"]')", 'sidebar head');
  await pointerClick(win, '[data-testid="sidebar-toggle"]');
  await waitFor(win, "document.querySelector('[data-testid=\"shell\"]')?.dataset.collapsed === 'true'"
    + " && document.querySelector('[data-testid=\"chat-main\"]').getBoundingClientRect().width > 0"
    + " && document.querySelector('[data-testid=\"messages\"]').getBoundingClientRect().width > 0",
  'sidebar collapsed');
  // 收起时留一条**图标栏**：入口一个都不能少（契约 v27 第 27.1 节）。
  await waitFor(win, "!!document.querySelector('[data-testid=\"sidebar-rail\"]')"
    + " && document.querySelectorAll('[data-testid=\"rail-nav\"]').length >= 6", 'sidebar rail');
  await capture(win, '47-sidebar-collapsed', shots);
  // 窗口顶部那一行已经撤掉（契约 v30 第 30.4 节）：收起开关与项目名在侧栏顶上。
  assert.equal(await win.webContents.executeJavaScript(
    "!!document.querySelector('header')"), false,
    'the window top row is gone');
  // 收起后图标栏顶上仍然摆着那枚开关（点它能展开）。
  await waitFor(win, "!!document.querySelector('[data-testid=\"sidebar-toggle\"]')", 'sidebar toggle in rail');
  await pointerClick(win, '[data-testid="sidebar-toggle"]');
  await waitFor(win, "document.querySelector('[data-testid=\"shell\"]')?.dataset.collapsed === 'false'", 'sidebar restored');
  console.log('STEP sidebar collapsed');
  await assertNoError(win, 'sidebar collapsed');
  // 设置页：能看模型目录、能加模型（契约 v12 第 12.2 节）。
  await nav(win, '设置');
  await waitFor(win, "document.querySelector('h1')?.textContent === '设置'"
    + " && document.body.textContent.includes('可用模型')", 'settings');
  await capture(win, '48-settings', shots);
  console.log('STEP settings');
  await assertNoError(win, 'settings');
  await nav(win, '对话');
  await waitFor(win, "document.querySelector('[data-testid=\"chat-main\"]')", 'chat back');
  // 会话列表搬到了项目页（契约 v26 第 26.4 节）：左下角不再有会话列表，
  // 但主区里要能起一条新会话，顶栏也要有会话切换器。
  assert.equal(await win.webContents.executeJavaScript(
    "!!document.querySelector('nav [data-testid=\"conversation-item\"]')"), false,
    'sidebar no longer lists conversations');
  // 会话窗口里**不再有「新建会话」**（契约 v27 第 27.4 节）：
  // 新会话是项目里的事，入口在项目页的会话列表上。
  assert.equal(await win.webContents.executeJavaScript(
    "!!document.querySelector('[data-testid=\"chat-new-conversation\"]')"), false,
    'no new-conversation button inside a conversation window');
  // 会话窗口里也**不再重复摆一遍会话名**（面包屑已经写着）。
  assert.equal(await win.webContents.executeJavaScript(
    "!!document.querySelector('[data-testid=\"chat-main\"] h1')"), false,
    'no duplicated title row inside the conversation window');
  // 新建会话：从**项目页**的会话列表起（点一下直接建，不用先填名字）。
  await nav(win, '项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'project list for new conversation');
  await rowAction(win, '界面验收项目', '进入项目');
  await waitFor(win, "!!document.querySelector('[data-testid=\"conversation-list\"]')", 'conversation list for new');
  await click(win, '新建会话');
  await waitFor(win, "document.querySelector('textarea')", 'conversation created');
  // 「核对任务草案」在**发送按钮右侧**（契约 v27 第 27.4 节）。
  assert.equal(await win.webContents.executeJavaScript(
    "!!document.querySelector('[data-testid=\"chat-task-draft\"]')"), true,
    'task draft button sits in the composer');
  // 顶栏的会话切换器摆着这条会话（切换入口跟着当前项目走）。
  await waitFor(win, "!!document.querySelector('[data-testid=\"conversation-switcher\"]')"
    + " && [...document.querySelectorAll('[data-testid=\"conversation-switcher\"] option')]"
    + ".some(o => o.textContent === '新会话')", 'conversation switcher');
  console.log('STEP conversation created');
  await assertNoError(win, 'conversation created');
  // -- 输入区是**一个大框**（契约 v31 第 31.1 条）：＋、模式牌、模型、发送图标都在框内 ----
  await waitFor(win, "!!document.querySelector('[data-testid=\"composer-frame\"]')", 'composer frame');
  const composerParts = await win.webContents.executeJavaScript(`(() => {
    const frame = document.querySelector('[data-testid="composer-frame"]');
    if (!frame) return 'no-frame';
    const inside = id => !!frame.querySelector('[data-testid="' + id + '"]');
    const missing = ['composer-plus', 'mode-indicator', 'composer-send', 'chat-task-draft']
      .filter(id => !inside(id));
    return missing.length ? 'missing:' + missing.join(',') : 'ok';
  })()`);
  assert.equal(composerParts, 'ok', 'composer frame holds the add button, mode badge, send button and task draft');
  // 模型选择也在框内（有模型目录时才有这一枚；没有就只说框内其余几样，别硬凑）。
  const modelInside = await win.webContents.executeJavaScript(`(() => {
    const frame = document.querySelector('[data-testid="composer-frame"]');
    const select = document.querySelector('[data-testid="composer-model"]');
    if (!select) return 'no-model-select';
    return frame.contains(select) ? 'ok' : 'outside';
  })()`);
  assert.notEqual(modelInside, 'outside', 'model picker sits inside the composer frame');
  // 发送是**一枚图标按钮**：空的时候淡着不点，写了字才变成可点的发送箭头。
  assert.equal(await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"composer-send\"]')?.dataset.state"), 'idle',
    'send button starts idle and unclickable');
  await win.webContents.executeJavaScript(`(() => {
    const box = document.querySelector('[data-testid="composer-frame"] textarea');
    if (!box) throw new Error('composer textarea not found');
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    setter.call(box, '写点内容看看发送按钮');
    box.dispatchEvent(new Event('input', {bubbles: true}));
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"composer-send\"]')?.dataset.state === 'ready'"
    + " && !document.querySelector('[data-testid=\"composer-send\"]').disabled", 'send button ready');
  // 发送按钮**在框里、也在窗口里**（不许被挤出可视区）。
  const sendBox = await win.webContents.executeJavaScript(`(() => {
    const frame = document.querySelector('[data-testid="composer-frame"]');
    const send = document.querySelector('[data-testid="composer-send"]');
    if (!frame || !send) return null;
    const f = frame.getBoundingClientRect();
    const s = send.getBoundingClientRect();
    return {insideFrame: s.left >= f.left - 1 && s.right <= f.right + 1,
            onScreen: s.left >= 0 && s.right <= window.innerWidth + 1
              && s.top >= 0 && s.bottom <= window.innerHeight + 1,
            rect: {left: Math.round(f.left), top: Math.round(f.top),
                   w: Math.round(f.width), h: Math.round(f.height)}};
  })()`);
  assert.ok(sendBox && sendBox.insideFrame, 'the send button sits inside the composer frame');
  assert.ok(sendBox && sendBox.onScreen, 'the send button is on screen');
  const composerShot = await capture(win, '52-composer-frame', shots);
  // 证据图里那个大框**真的有内容**（不只是 DOM 里有）。
  const composerInk = inkIn(composerShot, {left: sendBox.rect.left, top: sendBox.rect.top,
    width: sendBox.rect.w, height: sendBox.rect.h},
    require('electron').nativeImage.createFromBuffer(composerShot).getSize().width
      / await win.webContents.executeJavaScript('window.innerWidth'));
  assert.ok(composerInk.ink > composerInk.area * 0.005,
    'the composer frame is really painted on the screen: ' + JSON.stringify(composerInk));
  // 把字擦掉：这一轮不真的发消息（不发模型请求）。
  await win.webContents.executeJavaScript(`(() => {
    const box = document.querySelector('[data-testid="composer-frame"] textarea');
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    setter.call(box, '');
    box.dispatchEvent(new Event('input', {bubbles: true}));
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"composer-send\"]')?.dataset.state === 'idle'",
    'send button back to idle');
  console.log('STEP composer frame');
  await assertNoError(win, 'composer frame');
  // 输入框旁的「+」：加图片、加文件、从电脑任意路径选文件、粘贴剪贴板、
  // Build／Plan 模式（契约 v25 第 25.4 节、v26 第 26.3 节）。
  await waitFor(win, "!!document.querySelector('[data-testid=\"composer-plus\"]')", 'composer plus');
  await pointerClick(win, '[data-testid="composer-plus"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"menu-add-from-computer\"]')"
    + " && !!document.querySelector('[data-testid=\"menu-add-from-clipboard\"]')"
    + " && !!document.querySelector('[data-testid=\"menu-add-image\"]')"
    + " && !!document.querySelector('[data-testid=\"menu-add-file\"]')"
    + " && !!document.querySelector('[data-testid=\"menu-mode-plan\"]')", 'composer menu');
  // 留一张证据图：附件能从电脑任意路径选，也能直接粘贴。
  await capture(win, '49e-attachment-menu', shots);
  // 切到 Plan 模式：界面要说得清这一轮"只出方案，不动手"。
  await pointerClick(win, '[data-testid="menu-mode-plan"]');
  await waitFor(win, "document.querySelector('[data-testid=\"mode-indicator\"]')?.textContent.includes('Plan')",
    'plan mode');
  // 留一张证据图：模式指示器说清这一轮"只出方案，不动手"。
  await capture(win, '49c-plan-mode', shots, 'Plan 模式');
  await pointerClick(win, '[data-testid="composer-plus"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"menu-mode-build\"]')", 'composer menu again');
  await pointerClick(win, '[data-testid="menu-mode-build"]');
  await waitFor(win, "document.querySelector('[data-testid=\"mode-indicator\"]')?.textContent.includes('Build')",
    'build mode');
  console.log('STEP composer plus and mode');
  await assertNoError(win, 'composer plus and mode');
  // 改名：入口在面包屑上（点会话名）。头部那枚「重命名」按钮已经撤掉了。
  assert.equal(await win.webContents.executeJavaScript(
    "!![...document.querySelectorAll('button')].find(b => b.textContent === '重命名')"), false,
    'rename button is gone from the header');
  await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"breadcrumb-name\"]').click()");
  await waitFor(win, "!!document.querySelector('[data-testid=\"breadcrumb-rename\"]')", 'rename form');
  await fillByPlaceholder(win, '会话名称', '界面验收会话');
  await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"breadcrumb-rename\"]')"
    + ".dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))");
  await waitFor(win, "document.body.textContent.includes('界面验收会话')", 'conversation renamed');
  // 记住这条会话的**身份**（会话号）：后面切会话、找标签页都按身份找，
  // 不按名字——同一台假后台跑过两遍时会留下同名的上一遍，按名字找会串台。
  const firstConversationId = await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"conversation-switcher\"]').value");
  console.log('STEP conversation renamed');
  await assertNoError(win, 'conversation renamed');
  await capture(win, '05-chat', shots);

  await nav(win, '项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'project list for second conversation');
  await rowAction(win, '界面验收项目', '进入项目');
  await waitFor(win, "!!document.querySelector('[data-testid=\"conversation-list\"]')", 'conversation list for second');
  await click(win, '新建会话');
  await waitFor(win, "[...document.querySelectorAll('[data-testid=\"conversation-switcher\"] option')]"
    + ".filter(o => o.textContent === '新会话').length === 1", 'second conversation created');
  console.log('STEP second conversation created');
  await assertNoError(win, 'second conversation created');
  await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"breadcrumb-name\"]').click()");
  await waitFor(win, "!!document.querySelector('[data-testid=\"breadcrumb-rename\"]')", 'rename form second');
  await fillByPlaceholder(win, '会话名称', '界面验收会话二');
  await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"breadcrumb-rename\"]')"
    + ".dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))");
  await waitFor(win, "document.body.textContent.includes('界面验收会话二')", 'second conversation');
  const secondConversationId = await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"conversation-switcher\"]').value");
  console.log('STEP second conversation');
  await assertNoError(win, 'second conversation');
  // 回到第一条会话：靠顶栏的切换器，正文标题跟着选中的那条换（不串台）。
  await win.webContents.executeJavaScript(`(() => {
    const select = document.querySelector('[data-testid="conversation-switcher"]');
    const option = [...select.options].find(o => o.value === ${JSON.stringify(firstConversationId)});
    if (!option) throw new Error('switcher option not found: ' + ${JSON.stringify(firstConversationId)});
    select.value = option.value;
    select.dispatchEvent(new Event('change', {bubbles: true}));
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"breadcrumb-name\"]')?.textContent === '界面验收会话'", 'first conversation selected');
  // 每条会话自己带 Plan／Build 模式（契约 v28 第 28.3 节）：
  // 这条会话现在是 Build；点一下模式牌子切成 Plan。
  await waitFor(win, "document.querySelector('[data-testid=\"mode-indicator\"]')?.textContent.includes('Build')",
    'conversation one in build mode');
  await pointerClick(win, '[data-testid="mode-indicator"]');
  await waitFor(win, "document.querySelector('[data-testid=\"mode-indicator\"]')?.textContent.includes('Plan')",
    'conversation one switched to plan');
  // 切到第二条会话：它用**自己的**模式（Build），不跟着第一条走。
  await win.webContents.executeJavaScript(`(() => {
    const select = document.querySelector('[data-testid="conversation-switcher"]');
    const option = [...select.options].find(o => o.value === ${JSON.stringify(secondConversationId)});
    if (!option) throw new Error('switcher option not found: ' + ${JSON.stringify(secondConversationId)});
    select.value = option.value;
    select.dispatchEvent(new Event('change', {bubbles: true}));
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"breadcrumb-name\"]')?.textContent === '界面验收会话二'"
    + " && document.querySelector('[data-testid=\"mode-indicator\"]')?.textContent.includes('Build')",
    'second conversation keeps its own mode');
  // 切回第一条：它还是自己那份 Plan。
  await win.webContents.executeJavaScript(`(() => {
    const select = document.querySelector('[data-testid="conversation-switcher"]');
    const option = [...select.options].find(o => o.value === ${JSON.stringify(firstConversationId)});
    if (!option) throw new Error('switcher option not found: ' + ${JSON.stringify(firstConversationId)});
    select.value = option.value;
    select.dispatchEvent(new Event('change', {bubbles: true}));
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"breadcrumb-name\"]')?.textContent === '界面验收会话'"
    + " && document.querySelector('[data-testid=\"mode-indicator\"]')?.textContent.includes('Plan')",
    'first conversation keeps its own mode');
  console.log('STEP per-conversation mode');
  await assertNoError(win, 'per-conversation mode');
  console.log('STEP first conversation selected');
  await assertNoError(win, 'first conversation selected');
  await capture(win, '06-second-conversation', shots);

  // -- 顶部会话标签页：同时开着两条会话，就有两枚标签页；点标签页能切回去 ----------
  // 标签页数：至少两枚（开着两条会话就有两枚）。
  // 用「>= 2」而不是「== 2」：同一台假后台连着跑两遍时，上一遍留下的会话
  // 也会开成标签页——那是上一遍的痕迹，不是这一遍的错。
  await waitFor(win, "document.querySelectorAll('[data-testid=\"tab\"]').length >= 2", 'session tabs');
  console.log('STEP session tabs');
  await assertNoError(win, 'session tabs');
  // 标签页规格：固定宽 224px；关闭按钮平时不显示（悬停或聚焦才出现）。
  const tabWidth = await win.webContents.executeJavaScript(
    "Math.round(document.querySelector('[data-testid=\"tab\"]').getBoundingClientRect().width)");
  assert.equal(tabWidth, 224, 'session tab is 224px wide');
  const closeOpacity = await win.webContents.executeJavaScript(
    "getComputedStyle(document.querySelector('[data-testid=\"tab-close\"]')).opacity");
  assert.equal(closeOpacity, '0', 'tab close button is hidden until hover');
  // 面包屑：写清"这是哪个项目里的哪条会话"。
  const crumb = await win.webContents.executeJavaScript("document.querySelector('[data-testid=\"breadcrumb\"]')?.textContent || ''");
  assert.match(crumb, /界面验收项目/, 'breadcrumb shows project');
  assert.match(crumb, /界面验收会话/, 'breadcrumb shows conversation');
  // 点另一枚标签页：会话跟着换过去。
  // （按**名字**找，不按位置——换项目再回来时，标签页的先后会变。）
  await win.webContents.executeJavaScript(`(() => {
    // 按**会话号**找标签页，不按名字：同一台假后台跑过两遍时会留下同名的上一遍，
    // 按名字找会点到别人的标签页。
    const tab = document.querySelector(${JSON.stringify(convTabSel(secondConversationId) + ' [data-testid="tab-label"]')});
    if (!tab) throw new Error('tab not found: ' + ${JSON.stringify(secondConversationId)});
    tab.click();
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"breadcrumb-name\"]')?.textContent === '界面验收会话二'", 'tab switched');
  console.log('STEP tab switched');
  await assertNoError(win, 'tab switched');
  // 再点回第一条：还是切得回去。
  await win.webContents.executeJavaScript(`(() => {
    const tab = document.querySelector(${JSON.stringify(convTabSel(firstConversationId) + ' [data-testid="tab-label"]')});
    if (!tab) throw new Error('tab not found: ' + ${JSON.stringify(firstConversationId)});
    tab.click();
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"breadcrumb-name\"]')?.textContent === '界面验收会话'", 'tab switched back');
  console.log('STEP tab switched back');
  await assertNoError(win, 'tab switched back');
  // 关掉一枚标签页（按会话号关那一枚）：另一枚还在，界面还在。
  await win.webContents.executeJavaScript(`(() => {
    const tab = document.querySelector(${JSON.stringify(convTabSel(secondConversationId))});
    if (!tab) throw new Error('tab not found: ' + ${JSON.stringify(secondConversationId)});
    tab.querySelector('[data-testid="tab-close"]').click();
  })()`);
  await waitFor(win, "!!document.querySelector(" + JSON.stringify(convTabSel(firstConversationId)) + ")"
    + " && !document.querySelector(" + JSON.stringify(convTabSel(secondConversationId)) + ")", 'tab closed');
  console.log('STEP tab closed');
  await assertNoError(win, 'tab closed');
  // 标签页的运行指示与滚动条样式：这两条是样式契约（v22 第 22 节），
  // 样式表里必须真的写着，不是"打算做"。
  const styleSheet = await fs.readFile(path.join(__dirname, 'ui', 'src', 'index.css'), 'utf8');
  assert.match(styleSheet, /::\-webkit-scrollbar-thumb\s*\{[^}]*background:\s*rgb\(/, 'scrollbar thumb is translucent');
  assert.match(styleSheet, /\.tab-spin\s*\{[^}]*animation:\s*tab-spin/, 'running indicator animates');

  // -- 会话列表在项目页上（契约 v26 第 26.4 节）：点一条就进去接着说 --------------
  await nav(win, '项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'project list for conversations');
  await rowAction(win, '界面验收项目', '进入项目');
  await waitFor(win, "document.querySelector('[data-testid=\"conversation-list\"]')", 'conversation list on project page');
  await waitFor(win, "[...document.querySelectorAll('[data-testid=\"conversation-item\"]')].length >= 2",
    'project page lists this project conversations');
  console.log('STEP conversation list on project page');
  await assertNoError(win, 'conversation list on project page');
  await capture(win, '49d-project-conversations', shots);
  // 从项目页点一条会话：直接就回到那条会话接着说。
  await win.webContents.executeJavaScript(`(() => {
    [...document.querySelectorAll('[data-testid="conversation-item"]')].find(b => b.textContent === '界面验收会话').click();
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"breadcrumb-name\"]')?.textContent === '界面验收会话'", 'conversation reopened from project page');
  console.log('STEP conversation reopened from project page');
  await assertNoError(win, 'conversation reopened from project page');

  await click(win, '核对任务草案');
  await waitFor(win, "document.querySelector('h1')?.textContent === '新建任务'", 'task draft');
  console.log('STEP task draft');
  await assertNoError(win, 'task draft');
  await fill(win, '任务标题', '界面验收任务');
  await fill(win, '原要求', '整理一份验收清单');
  await fill(win, '目标', '得到可核对的清单');
  await fill(win, '验收要求（每行一条，写清什么算做完）', '清单可读取');
  await fill(win, '做完写到哪里（相对项目目录）', '验收清单.md');
  await click(win, '确认建立任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '界面验收任务' && document.body.textContent.includes('任务已建立')", 'created task');
  console.log('STEP created task');
  await assertNoError(win, 'created task');
  // 建任务时说了产物放在哪，详情里要看得见（放行之后才走得完，靠的就是这条）。
  // 产物落点现在摆在「进度」块里（契约 v25 第 25.6 节：入口／进度／产出三块）。
  await waitFor(win, "document.body.textContent.includes('产物放在') && document.body.textContent.includes('验收清单.md')", 'artifact path shown');
  console.log('STEP artifact path shown');
  await assertNoError(win, 'artifact path shown');
  await capture(win, '07-task-detail', shots);

  // -- 任务修订：新要求形成新版本，旧运行不会自动继续 ----------------------------
  await click(win, '修订任务要求');
  await waitFor(win, "document.querySelector('h1')?.textContent === '修订任务要求'", 'task revise');
  console.log('STEP task revise');
  await assertNoError(win, 'task revise');
  await capture(win, '08-task-revise', shots);
  await fill(win, '目标', '得到可核对的清单，并且留下一条新要求');
  await fill(win, '验收要求（每行一项）', '清单可读取\n新增一条验收要求');
  await click(win, '提交新版本');
  await waitFor(win, "document.querySelector('h1')?.textContent === '修订任务要求' && document.body.textContent.includes('当前任务版本：2')", 'task revised');
  console.log('STEP task revised');
  await assertNoError(win, 'task revised');
  await capture(win, '09-task-revised', shots);
  // 回到任务详情：确认后台真的存了新版本（版本号 + 新目标）。
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务' && document.body.textContent.includes('界面验收任务')", 'tasks after revise');
  console.log('STEP tasks after revise');
  await assertNoError(win, 'tasks after revise');
  await rowAction(win, '界面验收任务', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '界面验收任务' && document.body.textContent.includes('版本 2') && document.body.textContent.includes('并且留下一条新要求')", 'revised task detail');
  console.log('STEP revised task detail');
  await assertNoError(win, 'revised task detail');
  await capture(win, '10-task-revised-detail', shots);

  // -- 客户提出推进请求：只是提出请求，事情仍等人放行 ----------------------------
  // -- 执行方式（E2 段 4）：默认「按计划执行」，客户可以自己挑另一档 ------------
  assert.equal(await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"execution-mode\"]')?.value || ''"), 'plan',
    'the execution mode defaults to the plan route');
  const modeOptions = await win.webContents.executeJavaScript(
    "[...document.querySelectorAll('[data-testid=\"execution-mode\"] option')].map(o => o.textContent)");
  assert.deepEqual(modeOptions, ['按计划执行', '执行期模型执行'],
    'the execution mode picker speaks business words, in a fixed order');
  assert.doesNotMatch(modeOptions.join('/'), /langchain|plan-v1|执行器/,
    'the execution mode picker never shows internal executor names');
  // 换成另一档看看：控件本身要跟着变（这次验收仍然走默认那一档，行为不变）。
  await win.webContents.executeJavaScript(`(() => {
    const el = document.querySelector('[data-testid="execution-mode"]');
    const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
    setter.call(el, 'agent');
    el.dispatchEvent(new Event('change', {bubbles: true}));
  })()`);
  await waitFor(win,
    "document.querySelector('[data-testid=\"execution-mode\"]')?.value === 'agent'",
    'execution mode switched to the agent route');
  await win.webContents.executeJavaScript(`(() => {
    const el = document.querySelector('[data-testid="execution-mode"]');
    const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
    setter.call(el, 'plan');
    el.dispatchEvent(new Event('change', {bubbles: true}));
  })()`);
  await waitFor(win,
    "document.querySelector('[data-testid=\"execution-mode\"]')?.value === 'plan'",
    'execution mode back to the plan route');
  await click(win, '提出启动请求');
  await waitFor(win, "document.body.textContent.includes('已请求推进，等有权的人放行')", 'start requested');
  console.log('STEP start requested');
  await assertNoError(win, 'start requested');
  assert.match(await win.webContents.executeJavaScript("document.body.textContent"),
    /这次执行方式：按计划执行/,
    'the start request record shows which execution route was chosen');
  await capture(win, '11-start-requested', shots, '已请求推进，等有权的人放行');

  // -- 任务独立新建：不用先从对话里长出来（契约 v24 第 24.1 节）------------------
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务'", 'tasks page for standalone');
  assert.equal(await win.webContents.executeJavaScript(
    "!![...document.querySelectorAll('button')].find(b => b.textContent === '新建任务')"), true,
    'tasks page has a standalone create entry');
  await click(win, '新建任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '新建任务'", 'standalone task draft');
  console.log('STEP standalone task draft');
  await assertNoError(win, 'standalone task draft');
  // 表单只逼人填必须由人定的几件事；产物落点已经预填了默认名。
  await fill(win, '任务标题', '独立建立的任务');
  await fill(win, '原要求', '独立建一个任务');
  await fill(win, '目标', '不用先聊天也能立项');
  await fill(win, '验收要求（每行一条，写清什么算做完）', '任务落在项目上');
  await waitFor(win,
    "(() => { const row = [...document.querySelectorAll('[data-testid=\"form-row\"]')]"
    + ".find(x => x.querySelector('[data-testid=\"form-label\"]')?.textContent === '做完写到哪里（相对项目目录）');"
    + " return row?.querySelector('input')?.value === '交付-独立建立的任务.md'; })()",
    'artifact path has a usable default');
  await click(win, '确认建立任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '独立建立的任务'", 'standalone task created');
  console.log('STEP standalone task created');
  await assertNoError(win, 'standalone task created');
  await capture(win, '51-standalone-task', shots);

  // -- 界面上不再有「立即刷新」（契约 v24 第 24.7 节）：后台一有变化就自动上屏 ------
  assert.equal(await win.webContents.executeJavaScript(
    "!![...document.querySelectorAll('button')].find(b => b.textContent === '立即刷新')"), false,
    'no manual refresh button anywhere in the UI');

  // -- 项目文件：预览 → 提出修改 → 差异核对 → 写入 → 再预览确认真的改了 ----------
  await nav(win, '项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'project list with seeded folder');
  console.log('STEP project list with seeded folder');
  await assertNoError(win, 'project list with seeded folder');
  await rowAction(win, '带目录项目', '进入项目');
  await waitFor(win, "document.body.textContent.includes('带目录项目')", 'seeded project selected');
  console.log('STEP seeded project selected');
  await assertNoError(win, 'seeded project selected');
  // -- 会话里的文件树（契约 v40 第四十节）：这条会话碰过哪些文件聚成一棵树 --------
  // 客户身份只看到**上传**与**写出**（交付物本身）；
  // 「读过」属过程明细（契约 v25 第 25.3 条），客户拿不到——后台就不给。
  await waitFor(win, "[...document.querySelectorAll('[data-testid=\"conversation-item\"]')]"
    + ".some(b => b.textContent === '文件会话')", 'file conversation listed');
  await win.webContents.executeJavaScript(`(() => {
    [...document.querySelectorAll('[data-testid="conversation-item"]')].find(b => b.textContent === '文件会话').click();
  })()`);
  // 文件树是**右侧面板里的一个页签**（契约 v64 第六十三节，照 OpenCode 的
  // Files 页签：左树右内容）：点入口 → 右栏开一页，树直接摆着（不用再展开）。
  await waitFor(win, "!!document.querySelector('[data-testid=\"drawer-files-entry\"]')", 'drawer entry');
  await realClick(win, '[data-testid="drawer-files-entry"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"session-files-pane\"]')", 'session files pane');
  await waitFor(win, "!!document.querySelector('[data-testid=\"conversation-files-tree\"]')", 'file tree shown');
  const customerFiles = await win.webContents.executeJavaScript(`(() => {
    const rows = [...document.querySelectorAll('[data-testid="conversation-file"]')];
    return rows.map(r => ({path: r.dataset.path || '', roles: r.dataset.roles || '', text: r.textContent || ''}));
  })()`);
  assert.ok(customerFiles.some(f => f.path === '清单.txt' && f.roles.includes('上传')),
    'the uploaded file shows up in the tree: ' + JSON.stringify(customerFiles));
  assert.ok(customerFiles.some(f => f.path === '核对结论.md' && f.roles.includes('写过')),
    'the written file shows up in the tree: ' + JSON.stringify(customerFiles));
  assert.equal(customerFiles.some(f => f.roles.includes('读过')), false,
    'the customer does not see which files were read');
  console.log('STEP conversation file tree (customer)');
  await assertNoError(win, 'conversation file tree (customer)');
  await capture(win, '56-conversation-files-customer', shots, '本次会话的文件');
  // 回到项目页，接着走原来的流程。
  await nav(win, '项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'project list again');
  await rowAction(win, '带目录项目', '进入项目');
  await waitFor(win, "document.body.textContent.includes('带目录项目')"
    + " && !!document.querySelector('[data-testid=\"conversation-list\"]')", 'seeded project selected again');
  // -- 附件：缩略图**点得开大图**、**删得掉**（契约 v34 第 34.3 条）------------------
  await click(win, '新建会话');
  await waitFor(win, "[...document.querySelectorAll('[data-testid=\"conversation-switcher\"] option')]"
    + ".filter(o => o.textContent === '新会话').length === 1", 'attachment conversation created');
  await pointerClick(win, '[data-testid="composer-plus"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"menu-add-image\"]')", 'add image menu');
  await pointerClick(win, '[data-testid="menu-add-image"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"attach-样张.png\"]')", 'image picker');
  await pointerClick(win, '[data-testid="attach-样张.png"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"attachment-thumb\"]')", 'attachment thumbnail');
  await capture(win, '18b-attachment-thumb', shots);
  // 点缩略图 → 在会话里弹大图（不跳走）。
  await pointerClick(win, '[data-testid="attachment-thumb-open"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"attachment-lightbox-image\"]')", 'attachment lightbox');
  await capture(win, '18c-attachment-lightbox', shots);
  await win.webContents.executeJavaScript(`(() => {
    const close = [...document.querySelectorAll('[data-testid="attachment-lightbox"] button')]
      .find(b => (b.textContent || '').includes('关闭'));
    if (!close) throw new Error('lightbox close button not found');
    close.click();
  })()`, true);
  await waitFor(win, "!document.querySelector('[data-testid=\"attachment-lightbox\"]')", 'lightbox closed');
  // 缩略图上那枚删除按钮：点一下附件就没了。
  await pointerClick(win, '[data-testid="attachment-remove"]');
  await waitFor(win, "!document.querySelector('[data-testid=\"attachment-chip\"]')", 'attachment removed');
  // **大图也要有缩略图**（所有者 2026-12-15 实测反馈的补修）：
  // 主人发的是手机照片（好几 MB）——先前按体积直接拒绝，界面上什么都不显示。
  await pointerClick(win, '[data-testid="composer-plus"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"menu-add-image\"]')", 'add image menu again');
  await pointerClick(win, '[data-testid="menu-add-image"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"attach-大图.jpg\"]')", 'image picker again');
  await pointerClick(win, '[data-testid="attach-大图.jpg"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"attachment-thumb\"]')"
    + " && !document.querySelector('[data-testid=\"attachment-thumb-error\"]')", 'big photo thumbnail');
  await capture(win, '18d-attachment-big-photo', shots);
  await pointerClick(win, '[data-testid="attachment-remove"]');
  await waitFor(win, "!document.querySelector('[data-testid=\"attachment-chip\"]')", 'big photo removed');
  console.log('STEP attachment thumbnail');
  await assertNoError(win, 'attachment thumbnail');
  // -- 第八轮（所有者 2026-12-15 实测反馈的五条）---------------------------------
  //   ① 同一份文件不许传第二遍（提示「此文件已上传」）；
  //   ② 附件区省地方：图片只给缩略图、文件两行，浮窗里给完整路径；
  //   ③ 发出去立刻上屏（不等后台往返）；
  //   ④ 气泡里显示附件本身，正文里没有那句技术说明。
  const pasteFile = async (name, content) => {
    await win.webContents.executeJavaScript(`(() => {
      const box = document.querySelector('[data-testid="composer-frame"] textarea');
      if (!box) throw new Error('composer textarea not found');
      const data = new DataTransfer();
      data.items.add(new File([new TextEncoder().encode(${JSON.stringify(content)})],
        ${JSON.stringify(name)}, {type: 'text/plain'}));
      box.dispatchEvent(new ClipboardEvent('paste',
        {clipboardData: data, bubbles: true, cancelable: true}));
    })()`);
  };
  // ① 同一份文件传第二次：被拒，界面原样给出「此文件已上传」。
  await pasteFile('验收样张.txt', '第八轮：同一份文件只收一次。');
  await waitFor(win, "[...document.querySelectorAll('[data-testid=\"attachment-chip\"]')]"
    + ".some(c => c.textContent.includes('验收样张.txt'))", 'pasted file attached');
  await pasteFile('验收样张.txt', '第八轮：同一份文件只收一次。');
  await waitFor(win, "document.querySelector('[data-testid=\"notice\"][data-variant=\"error\"]')"
    + "?.textContent.includes('此文件已上传')", 'duplicate upload rejected');
  // 被拒的那一次**没有**再加一个附件（附件数不变）。
  assert.equal(await win.webContents.executeJavaScript(
    "document.querySelectorAll('[data-testid=\"attachment-chip\"]').length"), 1,
    'the rejected duplicate did not add a second attachment');
  console.log('STEP duplicate upload rejected');
  await capture(win, '18e-duplicate-upload', shots, '此文件已上传');
  // ② 附件区省地方：图片**只给缩略图**（名字藏在悬停浮窗里），
  //    文件是**文件名＋第 2 行类型**，浮窗里给**完整路径**。
  await pointerClick(win, '[data-testid="composer-plus"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"menu-add-image\"]')", 'add image menu');
  await pointerClick(win, '[data-testid="menu-add-image"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"attach-样张.png\"]')", 'image picker');
  await pointerClick(win, '[data-testid="attach-样张.png"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"attachment-chip\"][data-kind=\"image\"]')",
    'image attachment chip');
  const compact = await win.webContents.executeJavaScript(`(() => {
    const chips = [...document.querySelectorAll('[data-testid="attachment-chip"]')];
    const image = chips.find(c => c.dataset.kind === 'image');
    const file = chips.find(c => c.dataset.kind === 'file');
    const hover = (chip) => (chip
      ? (chip.querySelector('[data-testid="attachment-hover"]')?.textContent || '') : '');
    return {
      imageVisible: image ? image.innerText : '',
      imageHover: hover(image),
      fileVisible: file ? file.innerText : '',
      fileKind: file ? (file.querySelector('[data-testid="attachment-kind"]')?.textContent || '') : '',
      fileHover: hover(file),
    };
  })()`);
  // 图片那一格**看不见文件名**（只有缩略图）；名字在浮窗里。
  assert.ok(!compact.imageVisible.includes('样张.png'),
    'the image chip shows only a thumbnail, not the file name');
  assert.ok(compact.imageHover.includes('样张.png'),
    'the image hover card carries the file name');
  // 文件那一格是两行：第 1 行文件名、第 2 行类型。
  assert.ok(compact.fileVisible.includes('验收样张.txt'), 'the file chip shows the file name');
  assert.ok(compact.fileKind.includes('TXT'), 'the file chip shows the file type on the second line');
  // 浮窗给**完整路径**（磁盘上的绝对路径）：本机身份才有。
  assert.match(compact.fileHover, /[A-Za-z]:[\\/].*验收样张\.txt/,
    'the file hover card carries the full path');
  console.log('STEP attachment area is compact');
  await capture(win, '18f-attachment-compact', shots);
  // ③ 发出去**立刻上屏**：后台被一次性后台**故意拖慢 3 秒**
  //    （消息里带了 SLOW_ECHO_PROBE 标记），所以这一秒多里气泡若已经有
  //    主人那句话，就只能是界面自己先摆上去的那份。
  const probeText = '第八轮：这句话应当立刻上屏 SLOW_ECHO_PROBE';
  await win.webContents.executeJavaScript(`(() => {
    const box = document.querySelector('[data-testid="composer-frame"] textarea');
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    setter.call(box, ${JSON.stringify(probeText)});
    box.dispatchEvent(new Event('input', {bubbles: true}));
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"composer-send\"]')?.dataset.state === 'ready'",
    'send button ready with attachments');
  const immediate = await win.webContents.executeJavaScript(`(async () => {
    document.querySelector('[data-testid="composer-send"]').click();
    const started = Date.now();
    while (Date.now() - started < 2500) {
      const mine = [...document.querySelectorAll('[data-testid="message"][data-role="user"]')]
        .filter(m => m.textContent.includes(${JSON.stringify(probeText)}));
      if (mine.length) {
        return {
          shown: true,
          ms: Date.now() - started,
          count: mine.length,
          thumbs: mine[0].querySelectorAll('[data-testid="message-attachment-thumb"]').length,
          files: mine[0].querySelectorAll('[data-testid="message-attachment-file"]').length,
          note: mine[0].textContent.includes('随这条消息附上了这些文件'),
        };
      }
      await new Promise(r => setTimeout(r, 50));
    }
    return {shown: false, ms: -1, count: 0, thumbs: 0, files: 0, note: false};
  })()`);
  assert.ok(immediate.shown, 'the message is on screen before the backend answers');
  assert.ok(immediate.ms < 2500, 'the message is on screen within a couple of seconds');
  assert.equal(immediate.count, 1, 'the message shows up exactly once');
  // ④ 气泡里显示**附件本身**：小图＋文件牌；正文里没有那句技术说明。
  assert.ok(immediate.thumbs >= 1, 'the bubble shows the image itself');
  assert.ok(immediate.files >= 1, 'the bubble shows the file itself');
  assert.equal(immediate.note, false, 'the bubble does not carry the technical attachment note');
  console.log('STEP message on screen at once');
  await capture(win, '18g-message-attachment', shots);
  // 后台把同一条送回来时**只显示一份**（等这一轮跑完再数）。
  await waitFor(win, "!!document.querySelector('[data-testid=\"composer-stop\"]')", 'round started', 30000);
  await waitFor(win, "!document.querySelector('[data-testid=\"composer-stop\"]')", 'round finished', 60000);
  const settled = await win.webContents.executeJavaScript(`(() => {
    const mine = [...document.querySelectorAll('[data-testid="message"][data-role="user"]')]
      .filter(m => m.textContent.includes(${JSON.stringify(probeText)}));
    return {
      count: mine.length,
      thumbs: document.querySelectorAll('[data-testid="message-attachment-thumb"]').length,
      files: document.querySelectorAll('[data-testid="message-attachment-file"]').length,
    };
  })()`);
  assert.equal(settled.count, 1, 'the message is still shown exactly once after the backend replied');
  assert.ok(settled.thumbs >= 1, 'the image stays in the bubble');
  assert.ok(settled.files >= 1, 'the file stays in the bubble');
  console.log('STEP message shown once');
  await assertNoError(win, 'round eight attachments');
  await nav(win, '项目文件');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目文件' && document.body.textContent.includes('清单.txt')", 'project files');
  console.log('STEP project files');
  await assertNoError(win, 'project files');
  await rowAction(win, '清单.txt', '查看');
  await waitFor(win, "document.querySelector('h1')?.textContent === '文件预览' && document.body.textContent.includes('原始内容')", 'file preview');
  console.log('STEP file preview');
  await assertNoError(win, 'file preview');
  await capture(win, '12-file-preview', shots);
  await click(win, '提出修改');
  await waitFor(win, "document.querySelector('h1')?.textContent === '修改项目文件'", 'file edit');
  console.log('STEP file edit');
  await assertNoError(win, 'file edit');
  await win.webContents.executeJavaScript(`(() => {
    const editor = document.querySelector('textarea[data-testid="field"]');
    if (!editor) throw new Error('editor not found');
    // 每轮写入带唯一标记：后台是同一个临时目录，写同样的内容就没有差异了。
    const proto = HTMLTextAreaElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
    setter.call(editor, '原始内容\\n新增一行：验收通过 ' + Date.now());
    editor.dispatchEvent(new Event('input', {bubbles: true}));
    [...document.querySelectorAll('button')].find(b => b.textContent === '生成差异').click();
  })()`);
  await waitFor(win, "document.querySelector('h1')?.textContent === '写入核对' && document.body.textContent.includes('新增一行')", 'write review');
  console.log('STEP write review');
  await assertNoError(win, 'write review');
  await capture(win, '13-write-review', shots);
  await click(win, '确认本次写入');
  // 写入前有一步确认（界面里的确认框，不是浏览器原生弹窗）。
  await waitFor(win, "[role=\"dialog\"] && document.body.textContent.includes('确认写入')", 'write confirm');
  await clickWithin(win, '[role="dialog"]', '确认写入');
  await waitFor(win, "document.querySelector('h1')?.textContent === '本次写入回执' && document.body.textContent.includes('applied')", 'write receipt');
  console.log('STEP write receipt');
  await assertNoError(win, 'write receipt');
  await capture(win, '14-write-receipt', shots);
  // 再读一次：后台读到新内容，才说明真的写进去了（不是只画了个回执）。
  await nav(win, '项目文件');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目文件' && document.body.textContent.includes('清单.txt')", 'project files again');
  console.log('STEP project files again');
  await assertNoError(win, 'project files again');
  await rowAction(win, '清单.txt', '查看');
  await waitFor(win, "document.body.textContent.includes('新增一行：验收通过')", 'file content changed');
  console.log('STEP file content changed');
  await assertNoError(win, 'file content changed');
  await capture(win, '15-file-updated', shots);

  // -- 资料：详情 → 撤回 → 回执（原文删除、回执保留）--------------------------------
  await nav(win, '资料');
  await waitFor(win, "document.querySelector('h1')?.textContent === '资料' && document.body.textContent.includes('客户材料.csv')", 'materials list');
  console.log('STEP materials list');
  await assertNoError(win, 'materials list');
  await capture(win, '16-materials', shots);
  await rowAction(win, '客户材料.csv', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '客户材料.csv' && document.body.textContent.includes('客户法务')", 'material detail');
  console.log('STEP material detail');
  await assertNoError(win, 'material detail');
  await capture(win, '17-material-detail', shots);
  await click(win, '撤回并删除附件');
  await waitFor(win, "document.querySelector('h1')?.textContent === '撤回确认'", 'revoke confirm');
  console.log('STEP revoke confirm');
  await assertNoError(win, 'revoke confirm');
  await fill(win, '撤回原因', '客户撤回同意');
  await click(win, '确认撤回');
  await waitFor(win, "document.querySelector('h1')?.textContent === '客户材料.csv' && document.body.textContent.includes('撤回回执') && document.body.textContent.includes('附件删除 1')", 'revoke receipt');
  console.log('STEP revoke receipt');
  await assertNoError(win, 'revoke receipt');
  await capture(win, '18-revoke-receipt', shots);

  // -- 上传：选本机文件 → 同意凭据 → 上传 → 详情 → 调取原文 → 撤回并留回执 --------
  await nav(win, '资料');
  await waitFor(win, "document.querySelector('h1')?.textContent === '资料'", 'materials page for upload');
  await click(win, '上传资料');
  await waitFor(win, "document.querySelector('h1')?.textContent === '上传资料'", 'upload page');
  console.log('STEP upload page');
  await assertNoError(win, 'upload page');
  await click(win, '选择本机文件');
  await waitFor(win, "document.body.textContent.includes('界面验收资料.csv')", 'upload file chosen');
  console.log('STEP upload file chosen');
  await assertNoError(win, 'upload file chosen');
  // 资料挂项目（契约 v24 第 24.3 节）：上传时可以选归到哪个项目，也可以不挂（个人草稿）。
  assert.equal(await win.webContents.executeJavaScript(
    "!![...document.querySelectorAll('[data-testid=\"form-row\"]')]"
    + ".find(x => x.querySelector('[data-testid=\"form-label\"]')?.textContent === '归到哪个项目')"), true,
    'upload page lets you pick a project');
  await fill(win, '同意人', '客户法务');
  await fill(win, '同意依据', '客户书面同意邮件');
  await fill(win, '使用范围', '本轮复核');
  await click(win, '上传并记录同意');
  await waitFor(win, "document.querySelector('h1')?.textContent === '资料' && document.body.textContent.includes('界面验收资料.csv')", 'uploaded');
  console.log('STEP uploaded');
  await assertNoError(win, 'uploaded');
  await capture(win, '19-upload-done', shots);
  await rowAction(win, '界面验收资料.csv', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '界面验收资料.csv' && document.body.textContent.includes('客户书面同意邮件') && document.body.textContent.includes('本轮复核')", 'upload detail');
  console.log('STEP upload detail');
  await assertNoError(win, 'upload detail');
  await capture(win, '20-upload-detail', shots);
  await click(win, '调取原文到本机');
  await waitFor(win, "document.body.textContent.includes('原文已保存为')", 'upload downloaded');
  console.log('STEP upload downloaded');
  await assertNoError(win, 'upload downloaded');
  await capture(win, '21-upload-downloaded', shots, '原文已保存为');
  await click(win, '撤回并删除附件');
  await waitFor(win, "document.querySelector('h1')?.textContent === '撤回确认'", 'upload revoke confirm');
  console.log('STEP upload revoke confirm');
  await assertNoError(win, 'upload revoke confirm');
  await fill(win, '撤回原因', '客户撤回上传');
  await click(win, '确认撤回');
  await waitFor(win, "document.querySelector('h1')?.textContent === '界面验收资料.csv' && document.body.textContent.includes('撤回回执') && document.body.textContent.includes('附件删除 1')", 'upload revoke receipt');
  console.log('STEP upload revoke receipt');
  await assertNoError(win, 'upload revoke receipt');
  await capture(win, '22-upload-revoked', shots, '撤回回执');

  // -- 待决定：等待人工决定的运行（不是空态，是真的有一条在等）------------------
  await nav(win, '待我决定');
  await waitFor(win, "document.querySelector('h1')?.textContent === '待我决定' && document.body.textContent.includes('等待决定任务')", 'decisions list');
  console.log('STEP decisions list');
  await assertNoError(win, 'decisions list');
  await capture(win, '23-decisions', shots);
  await rowAction(win, '等待决定任务', '查看依据');
  await waitFor(win, "document.querySelector('h1')?.textContent === '决定详情' && document.body.textContent.includes('待回答的问题')", 'decision detail');
  console.log('STEP decision detail');
  await assertNoError(win, 'decision detail');
  await capture(win, '24-decision-detail', shots);
  await click(win, '停止此运行后续派发');
  await waitFor(win, "document.querySelector('h1')?.textContent === '停止运行确认' && document.body.textContent.includes('影响范围')", 'stop confirm');
  console.log('STEP stop confirm');
  await assertNoError(win, 'stop confirm');
  await capture(win, '25-stop-confirm', shots);
  await click(win, '确认请求停止');
  await waitFor(win, "document.querySelector('h1')?.textContent === '待我决定' && document.body.textContent.includes('当前范围没有等待决定的运行')", 'decisions after stop');
  console.log('STEP decisions after stop');
  await assertNoError(win, 'decisions after stop');
  await capture(win, '26-decisions-after-stop', shots);

  // -- 交付：核对 → 接受 → 留下人的接受记录 ---------------------------------------
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务' && document.body.textContent.includes('交付验收任务')", 'tasks with delivery');
  console.log('STEP tasks with delivery');
  await assertNoError(win, 'tasks with delivery');
  await rowAction(win, '交付验收任务', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付验收任务' && document.body.textContent.includes('运行：ended')", 'delivery task detail');
  console.log('STEP delivery task detail');
  await assertNoError(win, 'delivery task detail');
  // 入口、进度、产出三块都在任务详情最前面（契约 v25 第 25.6 节）。
  await waitFor(win, "document.body.textContent.includes('现在该你做什么')"
    + " && document.body.textContent.includes('产出')"
    + " && document.body.textContent.includes('核对并验收')", 'task entry progress output');
  console.log('STEP task entry progress output');
  await assertNoError(win, 'task entry progress output');
  await rowAction(win, '运行：ended', '交付');
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付与检查' && document.body.textContent.includes('criterion-1')", 'deliveries');
  console.log('STEP deliveries');
  await assertNoError(win, 'deliveries');
  await capture(win, '27-deliveries', shots);
  await click(win, '核对并验收');
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付验收' && document.body.textContent.includes('实际产物')", 'delivery review');
  console.log('STEP delivery review');
  await assertNoError(win, 'delivery review');
  await capture(win, '28-delivery-review', shots);
  await fill(win, '限制或理由', '本轮验收通过');
  await click(win, '接受交付');
  await waitFor(win, "[role=\"dialog\"] && document.body.textContent.includes('确认接受这一版交付')", 'delivery confirm');
  await clickWithin(win, '[role="dialog"]', '确认接受');
  await waitFor(win, "document.querySelector('h1')?.textContent === '交付验收'"
    + " && [...document.querySelectorAll('[data-testid=\"panel\"]')].some(p => p.querySelector('h2')?.textContent === '人的接受'"
    + " && p.textContent.includes('accepted'))", 'delivery accepted');
  console.log('STEP delivery accepted');
  await assertNoError(win, 'delivery accepted');
  await capture(win, '29-delivery-accepted', shots, '本轮验收通过');

  // -- 知识：候选可见、详情可读；客户身份没有批准发布的权限（按钮不出现）-----------
  await nav(win, '知识');
  await waitFor(win, "document.querySelector('h1')?.textContent === '知识与经验' && document.body.textContent.includes('验收任务先看差异再写回')", 'knowledge list');
  console.log('STEP knowledge list');
  await assertNoError(win, 'knowledge list');
  await capture(win, '30-knowledge', shots);
  await rowAction(win, '验收任务先看差异再写回', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '验收任务先看差异再写回' && document.body.textContent.includes('先核对差异再写回')", 'knowledge detail');
  console.log('STEP knowledge detail');
  await assertNoError(win, 'knowledge detail');
  assert.doesNotMatch(await win.webContents.executeJavaScript("document.body.textContent"), /批准发布|撤回经验/);
  await capture(win, '31-knowledge-detail', shots);

  // -- 隔离：换一个项目，看不到上一个项目的任务 -----------------------------------
  await nav(win, '项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'project list before switch');
  console.log('STEP project list before switch');
  await assertNoError(win, 'project list before switch');
  await click(win, '新建项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '新建项目'", 'second project setup');
  console.log('STEP second project setup');
  await assertNoError(win, 'second project setup');
  await fillByPlaceholder(win, '例如 客户访谈', '隔离验收项目');
  await click(win, '创建项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '隔离验收项目'", 'second project');
  console.log('STEP second project');
  await assertNoError(win, 'second project');
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务' && document.body.textContent.includes('当前范围没有任务')", 'isolated task list');
  console.log('STEP isolated task list');
  await assertNoError(win, 'isolated task list');
  assert.doesNotMatch(await win.webContents.executeJavaScript("document.body.textContent"), /交付验收任务/);
  await capture(win, '32-isolated-project', shots);
  // 换项目后会话也不混用：这里看不到上一个项目的会话。
  await nav(win, '对话');
  await waitFor(win, "document.querySelector('[data-testid=\"chat-main\"]')", 'isolated chat');
  console.log('STEP isolated chat');
  await assertNoError(win, 'isolated chat');
  assert.doesNotMatch(await win.webContents.executeJavaScript("document.body.textContent"), /界面验收会话/);
  await capture(win, '33-isolated-chat', shots);

  // -- 换身份：清空旧数据，再用一个带"人批准"权限的身份继续 ----------------------
  await switchIdentity(win);
  console.log('STEP identity switch');
  await assertNoError(win, 'identity switch');
  await capture(win, '34-switched-identity', shots);

  await login(win, 'smoke', 'one-agent-ui-smoke-approver');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'approver projects');
  console.log('STEP approver projects');
  await assertNoError(win, 'approver projects');
  assert.match(await win.webContents.executeJavaScript("document.body.textContent"), /smoke-admin/);
  await capture(win, '35-approver-projects', shots);

  // -- 放行客户提出的推进请求：留档记着谁、何时、依据 ----------------------------
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务' && document.body.textContent.includes('界面验收任务')", 'approver tasks');
  console.log('STEP approver tasks');
  await assertNoError(win, 'approver tasks');
  await rowAction(win, '界面验收任务', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '界面验收任务'"
    + " && document.body.textContent.includes('现在该你做什么')"
    + " && document.body.textContent.includes('推进记录')", 'approver task detail');
  console.log('STEP approver task detail');
  await assertNoError(win, 'approver task detail');
  await waitFor(win, "document.body.textContent.includes('已请求推进，等有权的人放行')", 'approver sees waiting request');
  console.log('STEP approver sees waiting request');
  await fill(win, '放行依据', '范围已确认，人已放行');
  await click(win, '放行这次推进');
  await waitFor(win, "document.body.textContent.includes('放行留档') && document.body.textContent.includes('smoke-admin')", 'released and filed');
  console.log('STEP released and filed');
  await assertNoError(win, 'released and filed');
  // 放行之后任务自己往前推（这件事说了产物放在哪，推进才开得成）。
  await waitFor(win, "document.body.textContent.includes('放行后已自动往下推进')", 'auto push after release');
  console.log('STEP auto push after release');
  await assertNoError(win, 'auto push after release');
  await capture(win, '36-approver-release', shots, '放行留档');

  // -- 放行留档**持久可见**（契约 v24 第 24.5 节）：离开再回来仍然看得见 -----------
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务'", 'tasks reopened');
  // 列表是异步取回来的：等这一行真的在页面上再点它。
  await waitFor(win, "[...document.querySelectorAll('[data-testid=\"list-row\"]')]"
    + ".some(r => r.textContent.includes('界面验收任务'))", 'task row visible again');
  await rowAction(win, '界面验收任务', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '界面验收任务'", 'task detail reopened');
  await waitFor(win, "document.body.textContent.includes('放行留档')"
    + " && document.body.textContent.includes('smoke-admin')"
    + " && document.body.textContent.includes('放行后已自动往下推进')", 'release record persisted');
  console.log('STEP release record persisted');
  await assertNoError(win, 'release record persisted');
  await capture(win, '52-release-record-persisted', shots, '放行留档');

  // -- 暂停／恢复露在界面上（契约 v24 第 24.6 节）---------------------------------
  await waitFor(win, "document.body.textContent.includes('这次推进')", 'push panel visible');
  console.log('STEP push panel visible');
  await assertNoError(win, 'push panel visible');

  // -- 给出结论：结论落档（署名放行人），但不恢复旧运行 ---------------------------
  await nav(win, '待我决定');
  await waitFor(win, "document.querySelector('h1')?.textContent === '待我决定' && document.body.textContent.includes('结论验证任务')", 'approver decisions');
  console.log('STEP approver decisions');
  await assertNoError(win, 'approver decisions');
  await rowAction(win, '结论验证任务', '查看依据');
  await waitFor(win, "document.querySelector('h1')?.textContent === '决定详情' && document.body.textContent.includes('给出结论')", 'approver decision detail');
  console.log('STEP approver decision detail');
  await assertNoError(win, 'approver decision detail');
  await fill(win, '结论', '按新价目核对');
  await fill(win, '依据', '客户书面确认');
  await click(win, '记录结论');
  await waitFor(win, "document.querySelector('h1')?.textContent === '结论验证任务' && document.body.textContent.includes('已有人给出结论')", 'decision filed');
  console.log('STEP decision filed');
  await assertNoError(win, 'decision filed');
  await capture(win, '37-approver-decision', shots, '已有人给出结论');

  // -- 按新要求重做：**由客户提出**，只是提出请求；任务版本仍是 1 ----------------
  await switchIdentity(win);
  await login(win, 'smoke', 'one-agent-ui-smoke-only');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'customer back');
  console.log('STEP customer back');
  await assertNoError(win, 'customer back');
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务' && document.body.textContent.includes('结论验证任务')", 'customer tasks');
  console.log('STEP customer tasks');
  await assertNoError(win, 'customer tasks');
  await rowAction(win, '结论验证任务', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '结论验证任务' && document.body.textContent.includes('已有人给出结论')", 'customer task detail');
  console.log('STEP customer task detail');
  await assertNoError(win, 'customer task detail');
  // -- 归档与留痕的软删（契约 v46 第四十五节）--------------------------------------
  // 归档不是删除：东西都还在，只是不摆在日常列表里；归档任务单独一个分区。
  await click(win, '归档这件任务');
  await waitFor(win, "document.body.textContent.includes('这件任务已归档')", 'task archived');
  console.log('STEP task archived');
  await assertNoError(win, 'task archived');
  await nav(win, '我的任务');
  // 等**分区里的那一条真的摆出来**（分区标题是一直都在的，不能拿它当"已经加载好了"）。
  await waitFor(win, `(() => {
    const panel = [...document.querySelectorAll('[data-testid="panel"]')].find(p => p.textContent.includes('已归档的任务'));
    if (!panel) return false;
    const rows = [...document.querySelectorAll('[data-testid="list-row"]')];
    const named = rows.filter(r => r.textContent.includes('结论验证任务'));
    const inside = named.filter(r => panel.contains(r)).length;
    const outside = named.filter(r => !panel.contains(r)).length;
    return inside === 1 && outside === 0;
  })()`, 'archived section listed');
  const archivedLayout = await win.webContents.executeJavaScript(`(() => {
    const panel = [...document.querySelectorAll('[data-testid="panel"]')].find(p => p.textContent.includes('已归档的任务'));
    const rows = [...document.querySelectorAll('[data-testid="list-row"]')];
    const named = rows.filter(r => r.textContent.includes('结论验证任务'));
    return {
      panel: !!panel,
      inside: named.filter(r => panel && panel.contains(r)).length,
      outside: named.filter(r => !panel || !panel.contains(r)).length,
    };
  })()`);
  assert.equal(archivedLayout.panel, true, 'the archived section is shown');
  assert.equal(archivedLayout.inside, 1,
    'the archived task is in the archived section: ' + JSON.stringify(archivedLayout));
  assert.equal(archivedLayout.outside, 0,
    'the archived task left the daily list: ' + JSON.stringify(archivedLayout));
  console.log('STEP archived section listed');
  await assertNoError(win, 'archived section listed');
  await capture(win, '64-task-archived-section', shots, '已归档的任务');
  // 取消归档：回到日常列表。
  await click(win, '取消归档');
  await waitFor(win, `(() => {
    const panel = [...document.querySelectorAll('[data-testid="panel"]')].find(p => p.textContent.includes('已归档的任务'));
    const rows = [...document.querySelectorAll('[data-testid="list-row"]')];
    const named = rows.filter(r => r.textContent.includes('结论验证任务'));
    return named.filter(r => !panel || !panel.contains(r)).length === 1;
  })()`, 'task unarchived');
  console.log('STEP task unarchived');
  await assertNoError(win, 'task unarchived');

  // 删除是留痕的软删：记录还在，能翻出来、能恢复。
  await rowAction(win, '界面验收任务', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '界面验收任务'", 'task detail before delete');
  await click(win, '删除这件任务');
  await waitFor(win, "document.body.textContent.includes('这件任务已经删掉了')", 'task deleted');
  console.log('STEP task deleted');
  await assertNoError(win, 'task deleted');
  await nav(win, '我的任务');
  await waitFor(win, `(() => {
    const panel = [...document.querySelectorAll('[data-testid="panel"]')].find(p => p.textContent.includes('已删掉的任务'));
    if (!panel) return false;
    const rows = [...document.querySelectorAll('[data-testid="list-row"]')];
    const named = rows.filter(r => r.textContent.includes('界面验收任务'));
    const inside = named.filter(r => panel.contains(r)).length;
    const outside = named.filter(r => !panel.contains(r)).length;
    return inside === 1 && outside === 0;
  })()`, 'deleted section listed');
  const deletedLayout = await win.webContents.executeJavaScript(`(() => {
    const panel = [...document.querySelectorAll('[data-testid="panel"]')].find(p => p.textContent.includes('已删掉的任务'));
    const rows = [...document.querySelectorAll('[data-testid="list-row"]')];
    const named = rows.filter(r => r.textContent.includes('界面验收任务'));
    return {
      panel: !!panel,
      inside: named.filter(r => panel && panel.contains(r)).length,
      outside: named.filter(r => !panel || !panel.contains(r)).length,
    };
  })()`);
  assert.equal(deletedLayout.panel, true, 'the deleted section is shown');
  assert.equal(deletedLayout.inside, 1,
    'the deleted task can be found back: ' + JSON.stringify(deletedLayout));
  assert.equal(deletedLayout.outside, 0,
    'the deleted task left the daily list: ' + JSON.stringify(deletedLayout));
  console.log('STEP deleted section listed');
  await assertNoError(win, 'deleted section listed');
  await capture(win, '65-task-deleted-section', shots, '已删掉的任务');
  // 恢复：回到日常列表。
  await click(win, '恢复这件任务');
  await waitFor(win, `(() => {
    const panel = [...document.querySelectorAll('[data-testid="panel"]')].find(p => p.textContent.includes('已删掉的任务'));
    const rows = [...document.querySelectorAll('[data-testid="list-row"]')];
    const named = rows.filter(r => r.textContent.includes('界面验收任务'));
    return named.filter(r => !panel || !panel.contains(r)).length === 1;
  })()`, 'task restored');
  console.log('STEP task restored');
  await assertNoError(win, 'task restored');
  // 回到那条任务的详情（后面的步骤接着走）。
  await rowAction(win, '结论验证任务', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '结论验证任务' && document.body.textContent.includes('已有人给出结论')",
    'customer task detail again');
  console.log('STEP customer task detail again');
  await assertNoError(win, 'customer task detail again');

  await click(win, '按新要求重做');
  await waitFor(win, "document.body.textContent.includes('按新要求重做的请求') && document.body.textContent.includes('已请求推进，等有权的人放行')", 'redo requested');
  console.log('STEP redo requested');
  await assertNoError(win, 'redo requested');
  assert.match(await win.webContents.executeJavaScript("document.body.textContent"), /版本 1/);
  // 页首：提出重做请求之后，任务版本仍然是 1（请求本身不产生新版本）。
  await capture(win, '38-redo-requested-version', shots);
  // 面板：请求已经提出，等有权的人放行。
  await capture(win, '39-redo-requested', shots, '按新要求重做的请求');

  // -- 再放行：这才产生新版本（新要求里带上了人的结论）--------------------------
  await switchIdentity(win);
  await login(win, 'smoke', 'one-agent-ui-smoke-approver');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'approver back');
  console.log('STEP approver back');
  await assertNoError(win, 'approver back');
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '我的任务' && document.body.textContent.includes('结论验证任务')", 'approver tasks again');
  console.log('STEP approver tasks again');
  await assertNoError(win, 'approver tasks again');
  await rowAction(win, '结论验证任务', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '结论验证任务' && document.body.textContent.includes('按新要求重做的请求')", 'approver redo detail');
  console.log('STEP approver redo detail');
  await assertNoError(win, 'approver redo detail');
  await fill(win, '放行依据', '按人的结论重做');
  await click(win, '放行这次推进');
  await waitFor(win, "document.body.textContent.includes('放行留档') && document.body.textContent.includes('版本 2')", 'redo released');
  console.log('STEP redo released');
  await assertNoError(win, 'redo released');
  // 页首：放行之后才产生版本 2，新要求里带上了人的结论。
  await capture(win, '40-redo-released-version', shots);
  // 面板：这次放行留了档（谁、何时、依据）。
  await capture(win, '41-approver-redo-released', shots, '放行留档');

  // -- 人批准留档：发布与撤回都要人批准并留档 ------------------------------------
  await nav(win, '知识');
  await waitFor(win, "document.querySelector('h1')?.textContent === '知识与经验' && document.body.textContent.includes('验收任务先看差异再写回')", 'approver knowledge list');
  console.log('STEP approver knowledge list');
  await assertNoError(win, 'approver knowledge list');
  await rowAction(win, '验收任务先看差异再写回', '详情');
  await waitFor(win, "document.querySelector('h1')?.textContent === '验收任务先看差异再写回' && document.body.textContent.includes('批准发布')", 'approver knowledge detail');
  console.log('STEP approver knowledge detail');
  await assertNoError(win, 'approver knowledge detail');
  await capture(win, '42-approver-publish-review', shots);
  await fill(win, '批准依据', '本轮复核通过，人已确认');
  await fill(win, '发布/撤回原因', '在另一任务上验证通过，批准发布');
  await click(win, '批准发布');
  await waitFor(win, "[role=\"dialog\"] && document.body.textContent.includes('批准发布')", 'publish confirm');
  await clickWithin(win, '[role="dialog"]', '批准发布');
  await waitFor(win, "document.body.textContent.includes('已发布') && document.body.textContent.includes('人批准留档') && document.body.textContent.includes('smoke-admin')", 'published with approval record');
  console.log('STEP published with approval record');
  await assertNoError(win, 'published with approval record');
  await capture(win, '43-knowledge-published', shots, '人批准留档');
  await fill(win, '批准依据', '发现反例，人已确认');
  await fill(win, '发布/撤回原因', '反例已确认，撤回该条经验');
  await click(win, '撤回经验');
  await waitFor(win, "[role=\"dialog\"] && document.body.textContent.includes('撤回经验')", 'revoke knowledge confirm');
  await clickWithin(win, '[role="dialog"]', '撤回经验');
  await waitFor(win, "document.body.textContent.includes('已撤回') && document.body.textContent.includes('人批准留档')", 'revoked with approval record');
  console.log('STEP revoked with approval record');
  await assertNoError(win, 'revoked with approval record');
  assert.match(await win.webContents.executeJavaScript("document.body.textContent"), /不能再发布或撤回/);
  await capture(win, '44-knowledge-revoked', shots, '人批准留档');

  // -- 提问窗口是**卡片式**的（契约 v31 第 31.2 条）：计数、正文、单选列表、
  //    自己写答案的输入框、「忽略」 ------------------------------------------------
  await nav(win, '项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'approver project list for questions');
  await rowAction(win, '待批验收项目', '进入项目');
  await waitFor(win, "[...document.querySelectorAll('[data-testid=\"conversation-item\"]')].some(b => b.textContent === '提问会话')",
    'question conversation listed');
  await win.webContents.executeJavaScript(`(() => {
    [...document.querySelectorAll('[data-testid="conversation-item"]')].find(b => b.textContent === '提问会话').click();
  })()`);
  await waitFor(win, "!!document.querySelector('[data-testid=\"question-card\"]')", 'question card');
  // 计数口径：「N / M 个问题」——两个问句就是两个问题。
  assert.match(await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"question-counter\"]')?.textContent || ''"),
    /^1 \/ 2 个问题$/, 'question card shows N / M 个问题');
  // 正文摆出来了，「Select one answer」摆在正文下面。
  const questionShape = await win.webContents.executeJavaScript(`(() => {
    const card = document.querySelector('[data-testid="question-card"]');
    if (!card) return 'no-card';
    const text = card.querySelector('[data-testid="question-text"]')?.textContent || '';
    const options = card.querySelectorAll('[data-testid="question-options"] button').length;
    const own = !!card.querySelector('[data-testid="question-own-answer"]');
    const ignore = !!card.querySelector('[data-testid="question-ignore"]');
    const select = card.textContent.includes('Select one answer');
    return {text, options, own, ignore, select};
  })()`);
  assert.match(questionShape.text, /时间范围/, 'question text is shown');
  assert.ok(questionShape.options >= 2, 'question card offers a single-choice list');
  assert.equal(questionShape.own, true, 'question card has a type-your-own field');
  assert.equal(questionShape.ignore, true, 'question card has an ignore entry');
  assert.equal(questionShape.select, true, 'question card labels the choice list');
  // 卡片要**真的在窗口里看得见**：DOM 里有还不够——
  // 界面摆在框里、却被挤出可视区的那种，DOM 断言一样会通过。
  const cardVisible = await win.webContents.executeJavaScript(`(() => {
    const card = document.querySelector('[data-testid="question-card"]');
    if (!card) return {ok: false, why: 'no-card'};
    const r = card.getBoundingClientRect();
    return {
      ok: r.width > 100 && r.height > 40 && r.top >= 0 && r.left >= 0
        && r.bottom <= window.innerHeight + 1 && r.right <= window.innerWidth + 1,
      rect: {top: Math.round(r.top), left: Math.round(r.left), w: Math.round(r.width), h: Math.round(r.height)},
      win: {w: window.innerWidth, h: window.innerHeight},
    };
  })()`);
  assert.equal(cardVisible.ok, true,
    'the question card is really on screen: ' + JSON.stringify(cardVisible));
  // 让新画出来的那一块真的落到屏幕上再抓图（后台窗口的渲染会被节流）。
  await new Promise(resolve => setTimeout(resolve, 1200));
  const questionShot = await capture(win, '53-question-card', shots, 'Select one answer');
  // 证据图里那一块**真的有内容**（不只是 DOM 里有）。
  const cardRect = {left: cardVisible.rect.left, top: cardVisible.rect.top,
    width: cardVisible.rect.w, height: cardVisible.rect.h};
  const shotWidth = require('electron').nativeImage.createFromBuffer(questionShot).getSize().width;
  const cssWidth = await win.webContents.executeJavaScript('window.innerWidth');
  const shotScale = shotWidth / cssWidth;
  const cardInk = inkIn(questionShot, cardRect, shotScale);
  assert.ok(cardInk.ink > cardInk.area * 0.01,
    'the question card is really painted on the screen: ' + JSON.stringify(cardInk));
  // 答完第一题接着看下一题（两题都答完才一次性把答案发给后台）。
  await win.webContents.executeJavaScript(`(() => {
    const card = document.querySelector('[data-testid="question-card"]');
    const option = card.querySelector('[data-testid^="question-option-"]');
    if (!option) throw new Error('question option not found');
    option.click();
  })()`);
  await waitFor(win, "/^2 \\/ 2 个问题$/.test(document.querySelector('[data-testid=\"question-counter\"]')?.textContent || '')",
    'question card moved to the second question');
  console.log('STEP question card');
  await assertNoError(win, 'question card');
  await capture(win, '54-question-card-second', shots, 'Select one answer');

  // -- 可批入口：会话停在待批上时，界面给出可批卡片；批完这条就没了 ---------------
  await nav(win, '项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'approver project list');
  await rowAction(win, '待批验收项目', '进入项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '待批验收项目'", 'approval project home');
  console.log('STEP approval project');
  await assertNoError(win, 'approval project');
  // 会话列表在项目页上（契约 v26 第 26.4 节）：待批会话在这里点进去。
  await waitFor(win, "[...document.querySelectorAll('[data-testid=\"conversation-item\"]')].some(b => b.textContent === '待批会话')",
    'approval conversation listed');
  await win.webContents.executeJavaScript(`(() => {
    [...document.querySelectorAll('[data-testid="conversation-item"]')].find(b => b.textContent === '待批会话').click();
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"approval-card\"]')"
    + " && document.body.textContent.includes('这一步等你批')", 'approval card');
  console.log('STEP approval card');
  await assertNoError(win, 'approval card');
  // 上下文水位线（契约 v39 第三十九节）：会话窗口顶上那条线——
  // 这一轮装了多少上下文、离压缩还有多远。
  await waitFor(win, "!!document.querySelector('[data-testid=\"context-meter\"]')", 'context meter');
  const contextMeter = await win.webContents.executeJavaScript(`(() => {
    const meter = document.querySelector('[data-testid="context-meter"]');
    if (!meter) return null;
    return {
      percent: meter.querySelector('[data-testid="context-percent"]')?.textContent || '',
      text: meter.textContent || '',
      title: meter.getAttribute('title') || '',
    };
  })()`);
  assert.ok(/[0-9]+%/.test(contextMeter.percent),
    'the context gauge shows a percentage: ' + contextMeter.percent);
  assert.ok(contextMeter.title.includes('离软线'),
    'the gauge explains how far the soft line is: ' + contextMeter.title);
  assert.ok(contextMeter.title.includes('离硬线'),
    'the gauge explains how far the hard line is: ' + contextMeter.title);
  console.log('STEP context meter');
  await assertNoError(win, 'context meter');
  await capture(win, '55-context-meter', shots, '上下文');
  // 消息的样子（契约 v30 第 30.3 节）：用户说的话右对齐、浅底；Agent 的话不加底色。
  const messageLook = await win.webContents.executeJavaScript(`(() => {
    const user = document.querySelector('[data-testid="message"][data-role="user"]');
    const agent = document.querySelector('[data-testid="message"][data-role="agent"]');
    if (!user || !agent) return 'missing';
    const ub = getComputedStyle(user).backgroundColor;
    const ab = getComputedStyle(agent).backgroundColor;
    const transparent = value => value === 'rgba(0, 0, 0, 0)' || value === 'transparent';
    return {userTinted: !transparent(ub), agentPlain: transparent(ab),
            userRight: user.getBoundingClientRect().left > agent.getBoundingClientRect().left};
  })()`);
  assert.equal(messageLook.userTinted, true, 'the user message has a light background');
  assert.equal(messageLook.agentPlain, true, 'the agent message has no background');
  assert.equal(messageLook.userRight, true, 'the user message is right-aligned');
  console.log('STEP message look');
  await assertNoError(win, 'message look');
  // 待批要给**可点的选项**（契约 v25 第 25.1 节）：后台派生，界面照着摆。
  await waitFor(win, "document.querySelectorAll('[data-testid=\"approval-options\"] button').length >= 2",
    'approval options');
  // 审批卡片弹在**输入框正上方**（紧挨输入框上沿），不放回消息流里（第 25.2 节）。
  const approvalAbove = await win.webContents.executeJavaScript(`(() => {
    const card = document.querySelector('[data-testid="approval-card"]');
    const box = document.querySelector('textarea');
    if (!card || !box) return false;
    const a = card.getBoundingClientRect();
    const b = box.getBoundingClientRect();
    return b.top >= a.bottom - 2 && (b.top - a.bottom) < 80;
  })()`);
  assert.equal(approvalAbove, true, 'approval card sits right above the input box');
  // 「记住」要看得懂（契约 v34 第 34.1 条）：卡片写明这是哪一类、
  // 「以后这一类都不用再问我」那一项排在最前、卡片上说清「记住只对这一类生效」。
  const approvalScope = await win.webContents.executeJavaScript(`(() => {
    const card = document.querySelector('[data-testid="approval-card"]');
    if (!card) return null;
    const buttons = [...card.querySelectorAll('[data-testid^="approval-option-"]')];
    const first = buttons[0];
    return {
      category: card.querySelector('[data-testid="approval-category"]')?.textContent || '',
      firstOption: first ? first.getAttribute('data-testid') : '',
      firstLabel: first ? first.textContent : '',
      scope: card.textContent.includes('记住只对这一类生效'),
      tag: !!card.querySelector('[data-testid="approval-remember-tag"]'),
    };
  })()`);
  assert.ok(approvalScope.category.includes('这一类'),
    'the approval card says which category this is: ' + approvalScope.category);
  assert.equal(approvalScope.firstOption, 'approval-option-allow_remember',
    'the "never ask again for this kind" option comes first');
  assert.ok(approvalScope.firstLabel.includes('都不用再问我'),
    'the first option says the category will not be asked again: ' + approvalScope.firstLabel);
  assert.equal(approvalScope.scope, true,
    'the card says remembering only applies to this category');
  assert.equal(approvalScope.tag, true, 'the first option is marked as "never ask again"');
  console.log('STEP approval options');
  await assertNoError(win, 'approval options');
  await capture(win, '49-approval-card', shots, '这一步等你批');
  // 「Agent 做了什么」：默认收起，展开才看（第 25.3 节）。
  await waitFor(win, "!!document.querySelector('[data-testid=\"process-block\"]')"
    + " && !document.querySelector('[data-testid=\"process-detail\"]')", 'process block collapsed');
  await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"process-toggle\"]').click()");
  // 第一级：一**条一条**的条目（思考 1 秒、Shell 0.4 秒……），条目上带用时
  // （契约 v34 第 34.2 条第 1 款）。
  await waitFor(win, "!!document.querySelector('[data-testid=\"process-detail\"]')"
    + " && document.querySelector('[data-testid=\"process-detail\"]').textContent.includes('联网取数')",
    'process block expanded');
  const processEntries = await win.webContents.executeJavaScript(`(() => {
    const rows = [...document.querySelectorAll('[data-testid="process-entry"]')];
    return rows.map(row => ({
      label: row.querySelector('.font-medium')?.textContent || '',
      elapsed: row.querySelector('[data-testid="process-entry-elapsed"]')?.textContent || '',
      body: !!row.querySelector('[data-testid="process-entry-body"]'),
    }));
  })()`);
  assert.ok(processEntries.length >= 1, 'the process detail lists one entry per action');
  assert.ok(processEntries.some(row => row.label.includes('联网取数')),
    'the tool call shows up as one entry: ' + JSON.stringify(processEntries));
  console.log('STEP process block');
  await assertNoError(win, 'process block');
  await capture(win, '49b-process-block', shots, '联网取数');
  // 第二级：点某一条才展开那一条的内容；内容区**固定高度、内部滚动**，
  // 滚动条**很淡**（契约 v66 第六十六节——改写 v34 第 34.2 条第 5 款
  // 「右侧不出滚动条」：主人 2026-12-20 说「点击展开看不到全貌，可以出滚动条，
  // 滚动条样式要很淡，类似于会话窗口的样式，不要打扰用户」）。
  await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"process-entry-toggle\"]').click()");
  await waitFor(win, "!!document.querySelector('[data-testid=\"process-entry-body\"]')",
    'process entry expanded');
  const processBody = await win.webContents.executeJavaScript(`(() => {
    const body = document.querySelector('[data-testid="process-entry-body"]');
    if (!body) return null;
    const style = getComputedStyle(body);
    const detail = document.querySelector('[data-testid="process-detail"]');
    return {
      scrolls: style.overflowY === 'auto' || style.overflowY === 'scroll',
      capped: body.scrollHeight > body.clientHeight || style.maxHeight !== 'none',
      scrollbar: style.scrollbarWidth,
      faint: body.classList.contains('faint-scrollbar'),
      detailFaint: !!detail && detail.classList.contains('faint-scrollbar'),
      detailCapped: !!detail && getComputedStyle(detail).maxHeight !== 'none',
      barWidth: body.offsetWidth - body.clientWidth,
      text: body.textContent || '',
    };
  })()`);
  assert.equal(processBody.scrolls, true, 'the expanded content scrolls on its own');
  assert.equal(processBody.faint, true, 'the expanded content uses the faint scrollbar style');
  assert.equal(processBody.detailFaint, true, 'the whole process list uses the faint scrollbar style');
  assert.equal(processBody.detailCapped, true,
    'the whole process list is height-capped so it cannot squeeze the message window');
  assert.notEqual(processBody.scrollbar, 'none',
    'the expanded content shows a scrollbar on the right now (v66 rewrote v34)');
  assert.ok(processBody.barWidth <= 8,
    'the scrollbar is thin (got ' + processBody.barWidth + 'px)');
  assert.ok(processBody.text.includes('open-meteo'), 'the expanded content shows what was called: '
    + processBody.text);
  await capture(win, '49b2-process-entry', shots, 'open-meteo');
  console.log('STEP process entry');
  // 思考与工具调用排在**最终答复之前**（契约 v28 第 28.1 节）：
  // 读答复的人是顺着"想了什么 → 做了什么 → 说了什么"读的。
  const processBeforeAnswer = await win.webContents.executeJavaScript(`(() => {
    const messages = [...document.querySelectorAll('[data-testid="message"][data-role="agent"]')];
    for (const message of messages) {
      const process = message.querySelector('[data-testid="process-block"]');
      const body = message.querySelector('[data-testid="message-body"]');
      if (!process || !body) continue;
      if (!(process.compareDocumentPosition(body) & Node.DOCUMENT_POSITION_FOLLOWING)) return false;
    }
    return true;
  })()`);
  assert.equal(processBeforeAnswer, true, 'thinking and tool calls come before the final answer');
  console.log('STEP process before answer');
  await assertNoError(win, 'process before answer');
  // 往上翻时，贴着输入框上方浮出一枚往下的箭头；点一下回到最新消息
  // （OpenCode 的做法，契约 v28 第 28.2 节）。
  await win.webContents.executeJavaScript(`(() => {
    const box = document.querySelector('[data-testid="messages"]');
    const inner = box.firstElementChild;
    inner.style.minHeight = (box.clientHeight + 1200) + 'px';
    box.scrollTop = 0;
    box.dispatchEvent(new Event('scroll', {bubbles: true}));
  })()`);
  await waitFor(win, "!!document.querySelector('[data-testid=\"jump-to-latest\"]')", 'jump to latest button');
  await capture(win, '49g-jump-to-latest', shots);
  await pointerClick(win, '[data-testid="jump-to-latest"]');
  await waitFor(win, "(() => { const box = document.querySelector('[data-testid=\"messages\"]');"
    + " return box.scrollHeight - box.scrollTop - box.clientHeight < 80; })()", 'back to the latest message');
  // 收尾：把造出来的长内容撤掉，别影响后面的截图。
  await win.webContents.executeJavaScript(`(() => {
    const box = document.querySelector('[data-testid="messages"]');
    box.firstElementChild.style.minHeight = '';
    box.scrollTop = box.scrollHeight;
  })()`);
  console.log('STEP jump to latest');
  await assertNoError(win, 'jump to latest');
  await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"process-toggle\"]').click()");
  // 模型回复按 Markdown 排版：粗体与表格要看得见，不能把 `**` 和 `|` 原样摆出来。
  await waitFor(win, "document.querySelector('[data-testid=\"message\"][data-role=\"agent\"] [data-testid=\"message-body\"] strong')"
    + " && document.querySelector('[data-testid=\"message\"][data-role=\"agent\"] [data-testid=\"message-body\"] table.mdtable')", 'markdown rendered');
  const agentText = await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"message\"][data-role=\"agent\"] [data-testid=\"message-body\"]')?.textContent || ''");
  assert.doesNotMatch(agentText, /\*\*|\| ---/, 'markdown marks are not shown raw');
  console.log('STEP markdown rendered');
  await assertNoError(win, 'markdown rendered');
  // Plan 模式下它在等你批：界面给一句"切到 Build 模式继续"
  // （契约 v29 第 29.1 节——Plan 模式手里没有写文件的工具）。
  await win.webContents.executeJavaScript(`(() => {
    const el = document.querySelector('[data-testid="mode-indicator"]');
    if (el && !el.textContent.includes('Plan')) el.click();
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"mode-indicator\"]')?.textContent.includes('Plan')", 'plan mode');
  await waitFor(win, "!!document.querySelector('[data-testid=\"switch-to-build\"]')", 'switch to build hint');
  await capture(win, '49i-plan-write-hint', shots, '切到 Build 模式继续');
  await pointerClick(win, '[data-testid="switch-to-build"]');
  await waitFor(win, "document.querySelector('[data-testid=\"mode-indicator\"]')?.textContent.includes('Build')", 'back to build mode');
  console.log('STEP plan write hint');
  await assertNoError(win, 'plan write hint');
  // 批一次：结论给回去，后台从断点接着跑，卡片随之消失。
  // 点「允许这一次」那一项（选项键与文案都由后台定，界面不臆造）——
  // 这一轮不写"以后不问"，免得影响后面几屏。
  await win.webContents.executeJavaScript(`(() => {
    const card = document.querySelector('[data-testid="approval-card"]');
    if (!card) throw new Error('approval card not found');
    const option = card.querySelector('[data-testid="approval-option-allow_once"]')
      || card.querySelector('[data-testid^="approval-option-"]');
    if (!option) throw new Error('approval option button not found');
    option.click();
  })()`);
  await waitFor(win, "!document.querySelector('[data-testid=\"approval-card\"]')", 'approval decided');
  console.log('STEP approval decided');
  await assertNoError(win, 'approval decided');
  await capture(win, '50-approval-decided', shots);
  // -- 落盘文档与公开网址：点一下，右侧面板里直接看内容（契约 v29 第 29.3 节）------------
  await win.webContents.executeJavaScript(`(() => {
    const select = document.querySelector('[data-testid="conversation-switcher"]');
    const option = [...select.options].find(o => o.textContent === '预览会话');
    if (!option) throw new Error('switcher option not found: 预览会话');
    select.value = option.value;
    select.dispatchEvent(new Event('change', {bubbles: true}));
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"breadcrumb-name\"]')?.textContent === '预览会话'", 'preview conversation');
  // 落盘路径 → 面板里看到那份文件的内容。
  // （切会话后正文是异步取回来的：等它真的到了再点，别抢。）
  await waitFor(win, "!!document.querySelector('[data-testid=\"message-body\"] a[data-preview-path]')", 'preview path link');
  await pointerClick(win, '[data-testid="message-body"] a[data-preview-path]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"preview-pane\"]')"
    + " && (document.querySelector('[data-testid=\"preview-content\"]')?.textContent || '').includes('本轮已完成核对')", 'file preview');
  console.log('STEP file preview');
  await assertNoError(win, 'file preview');
  await capture(win, '49h-preview-file', shots, '验收报告');
  // 公开网址 → 面板里看到网页正文（取不到时也要说清原因，不装没看见）。
  await pointerClick(win, '[data-testid="message-body"] a[data-preview-url]');
  // 公开网址默认用**内置浏览器**打开（契约 v30 第 30.5 节）：
  // 面板里要么是真网页（内置浏览器那一格），要么明说为什么开不了。
  await waitFor(win, "!!document.querySelector('[data-testid=\"preview-pane\"]')"
    + " && (!!document.querySelector('[data-testid=\"preview-browser-wrap\"]')"
    + " || !!document.querySelector('[data-testid=\"preview-error\"]'))", 'url preview');
  console.log('STEP url preview');
  await assertNoError(win, 'url preview');
  await capture(win, '49j-preview-url', shots);
  // 「只看文字」那一页签还在：纯文字那一版没被去掉，只是换了个页签。
  await pointerClick(win, '[data-testid="preview-mode"]');
  await waitFor(win, "document.querySelector('[data-testid=\"preview-mode\"]')?.textContent === '用网页打开'",
    'preview switched to text');
  await waitFor(win, "((document.querySelector('[data-testid=\"preview-content\"]')?.textContent || '').length > 0"
    + " || !!document.querySelector('[data-testid=\"preview-error\"]'))", 'preview text mode');
  await capture(win, '49k-preview-url-text', shots);
  // 面板能同时开多个窗口（契约 v33 第 33.4 条）：路径一格、网址一格，互不顶掉。
  // 第九轮起（契约 v37 第 37.1 条）：几格窗口排成**一排页签**，下面只显示当前那一格。
  await waitFor(win, "document.querySelectorAll('[data-testid=\"preview-tab\"]').length >= 2"
    + " && document.querySelectorAll('[data-testid=\"preview-content-area\"]').length === 1",
    'two preview tabs');
  console.log('STEP preview windows');
  await assertNoError(win, 'preview windows');
  // 点**另一个页签**：下面显示的内容跟着换（从网址那一格换回文件那一格）。
  // 右栏里可能还留着先前开的那几格（会话文件等），所以按**种类**点，不按位置点。
  const switchedTitle = await win.webContents.executeJavaScript(`(() => {
    const tab = document.querySelector('[data-testid="preview-tab"][data-kind="file"]');
    if (!tab) throw new Error('file preview tab not found');
    tab.click();
    return tab.textContent.trim();
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"preview-tab\"][data-active=\"true\"]')?.textContent.trim() === "
    + JSON.stringify(switchedTitle), 'preview tab switched');
  console.log('STEP preview tab switched');
  await assertNoError(win, 'preview tab switched');
  await capture(win, '49l-preview-two-windows', shots);
  // 再切回网址那一格：内容再换一次（两格都还在，互不顶掉）。
  await win.webContents.executeJavaScript(`(() => {
    const tab = document.querySelector('[data-testid="preview-tab"][data-kind="url"]');
    if (!tab) throw new Error('url preview tab not found');
    tab.click();
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"preview-tab\"][data-active=\"true\"]')?.textContent.trim() !== "
    + JSON.stringify(switchedTitle), 'preview tab switched back');
  console.log('STEP preview tab switched back');
  await assertNoError(win, 'preview tab switched back');
  await capture(win, '49n-preview-tabs', shots);
  // 面板宽度**按窗口宽度自动算**（契约 v64 第六十三节，照 OpenCode）：
  // 聊天区保底 600，右侧吃剩下的，最小 320。
  const wide = await win.webContents.executeJavaScript(
    "Number(document.querySelector('[data-testid=\"preview-pane\"]')?.dataset.previewWidth || 0)");
  const chatWidth = await win.webContents.executeJavaScript(
    "Math.round(document.querySelector('[data-testid=\"content\"]')?.getBoundingClientRect().width || 0)");
  assert.ok(wide >= 320, 'the side panel is at least 320 wide, got: ' + wide);
  assert.ok(chatWidth >= 600,
    'the chat window is not squeezed by the side panel: ' + chatWidth);
  // **拖左边框能调宽度**：拖完宽度跟着变（把左边框往右拖 100 像素 → 面板窄 100；
  // 面板最窄 320，拖过头也不会更窄）。
  const before = wide;
  await win.webContents.executeJavaScript(`(() => {
    const handle = document.querySelector('[data-testid="preview-resize"]');
    if (!handle) throw new Error('resize handle not found');
    const rect = handle.getBoundingClientRect();
    const x = rect.left + 2;
    const y = rect.top + 120;
    handle.dispatchEvent(new MouseEvent('mousedown', {bubbles: true, clientX: x, clientY: y}));
    window.dispatchEvent(new MouseEvent('mousemove', {bubbles: true, clientX: x + 100, clientY: y}));
    window.dispatchEvent(new MouseEvent('mouseup', {bubbles: true, clientX: x + 100, clientY: y}));
  })()`);
  await waitFor(win, `Number(document.querySelector('[data-testid="preview-pane"]')?.dataset.previewWidth || 0) <= `
    + String(before - 80), 'preview width dragged');
  // 拖出来的宽度是**记住**的（契约 v37 第 37.2 条第 3 款）：但这是本机偏好，
  // 验收跑完把它清掉，下一轮仍然走「按窗口宽度自动算」。
  await win.webContents.executeJavaScript(
    "window.localStorage.removeItem('workbench.previewWidth'); true");
  console.log('STEP preview width dragged');
  await assertNoError(win, 'preview width dragged');
  await capture(win, '49o-preview-resized', shots);
  // 面板是"收起／展开"，不是"关闭"：收起后留一条窄边，图标变成"展开"，页签都还在。
  await pointerClick(win, '[data-testid="preview-collapse"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"preview-expand\"]')"
    + " && !document.querySelector('[data-testid=\"preview-pane\"]')", 'preview collapsed');
  await pointerClick(win, '[data-testid="preview-expand"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"preview-pane\"]')"
    + " && document.querySelectorAll('[data-testid=\"preview-tab\"]').length >= 2", 'preview expanded');
  console.log('STEP preview collapse and expand');
  await assertNoError(win, 'preview collapse and expand');
  await capture(win, '49m-preview-expanded', shots);
  // 每一格自己关（页签上的 ×）：关掉一格，另一格照旧开着；全关掉面板才收走。
  const tabsBefore = await win.webContents.executeJavaScript(
    "document.querySelectorAll('[data-testid=\"preview-tab\"]').length");
  await pointerClick(win, '[data-testid="preview-tab-close"]');
  await waitFor(win, "document.querySelectorAll('[data-testid=\"preview-tab\"]').length === "
    + String(tabsBefore - 1), 'one preview window closed');
  await win.webContents.executeJavaScript(`(async () => {
    for (let i = 0; i < 12; i += 1) {
      const closes = [...document.querySelectorAll('[data-testid="preview-tab-close"]')];
      if (!closes.length) break;
      closes[closes.length - 1].click();
      await new Promise(r => setTimeout(r, 150));
    }
    return true;
  })()`);
  await waitFor(win, "!document.querySelector('[data-testid=\"preview-pane\"]')", 'preview closed');

  // -- 「正在做什么」实时显示（契约 v26 第 26.1 节）：默认收起，点开才看 ---------
  await nav(win, '项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'approver project list for live');
  await rowAction(win, '待批验收项目', '进入项目');
  await waitFor(win, "[...document.querySelectorAll('[data-testid=\"conversation-item\"]')].some(b => b.textContent === '进行中会话')",
    'running conversation listed');
  await win.webContents.executeJavaScript(`(() => {
    [...document.querySelectorAll('[data-testid="conversation-item"]')].find(b => b.textContent === '进行中会话').click();
  })()`);
  await waitFor(win, "!!document.querySelector('[data-testid=\"live-process-block\"]')", 'live process block');
  // 默认收起：主人不点就看不到细节（与"做了什么"同一口径）。
  assert.equal(await win.webContents.executeJavaScript(
    "!!document.querySelector('[data-testid=\"live-process-block\"] [data-testid=\"process-detail\"]')"), false,
    'live process block is collapsed by default');
  await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"live-process-toggle\"]').click()");
  await waitFor(win, "document.querySelector('[data-testid=\"live-process-block\"] [data-testid=\"process-detail\"]')"
    + "?.textContent.includes('读文件')", 'live process block expanded');
  console.log('STEP live process block');
  await assertNoError(win, 'live process block');
  await capture(win, '51-live-process-block', shots);

  // -- 会话文件树（契约 v40 第四十节）：带"人批准"权限的主体**看得见"读过"** ------
  // 客户那一侧已经验过：客户拿不到"读过"（那是过程明细）。
  // 这一侧验的是：有权的人看得见，并且目录能展开、点文件能开右侧预览。
  await nav(win, '项目');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目'", 'approver project list for files');
  await rowAction(win, '带目录项目', '进入项目');
  await waitFor(win, "[...document.querySelectorAll('[data-testid=\"conversation-item\"]')]"
    + ".some(b => b.textContent === '文件会话')", 'file conversation listed for approver');
  await win.webContents.executeJavaScript(`(() => {
    [...document.querySelectorAll('[data-testid="conversation-item"]')].find(b => b.textContent === '文件会话').click();
  })()`);
  // 先等**这条会话真的切过去了**：上一条会话（进行中会话）也有文件树，
  // 不等就会把上一条的文件当成这一条的。
  await waitFor(win, "document.querySelector('[data-testid=\"breadcrumb-name\"]')?.textContent === '文件会话'",
    'file conversation opened');
  // 文件树是**右侧面板里的一个页签**（契约 v64 第六十三节）。
  await waitFor(win, "!!document.querySelector('[data-testid=\"drawer-files-entry\"]')", 'drawer entry for approver');
  await realClick(win, '[data-testid="drawer-files-entry"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"session-files-pane\"]')", 'session files pane for approver');
  await waitFor(win, "!!document.querySelector('[data-testid=\"conversation-files-tree\"]')", 'file tree shown for approver');
  const approverFiles = await win.webContents.executeJavaScript(`(() => {
    const rows = [...document.querySelectorAll('[data-testid="conversation-file"]')];
    return rows.map(r => ({path: r.dataset.path || '', roles: r.dataset.roles || '', text: r.textContent || ''}));
  })()`);
  assert.ok(approverFiles.some(f => f.path === '子目录/明细.md' && f.roles.includes('读过')),
    'the approver sees which files were read: ' + JSON.stringify(approverFiles));
  assert.ok(approverFiles.some(f => f.path === '临时草稿.md' && f.text.includes('已删除')),
    'a deleted file is still listed and marked: ' + JSON.stringify(approverFiles));
  // 目录能展开：文件树是**树**，不是一个平铺的清单。
  await waitFor(win, "!!document.querySelector('[data-testid=\"conversation-file-dir\"]')", 'file tree has a directory node');
  console.log('STEP conversation file tree (approver)');
  await assertNoError(win, 'conversation file tree (approver)');
  await capture(win, '57-conversation-files-approver', shots, '本次会话的文件');
  // 点文件 → **同一页里右边看内容**（左树右内容，契约 v64 第六十三节）。
  await realClick(win, '[data-testid="conversation-file"][data-path="核对结论.md"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"session-files-content\"]')"
    + " && (document.querySelector('[data-testid=\"session-files-content\"]')?.textContent || '').includes('逐项核对')",
    'clicking a file shows it on the right side');
  console.log('STEP conversation file opens preview');
  await assertNoError(win, 'conversation file opens preview');
  await capture(win, '58-conversation-file-preview', shots, '核对结论');

  // -- 改文件前给 diff 预览（契约 v41 第四十一节）：点头之前先看见要改什么 ----------
  // 这条会话停在"要改一个文件"上：待批卡片上要直接摆差异——
  // 改哪个文件、删掉的旧行、加上的新行，加了几行删了几行。
  await win.webContents.executeJavaScript(`(() => {
    const select = document.querySelector('[data-testid="conversation-switcher"]');
    const option = [...select.options].find(o => o.textContent === '待批改文件会话');
    if (!option) throw new Error('switcher option not found: 待批改文件会话');
    select.value = option.value;
    select.dispatchEvent(new Event('change', {bubbles: true}));
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"breadcrumb-name\"]')?.textContent === '待批改文件会话'",
    'write diff conversation opened');
  await waitFor(win, "!!document.querySelector('[data-testid=\"approval-diff\"]')", 'approval diff shown');
  const diffView = await win.webContents.executeJavaScript(`(() => {
    const box = document.querySelector('[data-testid="approval-diff"]');
    if (!box) return null;
    return {
      path: box.querySelector('[data-testid="approval-diff-path"]')?.textContent || '',
      kind: box.querySelector('[data-testid="approval-diff-kind"]')?.textContent || '',
      count: box.querySelector('[data-testid="approval-diff-count"]')?.textContent || '',
      body: box.querySelector('[data-testid="approval-diff-body"]')?.textContent || '',
    };
  })()`);
  assert.ok(diffView.path.includes('核对报告.md'),
    'the diff says which file is about to change: ' + diffView.path);
  assert.ok(diffView.kind.includes('修改'),
    'the diff says it is a modification: ' + diffView.kind);
  assert.ok(diffView.body.includes('-原始内容：清单还差两项没核。'),
    'the diff shows the line that goes away: ' + diffView.body);
  assert.ok(diffView.body.includes('+核对完成：清单两项已补齐，并附上逐条记录。'),
    'the diff shows the line that comes in: ' + diffView.body);
  assert.ok(diffView.count.includes('新增 1 行') && diffView.count.includes('删除 1 行'),
    'the diff counts the changed lines: ' + diffView.count);
  console.log('STEP approval diff');
  await assertNoError(win, 'approval diff');
  await capture(win, '59-approval-diff', shots, '核对报告.md');

  // -- 待办清单与子任务可见（契约 v42 第四十二节）：主人看得见它列的清单、派出去的活 ----
  // 这条会话里，Agent 自己列了三条待办（三种状态各一条）、派出去一个子任务。
  // 清单与子任务都要**看得见**——不是只有一串正文。
  await win.webContents.executeJavaScript(`(() => {
    const select = document.querySelector('[data-testid="conversation-switcher"]');
    const option = [...select.options].find(o => o.textContent === '进度会话');
    if (!option) throw new Error('switcher option not found: 进度会话');
    select.value = option.value;
    select.dispatchEvent(new Event('change', {bubbles: true}));
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"breadcrumb-name\"]')?.textContent === '进度会话'",
    'progress conversation opened');
  // 工作清单（Agent 自己列的待办）搬进右侧抽屉的一格（契约 v62 第 61.3 节）：
  // 点会话名那行右边的「工作清单 N」把它拉出来。
  await waitFor(win, "!!document.querySelector('[data-testid=\"drawer-todos-entry\"]')", 'work list entry');
  await realClick(win, '[data-testid="drawer-todos-entry"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"agent-pane-todos\"]')", 'work list shown');
  const todoView = await win.webContents.executeJavaScript(`(() => {
    const rows = [...document.querySelectorAll('[data-testid="conversation-todo"]')];
    return rows.map(r => ({status: r.dataset.status || '', text: r.textContent || ''}));
  })()`);
  assert.equal(todoView.length, 3, 'the todo list has three entries: ' + JSON.stringify(todoView));
  assert.ok(todoView.some(t => t.status === 'done' && t.text.includes('已完成')),
    'a finished step says so: ' + JSON.stringify(todoView));
  assert.ok(todoView.some(t => t.status === 'doing' && t.text.includes('进行中')),
    'the step in progress says so: ' + JSON.stringify(todoView));
  assert.ok(todoView.some(t => t.status === 'pending' && t.text.includes('待办')),
    'the step still to do says so: ' + JSON.stringify(todoView));
  console.log('STEP conversation todo list');
  await assertNoError(win, 'conversation todo list');
  await capture(win, '60-conversation-todos', shots, 'Agent 的工作清单');
  // 子 Agent 提示搬进**输入框左上角**（契约 v62 第 61.3 节）：
  // 这一轮还有子 Agent 在跑 → 提示在；派了几个、几个在跑都说清楚。
  // 这一轮派了 2 个，其中 1 个**已经收工**（契约 v65 第六十四节）：
  // 收工的那个不许再出现在输入框左上角。
  await waitFor(win, "!!document.querySelector('[data-testid=\"agent-badge-toggle\"]')", 'agent badge');
  const badgeText = await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"agent-badge-toggle\"]')?.textContent || ''");
  assert.ok(badgeText.includes('派出 2 个子 Agent'),
    'the badge says how many sub agents this round: ' + badgeText);
  assert.ok(badgeText.includes('进行中 1'),
    'the badge says how many are still running: ' + badgeText);
  await realClick(win, '[data-testid="agent-badge-toggle"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"agent-badge-item\"]')", 'agent badge list');
  const subView = await win.webContents.executeJavaScript(`(() => {
    const rows = [...document.querySelectorAll('[data-testid="agent-badge-item"]')];
    return rows.map(r => ({status: r.dataset.status || '', text: r.textContent || ''}));
  })()`);
  assert.equal(subView.length, 1, 'only the sub agent still working is listed: ' + JSON.stringify(subView));
  assert.ok(subView[0].text.includes('测试 Agent'),
    'the sub agent says which role took it: ' + JSON.stringify(subView));
  assert.ok(subView[0].text.includes('把回归跑一遍'),
    'the sub agent says what it was for: ' + JSON.stringify(subView));
  assert.ok(subView[0].text.includes('进行中'),
    'the sub agent says how it ended: ' + JSON.stringify(subView));
  // **已完成的子 Agent 不留在输入框左上角**（所有者 2026-12-20）：
  // 同一个回合里那个已经收工的「复核回归结论」不该出现在这块提示里。
  assert.ok(!subView.some(s => s.text.includes('复核回归结论')),
    'the finished sub agent is not left at the top of the input box: ' + JSON.stringify(subView));
  assert.ok(!subView.some(s => s.status === 'done'),
    'no finished sub agent is listed there: ' + JSON.stringify(subView));
  // 点这个子 Agent → **顶部开一个页签**（所有者 2026-12-20：
  // 「点击子Agent 打开窗口，应该打开一个和会话一样的Tab 窗口，
  // 而不是开在右侧侧边栏打开。」）。
  await realClick(win, '[data-testid="agent-badge-item"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"tab\"][data-tab-kind=\"agent\"][data-active=\"true\"]')",
    'sub agent opened as a tab');
  await waitFor(win, "!!document.querySelector('[data-testid=\"agent-tab\"]')", 'sub agent tab view');
  const agentTab = await win.webContents.executeJavaScript(`(() => {
    const tab = document.querySelector('[data-testid="tab"][data-tab-kind="agent"][data-active="true"]');
    const view = document.querySelector('[data-testid="agent-tab"]');
    return {
      title: tab?.querySelector('[data-testid="tab-label"]')?.textContent || '',
      body: view?.textContent || '',
    };
  })()`);
  assert.ok(agentTab.title.includes('把回归跑一遍'),
    'the tab is the sub agent that was clicked: ' + agentTab.title);
  assert.ok(agentTab.body.includes('把回归跑一遍'),
    'the tab shows that sub agent: ' + agentTab.body);
  // **认对子 Agent**：这一轮派的是「把回归跑一遍」，上一轮那个
  // 「把核对那一段改完」不该出现在这里（认错人＝把别的子 Agent 的结果摆出来）。
  assert.ok(!agentTab.body.includes('把核对那一段改完'),
    'the tab does not show another sub agent: ' + agentTab.body);
  console.log('STEP agent badge');
  await assertNoError(win, 'agent badge');
  await capture(win, '61-conversation-subtasks', shots, '把回归跑一遍');

  // -- 这一轮收工了：输入框上方那块提示要收走，结果仍然查得到 ----
  // 所有者 2026-12-20：「派出子Agent，会停留在用户输入框的上方，即便任务已经结束。
  // 用户和One Agent 某次会话结束，子Agent 也已完成任务，就应该不继续停留在输入框上方。」
  await win.webContents.executeJavaScript(`(() => {
    const select = document.querySelector('[data-testid="conversation-switcher"]');
    const option = [...select.options].find(o => o.textContent === '收工了的会话');
    if (!option) throw new Error('switcher option not found: 收工了的会话');
    select.value = option.value;
    select.dispatchEvent(new Event('change', {bubbles: true}));
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"breadcrumb-name\"]')?.textContent === '收工了的会话'",
    'finished conversation opened');
  // 这一轮收工了 → 输入框上方**没有**那块提示。
  await waitFor(win, "!document.querySelector('[data-testid=\"agent-badge\"]')", 'agent badge gone after the round ended');
  // 但子 Agent 的结果还在：**左栏**里当前会话下面缩进挂着它们（契约 v64 第六十三节，
  // 照 OpenCode：子 Agent 是父会话的子项），点得开。
  await waitFor(win, "!!document.querySelector('[data-testid=\"sidebar-agent-row\"]')", 'sub agent row in the sidebar');
  // 左栏的会话清单要**看得见**（不是塞在 DOM 里却没占地方）。
  const sidebarVisible = await win.webContents.executeJavaScript(`(() => {
    const box = document.querySelector('[data-testid="sidebar-sessions"]');
    const row = document.querySelector('[data-testid="sidebar-agent-row"]');
    if (!box || !row) return { ok: false, reason: 'missing' };
    const b = box.getBoundingClientRect();
    const r = row.getBoundingClientRect();
    return { ok: b.height > 0 && r.height > 0 && r.width > 0, box: b.height, row: r.height };
  })()`);
  assert.ok(sidebarVisible.ok,
    'the session list in the left sidebar is visible: ' + JSON.stringify(sidebarVisible));
  const finishedRow = await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"sidebar-agent-row\"]')?.textContent || ''");
  assert.ok(finishedRow.includes('已完成'),
    'the finished sub agent says so: ' + finishedRow);
  // **失联的子 Agent 不许再显示「进行中」**（契约 v66 第六十五节）：
  // 派出去过、但后台查不到它还在跑（服务重启后就没了）——
  // 界面要说「没有回音」，别让人对着一块"进行中"干等；
  // 也不许出现在输入框左上角那块提示里（它已经是终态）。
  const lostRows = await win.webContents.executeJavaScript(`(() => {
    const rows = [...document.querySelectorAll('[data-testid="sidebar-agent-row"]')];
    return rows.map(r => ({status: r.dataset.status || '', text: r.textContent || ''}));
  })()`);
  assert.ok(lostRows.some(r => r.status === 'abandoned' && r.text.includes('没有回音')),
    'the lost sub agent says there is no answer: ' + JSON.stringify(lostRows));
  assert.ok(!lostRows.some(r => r.text.includes('进行中')),
    'no sub agent is left saying it is still running: ' + JSON.stringify(lostRows));
  await realClick(win, '[data-testid="sidebar-agent-row"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"tab\"][data-tab-kind=\"agent\"][data-active=\"true\"]')",
    'finished sub agent opened as a tab');
  await waitFor(win, "!!document.querySelector('[data-testid=\"agent-pane-summary\"]')", 'sub agent tab opened');
  const finishedTab = await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"tab\"][data-tab-kind=\"agent\"][data-active=\"true\"]')"
    + "?.querySelector('[data-testid=\"tab-label\"]')?.textContent || ''");
  assert.ok(finishedTab.includes('把现状查清楚'),
    'the tab is the finished sub agent that was clicked: ' + finishedTab);
  const finishedSummary = await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"agent-pane-summary\"]')?.textContent || ''");
  assert.ok(finishedSummary.includes('查完了'),
    'the finished sub agent still shows its conclusion: ' + finishedSummary);
  console.log('STEP agent badge gone after the round ended');
  await assertNoError(win, 'agent badge gone after the round ended');
  // 收工了提示收走了，但子 Agent 的结果**仍然查得到**（左栏里挂着，点得开）。
  await capture(win, '62-agent-badge-gone', shots, '把现状查清楚');

  // -- 手动压缩与「压过了」看得见（契约 v44 第四十四节）：主人看得见这段压过没有 ----
  // 这条会话是**真压过一次**的：界面上要摆出「这段已经压过」与省了多少。
  await win.webContents.executeJavaScript(`(() => {
    const select = document.querySelector('[data-testid="conversation-switcher"]');
    const option = [...select.options].find(o => o.textContent === '压过的会话');
    if (!option) throw new Error('switcher option not found: 压过的会话');
    select.value = option.value;
    select.dispatchEvent(new Event('change', {bubbles: true}));
  })()`);
  await waitFor(win, "document.querySelector('[data-testid=\"breadcrumb-name\"]')?.textContent === '压过的会话'",
    'compact conversation opened');
  await waitFor(win, "!!document.querySelector('[data-testid=\"compact-bar\"]')", 'compact bar shown');
  // 等状态**取回来**（取回来之前那一行不许说「还没压过」——那是替后台下结论）。
  await waitFor(win, "document.querySelector('[data-testid=\"compact-bar\"]')?.dataset.loading === 'false'",
    'compact status loaded');
  const compactView = await win.webContents.executeJavaScript(`(() => {
    const bar = document.querySelector('[data-testid="compact-bar"]');
    return {
      compacted: bar?.dataset.compacted || '',
      status: bar?.querySelector('[data-testid="compact-status"]')?.textContent || '',
      button: bar?.querySelector('[data-testid="compact-button"]')?.textContent || '',
    };
  })()`);
  assert.equal(compactView.compacted, 'true',
    'the compact bar says this part was compacted: ' + JSON.stringify(compactView));
  assert.ok(compactView.status.includes('这段已经压过'),
    'the status says it was compacted: ' + JSON.stringify(compactView));
  assert.ok(compactView.button.includes('再压一次'),
    'the button offers to compact again: ' + JSON.stringify(compactView));
  console.log('STEP conversation compact');
  await assertNoError(win, 'conversation compact');
  await capture(win, '62-conversation-compact', shots, '这段已经压过');
  // 再压一次：没有新内容 → **照实说**「已经压过了」，不假装压成。
  await pointerClick(win, '[data-testid="compact-button"]');
  await waitFor(win, "!!document.querySelector('[data-testid=\"compact-note\"]')", 'compact note shown');
  const compactNote = await win.webContents.executeJavaScript(
    "document.querySelector('[data-testid=\"compact-note\"]')?.textContent || ''");
  assert.ok(compactNote.includes('已经压过'),
    'the note says it was already compacted: ' + compactNote);
  console.log('STEP conversation compact note');
  await assertNoError(win, 'conversation compact note');
  await capture(win, '63-conversation-compact-note', shots, '已经压过了');

  // -- 后台在运行期崩了：消息区要有一句人话提示，而且**不挤占消息窗口** ----------
  //   （契约 v67 第六十七节）。这里由验收脚本扮演主进程推来的状态；
  //   真链路（后台真退出 → 看门人按有界节奏拉起）在桌面端真跑时验。
  const messagesBefore = await win.webContents.executeJavaScript(
    "Math.round(document.querySelector('[data-testid=\"messages\"]').getBoundingClientRect().height)", true);
  win.webContents.send('workbench:backend-status', {
    state: 'exited',
    message: '后台服务已停止（退出码 3221225477），正在自动重新拉起…',
  });
  await waitFor(win, "!!document.querySelector('[data-testid=\"chat-backend-notice\"]')"
    + " && document.querySelector('[data-testid=\"chat-backend-notice\"]').textContent.includes('后台服务已停止')",
    'backend notice');
  const messagesAfter = await win.webContents.executeJavaScript(
    "Math.round(document.querySelector('[data-testid=\"messages\"]').getBoundingClientRect().height)", true);
  assert.equal(messagesAfter, messagesBefore,
    'the message area must not be squeezed by the backend notice');
  await capture(win, '64-backend-notice', shots, '后台服务已停止');
  console.log('STEP backend notice');
  await assertNoError(win, 'backend notice');
  // 后台自己拉起来了：这句提示要自己收走，主人不用管。
  win.webContents.send('workbench:backend-status', {
    state: 'restarted',
    message: '后台服务已重新拉起，正在恢复连接…',
  });
  await waitFor(win, "(() => { const el = document.querySelector('[data-testid=\"chat-backend-notice\"]');"
    + " return !el || !el.textContent.includes('正在自动重新拉起'); })()",
    'backend notice cleared');
  console.log('STEP backend notice cleared');

  // -- 令牌失效：失效前还能正常看项目；失效后回到身份页且旧数据不在屏幕上 --------
  await switchIdentity(win);
  await login(win, 'smoke', 'one-agent-ui-smoke-expiring');
  await waitFor(win, "document.querySelector('h1')?.textContent === '项目' && document.body.textContent.includes('带目录项目')", 'expiring projects');
  console.log('STEP expiring projects');
  await assertNoError(win, 'expiring projects');
  await capture(win, '45-expiring-projects', shots);
  // 吊销这一个本地令牌（一次性后台的仅本机入口；与管理员吊销走同一条服务端事实）。
  const revoked = await fetch(new URL('/_smoke/revoke-token', backend), {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({env: 'ONE_AGENT_SMOKE_EXPIRING_TOKEN'}),
  });
  assert.equal(revoked.status, 200, await revoked.text());
  await nav(win, '我的任务');
  await waitFor(win, "document.querySelector('h1')?.textContent === '身份与连接' && document.body.textContent.includes('身份已失效')", 'token expired');
  console.log('STEP token expired');
  assert.doesNotMatch(await win.webContents.executeJavaScript("document.body.textContent"), /带目录项目|界面验收任务/);
  await capture(win, '46-token-expired', shots);

  // 相邻两屏必须互不相同：抓到旧帧时会出现连续两张相同。
  for (let index = 1; index < shots.length; index += 1) {
    assert.notEqual(shots[index].digest, shots[index - 1].digest,
      `consecutive screens look identical: ${shots[index - 1].name} / ${shots[index].name}`);
  }
  const distinct = new Set(shots.map(shot => shot.digest)).size;
  console.log(`Electron UI smoke passed; ${shots.length} screens captured,`
    + ` ${distinct} distinct; evidence: ${output}`);
}

app.on('browser-window-created', (_event, win) => {
  // 窗口在后台跑（这台机器上还有别的窗口在前台）：Chromium 会**节流后台窗口的渲染**，
  // 于是 DOM 已经变了、屏幕上的那一帧却还是旧的——抓出来的证据图会"少一块"。
  // 这里把后台节流关掉：验收要的是屏幕上真的有那一块。
  win.webContents.setBackgroundThrottling(false);
  win.webContents.on('console-message', (_event, _level, message) => {
    console.log(`[renderer] ${message}`);
  });
  win.webContents.once('did-finish-load', () => {
    // 总超时：卡住要失败并留下原因，不能一直挂着。
    const guard = setTimeout(() => {
      console.error('Electron UI smoke timed out');
      process.exitCode = 1;
      app.quit();
    }, 600000);
    run(win).then(() => { clearTimeout(guard); app.quit(); },
      error => { clearTimeout(guard); console.error(error); process.exitCode = 1; app.quit(); });
  });
});

require('./main.cjs');
