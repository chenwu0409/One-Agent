import * as React from 'react'
import { ChevronDown, ChevronRight, Plus, Square } from 'lucide-react'

import { cn } from '@/lib/utils'
import { mdToHtml } from '@/lib/markdown'
import { bridge } from '@/lib/bridge'
import { useWorkbench, modelOptionsOf, questionOf, type Question } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { Select } from '@/components/ui/select'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { SmallText } from '@/components/common/blocks'
import { RevealText } from './reveal-text'

// 揭示过的内容不重复揭示；键里带会话，换一条会话重新揭示。
const revealedKeys = new Set<string>()

function pendingQuestionOf(items: any[]): Question | null {
  for (let index = items.length - 1; index >= 0; index -= 1) {
    const item = items[index]
    if (item.role !== 'assistant') return null
    return questionOf(item.content)
  }
  return null
}

function QuestionCard({ question }: { question: Question }) {
  const habits = useWorkbench((s) => s.habits)
  const answerQuestion = useWorkbench((s) => s.answerQuestion)
  const habit = habits[question.type] || ''

  return (
    <div data-testid="question-card" className="mb-3 rounded-lg border border-border bg-card p-4">
      <div className="mb-1.5 text-xs font-extrabold tracking-wide text-info">需要你拍板</div>
      <div className="mb-3 whitespace-pre-wrap leading-relaxed text-foreground">{question.question}</div>
      <div className="mb-2 flex flex-wrap gap-2">
        {question.options.map((option) => {
          const remembered = Boolean(habit) && habit === option.key
          return (
            <Button
              key={option.key}
              variant={remembered ? 'default' : 'outline'}
              size="sm"
              onClick={() => void answerQuestion(question, option)}
            >
              {option.label}
              {remembered ? '（已记住）' : ''}
            </Button>
          )
        })}
      </div>
      {habit ? null : (
        <SmallText>选完就记下你的习惯；以后同类问题把这一项排在最前，不再重复提醒。</SmallText>
      )}
      <SmallText>也可以直接在下面输入框里写一句话回答。</SmallText>
    </div>
  )
}

// 「做了什么」：默认收起，展开才看（契约 v25 第 25.3 节）。
// 内容来自后台给的这一段的过程明细：思考、读文件、Shell、检索……
function ProcessDetail({ actions }: { actions: any[] }) {
  return (
    <div data-testid="process-detail" className="mt-2 space-y-1.5">
      {actions.map((item: any, index: number) => (
        <div key={index} className="rounded border border-border bg-background/70 px-2.5 py-1.5 text-[13px]">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-foreground">
              {item.kind === 'thinking' ? '思考' : item.name || '工具'}
            </span>
            {item.status ? (
              <span className="text-muted-foreground">{item.status}</span>
            ) : null}
          </div>
          {item.detail ? (
            <div className="mt-0.5 break-words text-muted-foreground">{item.detail}</div>
          ) : null}
        </div>
      ))}
    </div>
  )
}

function ProcessBlock({ actions }: { actions: any[] }) {
  const [open, setOpen] = React.useState(false)
  if (!actions?.length) return null
  const tools = actions.filter((item: any) => item.kind === 'tool').length
  return (
    <div data-testid="process-block" className="mt-2 border-t border-border/70 pt-2">
      <button
        type="button"
        data-testid="process-toggle"
        onClick={() => setOpen(!open)}
        className="flex items-center gap-1.5 text-[13px] font-semibold text-muted-foreground hover:text-foreground"
      >
        {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
        做了什么（{actions.length} 步{tools ? `，其中 ${tools} 次工具操作` : ''}）
      </button>
      {open ? <ProcessDetail actions={actions} /> : null}
    </div>
  )
}

// 「正在做什么」：这一轮**还没落成正文**的那一段过程明细，实时显示
// （契约 v26 第 26.1 节）。默认收起——主人想看才展开。
function LiveProcessBlock({ actions }: { actions: any[] }) {
  const [open, setOpen] = React.useState(false)
  if (!actions?.length) return null
  const tools = actions.filter((item: any) => item.kind === 'tool').length
  return (
    <div
      data-testid="live-process-block"
      className="mt-2 rounded-lg border border-dashed border-border bg-muted/40 px-3 py-2"
    >
      <button
        type="button"
        data-testid="live-process-toggle"
        onClick={() => setOpen(!open)}
        className="flex items-center gap-1.5 text-[13px] font-semibold text-muted-foreground hover:text-foreground"
      >
        {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
        正在做什么（{actions.length} 步{tools ? `，其中 ${tools} 次工具操作` : ''}）
      </button>
      {open ? <ProcessDetail actions={actions} /> : null}
    </div>
  )
}

const IMAGE_EXT = /\.(png|jpe?g|gif|webp|bmp|svg)$/i

// 粘贴进来的文件读成 base64（界面这一侧读，主进程与后台都不碰原始路径）。
function readFileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const text = String(reader.result || '')
      const comma = text.indexOf(',')
      resolve(comma >= 0 ? text.slice(comma + 1) : text)
    }
    reader.onerror = () => reject(new Error('读取粘贴内容失败'))
    reader.readAsDataURL(file)
  })
}

