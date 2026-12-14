// 桌面桥（preload 暴露的 window.workbench）。契约与旧界面完全一致，这里只做类型化。

export interface IdentityProfile {
  tenant?: string
  principal?: string
  scopes?: string[]
  [key: string]: unknown
}

export interface UploadFile {
  filename: string
  content_base64?: string
  [key: string]: unknown
}

export interface RuntimeInfo {
  updateHint?: string
  startupError?: string
  [key: string]: unknown
}

export interface StreamPayload {
  type?: string
  payload?: any
  [key: string]: unknown
}

export interface LocalFilePreview {
  path: string
  content: string
  truncated: boolean
  /** 图片时给 data URL（界面直接摆图）；不是图片就是空串。 */
  dataUrl?: string
}

export interface UrlPreview {
  url: string
  title: string
  content: string
  truncated: boolean
  isHtml: boolean
}

export interface WorkbenchBridge {
  connect(credentials: { tenant: string; token: string }): Promise<IdentityProfile>
  disconnect(): Promise<void>
  call(name: string, params?: Record<string, unknown>, body?: unknown): Promise<any>
  chooseFolder(): Promise<string>
  chooseUpload(): Promise<UploadFile | null>
  readClipboardFiles(): Promise<UploadFile[]>
  downloadUpload(uploadId: string, filename: string): Promise<{ saved: boolean; filename?: string }>
  runtimeInfo(): Promise<RuntimeInfo>
  // 右侧预览面板：看本机已落盘的文本文件、看公开网页（契约 v29 第 29.3 节）。
  previewLocalFile(path: string): Promise<LocalFilePreview>
  previewUrl(url: string): Promise<UrlPreview>
  // 内置浏览器：开之前先问主进程这个地址能不能开（只 http/https、只公开地址）。
  checkExternalUrl(url: string): Promise<{ ok: boolean; url: string }>
  openExternal(url: string): Promise<{ opened: boolean }>
  launchSession(): Promise<{ token?: string; tenant?: string } | null>
  stream(conversationId: string): Promise<void>
  stopStream(): Promise<void>
  onStream(callback: (payload: StreamPayload) => void): () => void
}

declare global {
  interface Window {
    workbench?: WorkbenchBridge
  }
}

export function bridge(): WorkbenchBridge {
  const value = window.workbench
  if (!value) throw new Error('桌面桥未就绪：预加载脚本没有注入 window.workbench')
  return value
}
