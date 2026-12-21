import * as React from 'react'
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, Plus, Square, X } from 'lucide-react'

import { cn } from '@/lib/utils'
import { mdToHtml } from '@/lib/markdown'
import { bridge } from '@/lib/bridge'
import { isLiveSubtaskStatus } from '@/lib/subtask-status'
import { useWorkbench, modelOptionsOf, questionsOf, type PendingQuestion } from '@/store/workbench'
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
import { ContextMeter } from './context-meter'
import { CompactBar } from './compact-bar'
import { AgentBadge } from './agent-badge'
import { ApprovalDiff } from './approval-diff'

// 两份附件清单是不是同一份（判"后台是不是把刚发的那条送回来了"）。
function sameAttachmentList(left: unknown, right: unknown): boolean {
  const a = Array.isArray(left) ? left.map((item) => String(item)).sort() : []
  const b = Array.isArray(right) ? right.map((item) => String(item)).sort() : []
  if (a.length !== b.length) return false
  return a.every((item, index) => item === b[index])
}

// 消息气泡里的附件（契约 v36 第 36.4 条）：
// **显示附件本身**——图片是小图（点得开大图），文件是文件牌（点得开预览）。
function MessageAttachments({
  paths,
  onOpenImage,
}: {
  paths: string[]
  onOpenImage: (src: string, name: string) => void
}) {
  const thumbs = useWorkbench((s) => s.attachmentThumbs)
  const absPaths = useWorkbench((s) => s.attachmentAbsPaths)
  const loadThumb = useWorkbench((s) => s.loadAttachmentThumb)
  const openPreviewPath = useWorkbench((s) => s.openPreviewPath)
  const signature = paths.join('|')

  React.useEffect(() => {
    // 消息里的小图按需去取：取过就不重复取。
    for (const path of paths) {
      if (!IMAGE_EXT.test(path)) continue
      if (useWorkbench.getState().attachmentThumbs[path]) continue
      void loadThumb(path)
    }
  }, [signature])

  if (!paths.length) return null
  return (
    <div className="mt-1.5 flex flex-wrap items-end gap-1.5" data-testid="message-attachments">
      {paths.map((path) => {
        const name = path.split('/').pop() || path
        const thumb = thumbs[path]
        // 完整路径（知道就给，不知道就用项目内相对路径）。
        const fullPath = absPaths[path] || path
        if (thumb) {
          return (
            <div key={path} className="group relative">
              <button
                type="button"
                data-testid="message-attachment-thumb"
                title="点开看大图"
                onClick={() => onOpenImage(thumb, name)}
                className="block"
              >
                <img src={thumb} alt={name} className="size-14 rounded object-cover" />
              </button>
              <HoverCard title={name} lines={[fullPath]} />
            </div>
          )
        }
        return (
          <div key={path} className="group relative">
            <button
              type="button"
              data-testid="message-attachment-file"
              title="点开看内容"
              onClick={() => void openPreviewPath(path)}
              className="flex max-w-[220px] flex-col items-start rounded-lg border border-border bg-card px-2 py-1 text-left text-[12px]"
            >
              <span className="max-w-full truncate">{name}</span>
              <span className="max-w-full truncate text-[11px] text-muted-foreground">
                {fileKindLabel(name)}
              </span>
            </button>
            <HoverCard title={name} lines={[fullPath]} />
          </div>
        )
      })}
    </div>
  )
}

// 揭示过的内容不重复揭示；键里带会话，换一条会话重新揭示。
const revealedKeys = new Set<string>()

// 算图片附件（能出缩略图的那种）——见下面 IMAGE_EXT。

// 文件类型说人话（契约 v36 第 36.2 条：文件牌第 2 行写类型）。
function fileKindLabel(name: string): string {
  const ext = String(name || '').split('.').pop()?.toLowerCase() || ''
  const table: Record<string, string> = {
    txt: 'TXT 文本',
    md: 'Markdown 文档',
    csv: 'CSV 表格',
    json: 'JSON 数据',
    pdf: 'PDF 文档',
    doc: 'Word 文档',
    docx: 'Word 文档',
    xls: 'Excel 表格',
    xlsx: 'Excel 表格',
    ppt: 'PPT 演示',
    pptx: 'PPT 演示',
    png: 'PNG 图片',
    jpg: 'JPG 图片',
    jpeg: 'JPG 图片',
    gif: 'GIF 图片',
    webp: 'WebP 图片',
    zip: '压缩包',
    mp4: '视频',
    mp3: '音频',
  }
  return table[ext] || (ext ? `${ext.toUpperCase()} 文件` : '文件')
}

// 悬停才出现的浮窗（OpenCode 的做法，契约 v36 第 36.2 条）：
// 图片只给缩略图、名字藏在浮窗里；文件浮窗里给全路径。
function HoverCard({ title, lines }: { title: string; lines: string[] }) {
  return (
    <div
      data-testid="attachment-hover"
      className="pointer-events-none absolute bottom-full left-0 z-30 mb-1 hidden w-max max-w-[280px] rounded-md border border-border bg-card px-2 py-1.5 text-[12px] text-foreground shadow-float group-hover:block"
    >
      <div className="font-medium">{title}</div>
      {lines.map((line) => (
        <div key={line} className="break-all text-muted-foreground">
          {line}
        </div>
      ))}
    </div>
  )
}

