import { create } from 'zustand'
import { bridge, type IdentityProfile, type UploadFile } from '@/lib/bridge'

export type Page =
  | 'identity'
  | 'projects'
  | 'project-setup'
  | 'project-home'
  | 'chat'
  | 'task-draft'
  | 'tasks'
  | 'task-detail'
  | 'delivery'
  | 'delivery-review'
  | 'materials'
  | 'decisions'
  | 'decision-detail'
  | 'decision-confirm'
  | 'task-revise'
  | 'knowledge'
  | 'settings'
  | 'knowledge-detail'
  | 'upload'
  | 'material-detail'
  | 'revoke-confirm'
  | 'files'
  | 'file-preview'
  | 'file-edit'
  | 'write-review'
  | 'write-receipt'

export interface Conversation {
  conversation_id: string
  title?: string
  [key: string]: unknown
}

export interface Project {
  project_id: string
  name: string
  folder_bound?: boolean
  folder_name?: string
  conversation_count?: number
  /** 这个项目唯一的工作目录（一个项目只有一个目录）。 */
  workspace_path?: string
  /** 工作目录的告知：目录在哪儿、想换位置怎么换。 */
  workspace_note?: string
  [key: string]: unknown
}

export interface TabEntry {
  /**
   * 页签的身份：会话页签＝会话号；子 Agent 页签＝`agent:<子 Agent 的唯一键>`。
   *
   * 所有者 2026-12-20：点子 Agent 要开成**和会话一样的页签**，
   * 不是开在右侧抽屉里。
   */
  id: string
  /** 会话号：会话页签是自己；子 Agent 页签是它所属的那条会话。 */
  conversation_id: string
  title: string
  kind: 'conversation' | 'agent'
  /** 子 Agent 页签：那个子 Agent 的唯一键（后台给的 item_key，不是 task_id）。 */
  agent_key?: string
}

export interface ModelOption {
  key: string
  label: string
  provider: string
}

export interface ProviderInfo {
  key: string
  label?: string
  credential?: { has_key?: boolean; masked_key?: string; base_url?: string }
  default_base_url?: string
  local?: boolean
  models?: { key: string; name?: string; model?: string }[]
  [key: string]: unknown
}

export interface Catalog {
  providers?: ProviderInfo[]
  default_model?: string
  [key: string]: unknown
}

export interface QuestionOption {
  key: string
  label: string
  answer: string
  remember?: boolean
  needsText?: boolean
}

export interface Question {
  type: string
  question: string
  options: QuestionOption[]
}

// 需要用户拍板时：发问题、给选项，不要求用户自己打文字（契约 v14 第 14.3 节）
export const QUESTION_OPTIONS: Record<string, QuestionOption[]> = {
  authorization: [
    { key: 'allow_once', label: '允许一次', answer: '授权：允许一次。' },
    { key: 'deny', label: '拒绝', answer: '授权：拒绝。' },
    {
      key: 'allow_always',
      label: '允许并记住',
      answer: '授权：允许，并记住：以后同类问题按这个来。',
      remember: true,
    },
  ],
  material: [
    { key: 'provide', label: '我来提供', answer: '我来提供需要的材料。' },
    { key: 'hold', label: '先搁置', answer: '先搁置这件事。' },
  ],
  approval: [
    { key: 'agree', label: '同意', answer: '同意，按你说的做。' },
    { key: 'deny', label: '拒绝', answer: '拒绝，请不要这样做。' },
    { key: 'explain', label: '我来说明', answer: '', needsText: true },
  ],
}

// Agent 一次可能要人拍板**好几件事**（契约 v31 第 31.2 条）：
// 提问卡片按「N / M 个问题」把这些问题一个一个摆出来，答完一题看下一题。
export interface PendingQuestion {
  type: string
  text: string
  options: QuestionOption[]
}

// 从一条助手回复里拆出"要人回答的问题"：
// - 正文里带问号的段落，**两段及以上**时按"好几个问题"拆开；
// - 否则整条正文就是**一个问题**（Agent 常常先摆要点、最后一句才问）。
export function questionsOf(content: string): PendingQuestion[] {
  const text = String(content || '')
  const mark = text.match(/【(待批|待确认)】\s*$/)
  if (!mark) return []
  const body = text.replace(/【(待批|待确认)】\s*$/, '').trim()
  if (!body) return []
  const type = /授权|联网|网络|工具|权限|外部接口|访问/.test(body)
    ? 'authorization'
    : /补充|提供|材料|上传/.test(body)
      ? 'material'
      : 'approval'
  const options = QUESTION_OPTIONS[type] || QUESTION_OPTIONS.approval
  const blocks = body.split(/\n{2,}/).map((block) => block.trim()).filter(Boolean)
  const asked = blocks.filter((block) => /[?？]/.test(block))
  const texts = asked.length >= 2 ? asked : [body]
  return texts.map((item) => ({ type, text: item, options }))
}

export function questionOf(content: string): Question | null {
  const text = String(content || '')
  const mark = text.match(/【(待批|待确认)】\s*$/)
  if (!mark) return null
  const body = text.replace(/【(待批|待确认)】\s*$/, '').trim()
  const lines = body.split('\n').map((line) => line.trim()).filter(Boolean)
  const type = /授权|联网|网络|工具|权限|外部接口|访问/.test(body)
    ? 'authorization'
    : /补充|提供|材料|上传/.test(body)
      ? 'material'
      : 'approval'
  return {
    type,
    question: lines.length ? lines[lines.length - 1] : body,
    options: QUESTION_OPTIONS[type] || QUESTION_OPTIONS.approval,
  }
}

// 会话状态：这些状态说明后台还在干活，界面就该显示"正在生成"。
const BUSY_STATUSES = ['running', 'starting', 'planning', 'executing', 'pending']
export function isBusy(status: unknown) {
  return BUSY_STATUSES.includes(String(status || '').toLowerCase())
}

// 右侧预览面板：每格窗口的编号（关哪一格靠它）。
let previewSeq = 0

/** 开一格新的预览窗口（契约 v33 第 33.4 条：同时开多个，互不顶掉）。 */
function addPreviewPane(state: WorkbenchState, seed: Partial<PreviewPane>): PreviewPane {
  previewSeq += 1
  const pane: PreviewPane = {
    id: `preview-${previewSeq}`,
    kind: 'file',
    title: '',
    target: '',
    content: '',
    truncated: false,
    loading: true,
    error: '',
    ...seed,
  }
  useWorkbench.setState({
    previewPanes: [...state.previewPanes, pane],
    previewCollapsed: false,
    // 新开的这一格**自动成为当前页签**（契约 v37 第 37.1 条第 2 款）：
    // 主人刚点开的那个，就是他要看的那个。
    previewActiveId: pane.id,
  })
  return pane
}
/** 把内容写回某一格窗口。 */
function updatePreviewPane(
  panes: PreviewPane[],
  id: string,
  patch: Partial<PreviewPane>,
) {
  useWorkbench.setState({
    previewPanes: panes.map((item) => (item.id === id ? { ...item, ...patch } : item)),
  })
}

// 自动刷新（契约 v14 第 14.4 节、v24 第 24.7 节）：
// 后台一有变化就上屏——**订阅推送**；订阅不成时退回定点轮询。
// 这里只放"当前订阅的是哪条会话"和"轮询计时器"，状态本身仍在 store 里。
let subscribedConversation = ''
let pollTimer: number | null = null

