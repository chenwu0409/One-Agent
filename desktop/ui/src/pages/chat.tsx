import * as React from 'react'

import { useWorkbench } from '@/store/workbench'
import { TabStrip } from '@/components/chat/tab-strip'
import { ChatPanel } from '@/components/chat/chat-panel'

/**
 * 面包屑：项目名 / 会话名。
 *
 * **会话名可以点**（契约 v24 第 24.7 节）：点一下就地改成输入框，Enter 保存、Esc 取消。
 * 头部那枚「重命名」按钮按所有者意见撤掉了——改名就发生在他看到名字的地方。
 */
function Breadcrumb() {
  const project = useWorkbench((s) => s.project)
  const conversation = useWorkbench((s) => s.conversation)
  const renaming = useWorkbench((s) => s.renaming)
  const renameConversation = useWorkbench((s) => s.renameConversation)
  const [value, setValue] = React.useState('')
  const editing = !!conversation && renaming === conversation.conversation_id

  const startEdit = () => {
    if (!conversation) return
    setValue(conversation.title || '')
    useWorkbench.setState({ renaming: conversation.conversation_id })
  }

  const save = () => {
    const title = value.trim()
    if (!title) {
      useWorkbench.setState({ error: '会话名称不能为空' })
      return
    }
    void renameConversation(title)
  }

  return (
    <div data-testid="breadcrumb" className="flex shrink-0 items-center gap-2 border-b border-border py-2.5 text-[13px] text-muted-foreground">
      <span>{project?.name || '未选择项目'}</span>
      <span className="text-border">›</span>
      {editing ? (
        <input
          data-testid="breadcrumb-rename"
          autoFocus
          value={value}
          placeholder="会话名称"
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              save()
            }
            if (event.key === 'Escape') {
              event.preventDefault()
              useWorkbench.setState({ renaming: null })
            }
          }}
          onBlur={() => {
            const title = value.trim()
            if (title && title !== conversation?.title) void renameConversation(title)
            else useWorkbench.setState({ renaming: null })
          }}
          className="rounded border border-border bg-background px-2 py-0.5 text-[13px] font-bold text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />
      ) : (
        <button
          data-testid="breadcrumb-name"
          type="button"
          onClick={startEdit}
          title="点一下改会话名"
          className="rounded px-1 py-0.5 font-bold text-foreground hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring"
        >
          {conversation?.title || '会话'}
        </button>
      )}
    </div>
  )
}

export function ChatPage() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <TabStrip />
      <Breadcrumb />
      <ChatPanel />
    </div>
  )
}
