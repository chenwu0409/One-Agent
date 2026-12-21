import * as React from 'react'
import { ChevronLeft } from 'lucide-react'

import { cn } from '@/lib/utils'
import { useWorkbench, autoPreviewWidth } from '@/store/workbench'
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
  // 面板里可以同时开多个窗口；收起只是不看内容，窗口都还在
  // （契约 v33 第 33.4 条）。
  const previewPanes = useWorkbench((s) => s.previewPanes)
  const previewCollapsed = useWorkbench((s) => s.previewCollapsed)
  const togglePreviewCollapsed = useWorkbench((s) => s.togglePreviewCollapsed)
  // 右侧面板：**开着窗口才有面板**（契约 v64 第六十三节：右栏是「一排页签＋内容」，
  // 导航类的东西都搬到左栏去了，这里不再有"空开着看树"的情形）。
  const previewOpen = (previewPanes?.length || 0) > 0
  const chatPage = page === 'chat'
  // 右侧面板的宽度（契约 v64 第六十三节；拖动仍按契约 v37 第 37.2 条）：
  // **默认按窗口宽度自动算**——照 OpenCode：聊天区保底 600，右侧吃剩下的，
  // 右侧自己最少 320；主人拖过左边框之后就按拖出来的宽度走。
  // **用行内样式排三栏**——宽度是运行时算出来的，写不进静态的 Tailwind 类名里。
  const previewWidth = useWorkbench((s) => s.previewWidth)
  const [viewportWidth, setViewportWidth] = React.useState(() =>
    typeof window === 'undefined' ? 1280 : window.innerWidth)
  React.useEffect(() => {
    const onResize = () => setViewportWidth(window.innerWidth)
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])
  const MAIN_MIN = 600
  const sideWidth = sideCollapsed ? 52 : 240
  const drawerWidth =
    previewWidth > 0
      ? Math.max(320, Math.min(previewWidth, viewportWidth - sideWidth - MAIN_MIN))
      : autoPreviewWidth(viewportWidth, sideWidth)
  const gridColumns = previewOpen
    ? sideCollapsed
      ? previewCollapsed
        ? '52px 1fr 48px'
        : `52px 1fr ${drawerWidth}px`
      : previewCollapsed
        ? '240px 1fr 48px'
        : `240px 1fr ${drawerWidth}px`
    : sideCollapsed
      ? '52px 1fr'
      : '240px 1fr'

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
        style={{ gridTemplateColumns: gridColumns }}
        className={cn(
          'grid min-h-0 flex-1',
          // 收起时**留一条图标栏**（不是整条藏掉）：收起只是为了给右边让地方，
          // 入口一个都不能少（契约 v27 第 27.1 节）。
          // 右侧同理：面板收起后留一条窄边，上面的图标随状态变（v33 第 33.4 条）。
          // 三栏的宽度用行内样式给（右侧那栏宽度是主人拖出来的，契约 v37 第 37.2 条）。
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
        {previewOpen ? (
          previewCollapsed ? (
            // 收起：留一条窄边，上面的图标是"展开"（点一下面板就回来）。
            <div className="flex min-h-0 flex-col items-center border-l border-border bg-background py-2">
              <button
                type="button"
                title="展开右侧面板"
                aria-label="展开右侧面板"
                data-testid="preview-expand"
                onClick={() => togglePreviewCollapsed()}
                className="rounded border border-border bg-card p-1.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
              >
                <ChevronLeft className="size-4" />
              </button>
            </div>
          ) : (
            <PreviewPane />
          )
        ) : null}
      </div>
    </div>
  )
}
