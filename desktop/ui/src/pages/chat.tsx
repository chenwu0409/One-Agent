import * as React from 'react'
import { FolderOpen, ListChecks } from 'lucide-react'

import { useWorkbench } from '@/store/workbench'
import { Select } from '@/components/ui/select'
import { TabStrip } from '@/components/chat/tab-strip'
import { ChatPanel } from '@/components/chat/chat-panel'
import { AgentTabView } from '@/components/chat/agent-tab'

/**
 * 「本次会话的文件」「Agent 的工作清单」入口（契约 v64 第六十三节）。
 *
 * 这两样都住在**右侧面板**里（不再横在消息区上方挤占对话窗口）：
 * 点一下就在右栏开一页（会话文件＝左树右内容；工作清单＝清单本身）。
 * **子 Agent 的清单不进这里**——它搬到左栏，挂在会话下面（照 OpenCode）。
 */
function DrawerEntry() {
  const files = useWorkbench((s) => s.conversationFiles)
  const todos = useWorkbench((s) => s.conversationTodos)
  const openWorkListPane = useWorkbench((s) => s.openWorkListPane)
  const openSessionFilesPane = useWorkbench((s) => s.openSessionFilesPane)
  const fileCount = (files || []).length
  const todoCount = (todos || []).length
  if (!fileCount && !todoCount) return null
  return (
    <div className="flex items-center gap-2">
      {fileCount ? (
        <button
          type="button"
          data-testid="drawer-files-entry"
          onClick={() => openSessionFilesPane()}
          title="本次会话碰过的文件"
          className="flex items-center gap-1.5 rounded border border-border bg-card px-2 py-1 text-[12px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
        >
          <FolderOpen className="size-3.5" />
          会话文件 {fileCount}
        </button>
      ) : null}
      {todoCount ? (
        <button
          type="button"
          data-testid="drawer-todos-entry"
          onClick={() => openWorkListPane()}
          title="Agent 自己列的工作清单"
          className="flex items-center gap-1.5 rounded border border-border bg-card px-2 py-1 text-[12px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
        >
          <ListChecks className="size-3.5" />
          工作清单 {todoCount}
        </button>
      ) : null}
      {/* 子 Agent 的清单搬到**左栏**了（契约 v64 第六十三节，照 OpenCode：
          父会话下面缩进挂着子 Agent）——这里不再重复一个入口。 */}
    </div>
  )
}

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
      <DrawerEntry />
    </div>
  )
}

export function ChatPage() {
  const activeTabId = useWorkbench((s) => s.activeTabId)
  const openTabs = useWorkbench((s) => s.openTabs)
  // 当前开着的是子 Agent 页签 → 主窗口摆那个子 Agent 的结果（不摆对话）。
  const activeTab = openTabs.find((tab) => tab.id === activeTabId)
  const agentKey = activeTab?.kind === 'agent' ? String(activeTab.agent_key || '') : ''
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <TabStrip />
      <Breadcrumb />
      {agentKey ? <AgentTabView agentKey={agentKey} /> : <ChatPanel />}
    </div>
  )
}
