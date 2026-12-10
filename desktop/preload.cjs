const {contextBridge, ipcRenderer} = require('electron');
contextBridge.exposeInMainWorld('workbench', Object.freeze({
  connect: (credentials) => ipcRenderer.invoke('workbench:connect', credentials),
  disconnect: () => ipcRenderer.invoke('workbench:disconnect'),
  call: (name, params, body) => ipcRenderer.invoke('workbench:call', name, params, body),
  chooseFolder: () => ipcRenderer.invoke('workbench:folder'),
  chooseUpload: () => ipcRenderer.invoke('workbench:upload-file'),
  downloadUpload: (uploadId, filename) => ipcRenderer.invoke('workbench:download-upload', uploadId, filename),
}));
