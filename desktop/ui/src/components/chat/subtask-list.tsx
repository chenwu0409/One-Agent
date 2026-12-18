import * as React from 'react'
import { ChevronDown, ChevronRight, Users } from 'lucide-react'

import { useWorkbench } from '@/store/workbench'
import { bridge } from '@/lib/bridge'

/**
 * 这条会话里派出去的子任务（契约 v42 第四十二节）。
 *
 * 为什么要有它：主人分不清"哪些活是 Agent 自己干的、哪些是子任务干的"——
 * 委派发生了，回执混在过程明细里，要展开好几层才找得到。
 *
 * 口径（后台算好，界面不自己猜）：
 * - **只摆真派出去的**：委派动作与回执都取自这条会话的真实消息；
 * - 状态照回执说：**已完成／已卡住／失败**（后台给的中文词，界面照着摆）；
 * - 没派过子任务 → 整块不出现（不摆一个空框）。
 */
interface SubtaskItem {
  task_id: string
  role: string
  role_label: string
  objective: string
  status: string
  status_label: string
  summary?: string
  sub_thread?: string
}

export function SubtaskList() {
  const subtasks = useWorkbench((s) => s.conversationSubtasks)
  const conversationId = useWorkbench((s) => s.conversation?.conversation_id)
  const busy = useWorkbench((s) => s.busy)
  const [open, setOpen] = React.useState(false)
  const items = React.useMemo(() => (subtasks || []) as SubtaskItem[], [subtasks])
  const pending = items.some((item) => item.sub_thread && (
    item.status === 'running' || item.status === 'timeout'
  ))
  React.useEffect(() => {
    if (!conversationId || busy || !pending) return
    let disposed = false
    let timer: number
    async function refresh() {
      try {
        const result = await bridge().call('conversationSubtasks', { conversationId })
        const detail = await bridge().call('messages', { conversationId })
        const state = useWorkbench.getState()
        if (!disposed && !state.busy && state.page === 'chat' &&
            state.conversation?.conversation_id === conversationId) {
          useWorkbench.setState({ conversationSubtasks: result.items || [], detail })
        }
      } catch {
        // Retry on the next poll.
      }
      if (!disposed) timer = window.setTimeout(refresh, 1500)
    }
    timer = window.setTimeout(refresh, 1500)
    return () => {
      disposed = true
      window.clearTimeout(timer)
    }
  }, [conversationId, busy, pending])
  if (!items.length) return null
  return (
    <div data-testid="conversation-subtasks" className="shrink-0 border-b border-border bg-muted/40">
      <button
        type="button"
        data-testid="conversation-subtasks-toggle"
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-center gap-2 px-6 py-1.5 text-[12px] text-muted-foreground hover:text-foreground"
      >
        {open ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
        <Users className="size-3" />
        <span>子任务</span>
        <span>{items.length} 个</span>
      </button>
      {open ? (
        <div data-testid="conversation-subtasks-list" className="max-h-[220px] overflow-auto px-6 pb-2">
          {items.map((item, index) => (
            <div
              key={`${item.task_id || 'T'}-${index}`}
              data-testid="conversation-subtask"
              data-status={item.status}
              className="flex items-start gap-2 rounded py-1 text-[12px] text-foreground"
            >
              <span className="shrink-0 text-[11px] text-muted-foreground">
                {item.role_label || item.role}
              </span>
              <span className="min-w-0 flex-1">
                <span>{item.objective}</span>
                {item.summary ? (
                  <span className="ml-2 text-[11px] text-muted-foreground">{item.summary}</span>
                ) : null}
              </span>
              <span className="shrink-0 text-[11px] text-muted-foreground">{item.status_label}</span>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  )
}
