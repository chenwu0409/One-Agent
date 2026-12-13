import { useWorkbench } from '@/store/workbench'
import { TabStrip } from '@/components/chat/tab-strip'
import { ChatPanel } from '@/components/chat/chat-panel'

/** 面包屑：项目名 / 会话名。 */
function Breadcrumb() {
  const project = useWorkbench((s) => s.project)
  const conversation = useWorkbench((s) => s.conversation)
  return (
    <div data-testid="breadcrumb" className="flex shrink-0 items-center gap-2 border-b border-border py-2.5 text-[13px] text-muted-foreground">
      <span>{project?.name || '未选择项目'}</span>
      <span className="text-border">›</span>
      <span className="font-bold text-foreground">{conversation?.title || '会话'}</span>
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
