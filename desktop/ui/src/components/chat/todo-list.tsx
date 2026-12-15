import * as React from 'react'
import { ChevronDown, ChevronRight, CircleDot, Check, MinusCircle } from 'lucide-react'

import { useWorkbench } from '@/store/workbench'

/**
 * Agent 自己列的待办清单（契约 v42 第四十二节）。
 *
 * 为什么要有它：主人交办一件多步的事，**看不见 Agent 自己说要做哪几步、
 * 做到哪一步了**——那份清单本来只在它脑子里。
 *
 * 口径（后台算好，界面不自己猜）：
 * - **是 Agent 自己报的**：模型不调用待办工具就没有这一块——
 *   界面不摆一份编出来的清单（没有就整块不出现）；
 * - 状态就四种：**待办／进行中／已完成／已取消**（后台给的中文词，界面照着摆）；
 * - 标题原样摆，不润色、不补写。
 */
interface TodoItem {
  id: string
  title: string
  status: string
  status_label: string
  note?: string
}

// 状态 → 图标（后台给的是状态词，界面照着摆，不自己翻译）。
const STATUS_ICONS: Record<string, React.ReactNode> = {
  pending: <CircleDot className="size-3" />,
  doing: <CircleDot className="size-3" />,
  done: <Check className="size-3" />,
  cancelled: <MinusCircle className="size-3" />,
}

export function TodoList() {
  const todos = useWorkbench((s) => s.conversationTodos)
  const [open, setOpen] = React.useState(true)
  const items = React.useMemo(() => (todos || []) as TodoItem[], [todos])
  if (!items.length) return null
  const doing = items.filter((item) => item.status === 'doing').length
  const done = items.filter((item) => item.status === 'done').length
  return (
    <div data-testid="conversation-todos" className="shrink-0 border-b border-border bg-muted/40">
      <button
        type="button"
        data-testid="conversation-todos-toggle"
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-center gap-2 px-6 py-1.5 text-[12px] text-muted-foreground hover:text-foreground"
      >
        {open ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
        <span>Agent 的工作清单</span>
        <span>{items.length} 条</span>
        {doing ? <span className="text-foreground">进行中 {doing}</span> : null}
        {done ? <span>已完成 {done}</span> : null}
      </button>
      {open ? (
        <div data-testid="conversation-todos-list" className="max-h-[220px] overflow-auto px-6 pb-2">
          {items.map((item) => (
            <div
              key={item.id || item.title}
              data-testid="conversation-todo"
              data-status={item.status}
              className="flex items-start gap-2 rounded py-1 text-[12px] text-foreground"
            >
              <span className="mt-0.5 shrink-0 text-muted-foreground">
                {STATUS_ICONS[item.status] || <CircleDot className="size-3" />}
              </span>
              <span className="min-w-0 flex-1">
                <span className={item.status === 'done' ? 'line-through text-muted-foreground' : ''}>
                  {item.title}
                </span>
                {item.note ? (
                  <span className="ml-2 text-[11px] text-muted-foreground">{item.note}</span>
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
