import * as React from 'react'
import { ChevronDown, ChevronRight, Users } from 'lucide-react'

import { useWorkbench } from '@/store/workbench'
import { bridge } from '@/lib/bridge'
import { isLiveSubtaskStatus } from '@/lib/subtask-status'

/**
 * 输入框左上角的「派出 N 个子 Agent」提示（契约 v62 第 61.3 节、
 * 契约 v63 第六十二节）。
 *
 * 为什么搬到这里（所有者 2026-12-19 原话）：
 * 「消息窗口是和用户交互的主窗口，不能被挤占，以后也是一样的原则。」
 * 所以子 Agent 的运行提示不再横在消息区上方，而是贴在**输入框左上角**——
 * 那是主人打字的地方，一眼扫到就知道"它派了几个人出去"，点开还能看细节。
 *
 * 什么时候出现、什么时候收走（所有者 2026-12-20 原话）：
 * 「派出子Agent，会停留在用户输入框的上方，即便任务已经结束。
 * 用户和 One Agent 某次会话结束，子Agent 也已完成任务，
 * 就应该不继续停留在输入框上方。」
 * 「已完成的子Agent 不应该还停留在用户输入框左上角」
 * → **只摆还没干完的子 Agent**；一个子 Agent 收工（已完成／已卡住／失败），
 * 它就从这块提示里走掉；全部收工了，整块提示也收走，不留残影。
 * 收工了的子 Agent **仍然查得到**——在左栏会话清单的子项里（契约 v64 第六十三节）。
 *
 * 一条子任务 = 一个子 Agent（对用户是同一件事，界面只留一个说法）：
 * 展开后每一行摆的是**它接的活（目标）＋现在什么状态**，点一行 → 右侧抽屉另开一格看它。
 *
 * 口径（后台算好，界面不自己猜）：
 * - 只摆**这一轮**派出去的（后台按"第几条用户消息"算轮，契约 v63 第六十二节）；
 * - 状态照回执说（已完成／已卡住／失败／进行中），不猜它做成了没有；
 * - 没派过子 Agent → 整块不出现（不摆一个空框）。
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
  summary?: string
  sub_thread?: string
  round?: number
}

/**
 * **还没干完**的子 Agent（后台给的状态里，这几种才是"还在跑"）。
 * 其余的（已完成／已卡住／失败／已并入）都是收工了——
 * 按所有者 2026-12-20 的要求，它们不再留在用户输入框左上角。
 */
function isLive(item: SubtaskItem): boolean {
  return isLiveSubtaskStatus(item.status)
}

export function AgentBadge() {
  const subtasks = useWorkbench((s) => s.conversationSubtasks)
  const currentRound = useWorkbench((s) => s.conversationSubtaskRound)
  const conversationId = useWorkbench((s) => s.conversation?.conversation_id)
  const busy = useWorkbench((s) => s.busy)
  const openAgentTab = useWorkbench((s) => s.openAgentTab)
  const [open, setOpen] = React.useState(false)
  const items = React.useMemo(() => (subtasks || []) as SubtaskItem[], [subtasks])

  // **这一轮**派出去的（后台按"第几条用户消息"算轮）。
  // 后台没给轮次时（老数据/异常）退回全摆——宁可多摆，不凭空消失。
  const current = React.useMemo(() => {
    if (!currentRound) return items
    return items.filter((item) => Number(item.round || 0) === currentRound)
  }, [items, currentRound])

  // **还没干完**的子 Agent（契约 v65 第六十四节）：
  // 收工了的（已完成／已卡住／失败／已并入）不再占着输入框左上角，
  // 它们的历史在左栏会话清单的子项里查。
  const liveAll = React.useMemo(() => items.filter(isLive), [items])
  const currentLive = React.useMemo(() => current.filter(isLive), [current])
  // 摆的是"这一轮还在跑的"；这一轮一个都没在跑但别的轮次还有活时，摆还在跑的。
  const list = currentLive.length > 0 ? currentLive : liveAll
  // 轮询看的是**任何一轮**还有没有在跑的（后台状态变了要自己跟上）。
  const pending = liveAll.length > 0

  // 子 Agent 还在跑的时候，状态要自己更新（后台回执一到就换字）。
  // 注意：**主 Agent 还在忙的时候也要继续轮询**——
  // 否则子 Agent 收工了，这块提示收不走（这正是所有者 2026-12-20 看到的问题）。
  React.useEffect(() => {
    if (!conversationId || !pending) return
    let disposed = false
    let timer: number
    async function refresh() {
      try {
        const result = await bridge().call('conversationSubtasks', { conversationId })
        const state = useWorkbench.getState()
        if (!disposed && state.page === 'chat' &&
            state.conversation?.conversation_id === conversationId) {
          const patch: Record<string, unknown> = {
            conversationSubtasks: result.items || [],
            conversationSubtaskRound: Number(result.current_round || 0),
          }
          // 主 Agent 正在回话时，别用它半截的消息区盖掉正在流的内容。
          if (!state.busy) {
            const detail = await bridge().call('messages', { conversationId })
            if (!disposed) patch.detail = detail
          }
          useWorkbench.setState(patch as never)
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

  // 什么时候出现：**还有子 Agent 没干完**时它在。
  // 全收工了 → 整块收走，不留在输入框上方（不管主 Agent 这一轮还在不在忙）。
  const visible = list.length > 0

  // 收走时把展开状态也收掉：下次再有活时是干净的一块。
  React.useEffect(() => {
    if (!visible) setOpen(false)
  }, [visible])

  if (!visible) return null

  return (
    <div className="relative" data-testid="agent-badge">
      <button
        type="button"
        data-testid="agent-badge-toggle"
        onClick={() => setOpen((value) => !value)}
        className="flex items-center gap-1.5 rounded-md px-1.5 py-1 text-[12px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
      >
        {open ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
        <Users className="size-3" />
        <span>派出 {current.length} 个子 Agent</span>
        {list.length ? (
          <span data-testid="agent-badge-running" className="text-foreground">
            进行中 {list.length}
          </span>
        ) : null}
      </button>
      {open ? (
        <div
          data-testid="agent-badge-list"
          className="absolute bottom-full left-0 z-40 mb-1 max-h-[280px] w-[320px] overflow-auto rounded-lg border border-border bg-card p-1 shadow-float"
        >
          {list.map((item, index) => (
            <button
              key={item.item_key || `${item.task_id || 'T'}-${index}`}
              type="button"
              data-testid="agent-badge-item"
              data-task-id={item.task_id}
              data-agent-key={item.item_key || ''}
              data-status={item.status}
              onClick={() => {
                setOpen(false)
                // 打开的是**顶部页签**（所有者 2026-12-20），认人靠唯一键。
                openAgentTab(item.item_key || '')
              }}
              className="flex w-full items-start gap-2 rounded px-2 py-1.5 text-left text-[12px] text-foreground hover:bg-accent"
            >
              <span className="shrink-0 text-[11px] text-muted-foreground">
                {item.role_label || item.role}
              </span>
              <span className="min-w-0 flex-1 truncate">{item.objective}</span>
              <span className="shrink-0 text-[11px] text-muted-foreground">{item.status_label}</span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  )
}
