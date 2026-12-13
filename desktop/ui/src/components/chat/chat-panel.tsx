import * as React from 'react'
import { Square } from 'lucide-react'

import { cn } from '@/lib/utils'
import { mdToHtml } from '@/lib/markdown'
import { bridge } from '@/lib/bridge'
import { useWorkbench, modelOptionsOf, questionOf, type Question } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Select } from '@/components/ui/select'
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
  const rememberedLabel = (question.options || []).find((option) => option.key === habit)?.label || habit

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
      {habit ? (
        <SmallText>
          已记住：以后同类问题默认按「{rememberedLabel}」处理（可在设置里清除）。
        </SmallText>
      ) : null}
      <SmallText>也可以直接在下面输入框里写一句话回答。</SmallText>
    </div>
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

  return (
    <div data-testid="approval-card" className="mb-3 rounded-lg border border-warning-border bg-warning-surface p-4">
      <div className="mb-1.5 text-xs font-extrabold tracking-wide text-warning">这一步等你批</div>
      <div className="mb-3 whitespace-pre-wrap leading-relaxed text-foreground">{text}</div>
      <div className="mb-2 flex flex-wrap gap-2">
        <Button size="sm" onClick={() => void decideApproval(approval, 'approve')}>
          允许一次
        </Button>
        <Button size="sm" variant="outline" onClick={() => void decideApproval(approval, 'reject')}>
          拒绝
        </Button>
      </div>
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
  const renaming = useWorkbench((s) => s.renaming)
  const chatTask = useWorkbench((s) => s.chatTask)
  const modelKey = useWorkbench((s) => s.modelKey)
  const catalog = useWorkbench((s) => s.catalog)
  const modelOptions = React.useMemo(() => modelOptionsOf(catalog), [catalog])
  const setModelKey = useWorkbench((s) => s.setModelKey)
  const setDraftText = useWorkbench((s) => s.setDraftText)
  const sendAsUser = useWorkbench((s) => s.sendAsUser)
  const refresh = useWorkbench((s) => s.refresh)
  const renameConversation = useWorkbench((s) => s.renameConversation)
  const startTaskDraft = useWorkbench((s) => s.startTaskDraft)
  const loadTaskDetail = useWorkbench((s) => s.loadTaskDetail)
  const setPage = useWorkbench((s) => s.switchPage)

  const scrollRef = React.useRef<HTMLDivElement | null>(null)
  const stickRef = React.useRef(true)
  const [renameValue, setRenameValue] = React.useState('')
  const [localDraft, setLocalDraft] = React.useState(draftText)

  const canRun = (identity?.scopes || []).includes('run')
  const items: any[] = detail?.items || []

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
        {/* 刷新不再是必需动作（后台一有变化就自动上屏），这里只留一个兜底。 */}
        <Button variant="outline" size="sm" onClick={() => void refresh()}>
          立即刷新
        </Button>
        {conversation && canRun ? (
          renaming === conversation.conversation_id ? (
            <>
              <Input
                value={renameValue}
                placeholder="例如 访谈纪要整理"
                onChange={(event) => setRenameValue(event.target.value)}
                className="h-9 w-56"
              />
              <Button
                size="sm"
                onClick={() => {
                  setRenameValue('')
                  void renameConversation(renameValue)
                }}
              >
                保存名称
              </Button>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => useWorkbench.setState({ renaming: null })}
              >
                取消
              </Button>
            </>
          ) : (
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setRenameValue(conversation.title || '')
                useWorkbench.setState({ renaming: conversation.conversation_id })
              }}
            >
              重命名
            </Button>
          )
        ) : null}
        {conversation && canRun ? (
          <Button variant="outline" size="sm" onClick={() => void startTaskDraft()}>
            核对任务草案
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
              </div>
            )
          })}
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
                <div className="flex items-end gap-3">
                  <Textarea
                    value={localDraft}
                    placeholder="描述目标，或回答 One Agent 的澄清问题"
                    onChange={(event) => setLocalDraft(event.target.value)}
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
    </div>
  )
}