function pendingQuestionsOf(items: any[]): PendingQuestion[] {
  for (let index = items.length - 1; index >= 0; index -= 1) {
    const item = items[index]
    if (item.role !== 'assistant') return []
    return questionsOf(item.content)
  }
  return []
}

// Agent 向人提问的窗口：卡片式（契约 v31 第 31.2 条，照所有者给的参考图）。
// 卡片里有：计数（N / M 个问题）→ 问题正文 → 单选列表（推荐的排最前）
// → 自己写答案的输入框 → 「忽略」。
function QuestionCard({ questions }: { questions: PendingQuestion[] }) {
  const habits = useWorkbench((s) => s.habits)
  const sendAsUser = useWorkbench((s) => s.sendAsUser)
  const writeHabits = useWorkbench((s) => s.writeHabits)
  const [index, setIndex] = React.useState(0)
  const [answers, setAnswers] = React.useState<string[]>([])
  const [own, setOwn] = React.useState('')

  // 换了一条要问的内容：回到第一题，之前答的作废。
  const topic = questions.map((item) => item.text).join('\u0001')
  React.useEffect(() => {
    setIndex(0)
    setAnswers([])
    setOwn('')
  }, [topic])

  const current = questions[Math.min(index, questions.length - 1)]
  if (!current) return null
  const habit = habits[current.type] || ''
  // 记住过的那一项排最前（契约 v25 第 25.1 条：记住只影响排序）。
  const options = current.options
    .filter((option) => !option.needsText)
    .slice()
    .sort((a, b) => (a.key === habit ? -1 : b.key === habit ? 1 : 0))

  const advance = (answer: string) => {
    const next = answers.slice()
    next[index] = answer
    if (index < questions.length - 1) {
      // 还有下一题：先收着这一题的答案，**不急着发**（免得 Agent 拿到半截答案）。
      setAnswers(next)
      setIndex(index + 1)
      setOwn('')
      return
    }
    void sendAsUser(next.filter(Boolean).join('\n'))
  }

  const choose = (option: (typeof options)[number]) => {
    if (option.remember) writeHabits({ ...habits, [current.type]: option.key })
    advance(option.answer)
  }

  const submitOwn = () => {
    const text = own.trim()
    if (!text) {
      useWorkbench.setState({ error: '先写下你要回答的话。' })
      return
    }
    advance(text)
  }

  return (
    <div data-testid="question-card" className="mb-3 rounded-xl border border-border bg-card p-4 shadow-float">
      <div className="mb-2 flex items-center justify-between gap-3">
        <span data-testid="question-counter" className="text-[13px] font-semibold text-muted-foreground">
          {index + 1} / {questions.length} 个问题
        </span>
        {questions.length > 1 ? (
          <span className="text-[13px] text-muted-foreground">答完这一题接着看下一题</span>
        ) : null}
      </div>
      <div data-testid="question-text" className="mb-3 whitespace-pre-wrap leading-relaxed text-foreground">
        {current.text}
      </div>
      <div className="mb-2 text-[13px] font-semibold text-muted-foreground">Select one answer</div>
      <div data-testid="question-options" className="mb-3 flex flex-col gap-1.5">
        {options.map((option, position) => (
          <button
            key={option.key}
            type="button"
            data-testid={`question-option-${option.key}`}
            onClick={() => choose(option)}
            className="flex items-start gap-2.5 rounded-lg border border-border px-3 py-2 text-left text-[14px] text-foreground transition-colors hover:bg-accent"
          >
            <span className="mt-0.5 text-[12px] text-muted-foreground">{position + 1}</span>
            <span className="flex-1">{option.label}</span>
            {option.key === habit ? (
              <span className="shrink-0 text-[12px] text-muted-foreground">（推荐）</span>
            ) : null}
          </button>
        ))}
      </div>
      <div className="mb-2 flex items-center gap-2">
        <input
          data-testid="question-own-answer"
          value={own}
          onChange={(event) => setOwn(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              submitOwn()
            }
          }}
          placeholder="Type your own answer.."
          className="h-9 min-w-0 flex-1 rounded-lg border border-input bg-background px-3 text-[14px] text-foreground outline-none transition-[color,box-shadow] placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
        />
        <Button size="sm" variant="outline" data-testid="question-send" onClick={submitOwn}>
          发送
        </Button>
      </div>
      <div className="mb-1 flex items-center gap-3">
        <button
          type="button"
          data-testid="question-ignore"
          onClick={() => advance('忽略这个问题。')}
          className="text-[13px] text-muted-foreground underline-offset-2 transition-colors hover:text-foreground hover:underline"
        >
          忽略
        </button>
        {habit ? null : (
          <SmallText>选完就记下你的习惯；以后同类问题把这一项排在最前，不再重复提醒。</SmallText>
        )}
      </div>
    </div>
  )
}

// 「做了什么」：默认收起，展开才看（契约 v25 第 25.3 节）。
// 内容来自后台给的这一段的过程明细：思考、读文件、Shell、检索……
// 照 OpenCode 的样式改成**两级展开**（契约 v34 第 34.2 条）：
// 第一级是条目（思考 1 秒、Shell 0.4 秒），点某一条才展开那一条的内容。
const TOOL_LABELS: Record<string, string> = {
  run_shell: 'Shell',
  write_file: '写文件',
  edit_file: '改文件',
  read_file: '读文件',
  read_document: '读文档',
  read_image: '看图',
  stage_file: '暂存文件',
  http_fetch: '联网取数',
  web_search: '搜索',
  weather_forecast: '查天气',
  delegate_task: '派子任务',
}

