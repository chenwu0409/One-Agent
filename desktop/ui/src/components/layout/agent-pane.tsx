import * as React from 'react'
import { CircleDot, Check, MinusCircle, FileText, TriangleAlert } from 'lucide-react'

import { useWorkbench } from '@/store/workbench'

/**
 * 右侧抽屉里的一格「子 Agent」（契约 v62 第 61.3 节）。
 *
 * 摆什么：
 * - **它接的活**（目标）、**现在什么状态**（后台给的中文词，界面照着摆）；
 * - **结论先行的那句话**（回执里的总结）；
 * - **证据**：它凭什么这么说（路径:行号 / 命令输出）；
 * - **没做完的**：还没收尾、要主人拍板的事；
 * - **产出物**：它做出来的东西（点一下就在旁边那一格看）；
 * - 底下再摆**Agent 的工作清单**（主 Agent 自己列的那份待办）——
 *   主人交代的是一件事，Agent 把它拆成哪几步，这件事和那些步骤得摆在一起看。
 *
 * 口径：后台给的原样摆，不润色、不补写；没有的字段就不摆。
 */
interface SubtaskItem {
  task_id: string
  /** 这个子 Agent 在这条会话里的**唯一身份**（后台给的 item_key）。 */
  item_key?: string
  role: string
  role_label: string
  objective: string
  status: string
  status_label: string
  summary?: string
  evidence?: string[]
  open_issues?: string[]
  artifacts?: string[]
}

interface TodoItem {
  id: string
  title: string
  status: string
  status_label: string
  note?: string
}

const STATUS_ICONS: Record<string, React.ReactNode> = {
  pending: <CircleDot className="size-3" />,
  doing: <CircleDot className="size-3" />,
  done: <Check className="size-3" />,
  cancelled: <MinusCircle className="size-3" />,
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="mt-3">
      <div className="mb-1 text-[12px] font-bold text-foreground">{title}</div>
      {children}
    </div>
  )
}

/**
 * Agent 的工作清单（主 Agent 自己列的那份待办，契约 v42 第四十二节）。
 *
 * 模型不调用待办工具就没有这一块——界面不摆一份编出来的。
 */
export function WorkList() {
  const todos = useWorkbench((s) => s.conversationTodos)
  const items = (todos || []) as TodoItem[]
  if (!items.length) return null
  const doing = items.filter((item) => item.status === 'doing').length
  const done = items.filter((item) => item.status === 'done').length
  return (
    <Section title="Agent 的工作清单">
      <div data-testid="agent-pane-todos" className="space-y-0.5">
        <div className="mb-1 text-[11px] text-muted-foreground">
          共 {items.length} 条
          {doing ? ` · 进行中 ${doing}` : ''}
          {done ? ` · 已完成 ${done}` : ''}
        </div>
        {items.map((todo) => (
          <div
            key={todo.id || todo.title}
            data-testid="conversation-todo"
            data-status={todo.status}
            className="flex items-start gap-2 text-[12px]"
          >
            <span className="mt-0.5 shrink-0 text-muted-foreground">
              {STATUS_ICONS[todo.status] || <CircleDot className="size-3" />}
            </span>
            <span className="min-w-0 flex-1">
              <span className={todo.status === 'done' ? 'line-through text-muted-foreground' : ''}>
                {todo.title}
              </span>
              {todo.note ? (
                <span className="ml-2 text-[11px] text-muted-foreground">{todo.note}</span>
              ) : null}
            </span>
            <span className="shrink-0 text-[11px] text-muted-foreground">{todo.status_label}</span>
          </div>
        ))}
      </div>
    </Section>
  )
}

/**
 * 抽屉里那一格「子 Agent」（契约 v62 第 61.3 节）。
 *
 * 现在的分工（所有者 2026-12-20）：子 Agent 的详情**开在顶部页签**，
 * 抽屉里这一格只留「Agent 的工作清单」——所以这里只摆清单。
 */
export function AgentPane() {
  return (
    <div data-testid="agent-pane" className="text-[13px]">
      <WorkList />
    </div>
  )
}

/**
 * 一个子 Agent 的详情（结论／证据／没做完的／产出物）。
 *
 * 认人靠 `agentKey`（后台给的**唯一键** `item_key`），**不靠 task_id**——
 * 不同轮次可以都叫 "T1"，认错就等于把别的子 Agent 的结果摆出来
 * （所有者 2026-12-20 反馈过：点开一个子 Agent，看到了另一个子 Agent 的内容）。
 */
export function AgentDetail({ agentKey }: { agentKey: string }) {
  const subtasks = useWorkbench((s) => s.conversationSubtasks)
  const openPreviewPath = useWorkbench((s) => s.openPreviewPath)
  const items = (subtasks || []) as SubtaskItem[]
  const item = agentKey
    ? items.find((entry) => String(entry.item_key || '') === agentKey)
    : undefined

  if (!item) {
    return (
      <div data-testid="agent-detail" className="text-[13px] text-muted-foreground">
        这个子 Agent 的记录不在这次会话里了。
      </div>
    )
  }

  return (
    <div data-testid="agent-detail" data-task-id={item.task_id} data-agent-key={item.item_key} className="text-[13px]">
      <div className="flex items-center gap-2">
        <span className="text-[12px] text-muted-foreground">{item.role_label || item.role}</span>
        <span
          data-testid="agent-pane-status"
          data-status={item.status}
          className="rounded bg-muted px-1.5 py-0.5 text-[11px] text-foreground"
        >
          {item.status_label}
        </span>
      </div>
      <div className="mt-1 text-[13px] text-foreground">{item.objective}</div>

      {item.summary ? (
        <Section title="结论">
          <div data-testid="agent-pane-summary" className="whitespace-pre-wrap text-foreground">
            {item.summary}
          </div>
        </Section>
      ) : null}

      {item.evidence && item.evidence.length ? (
        <Section title="证据">
          <ul data-testid="agent-pane-evidence" className="space-y-0.5">
            {item.evidence.map((line, index) => (
              <li key={`${index}-${line}`} className="break-all text-[12px] text-muted-foreground">
                {line}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      {item.open_issues && item.open_issues.length ? (
        <Section title="没做完的">
          <ul data-testid="agent-pane-open-issues" className="space-y-0.5">
            {item.open_issues.map((line, index) => (
              <li key={`${index}-${line}`} className="flex items-start gap-1.5 text-[12px] text-foreground">
                <TriangleAlert className="mt-0.5 size-3 shrink-0 text-warning" />
                <span className="min-w-0 flex-1">{line}</span>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      {item.artifacts && item.artifacts.length ? (
        <Section title="产出物">
          <ul data-testid="agent-pane-artifacts" className="space-y-0.5">
            {item.artifacts.map((path, index) => (
              <li key={`${index}-${path}`}>
                <button
                  type="button"
                  data-testid="agent-pane-artifact"
                  data-path={path}
                  onClick={() => void openPreviewPath(path)}
                  className="flex items-center gap-1.5 text-left text-[12px] text-foreground hover:underline"
                >
                  <FileText className="size-3 shrink-0 text-muted-foreground" />
                  <span className="min-w-0 flex-1 break-all">{path}</span>
                </button>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      {/* Agent 的工作清单（主 Agent 自己列的那份待办）：
          主人交代的是一件事，Agent 拆成哪几步——两件事摆在一起看。 */}
      <WorkList />
    </div>
  )
}