// 「+」里的挑文件：从当前项目的目录里挑（相对路径）。
// 挑中的文件随消息一起给模型，模型按路径自己读。
function AttachmentPicker({
  open,
  imagesOnly,
  onClose,
}: {
  open: boolean
  imagesOnly: boolean
  onClose: () => void
}) {
  const project = useWorkbench((s) => s.project)
  const addAttachment = useWorkbench((s) => s.addAttachment)
  const attachFromComputer = useWorkbench((s) => s.attachFromComputer)
  const [dir, setDir] = React.useState('')
  const [items, setItems] = React.useState<any[]>([])
  const [error, setError] = React.useState('')

  const load = React.useCallback(
    async (path: string) => {
      if (!project?.project_id) return
      try {
        const result = await bridge().call('files', {
          projectId: project.project_id,
          path,
        })
        setItems(result?.items || [])
        setDir(path || '')
        setError('')
      } catch (err) {
        setItems([])
        setError((err as Error)?.message || String(err))
      }
    },
    [project?.project_id],
  )

  React.useEffect(() => {
    if (open) void load('')
  }, [open, load])

  if (!project?.folder_bound) {
    return (
      <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>挑一个文件</DialogTitle>
            <DialogDescription>
              当前项目没有绑定目录，附件没有地方放——先到项目页绑定一个目录再来挑。
            </DialogDescription>
          </DialogHeader>
        </DialogContent>
      </Dialog>
    )
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>{imagesOnly ? '挑一张图片' : '挑一个文件'}</DialogTitle>
          <DialogDescription>
            挑的是当前项目目录里的文件（{dir || '项目根目录'}）。它会随这条消息一起给模型。
          </DialogDescription>
        </DialogHeader>
        {dir ? (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              const parts = dir.split('/')
              parts.pop()
              void load(parts.join('/'))
            }}
          >
            返回上级目录
          </Button>
        ) : null}
        <Button
          variant="outline"
          size="sm"
          data-testid="picker-from-computer"
          onClick={() => {
            void attachFromComputer().then(() => onClose())
          }}
        >
          从电脑任意路径选一个
        </Button>
        {error ? <SmallText>{error}</SmallText> : null}
        <div className="max-h-[360px] space-y-1 overflow-auto">
          {items
            .filter((item: any) =>
              imagesOnly
                ? item.kind !== 'directory' && IMAGE_EXT.test(String(item.name || ''))
                : true,
            )
            .map((item: any) => (
              <button
                key={item.relative_path}
                type="button"
                data-testid={`attach-${item.relative_path}`}
                className="flex w-full items-center justify-between rounded border border-border px-3 py-2 text-left text-sm hover:bg-accent"
                onClick={() => {
                  if (item.kind === 'directory') {
                    void load(item.relative_path)
                    return
                  }
                  addAttachment(item.relative_path)
                  onClose()
                }}
              >
                <span className="truncate">{item.name}</span>
                <span className="text-[13px] text-muted-foreground">
                  {item.kind === 'directory' ? '目录' : '文件'}
                </span>
              </button>
            ))}
          {!items.length ? <SmallText>这个目录里没有可挑的文件。</SmallText> : null}
        </div>
      </DialogContent>
    </Dialog>
  )
}