// 用时怎么写给人看（量出来的数，没量到就不显示）。
function formatSeconds(value: number): string {
  if (!value || value <= 0) return ''
  if (value < 1) return `${Math.round(value * 1000)} 毫秒`
  if (value < 60) return `${Math.round(value * 10) / 10} 秒`
  return `${Math.floor(value / 60)} 分 ${Math.round(value % 60)} 秒`
}

function ProcessEntry({ item }: { item: any }) {
  const [open, setOpen] = React.useState(false)
  const label = item.kind === 'thinking' ? '思考' : TOOL_LABELS[item.name] || item.name || '工具'
  const seconds = Number(item.elapsed_seconds || 0)
  const hasBody = Boolean(item.detail || item.result)
  return (
    <div
      data-testid="process-entry"
      className="rounded-md border border-border/60 bg-muted/30"
    >
      <button
        type="button"
        data-testid="process-entry-toggle"
        title={item.name || label}
        onClick={() => {
          if (hasBody) setOpen(!open)
        }}
        className="flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-[13px] text-foreground"
      >
        {hasBody ? (
          open ? (
            <ChevronDown className="size-3.5 shrink-0 text-muted-foreground" />
          ) : (
            <ChevronRight className="size-3.5 shrink-0 text-muted-foreground" />
          )
        ) : (
          <span className="size-3.5 shrink-0" />
        )}
        <span className="font-medium">{label}</span>
        {seconds > 0 ? (
          <span data-testid="process-entry-elapsed" className="text-muted-foreground">
            {formatSeconds(seconds)}
          </span>
        ) : null}
        {item.status ? (
          <span data-testid="process-entry-status" className="text-muted-foreground">
            {item.status}
          </span>
        ) : null}
      </button>
      {open ? (
        // 内容多了自己滚，滚动条**很淡**（契约 v66 第六十六节：
        // 主人 2026-12-20 说「点击展开看不到全貌，可以出滚动条，
        // 滚动条样式要很淡，类似于会话窗口的样式，不要打扰用户」）。
        <div
          data-testid="process-entry-body"
          className="faint-scrollbar max-h-[240px] overflow-y-auto border-t border-border/50 px-2.5 py-1.5 text-[12.5px] text-muted-foreground"
        >
          {item.detail ? (
            <pre className="whitespace-pre-wrap break-words font-sans">{item.detail}</pre>
          ) : null}
          {item.result ? (
            <pre className="mt-1 whitespace-pre-wrap break-words font-sans">{item.result}</pre>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

function ProcessDetail({ actions }: { actions: any[] }) {
  return (
    // 整份清单也限高自己滚：条目多的时候不要把消息窗口挤掉
    // （硬原则：聊天区保底 600、右栏最小 320）。滚动条同样很淡。
    <div
      data-testid="process-detail"
      className="faint-scrollbar mt-2 max-h-[55vh] space-y-1 overflow-y-auto pr-1"
    >
      {actions.map((item: any, index: number) => (
        <ProcessEntry key={index} item={item} />
      ))}
    </div>
  )
}

function ProcessBlock({ actions }: { actions: any[] }) {
  const [open, setOpen] = React.useState(false)
  if (!actions?.length) return null
  const tools = actions.filter((item: any) => item.kind === 'tool').length
  return (
    <div data-testid="process-block" className="mb-2 border-b border-border/70 pb-2">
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
                  addAttachment(item.relative_path, item.absolute_path)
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
  // 这一类叫什么（写文件／跑命令……）——主人一眼知道自己在批什么。
  const categoryLabel = String(approval.category_label || '')
  // 已经记住免审的类别（中文名）。
  const standingLabels: string[] = Array.isArray(approval.standing_labels)
    ? approval.standing_labels
    : []

  return (
    <div data-testid="approval-card" className="mb-3 rounded-xl border border-warning-border bg-warning-surface p-4 shadow-float">
      <div className="mb-2 flex items-center justify-between gap-3">
        <span className="text-[13px] font-extrabold tracking-wide text-warning">这一步等你批</span>
        {options.length ? <span className="text-[13px] text-muted-foreground">Select one answer</span> : null}
      </div>
      {categoryLabel ? (
        <div data-testid="approval-category" className="mb-1 text-[13px] font-semibold text-foreground">
          这一步属于「{categoryLabel}」这一类
        </div>
      ) : null}
      <div className="mb-3 whitespace-pre-wrap leading-relaxed text-foreground">{text}</div>
      {/* 改文件前给 diff 预览（契约 v41 第四十一节）：主人点头前先看见要改什么。 */}
      {items.map((item: any, position: number) => (
        <ApprovalDiff key={item?.call_id || position} change={item?.file_change} />
      ))}
      {options.length ? (
        <div className="mb-2 flex flex-col gap-1.5" data-testid="approval-options">
          {options.map((option: any, position: number) => (
            <div key={option.key} className="flex flex-col gap-1">
              <button
                type="button"
                data-testid={`approval-option-${option.key}`}
                onClick={() => void decideApproval(approval, option.decision || 'approve', option.key)}
                className={cn(
                  'flex items-start gap-2.5 rounded-lg border px-3 py-2 text-left text-[14px] text-foreground transition-colors',
                  option.remember
                    ? 'border-accent bg-accent/40 hover:bg-accent/60'
                    : 'border-border bg-card hover:bg-accent',
                )}
              >
                <span className="mt-0.5 text-[12px] text-muted-foreground">{position + 1}</span>
                <span className="flex-1">
                  <span className={cn(option.remember ? 'font-bold' : '')}>{option.label}</span>
                  {option.recommended ? '（按你的习惯）' : ''}
                  {option.remember ? (
                    <span
                      data-testid="approval-remember-tag"
                      className="ml-2 rounded bg-accent px-1.5 py-0.5 text-[11px] font-semibold text-accent-foreground"
                    >
                      以后不问
                    </span>
                  ) : null}
                </span>
              </button>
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
      <SmallText>
        记住只对这一类生效（其它类别各记各的）；高危命令照样直接拒。
        {standingLabels.length ? `已记住免审：${standingLabels.join('、')}。` : ''}
      </SmallText>
      <SmallText>批完就从断点接着往下做，不用重开一轮。</SmallText>
    </div>
  )
}

export function ChatPanel() {
  const identity = useWorkbench((s) => s.identity)
  const project = useWorkbench((s) => s.project)
  const conversation = useWorkbench((s) => s.conversation)
  const detail = useWorkbench((s) => s.detail)
  const echoes = useWorkbench((s) => s.echoes)
  const busy = useWorkbench((s) => s.busy)
  const approvals = useWorkbench((s) => s.approvals)
  const draftText = useWorkbench((s) => s.draftText)
  const chatTask = useWorkbench((s) => s.chatTask)
  // 后台生死提示（契约 v67 第六十七节）：
  // 后台在运行期崩了，主人要**在消息区里看见**一句人话，
  // 而不是对着一个不动的界面猜后台怎么了。
  // 它是**浮在消息区上方的一层**，不占消息区的布局高度——
  // 消息窗口不能被挤占（所有者 2026-12-19 的硬原则）。
  const backendNotice = useWorkbench((s) => s.backendNotice)
  const backendState = useWorkbench((s) => s.backendState)
  const modelKey = useWorkbench((s) => s.modelKey)
  const catalog = useWorkbench((s) => s.catalog)
  const modelOptions = React.useMemo(() => modelOptionsOf(catalog), [catalog])
  const setModelKey = useWorkbench((s) => s.setModelKey)
  const setDraftText = useWorkbench((s) => s.setDraftText)
  const mode = useWorkbench((s) => s.mode)
  const setMode = useWorkbench((s) => s.setMode)
  const attachments = useWorkbench((s) => s.attachments)
  const attachmentThumbs = useWorkbench((s) => s.attachmentThumbs)
  const attachmentThumbErrors = useWorkbench((s) => s.attachmentThumbErrors)
  const attachmentAbsPaths = useWorkbench((s) => s.attachmentAbsPaths)
  const removeAttachment = useWorkbench((s) => s.removeAttachment)
  const attachFromComputer = useWorkbench((s) => s.attachFromComputer)
  const attachFromClipboard = useWorkbench((s) => s.attachFromClipboard)
  const importAttachment = useWorkbench((s) => s.importAttachment)
  const [picker, setPicker] = React.useState({ open: false, imagesOnly: false })
  // 点开看大图（契约 v34 第 34.3 条）：就在会话里弹，不跳走。
  const [lightbox, setLightbox] = React.useState<{ src: string; name: string } | null>(null)
  const sendAsUser = useWorkbench((s) => s.sendAsUser)
  const startTaskDraft = useWorkbench((s) => s.startTaskDraft)
  const loadTaskDetail = useWorkbench((s) => s.loadTaskDetail)
  const setPage = useWorkbench((s) => s.switchPage)
  const openPreviewPath = useWorkbench((s) => s.openPreviewPath)
  const openPreviewUrl = useWorkbench((s) => s.openPreviewUrl)
  // 子 Agent 提示贴在**输入框左上角**（契约 v62 第 61.3 节）。
  // 它**不占输入区的高度**——占高度就是挤占消息窗口（所有者 2026-12-19 的硬原则）。
  // 所以它浮在输入框左上角，底下那段留白由输入框自己让出来。
  // 让出来的量只跟**还没干完的**子 Agent 走（契约 v65 第六十四节）：
  // 子 Agent 全收工了，提示收走，正文也回到原来的高度，不留空当。
  const liveSubtaskCount = ((useWorkbench((s) => s.conversationSubtasks) || []) as any[])
    .filter((item) => isLiveSubtaskStatus(item?.status)).length

  const scrollRef = React.useRef<HTMLDivElement | null>(null)
  const stickRef = React.useRef(true)
  // 往上翻了没有：翻了就浮出一枚往下的箭头（OpenCode 的做法，契约 v28 第 28.2 节）。
  const [scrolledUp, setScrolledUp] = React.useState(false)
  const [localDraft, setLocalDraft] = React.useState(draftText)

  const canRun = (identity?.scopes || []).includes('run')
  const items: any[] = detail?.items || []
  // 这一轮还没落成正文的过程明细（后台实时推过来）。
  const liveActions: any[] = detail?.live_actions || []

  // **刚发出去、后台还没回传的那几条**：先摆上去（契约 v36 第 36.3 条）。
  // 后台把同一条送回来时，认得出它（正文与附件都一样）——**只显示一份**。
  const allItems: any[] = React.useMemo(() => {
    const pending = (echoes || []).filter(
      (echo: any) =>
        !items.some(
          (item: any) =>
            item.role === 'user' &&
            String(item.content || '').trim() === String(echo.content || '').trim() &&
            sameAttachmentList(item.attachments, echo.attachments),
        ),
    )
    return [...items, ...pending]
  }, [items, echoes])

  // 最后一条助手回复：Plan 模式下它要是"在等你批"，就提醒一句切到 Build
  // （契约 v29 第 29.1 节——Plan 模式手里没有写文件的工具）。
  const lastAssistantText = React.useMemo(() => {
    for (let index = items.length - 1; index >= 0; index -= 1) {
      if (items[index].role === 'assistant') return String(items[index].content || '')
    }
    return ''
  }, [items])
  const waitingInPlan = mode === 'plan' && lastAssistantText.includes('【待批】')

  // 点回复里的网址或落盘路径 → 右侧面板里看内容（契约 v29 第 29.3 节）。
  const onBodyClick = (event: React.MouseEvent<HTMLDivElement>) => {
    const node = event.target as HTMLElement | null
    if (!node || typeof node.closest !== 'function') return
    const url = node.closest('[data-preview-url]')?.getAttribute('data-preview-url')
    if (url) {
      event.preventDefault()
      void openPreviewUrl(url)
      return
    }
    const path = node.closest('[data-preview-path]')?.getAttribute('data-preview-path')
    if (path) {
      event.preventDefault()
      void openPreviewPath(path)
    }
  }

  // 内容变多时贴着底部；用户自己往上翻时不抢他的位置。
  React.useEffect(() => {
    const box = scrollRef.current
    if (!box) return
    if (stickRef.current) box.scrollTop = box.scrollHeight
  }, [detail, busy])

  const onScroll = () => {
    const box = scrollRef.current
    if (!box) return
    const away = box.scrollHeight - box.scrollTop - box.clientHeight
    stickRef.current = away < 60
    setScrolledUp(away >= 60)
  }

  // 点箭头：平滑滚回最新一条消息，并回到"贴着底部"的跟随状态。
  const jumpToLatest = () => {
    const box = scrollRef.current
    if (!box) return
    stickRef.current = true
    setScrolledUp(false)
    box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' })
    // 平滑滚动在窗口失焦时会被节流、可能停在中途不动：
    // 兜底直接落到底，保证"点一下一定到最新消息"。
    window.setTimeout(() => {
      const current = scrollRef.current
      if (!current) return
      if (current.scrollHeight - current.scrollTop - current.clientHeight >= 80) {
        current.scrollTop = current.scrollHeight
      }
    }, 900)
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

  const questions = conversation ? pendingQuestionsOf(items) : []

  return (
    <div data-testid="chat-main" className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-border bg-background shadow-float">
      {/* 会话窗口里**不再重复摆一遍会话名与项目名**（契约 v27 第 27.3 节）：
          上面那行面包屑已经写着项目／会话，重复一遍是噪音——
          把地方让给正文才是正经事。 */}

      {chatTask ? (
        <div
          data-testid="chat-task-banner"
          data-stuck={chatTask.push_stage === 'waiting_decision' ? 'true' : 'false'}
          className={cn(
            'flex items-center justify-between gap-4 border-b border-border px-6 py-3',
            chatTask.push_stage === 'waiting_decision' ? 'bg-warning-surface' : 'bg-muted/60',
          )}
        >
          {/* 卡住时要把话说清楚（契约 v30 第 30.1 节）：
              任务停在"等你处理"上，光有一句"已转成任务"是看不出来的。 */}
          <SmallText>
            {chatTask.push_stage === 'waiting_decision'
              ? `这件事卡住了，等你处理：${chatTask.title}`
              : `这件事已转成任务：${chatTask.title}`}
            {chatTask.push_stage_label && chatTask.push_stage !== 'waiting_decision'
              ? `（${chatTask.push_stage_label}）`
              : ''}
          </SmallText>
          <Button
            size="sm"
            onClick={() => {
              void (async () => {
                const detail = await loadTaskDetail(chatTask.task_id)
                useWorkbench.setState({ detail, page: 'task-detail' })
              })()
            }}
          >
            {chatTask.push_stage === 'waiting_decision' ? '去处理' : '去任务里看'}
          </Button>
        </div>
      ) : null}

      {project?.workspace_note ? (
        <div
          data-testid="chat-workspace-note"
          className="border-b border-border bg-muted/60 px-6 py-2 text-xs text-muted-foreground"
        >
          {/* 没绑目录／目录不在了：**告知但不挡路**（裁决二）。 */}
          {project.workspace_note}
        </div>
      ) : null}

      {/* 上下文水位线（契约 v39 第三十九节）：这条会话的上下文装了多少、
          离压缩还有多远。量不到就不显示——不拿别的数凑一条线。 */}
      <ContextMeter context={detail?.context} />

      {/* 手动压缩与「压过了」看得见（契约 v44 第四十四节）：
          主人自己喊一声就压一次；压过之后这一行常驻。 */}
      <CompactBar />

      {/* 消息区自己滚动；输入区固定在会话窗口底部。 */}
      <div className="relative flex min-h-0 flex-1 flex-col">
        {/* 后台生死提示（契约 v67 第六十七节）：
            **浮在消息区上方的一层**，不占消息区的布局高度——
            消息窗口不能被挤占（所有者 2026-12-19 的硬原则）。
            后台自己拉起来了，这层提示就自己收走。 */}
        {backendNotice ? (
          <div
            data-testid="chat-backend-notice"
            data-state={backendState}
            role="status"
            className={cn(
              'pointer-events-none absolute inset-x-0 top-2 z-10 mx-auto w-fit max-w-[90%] rounded-lg border px-4 py-2 text-[13px] shadow-float backdrop-blur',
              backendState === 'failed'
                ? 'border-destructive/30 bg-destructive/10 text-destructive'
                : 'border-border bg-card/90 text-muted-foreground',
            )}
          >
            {backendNotice}
          </div>
        ) : null}
        <div data-testid="messages" ref={scrollRef} onScroll={onScroll} className="min-h-0 flex-1 overflow-auto px-6 py-4">
        <div className="mx-auto w-full max-w-[744px]">
          {allItems.map((item, index) => {
            const key = `${conversation?.conversation_id || ''}:${index}`
            const last = index === allItems.length - 1 && item.role === 'assistant'
            const reveal = last && item.content.length > 24 && !revealedKeys.has(key)
            if (reveal) revealedKeys.add(key)
            const user = item.role === 'user'
            // 用时与模型名（契约 v30 第 30.6 节）：量不到就不显示，不拿别的数凑。
            const elapsed = Number(item.elapsed_seconds || 0)
            const modelName = String(item.model || '')
            const messageAttachments: string[] = Array.isArray(item.attachments)
              ? item.attachments.map((path: unknown) => String(path))
              : []
            return (
              <div
                key={key}
                data-testid="message"
                data-role={item.role === 'subtask' ? 'subtask' : user ? 'user' : 'agent'}
                className={cn(
                  'mb-4 leading-relaxed',
                  // 用户说的话：浅蓝／浅灰底的一块，右对齐（Codex／OpenCode 的做法）。
                  // Agent 说的话：**不装框、不加底色**，就是一段开放式的信息流。
                  user
                    ? 'ml-auto max-w-[min(82%,64ch)] rounded-xl bg-accent/70 px-4 py-2.5'
                    : item.role === 'subtask'
                      ? 'rounded-lg border border-border bg-muted/40 px-4 py-2.5 text-sm'
                      : 'w-full',
                )}
              >
                {user ? (
                  <>
                    {item.content ? (
                      <div className="whitespace-pre-wrap text-[14px] text-foreground">{item.content}</div>
                    ) : null}
                    {/* 附件**显示成附件本身**（契约 v36 第 36.4 条）：
                        图片是小图（点得开大图），文件是文件牌（点得开预览）。
                        正文里不再出现那句"对方随这条消息附上了这些文件……"。 */}
                    {messageAttachments.length ? (
                      <MessageAttachments
                        paths={messageAttachments}
                        onOpenImage={(src, name) => setLightbox({ src, name })}
                      />
                    ) : null}
                  </>
                ) : (
                  <>
                    {/* 思考与工具调用排在**最终答复之前**（契约 v28 第 28.1 节）：
                        读答复的人是顺着"想了什么 → 做了什么 → 说了什么"读的——
                        过程摆在结果后面，等于先看结论、再回头找依据。 */}
                    {item.actions?.length ? <ProcessBlock actions={item.actions} /> : null}
                    {reveal ? (
                      <RevealText text={item.content} />
                    ) : (
                      <div
                        data-testid="message-body"
                        className="mdbody"
                        onClick={onBodyClick}
                        dangerouslySetInnerHTML={{ __html: mdToHtml(item.content) }}
                      />
                    )}
                    {item.truncated ? (
                      <div className="mt-1 text-[13px] text-muted-foreground">（这段回复没有生成完）</div>
                    ) : null}
                    {/* 用时与模型：贴在回复的最下面（OpenCode 的做法）。
                        鼠标移上去就看得更清楚（平时是淡淡的，不抢正文的位）。 */}
                    {elapsed > 0 || modelName ? (
                      <div
                        data-testid="message-meta"
                        className="mt-1.5 flex items-center gap-2 text-[12px] text-muted-foreground opacity-70 transition-opacity hover:opacity-100"
                      >
                        {elapsed > 0 ? (
                          <span data-testid="message-elapsed">
                            {elapsed < 60
                              ? `用时 ${elapsed.toFixed(1)} 秒`
                              : `用时 ${Math.floor(elapsed / 60)} 分 ${Math.round(elapsed % 60)} 秒`}
                          </span>
                        ) : null}
                        {modelName ? (
                          <span data-testid="message-model">{modelName}</span>
                        ) : null}
                      </div>
                    ) : null}
                  </>
                )}
              </div>
            )
          })}
          {/* 正在做什么：这一轮还没落成正文的那一段过程明细，实时显示（契约 v26 第 26.1 节）。 */}
          {liveActions.length ? <LiveProcessBlock actions={liveActions} /> : null}
          {busy ? <div className="soft-pulse px-1 py-2 text-[13px] text-muted-foreground">正在生成…</div> : null}
        </div>
        </div>
        {/* 往上翻了：贴着输入框的上方浮一枚往下的箭头，点一下直接到最新消息
            （OpenCode 的做法，契约 v28 第 28.2 节）。回到底部它就自己消失。 */}
        {scrolledUp && items.length ? (
          <button
            type="button"
            data-testid="jump-to-latest"
            title="回到最新消息"
            aria-label="回到最新消息"
            onClick={jumpToLatest}
            className="absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full border border-border bg-card p-2 text-foreground shadow-float transition-colors hover:bg-accent"
          >
            <ArrowDown className="size-4" />
          </button>
        ) : null}
      </div>

      {conversation ? (
        <div className="border-t border-border bg-muted/40 px-6 py-4">
          <div className="mx-auto w-full max-w-[744px]">
            {questions.length ? <QuestionCard questions={questions} /> : null}
            {approvals[0] ? <ApprovalCard approval={approvals[0]} /> : null}
            {/* Plan 模式下它在等你批：写文件得先切到 Build（契约 v29 第 29.1 节）。 */}
            {waitingInPlan ? (
              <div
                data-testid="plan-write-hint"
                className="mb-2 flex flex-wrap items-center gap-2 rounded border border-border bg-card px-3 py-2 text-[13px] text-muted-foreground"
              >
                <span>现在是 Plan 模式：只能出方案，动手写文件要先切到 Build。</span>
                <button
                  type="button"
                  data-testid="switch-to-build"
                  onClick={() => setMode('build')}
                  className="rounded border border-border bg-card px-2 py-0.5 text-[13px] font-bold text-foreground transition-colors hover:bg-accent"
                >
                  切到 Build 模式继续
                </button>
              </div>
            ) : null}
            {canRun ? (
              <>
                {/* 附件：**图片只显示缩略图**（名字藏在悬停浮窗里，省地方）、
                **文件显示文件名＋第 2 行类型**（悬停浮窗给全路径）——
                OpenCode 的做法，契约 v36 第 36.2 条。
                每个都带一枚看得见的删除按钮（契约 v34 第 34.3 条）。 */}
                {attachments.length ? (
                  <div className="mb-2 flex flex-wrap items-end gap-2" data-testid="attachments">
                    {attachments.map((path: string) => {
                      const thumb = attachmentThumbs[path]
                      const thumbError = attachmentThumbErrors[path] || ''
                      const name = path.split('/').pop() || path
                      // 悬停浮窗给**完整路径**（这个文件到底在哪儿，契约 v36 第 36.2 条）。
                      const fullPath = attachmentAbsPaths[path] || path
                      if (thumb) {
                        // 图片：**只给缩略图**，名字在浮窗里。
                        return (
                          <div key={path} className="group relative" data-testid="attachment-chip" data-kind="image" data-thumb="1">
                            <div className="relative shrink-0">
                              <button
                                type="button"
                                data-testid="attachment-thumb-open"
                                title="点开看大图"
                                onClick={() => setLightbox({ src: thumb, name })}
                                className="block"
                              >
                                <img
                                  src={thumb}
                                  alt={name}
                                  data-testid="attachment-thumb"
                                  className="size-12 rounded object-cover"
                                />
                              </button>
                              <button
                                type="button"
                                data-testid="attachment-remove"
                                title="删掉这个附件"
                                onClick={() => removeAttachment(path)}
                                className="absolute -right-1.5 -top-1.5 rounded-full bg-card p-0.5 text-muted-foreground shadow-sm hover:text-destructive"
                              >
                                <X className="size-3.5" />
                              </button>
                              {/* 悬停浮窗：给文件名（省地方，契约 v36 第 36.2 条）。 */}
                              <HoverCard title={name} lines={[fullPath]} />
                            </div>
                          </div>
                        )
                      }
                      // 其它文件：**第 1 行文件名、第 2 行类型**；悬停浮窗给全路径。
                      return (
                        <div
                          key={path}
                          className="group relative"
                          data-testid="attachment-chip"
                          data-kind="file"
                          data-thumb="0"
                        >
                          <div className="relative flex max-w-[220px] items-center gap-2 rounded-lg border border-border bg-card p-1.5 text-[13px]">
                            <div className="min-w-0">
                              <div className="truncate pr-4" title={path}>
                                {name}
                              </div>
                              <div
                                data-testid="attachment-kind"
                                className="truncate pr-4 text-[11px] text-muted-foreground"
                              >
                                {fileKindLabel(name)}
                              </div>
                            </div>
                            {thumbError ? (
                              <span
                                data-testid="attachment-thumb-error"
                                className="shrink-0 text-[11px] text-muted-foreground"
                                title={thumbError}
                              >
                                缩略图取不到
                              </span>
                            ) : null}
                            <button
                              type="button"
                              data-testid="attachment-remove"
                              title="删掉这个附件"
                              onClick={() => removeAttachment(path)}
                              className="absolute right-1 top-1 text-muted-foreground hover:text-foreground"
                            >
                              <X className="size-3.5" />
                            </button>
                            {/* 悬停浮窗：给**完整路径**（契约 v36 第 36.2 条）。 */}
                            <HoverCard title={name} lines={[fullPath]} />
                          </div>
                        </div>
                      )
                    })}
                  </div>
                ) : null}
                {/* 输入区：**一个大框**（契约 v31 第 31.1 条，照所有者给的参考图）。
                    「＋」、模式牌、模型选择**都摆在框里**——让人一眼看出操作区就在这块框内；
                    发送是**一枚图标按钮**：框里没内容时它淡着不点，有内容时变成可点的发送箭头。 */}
                <div data-testid="composer-frame" className="relative rounded-xl border border-border bg-card p-2 shadow-float">
                  {/* 输入框**左上角**：派出子 Agent 的提示（契约 v62 第 61.3 节）。
                      原来它横在消息区上方，把主人跟人对话的地方往下顶；
                      现在浮在输入框左上角——一眼扫到就知道它派了几个人出去，
                      而且**不占高度**（占高度就等于挤占消息窗口）。 */}
                  {/*
                    输入框**左上角**：派出子 Agent 的提示（契约 v62 第 61.3 节）。
                    原来它横在消息区上方，把主人跟人对话的地方往下顶；
                    现在浮在输入框左上角——一眼扫到就知道它派了几个人出去，
                    而且**不占高度**（占高度就等于挤占消息窗口）。
                    这一格**一直挂着**（里面没子 Agent 时它自己不摆东西）：
                    挂着的意思是主人点开的那个列表不会因为后台刷新一下就自己收起来。*/}
                  <div className="absolute left-2 top-2 z-10">
                    <AgentBadge />
                  </div>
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
                            // 一个一个收：**某一个重复了，不影响后面的**
                            // （提示照给，如「此文件已上传」）。
                            let firstError = ''
                            for (const file of files) {
                              try {
                                await importAttachment({
                                  filename: file.name || '粘贴文件',
                                  content_base64: await readFileAsBase64(file),
                                })
                              } catch (error) {
                                if (!firstError) {
                                  firstError = (error as Error)?.message || String(error)
                                }
                              }
                            }
                            if (firstError) throw new Error(firstError)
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
                    className={cn(
                      'min-h-[104px] max-h-[320px] w-full resize-none border-0 bg-transparent px-2 pb-1.5 text-[14px] shadow-none focus-visible:border-transparent focus-visible:ring-0',
                      // 上面浮着子 Agent 提示时，正文往下让一点，别压在提示上。
                      liveSubtaskCount ? 'pt-8' : 'pt-1.5',
                    )}
                  />
                  <div className="mt-1 flex flex-wrap items-center gap-2 px-1">
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button variant="ghost" size="icon" data-testid="composer-plus" title="加图片、加文件、切换模式">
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
                  {/* 模式牌子**点一下就切**（Plan ⇄ Build），而且是**这条会话自己的**模式
                      （契约 v28 第 28.3 条）：不用去「＋」菜单里翻。 */}
                  <button
                    type="button"
                    data-testid="mode-indicator"
                    title="切换 Plan／Build 模式（这条会话自己的）"
                    onClick={() => setMode(mode === 'plan' ? 'build' : 'plan')}
                    className="flex items-center gap-1 rounded-lg border border-border bg-background px-2 py-1 text-[13px] font-bold text-foreground transition-colors hover:bg-accent"
                  >
                    {mode === 'plan' ? 'Plan 模式：只出方案，不动手' : 'Build 模式：正常干活'}
                    <ChevronDown className="size-3.5" />
                  </button>
                  {modelOptions.length ? (
                    <Select
                      value={modelKey || modelOptions[0].key}
                      onChange={(event) => setModelKey(event.target.value)}
                      data-testid="composer-model"
                      className="h-8 w-auto max-w-[320px] text-[13px]"
                    >
                      {modelOptions.map((option) => (
                        <option key={option.key} value={option.key}>
                          {option.label}
                        </option>
                      ))}
                    </Select>
                  ) : (
                    <SmallText>模型目录还没取到，可在设置里添加模型。</SmallText>
                  )}
                    <div className="ml-auto flex items-center gap-2">
                      {conversation && canRun ? (
                        <Button
                          variant="outline"
                          size="sm"
                          data-testid="chat-task-draft"
                          onClick={() => void startTaskDraft()}
                        >
                          核对任务草案
                        </Button>
                      ) : null}
                      {busy ? (
                        <Button
                          variant="outline"
                          size="icon"
                          data-testid="composer-stop"
                          title="停止这一轮"
                          aria-label="停止这一轮"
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
                        </Button>
                      ) : (
                        <Button
                          size="icon"
                          data-testid="composer-send"
                          data-state={localDraft.trim() ? 'ready' : 'idle'}
                          title="发送（Ctrl+Enter）"
                          aria-label="发送"
                          disabled={!localDraft.trim()}
                          onClick={() => void send()}
                          className={cn(
                            'rounded-full',
                            localDraft.trim()
                              ? 'bg-primary text-primary-foreground hover:bg-primary/90'
                              : 'bg-muted text-muted-foreground',
                          )}
                        >
                          <ArrowUp className="size-4" />
                        </Button>
                      )}
                    </div>
                  {/* 「核对任务草案」摆在**发送那一侧**（契约 v27 第 27.4 条）。 */}
                  </div>
                </div>
                <div className="mt-2 flex flex-wrap items-center gap-3">
                  {/* 模式牌子**点一下就切**（Plan ⇄ Build），而且是**这条会话自己的**模式
                      （契约 v28 第 28.3 节）：不用去「＋」菜单里翻。 */}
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
      {/* 点开看大图（契约 v34 第 34.3 条）：在会话里弹一层，不跳走。 */}
      <Dialog open={Boolean(lightbox)} onOpenChange={(next) => !next && setLightbox(null)}>
        <DialogContent className="max-w-3xl" data-testid="attachment-lightbox">
          <DialogHeader>
            <DialogTitle>{lightbox?.name || '看大图'}</DialogTitle>
            <DialogDescription>点空白处或按 Esc 关掉。</DialogDescription>
          </DialogHeader>
          {lightbox ? (
            <img
              src={lightbox.src}
              alt={lightbox.name}
              data-testid="attachment-lightbox-image"
              className="max-h-[70vh] w-full rounded object-contain"
            />
          ) : null}
        </DialogContent>
      </Dialog>
    </div>
  )
}
