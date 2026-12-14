import { PanelLeft } from 'lucide-react'

import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'

export function Topbar() {
  const sideCollapsed = useWorkbench((s) => s.sideCollapsed)
  const toggleSide = useWorkbench((s) => s.toggleSide)
  const project = useWorkbench((s) => s.project)
  const identity = useWorkbench((s) => s.identity)

  return (
    // 顶部**不摆产品名**（契约 v27 第 27.2 节）：窗口标题已经写着产品名，
    // 顶上再摆一遍只是占地方——这里只留收起按钮、当前项目与当前身份。
    <header className="flex h-[52px] shrink-0 items-center gap-4 border-b border-border px-4">
      <Button
        variant="outline"
        size="sm"
        onClick={toggleSide}
        title={sideCollapsed ? '展开菜单' : '收起菜单'}
        aria-label={sideCollapsed ? '展开菜单' : '收起菜单'}
      >
        <PanelLeft className="size-4" />
        {sideCollapsed ? '展开菜单' : '收起菜单'}
      </Button>
      <div className="flex-1" />
      <span className="text-sm text-muted-foreground">{project?.name || '未选择项目'}</span>
      <span className="rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground">
        {identity ? `${identity.principal} · ${identity.tenant}` : '未连接'}
      </span>
    </header>
  )
}