function stopPolling() {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

// 默认产物文件名（与后台同一口径：交付-<标题>.md）。界面先给一个能直接用的值，
// 免得让人为了一个文件名手敲一串字。
export function defaultArtifactName(title: string) {
  // 与后台同一口径（`workbench/artifacts.py` 的 `default_artifact_name`）：
  // 标题里的非法字符换掉、空白并成一个空格、首尾的点与空格去掉，最多 60 字。
  const cleaned = String(title || '')
    .trim()
    .replace(/[\\/:*?"<>|]+/g, '-')
    .replace(/^[.\s]+|[.\s]+$/g, '')
    .replace(/\s+/g, ' ')
  return `交付-${(cleaned || '交付物').slice(0, 60)}.md`
}

// 界面偏好（菜单收起、选了哪个模型）只存在本机界面里，不随会话、不进后台。
function readLocal(key: string) {
  try {
    return localStorage.getItem(key) || ''
  } catch {
    return ''
  }
}
function writeLocal(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
    /* 记不住就算了 */
  }
}
function readHabits(): Record<string, string> {
  try {
    return JSON.parse(localStorage.getItem('workbench.habits') || '{}') || {}
  } catch {
    return {}
  }
}

// 每条会话各自的模式（会话 id → build／plan）。
// 只存在本机界面里，不随会话进后台。
function readConversationModes(): Record<string, 'build' | 'plan'> {
  try {
    const raw = JSON.parse(localStorage.getItem('workbench.conversationModes') || '{}') || {}
    const out: Record<string, 'build' | 'plan'> = {}
    for (const [id, value] of Object.entries(raw)) {
      if (id) out[id] = value === 'plan' ? 'plan' : 'build'
    }
    return out
  } catch {
    return {}
  }
}

// 右侧面板的宽度（契约 v64 第六十三节；拖动仍按契约 v37 第 37.2 条）：
//
// **默认由窗口宽度算出来**（照 OpenCode：聊天区保底 600，右侧吃剩下的，最小 320），
// 主人拖过左边框之后按拖出来的宽度走，并记住下来（只存在本机界面里）。
export const PREVIEW_WIDTH_DEFAULT = 0 // 0＝按窗口宽度自动算
export const PREVIEW_WIDTH_MIN = 320
export const PREVIEW_WIDTH_MAX = 1600
/** 聊天区的保底宽度：消息主窗口不能被挤占（所有者 2026-12-19 原话）。 */
export const CHAT_MIN_WIDTH = 600

/**
 * 右侧面板的自动宽度：窗口剩下的地方都给右栏，但聊天区至少留 CHAT_MIN_WIDTH，
 * 右栏自己最少 PREVIEW_WIDTH_MIN（照 OpenCode 的 side pane 规矩）。
 */
export function autoPreviewWidth(viewportWidth: number, sideWidth: number): number {
  const rest = viewportWidth - sideWidth - CHAT_MIN_WIDTH
  return Math.min(PREVIEW_WIDTH_MAX, Math.max(PREVIEW_WIDTH_MIN, Math.round(rest)))
}

function clampPreviewWidth(width: unknown): number {
  const value = Number(width)
  if (!Number.isFinite(value)) return PREVIEW_WIDTH_DEFAULT
  if (value <= 0) return PREVIEW_WIDTH_DEFAULT
  return Math.min(PREVIEW_WIDTH_MAX, Math.max(PREVIEW_WIDTH_MIN, Math.round(value)))
}

/** 读本机记住的面板宽度（拖出来的宽度要留住，契约 v37 第 37.2 条第 3 款）。 */
function readPreviewWidth(): number {
  const raw = readLocal('workbench.previewWidth')
  return raw ? clampPreviewWidth(Number(raw)) : PREVIEW_WIDTH_DEFAULT
}

// 模型目录展平成可选项：键、显示名、所属服务来源。
// 纯函数：React 里要用它算派生值，不能直接挂在 store 上（每次都返回新数组会让订阅抖动）。
export function modelOptionsOf(catalog: Catalog | null): ModelOption[] {
  const options: ModelOption[] = []
  for (const provider of catalog?.providers || []) {
    for (const item of provider.models || []) {
      options.push({
        key: item.key,
        label: `${item.name || item.model || item.key} · ${provider.label || provider.key}`,
        provider: provider.key,
      })
    }
  }
  return options
}

export interface SettingsState {
  providerKey: string
  modelProviderKey: string
  modelName: string
  drafts: Record<string, { baseUrl: string; apiKey: string; persist: boolean }>
  providerTest: any
  modelTest: any
}

/**
 * 右侧预览面板里开着的一个窗口（契约 v33 第 33.4 条）。
 *
 * 面板里可以**同时开多个窗口**（几个文件、几个网址各占一格），
 * 每个窗口自己有关闭按钮；面板本身另有收缩／展开（不是关闭）。
 */
export interface PreviewPane {
  /** 这一格的编号（关掉哪一格靠它）。 */
  id: string
  /**
   * `file`：已落盘的文件；`url`：公开网页；`agent`：Agent 的工作清单；
   * `session-files`：**本次会话的文件**（左树右内容，契约 v64 第六十三节）。
   */
  kind: 'file' | 'url' | 'agent' | 'session-files'
  /** `agent` 这一格摆的是哪个子 Agent（子任务 id）。 */
  agentTaskId?: string
  /** 面板顶上显示的名字（文件名或网页标题）。 */
  title: string
  /** 看的东西本身（路径或网址）。 */
  target: string
  content: string
  truncated: boolean
  loading: boolean
  error: string
  /** 图片预览：data URL（界面直接摆图）。 */
  dataUrl?: string
  /** 补充说明（例如"这份 PDF 没抽出文字，可能是扫描件"）。 */
  note?: string
}

export interface WorkbenchState {
  identity: IdentityProfile | null
  page: Page
  projects: Project[]
  projectsCursor: string | null
  project: Project | null
  conversations: Conversation[]
  conversationsCursor: string | null
  conversation: Conversation | null
  detail: any
  nextCursor: string | null
  /**
   * 经验闭环里可指派的任务（提报选来源、试用选目标）。
   *
   * 只摆任务标题与标识——界面上主人看得懂"哪个任务"，看不到内部旋钮。
   */
  knowledgeTasks: any[]
  /**
   * 一条候选的试用登记（谁把它交给哪个任务试了）。
   *
   * 只追加：撤回之后历史照样读得到——"试过没有"是事实，不因撤回消失。
   */
  knowledgeTrials: any[]
  /**
   * **刚发出去、后台还没回传的那几条消息**（本地先摆上去）。
   *
   * 契约 v36 第 36.3 条：主人按下发送，**自己那句话立刻上屏**——
   * 不等后台往返，更不等模型回话。后台把这条消息送回来时，
   * 界面认得出它是刚才那句（正文与附件都一样），**只显示一份**。
   */
  echoes: any[]
  draft: any
  uploadFile: UploadFile | null
  error: string
  updateHint: string
  /**
   * 后台的生死提示（契约 v67 第六十七节）。
   *
   * 后台在运行期崩了，消息区要让主人看见一句人话：
   * "后台服务已停止，正在自动重新拉起…"／"已恢复"／"没能拉起来"。
   * 空串＝没什么要说的（平时就是空串，不占地方）。
   */
  backendNotice: string
  /** 后台当前的状态：正常／正在重连／拉起失败。 */
  backendState: 'ok' | 'recovering' | 'failed'
  epoch: number
  newConversation: boolean
  renaming: string | null
  settings: SettingsState
  sideCollapsed: boolean
  catalog: Catalog | null
  modelKey: string
  draftText: string
  busy: boolean
  approvals: any[]
  openTabs: TabEntry[]
  /**
   * 现在开着的是哪一个页签（会话页签或子 Agent 页签）。
   * 主窗口摆什么，看它：会话页签摆对话，子 Agent 页签摆那个子 Agent 的结果。
   */
  activeTabId: string
  tabBusy: Record<string, boolean>
  moreOpen: boolean
  habits: Record<string, string>
  /** 后台记下的审批习惯（各类动作上次选了哪一项）。 */
  approvalHabits: Record<string, string>
  /** 已经记住「以后不问」的类别（契约 v32 第 32.1 条）。 */
  approvalStanding: Record<string, string>
  chatTask: any
  /**
   * 已归档的任务（契约 v46 第四十五节）。
   *
   * 归档不是删除：东西都还在，只是不摆在日常列表里——
   * 任务列表页另开一个分区摆它。
   */
  archivedTasks: any[]
  /**
   * 已删掉（软删）的任务（契约 v46 第四十五节）。
   *
   * 删除是留痕的软删：记录仍在库里，这里就是"另找入口翻出来"的那个入口。
   */
  deletedTasks: any[]
  /**
   * 这条会话碰过的文件（契约 v40 第四十节）。
   *
   * 清单由后台给（后台已经按归属裁过、只给项目内相对路径），
   * 界面照着摆成一棵树，不自己判断哪些该露。
   */
  conversationFiles: any[]
  /**
   * 这条会话的待办清单（契约 v42 第四十二节）。
   *
   * 是 Agent 自己报的：模型不调用待办工具就没有这一块——
   * 界面不摆一份编出来的清单。
   */
  conversationTodos: any[]
  /**
   * 这条会话里派出去的子任务（契约 v42 第四十二节）。
   *
   * 只摆真派出去的：委派动作与回执都取自这条会话的真实消息。
   */
  conversationSubtasks: any[]
  /**
   * 这条会话现在处在第几轮（用户消息的条数；从 1 起）。
   * 界面据此只摆"这一轮"派出去的子 Agent，
   * 也据此判断子 Agent 提示该不该收走（契约 v63 第六十二节）。
   */
  conversationSubtaskRound: number
  /**
   * 这条会话的压缩状态（契约 v44 第四十四节）。
   *
   * 压过没有、什么时候压的、省了多少——后台给，界面照着摆。
   * 没压过就是没压过（`compacted=false`），界面不自己猜。
   */
  compactStatus: any
  /** 正在手动压这一段（压的时候按钮淡着，不许点第二次）。 */
  compacting: boolean
  /**
   * 正在取这条会话的压缩状态。
   *
   * **取回来之前不许说「还没压过」**——那是在替后台下结论。
   */
  compactLoading: boolean
  /**
   * 手动压缩的结果那句话（人话）。
   *
   * 压成了说压成了，压不动也说压不动——界面直接摆这句，不自己翻译。
   */
  compactNote: string
  /** 工作模式：build（正常干活）／ plan（只出方案，不动手）。 */
  mode: 'build' | 'plan'
  /**
   * 每条会话各自的模式（会话 id → 模式）。
   *
   * 口径（契约 v28 第 28.3 节）：模式是"每条会话各自一份"——
   * A 会话在 Plan，切到 B 会话，B 用自己的模式，互不干扰。
   */
  conversationModes: Record<string, 'build' | 'plan'>
  /** 随这条消息带上的项目内文件（相对项目目录）。 */
  attachments: string[]
  /**
   * 附件的缩略图（相对路径 → data URL）。
   *
   * 口径（契约 v32 第 32.2 条）：缩略图摆在**输入框上方**，
   * 图片显示小图、其它文件显示文件牌；这条路与模型无关——给人看的图不必经过模型。
   */
  attachmentThumbs: Record<string, string>
  /**
   * 取不到缩略图的原因（相对路径 → 人话）。
   *
   * 附件照样能发出去，但主人得看得见**为什么这张图没有小图**——
   * 原来这里一声不吭，界面上只剩一个文件牌。
   */
  attachmentThumbErrors: Record<string, string>
  /**
   * 附件的磁盘完整路径（相对路径 → 完整路径）。
   *
   * 用途：悬停浮窗里告诉主人"这个文件到底在哪儿"（契约 v36 第 36.2 条）。
   * 模型那边仍然只拿项目内相对路径——模型不需要、也不该知道本机磁盘布局。
   */
  attachmentAbsPaths: Record<string, string>
  /**
   * 右侧预览面板：同时开着几个窗口（契约 v33 第 33.4 条）。
   *
   * 以前这里只有一个窗口：点第二个文件会把第一个顶掉。
   * 现在点开新文件／新网址是**另开一格**，每格自己关。
   */
  previewPanes: PreviewPane[]
  /** 面板收起／展开（收起只是不看内容，窗口都还在）。 */
  previewCollapsed: boolean
  /**
   * 右侧预览：**当前看的是哪一格**（契约 v37 第 37.1 条）。
   *
   * 几格窗口排成一排页签，下面只显示当前页签那一格。
   */
  previewActiveId: string
  /**
   * 右侧面板的宽度（像素；契约 v37 第 37.2 条）。
   *
   * 默认 840（原来 420 的两倍）；主人拖过左边框之后按拖出来的宽度走，
   * 并记住下来（只存在本机界面里）。
   */
  previewWidth: number
}

export interface WorkbenchActions {
  work(job: () => Promise<void>): Promise<void>
  bootstrap(): Promise<void>
  clearIdentity(): void
  switchPage(page: Page): Promise<void>
  refresh(): Promise<void>
  reloadConversations(): Promise<void>
  loadModels(): Promise<void>
  modelOptions(): ModelOption[]
  setModelKey(key: string): void
  toggleSide(): void
  toggleMore(): void
  setProject(project: Project): Promise<void>
  openConversation(conversation: Conversation): Promise<void>
  /** 关掉一个页签（按页签身份关：会话号或 `agent:<唯一键>`）。 */
  closeTab(tabId: string): void
  ensureTab(conversation: Conversation): void
  /** 打开一个子 Agent：开成顶部页签（不是右侧抽屉）。 */
  openAgentTab(agentKey: string): void
  /** 点一个页签：会话页签切会话，子 Agent 页签切主窗口摆什么。 */
  activateTab(tabId: string): void
  more(page: string, cursor: string, projectId?: string): Promise<void>
  sendAsUser(content: string): Promise<void>
  answerQuestion(question: Question, option: QuestionOption): Promise<void>
  decideApproval(approval: any, decision: string, optionKey?: string): Promise<void>
  loadApprovals(conversationId: string): Promise<void>
  /** 取这条会话碰过的文件（契约 v40 第四十节）。 */
  loadConversationFiles(conversationId: string): Promise<void>
  /** 取这条会话的待办清单（契约 v42 第四十二节）。 */
  loadConversationTodos(conversationId: string): Promise<void>
  /** 取这条会话里派出去的子任务（契约 v42 第四十二节）。 */
  loadConversationSubtasks(conversationId: string): Promise<void>
  /** 取这条会话的压缩状态（契约 v44 第四十四节）。 */
  loadCompactStatus(conversationId: string): Promise<void>
  /** 主人手动压一次这段对话（契约 v44 第四十四节）。 */
  compactConversation(): Promise<void>
  subscribeConversation(conversationId: string): Promise<void>
  pollConversation(conversationId: string): void
  writeHabits(habits: Record<string, string>): void
  loadApprovalHabits(): Promise<void>
  clearApprovalHabits(): Promise<void>
  setDraftText(text: string): void
  setMode(mode: 'build' | 'plan'): void
  /** 在右侧面板里看一个已落盘的文件（绝对路径或项目内相对路径）。 */
  openPreviewPath(path: string): Promise<void>
  /** 在右侧面板里看一个公开网页。 */
  openPreviewUrl(url: string): Promise<void>
  /** 在右侧抽屉里开一格**Agent 的工作清单**（没有子 Agent 时也有地方看它）。 */
  openWorkListPane(): void
  /** 打开「本次会话的文件」这一格（左树右内容，契约 v64 第六十三节）。 */
  openSessionFilesPane(): void
  /** 关掉右侧面板里的**某一格**（其它窗口不受影响）。 */
  closePreviewPane(id: string): void
  /** 切到某一页签（看那一格窗口）。 */
  setPreviewActive(id: string): void
  /** 拖动面板左边框调宽度（记住拖出来的宽度）。 */
  setPreviewWidth(width: number): void
  /** 面板收起／展开（图标随状态变；收起不是关掉，窗口都还在）。 */
  togglePreviewCollapsed(): void
  addAttachment(path: string, absolutePath?: string): void
  removeAttachment(path: string): void
  clearAttachments(): void
  /** 取一张附件的缩略图（data URL；不是图片就取不到）。 */
  loadAttachmentThumb(path: string): Promise<void>
  /** 把电脑上的文件收进项目目录，变成一条附件（相对路径）。 */
  importAttachment(input: { filename: string; content_base64: string }): Promise<void>
  /** 从电脑任意路径挑一个文件当附件。 */
  attachFromComputer(): Promise<void>
  /** 把剪贴板里的图片或文件当附件（直接粘贴）。 */
  attachFromClipboard(): Promise<void>
  loadTaskDetail(taskId: string): Promise<any>
  // 归档与软删（契约 v46 第四十五节）
  archiveTask(taskId: string): Promise<void>
  unarchiveTask(taskId: string): Promise<void>
  deleteTask(taskId: string): Promise<void>
  restoreTask(taskId: string): Promise<void>
  // 各页面的具体动作
  createProject(input: { name: string; note: string; root: string | null }): Promise<void>
  /** 换/绑项目的本机目录，并把默认目录里的东西迁过去（裁决二）。 */
  bindProjectFolder(input: { projectId: string; path: string; migrate: boolean }): Promise<void>
  createConversation(): Promise<void>
  renameConversation(title: string): Promise<void>
  startTaskDraft(): Promise<void>
  startStandaloneTaskDraft(): void
  stopContinuation(continuationId: string): Promise<void>
  resumeContinuation(continuationId: string): Promise<void>
  createTask(input: any): Promise<void>
  requestStart(taskId: string, kind: string, modelKey: string, decisionId?: string, executionMode?: string): Promise<void>
  releaseStart(requestId: string, basis: string): Promise<void>
  approveWrite(taskId: string): Promise<void>
  stopRun(runId: string): Promise<void>
  reviseTask(taskId: string, progress: any, spec: any): Promise<void>
  recordDecision(input: { taskId: string; runId: string; question: string; conclusion: string; basis: string }): Promise<void>
  acceptDelivery(input: { deliveryId: string; expectedTaskVersion: unknown; acceptWithLimits: boolean; note: string }): Promise<void>
  openDeliveryReview(deliveryId: string): Promise<void>
  publishKnowledge(candidateId: string, basis: string, reason: string): Promise<void>
  revokeKnowledge(candidateId: string, basis: string, reason: string): Promise<void>
  /** 取可指派的任务（提报选来源、试用选目标用）。 */
  loadKnowledgeTasks(): Promise<void>
  /** 提报一条经验候选（人工提报：主人自己点、自己写做法）。 */
  proposeKnowledge(input: { taskId: string; title: string; statement: string }): Promise<void>
  /** 把一条未发布的候选交给某个任务试用（主人自己指派）。 */
  trialKnowledge(input: { candidateId: string; taskId: string; reason: string }): Promise<void>
  /** 读一条候选的试用登记。 */
  loadKnowledgeTrials(candidateId: string): Promise<void>
  createUpload(file: UploadFile, consent: { consented_by: string; basis: string; scope: string }, projectId?: string): Promise<void>
  revokeUpload(uploadId: string, reason: string): Promise<void>
  downloadOriginal(uploadId: string, filename: string): Promise<void>
  openMaterialDetail(uploadId: string): Promise<void>
  chooseUploadFile(): Promise<void>
  chooseFolderPath(): Promise<string>
  proposeWrite(projectId: string, relativePath: string, expectedDigest: string, content: string): Promise<void>
  applyProposal(proposalId: string): Promise<void>
  testProvider(input: { provider: string; base_url: string | null; api_key: string | null }): Promise<void>
  saveCredential(input: { provider: string; base_url: string | null; api_key: string | null }): Promise<void>
  clearCredential(provider: string): Promise<void>
  testModel(input: { provider: string; model: string }): Promise<void>
  registerModel(input: { provider: string; model: string }): Promise<void>
}

const initialSettings: SettingsState = {
  providerKey: '',
  modelProviderKey: '',
  modelName: '',
  drafts: {},
  providerTest: null,
  modelTest: null,
}

export const useWorkbench = create<WorkbenchState & WorkbenchActions>((set, get) => ({
  identity: null,
  page: 'identity',
  projects: [],
  projectsCursor: null,
  project: null,
  conversations: [],
  conversationsCursor: null,
  conversation: null,
  detail: null,
  knowledgeTasks: [],
  knowledgeTrials: [],
  echoes: [],
  nextCursor: null,
  draft: null,
  uploadFile: null,
  error: '',
  updateHint: '',
  backendNotice: '',
  backendState: 'ok',
  epoch: 0,
  newConversation: false,
  renaming: null,
  settings: initialSettings,
  sideCollapsed: readLocal('workbench.sideCollapsed') === '1',
  catalog: null,
  modelKey: readLocal('workbench.modelKey') || '',
  draftText: '',
  busy: false,
  approvals: [],
  openTabs: [],
  activeTabId: '',
  tabBusy: {},
  moreOpen: readLocal('workbench.moreOpen') === '1',
  habits: readHabits(),
  approvalHabits: {},
  approvalStanding: {},
  chatTask: null,
  // 归档与软删的任务另放两个分区（契约 v46 第四十五节）。
  archivedTasks: [],
  deletedTasks: [],
  // 这条会话碰过的文件（契约 v40 第四十节）。
  conversationFiles: [],
  // 这条会话的待办清单与子任务（契约 v42 第四十二节）。
  conversationTodos: [],
  conversationSubtasks: [],
  conversationSubtaskRound: 0,
  // 压缩状态与手动压缩（契约 v44 第四十四节）。
  compactStatus: null,
  compacting: false,
  compactLoading: false,
  compactNote: '',
  // 模式记在本机：主人上次用哪种，默认就用哪种（不每次问）。
  mode: (readLocal('workbench.mode') === 'plan' ? 'plan' : 'build') as 'build' | 'plan',
  // 每条会话各自的模式（契约 v28 第 28.3 节）。
  conversationModes: readConversationModes(),
  attachments: [],
  attachmentThumbs: {},
  attachmentThumbErrors: {},
  /** 附件在磁盘上的完整路径（按项目内相对路径索引）。
   *
   * 用途：悬停浮窗里告诉主人"这个文件到底在哪儿"（契约 v36 第 36.2 条）。
   * 模型那边仍然只拿相对路径——模型不该知道本机磁盘布局。 */
  attachmentAbsPaths: {},
  // 右侧预览面板：默认不占地方（契约 v29 第 29.3 节；多格见 v33 第 33.4 条）。
  previewPanes: [],
  previewCollapsed: false,
  // 当前看哪一格（契约 v37 第 37.1 条）。
  previewActiveId: '',
  // 面板宽度：默认**按窗口宽度自动算**（契约 v64 第六十三节，照 OpenCode：
  // 聊天区保底 600、右栏吃剩下的、最小 320）；拖过就记住拖出来的。
  previewWidth: readPreviewWidth(),

  // ---------------------------------------------------------------- 基础动作
  async work(job) {
    const stamp = get().epoch
    set({ error: '' })
    try {
      await job()
    } catch (error) {
      const message = (error as Error)?.message || String(error)
      if (/AUTH_EXPIRED/.test(message)) {
        get().clearIdentity()
        set({ error: '身份已失效，请重新验证个人令牌。' })
        return
      }
      if (stamp === get().epoch) {
        const networkDown = /fetch failed|ECONNREFUSED|network error/i.test(message)
        // 后台正在自动拉起时，消息区已经有提示条了——
        // 这时候再弹一句"请确认后台已启动"是**自相矛盾**的话（它正在自己拉自己）。
        if (networkDown && get().backendState === 'recovering') return
        set({
          error: networkDown
            ? '无法连接本机 One Agent 服务，请确认后台已启动。'
            : message.replace(/^Error invoking remote method '[^']+': Error: /, ''),
        })
      }
    }
  },

  clearIdentity() {
    set({
      epoch: get().epoch + 1,
      identity: null,
      project: null,
      conversation: null,
      conversations: [],
      detail: null,
      // 换身份：上一位身份那条会话的文件树也清掉（契约 v40 第四十节）——
      // 留着它会让人以为这条会话属于新身份。
      conversationFiles: [],
      // 待办清单与子任务同理（契约 v42 第四十二节）。
      conversationTodos: [],
      conversationSubtasks: [],
      conversationSubtaskRound: 0,
      // 压缩状态同理（契约 v44 第四十四节）。
      compactStatus: null,
      compactLoading: false,
      compactNote: '',
      projects: [],
      openTabs: [],
      activeTabId: '',
      tabBusy: {},
      projectsCursor: null,
      conversationsCursor: null,
      nextCursor: null,
      draft: null,
      uploadFile: null,
      page: 'identity',
      newConversation: false,
      renaming: null,
      catalog: null,
      settings: initialSettings,
    })
  },

  async switchPage(page) {
    set({
      epoch: get().epoch + 1,
      page,
      detail: null,
      nextCursor: null,
      error: '',
      newConversation: false,
      renaming: null,
    })
    // 回到对话页：模式跟着当前这条会话走（契约 v28 第 28.3 节）。
    if (page === 'chat') {
      const id = get().conversation?.conversation_id || ''
      const remembered = id ? get().conversationModes[id] : undefined
      if (remembered) set({ mode: remembered })
    }
    if (
      ['tasks', 'materials', 'files', 'chat', 'projects', 'decisions', 'knowledge', 'settings', 'upload'].includes(page)
    ) {
      await get().refresh()
    }
  },

  async refresh() {
    const state = get()
    await state.work(async () => {
      const epoch = state.epoch
      const page = state.page
      const projectId = state.project?.project_id
      const conversationId = state.conversation?.conversation_id
      const call = (name: string, params?: Record<string, unknown>) => bridge().call(name, params)
      if (page === 'projects') {
        const result = await call('projects')
        if (epoch === get().epoch) set({ projects: result.items, projectsCursor: result.next_cursor })
      }
      if (page === 'tasks') {
        const result = await call('tasks', projectId ? { project_id: projectId } : {})
        // 归档与已删除的另开分区摆（契约 v46 第四十五节）：日常列表只摆没归档也没删的。
        const archived = await call('tasks', {
          ...(projectId ? { project_id: projectId } : {}),
          section: 'archived',
        })
        const deleted = await call('tasks', {
          ...(projectId ? { project_id: projectId } : {}),
          section: 'deleted',
        })
        if (epoch === get().epoch) {
          set({
            detail: result.items,
            nextCursor: result.next_cursor,
            archivedTasks: archived.items || [],
            deletedTasks: deleted.items || [],
          })
        }
      }
      if (page === 'materials') {
        const result = await call('uploads')
        if (epoch === get().epoch) set({ detail: result.items, nextCursor: result.next_cursor })
      }
      if (page === 'decisions') {
        const result = await call('decisions', projectId ? { project_id: projectId } : {})
        if (epoch === get().epoch) set({ detail: result.items, nextCursor: result.next_cursor })
      }
      if (page === 'knowledge') {
        const candidates = (await call('knowledgeCandidates')).items
        const experiences = (await call('knowledgeExperiences')).items
        if (epoch === get().epoch) set({ detail: { candidates, experiences } })
      }
      if (page === 'files' && get().project?.folder_bound) {
        const items = await call('files', { projectId })
        if (epoch === get().epoch) set({ detail: items })
      }
      if (page === 'chat' || page === 'settings') {
        await get().loadModels()
      }
      if (page === 'upload') {
        // 上传要能选"归到哪个项目"（契约 v24 第 24.3 节）：先把可见项目取回来。
        const result = await call('projects')
        if (epoch === get().epoch) set({ projects: result.items, projectsCursor: result.next_cursor })
      }
      if (page === 'chat' && projectId) {
        const result = await call('conversations', { projectId })
        if (epoch === get().epoch) {
          set({ conversations: result.items, conversationsCursor: result.next_cursor })
        }
        const taskResult = await call('tasks', { project_id: projectId })
        if (epoch === get().epoch) {
          const found = (taskResult.items || []).find(
            (item: any) => item.origin_conversation_id === conversationId,
          )
          set({ chatTask: found || null })
        }
        if (conversationId) {
          const messages = await call('messages', { conversationId })
          if (epoch === get().epoch) set({ detail: messages, busy: isBusy(messages.status) })
          // 文件树也跟着刷新（契约 v40 第四十节）：这一轮写了新文件，树要跟着长。
          await get().loadConversationFiles(conversationId)
          // 待办清单与子任务同样跟着刷新（契约 v42 第四十二节）。
          await get().loadConversationTodos(conversationId)
          await get().loadConversationSubtasks(conversationId)
          // 压缩状态也跟着刷新（契约 v44 第四十四节）。
          await get().loadCompactStatus(conversationId)
        }
      }
    })
  },

  async reloadConversations() {
    const projectId = get().project?.project_id
    if (!projectId) return
    const result = await bridge().call('conversations', { projectId })
    set({ conversations: result.items, conversationsCursor: result.next_cursor })
    const current = result.items.find((item: Conversation) => item.conversation_id === get().conversation?.conversation_id)
    if (current) set({ conversation: current })
    // 标签页上的名字也跟着更新（系统自动取名、改名都走这里）。
    const titles = new Map<string, string>()
    for (const item of result.items as Conversation[]) {
      if (item.title) titles.set(item.conversation_id, item.title)
    }
    set({
      // 只有**会话页签**跟着改名；子 Agent 页签的标题是它接的活，不跟着会话名走。
      openTabs: get().openTabs.map((tab) => (
        tab.kind === 'conversation' && titles.has(tab.conversation_id)
          ? { ...tab, title: titles.get(tab.conversation_id)! }
          : tab
      )),
    })
  },

  async loadModels() {
    const result = await bridge().call('models')
    set({ catalog: result })
    const options = get().modelOptions()
    if (!options.length) return
    if (!options.some((option) => option.key === get().modelKey)) {
      const fallback =
        options.find((option) => option.key === result.default_model) || options[0]
      writeLocal('workbench.modelKey', fallback.key)
      set({ modelKey: fallback.key })
    }
  },

  modelOptions() {
    return modelOptionsOf(get().catalog)
  },

  setModelKey(key) {
    writeLocal('workbench.modelKey', key)
    set({ modelKey: key })
  },

  toggleSide() {
    const next = !get().sideCollapsed
    writeLocal('workbench.sideCollapsed', next ? '1' : '0')
    set({ sideCollapsed: next })
  },

  toggleMore() {
    const next = !get().moreOpen
    writeLocal('workbench.moreOpen', next ? '1' : '0')
    set({ moreOpen: next })
  },

  async setProject(project) {
    set({
      epoch: get().epoch + 1,
      project,
      conversation: null,
      conversations: [],
      detail: null,
      echoes: [],
      chatTask: null,
      openTabs: [],
      activeTabId: '',
      tabBusy: {},
      conversationsCursor: null,
      nextCursor: null,
      draft: null,
      uploadFile: null,
      newConversation: false,
      renaming: null,
      page: 'project-home',
    })
    await get().work(async () => {
      await get().reloadConversations()
    })
  },

  ensureTab(conversation) {
    if (!conversation || !conversation.conversation_id) return
    const id = conversation.conversation_id
    const found = get().openTabs.find((tab) => tab.id === id)
    if (found) {
      set({
        openTabs: get().openTabs.map((tab) =>
          tab.id === id ? { ...tab, title: conversation.title || tab.title } : tab,
        ),
      })
      return
    }
    set({
      openTabs: [...get().openTabs, {
        id,
        conversation_id: id,
        title: conversation.title || '新会话',
        kind: 'conversation' as const,
      }],
    })
  },

  closeTab(tabId) {
    const tabBusy = { ...get().tabBusy }
    delete tabBusy[tabId]
    const tabs = get().openTabs.filter((tab) => tab.id !== tabId)
    const patch: Partial<WorkbenchState> = { openTabs: tabs, tabBusy }
    // 关掉的正是当前开着的那一页 → 落到还开着的会话页签上（没有就回到当前会话）。
    if (get().activeTabId === tabId) {
      const fallback = tabs.find((tab) => tab.kind === 'conversation')
      patch.activeTabId = fallback ? fallback.id : (get().conversation?.conversation_id || '')
    }
    set(patch)
  },

  /**
   * 打开一个子 Agent：**开成页签**（所有者 2026-12-20：
   * 「点击子Agent 打开窗口，应该打开一个和会话一样的Tab 窗口，
   * 而不是���右侧侧边栏打开。」）。
   *
   * 认人靠 `item_key`（后台给的唯一身份），**不靠 task_id**——
   * 不同轮次可以都叫 "T1"，认错就等于把别的子 Agent 的结果摆出来。
   */
  openAgentTab(agentKey) {
    const key = String(agentKey || '').trim()
    if (!key) return
    const items = (get().conversationSubtasks || []) as any[]
    const item = items.find((entry) => String(entry?.item_key || '') === key)
    const conversationId = get().conversation?.conversation_id || ''
    const id = `agent:${key}`
    const title = item
      ? `${item.role_label || item.role || '子 Agent'}：${item.objective || '看看它干了什么'}`
      : '子 Agent'
    const tabs = get().openTabs
    const exists = tabs.some((tab) => tab.id === id)
    set({
      openTabs: exists
        ? tabs.map((tab) => (tab.id === id ? { ...tab, title } : tab))
        : [...tabs, { id, conversation_id: conversationId, title, kind: 'agent' as const, agent_key: key }],
      activeTabId: id,
      page: 'chat',
    })
  },

  /** 点页签：会话页签切会话；子 Agent 页签只切主窗口摆什么。 */
  activateTab(tabId) {
    const tab = get().openTabs.find((entry) => entry.id === tabId)
    if (!tab) return
    if (tab.kind === 'conversation') {
      const found = get().conversations.find((item) => item.conversation_id === tab.conversation_id)
      void get().openConversation(found || { conversation_id: tab.conversation_id, title: tab.title })
      return
    }
    set({ activeTabId: tab.id, page: 'chat' })
  },

  async openConversation(conversation) {
    if (!conversation || !conversation.conversation_id) return
    const id = conversation.conversation_id
    // 打开会话＝回到会话页：会话的数据只往会话页的 `detail` 槽里写，
    // 别把别的页面（比如任务详情）正在用的那一份冲掉。
    //
    // 模式也跟会话走：这条会话上次是 Plan，切进来还是 Plan（契约 v28 第 28.3 节）。
    // 这条会话没有记过模式（多半是新会话）——默认 Build。
    const rememberedMode = get().conversationModes[id]
    set({
      conversation,
      draftText: '',
      page: 'chat',
      // 打开会话＝切回**会话页签**（子 Agent 页签开着时，主窗口摆的是那个子 Agent）。
      activeTabId: id,
      mode: rememberedMode || 'build',
      // 换会话：刚才那条"先摆上去"的消息不属于这条会话，清掉。
      echoes: [],
      // 换会话：文件树也换（契约 v40 第四十节）——
      // 留着上一条会话的文件会让人以为这一条也碰过它们。
      conversationFiles: [],
      // 待办清单与子任务同理（契约 v42 第四十二节）。
      conversationTodos: [],
      conversationSubtasks: [],
      conversationSubtaskRound: 0,
      // 压缩状态同理（契约 v44 第四十四节）。
      compactStatus: null,
      compactLoading: true,
      compactNote: '',
    })
    const detail = await bridge().call('messages', { conversationId: id })
    await get().loadApprovals(id)
    // 这条会话碰过的文件（契约 v40 第四十节）：进会话就把文件树取回来。
    await get().loadConversationFiles(id)
    // 待办清单与子任务（契约 v42 第四十二节）：进会话就把这两块取回来。
    await get().loadConversationTodos(id)
    await get().loadConversationSubtasks(id)
    // 压缩状态（契约 v44 第四十四节）：进会话就知道这段压过没有。
    await get().loadCompactStatus(id)
    const busy = isBusy(detail?.status)
    set({ detail, busy, tabBusy: { ...get().tabBusy, [id]: busy } })
    get().ensureTab(conversation)
    // 进会话就订阅：回复一产出就自动上屏，不用手点刷新（契约 v24 第 24.7 节）。
    await get().subscribeConversation(id)
  },

  // ------------------------------------------------------ 自动刷新（订阅 + 兜底轮询）
  async subscribeConversation(conversationId) {
    const id = String(conversationId || '').trim()
    if (!id) return
    stopPolling()
    subscribedConversation = id
    try {
      await bridge().stream(id)
    } catch {
      // 推送不可用：退回定点轮询，界面上照样不用手点刷新。
      get().pollConversation(id)
    }
  },

  pollConversation(conversationId) {
    const id = String(conversationId || '').trim()
    if (!id) return
    stopPolling()
    pollTimer = window.setInterval(async () => {
      try {
        const result = await bridge().call('messages', { conversationId: id })
        if (get().conversation?.conversation_id !== id) return
        // 同上：轮询回来的会话数据只在会话页写 `detail`（别把任务详情冲掉）。
        if (get().page !== 'chat') return
        const busy = isBusy(result?.status)
        set({ detail: result, busy, tabBusy: { ...get().tabBusy, [id]: busy } })
        if (!busy) stopPolling()
      } catch {
        /* 这一轮读不到就下一轮再试 */
      }
    }, 1500)
  },

  async more(page, cursor, projectId) {
    if (!cursor) return
    await get().work(async () => {
      const params: Record<string, unknown> = { after: cursor }
      if (page === 'conversations') params.projectId = projectId
      if (['tasks', 'decisions'].includes(page) && projectId) params.project_id = projectId
      const result = await bridge().call(page, params)
      if (page === 'projects') {
        set({ projects: [...get().projects, ...result.items], projectsCursor: result.next_cursor })
      } else if (page === 'conversations') {
        set({
          conversations: [...get().conversations, ...result.items],
          conversationsCursor: result.next_cursor,
        })
      } else {
        set({ detail: [...(get().detail || []), ...result.items], nextCursor: result.next_cursor })
      }
    })
  },

  // ---------------------------------------------------------------- 会话动作
  async loadApprovals(conversationId) {
    if (!conversationId) {
      set({ approvals: [] })
      return
    }
    try {
      const result = await bridge().call('approvals', { thread_id: conversationId })
      const items = result.items || []
      set({
        approvals: items.filter((item: any) => item.thread_id === conversationId && !item.consumed),
      })
    } catch {
      set({ approvals: [] })
    }
  },

  // 这条会话碰过的文件（契约 v40 第四十节）。
  // 取不到就当没有——文件树是"锦上添花"，不许它把会话页带崩。
  async loadConversationFiles(conversationId) {
    const id = String(conversationId || '').trim()
    if (!id) {
      set({ conversationFiles: [] })
      return
    }
    try {
      const result = await bridge().call('conversationFiles', { conversationId: id })
      set({ conversationFiles: result.items || [] })
    } catch {
      set({ conversationFiles: [] })
    }
  },

  // 这条会话的待办清单（契约 v42 第四十二节）。
  // 取不到就当没有——Agent 没报清单时，界面上就不摆这一块。
  async loadConversationTodos(conversationId) {
    const id = String(conversationId || '').trim()
    if (!id) {
      set({ conversationTodos: [] })
      return
    }
    try {
      const result = await bridge().call('conversationTodos', { conversationId: id })
      set({ conversationTodos: result.items || [] })
    } catch {
      set({ conversationTodos: [] })
    }
  },

  // 这条会话里派出去的子任务（契约 v42 第四十二节）。
  async loadConversationSubtasks(conversationId) {
    const id = String(conversationId || '').trim()
    if (!id) {
      set({ conversationSubtasks: [], conversationSubtaskRound: 0 })
      return
    }
    try {
      const result = await bridge().call('conversationSubtasks', { conversationId: id })
      if (get().conversation?.conversation_id !== id) return
      set({
        conversationSubtasks: result.items || [],
        conversationSubtaskRound: Number(result.current_round || 0),
      })
    } catch {
      // Keep the last confirmed status on transient errors.
    }
  },

  // 这条会话的压缩状态（契约 v44 第四十四节）。
  // 取不到就当没有——这一行是"锦上添花"，不许它把会话页带崩。
  async loadCompactStatus(conversationId) {
    const id = String(conversationId || '').trim()
    if (!id) {
      set({ compactStatus: null, compactLoading: false })
      return
    }
    // 取回来之前不说「还没压过」——那是替后台下结论。
    set({ compactLoading: true })
    try {
      const result = await bridge().call('conversationCompact', { conversationId: id })
      set({ compactStatus: result || null })
    } catch {
      set({ compactStatus: null })
    } finally {
      set({ compactLoading: false })
    }
  },

  // 主人手动压一次这段对话（契约 v44 第四十四节）。
  //
  // 压成了说压成了，压不动也说压不动——后台给的那句人话直接摆出来。
  async compactConversation() {
    const conversationId = get().conversation?.conversation_id
    if (!conversationId) {
      await get().work(async () => {
        throw new Error('还没有选会话')
      })
      return
    }
    if (get().compacting) return
    set({ compacting: true, compactNote: '' })
    try {
      const result = await bridge().call('compactConversation', { conversationId })
      set({
        compactStatus: result?.status || null,
        compactNote: String(result?.detail || ''),
      })
    } catch (error) {
      set({ compactNote: String((error as Error)?.message || '压不了') })
    } finally {
      set({ compacting: false })
    }
  },

  async sendAsUser(content) {
    const conversationId = get().conversation?.conversation_id
    if (!conversationId) {
      await get().work(async () => {
        throw new Error('还没有选会话')
      })
      return
    }
    const attachments = [...get().attachments]
    // **主人按下发送，自己那句话立刻上屏**（契约 v36 第 36.3 条）：
    // 不等后台往返、更不等模型回话。
    // 后台把这条消息送回来时，界面认得出它是刚才那句（正文与附件一样），只显示一份。
    const echo = {
      echo_id: crypto.randomUUID(),
      role: 'user',
      content: String(content || ''),
      attachments,
    }
    set({ echoes: [...get().echoes, echo], busy: true })
    await get().work(async () => {
      await bridge().call(
        'sendMessage',
        { conversationId },
        {
          client_request_id: crypto.randomUUID(),
          content,
          use_project_files: false,
          model: get().modelKey || '',
          // 模式与附件（契约 v25 第 25.4 节）：plan＝只出方案；
          // 附件＝项目目录里的相对路径，模型按路径自己读。
          mode: get().mode,
          attachments,
        },
      )
      // 附件清掉，但**缩略图留着**：消息气泡里那张小图还要用。
      set({ draftText: '', attachments: [], attachmentThumbErrors: {} })
      const detail = await bridge().call('messages', { conversationId })
      set({ detail, busy: true })
      await get().reloadConversations()
      // 发出消息就订阅：这一轮回复回来会自动上屏。
      await get().subscribeConversation(conversationId)
    })
  },

  async answerQuestion(question, option) {
    if (option.needsText) {
      // "我来说明"：用输入框里已经写好的那句话（Electron 没有浏览器的 prompt()）。
      const reply = String(get().draftText || '').trim()
      if (!reply) {
        set({ error: '请先在下面的输入框里写一句你要说明的话。' })
        return
      }
      await get().sendAsUser(`我来说明：${reply}`)
      return
    }
    if (option.remember) get().writeHabits({ ...get().habits, [question.type]: option.key })
    await get().sendAsUser(option.answer)
  },

  async decideApproval(approval, decision, optionKey) {
    await get().work(async () => {
      await bridge().call(
        'decideApproval',
        { approvalId: approval.id },
        optionKey ? { decision, option_key: optionKey } : { decision },
      )
      await bridge().call('resumeRun', { runId: approval.thread_id })
      await get().loadApprovals(approval.thread_id)
      const detail = await bridge().call('messages', { conversationId: approval.thread_id })
      const busy = isBusy(detail?.status)
      set({ detail, busy, tabBusy: { ...get().tabBusy, [approval.thread_id]: busy } })
    })
  },

  writeHabits(habits) {
    const next = habits || {}
    try {
      localStorage.setItem('workbench.habits', JSON.stringify(next))
    } catch {
      /* 记不住就算了 */
    }
    set({ habits: next })
  },

  // 审批习惯记在后台（本机数据目录）：设置页看一眼，也能一键清掉。
  async loadApprovalHabits() {
    try {
      const result = await bridge().call('approvalHabits')
      set({
        approvalHabits: result?.items || {},
        approvalStanding: result?.standing || {},
      })
    } catch {
      set({ approvalHabits: {}, approvalStanding: {} })
    }
  },

  async clearApprovalHabits() {
    await get().work(async () => {
      await bridge().call('clearApprovalHabits')
      set({ approvalHabits: {}, approvalStanding: {} })
    })
  },

  setDraftText(text) {
    set({ draftText: text })
  },

  // 工作模式：Build＝正常干活；Plan＝只出方案，不动手（不写文件、不跑命令）。
  //
  // **模式是"每条会话各自一份"**（契约 v28 第 28.3 节）：切的是当前这条会话，
  // 别的会话不受影响；新会话默认用上次那个。
  setMode(mode) {
    const next = mode === 'plan' ? 'plan' : 'build'
    writeLocal('workbench.mode', next)
    const id = get().conversation?.conversation_id || ''
    if (!id) {
      set({ mode: next })
      return
    }
    const conversationModes: Record<string, 'build' | 'plan'> = {
      ...get().conversationModes,
      [id]: next,
    }
    writeLocal('workbench.conversationModes', JSON.stringify(conversationModes))
    set({ mode: next, conversationModes })
  },

  // ---------------------------------------------------------------- 右侧预览面板
  //
  // 点回复里的落盘路径或公开网址 → 右侧面板里**另开一格**看内容
  // （契约 v29 第 29.3 节；多格并存见契约 v33 第 33.4 条）。
  async openPreviewPath(target) {
    const raw = String(target || '').trim()
    if (!raw) return
    const pane = addPreviewPane(get(), {
      kind: 'file',
      title: raw.split(/[\\/]/).pop() || raw,
      target: raw,
    })
    try {
      const projectId = get().project?.project_id
      // 项目内的路径（相对或绝对）都走后台：PDF、Word、图片它都认。
      if (projectId) {
        try {
          const result = await bridge().call('preview', {
            projectId,
            path: raw.replace(/\\/g, '/'),
          })
          updatePreviewPane(get().previewPanes, pane.id, {
            title: result.relative_path || raw,
            content: result.content || '',
            dataUrl: result.data_url || '',
            note: result.note || '',
            truncated: false,
            loading: false,
          })
          return
        } catch (backendError) {
          // 后台读不了（多半是这个文件不在当前项目目录里）：
          // 绝对路径就退回本机自己读——主人自己点开的文件，看得见就行。
          if (!/^[a-zA-Z]:[\\/]/.test(raw) && !raw.startsWith('\\\\')) throw backendError
        }
      }
      // 没有项目：只能本机自己读（这是主人自己点开的文件）。
      const result = await bridge().previewLocalFile(raw)
      updatePreviewPane(get().previewPanes, pane.id, {
        title: result.path.split(/[\\/]/).pop() || result.path,
        content: result.content || '',
        dataUrl: result.dataUrl || '',
        truncated: !!result.truncated,
        loading: false,
      })
    } catch (error) {
      const message = (error as Error)?.message || String(error)
      updatePreviewPane(get().previewPanes, pane.id, { loading: false, error: message })
    }
  },

  // 在右侧抽屉里另开一格看**Agent 的工作清单**（契约 v62 第 61.3 节）。
  // 没派过子 Agent 时也有地方看它——清单是主 Agent 自己列的，跟有没有子 Agent 无关。
  openWorkListPane() {
    const existing = get().previewPanes.find((pane) => pane.kind === 'agent' && !pane.agentTaskId)
    if (existing) {
      set({ previewActiveId: existing.id, previewCollapsed: false })
      return
    }
    const pane = addPreviewPane(get(), {
      kind: 'agent',
      agentTaskId: '',
      title: '工作清单',
      target: 'Agent 的工作清单',
      content: '',
      loading: false,
    })
    set({ previewActiveId: pane.id, previewCollapsed: false })
  },

  // 打开**本次会话的文件**：右栏里的一格（左树右内容，契约 v64 第六十三节）。
  // 已经开着就切回它，不新开一格。
  openSessionFilesPane() {
    const existing = get().previewPanes.find((pane) => pane.kind === 'session-files')
    if (existing) {
      set({ previewActiveId: existing.id, previewCollapsed: false })
      return
    }
    const pane = addPreviewPane(get(), {
      kind: 'session-files',
      title: '会话文件',
      target: '本次会话的文件',
      content: '',
      loading: false,
    })
    set({ previewActiveId: pane.id, previewCollapsed: false })
  },

  async openPreviewUrl(target) {
    const raw = String(target || '').trim()
    if (!raw) return
    const pane = addPreviewPane(get(), {
      kind: 'url',
      title: raw,
      target: raw,
    })
    try {
      const result = await bridge().previewUrl(raw)
      updatePreviewPane(get().previewPanes, pane.id, {
        title: result.title || raw,
        content: result.content || '',
        truncated: !!result.truncated,
        loading: false,
      })
    } catch (error) {
      const message = (error as Error)?.message || String(error)
      updatePreviewPane(get().previewPanes, pane.id, { loading: false, error: message })
    }
  },

  // 关掉**某一格**：别的窗口照旧开着（契约 v33 第 33.4 条）。
  closePreviewPane(id) {
    const panes = get().previewPanes.filter((item) => item.id !== id)
    const active = get().previewActiveId
    set({
      previewPanes: panes,
      // 关掉的就是当前那一格 → 当前页签落到剩下的最后一格
      //（关掉别的页签时，当前的照旧不动）。
      previewActiveId:
        active && active !== id
          ? active
          : panes.length
            ? panes[panes.length - 1].id
            : '',
      // 最后一格也关了 → 右侧面板跟着收走（它本来就是为这些窗口开出来的）。
    })
  },

  // 切到某一页签（契约 v37 第 37.1 条第 3 款）。
  setPreviewActive(id) {
    const target = String(id || '')
    if (!target) return
    if (!get().previewPanes.some((item) => item.id === target)) return
    set({ previewActiveId: target })
  },

  // 拖动面板左边框调宽度（契约 v37 第 37.2 条）：跟着鼠标实时变，并记住。
  setPreviewWidth(width) {
    const value = clampPreviewWidth(width)
    set({ previewWidth: value })
    writeLocal('workbench.previewWidth', String(value))
  },

  // 面板收起／展开：收起只是不看内容，窗口都还在（再点一下就回来）。
  togglePreviewCollapsed() {
    set({ previewCollapsed: !get().previewCollapsed })
  },

  addAttachment(path, absolutePath) {
    const value = String(path || '').trim()
    if (!value) return
    const current = get().attachments
    if (current.includes(value)) return
    const abs = String(absolutePath || '').trim()
    set({
      attachments: [...current, value],
      // 悬停浮窗里给主人看"这个文件到底在哪儿"（契约 v36 第 36.2 条）。
      attachmentAbsPaths: abs
        ? { ...get().attachmentAbsPaths, [value]: abs }
        : get().attachmentAbsPaths,
    })
    // 图片附件顺手取一张缩略图（摆在输入框上方，契约 v32 第 32.2 条）。
    void get().loadAttachmentThumb(value)
  },

  removeAttachment(path) {
    const thumbs = { ...get().attachmentThumbs }
    delete thumbs[path]
    const errors = { ...get().attachmentThumbErrors }
    delete errors[path]
    set({
      attachments: get().attachments.filter((item) => item !== path),
      attachmentThumbs: thumbs,
      attachmentThumbErrors: errors,
    })
  },

  clearAttachments() {
    set({ attachments: [], attachmentThumbs: {}, attachmentThumbErrors: {} })
  },

  async loadAttachmentThumb(path) {
    const projectId = get().project?.project_id
    const value = String(path || '').trim()
    if (!projectId || !value) return
    if (!/\.(png|jpe?g|gif|webp|bmp)$/i.test(value)) return
    try {
      const result = await bridge().call('projectImage', { projectId, path: value })
      const dataUrl = String(result?.data_url || '')
      if (!dataUrl) return
      const errors = { ...get().attachmentThumbErrors }
      delete errors[value]
      set({
        attachmentThumbs: { ...get().attachmentThumbs, [value]: dataUrl },
        attachmentThumbErrors: errors,
      })
    } catch (error) {
      // 取不到缩略图不拦着附件（照样能发出去），但**要让人知道为什么**：
      // 主人反馈过"发了图片看不到缩略图"——原来这里一声不吭，
      // 界面上只剩一个文件牌，看不出是图还是别的。
      const message = String((error as Error)?.message || '').trim()
      set({
        attachmentThumbErrors: {
          ...get().attachmentThumbErrors,
          [value]: message && message !== 'AUTH_EXPIRED' ? message : '缩略图取不到',
        },
      })
    }
  },

  async importAttachment(input) {
    const projectId = get().project?.project_id
    if (!projectId) throw new Error('先选一个项目，才能加附件')
    const result = await bridge().call(
      'importAttachment',
      { projectId },
      { filename: input.filename, content_base64: input.content_base64 },
    )
    // 后台把文件收进项目的「附件」目录，回一个项目内相对路径。
    // 模型只看这个相对路径，看不到电脑上的绝对路径；
    // 完整路径只给**界面**（悬停浮窗里告诉主人文件在哪儿，契约 v36 第 36.2 条）。
    get().addAttachment(result?.relative_path || '', result?.absolute_path || '')
  },

  async attachFromComputer() {
    const picked = await bridge().chooseUpload()
    const content = picked?.content_base64
    if (!content) return
    await get().work(async () => {
      await get().importAttachment({
        filename: picked?.filename || '附件',
        content_base64: content,
      })
    })
  },

  async attachFromClipboard() {
    const files = await bridge().readClipboardFiles()
    if (!files?.length) {
      set({ error: '剪贴板里没有图片或文件' })
      return
    }
    await get().work(async () => {
      // 一个一个收：某一个重复了（如「此文件已上传」），**后面的照样收**。
      let firstError = ''
      for (const file of files) {
        const content = file.content_base64
        if (!content) continue
        try {
          await get().importAttachment({
            filename: file.filename || '附件',
            content_base64: content,
          })
        } catch (error) {
          if (!firstError) firstError = (error as Error)?.message || String(error)
        }
      }
      if (firstError) throw new Error(firstError)
    })
  },

  async loadTaskDetail(taskId) {
    // 只取数据，不往 detail 里塞：调用方多半会顺手切页面，
    // 这里先写 detail 会让"列表页"渲染时拿到一个对象而不是数组（列表页按数组渲染）。
    return loadTaskDetail(taskId)
  },

  // ---------------------------------------------------------------- 各页动作
  async createProject(input) {
    await get().work(async () => {
      const created = await bridge().call('createProject', {}, {
        client_request_id: crypto.randomUUID(),
        name: input.name,
        note: input.note,
        root: input.root || null,
      })
      const result = await bridge().call('projects')
      set({ projects: result.items, projectsCursor: result.next_cursor })
      await get().setProject(created)
    })
  },

  async bindProjectFolder(input) {
    await get().work(async () => {
      const result = await bridge().call(
        'bindProjectFolder',
        { projectId: input.projectId },
        {
          client_request_id: crypto.randomUUID(),
          path: input.path,
          migrate: input.migrate,
        },
      )
      const list = await bridge().call('projects')
      set({ projects: list.items, projectsCursor: list.next_cursor })
      if (get().project?.project_id === input.projectId) {
        set({ project: result.project })
      }
    })
  },

  async createConversation() {
    await get().work(async () => {
      const projectId = get().project?.project_id
      if (!projectId) return
      const created = await bridge().call(
        'createConversation',
        { projectId },
        { client_request_id: crypto.randomUUID() },
      )
      await get().reloadConversations()
      await get().openConversation(created)
    })
  },

  async renameConversation(title) {
    await get().work(async () => {
      const conversation = get().conversation
      if (!conversation) return
      const trimmed = title.trim()
      if (!trimmed) throw new Error('会话名称不能为空')
      const updated = await bridge().call(
        'renameConversation',
        { conversationId: conversation.conversation_id },
        { title: trimmed },
      )
      set({ conversation: updated, renaming: null })
      await get().reloadConversations()
    })
  },

  async startTaskDraft() {
    const conversation = get().conversation
    if (!conversation) return
    const items = [...((get().detail?.items || []) as any[])].reverse().find((item) => item.role === 'user')
    const draft = {
      conversationId: conversation.conversation_id,
      requestId: crypto.randomUUID(),
      request_text: items?.content || '',
      title: conversation.title || (items?.content || '').slice(0, 40) || '新会话任务',
      objective: '',
      criteria: '',
      constraints: '',
    }
    set({ draft, page: 'task-draft' })
  },

  // 任务独立新建（契约 v24 第 24.1 节）：不经过对话也能起一个任务。
  startStandaloneTaskDraft() {
    const project = get().project
    if (!project) {
      set({ error: '先选一个项目再建立任务：任务要落在项目上，产物才有地方放。' })
      return
    }
    set({
      draft: {
        conversationId: '',
        requestId: crypto.randomUUID(),
        request_text: '',
        title: '',
        objective: '',
        criteria: '',
        constraints: '',
      },
      page: 'task-draft',
    })
  },

  // 暂停这次推进（停掉后续派发；在途的动作仍需核对实际结果）。
  async stopContinuation(continuationId) {
    await get().work(async () => {
      const taskId = get().detail?.task?.task_id
      const item = await bridge().call('continuations', { taskId })
      const current = (item || []).find((entry: any) => entry.continuation_id === continuationId)
      await bridge().call(
        'stopContinuation',
        { continuationId },
        {
          client_request_id: crypto.randomUUID(),
          expected_version: current?.version || 1,
        },
      )
      if (taskId) set({ detail: await loadTaskDetail(taskId) })
    })
  },

  // 恢复这次推进（只在"等你处理"且已给出结论之后可用）。
  async resumeContinuation(continuationId) {
    await get().work(async () => {
      const taskId = get().detail?.task?.task_id
      const item = await bridge().call('continuations', { taskId })
      const current = (item || []).find((entry: any) => entry.continuation_id === continuationId)
      await bridge().call(
        'resumeContinuation',
        { continuationId },
        {
          client_request_id: crypto.randomUUID(),
          expected_version: current?.version || 1,
          decision_ref: '界面上的恢复操作：主人在任务详情里点了恢复',
        },
      )
      if (taskId) set({ detail: await loadTaskDetail(taskId) })
    })
  },

  async createTask(input) {
    await get().work(async () => {
      const created = await bridge().call('createTask', {}, input)
      set({ draft: null, page: 'task-detail' })
      set({ detail: await loadTaskDetail(created.task_id) })
    })
  },

  async requestStart(taskId, kind, modelKey, decisionId, executionMode) {
    await get().work(async () => {
      await bridge().call(
        'requestStart',
        { taskId },
        {
          client_request_id: crypto.randomUUID(),
          kind,
          ...(decisionId ? { decision_id: decisionId } : {}),
          model_key: modelKey,
          // 执行方式（业务上的一个选择）：默认「按计划执行」。
          execution_mode: executionMode === 'agent' ? 'agent' : 'plan',
        },
      )
      set({ detail: await loadTaskDetail(taskId) })
    })
  },

  async releaseStart(requestId, basis) {
    await get().work(async () => {
      const trimmed = basis.trim()
      if (!trimmed) throw new Error('放行依据必须填写。')
      const taskId = get().detail?.task?.task_id
      const outcome = await bridge().call('releaseStart', { requestId }, { basis: trimmed })
      set({ detail: { ...(await loadTaskDetail(taskId)), release: outcome } })
    })
  },

  async approveWrite(taskId) {
    await get().work(async () => {
      await bridge().call('approveWrite', { taskId })
      set({ detail: await loadTaskDetail(taskId) })
    })
  },

  async stopRun(runId) {
    await get().work(async () => {
      await bridge().call('stopRun', { runId })
      const taskId = get().detail?.task?.task_id
      if (taskId) set({ detail: await loadTaskDetail(taskId) })
      else set({ busy: false })
    })
  },

  // 归档与软删（契约 v46 第四十五节）：归档不是删除，删除是留痕的软删。
  async archiveTask(taskId) {
    await get().work(async () => {
      await bridge().call('archiveTask', { taskId })
      if (get().page === 'task-detail') set({ detail: await loadTaskDetail(taskId) })
      else await get().refresh()
    })
  },

  async unarchiveTask(taskId) {
    await get().work(async () => {
      await bridge().call('unarchiveTask', { taskId })
      if (get().page === 'task-detail') set({ detail: await loadTaskDetail(taskId) })
      else await get().refresh()
    })
  },

  async deleteTask(taskId) {
    await get().work(async () => {
      await bridge().call('deleteTask', { taskId })
      if (get().page === 'task-detail') set({ detail: await loadTaskDetail(taskId) })
      else await get().refresh()
    })
  },

  async restoreTask(taskId) {
    await get().work(async () => {
      await bridge().call('restoreTask', { taskId })
      if (get().page === 'task-detail') set({ detail: await loadTaskDetail(taskId) })
      else await get().refresh()
    })
  },

  async reviseTask(taskId, progress, spec) {
    await get().work(async () => {
      const updated = await bridge().call(
        'reviseTask',
        { taskId },
        {
          client_request_id: crypto.randomUUID(),
          expected_task_version: progress.task_version,
          spec,
        },
      )
      set({ detail: { taskId, progress: updated }, page: 'task-revise' })
    })
  },

  async recordDecision(input) {
    await get().work(async () => {
      const conclusion = input.conclusion.trim()
      const basis = input.basis.trim()
      if (!conclusion || !basis) throw new Error('结论与依据都必须填写。')
      await bridge().call(
        'recordDecision',
        { taskId: input.taskId },
        {
          client_request_id: crypto.randomUUID(),
          run_id: input.runId,
          question: input.question.trim() || '',
          conclusion,
          basis,
        },
      )
      set({ detail: await loadTaskDetail(input.taskId), page: 'task-detail' })
    })
  },

  async acceptDelivery(input) {
    await get().work(async () => {
      await bridge().call(
        'acceptDelivery',
        { deliveryId: input.deliveryId },
        {
          expected_task_version: input.expectedTaskVersion,
          accept_with_limits: input.acceptWithLimits,
          note: input.note,
        },
      )
      set({ detail: await bridge().call('deliveryReview', { deliveryId: input.deliveryId }) })
    })
  },

  async openDeliveryReview(deliveryId) {
    await get().work(async () => {
      set({ detail: await bridge().call('deliveryReview', { deliveryId }), page: 'delivery-review' })
    })
  },

  async publishKnowledge(candidateId, basis, reason) {
    await get().work(async () => {
      await bridge().call(
        'publishKnowledge',
        { candidateId },
        {
          approver: get().identity?.principal,
          approved_at: new Date().toISOString(),
          basis: basis.trim(),
          reason: reason.trim(),
        },
      )
      set({ detail: await bridge().call('knowledgeCandidate', { candidateId }) })
    })
  },

  async revokeKnowledge(candidateId, basis, reason) {
    await get().work(async () => {
      await bridge().call(
        'revokeKnowledge',
        { candidateId },
        {
          approver: get().identity?.principal,
          approved_at: new Date().toISOString(),
          basis: basis.trim(),
          reason: reason.trim(),
        },
      )
      set({ detail: await bridge().call('knowledgeCandidate', { candidateId }) })
    })
  },

  async loadKnowledgeTasks() {
    await get().work(async () => {
      const result = await bridge().call('tasks', {})
      const items = (result?.items || []).map((item: any) => ({
        task_id: item.task_id,
        title: item.title || item.task_id,
      }))
      set({ knowledgeTasks: items })
    })
  },

  async proposeKnowledge(input) {
    await get().work(async () => {
      // 来源留空：产品自己取这个任务最近一次已结束的运行当来源。
      await bridge().call('proposeKnowledge', {}, {
        task_id: input.taskId,
        title: input.title.trim(),
        statement: input.statement.trim(),
      })
      const candidates = (await bridge().call('knowledgeCandidates')).items
      const experiences = (await bridge().call('knowledgeExperiences')).items
      set({ detail: { candidates, experiences } })
    })
  },

  async trialKnowledge(input) {
    await get().work(async () => {
      await bridge().call('trialKnowledge', { candidateId: input.candidateId }, {
        task_id: input.taskId,
        reason: input.reason.trim(),
      })
      set({
        detail: await bridge().call('knowledgeCandidate', { candidateId: input.candidateId }),
        knowledgeTrials: await bridge().call('knowledgeTrials', { candidateId: input.candidateId }),
      })
    })
  },

  async loadKnowledgeTrials(candidateId) {
    await get().work(async () => {
      set({ knowledgeTrials: await bridge().call('knowledgeTrials', { candidateId }) })
    })
  },

  async createUpload(file, consent, projectId) {
    await get().work(async () => {
      await bridge().call('createUpload', {}, {
        ...file,
        content_type: 'application/octet-stream',
        consent,
        // 资料挂项目（契约 v24 第 24.3 节）：不挂就是个人草稿。
        project_id: projectId || '',
      })
      set({ uploadFile: null, page: 'materials' })
      set({ detail: (await bridge().call('uploads')).items })
    })
  },

  async revokeUpload(uploadId, reason) {
    await get().work(async () => {
      await bridge().call('revokeUpload', { uploadId }, { reason: reason.trim() })
      const item = get().detail
      set({
        detail: { ...item, deletions: await bridge().call('deletions', { uploadId }) },
        page: 'material-detail',
      })
    })
  },

  async downloadOriginal(uploadId, filename) {
    await get().work(async () => {
      const saved = await bridge().downloadUpload(uploadId, filename)
      if (saved.saved) set({ detail: { ...get().detail, savedAs: saved.filename } })
    })
  },

  async openMaterialDetail(uploadId) {
    await get().work(async () => {
      const upload = await bridge().call('upload', { uploadId })
      const deletions = await bridge().call('deletions', { uploadId })
      set({ page: 'material-detail', detail: { ...upload, deletions } })
    })
  },

  async chooseUploadFile() {
    try {
      const file = await bridge().chooseUpload()
      set({ uploadFile: file })
    } catch (error) {
      set({ error: (error as Error).message || String(error) })
    }
  },

  async chooseFolderPath() {
    return (await bridge().chooseFolder()) || ''
  },

  async proposeWrite(projectId, relativePath, expectedDigest, content) {
    await get().work(async () => {
      const proposal = await bridge().call('proposal', { projectId }, {
        client_request_id: crypto.randomUUID(),
        relative_path: relativePath,
        expected_digest: expectedDigest,
        content,
      })
      set({ detail: { proposal }, page: 'write-review' })
    })
  },

  async applyProposal(proposalId) {
    await get().work(async () => {
      const receipt = await bridge().call('applyProposal', { proposalId })
      set({ detail: { receipt }, page: 'write-receipt' })
    })
  },

  async testProvider(input) {
    await get().work(async () => {
      const result = await bridge().call('testProvider', {}, input)
      set({ settings: { ...get().settings, providerTest: result } })
    })
  },

  async saveCredential(input) {
    await get().work(async () => {
      const saved = await bridge().call('setCredential', {}, { ...input, persist: false })
      const settings = get().settings
      set({
        settings: {
          ...settings,
          providerTest: { ok: true, models: [], error: '', latency_ms: 0, saved },
        },
      })
      const draft = settings.drafts[settings.providerKey]
      if (draft) {
        set({
          settings: {
            ...get().settings,
            drafts: { ...get().settings.drafts, [settings.providerKey]: { ...draft, apiKey: '' } },
          },
        })
      }
      await get().loadModels()
    })
  },

  async clearCredential(provider) {
    await get().work(async () => {
      await bridge().call('clearCredential', { provider })
      set({ settings: { ...get().settings, providerTest: null } })
      await get().loadModels()
    })
  },

  async testModel(input) {
    await get().work(async () => {
      const result = await bridge().call('testModel', {}, input)
      set({ settings: { ...get().settings, modelTest: result } })
    })
  },

  async registerModel(input) {
    await get().work(async () => {
      const created = await bridge().call('registerModel', {}, input)
      set({
        settings: {
          ...get().settings,
          modelTest: { ok: true, reply: `已加入模型列表：${created.model || created.key}`, latency_ms: 0 },
        },
      })
      await get().loadModels()
      get().setModelKey(created.key || '')
    })
  },

  // ---------------------------------------------------------------- 启动
  async bootstrap() {
    try {
      bridge().onStream((payload) => {
        // 主进程推来的会话状态：内容或状态变了就更新消息区。
        const state = get()
        if (!payload) return
        if (payload.type === 'conversation' && payload.payload) {
          const data = payload.payload
          if (!state.conversation || data.conversation_id !== state.conversation.conversation_id) return
          // `detail` 这一个槽会被不同页面共用（会话页放会话数据，任务页放任务数据）。
          // 会话推送只准在会话页写这个槽——否则一条迟到的推送会把任务详情冲掉，
          // 界面上就变成"任务进度取不到了"。
          if (state.page !== 'chat') return
          set({ detail: data, busy: isBusy(data.status) })
          void get().loadApprovals(data.conversation_id)
          // 待办清单与子任务也跟着刷新（契约 v42 第四十二节）：
          // Agent 干活时会改清单，条目要能一条条从"待办"变成"进行中"。
          void get().loadConversationTodos(data.conversation_id)
          void get().loadConversationSubtasks(data.conversation_id)
          // 压缩状态也跟着刷新（契约 v44 第四十四节）：
          // 自动压缩随时可能发生，界面上那句"这段已经压过"要跟着变。
          void get().loadCompactStatus(data.conversation_id)
          return
        }
        if (payload.type === 'end') {
          // 推送流到头了：稍后自动重订，界面上不用手点刷新。
          stopPolling()
          const id = subscribedConversation
          if (!id) return
          window.setTimeout(() => {
            void get().subscribeConversation(id)
          }, 1200)
          return
        }
        if (payload.type === 'error') {
          // 推送出错：退回定点轮询，事情照样自己往前走。
          const id = subscribedConversation
          if (id) get().pollConversation(id)
        }
      })
    } catch {
      /* 推送不可用时退回轮询 */
    }
    try {
      // 后台的生死（契约 v67 第六十七节）：
      // 崩了 → 消息区提示一句；拉起来了 → 自己接回去（重新订阅、重新取数）。
      bridge().onBackendStatus((payload) => {
        const state = payload?.state
        const message = String(payload?.message || '')
        if (state === 'exited') {
          set({ backendNotice: message || '后台服务已停止，正在自动重新拉起…', backendState: 'recovering' })
          return
        }
        if (state === 'failed') {
          set({ backendNotice: message || '后台服务没能自动拉起，请重启工作台。', backendState: 'failed' })
          return
        }
        if (state === 'restarted') {
          set({ backendNotice: message || '后台服务已重新拉起，正在恢复连接…', backendState: 'recovering' })
          void (async () => {
            try {
              // 重新订阅：旧的那条推送是跟着崩掉的后台走的，早断了。
              const id = get().conversation?.conversation_id || ''
              if (id) await get().subscribeConversation(id)
              await get().refresh()
              set({ backendNotice: '', backendState: 'ok' })
            } catch {
              set({ backendNotice: '后台服务已重新拉起，但界面还没接回去，请稍后再试。', backendState: 'failed' })
            }
          })()
        }
      })
    } catch {
      /* 桥不提供后台状态时不影响别的功能 */
    }
    try {
      const info = await bridge().runtimeInfo()
      if (info?.updateHint) set({ updateHint: info.updateHint })
      if (info?.startupError) set({ error: info.startupError })
      const session = await bridge().launchSession()
      if (session?.token && session?.tenant) {
        const epoch = get().epoch
        const profile = await bridge().connect({ tenant: session.tenant, token: session.token })
        if (epoch !== get().epoch) {
          await bridge().disconnect()
          return
        }
        set({ identity: profile, page: 'projects' })
        const result = await bridge().call('projects')
        set({ projects: result.items, projectsCursor: result.next_cursor })
        await get().loadModels()
        return
      }
    } catch (error) {
      const message = (error as Error).message || String(error)
      if (!/AUTH_EXPIRED/.test(message)) {
        set({ error: message.replace(/^Error invoking remote method '[^']+': Error: /, '') })
      }
    }
  },
}))

// 任务详情一次取齐：任务本体、运行、进度、推进请求、已落档的人的结论、推进配置，
// 以及**产出**（每个运行的交付与检查结论）——主人要能一眼看到"做完了什么"。
export async function loadTaskDetail(taskId: string) {
  const runs = (await bridge().call('runs', { taskId })).items
  const outputs = await Promise.all(
    runs.map(async (run: any) => {
      try {
        const deliveries = await bridge().call('deliveries', { runId: run.run_id })
        return { run_id: run.run_id, deliveries: deliveries || [] }
      } catch {
        // 这一轮还没有交付记录：如实当成空，不让整页取不到。
        return { run_id: run.run_id, deliveries: [] }
      }
    }),
  )
  // 步骤清单（契约 v42 第四十二节）：任务走到第几步了。
  // 取不到就当没有步骤——没有计划就没有步骤，界面不摆编出来的清单。
  let steps: any[] = []
  try {
    steps = (await bridge().call('taskSteps', { taskId }))?.items || []
  } catch {
    steps = []
  }
  return {
    task: await bridge().call('task', { taskId }),
    runs,
    outputs,
    steps,
    progress: await bridge().call('progress', { taskId }),
    starts: await bridge().call('startRequests', { taskId }),
    decisions: await bridge().call('taskDecisions', { taskId }),
    continuations: (await bridge().call('continuations', { taskId })) || [],
  }
}
