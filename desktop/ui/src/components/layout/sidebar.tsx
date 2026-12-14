import * as React from 'react'
import { ChevronDown, ChevronRight, FolderOpen, Settings, User } from 'lucide-react'

import { cn } from '@/lib/utils'
import { useWorkbench } from '@/store/workbench'

const MAIN_MENU: [string, string][] = [
  ['projects', '项目'],
  ['chat', '对话'],
  ['tasks', '我的任务'],
  ['decisions', '待我决定'],
]

// 一般不用的入口（项目文件、资料、知识）收在一个可展开的分组里，默认收起——
// 跟 OpenCode 把 File / Edit / View 那几块藏起来是同一个道理：不是不要，是不占地方。
const MORE_MENU: [string, string][] = [
  ['files', '项目文件'],
  ['materials', '资料'],
  ['knowledge', '知识'],
]

function NavButton({
  active,
  onClick,
  children,
}: {
  active: boolean
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        'flex w-full items-center gap-2.5 rounded-md px-3 py-2 text-left text-sm font-semibold transition-colors',
        active ? 'bg-primary text-primary-foreground' : 'text-secondary-foreground hover:bg-accent',
      )}
    >
      {children}
    </button>
  )
}

export function Sidebar() {
  const page = useWorkbench((s) => s.page)
  const identity = useWorkbench((s) => s.identity)
  const moreOpen = useWorkbench((s) => s.moreOpen)
  const switchPage = useWorkbench((s) => s.switchPage)
  const toggleMore = useWorkbench((s) => s.toggleMore)

  const go = (target: string) => {
    if (!identity) return switchPage('identity')
    if (['chat', 'files'].includes(target) && !useWorkbench.getState().project) {
      return switchPage('projects')
    }
    return switchPage(target as never)
  }

  return (
    <nav className="flex min-h-0 flex-col gap-1 overflow-auto border-r border-border bg-muted px-2.5 py-4">
      {MAIN_MENU.map(([target, label]) => (
        <NavButton key={target} active={page === target} onClick={() => go(target)}>
          {label}
        </NavButton>
      ))}

      <button
        type="button"
        onClick={toggleMore}
        data-testid="more-toggle"
        data-open={moreOpen ? 'true' : 'false'}
        className="mt-1 flex w-full items-center gap-2 rounded-md px-3 py-2 text-left text-sm font-semibold text-muted-foreground transition-colors hover:bg-accent"
      >
        {moreOpen ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
        更多
      </button>
      {moreOpen ? (
        <div data-testid="more-box" className="flex flex-col gap-1">
          {MORE_MENU.map(([target, label]) => (
            <NavButton key={target} active={page === target} onClick={() => go(target)}>
              {label}
            </NavButton>
          ))}
        </div>
      ) : null}

      {/* 会话列表搬走了：不再放左下角，挪到项目页与顶栏（契约 v26 第 26.4 节）。 */}

      <div className="mt-auto flex flex-col gap-1 pt-4">
        <NavButton active={page === 'settings'} onClick={() => go('settings')}>
          <Settings className="size-4" />
          设置
        </NavButton>
        <NavButton active={page === 'identity'} onClick={() => void switchPage('identity')}>
          <User className="size-4" />
          身份
        </NavButton>
        <div className="flex items-start gap-2 px-3 pt-2 text-xs leading-relaxed text-muted-foreground">
          <FolderOpen className="mt-0.5 size-3.5 shrink-0" />
          <span>个人 / OPC 工作台 · 后端保管任务状态与授权事实</span>
        </div>
      </div>
    </nav>
  )
}
