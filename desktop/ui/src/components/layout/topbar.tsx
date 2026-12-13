import { PanelLeft } from 'lucide-react'

import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'

export function Topbar() {
  const sideCollapsed = useWorkbench((s) => s.sideCollapsed)
  const toggleSide = useWorkbench((s) => s.toggleSide)
  const project = useWorkbench((s) => s.project)
  const identity = useWorkbench((s) => s.identity)

  return (
    <header className="flex h-[68px] shrink-0 items-center gap-4 border-b border-border px-6">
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
      <span className="text-2xl font-extrabold tracking-tight text-foreground">One Agent</span>
      <Separator orientation="vertical" className="h-6" />
      <span className="text-sm text-muted-foreground">工作台</span>
      <div className="flex-1" />
      <span className="text-sm text-muted-foreground">{project?.name || '未选择项目'}</span>
      <span className="rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground">
        {identity ? `${identity.principal} · ${identity.tenant}` : '未连接'}
      </span>
    </header>
  )
}
