import { X } from 'lucide-react'

import { cn } from '@/lib/utils'
import { useWorkbench } from '@/store/workbench'

/**
 * 顶部一排会话标签页。
 *
 * 规格（照 OpenCode 的做法）：
 * ① 标签固定宽 224px，不随标题长短伸缩；
 * ② 关闭按钮平时不显示，鼠标悬停或键盘聚焦在这一页时才出现；
 * ③ 当前会话整块深灰底（不是底部一条粗线）。
 */
export function TabStrip() {
  const openTabs = useWorkbench((s) => s.openTabs)
  const conversation = useWorkbench((s) => s.conversation)
  const tabBusy = useWorkbench((s) => s.tabBusy)
  const conversations = useWorkbench((s) => s.conversations)
  const closeTab = useWorkbench((s) => s.closeTab)
  const openConversation = useWorkbench((s) => s.openConversation)

  if (!openTabs.length) return null

  return (
    <div className="flex shrink-0 items-center gap-1.5 overflow-x-auto pt-2">
      {openTabs.map((tab) => {
        const active = conversation?.conversation_id === tab.conversation_id
        return (
          <div
            key={tab.conversation_id}
            data-testid="tab"
            data-conversation-id={tab.conversation_id}
            className={cn(
              'group flex h-8 w-56 shrink-0 items-center gap-1.5 rounded-md px-3 text-[13px] transition-colors',
              active
                ? 'bg-secondary text-foreground'
                : 'text-muted-foreground hover:bg-muted hover:text-foreground',
            )}
          >
            <button
              type="button"
              data-testid="tab-label"
              className="min-w-0 flex-1 truncate text-left font-medium"
              onClick={() => {
                const found = conversations.find((item) => item.conversation_id === tab.conversation_id)
                void openConversation(found || { conversation_id: tab.conversation_id, title: tab.title })
              }}
            >
              {tab.title || '新会话'}
            </button>
            {/* 正在跑：标签页名右侧一个转圈的小环，安静但看得出来。 */}
            {tabBusy[tab.conversation_id] ? <span data-testid="tab-spin" className="tab-spin" /> : null}
            <button
              type="button"
              data-testid="tab-close"
              title="关掉这一条"
              aria-label="关掉这一条"
              className="rounded p-0.5 text-muted-foreground opacity-0 transition-opacity hover:bg-border hover:text-foreground focus-visible:opacity-100 group-hover:opacity-100"
              onClick={() => closeTab(tab.conversation_id)}
            >
              <X className="size-3.5" />
            </button>
          </div>
        )
      })}
    </div>
  )
}
