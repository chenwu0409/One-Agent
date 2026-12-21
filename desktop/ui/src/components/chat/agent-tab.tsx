import * as React from 'react'
import { UserRound } from 'lucide-react'

import { useWorkbench } from '@/store/workbench'
import { AgentDetail } from '@/components/layout/agent-pane'

/**
 * 顶部页签里的**子 Agent 页**（所有者 2026-12-20 原话：
 * 「点击子Agent 打开窗口，应该打开一个和会话一样的Tab 窗口，
 * 而不是开在右侧侧边栏打开。」）。
 *
 * 摆什么：那个子 Agent 接的活、现在什么状态、结论、证据、没做完的、产出物
 * （就是原来抽屉里那一格的内容，现在升到主窗口）。
 *
 * 认人靠 `item_key`（后台给的**唯一身份**），**不靠 task_id**——
 * 不同轮次可以都叫 "T1"，认错就等于把别的子 Agent 的结果摆出来
 * （所有者 2026-12-20 反馈过：点开一个子 Agent，看到了另一个子 Agent 的内容）。
 */
export function AgentTabView({ agentKey }: { agentKey: string }) {
  const subtasks = useWorkbench((s) => s.conversationSubtasks)
  const items = (subtasks || []) as any[]
  const item = items.find((entry) => String(entry?.item_key || '') === agentKey)

  return (
    <div data-testid="agent-tab" data-agent-key={agentKey} className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-border bg-background shadow-float">
      <div className="flex shrink-0 items-center gap-2 border-b border-border px-6 py-3">
        <UserRound className="size-4 text-muted-foreground" />
        <span data-testid="agent-tab-title" className="min-w-0 flex-1 truncate text-[13px] font-bold text-foreground">
          {item ? `${item.role_label || item.role}：${item.objective || ''}` : '子 Agent'}
        </span>
        {item ? (
          <span
            data-testid="agent-tab-status"
            data-status={item.status}
            className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-[11px] text-foreground"
          >
            {item.status_label}
          </span>
        ) : null}
      </div>
      <div className="min-h-0 flex-1 overflow-auto px-6 py-4">
        <div className="mx-auto w-full max-w-[744px]">
          <AgentDetail agentKey={agentKey} />
        </div>
      </div>
    </div>
  )
}