function ApprovalCard({ approval }: { approval: any }) {
  const decideApproval = useWorkbench((s) => s.decideApproval)
  const items = approval.items || []
  const text = items.length
    ? items
        .map((item: any) => `${item.tool}：${item.summary || item.reason || '（没有说明）'}`)
        .join('\n')
    : '后台要你确认一步动作。'
  // 选项由后台派生（契约 v25）：界面照着摆，不自己臆造。
  const options: any[] = Array.isArray(approval.options) ? approval.options : []

  return (
    <div data-testid="approval-card" className="mb-3 rounded-lg border border-warning-border bg-warning-surface p-4">
      <div className="mb-1.5 text-xs font-extrabold tracking-wide text-warning">这一步等你批</div>
      <div className="mb-3 whitespace-pre-wrap leading-relaxed text-foreground">{text}</div>
      {options.length ? (
        <div className="mb-2 flex flex-col gap-2" data-testid="approval-options">
          {options.map((option: any) => (
            <div key={option.key} className="flex flex-col gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  size="sm"
                  variant={option.recommended ? 'default' : 'outline'}
                  data-testid={`approval-option-${option.key}`}
                  onClick={() => void decideApproval(approval, option.decision || 'approve', option.key)}
                >
                  {option.label}
                  {option.recommended ? '（按你的习惯）' : ''}
                </Button>
              </div>
              {option.hint ? <SmallText>{option.hint}</SmallText> : null}
            </div>
          ))}
        </div>
      ) : (
        <div className="mb-2 flex flex-wrap gap-2">
          <Button size="sm" onClick={() => void decideApproval(approval, 'approve')}>
            允许一次
          </Button>
          <Button size="sm" variant="outline" onClick={() => void decideApproval(approval, 'reject')}>
            拒绝
          </Button>
        </div>
      )}
      <SmallText>批完就从断点接着往下做，不用重开一轮。</SmallText>
    </div>
  )
}

