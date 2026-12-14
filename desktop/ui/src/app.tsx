import * as React from 'react'

import { cn } from '@/lib/utils'
import { useWorkbench } from '@/store/workbench'
import { Sidebar } from '@/components/layout/sidebar'
import { PreviewPane } from '@/components/layout/preview-pane'
import { Notice } from '@/components/common/blocks'
import { IdentityPage } from '@/pages/identity'
import { ProjectHomePage, ProjectSetupPage, ProjectsPage } from '@/pages/projects'
import { ChatPage } from '@/pages/chat'
import { TaskDetailPage, TaskDraftPage, TaskRevisePage, TasksPage } from '@/pages/tasks'
import { DeliveryPage, DeliveryReviewPage } from '@/pages/delivery'
import { DecisionsPage, DecisionConfirmPage, DecisionDetailPage } from '@/pages/decisions'
import {
  MaterialDetailPage,
  MaterialsPage,
  RevokeConfirmPage,
  UploadPage,
} from '@/pages/materials'
import {
  FileEditPage,
  FilePreviewPage,
  FilesPage,
  WriteReceiptPage,
  WriteReviewPage,
} from '@/pages/files'
import { KnowledgeDetailPage, KnowledgePage } from '@/pages/knowledge'
import { SettingsPage } from '@/pages/settings'

function PageBody() {
  const page = useWorkbench((s) => s.page)
  const identity = useWorkbench((s) => s.identity)

  if (!identity || page === 'identity') return <IdentityPage />
  switch (page) {
    case 'projects':
      return <ProjectsPage />
    case 'project-setup':
      return <ProjectSetupPage />
    case 'project-home':
      return <ProjectHomePage />
    case 'chat':
      return <ChatPage />
    case 'task-draft':
      return <TaskDraftPage />
    case 'tasks':
      return <TasksPage />
    case 'task-detail':
      return <TaskDetailPage />
    case 'delivery':
      return <DeliveryPage />
    case 'delivery-review':
      return <DeliveryReviewPage />
    case 'materials':
      return <MaterialsPage />
    case 'decisions':
      return <DecisionsPage />
    case 'decision-detail':
      return <DecisionDetailPage />
    case 'decision-confirm':
      return <DecisionConfirmPage />
    case 'task-revise':
      return <TaskRevisePage />
    case 'knowledge':
      return <KnowledgePage />
    case 'settings':
      return <SettingsPage />
    case 'knowledge-detail':
      return <KnowledgeDetailPage />
    case 'upload':
      return <UploadPage />
    case 'material-detail':
      return <MaterialDetailPage />
    case 'revoke-confirm':
      return <RevokeConfirmPage />
    case 'files':
      return <FilesPage />
    case 'file-preview':
      return <FilePreviewPage />
    case 'file-edit':
      return <FileEditPage />
    case 'write-review':
      return <WriteReviewPage />
    case 'write-receipt':
      return <WriteReceiptPage />
    default:
      return null
  }
}

export default function App() {
  const page = useWorkbench((s) => s.page)
  const error = useWorkbench((s) => s.error)
  const updateHint = useWorkbench((s) => s.updateHint)
  const sideCollapsed = useWorkbench((s) => s.sideCollapsed)
  // 右侧预览面板开着时，第三栏让出来给内容看（契约 v29 第 29.3 节）。
  const previewOpen = useWorkbench((s) => Boolean(s.previewPane))
  const chatPage = page === 'chat'

  React.useEffect(() => {
    void useWorkbench.getState().bootstrap()
  }, [])

  return (
    <div className="flex h-full w-full flex-col overflow-hidden bg-background">
      {/* 窗口顶上那一行撤掉了（契约 v30 第 30.4 节）：
          收起菜单的按钮在左侧菜单栏顶上，会话窗口因此多出 52px 高度。 */}
      <div
        data-testid="shell"
        data-collapsed={sideCollapsed ? 'true' : 'false'}
        className={cn(
          'grid min-h-0 flex-1',
          // 收起时**留一条图标栏**（不是整条藏掉）：收起只是为了给右边让地方，
          // 入口一个都不能少（契约 v27 第 27.1 节）。
          previewOpen
            ? (sideCollapsed ? 'grid-cols-[52px_1fr_420px]' : 'grid-cols-[240px_1fr_420px]')
            : (sideCollapsed ? 'grid-cols-[52px_1fr]' : 'grid-cols-[240px_1fr]'),
        )}
      >
        <div className={cn('min-h-0 overflow-hidden', sideCollapsed && 'w-[52px]')}>
          <Sidebar />
        </div>
        <main
          data-testid="content"
          className={cn(
            'min-h-0 overflow-auto bg-background',
            // 对话页：把地方尽量留给会话窗口（契约 v27 第 27.3 节）。
            chatPage ? 'flex flex-col overflow-hidden px-4 pb-4 pt-2' : 'px-9 py-8',
          )}
        >
          {error ? <Notice message={error} bad /> : null}
          {updateHint ? <Notice message={updateHint} /> : null}
          <PageBody />
        </main>
        {previewOpen ? <PreviewPane /> : null}
      </div>
    </div>
  )
}
