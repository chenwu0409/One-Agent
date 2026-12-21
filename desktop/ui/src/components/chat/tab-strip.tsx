import { UserRound, X } from 'lucide-react'

import { cn } from '@/lib/utils'
import { useWorkbench } from '@/store/workbench'

/**
 * 顶部一排页签：会话页签 + 子 Agent 页签。
 *
 * 规格（照 OpenCode 的做法）：
 * ① 标签固定宽 224px，不随标题长短伸缩；
 * ② 关闭按钮平时不显示，鼠标悬停或键盘聚焦在这一页时才出现；
 * ③ 当前页整块深灰底（不是底部一条粗线）。
 *
 * **子 Agent 也占一个页签**（所有者 2026-12-20 原话）：
 * 「点击子Agent 打开窗口，应该打开一个和会话一样的Tab 窗口，
 * 而不是开在右侧侧边栏打开。」——所以这里两类页签长得一样，
 * 只是子 Agent 页签前面多一个小人图标，点它切到那个子 Agent 的结果。
 */
export function TabStrip() {
  const openTabs = useWorkbench((s) => s.openTabs)
  const activeTabId = useWorkbench((s) => s.activeTabId)
  const conversation = useWorkbench((s) => s.conversation)
  const tabBusy = useWorkbench((s) => s.tabBusy)
  const closeTab = useWorkbench((s) => s.closeTab)
  const activateTab = useWorkbench((s) => s.activateTab)

  if (!openTabs.length) return null

  return (
    <div className="flex shrink-0 items-center gap-1.5 overflow-x-auto pt-2">
      {openTabs.map((tab) => {
        // 当前页：看 activeTabId（子 Agent 页签也能是当前页）。
        // 没有 activeTabId 时退回"会话号对得上"。
        const active = activeTabId
          ? activeTabId === tab.id
          : conversation?.conversation_id === tab.conversation_id
        return (
          <div
            key={tab.id}
            data-testid="tab"
            data-conversation-id={tab.conversation_id}
            data-tab-kind={tab.kind}
            data-tab-id={tab.id}
            data-active={active ? 'true' : 'false'}
            data-agent-key={tab.agent_key || ''}
            className={cn(
              'group flex h-8 w-56 shrink-0 items-center gap-1.5 rounded-md px-3 text-[13px] transition-colors',
              active
                ? 'bg-secondary text-foreground'
                : 'text-muted-foreground hover:bg-muted hover:text-foreground',
            )}
          >
            {tab.kind === 'agent' ? (
              <UserRound className="size-3.5 shrink-0" data-testid="tab-agent-icon" />
            ) : null}
            <button
              type="button"
              data-testid="tab-label"
              className="min-w-0 flex-1 truncate text-left font-medium"
              onClick={() => activateTab(tab.id)}
            >
              {tab.title || '新会话'}
            </button>
            {/* 正在跑：标签页名右侧一个转圈的小环，安静但看得出来。 */}
            {tab.kind === 'conversation' && tabBusy[tab.conversation_id]
              ? <span data-testid="tab-spin" className="tab-spin" />
              : null}
            <button
              type="button"
              data-testid="tab-close"
              title="关掉这一条"
              aria-label="关掉这一条"
              className="rounded p-0.5 text-muted-foreground opacity-0 transition-opacity hover:bg-border hover:text-foreground focus-visible:opacity-100 group-hover:opacity-100"
              onClick={() => closeTab(tab.id)}
            >
              <X className="size-3.5" />
            </button>
          </div>
        )
      })}
    </div>
  )
}