export function ChatPanel() {
  const identity = useWorkbench((s) => s.identity)
  const project = useWorkbench((s) => s.project)
  const conversation = useWorkbench((s) => s.conversation)
  const detail = useWorkbench((s) => s.detail)
  const busy = useWorkbench((s) => s.busy)
  const approvals = useWorkbench((s) => s.approvals)
  const draftText = useWorkbench((s) => s.draftText)
  const chatTask = useWorkbench((s) => s.chatTask)
  const modelKey = useWorkbench((s) => s.modelKey)
  const catalog = useWorkbench((s) => s.catalog)
  const modelOptions = React.useMemo(() => modelOptionsOf(catalog), [catalog])
  const setModelKey = useWorkbench((s) => s.setModelKey)
  const setDraftText = useWorkbench((s) => s.setDraftText)
  const mode = useWorkbench((s) => s.mode)
  const setMode = useWorkbench((s) => s.setMode)
  const attachments = useWorkbench((s) => s.attachments)
  const removeAttachment = useWorkbench((s) => s.removeAttachment)
  const attachFromComputer = useWorkbench((s) => s.attachFromComputer)
  const attachFromClipboard = useWorkbench((s) => s.attachFromClipboard)
  const importAttachment = useWorkbench((s) => s.importAttachment)
  const [picker, setPicker] = React.useState({ open: false, imagesOnly: false })
  const sendAsUser = useWorkbench((s) => s.sendAsUser)
  const startTaskDraft = useWorkbench((s) => s.startTaskDraft)
  const createConversation = useWorkbench((s) => s.createConversation)
  const loadTaskDetail = useWorkbench((s) => s.loadTaskDetail)
  const setPage = useWorkbench((s) => s.switchPage)

  const scrollRef = React.useRef<HTMLDivElement | null>(null)
  const stickRef = React.useRef(true)
  const [localDraft, setLocalDraft] = React.useState(draftText)

  const canRun = (identity?.scopes || []).includes('run')
  const items: any[] = detail?.items || []
  // 这一轮还没落成正文的过程明细（后台实时推过来）。
  const liveActions: any[] = detail?.live_actions || []

  // 内容变多时贴着底部；用户自己往上翻时不抢他的位置。
  React.useEffect(() => {
    const box = scrollRef.current
    if (!box) return
    if (stickRef.current) box.scrollTop = box.scrollHeight
  }, [detail, busy])

  const onScroll = () => {
    const box = scrollRef.current
    if (!box) return
    stickRef.current = box.scrollHeight - box.scrollTop - box.clientHeight < 60
  }

  const send = async () => {
    const content = localDraft.trim()
    if (!content) {
      useWorkbench.setState({ error: '请先写下要问的内容' })
      return
    }
    setLocalDraft('')
    setDraftText('')
    await sendAsUser(content)
  }

  const question = conversation ? pendingQuestionOf(items) : null

  return (
    <div data-testid="chat-main" className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-border bg-background shadow-float">
      <div className="flex items-baseline gap-3 border-b border-border px-6 py-4">
        <h1 className="text-lg font-bold text-foreground">
          {conversation ? conversation.title || '新会话' : '选择一条会话'}
        </h1>
        <SmallText>当前项目：{project?.name || ''} · 会话不会跨项目混用</SmallText>
      </div>

      <div className="flex flex-wrap items-center gap-2 border-b border-border px-6 py-3">
        {/* 刷新按钮撤掉了（所有者 2026-12-13 原话）：后台一有变化就自动上屏。
            改名入口也撤掉了——点面包屑上的会话名就能改。 */}
        {conversation && canRun ? (
          <Button variant="outline" size="sm" onClick={() => void startTaskDraft()}>
            核对任务草案
          </Button>
        ) : null}
        {/* 新建会话的入口跟着会话一起放在主区（契约 v26 第 26.4 节）：
            会话列表从左下角搬走后，起一条新会话也不该再去侧栏找。 */}
        {canRun ? (
          <Button
            variant="outline"
            size="sm"
            data-testid="chat-new-conversation"
            onClick={() => void createConversation()}
          >
            新建会话
          </Button>
        ) : null}
      </div>

      {chatTask ? (
        <div className="flex items-center justify-between gap-4 border-b border-border bg-muted/60 px-6 py-3">
          <SmallText>这件事已转成任务：{chatTask.title}</SmallText>
          <Button
            size="sm"
            onClick={() => {
              void (async () => {
                const detail = await loadTaskDetail(chatTask.task_id)
                useWorkbench.setState({ detail, page: 'task-detail' })
              })()
            }}
          >
            去任务里看
          </Button>
        </div>
      ) : null}

      {/* 消息区自己滚动；输入区固定在会话窗口底部。 */}
      <div data-testid="messages" ref={scrollRef} onScroll={onScroll} className="min-h-0 flex-1 overflow-auto px-6 py-4">
        <div className="mx-auto w-full max-w-[744px]">
          {items.map((item, index) => {
            const key = `${conversation?.conversation_id || ''}:${index}`
            const last = index === items.length - 1 && item.role === 'assistant'
            const reveal = last && item.content.length > 24 && !revealedKeys.has(key)
            if (reveal) revealedKeys.add(key)
            const user = item.role === 'user'
            return (
              <div
                key={key}
                data-testid="message"
                data-role={user ? 'user' : 'agent'}
                className={cn(
                  'mb-2.5 rounded-lg px-3 py-2.5 leading-relaxed',
                  user
                    ? 'ml-auto max-w-[min(82%,64ch)] border border-border bg-accent/60'
                    : 'border border-border bg-muted',
                )}
              >
                <div className="mb-1 text-xs font-bold text-muted-foreground">
                  {user ? '我' : 'One Agent'}
                </div>
                {reveal ? (
                  <RevealText text={item.content} />
                ) : user ? (
                  <div className="whitespace-pre-wrap">{item.content}</div>
                ) : (
                  <div
                    data-testid="message-body"
                    className="mdbody"
                    dangerouslySetInnerHTML={{ __html: mdToHtml(item.content) }}
                  />
                )}
                {item.truncated ? (
                  <div className="mt-1 text-[13px] text-muted-foreground">（这段回复没有生成完）</div>
                ) : null}
                {!user && item.actions?.length ? (
                  <ProcessBlock actions={item.actions} />
                ) : null}
              </div>
            )
          })}
          {/* 正在做什么：这一轮还没落成正文的那一段过程明细，实时显示（契约 v26 第 26.1 节）。 */}
          {liveActions.length ? <LiveProcessBlock actions={liveActions} /> : null}
          {busy ? <div className="soft-pulse px-1 py-2 text-[13px] text-muted-foreground">正在生成…</div> : null}
        </div>
      </div>

      {conversation ? (
        <div className="border-t border-border bg-muted/40 px-6 py-4">
          <div className="mx-auto w-full max-w-[744px]">
            {question ? <QuestionCard question={question} /> : null}
            {approvals[0] ? <ApprovalCard approval={approvals[0]} /> : null}
            {canRun ? (
              <>
                {attachments.length ? (
                  <div className="mb-2 flex flex-wrap gap-2" data-testid="attachments">
                    {attachments.map((path: string) => (
                      <span
                        key={path}
                        data-testid="attachment-chip"
                        className="flex items-center gap-1.5 rounded-full border border-border bg-card px-2.5 py-1 text-[13px]"
                      >
                        {path}
                        <button
                          type="button"
                          onClick={() => removeAttachment(path)}
                          className="text-muted-foreground hover:text-foreground"
                        >
                          ×
                        </button>
                      </span>
                    ))}
                  </div>
                ) : null}
                <div className="flex items-end gap-3">
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button variant="outline" size="icon" data-testid="composer-plus" title="加图片、加文件、切换模式">
                        <Plus className="size-4" />
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="start" className="w-64">
                      <DropdownMenuItem data-testid="menu-add-from-computer" onSelect={() => void attachFromComputer()}>
                        从电脑选文件（任意路径）
                      </DropdownMenuItem>
                      <DropdownMenuItem data-testid="menu-add-from-clipboard" onSelect={() => void attachFromClipboard()}>
                        粘贴剪贴板里的图片/文件
                      </DropdownMenuItem>
                      <DropdownMenuSeparator />
                      <DropdownMenuItem data-testid="menu-add-image" onSelect={() => setPicker({ open: true, imagesOnly: true })}>
                        从项目里挑图片
                      </DropdownMenuItem>
                      <DropdownMenuItem data-testid="menu-add-file" onSelect={() => setPicker({ open: true, imagesOnly: false })}>
                        从项目里挑文件
                      </DropdownMenuItem>
                      <DropdownMenuSeparator />
                      <DropdownMenuItem data-testid="menu-mode-build" onSelect={() => setMode('build')}>
                        {mode === 'build' ? '● ' : '○ '}Build（正常干活）
                      </DropdownMenuItem>
                      <DropdownMenuItem data-testid="menu-mode-plan" onSelect={() => setMode('plan')}>
                        {mode === 'plan' ? '● ' : '○ '}Plan（只出方案，不动手）
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                  <Textarea
                    value={localDraft}
                    placeholder={
                      mode === 'plan'
                        ? '描述目标——这一轮只出方案，不动手'
                        : '描述目标，或回答 One Agent 的澄清问题'
                    }
                    onChange={(event) => setLocalDraft(event.target.value)}
                    onPaste={(event) => {
                      // 直接粘贴图片或文件：收成附件，不往正文里塞。
                      const files = Array.from(event.clipboardData?.files || [])
                      const text = event.clipboardData?.getData('text/plain') || ''
                      if (!files.length && text) return
                      event.preventDefault()
                      void (async () => {
                        await useWorkbench.getState().work(async () => {
                          if (files.length) {
                            for (const file of files) {
                              await importAttachment({
                                filename: file.name || '粘贴文件',
                                content_base64: await readFileAsBase64(file),
                              })
                            }
                            return
                          }
                          // 剪贴板里是文件（从资源管理器复制的）：走主进程那条路。
                          await attachFromClipboard()
                        })
                      })()
                    }}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
                        event.preventDefault()
                        void send()
                      }
                    }}
                    className="min-h-[74px] max-h-[240px] flex-1"
                  />
                  {busy ? (
                    <Button
                      variant="outline"
                      onClick={() => {
                        void (async () => {
                          await useWorkbench.getState().work(async () => {
                            bridge
                            await bridge().call('stopRun', { runId: conversation.conversation_id })
                            useWorkbench.setState({ busy: false })
                          })
                        })()
                      }}
                    >
                      <Square className="size-3.5" />
                      停止
                    </Button>
                  ) : (
                    <Button onClick={() => void send()}>发送</Button>
                  )}
                </div>
                <div className="mt-2.5 flex flex-wrap items-center gap-3">
                  <span
                    data-testid="mode-indicator"
                    className="rounded border border-border bg-card px-2 py-0.5 text-[13px] font-bold text-foreground"
                  >
                    {mode === 'plan' ? 'Plan 模式：只出方案，不动手' : 'Build 模式：正常干活'}
                  </span>
                  {modelOptions.length ? (
                    <>
                      <span className="text-[13px] font-bold text-foreground">模型</span>
                      <Select
                        value={modelKey || modelOptions[0].key}
                        onChange={(event) => setModelKey(event.target.value)}
                        className="h-9 w-auto max-w-[420px]"
                      >
                        {modelOptions.map((option) => (
                          <option key={option.key} value={option.key}>
                            {option.label}
                          </option>
                        ))}
                      </Select>
                    </>
                  ) : (
                    <SmallText>模型目录还没取到，可在设置里添加模型。</SmallText>
                  )}
                  <SmallText>Ctrl+Enter 发送</SmallText>
                  <SmallText>对话只是澄清入口；确认目标后再建任务</SmallText>
                </div>
              </>
            ) : null}
          </div>
        </div>
      ) : (
        <div className="px-6 py-10 text-center text-sm text-muted-foreground">选择会话或新建一条会话。</div>
      )}
      <AttachmentPicker
        open={picker.open}
        imagesOnly={picker.imagesOnly}
        onClose={() => setPicker({ open: false, imagesOnly: picker.imagesOnly })}
      />
    </div>
  )
}
