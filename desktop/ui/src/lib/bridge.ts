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

export interface WorkbenchBridge {
  connect(credentials: { tenant: string; token: string }): Promise<IdentityProfile>
  disconnect(): Promise<void>
  call(name: string, params?: Record<string, unknown>, body?: unknown): Promise<any>
  chooseFolder(): Promise<string>
  chooseUpload(): Promise<UploadFile | null>
  readClipboardFiles(): Promise<UploadFile[]>
  downloadUpload(uploadId: string, filename: string): Promise<{ saved: boolean; filename?: string }>
  runtimeInfo(): Promise<RuntimeInfo>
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
