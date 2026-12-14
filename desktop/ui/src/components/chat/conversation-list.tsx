import * as React from 'react'

import { cn } from '@/lib/utils'
import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'

/**
 * 本项目的会话列表。
 *
 * **为什么搬到这里**（契约 v26 第 26.4 节）：会话列表原来塞在左下角，
 * 主人说"挪到项目页/主区"——跟 OpenCode 一样，会话是项目的一部分，
 * 应该在项目自己的地方看，不该挤在侧栏最下面那个角落。
 */
export function ConversationList() {
  const project = useWorkbench((s) => s.project)
  const identity = useWorkbench((s) => s.identity)
  const conversations = useWorkbench((s) => s.conversations)
  const conversationsCursor = useWorkbench((s) => s.conversationsCursor)
  const conversation = useWorkbench((s) => s.conversation)
  const openConversation = useWorkbench((s) => s.openConversation)
  const createConversation = useWorkbench((s) => s.createConversation)
  const more = useWorkbench((s) => s.more)

  const canRun = (identity?.scopes || []).includes('run')

  return (
    <div className="flex flex-col gap-2" data-testid="conversation-list">
      {canRun ? (
        <div>
          <Button
            size="sm"
            data-testid="conversation-new"
            onClick={() => void createConversation()}
          >
            新建会话
          </Button>
        </div>
      ) : null}
      {conversations.length ? (
        <div className="flex flex-col gap-1">
          {conversations.map((item) => (
            <button
              key={item.conversation_id}
              data-testid="conversation-item"
              type="button"
              onClick={() => void openConversation(item)}
              className={cn(
                'w-full truncate rounded-md px-3 py-2 text-left text-[13px] transition-colors',
                conversation?.conversation_id === item.conversation_id
                  ? 'bg-accent text-accent-foreground'
                  : 'text-muted-foreground hover:bg-accent/60',
              )}
            >
              {item.title || '新会话'}
            </button>
          ))}
        </div>
      ) : (
        <p className="text-[13px] text-muted-foreground">
          这个项目还没有会话。新建一条，说的第一句话就是任务的开头。
        </p>
      )}
      {conversationsCursor && project ? (
        <Button
          variant="ghost"
          size="sm"
          className="justify-start"
          onClick={() => void more('conversations', conversationsCursor, project.project_id)}
        >
          加载更多会话
        </Button>
      ) : null}
    </div>
  )
}
