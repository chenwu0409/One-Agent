import * as React from 'react'
import { Circle, CircleDashed, CircleDot, MessagesSquare, TriangleAlert } from 'lucide-react'

import { cn } from '@/lib/utils'
import { useWorkbench } from '@/store/workbench'

/**
 * 左栏里的「会话」区（契约 v64 第六十三节）。
 *
 * 为什么搬到这里：所有者 2026-12-20 说版面排布不够友好。
 * OpenCode 的做法是——**左栏就是会话列表**，主 Agent 派出去的子 Agent
 * 作为**父会话下面的缩进子项**挂着（22pt 缩进＋一条导轨线），
 * 点子项就在主区打开那个子会话。
 * 我们原来把子 Agent 清单塞在右侧抽屉顶上，跟文件树、内容预览混在一列，
 * 视线要在三样东西之间来回跳。
 *
 * 口径：
 * - 只摆**真派出去的**（后台从真实委派记录里读），状态照回执说；
 * - 子 Agent 认人靠**唯一身份**（`item_key`），不靠编号（编号会重复）；
 * - 父会话行直显最多 3 个子 Agent，超出折成「更多」（照 OpenCode 的做法）。
 */
interface SubtaskItem {
  task_id: string
  /** 这个子 Agent 的**唯一身份**（后台给的 item_key）。认人靠它，不靠 task_id。 */
  item_key?: string
  role: string
  role_label: string
  objective: string
  status: string
  status_label: string
  round?: number
}

/** 状态 → 小圆点（照 OpenCode：进行中=活动环，失败=红点，等你=黄点，其余=灰点）。 */
function StatusDot({ status }: { status: string }) {
  const value = String(status || '').toLowerCase()
  if (value === 'running' || value === 'starting' || value === 'pending') {
    return <CircleDot data-testid="agent-status-dot" data-status={status} className="size-3 shrink-0 text-primary" />
  }
  if (value === 'failed' || value === 'error') {
    return <TriangleAlert data-testid="agent-status-dot" data-status={status} className="size-3 shrink-0 text-destructive" />
  }
  // `abandoned`（没有回音，契约 v66 第六十五节）：派出去过，但查不到它还在跑
  // ——和"卡住"归到同一组（黄点虚线），别让它看着还在跑。
  if (value === 'blocked' || value === 'timeout' || value === 'waiting' || value === 'abandoned') {
    return <CircleDashed data-testid="agent-status-dot" data-status={status} className="size-3 shrink-0 text-warning" />
  }
  return <Circle data-testid="agent-status-dot" data-status={status} className="size-3 shrink-0 text-muted-foreground" />
}

/** 父会话行下面挂的子 Agent（缩进的子项）。 */
function AgentChildren({
  conversationId,
  items,
}: {
  conversationId: string
  items: SubtaskItem[]
}) {
  const openAgentTab = useWorkbench((s) => s.openAgentTab)
  const [all, setAll] = React.useState(false)
  const shown = all ? items : items.slice(0, 3)
  if (!items.length) return null
  return (
    <div className="relative ml-3 border-l border-border pl-3">
      {shown.map((item, index) => (
        <button
          key={item.item_key || `${item.task_id || 'T'}-${index}`}
          type="button"
          data-testid="sidebar-agent-row"
          data-conversation-id={conversationId}
          data-task-id={item.task_id}
          data-agent-key={item.item_key || ''}
          data-status={item.status}
          title={`${item.role_label || item.role}：${item.objective}`}
          onClick={() => openAgentTab(item.item_key || '')}
          className="flex w-full items-center gap-1.5 rounded px-1.5 py-1 text-left text-[12px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
        >
          <StatusDot status={item.status} />
          <span className="min-w-0 flex-1 truncate">{item.objective || item.role_label || item.role}</span>
          <span className="shrink-0 text-[11px]">{item.status_label}</span>
        </button>
      ))}
      {items.length > 3 ? (
        <button
          type="button"
          data-testid="sidebar-agent-more"
          onClick={() => setAll((value) => !value)}
          className="flex w-full items-center gap-1.5 rounded px-1.5 py-1 text-left text-[12px] text-muted-foreground hover:bg-accent hover:text-foreground"
        >
          <MessagesSquare className="size-3 shrink-0" />
          {all ? '收起' : `更多（还有 ${items.length - 3} 个）`}
        </button>
      ) : null}
    </div>
  )
}

/** 左栏的「会话」区：当前项目的会话，当前会话下面挂着它的子 Agent。 */
export function SidebarSessions() {
  const conversations = useWorkbench((s) => s.conversations)
  const conversation = useWorkbench((s) => s.conversation)
  const subtasks = useWorkbench((s) => s.conversationSubtasks)
  const openConversation = useWorkbench((s) => s.openConversation)
  const list = React.useMemo(() => (conversations || []) as any[], [conversations])
  const agents = React.useMemo(() => (subtasks || []) as SubtaskItem[], [subtasks])
  if (!list.length) return null

  return (
    <div data-testid="sidebar-sessions" className="mt-3 flex flex-col">
      <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
        会话
      </div>
      <div className="max-h-[38vh] overflow-auto px-1.5 pb-2">
        {list.map((item) => {
          const active = conversation?.conversation_id === item.conversation_id
          return (
            <div key={item.conversation_id} className="mb-0.5">
              <button
                type="button"
                data-testid="sidebar-session-row"
                data-conversation-id={item.conversation_id}
                data-active={active ? 'true' : 'false'}
                onClick={() => void openConversation(item)}
                className={cn(
                  'flex w-full items-center gap-1.5 rounded px-1.5 py-1 text-left text-[12px] transition-colors',
                  active
                    ? 'bg-accent font-semibold text-foreground'
                    : 'text-muted-foreground hover:bg-accent hover:text-foreground',
                )}
              >
                <MessagesSquare className="size-3 shrink-0" />
                <span className="min-w-0 flex-1 truncate">{item.title || '新会话'}</span>
              </button>
              {active ? (
                <AgentChildren conversationId={item.conversation_id} items={agents} />
              ) : null}
            </div>
          )
        })}
      </div>
    </div>
  )
}
