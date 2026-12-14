import * as React from 'react'

import { useWorkbench } from '@/store/workbench'
import { Select } from '@/components/ui/select'
import { TabStrip } from '@/components/chat/tab-strip'
import { ChatPanel } from '@/components/chat/chat-panel'

/**
 * 顶栏的会话切换（契约 v26 第 26.4 节）。
 *
 * 会话列表从左下角搬走后，切换会话的入口落在顶栏——
 * 跟 OpenCode 一样：会话是项目里的东西，切换器跟着项目走。
 */
function ConversationSwitcher() {
  const conversations = useWorkbench((s) => s.conversations)
  const conversation = useWorkbench((s) => s.conversation)
  const openConversation = useWorkbench((s) => s.openConversation)

  if (!conversations.length) return null
  return (
    <div className="ml-auto flex items-center gap-2">
      <span className="text-[13px] text-muted-foreground">会话</span>
      <Select
        data-testid="conversation-switcher"
        value={conversation?.conversation_id || conversations[0].conversation_id}
        onChange={(event) => {
          const found = conversations.find((item) => item.conversation_id === event.target.value)
          if (found) void openConversation(found)
        }}
        className="h-8 w-auto min-w-[160px] max-w-[280px]"
      >
        {conversations.map((item) => (
          <option key={item.conversation_id} value={item.conversation_id}>
            {item.title || '新会话'}
          </option>
        ))}
      </Select>
    </div>
  )
}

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
      <ConversationSwitcher />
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
