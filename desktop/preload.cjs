const {contextBridge, ipcRenderer} = require('electron');
contextBridge.exposeInMainWorld('workbench', Object.freeze({
  connect: (credentials) => ipcRenderer.invoke('workbench:connect', credentials),
  disconnect: () => ipcRenderer.invoke('workbench:disconnect'),
  call: (name, params, body) => ipcRenderer.invoke('workbench:call', name, params, body),
  chooseFolder: () => ipcRenderer.invoke('workbench:folder'),
  chooseUpload: () => ipcRenderer.invoke('workbench:upload-file'),
  downloadUpload: (uploadId, filename) => ipcRenderer.invoke('workbench:download-upload', uploadId, filename),
  // 本次运行的运行时信息：后台地址、版本、是否有可用的一次性身份。
  runtimeInfo: () => ipcRenderer.invoke('workbench:runtime-info'),
  // 主进程拉起的后台带来的一次性身份：界面直接用它连上，用户不用手抄令牌。
  launchSession: () => ipcRenderer.invoke('workbench:launch-session'),
}));
