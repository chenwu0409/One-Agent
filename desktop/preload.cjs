const {contextBridge, ipcRenderer} = require('electron');
contextBridge.exposeInMainWorld('workbench', Object.freeze({
  connect: (credentials) => ipcRenderer.invoke('workbench:connect', credentials),
  disconnect: () => ipcRenderer.invoke('workbench:disconnect'),
  call: (name, params, body) => ipcRenderer.invoke('workbench:call', name, params, body),
  chooseFolder: () => ipcRenderer.invoke('workbench:folder'),
  chooseUpload: () => ipcRenderer.invoke('workbench:upload-file'),
  // 剪贴板里的图片或文件（直接粘贴成附件）。
  readClipboardFiles: () => ipcRenderer.invoke('workbench:clipboard-files'),
  downloadUpload: (uploadId, filename) => ipcRenderer.invoke('workbench:download-upload', uploadId, filename),
  // 本次运行的运行时信息：后台地址、版本、是否有可用的一次性身份。
  runtimeInfo: () => ipcRenderer.invoke('workbench:runtime-info'),
  // 右侧预览面板：看本机已落盘的文本文件、看公开网页（契约 v29 第 29.3 节）。
  previewLocalFile: (path) => ipcRenderer.invoke('workbench:preview-local-file', path),
  previewUrl: (url) => ipcRenderer.invoke('workbench:preview-url', url),
  // 内置浏览器：先问主进程这个网址能不能在面板里打开（只 http/https、只公开地址）。
  checkExternalUrl: (url) => ipcRenderer.invoke('workbench:check-external-url', url),
  openExternal: (url) => ipcRenderer.invoke('workbench:open-external', url),
  // 主进程拉起的后台带来的一次性身份：界面直接用它连上，用户不用手抄令牌。
  launchSession: () => ipcRenderer.invoke('workbench:launch-session'),
  // 会话状态推送（只读 SSE）：界面据此自动刷新，不用手点"刷新回复"。
  stream: (conversationId) => ipcRenderer.invoke('workbench:stream', conversationId),
  stopStream: () => ipcRenderer.invoke('workbench:stream-stop'),
  onStream: (callback) => {
    const listener = (_event, payload) => callback(payload);
    ipcRenderer.on('workbench:stream-event', listener);
    return () => ipcRenderer.removeListener('workbench:stream-event', listener);
  },
  // 后台的生死（契约 v67 第六十七节）：后台运行期退出、正在重连、已恢复。
  // 界面据此在消息区给主人一句人话提示。
  onBackendStatus: (callback) => {
    const listener = (_event, payload) => callback(payload);
    ipcRenderer.on('workbench:backend-status', listener);
    return () => ipcRenderer.removeListener('workbench:backend-status', listener);
  },
}));
